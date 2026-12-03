import hashlib
import re
from pathlib import Path
import cv2
import pymupdf as fitz

from src.pipeline.image_preprocessor import normalizar_imagen_para_ocr

SALT_ANONIMIZACION = "golden-set-deterministic-salt-2026"

ANCLAS_BLOQUE_TITULAR = ["sr/sra", "sr./sra.", "señor/a", "titular:", "cliente:", "apellido y nombre"]
ANCLAS_BLOQUE_DOMICILIO = ["domicilio de consumo", "dirección del suministro", "direccion del suministro", "domicilio suministro"]
ANCLAS_CUENTA_MEDIDOR = [
    r"(?:Cuenta|CUENTA N°:|Servicio n°|Usuario N°|Ref\.\s*Cliente:|Med\.\s*Nro\.:|Medidor\s*(?:Actual de LUZ )?N°:?)\s*([\d\s-]{4,16})"
]


def generar_numero_sintetico(valor_real: str) -> str:
    limpio = re.sub(r"\D", "", valor_real)
    digest = hashlib.sha256(f"{SALT_ANONIMIZACION}:{limpio}".encode("utf-8")).hexdigest()
    digitos_fake = str(int(digest[:16], 16)).ljust(len(limpio), "7")
    resultado, idx_dig = [], 0
    for char in valor_real:
        if char.isdigit():
            resultado.append(digitos_fake[idx_dig])
            idx_dig += 1
        else:
            resultado.append(char)
    return "".join(resultado)


def redactar_pdf_completo(input_path: Path, output_path: Path) -> None:
    doc = fitz.open(str(input_path))
    for page in doc:
        texto_pagina = page.get_text("text")
        texto_low = texto_pagina.lower()
        w_pag, h_pag = page.rect.width, page.rect.height

        # 1. Redacción espacial por ubicación del bloque destinatario según emisor
        if "edenor" in texto_low or "30-65511620-2" in texto_low:
            page.add_redact_annot(fitz.Rect(w_pag * 0.45, h_pag * 0.08, w_pag * 0.96, h_pag * 0.165), text="[TITULAR_ANON]", fill=(0, 0, 0))
        elif "genneia" in texto_low or "30-66523411-4" in texto_low:
            page.add_redact_annot(fitz.Rect(w_pag * 0.03, h_pag * 0.17, w_pag * 0.96, h_pag * 0.228), text="[CLIENTE_ANON]", fill=(0, 0, 0))
        elif "edea" in texto_low or "30-65511620" in texto_low or "san clemente" in texto_low or "mar del plata" in texto_low:
            # Bloque superior EDEA (Nombre del titular, calle y localidad bajo NÚMERO)
            page.add_redact_annot(fitz.Rect(w_pag * 0.435, h_pag * 0.053, w_pag * 0.565, h_pag * 0.088), text="[TITULAR_ANON]", fill=(0, 0, 0))
            page.add_redact_annot(fitz.Rect(w_pag * 0.02, h_pag * 0.068, w_pag * 0.42, h_pag * 0.098), text="[DOMICILIO_ANON]", fill=(0, 0, 0))
            # Talón inferior derecho (código de barras/identificador de pago)
            page.add_redact_annot(fitz.Rect(w_pag * 0.62, h_pag * 0.635, w_pag * 0.96, h_pag * 0.715), text="[TALON_ANON]", fill=(0, 0, 0))

        # 2. Redacción dinámica por anclas estructurales (Titular y Domicilio)
        if "genneia" not in texto_low:
          for ancla in ANCLAS_BLOQUE_TITULAR:
              for rect in page.search_for(ancla):
                  alto_l = max(rect.y1 - rect.y0, 10)
                  page.add_redact_annot(fitz.Rect(rect.x0 - 2, rect.y0, rect.x0 + 240, rect.y0 + alto_l * 4.5), text="[TITULAR_ANON]", fill=(0, 0, 0))

        # 3. Redacción de códigos de barras largos (14 a 60 dígitos) y órdenes de compra
        for codigo in set(re.findall(r"\b\d{14,60}\b", texto_pagina)):
            for rect in page.search_for(codigo):
                page.add_redact_annot(fitz.Rect(rect.x0, rect.y0 + 1, rect.x1, rect.y1 - 1), text="[ANON]", fill=(0, 0, 0))

        # 4. Sustitución sintética 1-a-1 de números detectados junto a etiquetas de cuenta/servicio/medidor
        ids_detectados = set()
        for patron in ANCLAS_CUENTA_MEDIDOR:
            for m in re.findall(patron, texto_pagina, re.IGNORECASE):
                val = m.strip()
                if len(re.sub(r"\D", "", val)) >= 4:
                    ids_detectados.add(val)

        for real_val in ids_detectados:
            fake_val = generar_numero_sintetico(real_val)
            for rect in page.search_for(real_val):
                page.add_redact_annot(fitz.Rect(rect.x0 - 2, rect.y0 - 2, rect.x1 + 35, rect.y1 + 4), text=fake_val, fill=(1, 1, 1), text_color=(0, 0, 0), fontsize=6)

        # 5. Redacción de zonas de QR inferiores
        page.add_redact_annot(fitz.Rect(350, 680, 580, 820), text="[QR_ANON]", fill=(0, 0, 0))
        page.add_redact_annot(fitz.Rect(15, 680, 160, 820), text="[QR_ANON]", fill=(0, 0, 0))
        page.apply_redactions()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path), garbage=4, deflate=True)
    doc.close()
def _recortar_documento_por_diseno(img_bgr):
    """Recorta los l?mites exteriores del dise?o de la p?gina principal (sin importar el color del papel)."""
    alto, ancho = img_bgr.shape[:2]
    area_total = float(ancho * alto)

    lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    bordes_l = cv2.Canny(cv2.GaussianBlur(l_ch, (5, 5), 0), 40, 120)
    bordes_a = cv2.Canny(cv2.GaussianBlur(a_ch, (5, 5), 0), 30, 90)
    bordes_b = cv2.Canny(cv2.GaussianBlur(b_ch, (5, 5), 0), 30, 90)
    bordes_color = cv2.bitwise_or(bordes_l, cv2.bitwise_or(bordes_a, bordes_b))

    kernel_perimetro = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25))
    perimetro_cerrado = cv2.morphologyEx(bordes_color, cv2.MORPH_CLOSE, kernel_perimetro)

    contornos, _ = cv2.findContours(perimetro_cerrado, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidatos = []
    for cnt in contornos:
        x, y, w, h = cv2.boundingRect(cnt)
        area = float(w * h)
        if area_total * 0.25 <= area <= area_total * 0.98 and w >= ancho * 0.55:
            candidatos.append((area, x, y, w, h))

    if candidatos:
        _, x, y, w, h = max(candidatos, key=lambda item: item)
        y_inicio = 0 if y < int(alto * 0.25) else y
        return img_bgr[y_inicio:y + h, x:x + w].copy()

    return img_bgr


def normalizar_y_redactar_imagen(input_path: Path, output_path: Path) -> None:
    import src.pipeline.step1_ingest as ingest_mod
    raw_bytes = input_path.read_bytes()
    img_limpia, calidad = normalizar_imagen_para_ocr(raw_bytes)

    img_hoja = _recortar_documento_por_diseno(img_limpia)
    alto, ancho = img_hoja.shape[:2]

    ocr = ingest_mod._get_paddle_ocr()
    cajas_sup = []
    if ingest_mod._OCR_BACKEND == "rapidocr":
        res, _ = ocr(img_hoja)
        if res:
            for bbox, texto, _ in res:
                xs = [x for x, _ in bbox]
                ys = [y for _, y in bbox]
                y0 = int(min(ys))
                if y0 < int(alto * 0.35):
                    cajas_sup.append({"x0": int(min(xs)), "y0": y0, "x1": int(max(xs)), "y1": int(max(ys)), "txt": str(texto).lower().strip()})
    else:
        res = ocr.ocr(img_hoja, cls=True)
        if res:
            for pagina in res:
                for bbox, info in pagina:
                    texto, _ = info
                    xs = [x for x, _ in bbox]
                    ys = [y for _, y in bbox]
                    y0 = int(min(ys))
                    if y0 < int(alto * 0.35):
                        cajas_sup.append({"x0": int(min(xs)), "y0": y0, "x1": int(max(xs)), "y1": int(max(ys)), "txt": str(texto).lower().strip()})

    texto_sup = " ".join(c["txt"] for c in cajas_sup)

    # 1. CALP Pinamar: recuadro del cliente entre encabezado de cooperativa y fila "Zona"
    if any(k in texto_sup for k in ("pinamar", "30-54572931", "agua y luz", "calp")):
        c_sr = [c for c in cajas_sup if "sr/sra" in c["txt"] or "sr." in c["txt"]]
        c_cuit = [c for c in cajas_sup if "30-54572931" in c["txt"] or "inicio de actividades" in c["txt"]]
        c_zona = [c for c in cajas_sup if "zona" in c["txt"]]
        c_der = [c for c in cajas_sup if "usuario" in c["txt"] or "servicio" in c["txt"]]

        y_top = (min(c["y0"] for c in c_sr) - 4) if c_sr else ((max(c["y1"] for c in c_cuit) + 6) if c_cuit else int(alto * 0.085))
        y_bot = (min(c["y0"] for c in c_zona) - 6) if c_zona else int(alto * 0.148)
        x_izq = (min(c["x0"] for c in c_zona) - 4) if c_zona else int(ancho * 0.025)
        x_der = (min(c["x0"] for c in c_der) - 10) if c_der else int(ancho * 0.562)

        if y_bot > y_top:
            cv2.rectangle(img_hoja, (max(0, x_izq), max(0, y_top)), (min(ancho, x_der), min(alto, y_bot)), (0, 0, 0), -1)
        # Dirección del Suministro debajo de Usuario N° / Servicio N°
        cv2.rectangle(img_hoja, (int(ancho * 0.31), int(alto * 0.238)), (int(ancho * 0.78), int(alto * 0.292)), (0, 0, 0), -1)

    # 2. EPE Santa Fe (Rosario): bloque a la derecha del logotipo EPE + rengl?n debajo de "Direcci?n del Suministro"
    elif any(k in texto_sup for k in ("santa fe", "30-54578816", "epe")):
        c_emisor = [c for c in cajas_sup if "30-54578816" in c["txt"] or "empresa provincial" in c["txt"]]
        c_sum = [c for c in cajas_sup if "suministro" in c["txt"]]
        c_cod_b = [c for c in cajas_sup if "cod n" in c["txt"] or c["txt"] == "b"]
        c_ger = [c for c in cajas_sup if c["txt"].startswith("ger")]

        y_top = (max(c["y1"] for c in c_emisor) - 3) if c_emisor else int(alto * 0.078)
        y_bot = (min(c["y0"] for c in c_sum) - 6) if c_sum else int(alto * 0.165)
        x_izq = (min(c["x0"] for c in c_emisor) - 2) if c_emisor else int(ancho * 0.21)
        x_der = (min(c["x0"] for c in c_cod_b) - 10) if c_cod_b else int(ancho * 0.54)

        if y_bot > y_top:
            cv2.rectangle(img_hoja, (max(0, x_izq), max(0, y_top)), (min(ancho, x_der), min(alto, y_bot)), (0, 0, 0), -1)

        # Rengl?n de domicilio debajo de "Direcci?n del Suministro" hasta encima de "Ger"
        if c_sum:
            y_dom_top = max(c["y1"] for c in c_sum) + 2
            y_dom_bot = (min(c["y0"] for c in c_ger) - 3) if c_ger else (y_dom_top + int(alto * 0.025))
            x_dom_izq = max(int(ancho * 0.02), min(c["x0"] for c in c_sum) - int(ancho * 0.14))
            x_dom_der = min(int(ancho * 0.43), max(c["x1"] for c in c_sum) + int(ancho * 0.12))
            if y_dom_bot > y_dom_top:
                cv2.rectangle(img_hoja, (max(0, x_dom_izq), max(0, y_dom_top)), (min(ancho, x_dom_der), min(alto, y_dom_bot)), (0, 0, 0), -1)

    # 3. Enel Brasil (Ampla): bloque destinatario (Nombre, Rua, CEP, CPF, UC)
    elif any(k in texto_sup for k in ("enel", "ampla", "33.050.071", "nota fiscal de energia")):
        cv2.rectangle(img_hoja, (int(ancho * 0.01), int(alto * 0.125)), (int(ancho * 0.56), int(alto * 0.258)), (0, 0, 0), -1)

    # 4. Edenor (PDF rasterizado o captura móvil): bloque destinatario superior + "Domicilio de Consumo" inferior derecho
    elif "edenor" in texto_sup or "30-65511620" in texto_sup or "s.e.:" in texto_sup or "correo: urbano" in texto_sup:
        c_correo = [c for c in cajas_sup if "urbano" in c["txt"] or "tarifa:" in c["txt"]]
        c_techo = [c for c in cajas_sup if "liquidaci" in c["txt"] or "datos del cliente" in c["txt"]]
        y_top = (max(c["y1"] for c in c_techo) + 2) if c_techo else int(alto * 0.06)
        y_bot = (min(c["y0"] for c in c_correo) - 4) if c_correo else int(alto * 0.225)
        if y_bot <= y_top:
            y_top, y_bot = int(alto * 0.08), int(alto * 0.225)
        cv2.rectangle(img_hoja, (int(ancho * 0.44), max(0, y_top)), (int(ancho * 0.96), min(alto, y_bot)), (0, 0, 0), -1)
        # Domicilio de Consumo en el cuadrante inferior derecho de capturas móviles Edenor
        cv2.rectangle(img_hoja, (int(ancho * 0.52), int(alto * 0.745)), (int(ancho * 0.96), int(alto * 0.835)), (0, 0, 0), -1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_path), img_hoja)
    print(f"   ? Dise?o recortado ({ancho}x{alto}) | apta={calidad.es_apta} | rescate={calidad.modo_rescate} | nitidez={calidad.nitidez_score}")


def procesar_carpeta(origen: str = "data/raw/originales", destino: str = "tests/golden_set") -> None:
    exts_validas = (".pdf", ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp", ".bmp")
    dir_origen, dir_destino = Path(origen), Path(destino)
    archivos = [f for f in dir_origen.iterdir() if f.is_file() and f.suffix.lower() in exts_validas]
    for viejo in dir_destino.iterdir():
        if viejo.is_file() and viejo.suffix.lower() in exts_validas:
            viejo.unlink()
    for idx, arch in enumerate(sorted(archivos), start=1):
        nombre_low = arch.name.lower()
        prefix = "edenor" if any(k in nombre_low for k in ("edenor", "ameghino", "virrey")) else (
            "genneia" if any(k in nombre_low for k in ("genneia", "energia enero")) else (
                "calp" if any(k in nombre_low for k in ("calp", "pinamar")) else ("epe" if any(k in nombre_low for k in ("epe", "rosario", "santafe")) else ("enel" if any(k in nombre_low for k in ("enel", "ampla", "buzios", "brasil")) else "edea"))
            )
        )
        out_file = dir_destino / f"{prefix}_anon_{idx:02d}{arch.suffix.lower()}"
        redactar_pdf_completo(arch, out_file) if arch.suffix.lower() == ".pdf" else normalizar_y_redactar_imagen(arch, out_file)
        print(f"? Procesada: {arch.name}  -->  {out_file.name}")


if __name__ == "__main__":
    procesar_carpeta()
