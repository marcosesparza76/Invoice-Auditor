import streamlit as st
from pathlib import Path
from src.core.database import init_db, seed_cuadros_ejemplo, get_connection
from src.pipeline.runner import procesar_factura

# Inicializar base y poblar Golden Set anonimizado si la instancia cloud arranca vacía
init_db()
seed_cuadros_ejemplo()
with get_connection() as conn:
    total = conn.execute("SELECT COUNT(*) FROM expedientes_auditoria").fetchone()[0]
    if total == 0:
        for pdf in sorted(Path("tests/golden_set").glob("*.pdf")):
            try:
                procesar_factura(str(pdf), persistir_db=True)
            except Exception:
                pass

# Cargar la consola principal
import src.ui.review_app  # noqa: F401
