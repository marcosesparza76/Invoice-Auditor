from dataclasses import dataclass
from typing import Tuple, Optional
import cv2
import numpy as np


@dataclass
class CalidadImagenResult:
    es_apta: bool
    nitidez_score: float
    densidad_tinta: float
    resolucion: Tuple[int, int]
    modo_rescate: bool = False
    motivo_rechazo: Optional[str] = None


def evaluar_calidad_imagen(img_bgr: np.ndarray) -> CalidadImagenResult:
    """
    Evalúa resolución, nitidez (Varianza del Laplaciano) y densidad de tinta (Otsu).
    - Estándar (>= 1100px): exige nitidez >= 55.0.
    - Modo Rescate (700px a 1099px, típica foto comprimida de chat): exige nitidez >= 65.0.
    - < 700px: rechazo inmediato por pérdida irreversible de decimales.
    """
    alto, ancho = img_bgr.shape[:2]
    lado_menor = min(ancho, alto)

    if lado_menor < 700:
        return CalidadImagenResult(
            es_apta=False,
            nitidez_score=0.0,
            densidad_tinta=0.0,
            resolucion=(ancho, alto),
            modo_rescate=False,
            motivo_rechazo=(
                f"Resolución insuficiente ({ancho}x{alto}px). "
                "Envíe el PDF original o una foto más nítida (mínimo 700px de ancho)."
            ),
        )

    es_rescate = lado_menor < 1100
    umbral_nitidez = 65.0 if es_rescate else 55.0

    gris = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

    # 1. Nitidez mediante Varianza del Laplaciano
    nitidez = float(cv2.Laplacian(gris, cv2.CV_64F).var())
    if nitidez < umbral_nitidez:
        return CalidadImagenResult(
            es_apta=False,
            nitidez_score=round(nitidez, 2),
            densidad_tinta=0.0,
            resolucion=(ancho, alto),
            modo_rescate=es_rescate,
            motivo_rechazo=(
                f"Imagen borrosa o desenfocada (nitidez={nitidez:.1f} < {umbral_nitidez}). "
                "Apoye la factura sobre una superficie plana con buena luz y active el modo HD."
            ),
        )

    # 2. Densidad de tinta (proporción de píxeles oscuros tras umbralizado Otsu)
    _, binaria = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    densidad = float(np.count_nonzero(binaria)) / float(binaria.size)

    if densidad < 0.015:
        return CalidadImagenResult(
            es_apta=False,
            nitidez_score=round(nitidez, 2),
            densidad_tinta=round(densidad, 4),
            resolucion=(ancho, alto),
            modo_rescate=es_rescate,
            motivo_rechazo="Imagen casi en blanco o con contraste extremadamente bajo.",
        )

    return CalidadImagenResult(
        es_apta=True,
        nitidez_score=round(nitidez, 2),
        densidad_tinta=round(densidad, 4),
        resolucion=(ancho, alto),
        modo_rescate=es_rescate,
    )


def _enderezar_imagen(gris: np.ndarray) -> np.ndarray:
    """Corrige inclinación (deskew) de hasta ±15 grados para alinear renglones de tabla."""
    _, thresh = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 500:
        return gris

    angulo = cv2.minAreaRect(coords)[-1]
    if angulo < -45:
        angulo = -(90 + angulo)
    else:
        angulo = -angulo

    if abs(angulo) < 0.4 or abs(angulo) > 15.0:
        return gris

    alto, ancho = gris.shape[:2]
    centro = (ancho // 2, alto // 2)
    matriz = cv2.getRotationMatrix2D(centro, angulo, 1.0)
    return cv2.warpAffine(
        gris, matriz, (ancho, alto), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def _aplicar_enfoque_unsharp(gris: np.ndarray) -> np.ndarray:
    """Realza bordes de dígitos pequeños y separadores decimales mediante Unsharp Mask."""
    desenfoque = cv2.GaussianBlur(gris, (0, 0), sigmaX=1.5)
    return cv2.addWeighted(gris, 1.5, desenfoque, -0.5, 0)


def normalizar_imagen_para_ocr(image_bytes: bytes) -> Tuple[np.ndarray, CalidadImagenResult]:
    """
    Pipeline completo de limpieza para fotos de celular (estándar y modo rescate):
    Decodificación -> Control de calidad/densidad -> Escalado 2000px ->
    Denoise -> CLAHE -> Enfoque Unsharp -> Deskew.
    """
    nparr = np.frombuffer(image_bytes, np.uint8)
    img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise ValueError("No se pudo decodificar la imagen enviada.")

    calidad = evaluar_calidad_imagen(img_bgr)
    if not calidad.es_apta:
        return img_bgr, calidad

    # Escalar el ancho a 2000px para recuperar legibilidad de puntos y comas decimales
    alto, ancho = img_bgr.shape[:2]
    if ancho < 2000:
        escala = 2000.0 / ancho
        img_bgr = cv2.resize(
            img_bgr, (int(ancho * escala), int(alto * escala)), interpolation=cv2.INTER_CUBIC
        )

    gris = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

    # 1. Reducción de ruido de sensor/compresión JPEG
    h_denoise = 8 if calidad.modo_rescate else 10
    sin_ruido = cv2.fastNlMeansDenoising(gris, None, h=h_denoise, templateWindowSize=7, searchWindowSize=21)

    # 2. Ecualización adaptativa de contraste (elimina sombras de celular)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    contraste_ok = clahe.apply(sin_ruido)

    # 3. Enfoque de bordes para dígitos pequeños (crítico en modo rescate)
    enfocada = _aplicar_enfoque_unsharp(contraste_ok) if calidad.modo_rescate else contraste_ok

    # 4. Enderezado de renglones
    enderezada = _enderezar_imagen(enfocada)

    img_limpia_bgr = cv2.cvtColor(enderezada, cv2.COLOR_GRAY2BGR)
    return img_limpia_bgr, calidad
