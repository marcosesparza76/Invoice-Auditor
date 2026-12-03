import argparse
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional, Any
import yaml
from pydantic import BaseModel, Field, field_validator

from src.core.database import init_db, get_connection, DB_PATH


def _cargar_catalogos_validos() -> tuple[set[str], set[str]]:
    eras_data = yaml.safe_load(Path("config/eras_regulatorias.yaml").read_text(encoding="utf-8"))
    conceptos_data = yaml.safe_load(Path("config/conceptos_canonicos.yaml").read_text(encoding="utf-8"))
    eras_validas = {e["id"] for e in eras_data.get("eras", [])}
    conceptos_validos = {c["codigo"] for c in conceptos_data.get("conceptos", [])}
    return eras_validas, conceptos_validos


ERAS_VALIDAS, CONCEPTOS_VALIDOS = _cargar_catalogos_validos()


class FilaTarifariaInput(BaseModel):
    pais: str = Field(..., pattern="^(AR|BR|ES)$")
    emisor: str = Field(..., min_length=3)
    era_regulatoria: str
    clase_tarifaria: str = Field(..., min_length=2)
    nivel_subsidio: str = Field(..., min_length=1)
    componente: str
    valor: Decimal
    unidad: str = Field(..., pattern="^(mes|kWh|kW/dia|%)$")
    vigencia_desde: date
    vigencia_hasta: Optional[date] = None
    fuente_url: str = Field(..., pattern="^https?://")
    origen: str = Field(default="OFICIAL", pattern="^(EJEMPLO|OFICIAL|CONTRACTUAL)$")
    referencia_documental: str = Field(default="")
    documento_sha256: str = Field(default="")
    ubicacion_documental: str = Field(default="")
    version: str = Field(default="1.0")
    requiere_nivel_subsidio: int = Field(default=1)

    @field_validator("era_regulatoria")
    @classmethod
    def validar_era(cls, v: str) -> str:
        if v not in ERAS_VALIDAS:
            raise ValueError(f"Era regulatoria desconocida '{v}'. Válidas: {ERAS_VALIDAS}")
        return v

    @field_validator("componente")
    @classmethod
    def validar_componente(cls, v: str) -> str:
        if v not in CONCEPTOS_VALIDOS:
            raise ValueError(f"Componente '{v}' no existe en config/conceptos_canonicos.yaml")
        return v

    @field_validator("valor", mode="before")
    @classmethod
    def parsear_decimal_flexible(cls, v: Any) -> Decimal:
        if isinstance(v, (int, float, Decimal)):
            return Decimal(str(v))
        limpio = str(v).strip().replace("$", "").replace(" ", "")
        if "," in limpio and "." in limpio:
            limpio = limpio.replace(".", "").replace(",", ".")
        elif "," in limpio:
            limpio = limpio.replace(",", ".")
        try:
            val = Decimal(limpio)
            if val < 0:
                raise ValueError("El valor tarifario no puede ser negativo")
            return val
        except InvalidOperation:
            raise ValueError(f"Valor numérico inválido: '{v}'")

    @field_validator("vigencia_desde", mode="before")
    @classmethod
    def parsear_fecha_obligatoria(cls, v: Any) -> date:
        if isinstance(v, datetime):
            return v.date()
        if isinstance(v, date):
            return v
        return date.fromisoformat(str(v).strip()[:10])

    @field_validator("vigencia_hasta", mode="before")
    @classmethod
    def parsear_fecha_opcional(cls, v: Any) -> Optional[date]:
        if isinstance(v, datetime):
            return v.date()
        if isinstance(v, date):
            return v
        if not v or str(v).strip().upper() in ("", "NULL", "NONE", "VIGENTE"):
            return None
        return date.fromisoformat(str(v).strip()[:10])


def _leer_filas_origen(path: Path) -> list[dict]:
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xls"):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h).strip() if h is not None else "" for h in rows[0]]
        return [{headers[i]: r[i] for i in range(len(headers)) if headers[i]} for r in rows[1:] if any(r)]

    muestra = path.read_text(encoding="utf-8-sig")[:2048]
    delimitador = ";" if muestra.count(";") > muestra.count(",") else ","
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimitador)
        return [{k.strip(): v for k, v in row.items() if k} for row in reader if any(row.values())]


def importar_csv_tarifas(
    csv_path: str,
    cerrar_anterior: bool = True,
    dry_run: bool = False,
    db_path: Path = DB_PATH,
) -> dict:
    """Valida e importa cuadros tarifarios como PENDIENTE (importar nunca aprueba)."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"No se encontró el archivo: {csv_path}")

    init_db(db_path)
    filas_crudas = _leer_filas_origen(path)
    filas_validadas: list[FilaTarifariaInput] = []
    errores: list[str] = []
    claves_vistas: set[tuple] = set()

    for idx, row in enumerate(filas_crudas, start=2):
        try:
            fila = FilaTarifariaInput(**row)
            if fila.vigencia_hasta and fila.vigencia_hasta < fila.vigencia_desde:
                raise ValueError("vigencia_hasta es anterior a vigencia_desde")
            if fila.componente == "energia_activa" and fila.unidad != "kWh":
                raise ValueError("Incompatibilidad dimensional: energia_activa solo admite unidad kWh")
            if fila.componente == "cargo_fijo" and fila.unidad not in ("mes", "bimestre"):
                raise ValueError("Incompatibilidad dimensional: cargo_fijo solo admite mes o bimestre")
            clave = (
                fila.pais, fila.emisor, fila.era_regulatoria,
                fila.clase_tarifaria, fila.nivel_subsidio,
                fila.componente, fila.vigencia_desde.isoformat(),
            )
            if clave in claves_vistas:
                raise ValueError(f"Fila duplicada o ambigua en el archivo de origen: {clave}")
            claves_vistas.add(clave)
            filas_validadas.append(fila)
        except Exception as e:
            errores.append(f"Línea {idx}: {e}")

    if errores:
        return {"ok": False, "insertados": 0, "estado_inicial": "PENDIENTE", "errores": errores}

    if dry_run:
        return {
            "ok": True,
            "modo": "DRY_RUN (sin cambios en DB)",
            "estado_inicial": "PENDIENTE",
            "filas_listas": len(filas_validadas),
            "errores": [],
        }

    ahora_iso = datetime.now(timezone.utc).isoformat()
    insertados = 0
    actualizados = 0

    with get_connection(db_path) as conn:
        for fila in filas_validadas:
            filas_previas = conn.execute(
                """
                SELECT id, estado_validacion, version FROM tabla_tarifaria
                WHERE pais = ? AND emisor = ? AND era_regulatoria = ? AND clase_tarifaria = ?
                  AND nivel_subsidio = ? AND componente = ? AND vigencia_desde = ?
                ORDER BY id DESC
                """,
                (
                    fila.pais, fila.emisor, fila.era_regulatoria, fila.clase_tarifaria,
                    fila.nivel_subsidio, fila.componente, fila.vigencia_desde.isoformat(),
                ),
            ).fetchall()

            pendiente_existente = next((r for r in filas_previas if r["estado_validacion"] == "PENDIENTE"), None)
            hay_aprobada = any(r["estado_validacion"] == "APROBADA" for r in filas_previas)

            if pendiente_existente and not hay_aprobada:
                conn.execute(
                    """
                    UPDATE tabla_tarifaria
                    SET valor = ?, unidad = ?, vigencia_hasta = ?, fuente_url = ?, fecha_carga = ?,
                        origen = ?, estado_validacion = 'PENDIENTE', referencia_documental = ?,
                        documento_sha256 = ?, ubicacion_documental = ?, version = ?,
                        requiere_nivel_subsidio = ?, validada_por = NULL, validada_en = NULL
                    WHERE id = ? AND estado_validacion = 'PENDIENTE'
                    """,
                    (
                        str(fila.valor), fila.unidad,
                        fila.vigencia_hasta.isoformat() if fila.vigencia_hasta else None,
                        fila.fuente_url, ahora_iso, fila.origen, fila.referencia_documental,
                        fila.documento_sha256, fila.ubicacion_documental, fila.version,
                        fila.requiere_nivel_subsidio, pendiente_existente["id"],
                    ),
                )
                actualizados += 1
                continue

            if cerrar_anterior:
                dia_cierre = (fila.vigencia_desde - timedelta(days=1)).isoformat()
                conn.execute(
                    """
                    UPDATE tabla_tarifaria
                    SET vigencia_hasta = ?
                    WHERE pais = ? AND emisor = ? AND era_regulatoria = ? AND clase_tarifaria = ?
                      AND nivel_subsidio = ? AND componente = ?
                      AND estado_validacion = 'PENDIENTE'
                      AND vigencia_hasta IS NULL AND vigencia_desde < ?
                    """,
                    (
                        dia_cierre, fila.pais, fila.emisor, fila.era_regulatoria,
                        fila.clase_tarifaria, fila.nivel_subsidio, fila.componente,
                        fila.vigencia_desde.isoformat(),
                    ),
                )

            version_nueva = f"{fila.version}-rev{len(filas_previas) + 1}" if hay_aprobada else fila.version
            conn.execute(
                """
                INSERT INTO tabla_tarifaria (
                    pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio,
                    componente, valor, unidad, vigencia_desde, vigencia_hasta,
                    fuente_url, fecha_carga, origen, estado_validacion,
                    referencia_documental, documento_sha256, ubicacion_documental,
                    version, requiere_nivel_subsidio
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDIENTE', ?, ?, ?, ?, ?)
                """,
                (
                    fila.pais, fila.emisor, fila.era_regulatoria, fila.clase_tarifaria,
                    fila.nivel_subsidio, fila.componente, str(fila.valor), fila.unidad,
                    fila.vigencia_desde.isoformat(),
                    fila.vigencia_hasta.isoformat() if fila.vigencia_hasta else None,
                    fila.fuente_url, ahora_iso, fila.origen, fila.referencia_documental,
                    fila.documento_sha256, fila.ubicacion_documental, version_nueva,
                    fila.requiere_nivel_subsidio,
                ),
            )
            insertados += 1

    return {
        "ok": True,
        "estado_inicial": "PENDIENTE",
        "insertados": insertados,
        "actualizados_a_pendiente": actualizados,
        "errores": [],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Importa cuadros tarifarios como PENDIENTE (requiere aprobación explícita posterior)."
    )
    parser.add_argument("csv_file", help="Ruta al archivo CSV o Excel (.xlsx)")
    parser.add_argument("--no-cerrar-anterior", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    res = importar_csv_tarifas(
        args.csv_file,
        cerrar_anterior=not args.no_cerrar_anterior,
        dry_run=args.dry_run,
    )
    if not res["ok"]:
        print("[ERROR] Errores de validación:", res["errores"])
        exit(1)
    print("[OK] Importación registrada en estado PENDIENTE:", res)
