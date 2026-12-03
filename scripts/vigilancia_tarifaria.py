import argparse
import hashlib
import json
import re
import ssl
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.core.database import DB_PATH, get_connection, init_db, _obtener_secreto_runtime

FUENTES_OFICIALES = [
    {
        "ente": "ENRE - Edenor",
        "jurisdiccion": "AR-AMBA",
        "url": "https://argentina.gob.ar",
        "patron_link": r'''href=["']([^"']+(?:\.pdf|\.xlsx?|\.csv|/sites/default/files/[^"']+))["']''',
    },
    {
        "ente": "ENRE - Edesur",
        "jurisdiccion": "AR-AMBA",
        "url": "https://argentina.gob.ar",
        "patron_link": r'''href=["']([^"']+(?:\.pdf|\.xlsx?|\.csv|/sites/default/files/[^"']+))["']''',
    },
    {
        "ente": "OCEBA / Provincia de Buenos Aires (EDEA / EDELAP / Cooperativas)",
        "jurisdiccion": "AR-PBA",
        "url": "https://gba.gov.ar",
        "patron_link": r'''href=["']([^"']+(?:\.pdf|\.xlsx?|\.csv|tarif|resolucion|cuadro)[^"']*)["']''',
    },
    {
        "ente": "EPE Santa Fe",
        "jurisdiccion": "AR-SF",
        "url": "https://santafe.gov.ar",
        "patron_link": r'''href=["']([^"']+(?:\.pdf|\.xlsx?|\.csv|/fileadmin/[^"']+))["']''',
    },
]

def _init_tabla_vigilancia(db_path: Path = DB_PATH) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS vigilancia_regulatoria_log (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha_utc       TEXT NOT NULL,
                ente            TEXT NOT NULL,
                jurisdiccion    TEXT NOT NULL,
                url_documento   TEXT NOT NULL UNIQUE,
                archivo_local   TEXT,
                documento_sha256 TEXT,
                estado          TEXT NOT NULL
            )
        """)
        conn.commit()

def _notificar_telegram_normativa(ente: str, url_doc: str, sha256_doc: Optional[str], archivo_local: Optional[str]) -> bool:
    token = _obtener_secreto_runtime("TELEGRAM_BOT_TOKEN")
    chat_id = _obtener_secreto_runtime("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False
    msg = (
        "📜 *Nueva actualización tarifaria detectada*\n"
        f"• *Ente:* {ente}\n"
        f"• *URL:* {url_doc}\n"
        f"• *Archivo:* `{archivo_local or 'solo-enlace'}`\n"
        f"• *SHA-256:* `{(sha256_doc or 'N/D')[:24]}...`\n"
        "• *Acción:* Revisar PDF y aprobar con `scripts.aprobar_resolucion_lote`"
    )
    api_url = "https://" + f"api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": msg, "parse_mode": "Markdown", "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(api_url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False

def _fetch_bytes(url: str, timeout: float = 12.0) -> bytes:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (InvoiceAuditor-TariffWatcher/1.0)"})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read()

def descargar_respaldo_oficial(
    url_documento: str,
    ente: str = "MANUAL",
    jurisdiccion: str = "AR",
    dest_dir: Path = Path("data/tarifas_oficiales/descargas"),
    notificar: bool = True,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Descarga un PDF/planilla oficial, calcula su SHA-256 y lo registra sin duplicados."""
    _init_tabla_vigilancia(db_path)
    dest_dir.mkdir(parents=True, exist_ok=True)
    raw = _fetch_bytes(url_documento)
    if not raw:
        raise ValueError(f"Descarga vacia desde {url_documento}")
    sha256_doc = hashlib.sha256(raw).hexdigest()
    parsed = urllib.parse.urlparse(url_documento)
    nombre_base = Path(parsed.path).name or f"normativa_{sha256_doc[:10]}.pdf"
    nombre_limpio = re.sub(r"[^A-Za-z0-9._-]", "_", nombre_base)
    if not Path(nombre_limpio).suffix:
        nombre_limpio += ".pdf"
    ruta_local = dest_dir / f"{sha256_doc[:8]}_{nombre_limpio}"
    ruta_local.write_bytes(raw)

    ahora = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        prev = conn.execute("SELECT id, documento_sha256 FROM vigilancia_regulatoria_log WHERE url_documento = ?", (url_documento,)).fetchone()
        if prev and prev["documento_sha256"] == sha256_doc:
            return {"nuevo": False, "url": url_documento, "archivo": str(ruta_local), "sha256": sha256_doc}
        conn.execute(
            """
            INSERT INTO vigilancia_regulatoria_log (fecha_utc, ente, jurisdiccion, url_documento, archivo_local, documento_sha256, estado)
            VALUES (?, ?, ?, ?, ?, ?, 'DESCARGADO_PENDIENTE_REVISION')
            ON CONFLICT(url_documento) DO UPDATE SET
                fecha_utc = excluded.fecha_utc,
                archivo_local = excluded.archivo_local,
                documento_sha256 = excluded.documento_sha256,
                estado = 'ACTUALIZADO_PENDIENTE_REVISION'
            """,
            (ahora, ente, jurisdiccion, url_documento, str(ruta_local), sha256_doc),
        )
        conn.commit()

    if notificar:
        _notificar_telegram_normativa(ente, url_documento, sha256_doc, str(ruta_local))
    return {"nuevo": True, "url": url_documento, "archivo": str(ruta_local), "sha256": sha256_doc}

def ejecutar_vigilancia_fuentes(
    descargar_archivos: bool = True,
    max_por_ente: int = 5,
    notificar: bool = True,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Escanea portales oficiales (ENRE, OCEBA, EPE) en busca de nuevos cuadros y resoluciones."""
    _init_tabla_vigilancia(db_path)
    nuevos: List[Dict[str, Any]] = []
    errores: List[str] = []

    for f in FUENTES_OFICIALES:
        try:
            html = _fetch_bytes(f["url"]).decode("utf-8", errors="ignore")
        except Exception as exc:
            errores.append(f"{f['ente']}: {exc}")
            continue

        links_raw = re.findall(f["patron_link"], html, flags=re.IGNORECASE)
        vistos = set()
        procesados = 0
        for href in links_raw:
            if procesados >= max_por_ente:
                break
            abs_url = urllib.parse.urljoin(f["url"], href.strip())
            url_clean = abs_url.lower().split("?")[0]
            if abs_url in vistos or not abs_url.startswith("http") or any(url_clean.endswith(x) for x in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".css", ".js")):
                continue
            vistos.add(abs_url)

            with get_connection(db_path) as conn:
                ya_existe = conn.execute("SELECT 1 FROM vigilancia_regulatoria_log WHERE url_documento = ?", (abs_url,)).fetchone()
            if ya_existe:
                continue

            es_descargable = any(abs_url.lower().split("?")[0].endswith(ext) for ext in (".pdf", ".xls", ".xlsx", ".csv"))
            if descargar_archivos and es_descargable:
                try:
                    info = descargar_respaldo_oficial(abs_url, ente=f["ente"], jurisdiccion=f["jurisdiccion"], notificar=notificar, db_path=db_path)
                    if info["nuevo"]:
                        nuevos.append(info)
                        procesados += 1
                except Exception as exc_dl:
                    errores.append(f"{abs_url}: {exc_dl}")
            else:
                ahora = datetime.now(timezone.utc).isoformat()
                with get_connection(db_path) as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO vigilancia_regulatoria_log (fecha_utc, ente, jurisdiccion, url_documento, estado) VALUES (?, ?, ?, ?, 'DETECTADO_ENLACE')",
                        (ahora, f["ente"], f["jurisdiccion"], abs_url),
                    )
                    conn.commit()
                if notificar:
                    _notificar_telegram_normativa(f["ente"], abs_url, None, None)
                nuevos.append({"nuevo": True, "ente": f["ente"], "url": abs_url, "archivo": None})
                procesados += 1

    return {"ok": True, "nuevos_detectados": len(nuevos), "detalle": nuevos, "errores": errores}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Vigilancia y descarga de cuadros tarifarios oficiales (ENRE, OCEBA, EPE).")
    p.add_argument("--url", default=None, help="Descargar una URL oficial especifica (PDF/XLSX/CSV)")
    p.add_argument("--ente", default="MANUAL", help="Nombre del ente regulador (ej. 'OCEBA PBA')")
    p.add_argument("--solo-detectar", action="store_true", help="Registrar enlaces nuevos sin descargar binarios")
    p.add_argument("--sin-telegram", action="store_true", help="No enviar alertas a Telegram")
    args = p.parse_args()

    if args.url:
        res = descargar_respaldo_oficial(args.url, ente=args.ente, notificar=not args.sin_telegram)
    else:
        res = ejecutar_vigilancia_fuentes(descargar_archivos=not args.solo_detectar, notificar=not args.sin_telegram)
    print(json.dumps(res, indent=2, ensure_ascii=False))
