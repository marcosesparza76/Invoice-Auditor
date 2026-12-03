import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import sqlite3
import uuid
import pytest
from fastapi import HTTPException

from src.core.database import init_db, get_connection
from src.api.main import resumen_patrimonial_suministro, borrar_datos_suministro
from scripts.import_tarifas import importar_csv_tarifas
from scripts.aprobar_tarifa import aprobar_tarifa


def test_migracion_esquema_anterior_reimportacion_aprobada_y_borrado_completo(tmp_path, monkeypatch):
    # A. Recrear esquema SQLite anterior (sin formula_calculo, datos_utilizados_json, moneda, version_regla ni comparaciones_normativas)
    db_old = tmp_path / "legacy_auditor.sqlite"
    with sqlite3.connect(str(db_old)) as conn:
        conn.executescript("""
            CREATE TABLE expedientes_auditoria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sha256_archivo TEXT NOT NULL,
                suministro_anon TEXT NOT NULL,
                emisor TEXT NOT NULL,
                numero_factura TEXT NOT NULL,
                era_regulatoria TEXT NOT NULL,
                periodo_desde TEXT NOT NULL,
                periodo_hasta TEXT NOT NULL,
                adaptador_version TEXT NOT NULL,
                cierre_aritmetico INTEGER NOT NULL,
                delta_aritmetico TEXT NOT NULL,
                confianza REAL NOT NULL,
                estado TEXT NOT NULL,
                json_canonico_anon TEXT NOT NULL,
                fecha_proceso TEXT NOT NULL
            );
            CREATE TABLE hallazgos_normativos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                expediente_id INTEGER NOT NULL,
                codigo_hallazgo TEXT NOT NULL,
                componente TEXT NOT NULL,
                importe_facturado TEXT NOT NULL,
                importe_esperado TEXT NOT NULL,
                diferencia TEXT NOT NULL,
                porcentaje_desvio REAL NOT NULL,
                detalle_calculo TEXT NOT NULL
            );
        """)

    # Ejecutar migración sobre base existente y persistir hallazgo completo + comparación
    init_db(db_old)
    ahora = datetime.now(timezone.utc).isoformat()
    suministro_test = "SUM_LEGACY_001"
    with get_connection(db_old) as conn:
        c_exp = conn.execute("""
            INSERT INTO expedientes_auditoria (
                sha256_archivo, suministro_anon, emisor, numero_factura, era_regulatoria,
                periodo_desde, periodo_hasta, adaptador_version, cierre_aritmetico,
                delta_aritmetico, confianza, estado, json_canonico_anon, fecha_proceso,
                revision_num, vigente
            ) VALUES ('abc123legacy', ?, 'EDEA S.A.', '0001-00000001', 'ar-decreto943-2026',
                      '2026-03-01', '2026-03-31', 'edea@1.0', 1, '0.00', 0.99,
                      'CON_DIFERENCIA', '{"moneda":"ARS"}', ?, 1, 1)
        """, (suministro_test, ahora))
        eid_legacy = c_exp.lastrowid
        conn.execute("""
            INSERT INTO hallazgos_normativos (
                expediente_id, codigo_hallazgo, tipo_resultado, entra_subtotal_reclamable,
                evidencia_aplicada, evidencias_json, formula_calculo, datos_utilizados_json,
                moneda, version_regla, componente, importe_facturado, importe_esperado,
                diferencia, porcentaje_desvio, detalle_calculo
            ) VALUES (?, 'H-004', 'COBRO_INDEBIDO', 1, 'Res. Test', '[]',
                      '40.00 kWh * 100 kWh = 4000.00 ARS', '{"consumo_kwh":100}',
                      'ARS', '2.0', 'energia_activa', '5000.00', '4000.00', '1000.00', 25.0, 'Detalle')
        """, (eid_legacy,))
        conn.execute("""
            INSERT INTO comparaciones_normativas (
                expediente_id, componente, tarifa_id, importe_facturado, importe_esperado,
                diferencia, formula_calculo, datos_utilizados_json, evidencia_json, resultado, version_regla
            ) VALUES (?, 'energia_activa', 1, '5000.00', '4000.00', '1000.00',
                      '40.00 kWh * 100 kWh = 4000.00 ARS', '{}', '{}', 'COBRO_INDEBIDO', '2.0')
        """, (eid_legacy,))

    # B. Reimportar sobre tarifa APROBADA conserva intacta la fila aprobada y crea nueva revisión PENDIENTE
    csv_v1 = tmp_path / "tarifas_v1.csv"
    with open(csv_v1, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pais", "emisor", "era_regulatoria", "clase_tarifaria", "nivel_subsidio", "componente", "valor", "unidad", "vigencia_desde", "vigencia_hasta", "fuente_url", "origen"])
        w.writerow(["AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1", "energia_activa", "40.00", "kWh", "2026-03-01", "2026-03-31", "https://gba.gov.ar", "OFICIAL"])

    r1 = importar_csv_tarifas(str(csv_v1), db_path=db_old)
    assert r1["insertados"] == 1

    fixture_respaldo = tmp_path / "fixture_respaldo.pdf"
    fixture_respaldo.write_bytes(b"%PDF-1.4 Fixture sintetica de respaldo documental")
    with get_connection(db_old) as conn:
        tid_aprobada = conn.execute("SELECT id FROM tabla_tarifaria LIMIT 1").fetchone()["id"]

    aprobar_tarifa(
        tid_aprobada,
        responsable="Auditor",
        observacion="Verificación sobre fixture de respaldo",
        referencia_documental="Res. Test 10/2026",
        archivo_respaldo=str(fixture_respaldo),
        ubicacion_documental="Anexo I",
        db_path=db_old,
    )

    csv_v2 = tmp_path / "tarifas_v2.csv"
    with open(csv_v2, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pais", "emisor", "era_regulatoria", "clase_tarifaria", "nivel_subsidio", "componente", "valor", "unidad", "vigencia_desde", "vigencia_hasta", "fuente_url", "origen"])
        w.writerow(["AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1", "energia_activa", "99.00", "kWh", "2026-03-01", "2026-03-31", "https://gba.gov.ar", "OFICIAL"])

    r2 = importar_csv_tarifas(str(csv_v2), db_path=db_old)
    assert r2["insertados"] == 1 and r2["actualizados_a_pendiente"] == 0

    with get_connection(db_old) as conn:
        fila_orig = conn.execute("SELECT * FROM tabla_tarifaria WHERE id = ?", (tid_aprobada,)).fetchone()
        fila_nueva = conn.execute("SELECT * FROM tabla_tarifaria WHERE id != ?", (tid_aprobada,)).fetchone()
    assert fila_orig["estado_validacion"] == "APROBADA"
    assert Decimal(fila_orig["valor"]) == Decimal("40.00")
    assert fila_orig["validada_por"] == "Auditor" and fila_orig["validada_en"] is not None
    assert fila_nueva["estado_validacion"] == "PENDIENTE" and Decimal(fila_nueva["valor"]) == Decimal("99.00")

    # C. Borrado exige X-Admin-Token (independiente del hash documental) y elimina también comparaciones_normativas
    monkeypatch.setattr("src.core.database.DB_PATH", db_old)
    monkeypatch.setattr("src.api.main.get_connection", lambda *_a, **_k: get_connection(db_old))
    monkeypatch.setenv("INVOICE_ADMIN_TOKEN", "token-admin-test")

    with pytest.raises(HTTPException) as exc_unauth:
        borrar_datos_suministro(suministro_test, x_admin_token=None)
    assert exc_unauth.value.status_code == 403

    res_del = borrar_datos_suministro(suministro_test, x_admin_token="token-admin-test")
    assert res_del["status"] == "eliminado"
    with get_connection(db_old) as conn:
        comp_rem = conn.execute("SELECT COUNT(*) FROM comparaciones_normativas").fetchone()[0]
    assert comp_rem == 0

    # D. Selección efectiva de los últimos 60 comprobantes (excluye los 5 más antiguos cuando hay 65)
    sum_65 = "SUM_HISTORIAL_65"
    base_date = date(2020, 1, 1)
    with get_connection(db_old) as conn:
        for i in range(65):
            d_ini = base_date + timedelta(days=30 * i)
            d_fin = d_ini + timedelta(days=29)
            conn.execute("""
                INSERT INTO expedientes_auditoria (
                    sha256_archivo, suministro_anon, emisor, numero_factura, era_regulatoria,
                    periodo_desde, periodo_hasta, adaptador_version, cierre_aritmetico,
                    delta_aritmetico, confianza, estado, json_canonico_anon, fecha_proceso,
                    revision_num, vigente
                ) VALUES (?, ?, 'EDEA S.A.', ?, 'ar-decreto943-2026', ?, ?, 'edea@1.0', 1, '0.00', 0.99,
                          'AUDITADA_LIMPIA', '{"moneda":"ARS"}', ?, 1, 1)
            """, (f"hash_{i:03d}_{uuid.uuid4().hex[:8]}", sum_65, f"0001-{i:08d}", d_ini.isoformat(), d_fin.isoformat(), ahora))

    res_60 = resumen_patrimonial_suministro(sum_65, x_admin_token="token-admin-test")
    assert res_60["comprobantes_auditados"] == 60
    assert res_60["rango_fechas"]["desde"] == (base_date + timedelta(days=30 * 5)).isoformat()
    assert res_60["rango_fechas"]["hasta"] == (base_date + timedelta(days=30 * 64 + 29)).isoformat()


def test_telemetria_piloto_anonima_y_limite_10mb(tmp_path, monkeypatch):
    import asyncio
    import io
    from fastapi import UploadFile
    from src.core.database import registrar_telemetria_piloto
    from src.api.main import auditar_factura

    db_tel = tmp_path / "piloto.sqlite"
    monkeypatch.setattr("src.core.database.DB_PATH", db_tel)
    monkeypatch.setattr("src.api.main.get_connection", lambda *_a, **_k: get_connection(db_tel))

    # 1. Archivo > 10 MB debe rechazarse con HTTP 413
    big_file = UploadFile(filename="factura_gigante.pdf", file=io.BytesIO(b"0" * (10 * 1024 * 1024 + 10)))
    with pytest.raises(HTTPException) as exc_big:
        asyncio.run(auditar_factura(big_file))
    assert exc_big.value.status_code == 413

    # 2. Telemetría técnica registra estado y extensión sin columnas PII
    registrar_telemetria_piloto(
        canal="portal_web",
        jurisdiccion="Buenos Aires / CABA (AR)",
        extension=".pdf",
        tamano_bytes=245760,
        emisor_detectado="NO_RECONOCIDO",
        estado_resultado="EMISOR_SIN_ADAPTADOR",
        detalle_tecnico="No se encontro adaptador compatible",
        db_path=db_tel,
    )
    with get_connection(db_tel) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(telemetria_piloto)").fetchall()}
        assert "suministro_anon" not in cols and "sha256_archivo" not in cols
        row = conn.execute("SELECT * FROM telemetria_piloto").fetchone()
        assert row["extension"] == ".pdf" and row["estado_resultado"] == "EMISOR_SIN_ADAPTADOR"

    # 3. Alerta Telegram se dispara sin PII cuando estan configurados token y chat_id
    enviados = []
    class _FakeResp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def _fake_urlopen(req, timeout=3.0):
        enviados.append((req.full_url, req.data.decode("utf-8")))
        return _FakeResp()

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:ABC-TEST")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "987654321")
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    registrar_telemetria_piloto(
        canal="portal_web",
        jurisdiccion="Buenos Aires / CABA (AR)",
        extension=".pdf",
        tamano_bytes=120000,
        emisor_detectado="Edenor S.A.",
        adaptador_usado="ar-edenor-t1-2026",
        confianza=0.98,
        cierre_aritmetico=True,
        estado_resultado="AUDITORIA_INCOMPLETA",
        db_path=db_tel,
    )
    assert len(enviados) == 1
    assert "api.telegram.org/bot123456:ABC-TEST/sendMessage" in enviados[0][0]
    assert "Edenor S.A." in enviados[0][1] and "SUM_" not in enviados[0][1]


def test_aprobacion_resolucion_por_lote(tmp_path):
    from scripts.aprobar_resolucion_lote import aprobar_resolucion_lote

    db_lote = tmp_path / "lote.sqlite"
    csv_res = tmp_path / "res682.csv"
    with open(csv_res, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "pais", "emisor", "era_regulatoria", "clase_tarifaria", "nivel_subsidio",
            "componente", "valor", "unidad", "vigencia_desde", "vigencia_hasta",
            "fuente_url", "origen", "referencia_documental", "ubicacion_documental"
        ])
        w.writerow(["AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1/NO SEF", "energia_activa", "269.9909", "kWh", "2026-09-01", "2026-09-30", "https://gba.gov.ar", "OFICIAL", "Res. MyP 682/26", "Anexo II"])
        w.writerow(["AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1/NO SEF", "cargo_fijo", "14677.85", "mes", "2026-09-01", "2026-09-30", "https://gba.gov.ar", "OFICIAL", "Res. MyP 682/26", "Anexo II"])

    imp = importar_csv_tarifas(str(csv_res), db_path=db_lote)
    assert imp["insertados"] == 2

    pdf_fixture = tmp_path / "res_myp_682_26.pdf"
    pdf_fixture.write_bytes(b"%PDF-1.4 Fixture sintetica Res. MyP 682/26")

    preview = aprobar_resolucion_lote(
        referencia_documental="Res. MyP 682/26",
        responsable="Marcos",
        observacion="Previsualizacion lote",
        archivo_respaldo=str(pdf_fixture),
        dry_run=True,
        db_path=db_lote,
    )
    assert preview["filas_candidatas"] == 2

    res = aprobar_resolucion_lote(
        referencia_documental="Res. MyP 682/26",
        responsable="Marcos",
        observacion="Aprobacion lote verificada",
        archivo_respaldo=str(pdf_fixture),
        db_path=db_lote,
    )
    assert res["total_aprobadas"] == 2
    with get_connection(db_lote) as conn:
        n_aprob = conn.execute("SELECT COUNT(*) FROM tabla_tarifaria WHERE estado_validacion = 'APROBADA'").fetchone()[0]
        n_ev = conn.execute("SELECT COUNT(*) FROM tabla_tarifaria WHERE validada_por = 'Marcos' AND LENGTH(documento_sha256) = 64").fetchone()[0]
    assert n_aprob == 2 and n_ev == 2


def test_vigilancia_tarifaria_descarga_y_deduplicacion(tmp_path, monkeypatch):
    from scripts.vigilancia_tarifaria import ejecutar_vigilancia_fuentes, descargar_respaldo_oficial

    db_vig = tmp_path / "vig.sqlite"
    desc_dir = tmp_path / "descargas"

    def _fake_fetch(url: str, timeout: float = 12.0) -> bytes:
        if url.endswith(".pdf"):
            return b"%PDF-1.4 Cuadro Tarifario Oficial Prueba"
        return b'<html><a href="/files/cuadro_edenor_2026.pdf">Cuadro PDF</a></html>'

    monkeypatch.setattr("scripts.vigilancia_tarifaria._fetch_bytes", _fake_fetch)
    monkeypatch.setattr(
        "scripts.vigilancia_tarifaria.FUENTES_OFICIALES",
        [{
            "ente": "ENRE - Edenor",
            "jurisdiccion": "AR-AMBA",
            "url": "https://argentina.gob.ar",
            "patron_link": r'href=["\']([^"\']+\.pdf)["\']',
        }],
    )

    r1 = ejecutar_vigilancia_fuentes(descargar_archivos=True, notificar=False, db_path=db_vig)
    assert r1["nuevos_detectados"] == 1
    # Segunda ejecucion no debe duplicar ni volver a alertar
    r2 = ejecutar_vigilancia_fuentes(descargar_archivos=True, notificar=False, db_path=db_vig)
    assert r2["nuevos_detectados"] == 0

    dl = descargar_respaldo_oficial("https://ejemplo.gob.ar", ente="OCEBA", dest_dir=desc_dir, notificar=False, db_path=db_vig)
    assert dl["nuevo"] is True and len(dl["sha256"]) == 64
