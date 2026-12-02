from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import uuid
import fitz

from src.core.database import init_db, get_connection
from src.pipeline.runner import procesar_factura
from src.api.main import obtener_expediente, resumen_patrimonial_suministro
from src.reports.pdf_report import generar_informe_pericial_pdf
from scripts.aprobar_tarifa import aprobar_tarifa


def test_trazabilidad_reprocesamiento_y_texto_pdf(tmp_path, monkeypatch):
    db_test = tmp_path / "trazabilidad.sqlite"
    monkeypatch.setattr("src.core.database.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.pipeline.step5_verify.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.pipeline.runner.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.api.main.get_connection", lambda *_a, **_k: get_connection(db_test))
    init_db(db_test)

    pdfs = sorted(Path("tests/golden_set").glob("edenor_anon_02.pdf"))
    assert pdfs, "Se requiere edenor_anon_02.pdf en tests/golden_set"
    pdf_src = pdfs[0]

    # 1. Primera corrida sin tarifa aprobada -> AUDITORIA_INCOMPLETA
    f_inc, h_inc = procesar_factura(str(pdf_src), persistir_db=True, reprocesar=False)
    assert f_inc.extraccion.estado == "AUDITORIA_INCOMPLETA"

    pdf_inc_path = tmp_path / "informe_incompleto.pdf"
    generar_informe_pericial_pdf(f_inc, h_inc, str(pdf_inc_path))
    doc_inc = fitz.open(str(pdf_inc_path))
    txt_inc = "\n".join(p.get_text() for p in doc_inc)
    assert "AUDITORIA_INCOMPLETA" in txt_inc
    assert "Todos los controles aplicables y tarifas vigentes fueron contrastados" not in txt_inc

    # 2. Cargar y aprobar tarifas oficiales para el período y componentes de edenor_anon_02.pdf
    sha_doc = "c" * 64
    ahora = datetime.now(timezone.utc).isoformat()
    with get_connection(db_test) as conn:
        ids_tar = []
        for comp_nom, val_unit in [("cargo_fijo", "1.00"), ("energia_activa", "50.00")]:
            cur = conn.execute("""
                INSERT INTO tabla_tarifaria (
                    pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                    valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                    origen, estado_validacion, referencia_documental, documento_sha256, ubicacion_documental
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'kWh', ?, ?, 'https://enre.gob.ar', ?, 'OFICIAL', 'PENDIENTE', '', '', '')
            """, (
                f_inc.pais, f_inc.emisor.nombre, f_inc.era_regulatoria, f_inc.clase,
                f_inc.nivel_subsidio or "NIVEL 1", comp_nom, val_unit,
                f_inc.periodo.desde.isoformat(), f_inc.periodo.hasta.isoformat(), ahora
            ))
            ids_tar.append(cur.lastrowid)

    for tid in ids_tar:
        aprobar_tarifa(
            tid,
            responsable="Marcos",
            observacion="Aprobación verificada contra anexo oficial",
            referencia_documental="Res. ENRE 501/2025",
            documento_sha256=sha_doc,
            ubicacion_documental="Anexo I, Cuadro 1",
            db_path=db_test,
        )

    # 3. Reprocesar explícitamente el mismo PDF -> CON_DIFERENCIA sin duplicar histórico
    f_rev2, h_rev2 = procesar_factura(str(pdf_src), persistir_db=True, reprocesar=True)
    assert f_rev2.extraccion.estado == "CON_DIFERENCIA"
    assert len(h_rev2) >= 1

    # Recuperar desde API y verificar evidencias idénticas
    exp_api = obtener_expediente(f_rev2.extraccion.sha256_archivo)
    assert len(exp_api.hallazgos) == len(h_rev2)
    assert exp_api.hallazgos[0].evidencias[0]["referencia_documental"] == "Res. ENRE 501/2025"

    # Resumen patrimonial no duplica revisiones anteriores
    resumen = resumen_patrimonial_suministro(f_rev2.suministro.valor)
    assert resumen["comprobantes_auditados"] == 1

    # 4. Modificar tarifa después -> el expediente ya guardado conserva su evidencia original
    with get_connection(db_test) as conn:
        conn.execute("UPDATE tabla_tarifaria SET valor = '999.99' WHERE id = ?", (ids_tar[0],))
    exp_post_cambio = obtener_expediente(f_rev2.extraccion.sha256_archivo)
    assert Decimal(str(exp_post_cambio.hallazgos[0].evidencias[0]["valor_aplicado"])) == Decimal("1.00")

    # 5. Extraer texto del PDF pericial completo y verificar campos obligatorios + reactiva fuera del recupero
    h_con_reactiva = list(h_rev2) + [{
        "codigo_hallazgo": "H-007",
        "tipo_resultado": "GASTO_EVITABLE",
        "entra_subtotal_reclamable": False,
        "componente": "energia_reactiva",
        "importe_facturado": "450.00",
        "importe_esperado": "0.00",
        "diferencia": "450.00",
        "porcentaje_desvio": 100.0,
        "detalle_calculo": "Energía reactiva ARS 450.00",
        "evidencia_aplicada": "Comprobante",
    }]
    pdf_ok_path = tmp_path / "informe_completo.pdf"
    generar_informe_pericial_pdf(f_rev2, h_con_reactiva, str(pdf_ok_path))
    txt_ok = "\n".join(p.get_text() for p in fitz.open(str(pdf_ok_path)))

    assert "CON_DIFERENCIA" in txt_ok
    assert f_rev2.moneda in txt_ok
    assert h_rev2[0]["importe_esperado"] in txt_ok
    assert "Res. ENRE 501/2025" in txt_ok
    assert "pendiente de revisión para eventual reclamo" in txt_ok
    # El subtotal reclamable no incluye los 450.00 de reactiva
    subtotal_rec = sum(Decimal(h["diferencia"]) for h in h_rev2 if h["entra_subtotal_reclamable"])
    assert f"{subtotal_rec:,.2f}" in txt_ok
