from datetime import datetime, timezone
from decimal import Decimal
import uuid
import pytest

from src.core.schema import FacturaCanonica
from src.core.database import init_db, get_connection, seed_cuadros_ejemplo
from src.pipeline.step5_verify import auditar_normativa
from scripts.aprobar_tarifa import aprobar_tarifa


def _factura_eval(
    emisor="Distribuidora Evidencia S.A.",
    era="ar-decreto943-2026",
    clase="T1R",
    nivel_subsidio="N1",
    desde="2026-03-01",
    hasta="2026-03-31",
    dias=30,
    consumo=200,
    importe_energia="8000.00",
):
    return FacturaCanonica.model_validate({
        "pais": "AR",
        "era_regulatoria": era,
        "moneda": "ARS",
        "emisor": {"nombre": emisor, "cuit": "30-22222222-2", "tipo": "distribuidora"},
        "suministro": {"valor": f"SUM_{uuid.uuid4().hex[:8]}"},
        "numero_factura": f"0002-{uuid.uuid4().int % 10**8:08d}",
        "fecha_emision": desde,
        "fecha_vencimiento": hasta,
        "clase": clase,
        "nivel_subsidio": nivel_subsidio,
        "periodo": {"desde": desde, "hasta": hasta, "dias": dias},
        "lectura": {"tipo": "real", "anterior": 1000, "actual": 1200},
        "consumo_facturado_kwh": consumo,
        "componentes": [{"concepto": "energia_activa", "importe": importe_energia, "confianza": 0.99}],
        "totales": {"subtotal_energia": importe_energia, "subtotal_impuestos": "0.00", "total": importe_energia},
        "extraccion": {
            "adaptador": "test-evidencia",
            "version": "1.0",
            "sha256_archivo": uuid.uuid4().hex,
            "fecha_proceso": datetime.now(timezone.utc).isoformat(),
            "confianza": 0.99,
            "cierre_aritmetico": True,
            "delta": "0.00",
            "estado": "LEIDA",
        },
    })


def test_ciclo_aprobacion_y_reglas_evidencia(tmp_path, monkeypatch):
    db_test = tmp_path / "evidencia.sqlite"
    monkeypatch.setattr("src.core.database.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.pipeline.step5_verify.get_connection", lambda *_a, **_k: get_connection(db_test))
    init_db(db_test)
    seed_cuadros_ejemplo(db_test)
    sha_doc = "b" * 64

    # 1. Tarifa de ejemplo -> AUDITORIA_INCOMPLETA y no se permite aprobar EJEMPLO
    with get_connection(db_test) as conn:
        row_ej = conn.execute("SELECT id FROM tabla_tarifaria WHERE origen = 'EJEMPLO' LIMIT 1").fetchone()
    with pytest.raises(ValueError, match="EJEMPLO"):
        aprobar_tarifa(row_ej["id"], "Marcos", "Intento aprobar ejemplo", db_path=db_test)

    # 2. Tarifa pendiente -> AUDITORIA_INCOMPLETA
    with get_connection(db_test) as conn:
        cur = conn.execute("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion, referencia_documental, documento_sha256, ubicacion_documental
            ) VALUES (
                'AR', 'Distribuidora Evidencia S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'energia_activa',
                '40.00', 'kWh', '2026-03-01', '2026-03-31', 'https://oficial.test', '2026-03-01',
                'OFICIAL', 'PENDIENTE', '', '', ''
            )
        """)
        tid = cur.lastrowid
    _, est_pend, mot_pend = auditar_normativa(_factura_eval())
    assert est_pend == "AUDITORIA_INCOMPLETA" and "TARIFA_NO_APROBADA" in mot_pend

    # 3. Referencia documental insuficiente -> No se permite aprobación
    with pytest.raises(ValueError, match="Referencia documental"):
        aprobar_tarifa(tid, "Marcos", "Verificación incompleta", referencia_documental="abc", db_path=db_test)

    # Aprobar con evidencia documental completa
    aprobar_tarifa(
        tid,
        responsable="Marcos",
        observacion="Valor y vigencia comprobados contra anexo oficial",
        referencia_documental="Res. ENRE 120/2026",
        documento_sha256=sha_doc,
        ubicacion_documental="Anexo I, Tabla 2, Fila 4",
        db_path=db_test,
    )

    # 4. Subsidio requerido y desconocido -> AUDITORIA_INCOMPLETA
    _, est_sub, mot_sub = auditar_normativa(_factura_eval(nivel_subsidio=None))
    assert est_sub == "AUDITORIA_INCOMPLETA" and "SUBSIDIO_DESCONOCIDO" in mot_sub

    # 5. Vigencia parcial -> AUDITORIA_INCOMPLETA
    _, est_vig, mot_vig = auditar_normativa(_factura_eval(desde="2026-02-25", hasta="2026-03-25"))
    assert est_vig == "AUDITORIA_INCOMPLETA" and "COBERTURA_INCOMPLETA" in mot_vig

    # 6. Período incompatible con era -> AUDITORIA_INCOMPLETA
    _, est_era, mot_era = auditar_normativa(_factura_eval(era="ar-segmentacion-2022"))
    assert est_era == "AUDITORIA_INCOMPLETA" and "ERA_INCOMPATIBLE_CON_PERIODO" in mot_era

    # 7. Referencia aprobada, aplicable y cálculo correcto -> AUDITADA_LIMPIA
    h_ok, est_ok, _ = auditar_normativa(_factura_eval(consumo=200, importe_energia="8000.00"))
    assert est_ok == "AUDITADA_LIMPIA" and h_ok == []

    # 8. Referencia aprobada y sobreprecio conocido -> CON_DIFERENCIA con evidencia exacta
    h_dif, est_dif, _ = auditar_normativa(_factura_eval(consumo=200, importe_energia="9500.00"))
    assert est_dif == "CON_DIFERENCIA"
    assert len(h_dif) == 1
    assert Decimal(h_dif[0]["diferencia"]) == Decimal("1500.00")
    assert h_dif[0]["evidencias"][0]["referencia_documental"] == "Res. ENRE 120/2026"
    assert h_dif[0]["evidencias"][0]["documento_sha256"] == sha_doc

    # 9. Dos referencias aplicables ambiguas -> AUDITORIA_INCOMPLETA
    with get_connection(db_test) as conn:
        conn.execute("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion, referencia_documental, documento_sha256,
                ubicacion_documental, version, validada_por, validada_en
            ) VALUES (
                'AR', 'Distribuidora Evidencia S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'energia_activa',
                '42.00', 'kWh', '2026-03-01', '2026-03-31', 'https://oficial.test', '2026-03-01',
                'OFICIAL', 'APROBADA', 'Res. Duplicada', ?, 'Anexo IX', '1.1', 'Marcos', '2026-03-02T00:00:00+00:00'
            )
        """, (sha_doc,))
    _, est_amb, mot_amb = auditar_normativa(_factura_eval())
    assert est_amb == "AUDITORIA_INCOMPLETA" and "TARIFAS_AMBIGUAS" in mot_amb
