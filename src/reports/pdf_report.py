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


def _cargar_catalogo_hallazgos() -> Dict[str, Dict[str, Any]]:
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
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    catalogo = _cargar_catalogo_hallazgos()
    mon = factura.moneda

    doc = SimpleDocTemplate(
        str(out_file),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    styles = getSampleStyleSheet()
    style_title = ParagraphStyle("TitlePericial", parent=styles["Heading1"], fontSize=14.5, textColor=colors.HexColor("#0F2942"), spaceAfter=4)
    style_subtitle = ParagraphStyle("SubtitlePericial", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#52606D"), spaceAfter=8)
    style_h2 = ParagraphStyle("H2Pericial", parent=styles["Heading2"], fontSize=11, textColor=colors.HexColor("#0F2942"), spaceBefore=10, spaceAfter=5)
    style_h3 = ParagraphStyle("H3Pericial", parent=styles["Heading3"], fontSize=10, textColor=colors.HexColor("#102A43"), spaceBefore=8, spaceAfter=4)
    style_body = ParagraphStyle("BodyPericial", parent=styles["Normal"], fontSize=9.5, leading=13, textColor=colors.HexColor("#1F2933"))
    style_small = ParagraphStyle("SmallPericial", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#52606D"))

    story = []
    story.append(Paragraph("INFORME TÉCNICO DE AUDITORÍA TARIFARIA Y FACTURACIÓN ELÉCTRICA", style_title))
    fecha_emision_inf = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    story.append(Paragraph(f"Expediente Verificable · Emitido el {fecha_emision_inf} · Motor Invoice Auditor", style_subtitle))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0F2942")))
    story.append(Spacer(1, 4 * mm))

    # Estado de Auditoría y Motivo al comienzo del informe
    estado_aud = factura.extraccion.estado
    motivo_aud = factura.extraccion.motivo_estado or "Sin observaciones adicionales registradas."
    story.append(Paragraph(f"<b>ESTADO DE AUDITORÍA: {estado_aud}</b>", style_body))
    story.append(Paragraph(f"<b>Alcance y motivo:</b> {motivo_aud}", style_body))
    story.append(Spacer(1, 4 * mm))

    # 1. Identificación del Suministro y Trazabilidad
    story.append(Paragraph("1. IDENTIFICACIÓN DEL SUMINISTRO Y TRAZABILIDAD DE EVIDENCIA", style_h2))
    titular_txt = datos_reclamante.get("nombre", "[CONFIDENCIAL / ANONIMIZADO]") if datos_reclamante else "[CONFIDENCIAL / ANONIMIZADO]"
    cuenta_txt = datos_reclamante.get("cuenta", factura.suministro.valor) if datos_reclamante else factura.suministro.valor

    meta_data = [
        ["Distribuidora / Emisor:", f"{factura.emisor.nombre} (ID Fiscal: {factura.emisor.cuit or 'N/D'})"],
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
    story.append(Spacer(1, 4 * mm))

    # 2. Verificación Matemática (Cierre Aritmético)
    story.append(Paragraph("2. VERIFICACIÓN ARITMÉTICA DE LIQUIDACIÓN", style_h2))
    estado_cierre = "APROBADO (Cierre exacto)" if factura.extraccion.cierre_aritmetico else "CON DESVÍO ARITMÉTICO"
    story.append(Paragraph(f"Resultado del autotest matemático: <b>{estado_cierre}</b> (Diferencia detectada: {mon} {factura.extraccion.delta}).", style_body))
    story.append(Spacer(1, 3 * mm))

    comp_rows = [["Concepto Canónico", f"Importe Facturado ({mon})", "Confianza Extracción"]]
    for c in factura.componentes:
        comp_rows.append([c.concepto, f"{mon} {c.importe:,.2f}", f"{c.confianza * 100:.0f}%"])
    comp_rows.append(["TOTAL LIQUIDADO EN COMPROBANTE", f"{mon} {factura.totales.total:,.2f}", "100%"])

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
    story.append(Spacer(1, 4 * mm))

    # 3. Dictamen Normativo con Separación Estricta de Resultados
    story.append(Paragraph("3. DICTAMEN NORMATIVO Y CLASIFICACIÓN DE HALLAZGOS", style_h2))

    confirmados = [
        h for h in hallazgos
        if h.get("tipo_resultado") == "COBRO_INDEBIDO"
        and bool(h.get("entra_subtotal_reclamable")) is True
        and Decimal(str(h.get("diferencia", "0.00"))) > Decimal("0.00")
    ]
    evitables = [h for h in hallazgos if h.get("tipo_resultado") == "GASTO_EVITABLE"]
    indicios = [h for h in hallazgos if h.get("tipo_resultado") == "INDICIO_PENDIENTE"]

    def _render_bloque(titulo: str, items: List[Dict[str, Any]], vacio_txt: str, es_confirmado: bool = False) -> None:
        story.append(Paragraph(titulo, style_h3))
        if not items:
            story.append(Paragraph(vacio_txt, style_body))
            story.append(Spacer(1, 2 * mm))
            return
        for idx, h in enumerate(items, start=1):
            cod = h.get("codigo_hallazgo", "N/D")
            info_cat = catalogo.get(cod, {})
            nombre_h = info_cat.get("nombre", h.get("componente", "Observación Técnica"))
            evs_raw = h.get("evidencias") or []
            if isinstance(h.get("evidencias_json"), str):
                import json as _j
                try:
                    evs_raw = _j.loads(h["evidencias_json"])
                except Exception:
                    pass

            story.append(Paragraph(f"<b>#{idx} [{cod}] — {nombre_h} ({h.get('componente', '')})</b>", style_body))
            if es_confirmado:
                story.append(Paragraph(f"• <b>1. Importe facturado:</b> {mon} {h.get('importe_facturado', '0.00')}", style_body))
                story.append(Paragraph(f"• <b>2. Importe esperado:</b> {mon} {h.get('importe_esperado', '0.00')} (Diferencia: {mon} {h.get('diferencia', '0.00')})", style_body))
                story.append(Paragraph(f"• <b>3. Fórmula y cálculo:</b> {h.get('formula_calculo') or h['detalle_calculo']}", style_body))
                if evs_raw:
                    ev = evs_raw[0]
                    story.append(Paragraph(
                        f"• <b>4. Referencia documental:</b> {ev.get('referencia_documental')} (Origen: {ev.get('origen')} · SHA256: {str(ev.get('documento_sha256', ''))[:16]} · Validada por: {ev.get('validada_por')})",
                        style_body,
                    ))
                    story.append(Paragraph(
                        f"• <b>5. Vigencia y ubicación:</b> {ev.get('vigencia_desde')} a {ev.get('vigencia_hasta') or 'vigente'} · Ubicación: {ev.get('ubicacion_documental')}",
                        style_body,
                    ))
                else:
                    evidencia = h.get("evidencia_aplicada") or "Sin snapshot estructurado adjunto."
                    story.append(Paragraph(f"• <b>4-5. Respaldo:</b> {evidencia}", style_body))
                story.append(Paragraph(
                    "• <b>6. Límites y revisión:</b> Aplica exclusivamente al control tarifario del período indicado; "
                    "<b>pendiente de revisión para eventual reclamo</b>.",
                    style_body,
                ))
            else:
                evidencia = h.get("evidencia_aplicada") or info_cat.get("evidencia_minima", "Verificación documental del período.")
                story.append(Paragraph(f"• <b>Detalle técnico:</b> {h['detalle_calculo']}", style_body))
                story.append(Paragraph(f"• <b>Evidencia / alcance:</b> {evidencia}", style_body))
            story.append(Spacer(1, 2.5 * mm))

    _render_bloque(
        "3.1. Diferencias confirmadas potencialmente reclamables (COBRO_INDEBIDO)",
        confirmados,
        "No se registran diferencias confirmadas reclamables en este comprobante.",
        es_confirmado=True,
    )
    total_reclamable = sum((Decimal(str(h["diferencia"])) for h in confirmados), Decimal("0.00"))
    story.append(Paragraph(f"<b>SUBTOTAL RECLAMABLE DEMOSTRADO: {mon} {total_reclamable:,.2f}</b>", style_body))
    if confirmados:
        story.append(Paragraph("<i>Estado administrativo: pendiente de revisión para eventual reclamo.</i>", style_body))
    story.append(Spacer(1, 3 * mm))

    _render_bloque(
        "3.2. Gastos potencialmente evitables (GASTO_EVITABLE — No reclamables)",
        evitables,
        "No se detectaron gastos evitables por potencia o energía reactiva.",
    )
    _render_bloque(
        "3.3. Indicios y documentación pendiente (INDICIO_PENDIENTE — Sin monto asignado)",
        indicios,
        "No se registran indicios pendientes de conciliación documental.",
    )

    story.append(Spacer(1, 2 * mm))
    if estado_aud == "AUDITADA_LIMPIA" and not confirmados:
        story.append(Paragraph(
            "<b>CONCLUSIÓN DE AUDITORÍA:</b> Todos los controles aplicables y tarifas vigentes fueron contrastados "
            "sin hallar diferencias materiales.",
            style_body,
        ))
    elif estado_aud == "EN_REVISION":
        story.append(Paragraph(
            "<b>CONCLUSIÓN DE AUDITORÍA:</b> El comprobante requiere revisión técnica previa (cierre aritmético o "
            "confianza de extracción insuficiente) antes de emitir veredicto económico.",
            style_body,
        ))
    elif estado_aud == "AUDITORIA_INCOMPLETA":
        story.append(Paragraph(
            f"<b>CONCLUSIÓN DE AUDITORÍA:</b> Auditoría incompleta ({motivo_aud}). No corresponde emitir "
            "veredicto limpio hasta incorporar la evidencia normativa o contractual faltante.",
            style_body,
        ))

    story.append(Spacer(1, 6 * mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#BCCCDC")))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        "NOTA METODOLÓGICA: Informe generado mediante verificación determinística. Únicamente los ítems "
        "clasificados como COBRO_INDEBIDO con evidencia completa integran el subtotal reclamable. Los gastos "
        "evitables e indicios se informan por separado y requieren evaluación técnica o documental adicional.",
        style_small,
    ))

    doc.build(story)
    return out_file
