import argparse
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from src.core.database import init_db, get_connection, DB_PATH

UNIDADES_POR_CONCEPTO = {
    "energia_activa": {"kwh"},
    "cargo_fijo": {"mes", "bimestre"},
}

def _es_hash_hex_valido(h: str) -> bool:
    h = h.strip().lower()
    if len(h) != 64:
        return False
    if any(c not in "0123456789abcdef" for c in h):
        return False
    return len(set(h)) >= 8

def aprobar_tarifa(
    tarifa_id: int,
    responsable: str,
    observacion: str,
    referencia_documental: Optional[str] = None,
    documento_sha256: Optional[str] = None,
    ubicacion_documental: Optional[str] = None,
    archivo_respaldo: Optional[str] = None,
    db_path: Path = DB_PATH,
) -> dict:
    """
    Aprueba explícitamente una tarifa tras verificar compatibilidad dimensional
    y hash SHA-256 criptográfico (verificado contra archivo real si se provee).
    """
    init_db(db_path)
    if not responsable or len(responsable.strip()) < 2:
        raise ValueError("Debe indicarse un responsable de revisión válido.")
    if not observacion or len(observacion.strip()) < 5:
        raise ValueError("Debe indicarse una observación de verificación detallada.")

    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM tabla_tarifaria WHERE id = ?", (tarifa_id,)).fetchone()
        if not row:
            raise ValueError(f"No existe tarifa con id={tarifa_id}.")

        if row["origen"] == "EJEMPLO":
            raise ValueError("No se permite aprobar tarifas con origen EJEMPLO.")

        comp = (row["componente"] or "").strip()
        unidad = (row["unidad"] or "").strip().lower()
        permitidas = UNIDADES_POR_CONCEPTO.get(comp)
        if permitidas and unidad not in permitidas:
            raise ValueError(
                f"Incompatibilidad dimensional: el componente '{comp}' no admite unidad '{row['unidad']}' (admitidas: {sorted(permitidas)})."
            )

        ref_final = (referencia_documental or row["referencia_documental"] or "").strip()
        ubi_final = (ubicacion_documental or row["ubicacion_documental"] or "").strip()
        sha_final = (documento_sha256 or row["documento_sha256"] or "").strip().lower()

        if archivo_respaldo:
            path_doc = Path(archivo_respaldo)
            if not path_doc.exists() or not path_doc.is_file():
                raise ValueError(f"El archivo respaldatorio no existe: {archivo_respaldo}")
            sha_calculado = hashlib.sha256(path_doc.read_bytes()).hexdigest()
            if sha_final and sha_final != sha_calculado:
                raise ValueError("El SHA-256 declarado no coincide con el hash real del archivo respaldatorio.")
            sha_final = sha_calculado

        if len(ref_final) < 5:
            raise ValueError("Referencia documental insuficiente para aprobar (indique resolución, anexo o cláusula).")
        if not _es_hash_hex_valido(sha_final):
            raise ValueError("documento_sha256 inválido o sintético (debe ser un digest SHA-256 hexadecimal real de 64 caracteres).")
        if len(ubi_final) < 3:
            raise ValueError("Ubicación documental insuficiente (indique página, tabla, fila o cláusula).")

        if not row["pais"] or not row["emisor"] or not row["clase_tarifaria"] or not row["nivel_subsidio"]:
            raise ValueError("Faltan atributos obligatorios de alcance (país, emisor, clase o subsidio).")
        if not row["valor"] or not row["unidad"] or not row["vigencia_desde"]:
            raise ValueError("Faltan valor, unidad o vigencia_desde comprobados.")

        ahora_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE tabla_tarifaria
            SET estado_validacion = 'APROBADA',
                referencia_documental = ?,
                documento_sha256 = ?,
                ubicacion_documental = ?,
                validada_por = ?,
                validada_en = ?,
                observacion_validacion = ?
            WHERE id = ?
            """,
            (ref_final, sha_final, ubi_final, responsable.strip(), ahora_iso, observacion.strip(), tarifa_id),
        )
        conn.commit()

    return {
        "ok": True,
        "tarifa_id": tarifa_id,
        "estado_validacion": "APROBADA",
        "validada_por": responsable.strip(),
        "validada_en": ahora_iso,
        "documento_sha256": sha_final,
        "referencia_documental": ref_final,
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Aprobación explícita de tarifa verificada contra documento oficial/contractual.")
    parser.add_argument("--id", type=int, required=True, help="ID de la fila en tabla_tarifaria")
    parser.add_argument("--responsable", required=True, help="Nombre del revisor")
    parser.add_argument("--observacion", required=True, help="Detalle de verificación de valor y vigencia")
    parser.add_argument("--referencia", default=None, help="Resolución, anexo, cuadro o cláusula")
    parser.add_argument("--documento-sha256", default=None, help="SHA-256 hexadecimal del documento respaldatorio")
    parser.add_argument("--archivo-respaldo", default=None, help="Ruta al archivo PDF/CSV oficial para verificar/calcular SHA-256 real")
    parser.add_argument("--ubicacion", default=None, help="Página, tabla, fila o cláusula")
    args = parser.parse_args()

    res = aprobar_tarifa(
        tarifa_id=args.id,
        responsable=args.responsable,
        observacion=args.observacion,
        referencia_documental=args.referencia,
        documento_sha256=args.documento_sha256,
        ubicacion_documental=args.ubicacion,
        archivo_respaldo=args.archivo_respaldo,
    )
    print("[OK] Tarifa aprobada:", res)
