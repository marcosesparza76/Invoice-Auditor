from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import hashlib
import subprocess
import sys
import fitz
import pytest
from fastapi import HTTPException

from src.core.database import init_db, get_connection
from src.pipeline.runner import procesar_factura
from src.api.main import (
    obtener_expediente,
    obtener_metricas_operativas,
    resumen_patrimonial_suministro,
    borrar_datos_suministro,
)
from src.reports.pdf_report import generar_informe_pericial_pdf
from scripts.aprobar_tarifa import aprobar_tarifa

def test_trazabilidad_autorizacion_metricas_y_pdf(tmp_path, monkeypatch):
    # 0. Verificar comando CLI real del importador (--dry-run)
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.import_tarifas", "data/templates/cuadro_tarifario_template.csv", "--dry-run"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0 and "PENDIENTE" in proc.stdout

    db_test = tmp_path / "trazabilidad.sqlite"
    monkeypatch.setattr("src.core.database.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.DB_PATH", db_test)
    monkeypatch.setattr("src.core.tariff_selector.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.pipeline.step5_verify.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.pipeline.runner.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.setattr("src.api.main.get_connection", lambda *_a, **_k: get_connection(db_test))
    monkeypatch.delenv("INVOICE_ADMIN_TOKEN", raising=False)
    init_db(db_test)

    # Preparar copia temporal de factura solo con energia_activa para contraste unitario aprobado
    pdfs = sorted(Path("tests/golden_set").glob("edenor_anon_02.pdf"))
    assert pdfs, "Se requiere edenor_anon_02.pdf en tests/golden_set"
    pdf_src = pdfs[0]

    # 1. Primera corrida sin tarifa aprobada -> AUDITORIA_INCOMPLETA
    f_inc, h_inc = procesar_factura(str(pdf_src), persistir_db=True, reprocesar=False)
    assert f_inc.extraccion.estado == "AUDITORIA_INCOMPLETA"

    # Crear factura mock con único componente energia_activa para probar contraste unitario completo
    from tests.test_evidencia_tarifaria import _factura_eval
    f_solo_energia = _factura_eval(
        emisor=f_inc.emisor.nombre,
        era=f_inc.era_regulatoria,
        clase=f_inc.clase,
        nivel_subsidio=f_inc.nivel_subsidio or "NIVEL 1",
        desde=f_inc.periodo.desde.isoformat(),
        hasta=f_inc.periodo.hasta.isoformat(),
        dias=f_inc.periodo.dias,
        consumo=158,
        componentes=[{"concepto": "energia_activa", "importe": "15222.35"}],
    )

    # 2. Cargar y aprobar tarifa oficial de energia_activa con fixture sintética de respaldo documental
    doc_oficial = tmp_path / "res_enre_501_2025.pdf"
    doc_oficial.write_bytes(b"%PDF-1.4 Cuadro Tarifario Oficial ENRE 501/2025")
    sha_doc = hashlib.sha256(doc_oficial.read_bytes()).hexdigest()

    ahora = datetime.now(timezone.utc).isoformat()
    with get_connection(db_test) as conn:
        cur = conn.execute("""
            INSERT INTO tabla_tarifaria (
                pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio, componente,
                valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga,
                origen, estado_validacion
            ) VALUES (?, ?, ?, ?, ?, 'energia_activa', '50.00', 'kWh', ?, ?, 'https://enre.gob.ar', ?, 'OFICIAL', 'PENDIENTE')
        """, (
            f_solo_energia.pais, f_solo_energia.emisor.nombre, f_solo_energia.era_regulatoria,
            f_solo_energia.clase, f_solo_energia.nivel_subsidio,
            f_solo_energia.periodo.desde.isoformat(), f_solo_energia.periodo.hasta.isoformat(), ahora
        ))
        tid = cur.lastrowid

    aprobar_tarifa(
        tid,
        responsable="Marcos",
        observacion="Aprobación verificada contra anexo oficial",
        referencia_documental="Res. ENRE 501/2025",
        archivo_respaldo=str(doc_oficial),
        ubicacion_documental="Anexo I, Cuadro 1",
        db_path=db_test,
    )

    # 3. Persistir dos revisiones positivas consecutivas y verificar que /metricas NO duplica montos
    from src.pipeline.step5_verify import auditar_normativa
    for rev in (1, 2):
        h_rev, est_rev, mot_rev = auditar_normativa(f_solo_energia)
        assert est_rev == "CON_DIFERENCIA"
        f_solo_energia.extraccion.estado = est_rev
        f_solo_energia.extraccion.motivo_estado = mot_rev
        with get_connection(db_test) as conn:
            if rev == 2:
                conn.execute("UPDATE expedientes_auditoria SET vigente = 0 WHERE sha256_archivo = ?", (f_solo_energia.extraccion.sha256_archivo,))
            c_exp = conn.execute("""
                INSERT INTO expedientes_auditoria (
                    sha256_archivo, suministro_anon, emisor, numero_factura, era_regulatoria,
                    periodo_desde, periodo_hasta, adaptador_version, cierre_aritmetico,
                    delta_aritmetico, confianza, estado, json_canonico_anon, fecha_proceso,
                    revision_num, vigente
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'test@1.0', 1, '0.00', 0.99, ?, ?, ?, ?, 1)
            """, (
                f_solo_energia.extraccion.sha256_archivo, f_solo_energia.suministro.valor,
                f_solo_energia.emisor.nombre, f_solo_energia.numero_factura, f_solo_energia.era_regulatoria,
                f_solo_energia.periodo.desde.isoformat(), f_solo_energia.periodo.hasta.isoformat(),
                est_rev, f_solo_energia.model_dump_json(), ahora, rev
            ))
            eid = c_exp.lastrowid
            for h in h_rev:
                import json as _j
                conn.execute("""
                    INSERT INTO hallazgos_normativos (
                        expediente_id, codigo_hallazgo, tipo_resultado, entra_subtotal_reclamable,
                        evidencia_aplicada, evidencias_json, formula_calculo, datos_utilizados_json,
                        moneda, version_regla, componente, importe_facturado, importe_esperado,
                        diferencia, porcentaje_desvio, detalle_calculo
                    ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, 'ARS', '2.0', ?, ?, ?, ?, ?, ?)
                """, (
                    eid, h["codigo_hallazgo"], h["tipo_resultado"], h["evidencia_aplicada"],
                    _j.dumps(h["evidencias"]), h.get("formula_calculo"), _j.dumps(h.get("datos_utilizados", {})),
                    h["componente"], h["importe_facturado"], h["importe_esperado"],
                    h["diferencia"], h["porcentaje_desvio"], h["detalle_calculo"]
                ))

    metricas = obtener_metricas_operativas()
    diferencia_esperada = Decimal("15222.35") - (Decimal("50.00") * Decimal("158"))
    assert Decimal(metricas.monto_reclamable_por_moneda["ARS"]) == diferencia_esperada

    # 4. Autorización fail-closed (HTTP 403 sin credenciales, HTTP 200 con token/sha256)
    with pytest.raises(HTTPException) as exc_num:
        obtener_expediente(str(eid), x_admin_token=None)
    assert exc_num.value.status_code == 403

    with pytest.raises(HTTPException) as exc_pat:
        resumen_patrimonial_suministro(f_solo_energia.suministro.valor)
    assert exc_pat.value.status_code == 403

    with pytest.raises(HTTPException) as exc_del:
        borrar_datos_suministro(f_solo_energia.suministro.valor)
    assert exc_del.value.status_code == 403

    monkeypatch.setenv("INVOICE_ADMIN_TOKEN", "secreto-admin-2026")
    exp_admin = obtener_expediente(str(eid), x_admin_token="secreto-admin-2026")
    assert exp_admin.requiere_revision_humana is True
    h_h004 = next(h for h in exp_admin.hallazgos if h.codigo_hallazgo == "H-004")
    assert h_h004.evidencias[0]["documento_sha256"] == sha_doc

    # Hash documental correcto SIN token administrativo debe fallar con HTTP 403
    with pytest.raises(HTTPException) as exc_solo_hash:
        resumen_patrimonial_suministro(
            f_solo_energia.suministro.valor,
            x_admin_token=None,
            x_doc_sha256=f_solo_energia.extraccion.sha256_archivo,
        )
    assert exc_solo_hash.value.status_code == 403

    res_admin = resumen_patrimonial_suministro(
        f_solo_energia.suministro.valor,
        x_admin_token="secreto-admin-2026",
    )
    assert res_admin["comprobantes_auditados"] == 1

    # 5. Texto real del PDF pericial completo
    h_pdf = [h.model_dump() for h in exp_admin.hallazgos] + [{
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
    generar_informe_pericial_pdf(f_solo_energia, h_pdf, str(pdf_ok_path))
    txt_ok = "\n".join(p.get_text() for p in fitz.open(str(pdf_ok_path)))

    assert "CON_DIFERENCIA" in txt_ok
    assert "Res. ENRE 501/2025" in txt_ok
    assert "pendiente de revisión para eventual reclamo" in txt_ok
    assert f"{diferencia_esperada:,.2f}" in txt_ok
