import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

st.set_page_config(
    page_title="Invoice Auditor · Piloto de Auditoría Eléctrica",
    page_icon="⚡",
    layout="wide",
)

from src.core.database import init_db, seed_cuadros_ejemplo, get_connection
from src.pipeline.runner import procesar_factura


@st.cache_resource
def bootstrap_cloud_db() -> list[str]:
    init_db()
    seed_cuadros_ejemplo()
    errores: list[str] = []
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM expedientes_auditoria").fetchone()[0]
        if total == 0:
            for pdf in sorted(Path("tests/golden_set").glob("*.pdf")):
                try:
                    procesar_factura(str(pdf), persistir_db=True)
                except Exception as exc:
                    errores.append(f"{pdf.name}: {exc}")
    return errores


bootstrap_cloud_db()

admin_secret = (os.getenv("INVOICE_ADMIN_TOKEN") or st.secrets.get("INVOICE_ADMIN_TOKEN", "") if hasattr(st, "secrets") else os.getenv("INVOICE_ADMIN_TOKEN", "")).strip()

with st.sidebar:
    st.markdown("### ⚡ Invoice Auditor · Piloto")
    st.caption("Diagnóstico aritmético y tarifario gratuito. Tus archivos no se almacenan.")
    with st.expander("🔐 Acceso Auditor (Consola)", expanded=False):
        token_ingresado = st.text_input("Token administrativo", type="password", key="pilot_admin_tok")
        modo_auditor = bool(admin_secret and token_ingresado and token_ingresado.strip() == admin_secret)
        if token_ingresado and not modo_auditor:
            st.error("Token inválido o no configurado.")

if modo_auditor:
    os.environ['INVOICE_ADMIN_TOKEN'] = admin_secret
    from src.ui.review_app import render_app
    render_app(page_configured=True)
else:
    from src.ui.landing_upload import render_landing
    render_landing(page_configured=True)
