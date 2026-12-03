from datetime import datetime, timezone
import uuid

from src.core.schema import FacturaCanonica
from src.core.database import init_db, get_connection
from src.pipeline.step5_verify import auditar_normativa
from src.api.main import obtener_expediente
from src.reports.pdf_report import generar_informe_pericial_pdf


def _factura_mock(
    emisor_nombre="Distribuidora Test S.A.",
    emisor_tipo="distribuidora",
    clase="T1R",
    nivel_subsidio="N1",
    desde="2026-01-01",
    hasta="2026-01-31",
    dias=30,
    consumo=200,
    componentes=None,
    cierre_ok=True,
    confianza=0.98,
    estado="LEIDA",
    total="10000.00",
    sum_id=None,
):
    if componentes is None:
        componentes = [{"concepto": "energia_activa", "importe": "8000.00", "confianza": 0.99}]
    return FacturaCanonica.model_validate({
        "pais": "AR",
        "era_regulatoria": "ar-decreto943-2026",
        "moneda": "ARS",
        "emisor": {"nombre": emisor_nombre, "cuit": "30-11111111-1", "tipo": emisor_tipo},
        "suministro": {"valor": sum_id or f"SUM_{uuid.uuid4().hex[:8]}"},
        "numero_factura": f"0001-{uuid.uuid4().int % 10**8:08d}",
        "fecha_emision": desde,
        "fecha_vencimiento": hasta,
        "clase": clase,
        "nivel_subsidio": nivel_subsidio,
        "periodo": {"desde": desde, "hasta": hasta, "dias": dias},
        "lectura": {"tipo": "real", "anterior": 1000, "actual": 1200},
        "consumo_facturado_kwh": consumo,
        "componentes": [{"confianza": 0.99, **c} for c in componentes],
        "totales": {"subtotal_energia": "8000.00", "subtotal_impuestos": "2000.00", "total": total},
        "extraccion": {
            "adaptador": "test-adapter",
            "version": "1.0",
            "sha256_archivo": uuid.uuid4().hex,
            "fecha_proceso": datetime.now(timezone.utc).isoformat(),
            "confianza": confianza,
            "cierre_aritmetico": cierre_ok,
            "delta": "0.00" if cierre_ok else "500.00",
            "estado": estado,
        },
    })


def test_seguridad_veredictos_y_abstencion(tmp_path, monkeypatch):
    db_test = tmp_path / "aislada.sqlite"
    monkeypatch.setattr("src.core.database.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.pipeline.step5_verify.get_connection", lambda: get_connection(db_test))
    monkeypatch.setattr("src.api.main.get_connection", lambda: get_connection(db_test))
    init_db(db_test)
    sha_doc = "66a97260cc03f97ce60b0fc6ad714bca78489ca7bc4c28331c329d41ebad5a5d"

    # 1. Sin tarifas -> AUDITORIA_INCOMPLETA
    _, est1, _ = auditar_normativa(_factura_mock())
    assert est1 == "AUDITORIA_INCOMPLETA"

    # 2. Falta tarifa de un componente (solo cargo_fijo cargado, factura tiene energia_activa) -> AUDITORIA_INCOMPLETA
    with get_connection(db_test) as conn:
        conn.execute("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion, referencia_documental, documento_sha256,
                ubicacion_documental, version, validada_por, validada_en
            ) VALUES (
                'AR', 'Distribuidora Test S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'cargo_fijo',
                '1000.00', 'kWh', '2026-01-01', '2026-12-31', 'https://oficial.test', '2026-01-01',
                'OFICIAL', 'APROBADA', 'Res. Test 01/2026', ?, 'Anexo I, Fila 1', '1.0', 'Marcos', '2026-01-02T00:00:00+00:00'
            )
        """, (sha_doc,))
    f2 = _factura_mock(componentes=[
        {"concepto": "cargo_fijo", "importe": "1000.00"},
        {"concepto": "energia_activa", "importe": "8000.00"},
    ])
    _, est2, _ = auditar_normativa(f2)
    assert est2 == "AUDITORIA_INCOMPLETA"

    # 3. Dos vigencias aprobadas sin cálculo por tramos -> AUDITORIA_INCOMPLETA
    with get_connection(db_test) as conn:
        conn.executemany("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion, referencia_documental, documento_sha256,
                ubicacion_documental, version, validada_por, validada_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OFICIAL', 'APROBADA', 'Res. Tramos', ?, 'Anexo II', '1.0', 'Marcos', '2026-01-02T00:00:00+00:00')
        """, [
            ('AR', 'Distribuidora Tramos S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'energia_activa', '40.00', 'kWh', '2026-01-01', '2026-01-15', 'https://oficial.test', '2026-01-01', sha_doc),
            ('AR', 'Distribuidora Tramos S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'energia_activa', '45.00', 'kWh', '2026-01-16', '2026-01-31', 'https://oficial.test', '2026-01-01', sha_doc),
        ])
    _, est3, mot3 = auditar_normativa(_factura_mock(emisor_nombre="Distribuidora Tramos S.A."))
    assert est3 == "AUDITORIA_INCOMPLETA" and "tramos" in mot3.lower()

    # 4. Cierre fallido -> EN_REVISION, sin recupero
    h4, est4, _ = auditar_normativa(_factura_mock(cierre_ok=False))
    assert est4 == "EN_REVISION" and h4 == []

    # 5. Diferencia negativa con tarifa APROBADA -> No reclamable
    with get_connection(db_test) as conn:
        conn.execute("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion, referencia_documental, documento_sha256,
                ubicacion_documental, version, validada_por, validada_en
            ) VALUES (
                'AR', 'Distribuidora Neg S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'energia_activa',
                '50.00', 'kWh', '2026-01-01', '2026-01-31', 'https://oficial.test', '2026-01-01',
                'OFICIAL', 'APROBADA', 'Res. Neg 10/2026', ?, 'Anexo I, Fila 2', '1.0', 'Marcos', '2026-01-02T00:00:00+00:00'
            )
        """, (sha_doc,))
    f5 = _factura_mock(emisor_nombre="Distribuidora Neg S.A.", consumo=200, componentes=[{"concepto": "energia_activa", "importe": "8000.00"}])
    h5, est5, _ = auditar_normativa(f5)
    assert est5 == "CON_OPORTUNIDAD" and all(not x["entra_subtotal_reclamable"] for x in h5)

    # 6. Reactiva -> GASTO_EVITABLE fuera del recupero
    f6 = _factura_mock(componentes=[
        {"concepto": "energia_activa", "importe": "8000.00"},
        {"concepto": "energia_reactiva", "importe": "950.00"},
    ])
    h6, est6, mot6 = auditar_normativa(f6)
    f6.extraccion.estado = est6
    f6.extraccion.motivo_estado = mot6
    assert any(x["codigo_hallazgo"] == "H-007" and x["tipo_resultado"] == "GASTO_EVITABLE" and not x["entra_subtotal_reclamable"] for x in h6)
    pdf_out = tmp_path / "dictamen.pdf"
    generar_informe_pericial_pdf(f6, h6, str(pdf_out))
    assert pdf_out.exists()

    # 7. MATER sin contrato -> AUDITORIA_INCOMPLETA
    h7, est7, _ = auditar_normativa(_factura_mock(emisor_nombre="GENNEIA S.A.", emisor_tipo="generadora_mater"))
    assert est7 == "AUDITORIA_INCOMPLETA" and h7 == []

    # 8. Guardar y recuperar hallazgo conserva clasificación idéntica
    with get_connection(db_test) as conn:
        cur = conn.execute("""
            INSERT INTO expedientes_auditoria (
                sha256_archivo, suministro_anon, emisor, numero_factura, era_regulatoria,
                periodo_desde, periodo_hasta, adaptador_version, cierre_aritmetico,
                delta_aritmetico, confianza, estado, json_canonico_anon, fecha_proceso
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            f6.extraccion.sha256_archivo, f6.suministro.valor, f6.emisor.nombre, f6.numero_factura,
            f6.era_regulatoria, "2026-01-01", "2026-01-31", "test@1.0", 1, "0.00", 0.98, est6,
            f6.model_dump_json(), datetime.now(timezone.utc).isoformat()
        ))
        exp_id = cur.lastrowid
        for h in h6:
            conn.execute("""
                INSERT INTO hallazgos_normativos (
                    expediente_id, codigo_hallazgo, tipo_resultado, entra_subtotal_reclamable,
                    evidencia_aplicada, componente, importe_facturado, importe_esperado,
                    diferencia, porcentaje_desvio, detalle_calculo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                exp_id, h["codigo_hallazgo"], h["tipo_resultado"], 1 if h["entra_subtotal_reclamable"] else 0,
                h.get("evidencia_aplicada", ""), h["componente"], h["importe_facturado"],
                h["importe_esperado"], h["diferencia"], h["porcentaje_desvio"], h["detalle_calculo"]
            ))
    recuperado = obtener_expediente(f6.extraccion.sha256_archivo)
    assert recuperado.hallazgos[0].tipo_resultado == "GASTO_EVITABLE"
    assert recuperado.hallazgos[0].entra_subtotal_reclamable is False
