import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional

DB_PATH = Path("data/db/auditor.sqlite")


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    """Inicializa el esquema SQLite y migra columnas nuevas sin borrar datos existentes."""
    with get_connection(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS tabla_tarifaria (
                id                      INTEGER PRIMARY KEY AUTOINCREMENT,
                pais                    TEXT NOT NULL,
                emisor                  TEXT NOT NULL,
                era_regulatoria         TEXT NOT NULL,
                clase_tarifaria         TEXT NOT NULL,
                nivel_subsidio          TEXT NOT NULL,
                componente              TEXT NOT NULL,
                valor                   TEXT NOT NULL,
                unidad                  TEXT NOT NULL,
                vigencia_desde          TEXT NOT NULL,
                vigencia_hasta          TEXT,
                fuente_url              TEXT NOT NULL,
                fecha_carga             TEXT NOT NULL,
                origen                  TEXT NOT NULL DEFAULT 'OFICIAL',
                estado_validacion       TEXT NOT NULL DEFAULT 'PENDIENTE',
                referencia_documental   TEXT NOT NULL DEFAULT '',
                documento_sha256        TEXT NOT NULL DEFAULT '',
                ubicacion_documental    TEXT NOT NULL DEFAULT '',
                version                 TEXT NOT NULL DEFAULT '1.0',
                validada_por            TEXT,
                validada_en             TEXT,
                requiere_nivel_subsidio INTEGER NOT NULL DEFAULT 1,
                observacion_validacion  TEXT
            );

            CREATE TABLE IF NOT EXISTS expedientes_auditoria (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                sha256_archivo      TEXT NOT NULL,
                suministro_anon     TEXT NOT NULL,
                emisor              TEXT NOT NULL,
                numero_factura      TEXT NOT NULL,
                era_regulatoria     TEXT NOT NULL,
                periodo_desde       TEXT NOT NULL,
                periodo_hasta       TEXT NOT NULL,
                adaptador_version   TEXT NOT NULL,
                cierre_aritmetico   INTEGER NOT NULL,
                delta_aritmetico    TEXT NOT NULL,
                confianza           REAL NOT NULL,
                estado              TEXT NOT NULL,
                json_canonico_anon  TEXT NOT NULL,
                fecha_proceso       TEXT NOT NULL,
                revision_num        INTEGER NOT NULL DEFAULT 1,
                vigente             INTEGER NOT NULL DEFAULT 1,
                expediente_previo_id INTEGER
            );

            CREATE TABLE IF NOT EXISTS hallazgos_normativos (
                id                        INTEGER PRIMARY KEY AUTOINCREMENT,
                expediente_id             INTEGER NOT NULL,
                codigo_hallazgo           TEXT NOT NULL,
                tipo_resultado            TEXT NOT NULL DEFAULT 'INDICIO_PENDIENTE',
                entra_subtotal_reclamable INTEGER NOT NULL DEFAULT 0,
                evidencia_aplicada        TEXT,
                evidencias_json           TEXT NOT NULL DEFAULT '[]',
                formula_calculo           TEXT,
                datos_utilizados_json     TEXT NOT NULL DEFAULT '{}',
                moneda                    TEXT NOT NULL DEFAULT 'ARS',
                version_regla             TEXT NOT NULL DEFAULT '2.0',
                componente                TEXT NOT NULL,
                importe_facturado         TEXT NOT NULL,
                importe_esperado          TEXT NOT NULL,
                diferencia                TEXT NOT NULL,
                porcentaje_desvio         REAL NOT NULL,
                detalle_calculo           TEXT NOT NULL,
                FOREIGN KEY(expediente_id) REFERENCES expedientes_auditoria(id)
            );
            CREATE TABLE IF NOT EXISTS comparaciones_normativas (
                id                    INTEGER PRIMARY KEY AUTOINCREMENT,
                expediente_id         INTEGER NOT NULL,
                componente            TEXT NOT NULL,
                tarifa_id             INTEGER,
                importe_facturado     TEXT NOT NULL,
                importe_esperado      TEXT NOT NULL,
                diferencia            TEXT NOT NULL,
                formula_calculo       TEXT NOT NULL,
                datos_utilizados_json TEXT NOT NULL DEFAULT '{}',
                evidencia_json        TEXT NOT NULL DEFAULT '{}',
                resultado             TEXT NOT NULL,
                version_regla         TEXT NOT NULL DEFAULT '2.0',
                FOREIGN KEY(expediente_id) REFERENCES expedientes_auditoria(id)
            );
            CREATE TABLE IF NOT EXISTS telemetria_piloto (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha_utc           TEXT NOT NULL,
                canal               TEXT NOT NULL,
                jurisdiccion        TEXT,
                extension           TEXT NOT NULL,
                tamano_kb           INTEGER NOT NULL,
                emisor_detectado    TEXT NOT NULL,
                adaptador_usado     TEXT,
                confianza           REAL,
                cierre_aritmetico   INTEGER,
                estado_resultado    TEXT NOT NULL,
                detalle_tecnico     TEXT
            );
        """)

        cols_t = {r["name"] for r in conn.execute("PRAGMA table_info(tabla_tarifaria)").fetchall()}
        migraciones_t = {
            "origen": "TEXT NOT NULL DEFAULT 'EJEMPLO'",
            "estado_validacion": "TEXT NOT NULL DEFAULT 'PENDIENTE'",
            "referencia_documental": "TEXT NOT NULL DEFAULT ''",
            "documento_sha256": "TEXT NOT NULL DEFAULT ''",
            "ubicacion_documental": "TEXT NOT NULL DEFAULT ''",
            "version": "TEXT NOT NULL DEFAULT '1.0'",
            "validada_por": "TEXT",
            "validada_en": "TEXT",
            "requiere_nivel_subsidio": "INTEGER NOT NULL DEFAULT 1",
            "observacion_validacion": "TEXT",
        }
        for col, ddl in migraciones_t.items():
            if col not in cols_t:
                conn.execute(f"ALTER TABLE tabla_tarifaria ADD COLUMN {col} {ddl}")

        cols_e = {r["name"] for r in conn.execute("PRAGMA table_info(expedientes_auditoria)").fetchall()}
        if "revision_num" not in cols_e:
            conn.execute("ALTER TABLE expedientes_auditoria ADD COLUMN revision_num INTEGER NOT NULL DEFAULT 1")
        if "vigente" not in cols_e:
            conn.execute("ALTER TABLE expedientes_auditoria ADD COLUMN vigente INTEGER NOT NULL DEFAULT 1")
        if "expediente_previo_id" not in cols_e:
            conn.execute("ALTER TABLE expedientes_auditoria ADD COLUMN expediente_previo_id INTEGER")

        cols_h = {r["name"] for r in conn.execute("PRAGMA table_info(hallazgos_normativos)").fetchall()}
        if "tipo_resultado" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN tipo_resultado TEXT NOT NULL DEFAULT 'INDICIO_PENDIENTE'")
        if "entra_subtotal_reclamable" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN entra_subtotal_reclamable INTEGER NOT NULL DEFAULT 0")
        if "evidencia_aplicada" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN evidencia_aplicada TEXT")
        if "evidencias_json" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN evidencias_json TEXT NOT NULL DEFAULT '[]'")
        if "formula_calculo" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN formula_calculo TEXT")
        if "datos_utilizados_json" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN datos_utilizados_json TEXT NOT NULL DEFAULT '{}'")
        if "moneda" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN moneda TEXT NOT NULL DEFAULT 'ARS'")
        if "version_regla" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN version_regla TEXT NOT NULL DEFAULT '2.0'")


def seed_cuadros_ejemplo(db_path: Path = DB_PATH) -> None:
    """Carga valores tarifarios de ejemplo marcados como EJEMPLO y PENDIENTE (no habilitados para reclamos)."""
    init_db(db_path)
    ahora = datetime.now(timezone.utc).isoformat()
    registros = [
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "cargo_fijo", "2046.5500", "mes", "2024-11-01", "2024-12-01", "https://argentina.gob.ar", ahora, "EJEMPLO", "PENDIENTE", "Semilla desarrollo Edenor 2024"),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "energia_activa", "96.2140", "kWh", "2024-11-01", "2024-12-01", "https://argentina.gob.ar", ahora, "EJEMPLO", "PENDIENTE", "Semilla desarrollo Edenor 2024"),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-decreto943-2026", "T1-R3", "Sin subsidio", "cargo_fijo", "11981.4800", "mes", "2026-07-01", "2026-07-31", "https://argentina.gob.ar", ahora, "EJEMPLO", "PENDIENTE", "Semilla desarrollo Edenor 2026"),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-decreto943-2026", "T1-R3", "Sin subsidio", "energia_activa", "167.0370", "kWh", "2026-07-01", "2026-07-31", "https://argentina.gob.ar", ahora, "EJEMPLO", "PENDIENTE", "Semilla desarrollo Edenor 2026"),
        ("AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1", "cargo_fijo", "14677.8500", "mes", "2026-09-01", "2026-11-30", "https://gba.gov.ar", ahora, "EJEMPLO", "PENDIENTE", "Semilla desarrollo EDEA 2026"),
        ("AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1", "energia_activa", "269.9909", "kWh", "2026-09-01", "2026-11-30", "https://gba.gov.ar", ahora, "EJEMPLO", "PENDIENTE", "Semilla desarrollo EDEA 2026"),
    ]

    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM tabla_tarifaria").fetchone()[0]
        if count == 0:
            conn.executemany("""
                INSERT INTO tabla_tarifaria (
                    pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio,
                    componente, valor, unidad, vigencia_desde, vigencia_hasta, fuente_url,
                    fecha_carga, origen, estado_validacion, referencia_documental
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, registros)


def obtener_ultimo_expediente_suministro(
    suministro_anon: str,
    excluir_sha256: str,
    db_path: Path = DB_PATH
) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        row = conn.execute("""
            SELECT * FROM expedientes_auditoria
            WHERE suministro_anon = ? AND sha256_archivo != ? AND vigente = 1
            ORDER BY periodo_hasta DESC
            LIMIT 1
        """, (suministro_anon, excluir_sha256)).fetchone()
        return dict(row) if row else None



def _obtener_secreto_runtime(clave: str) -> str:
    import os
    val = os.getenv(clave, "").strip()
    if val:
        return val
    try:
        import streamlit as st
        if hasattr(st, "secrets") and clave in st.secrets:
            return str(st.secrets[clave]).strip()
    except Exception:
        pass
    return ""


def _enviar_alerta_telegram_piloto(
    canal: str,
    jurisdiccion: Optional[str],
    extension: str,
    tamano_kb: int,
    emisor_detectado: str,
    adaptador_usado: Optional[str],
    confianza: Optional[float],
    cierre_aritmetico: Optional[bool],
    estado_resultado: str,
    detalle_tecnico: Optional[str],
) -> bool:
    """Envia alerta instantanea sin PII a Telegram si TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID estan configurados."""
    import json as _json
    import urllib.request

    token = _obtener_secreto_runtime("TELEGRAM_BOT_TOKEN")
    chat_id = _obtener_secreto_runtime("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False

    cierre_txt = "OK" if cierre_aritmetico else ("FALLO" if cierre_aritmetico is False else "N/D")
    conf_txt = f"{confianza * 100:.1f}%" if isinstance(confianza, (int, float)) else "N/D"
    msg = (
        "⚡ *Nuevo envío · Piloto Invoice Auditor*\n"
        f"• *Canal:* `{canal}` | *Archivo:* `{extension}` ({tamano_kb} KB)\n"
        f"• *Jurisdicción:* {jurisdiccion or 'N/D'}\n"
        f"• *Emisor:* {emisor_detectado} (`{adaptador_usado or 'sin-adaptador'}`)\n"
        f"• *Cierre:* `{cierre_txt}` | *Confianza:* `{conf_txt}`\n"
        f"• *Estado:* `{estado_resultado}`"
    )
    if detalle_tecnico:
        msg += f"\n• *Detalle:* {detalle_tecnico[:160]}"

    url = "https://" + f"api.telegram.org/bot{token}/sendMessage"
    payload = _json.dumps({
        "chat_id": chat_id,
        "text": msg,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def registrar_telemetria_piloto(
    canal: str,
    extension: str,
    tamano_bytes: int,
    emisor_detectado: str,
    estado_resultado: str,
    jurisdiccion: Optional[str] = None,
    adaptador_usado: Optional[str] = None,
    confianza: Optional[float] = None,
    cierre_aritmetico: Optional[bool] = None,
    detalle_tecnico: Optional[str] = None,
    db_path: Path = DB_PATH,
) -> None:
    """Registra telemetria tecnica estrictamente anonima del piloto (sin PII ni hashes de usuario)."""
    from datetime import datetime, timezone
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO telemetria_piloto (
                fecha_utc, canal, jurisdiccion, extension, tamano_kb,
                emisor_detectado, adaptador_usado, confianza,
                cierre_aritmetico, estado_resultado, detalle_tecnico
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                canal,
                jurisdiccion,
                extension.lower(),
                max(1, round(tamano_bytes / 1024)),
                emisor_detectado or "NO_RECONOCIDO",
                adaptador_usado,
                confianza,
                (1 if cierre_aritmetico else 0) if cierre_aritmetico is not None else None,
                estado_resultado,
                (detalle_tecnico or "")[:240],
            ),
        )
        conn.commit()

    _enviar_alerta_telegram_piloto(
        canal=canal,
        jurisdiccion=jurisdiccion,
        extension=extension.lower(),
        tamano_kb=max(1, round(tamano_bytes / 1024)),
        emisor_detectado=emisor_detectado or "NO_RECONOCIDO",
        adaptador_usado=adaptador_usado,
        confianza=confianza,
        cierre_aritmetico=cierre_aritmetico,
        estado_resultado=estado_resultado,
        detalle_tecnico=detalle_tecnico,
    )
