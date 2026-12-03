from datetime import datetime, timezone
from decimal import Decimal
import hashlib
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
    componentes=None,
):
    if componentes is None:
        componentes = [{"concepto": "energia_activa", "importe": "8000.00", "confianza": 0.99}]
    total = sum((Decimal(str(c["importe"])) for c in componentes), Decimal("0.00"))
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
        "componentes": [{"confianza": 0.99, **c} for c in componentes],
        "totales": {"subtotal_energia": f"{total:.2f}", "subtotal_impuestos": "0.00", "total": f"{total:.2f}"},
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

def test_ciclo_aprobacion_dimensiones_y_reglas_evidencia(tmp_path, monkeypatch):
    db_test = tmp_path / "evidencia.sqlite"
    monkeypatch.setattr("src.core.database.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.pipeline.step5_verify.get_connection", lambda *_a, **_k: get_connection(db_test))
    init_db(db_test)
    seed_cuadros_ejemplo(db_test)

    doc_respaldo = tmp_path / "resolucion_enre_120_2026.pdf"
    doc_respaldo.write_bytes(b"%PDF-1.4 Resolucion Oficial ENRE 120/2026 Anexo I")
    sha_doc = hashlib.sha256(doc_respaldo.read_bytes()).hexdigest()

    # 1. Tarifa EJEMPLO no se puede aprobar
    with get_connection(db_test) as conn:
        row_ej = conn.execute("SELECT id FROM tabla_tarifaria WHERE origen = 'EJEMPLO' LIMIT 1").fetchone()
    with pytest.raises(ValueError, match="EJEMPLO"):
        aprobar_tarifa(row_ej["id"], "Marcos", "Intento aprobar ejemplo", db_path=db_test)

    # 2. Cargo fijo cargado erróneamente en kWh -> rechazo dimensional al aprobar
    with get_connection(db_test) as conn:
        cur_cf = conn.execute("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion
            ) VALUES (
                'AR', 'Distribuidora Evidencia S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'cargo_fijo',
                '10.00', 'kWh', '2026-03-01', '2026-03-31', 'https://oficial.test', '2026-03-01',
                'OFICIAL', 'PENDIENTE'
            )
        """)
        id_cf_malo = cur_cf.lastrowid
    with pytest.raises(ValueError, match="Incompatibilidad dimensional"):
        aprobar_tarifa(
            id_cf_malo,
            responsable="Marcos",
            observacion="Intento aprobar cargo fijo en kWh",
            referencia_documental="Res. ENRE 120/2026",
            archivo_respaldo=str(doc_respaldo),
            ubicacion_documental="Anexo I",
            db_path=db_test,
        )

    # 3. Tarifa de energía pendiente -> AUDITORIA_INCOMPLETA y rechazo de hash sintético 'z'*64
    with get_connection(db_test) as conn:
        cur = conn.execute("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion
            ) VALUES (
                'AR', 'Distribuidora Evidencia S.A.', 'ar-decreto943-2026', 'T1R', 'N1', 'energia_activa',
                '40.00', 'kWh', '2026-03-01', '2026-03-31', 'https://oficial.test', '2026-03-01',
                'OFICIAL', 'PENDIENTE'
            )
        """)
        tid = cur.lastrowid

    _, est_pend, mot_pend = auditar_normativa(_factura_eval())
    assert est_pend == "AUDITORIA_INCOMPLETA" and "TARIFA_NO_APROBADA" in mot_pend

    with pytest.raises(ValueError, match="sintético"):
        aprobar_tarifa(
            tid,
            responsable="Marcos",
            observacion="Intento con hash falso",
            referencia_documental="Res. ENRE 120/2026",
            documento_sha256="z" * 64,
            ubicacion_documental="Anexo I",
            db_path=db_test,
        )

    # Aprobar con fixture sintética de respaldo documental
    aprobar_tarifa(
        tid,
        responsable="Marcos",
        observacion="Valor y vigencia comprobados contra anexo oficial",
        referencia_documental="Res. ENRE 120/2026",
        archivo_respaldo=str(doc_respaldo),
        ubicacion_documental="Anexo I, Tabla 2, Fila 4",
        db_path=db_test,
    )

    # 4. Subsidio desconocido, vigencia parcial y era incompatible -> AUDITORIA_INCOMPLETA
    _, est_sub, _ = auditar_normativa(_factura_eval(nivel_subsidio=None))
    assert est_sub == "AUDITORIA_INCOMPLETA"
    _, est_vig, _ = auditar_normativa(_factura_eval(desde="2026-02-25", hasta="2026-03-25"))
    assert est_vig == "AUDITORIA_INCOMPLETA"
    _, est_era, _ = auditar_normativa(_factura_eval(era="ar-segmentacion-2022"))
    assert est_era == "AUDITORIA_INCOMPLETA"

    # 5. Múltiples líneas del mismo término de energía sin subcantidades -> AUDITORIA_INCOMPLETA
    f_multi = _factura_eval(componentes=[
        {"concepto": "energia_activa", "importe": "4000.00"},
        {"concepto": "energia_activa", "importe": "4000.00"},
    ])
    _, est_multi, mot_multi = auditar_normativa(f_multi)
    assert est_multi == "AUDITORIA_INCOMPLETA" and "Múltiples líneas" in mot_multi

    # 6. Auditoría limpia conserva comparación ejecutada en factura.extra["comparaciones_normativas"]
    f_limpia = _factura_eval(consumo=200, componentes=[{"concepto": "energia_activa", "importe": "8000.00"}])
    h_ok, est_ok, _ = auditar_normativa(f_limpia)
    assert est_ok == "AUDITADA_LIMPIA" and h_ok == []
    assert len(f_limpia.extra["comparaciones_normativas"]) == 1
    assert f_limpia.extra["comparaciones_normativas"][0]["resultado"] == "SIN_DIFERENCIA"
    assert f_limpia.extra["comparaciones_normativas"][0]["evidencia"]["documento_sha256"] == sha_doc

    # 7. Sobreprecio conocido -> CON_DIFERENCIA con evidencia exacta
    h_dif, est_dif, _ = auditar_normativa(_factura_eval(consumo=200, componentes=[{"concepto": "energia_activa", "importe": "9500.00"}]))
    assert est_dif == "CON_DIFERENCIA"
    assert Decimal(h_dif[0]["diferencia"]) == Decimal("1500.00")
    assert h_dif[0]["evidencias"][0]["documento_sha256"] == sha_doc
