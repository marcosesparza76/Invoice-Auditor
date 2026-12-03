import sys
from pathlib import Path as _RootPath
_ROOT = str(_RootPath(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import streamlit as st

from src.pipeline.runner import procesar_factura
from src.core.privacy import anonimizar_factura_dict
from src.core.database import registrar_telemetria_piloto

def render_landing(page_configured: bool = False) -> None:
    if not page_configured:
        st.set_page_config(
            page_title="Auditoría Eléctrica Gratuita · ¿Te cobran bien la luz?",
            page_icon="⚡",
            layout="centered",
        )


    st.title("⚡ ¿Querés saber si te están cobrando bien la luz?")
    st.markdown(
        "Recibimos tu factura eléctrica en **PDF**, hacemos el control aritmético y normativo inicial "
        "y te indicamos si hay diferencias demostrables o documentación pendiente."
    )

    with st.container(border=True):
        col1, col2 = st.columns(2)
        jurisdiccion = col1.selectbox(
            "Provincia / País",
            ["Buenos Aires / CABA (AR)", "Córdoba (AR)", "Santa Fe (AR)", "Mendoza (AR)", "Otra provincia (AR)", "Brasil", "España"]
        )
        caso_especial = col2.multiselect(
            "¿Tu factura tiene alguna particularidad? (Opcional)",
            [
                "Tarifa Social / Subsidio",
                "Deuda anterior / Plan de pagos",
                "Nota de crédito / Refacturación",
                "Lectura estimada",
                "Generación distribuida / Paneles solares",
                "Comercio / Industria"
            ]
        )

        uploaded_file = st.file_uploader("Seleccioná tu factura (PDF digital o captura JPG/PNG, máx. 10 MB)", type=["pdf", "jpg", "jpeg", "png", "webp"])
        acepta_terminos = st.checkbox(
            "Consiento expresamente el procesamiento anonimizado de este documento. "
            "El archivo original se descarta inmediatamente tras el análisis y solo se conserva la serie técnica seudonimizada (borrado a pedido disponible).",
            value=False
        )

    if not uploaded_file:
        st.caption("🔒 Privacidad por diseño (Ley 25.326 / LGPD / GDPR): no conservamos el PDF original; solo retenemos datos técnicos seudonimizados.")
        st.stop()

    if not acepta_terminos:
        st.warning("Para continuar, debés marcar explícitamente la casilla de consentimiento.")
        st.stop()

    raw_bytes = uploaded_file.read()
    if len(raw_bytes) > 10 * 1024 * 1024:
        st.error("El archivo supera el límite máximo permitido de 10 MB.")
        st.stop()
    ext_subida = Path(uploaded_file.name).suffix.lower() or ".pdf"
    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    campaign_dir = Path("data/incoming_campaign")
    campaign_dir.mkdir(parents=True, exist_ok=True)
    meta_path = campaign_dir / f"{sha256[:16]}.json"

    temp_path = Path(f"data/raw/.tmp_web_{sha256[:12]}{ext_subida}")
    temp_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path.write_bytes(raw_bytes)

    try:
        with st.spinner("Auditando conceptos, impuestos y cuadro tarifario..."):
            factura, hallazgos = procesar_factura(str(temp_path), persistir_db=True)
            factura_anon = anonimizar_factura_dict(factura.model_dump(mode="json"))

        total = Decimal(str(factura_anon["totales"]["total"]))
        sub_energia = Decimal(str(factura_anon["totales"]["subtotal_energia"] or 0))
        impuestos_y_tasas = total - sub_energia
        pct_impuestos = (impuestos_y_tasas / total * 100) if total > 0 else Decimal("0")

        m1, m2, m3 = st.columns(3)
        m1.metric("Total Facturado", f"{factura_anon['moneda']} {total:,.2f}")
        m2.metric("Energía Pura", f"{factura_anon['moneda']} {sub_energia:,.2f}")
        m3.metric("Impuestos y Tasas", f"{factura_anon['moneda']} {impuestos_y_tasas:,.2f}", delta=f"{pct_impuestos:.1f}% del total", delta_color="inverse")

        estado_aud = factura_anon["extraccion"]["estado"]
        motivo_aud = factura_anon["extraccion"].get("motivo_estado") or ""

        if factura_anon["extraccion"]["cierre_aritmetico"]:
            st.info("🧮 **Control Matemático:** La suma de todos los cargos e impuestos coincide exactamente con el total a pagar.")
        else:
            st.warning("🧮 **Control Matemático:** Detectamos una diferencia entre el detalle de ítems y el total. El caso pasó a revisión técnica.")

        st.subheader(f"🔍 Estado de Auditoría: `{estado_aud}`")
        if motivo_aud:
            st.caption(motivo_aud)

        from decimal import Decimal as _Dec
        cobrables = [
            h for h in hallazgos
            if h.get("tipo_resultado") == "COBRO_INDEBIDO"
            and bool(h.get("entra_subtotal_reclamable")) is True
            and _Dec(str(h.get("diferencia", "0.00"))) > _Dec("0.00")
        ]
        evitables = [h for h in hallazgos if h.get("tipo_resultado") == "GASTO_EVITABLE"]
        indicios = [h for h in hallazgos if h.get("tipo_resultado") == "INDICIO_PENDIENTE"]

        if cobrables:
            st.markdown("#### 🚨 Cobros Indebidos Demostrados (Reclamables)")
            for h in cobrables:
                st.error(f"**{h['codigo_hallazgo']}** · {h['detalle_calculo']}")

        if evitables:
            st.markdown("#### 💡 Gastos Evitables (Ahorro Futuro — No Reclamables)")
            for h in evitables:
                st.warning(f"**{h['codigo_hallazgo']}** · {h['detalle_calculo']}")

        if indicios:
            st.markdown("#### 🔎 Indicios Pendientes (Requieren Documentación o Lectura Real)")
            for h in indicios:
                st.info(f"**{h['codigo_hallazgo']}** · {h['detalle_calculo']}")

        if not hallazgos:
            if estado_aud == "AUDITADA_LIMPIA":
                st.success("✅ **AUDITADA_LIMPIA:** Todos los controles aplicables se completaron y no arrojaron diferencias.")
            else:
                st.warning("⚠️ **AUDITORIA_INCOMPLETA:** La factura cierra matemáticamente, pero falta cuadro tarifario oficial o contrato para emitir veredicto normativo.")

        registrar_telemetria_piloto(
            canal="portal_web",
            jurisdiccion=jurisdiccion,
            extension=ext_subida,
            tamano_bytes=len(raw_bytes),
            emisor_detectado=factura_anon["emisor"]["nombre"],
            adaptador_usado=factura_anon["extraccion"]["adaptador"],
            confianza=factura_anon["extraccion"]["confianza"],
            cierre_aritmetico=factura_anon["extraccion"]["cierre_aritmetico"],
            estado_resultado=estado_aud,
            detalle_tecnico=motivo_aud,
        )

    except ValueError as _err_piloto:
        registrar_telemetria_piloto(
            canal="portal_web",
            jurisdiccion=jurisdiccion,
            extension=ext_subida,
            tamano_bytes=len(raw_bytes),
            emisor_detectado="NO_RECONOCIDO",
            estado_resultado="EMISOR_SIN_ADAPTADOR",
            detalle_tecnico=str(_err_piloto),
        )

        st.info(
            "📥 **Distribuidora aún no incorporada al catálogo.** Por privacidad, el archivo original fue descartado "
            "y se registró la solicitud técnica para incorporar su cuadro tarifario."
        )
    finally:
        if temp_path.exists():
            temp_path.unlink()

if __name__ == "__main__":
    render_landing(page_configured=False)

