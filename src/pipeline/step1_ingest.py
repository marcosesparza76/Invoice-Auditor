import hashlib
from pathlib import Path
from typing import Tuple, List
import pymupdf as fitz
import numpy as np

from src.pipeline.image_preprocessor import normalizar_imagen_para_ocr

_OCR_ENGINE = None
_OCR_BACKEND = None


def _get_paddle_ocr():
    """Carga perezosa del motor OCR (prioriza RapidOCR/ONNX para Python 3.14+ y cae a PaddleOCR)."""
    global _OCR_ENGINE, _OCR_BACKEND
    if _OCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _OCR_ENGINE = RapidOCR()
            _OCR_BACKEND = "rapidocr"
        except ImportError:
            from paddleocr import PaddleOCR
            _OCR_ENGINE = PaddleOCR(use_angle_cls=True, lang="es", show_log=False)
            _OCR_BACKEND = "paddleocr"
    return _OCR_ENGINE


def _reconstruir_lineas_desde_ocr(resultado_ocr: list) -> str:
    if not resultado_ocr:
        return ""

    items = []
    if _OCR_BACKEND == "rapidocr":
        for entry in resultado_ocr:
            bbox, texto, _conf = entry
            y_centro = sum(pt[1] for pt in bbox) / 4.0
            x_izq = min(pt[0] for pt in bbox)
            items.append((y_centro, x_izq, texto))
    else:
        if not resultado_ocr[0]:
            return ""
        for linea in resultado_ocr[0]:
            bbox, (texto, _conf) = linea
            y_centro = sum(pt[1] for pt in bbox) / 4.0
            x_izq = min(pt[0] for pt in bbox)
            items.append((y_centro, x_izq, texto))

    items.sort(key=lambda t: (t[0], t[1]))

    renglones: List[List[Tuple[float, str]]] = []
    tolerancia_y = 14.0

    for y, x, txt in items:
        if not renglones:
            renglones.append([(x, txt)])
            ultimo_y = y
            continue

        if abs(y - ultimo_y) <= tolerancia_y:
            renglones[-1].append((x, txt))
        else:
            renglones.append([(x, txt)])
            ultimo_y = y

    lineas_texto = []
    for fila in renglones:
        fila.sort(key=lambda item: item[0])
        lineas_texto.append(" ".join(txt for _, txt in fila))

    return "\n".join(lineas_texto)


def _ejecutar_ocr_sobre_imagen(img_bgr: np.ndarray) -> str:
    ocr = _get_paddle_ocr()
    if _OCR_BACKEND == "rapidocr":
        resultado, _ = ocr(img_bgr)
    else:
        resultado = ocr.ocr(img_bgr, cls=True)
    return _reconstruir_lineas_desde_ocr(resultado)


def ingestar_documento(file_path: str) -> Tuple[str, str, float, str]:
    path = Path(file_path)
    raw_bytes = path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    ext = path.suffix.lower()

    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        img_limpia, calidad = normalizar_imagen_para_ocr(raw_bytes)
        if not calidad.es_apta:
            raise ValueError(f"Foto rechazada por control de calidad: {calidad.motivo_rechazo}")

        texto_ocr = _ejecutar_ocr_sobre_imagen(img_limpia)
        return texto_ocr, sha256, 0.75, f"{_OCR_BACKEND}_foto"

    doc = fitz.open(stream=raw_bytes, filetype="pdf")
    texto_nativo = "\n".join(page.get_text("text") for page in doc)
    chars_por_pagina = len(texto_nativo.strip()) / max(len(doc), 1)

    if chars_por_pagina >= 150:
        return texto_nativo, sha256, 1.0, "pymupdf_nativo"

    textos_paginas_ocr = []
    for page in doc:
        pix = page.get_pixmap(dpi=250)
        img_bytes = pix.tobytes("png")
        img_limpia, calidad = normalizar_imagen_para_ocr(img_bytes)
        if not calidad.es_apta:
            raise ValueError(f"PDF escaneado ilegible: {calidad.motivo_rechazo}")
        textos_paginas_ocr.append(_ejecutar_ocr_sobre_imagen(img_limpia))

    return "\n".join(textos_paginas_ocr), sha256, 0.75, f"{_OCR_BACKEND}_pdf_escaneado"
