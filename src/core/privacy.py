import hashlib
import os
import re
from typing import Dict, Any
import fitz  # PyMuPDF

_DEFAULT_DEV_SALT = "dev-salt-cambiar-en-prod"
PRIVACY_SALT = os.getenv("INVOICE_PRIVACY_SALT", _DEFAULT_DEV_SALT)

if os.getenv("INVOICE_ENV", "development").lower() == "production" and (
    not PRIVACY_SALT or PRIVACY_SALT == _DEFAULT_DEV_SALT
):
    raise RuntimeError(
        "Seguridad crítica: INVOICE_PRIVACY_SALT debe configurarse con un secreto único en producción."
    )


def seudonimizar_id(valor: str) -> str:
    """Genera un ID consistente pero irreversible para agrupar facturas del mismo suministro."""
    if not valor:
        return "ANON_DESCONOCIDO"
    digest = hashlib.sha256(f"{PRIVACY_SALT}:{valor.strip()}".encode("utf-8")).hexdigest()
    return f"SUM_{digest[:12].upper()}"


def anonimizar_texto_crudo(texto: str, datos_sensibles: list[str] = None) -> str:
    """Limpia DNI, CUIT, CPF, códigos de barras y cadenas sensibles explícitas del texto."""
    limpio = texto
    limpio = re.sub(r"\b\d{2}-\d{7,8}-\d\b", "**-********-*", limpio)
    limpio = re.sub(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", "***.***.***-**", limpio)
    limpio = re.sub(r"\b\d{14,60}\b", "[CODIGO_PAGO_ANONIMIZADO]", limpio)

    if datos_sensibles:
        for dato in datos_sensibles:
            if dato and len(dato.strip()) > 3:
                limpio = re.sub(re.escape(dato.strip()), "[DATO_ANONIMIZADO]", limpio, flags=re.IGNORECASE)
    return limpio


def redactar_pdf_fisico(input_bytes: bytes, terminos_a_borrar: list[str]) -> bytes:
    """Aplica redacción destructiva real (PyMuPDF redactions) sobre el PDF."""
    doc = fitz.open(stream=input_bytes, filetype="pdf")
    for page in doc:
        for termino in terminos_a_borrar:
            if not termino or len(termino.strip()) < 3:
                continue
            areas = page.search_for(termino.strip())
            for rect in areas:
                page.add_redact_annot(rect, text="[ANON]", fill=(0, 0, 0))
        page.apply_redactions()

    return doc.tobytes(garbage=4, deflate=True)


def anonimizar_factura_dict(factura_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Asegura que el objeto canónico exportado no contenga PII."""
    data = factura_dict.copy()
    if "suministro" in data and "valor" in data["suministro"]:
        data["suministro"]["valor"] = seudonimizar_id(data["suministro"]["valor"])
    if "titular" in data:
        data["titular"] = {"nombre": "[TITULAR_ANONIMIZADO]", "documento": "***"}
    return data
