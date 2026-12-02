import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

st.set_page_config(
    page_title="Invoice Auditor · Consola Ejecutiva & KPIs",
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


errores_boot = bootstrap_cloud_db()
if errores_boot:
    with st.sidebar:
        st.warning(f"Avisos en precarga inicial ({len(errores_boot)}):")
        for err in errores_boot[:5]:
            st.caption(err)

from src.ui.review_app import render_app

render_app(page_configured=True)
