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
    """Soporta tanto archivos CSV (',' o ';') como libros de Excel (.xlsx / .xls)."""
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xls"):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h).strip() if h is not None else "" for h in rows[0]]
        resultado = []
        for r in rows[1:]:
            if not any(r):
                continue
            resultado.append({headers[i]: r[i] for i in range(len(headers)) if headers[i]})
        return resultado

    muestra = path.read_text(encoding="utf-8-sig")[:2048]
    delimitador = ";" if muestra.count(";") > muestra.count(",") else ","
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimitador)
        return [
            {k.strip(): v for k, v in row.items() if k}
            for row in reader
            if any(row.values())
        ]

def archivar_historial_vencido(conn, meses_prescripcion: int = 60) -> int:
    """Archiva expedientes cuya fecha de fin supere la ventana legal de 5 años (60 meses)."""
    limite_fecha = (date.today() - timedelta(days=meses_prescripcion * 30)).isoformat()
    cur = conn.execute(
        """
        UPDATE expedientes_auditoria
        SET estado = 'ARCHIVADO_5_ANIOS'
        WHERE periodo_hasta < ? AND estado != 'ARCHIVADO_5_ANIOS'
        """,
        (limite_fecha,),
    )
    return cur.rowcount


def importar_csv_tarifas(
    csv_path: str,
    cerrar_anterior: bool = True,
    dry_run: bool = False,
    db_path: Path = DB_PATH,
) -> dict:
    """Valida e importa un archivo CSV o Excel (.xlsx) de cuadros tarifarios a SQLite."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"No se encontró el archivo: {csv_path}")

    init_db(db_path)

    filas_crudas = _leer_filas_origen(path)
    filas_validadas: list[FilaTarifariaInput] = []
    errores: list[str] = []

    for idx, row in enumerate(filas_crudas, start=2):
        try:
            fila = FilaTarifariaInput(**row)
            if fila.vigencia_hasta and fila.vigencia_hasta < fila.vigencia_desde:
                raise ValueError("vigencia_hasta es anterior a vigencia_desde")
            filas_validadas.append(fila)
        except Exception as e:
            errores.append(f"Línea {idx}: {e}")

    if errores:
        return {"ok": False, "insertados": 0, "actualizados": 0, "errores": errores}

    if dry_run:
        return {
            "ok": True,
            "modo": "DRY_RUN (sin cambios en DB)",
            "filas_listas": len(filas_validadas),
            "errores": [],
        }

    ahora_iso = datetime.now(timezone.utc).isoformat()
    insertados = 0
    cerrados = 0

    with get_connection(db_path) as conn:
        for fila in filas_validadas:
            existe = conn.execute(
                """
                SELECT id FROM tabla_tarifaria
                WHERE emisor = ? AND era_regulatoria = ? AND clase_tarifaria = ?
                  AND nivel_subsidio = ? AND componente = ? AND vigencia_desde = ?
                """,
                (
                    fila.emisor,
                    fila.era_regulatoria,
                    fila.clase_tarifaria,
                    fila.nivel_subsidio,
                    fila.componente,
                    fila.vigencia_desde.isoformat(),
                ),
            ).fetchone()

            if existe:
                conn.execute(
                    """
                    UPDATE tabla_tarifaria
                    SET valor = ?, unidad = ?, vigencia_hasta = ?, fuente_url = ?, fecha_carga = ?
                    WHERE id = ?
                    """,
                    (
                        str(fila.valor),
                        fila.unidad,
                        fila.vigencia_hasta.isoformat() if fila.vigencia_hasta else None,
                        fila.fuente_url,
                        ahora_iso,
                        existe["id"],
                    ),
                )
                continue

            if cerrar_anterior:
                dia_cierre = (fila.vigencia_desde - timedelta(days=1)).isoformat()
                cur = conn.execute(
                    """
                    UPDATE tabla_tarifaria
                    SET vigencia_hasta = ?
                    WHERE emisor = ? AND era_regulatoria = ? AND clase_tarifaria = ?
                      AND nivel_subsidio = ? AND componente = ?
                      AND vigencia_hasta IS NULL
                      AND vigencia_desde < ?
                    """,
                    (
                        dia_cierre,
                        fila.emisor,
                        fila.era_regulatoria,
                        fila.clase_tarifaria,
                        fila.nivel_subsidio,
                        fila.componente,
                        fila.vigencia_desde.isoformat(),
                    ),
                )
                cerrados += cur.rowcount

            conn.execute(
                """
                INSERT INTO tabla_tarifaria (
                    pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio,
                    componente, valor, unidad, vigencia_desde, vigencia_hasta,
                    fuente_url, fecha_carga
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fila.pais,
                    fila.emisor,
                    fila.era_regulatoria,
                    fila.clase_tarifaria,
                    fila.nivel_subsidio,
                    fila.componente,
                    str(fila.valor),
                    fila.unidad,
                    fila.vigencia_desde.isoformat(),
                    fila.vigencia_hasta.isoformat() if fila.vigencia_hasta else None,
                    fila.fuente_url,
                    ahora_iso,
                ),
            )
            insertados += 1

        archivados = archivar_historial_vencido(conn, meses_prescripcion=60)

    return {
        "ok": True,
        "insertados": insertados,
        "vigencias_anteriores_cerradas": cerrados,
        "expedientes_archivados_5_anios": archivados,
        "errores": [],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Importador masivo de cuadros tarifarios (CSV o Excel .xlsx) a SQLite")
    parser.add_argument("csv_file", help="Ruta al archivo CSV o Excel (.xlsx) con el cuadro tarifario")
    parser.add_argument(
        "--no-cerrar-anterior",
        action="store_true",
        help="No cerrar automáticamente la vigencia_hasta del cuadro previo",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Valida el archivo sin escribir en la base de datos",
    )
    args = parser.parse_args()

    resultado = importar_csv_tarifas(
        csv_path=args.csv_file,
        cerrar_anterior=not args.no_cerrar_anterior,
        dry_run=args.dry_run,
    )

    if not resultado["ok"]:
        print("❌ Errores de validación detectados (no se guardó nada en DB):")
        for err in resultado["errores"]:
            print(f"  - {err}")
        exit(1)

    print("✅ Importación exitosa:", resultado)
