import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.core.database import DB_PATH, get_connection, init_db
from scripts.aprobar_tarifa import aprobar_tarifa


def aprobar_resolucion_lote(
    referencia_documental: str,
    responsable: str,
    observacion: str,
    archivo_respaldo: str,
    emisor: Optional[str] = None,
    ubicacion_default: Optional[str] = None,
    dry_run: bool = False,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Aprueba en lote todas las filas PENDIENTE (origen='OFICIAL') asociadas a una misma
    referencia documental contra un unico PDF oficial verificado por SHA-256.
    """
    ref = (referencia_documental or "").strip()
    if len(ref) < 3:
        raise ValueError("Se requiere --referencia valida (ej. 'Res. MyP 682/26').")

    ruta_pdf = Path(archivo_respaldo)
    if not ruta_pdf.exists() or not ruta_pdf.is_file():
        raise FileNotFoundError(f"No existe el archivo de respaldo documental: {archivo_respaldo}")
    raw_pdf = ruta_pdf.read_bytes()
    if not raw_pdf:
        raise ValueError("El archivo de respaldo documental esta vacio.")
    sha256_doc = hashlib.sha256(raw_pdf).hexdigest()

    init_db(db_path)
    sql = """
        SELECT id, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio,
               componente, valor, unidad, vigencia_desde, vigencia_hasta,
               origen, ubicacion_documental
        FROM tabla_tarifaria
        WHERE estado_validacion = 'PENDIENTE'
          AND referencia_documental = ?
    """
    params: List[Any] = [ref]
    if emisor:
        sql += " AND emisor = ?"
        params.append(emisor.strip())
    sql += " ORDER BY id ASC"

    with get_connection(db_path) as conn:
        filas = conn.execute(sql, params).fetchall()

    if not filas:
        raise ValueError(f"No hay filas PENDIENTE con referencia_documental='{ref}'.")

    for r in filas:
        if (r["origen"] or "").upper() == "EJEMPLO":
            raise ValueError(f"Fila id={r['id']} tiene origen EJEMPLO; se aborta aprobacion por lote.")
        ubic = (r["ubicacion_documental"] or "").strip() or (ubicacion_default or "").strip()
        if len(ubic) < 2:
            raise ValueError(
                f"Fila id={r['id']} ({r['clase_tarifaria']} {r['componente']}) no tiene ubicacion_documental; "
                "indicala en el CSV o pasa --ubicacion-default."
            )

    if dry_run:
        return {
            "ok": True,
            "modo": "DRY_RUN (sin cambios en DB)",
            "referencia_documental": ref,
            "documento_sha256": sha256_doc,
            "filas_candidatas": len(filas),
            "detalle": [
                {
                    "id": r["id"],
                    "emisor": r["emisor"],
                    "clase": r["clase_tarifaria"],
                    "subsidio": r["nivel_subsidio"],
                    "componente": r["componente"],
                    "valor": r["valor"],
                    "unidad": r["unidad"],
                }
                for r in filas
            ],
        }

    aprobadas = []
    for r in filas:
        ubic = (r["ubicacion_documental"] or "").strip() or (ubicacion_default or "").strip()
        res = aprobar_tarifa(
            tarifa_id=int(r["id"]),
            responsable=responsable,
            observacion=observacion,
            referencia_documental=ref,
            documento_sha256=sha256_doc,
            ubicacion_documental=ubic,
            db_path=db_path,
        )
        aprobadas.append(res["tarifa_id"])

    return {
        "ok": True,
        "referencia_documental": ref,
        "documento_sha256": sha256_doc,
        "total_aprobadas": len(aprobadas),
        "ids_aprobados": aprobadas,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Aprobar en lote todas las tarifas PENDIENTE de una resolucion oficial.")
    parser.add_argument("--referencia", required=True, help="Referencia documental exacta (ej. 'Res. MyP 682/26')")
    parser.add_argument("--responsable", required=True, help="Nombre del auditor responsable")
    parser.add_argument("--observacion", required=True, help="Observacion de verificacion")
    parser.add_argument("--archivo-respaldo", required=True, help="Ruta al PDF oficial para calcular/verificar SHA-256")
    parser.add_argument("--emisor", default=None, help="Filtrar opcionalmente por emisor exacto (ej. 'EDEA S.A.')")
    parser.add_argument("--ubicacion-default", default=None, help="Ubicacion por defecto si alguna fila del CSV no la trae")
    parser.add_argument("--dry-run", action="store_true", help="Previsualizar filas candidatas sin modificar la base")
    args = parser.parse_args()

    out = aprobar_resolucion_lote(
        referencia_documental=args.referencia,
        responsable=args.responsable,
        observacion=args.observacion,
        archivo_respaldo=args.archivo_respaldo,
        emisor=args.emisor,
        ubicacion_default=args.ubicacion_default,
        dry_run=args.dry_run,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))
