from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import List, Dict, Any, Optional
import yaml

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)

from src.core.schema import FacturaCanonica


def _cargar_catalogo_hallazgos() -> Dict[str, Dict[str, str]]:
    path = Path("config/catalogo_hallazgos.yaml")
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {h["codigo"]: h for h in data.get("hallazgos", [])}


def generar_informe_pericial_pdf(
    factura: FacturaCanonica,
    hallazgos: List[Dict[str, Any]],
    output_path: str,
    datos_reclamante: Optional[Dict[str, str]] = None,
) -> Path:
    """
    Genera un dictamen técnico-tarifario formal en PDF listo para adjuntar a un reclamo
    administrativo ante la distribuidora o el ente regulador (ENRE / OCEBA / ANEEL / CNMC).
    
    `datos_reclamante` es opcional (ej. {"nombre": "...", "documento": "...", "cuenta": "..."})
    para cuando el usuario desee des-anonimizar su propia copia antes de presentarla.
    """
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    catalogo = _cargar_catalogo_hallazgos()

    doc = SimpleDocTemplate(
        str(out_file),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    styles = getSampleStyleSheet()
    style_title = ParagraphStyle(
        "TitlePericial",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0F2942"),
        spaceAfter=4,
    )
    style_subtitle = ParagraphStyle(
        "SubtitlePericial",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#52606D"),
        spaceAfter=10,
    )
    style_h2 = ParagraphStyle(
        "H2Pericial",
        parent=styles["Heading2"],
        fontSize=11,
        textColor=colors.HexColor("#0F2942"),
        spaceBefore=12,
        spaceAfter=6,
    )
    style_body = ParagraphStyle(
        "BodyPericial",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1F2933"),
    )
    style_small = ParagraphStyle(
        "SmallPericial",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#52606D"),
    )

    story = []

    # 1. Encabezado Institucional
    story.append(Paragraph("INFORME TÉCNICO DE AUDITORÍA TARIFARIA Y FACTURACIÓN ELÉCTRICA", style_title))
    fecha_emision_inf = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    story.append(
        Paragraph(
            f"Expediente Verificable · Emitido el {fecha_emision_inf} · Motor Invoice Auditor v0.1",
            style_subtitle,
        )
    )
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0F2942")))
    story.append(Spacer(1, 6 * mm))

    # 2. Identificación del Suministro y Protocolo de Evidencia (§5.6)
    story.append(Paragraph("1. IDENTIFICACIÓN DEL SUMINISTRO Y TRAZABILIDAD DE EVIDENCIA", style_h2))

    titular_txt = datos_reclamante.get("nombre", "[CONFIDENCIAL / ANONIMIZADO]") if datos_reclamante else "[CONFIDENCIAL / ANONIMIZADO]"
    cuenta_txt = datos_reclamante.get("cuenta", factura.suministro.valor) if datos_reclamante else factura.suministro.valor

    meta_data = [
        ["Distribuidora / Emisor:", f"{factura.emisor.nombre} (CUIT: {factura.emisor.cuit or 'N/D'})"],
        ["Titular / Cuenta:", f"{titular_txt} · Suministro: {cuenta_txt}"],
        ["Comprobante Auditado:", f"N° {factura.numero_factura} (Emisión: {factura.fecha_emision} · Vto: {factura.fecha_vencimiento})"],
        ["Período y Tarifa:", f"{factura.periodo.desde} al {factura.periodo.hasta} ({factura.periodo.dias} días) · Tarifa {factura.clase}"],
        ["Consumo Registrado:", f"{factura.consumo_facturado_kwh or 0} kWh facturados (Lecturas: {factura.lectura.anterior} -> {factura.lectura.actual})"],
        ["Era Regulatoria:", factura.era_regulatoria],
        ["Adaptador Utilizado:", f"{factura.extraccion.adaptador} (v{factura.extraccion.version}) · Confianza: {factura.extraccion.confianza * 100:.1f}%"],
        ["Hash SHA-256 Original:", factura.extraccion.sha256_archivo],
    ]

    t_meta = Table(meta_data, colWidths=[48 * mm, 126 * mm])
    t_meta.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#334E68")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D9E2EC")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F0F4F8")),
    ]))
    story.append(t_meta)
    story.append(Spacer(1, 5 * mm))

    # 3. Verificación Matemática (Cierre Aritmético)
    story.append(Paragraph("2. VERIFICACIÓN ARITMÉTICA DE LIQUIDACIÓN", style_h2))
    estado_cierre = "APROBADO (Cierre exacto)" if factura.extraccion.cierre_aritmetico else "CON DESVÍO ARITMÉTICO"
    story.append(
        Paragraph(
            f"Resultado del autotest matemático: <b>{estado_cierre}</b> (Diferencia detectada: $ {factura.extraccion.delta}).",
            style_body,
        )
    )
    story.append(Spacer(1, 3 * mm))

    comp_rows = [["Concepto Canónico", "Importe Facturado ($)", "Confianza Extracción"]]
    for c in factura.componentes:
        comp_rows.append([
            c.concepto,
            f"$ {c.importe:,.2f}",
            f"{c.confianza * 100:.0f}%",
        ])
    comp_rows.append(["TOTAL LIQUIDADO EN COMPROBANTE", f"$ {factura.totales.total:,.2f}", "100%"])

    t_comp = Table(comp_rows, colWidths=[94 * mm, 45 * mm, 35 * mm])
    t_comp.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2942")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BCCCDC")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E6FFFA")),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t_comp)
    story.append(Spacer(1, 5 * mm))

    # 4. Dictamen Normativo y Hallazgos Detectados
    story.append(Paragraph("3. DICTAMEN NORMATIVO Y HALLAZGOS DE AUDITORÍA", style_h2))

    if not hallazgos:
        story.append(
            Paragraph(
                "No se detectaron desvíos respecto de los cuadros tarifarios homologados vigentes ni cargos "
                "irregulares durante el período auditado. La facturación resulta consistente con la normativa aplicable.",
                style_body,
            )
        )
    else:
        total_reclamable = Decimal("0.00")
        for idx, h in enumerate(hallazgos, start=1):
            cod = h.get("codigo_hallazgo", "H-004")
            info_cat = catalogo.get(cod, {})
            nombre_hallazgo = info_cat.get("nombre", "Discrepancia Tarifaria")
            accion = info_cat.get("accion_sugerida", "Solicitar revisión y refacturación ante la distribuidora.")
            dif = Decimal(str(h.get("diferencia", "0.00")))
            if dif > 0:
                total_reclamable += dif

            story.append(
                Paragraph(
                    f"<b>Hallazgo #{idx} [{cod}] — {nombre_hallazgo}</b>",
                    style_body,
                )
            )
            story.append(Paragraph(f"• <b>Detalle técnico:</b> {h['detalle_calculo']}", style_body))
            story.append(Paragraph(f"• <b>Acción regulatoria recomendada:</b> {accion}", style_body))
            story.append(Spacer(1, 3 * mm))

        if total_reclamable > Decimal("0.00"):
            story.append(
                Paragraph(
                    f"<b>MONTO TOTAL SUJETO A REINTEGRO / REFACTURACIÓN: $ {total_reclamable:,.2f}</b>",
                    style_body,
                )
            )

    story.append(Spacer(1, 8 * mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#BCCCDC")))
    story.append(Spacer(1, 3 * mm))

    # 5. Pie Legal y Derechos del Usuario (Reglamento de Suministro / Ley 24.240)
    story.append(
        Paragraph(
            "NOTA METODOLÓGICA Y MARCO LEGAL: El presente informe fue generado mediante verificación determinística "
            "cruzando los conceptos liquidados contra las resoluciones tarifarias vigentes para cada tramo del período "
            "facturado (prorrateo diario). De conformidad con el Reglamento de Suministro de Energía Eléctrica y la "
            "Ley N° 24.240 de Defensa del Consumidor (Art. 25 y 31), el usuario tiene derecho a exigir la refacturación "
            "y devolución de sumas percibidas indebidamente con más sus intereses y penalidades correspondientes. "
            "Ante falta de respuesta satisfactoria de la distribuidora, el usuario podrá elevar el reclamo ante el "
            "Ente Regulador competente (ENRE / OCEBA).",
            style_small,
        )
    )

    doc.build(story)
    return out_file
