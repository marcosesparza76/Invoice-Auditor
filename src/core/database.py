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
    """Inicializa el esquema SQLite compatible con migración futura a PostgreSQL."""
    with get_connection(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS tabla_tarifaria (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                pais            TEXT NOT NULL,
                emisor          TEXT NOT NULL,
                era_regulatoria TEXT NOT NULL,
                clase_tarifaria TEXT NOT NULL,
                nivel_subsidio  TEXT NOT NULL,
                componente      TEXT NOT NULL,
                valor           TEXT NOT NULL,
                unidad          TEXT NOT NULL,
                vigencia_desde  TEXT NOT NULL,
                vigencia_hasta  TEXT,
                fuente_url      TEXT NOT NULL,
                fecha_carga     TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS expedientes_auditoria (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                sha256_archivo      TEXT UNIQUE NOT NULL,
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
                fecha_proceso       TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hallazgos_normativos (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                expediente_id       INTEGER NOT NULL,
                codigo_hallazgo     TEXT NOT NULL,
                componente          TEXT NOT NULL,
                importe_facturado   TEXT NOT NULL,
                importe_esperado    TEXT NOT NULL,
                diferencia          TEXT NOT NULL,
                porcentaje_desvio   REAL NOT NULL,
                tipo_resultado            TEXT NOT NULL DEFAULT 'INDICIO_PENDIENTE',
                entra_subtotal_reclamable INTEGER NOT NULL DEFAULT 0,
                evidencia_aplicada        TEXT,
                detalle_calculo           TEXT NOT NULL,
                FOREIGN KEY(expediente_id) REFERENCES expedientes_auditoria(id)
            );
        """)
        cols_h = {r["name"] for r in conn.execute("PRAGMA table_info(hallazgos_normativos)").fetchall()}
        if "tipo_resultado" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN tipo_resultado TEXT NOT NULL DEFAULT 'INDICIO_PENDIENTE'")
        if "entra_subtotal_reclamable" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN entra_subtotal_reclamable INTEGER NOT NULL DEFAULT 0")
        if "evidencia_aplicada" not in cols_h:
            conn.execute("ALTER TABLE hallazgos_normativos ADD COLUMN evidencia_aplicada TEXT")


def seed_cuadros_ejemplo(db_path: Path = DB_PATH) -> None:
    """Carga valores tarifarios reales extraídos de las facturas de Edenor y EDEA."""
    init_db(db_path)
    ahora = datetime.now(timezone.utc).isoformat()
    registros = [
        # Edenor T1-R2 Nivel 1 (Tramos 2024-2025)
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "cargo_fijo", "2046.5500", "mes", "2024-11-01", "2024-12-01", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "cargo_fijo", "2128.4100", "mes", "2024-12-02", "2025-01-31", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "cargo_fijo", "2213.5500", "mes", "2025-02-01", "2025-03-31", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "energia_activa", "96.2140", "kWh", "2024-11-01", "2024-12-01", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "energia_activa", "96.6040", "kWh", "2024-12-02", "2025-01-31", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-segmentacion-2022", "T1-R2", "NIVEL 1", "energia_activa", "98.0600", "kWh", "2025-02-01", "2025-03-31", "https://argentina.gob.ar", ahora),

        # Edenor T1-R3 Sin Subsidio (Decreto 943/25 - Agosto 2026)
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-decreto943-2026", "T1-R3", "Sin subsidio", "cargo_fijo", "11981.4800", "mes", "2026-07-01", "2026-07-31", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-decreto943-2026", "T1-R3", "Sin subsidio", "cargo_fijo", "12194.4600", "mes", "2026-08-01", "2026-08-31", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-decreto943-2026", "T1-R3", "Sin subsidio", "energia_activa", "167.0370", "kWh", "2026-07-01", "2026-07-31", "https://argentina.gob.ar", ahora),
        ("AR", "Empresa Distribuidora y Comercializadora Norte S. A.", "ar-decreto943-2026", "T1-R3", "Sin subsidio", "energia_activa", "170.3730", "kWh", "2026-08-01", "2026-08-31", "https://argentina.gob.ar", ahora),

        # EDEA T1RE N1 (Res. MyP 682/26 - Septiembre 2026)
        ("AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1", "cargo_fijo", "14677.8500", "mes", "2026-09-01", "2026-11-30", "https://oceba.gba.gov.ar", ahora),
        ("AR", "EDEA S.A.", "ar-decreto943-2026", "T1RE", "N1", "energia_activa", "269.9909", "kWh", "2026-09-01", "2026-11-30", "https://oceba.gba.gov.ar", ahora),
    ]

    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM tabla_tarifaria").fetchone()[0]
        if count == 0:
            conn.executemany("""
                INSERT INTO tabla_tarifaria (
                    pais, emisor, era_regulatoria, clase_tarifaria, nivel_subsidio,
                    componente, valor, unidad, vigencia_desde, vigencia_hasta, fuente_url, fecha_carga
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, registros)


def buscar_tarifas_vigentes(
    emisor: str,
    era_regulatoria: str,
    clase_tarifaria: str,
    componente: str,
    desde: date,
    hasta: date,
    db_path: Path = DB_PATH
) -> List[Dict[str, Any]]:
    """Obtiene todas las filas tarifarias cuya vigencia se solapa con el ciclo de la factura."""
    with get_connection(db_path) as conn:
        rows = conn.execute("""
            SELECT * FROM tabla_tarifaria
            WHERE emisor = ?
              AND era_regulatoria = ?
              AND clase_tarifaria = ?
              AND componente = ?
              AND vigencia_desde <= ?
              AND (vigencia_hasta IS NULL OR vigencia_hasta >= ?)
            ORDER BY vigencia_desde ASC
        """, (emisor, era_regulatoria, clase_tarifaria, componente, hasta.isoformat(), desde.isoformat())).fetchall()
        return [dict(r) for r in rows]


def obtener_ultimo_expediente_suministro(
    suministro_anon: str,
    excluir_sha256: str,
    db_path: Path = DB_PATH
) -> Optional[Dict[str, Any]]:
    """Busca la factura previa más reciente del mismo suministro seudonimizado (para H-007)."""
    with get_connection(db_path) as conn:
        row = conn.execute("""
            SELECT * FROM expedientes_auditoria
            WHERE suministro_anon = ?
              AND sha256_archivo != ?
            ORDER BY periodo_hasta DESC
            LIMIT 1
        """, (suministro_anon, excluir_sha256)).fetchone()
        return dict(row) if row else None
