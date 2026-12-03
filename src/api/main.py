import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import FastAPI, File, UploadFile, HTTPException, Query, Header
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from src.core.database import init_db, get_connection, seed_cuadros_ejemplo, registrar_telemetria_piloto
from src.core.schema import FacturaCanonica
from src.pipeline.runner import procesar_factura
from src.reports.pdf_report import generar_informe_pericial_pdf


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_cuadros_ejemplo()
    yield


app = FastAPI(
    title="Invoice Auditor API",
    description="Motor determinístico de auditoría tarifaria y detección de desvíos en facturas eléctricas.",
    version="0.5.0",
    lifespan=lifespan,
)


def _verificar_admin_fail_closed(x_admin_token: Optional[str]) -> None:
    admin_secret = os.getenv("INVOICE_ADMIN_TOKEN", "").strip()
    token_val = x_admin_token.strip() if isinstance(x_admin_token, str) else ''
    if not admin_secret or not token_val or token_val != admin_secret:
        raise HTTPException(status_code=403, detail="Autorización administrativa requerida (X-Admin-Token inválido o no configurado).")



class HallazgoResponse(BaseModel):
    codigo_hallazgo: str
    tipo_resultado: str = "INDICIO_PENDIENTE"
    entra_subtotal_reclamable: bool = False
    componente: str
    importe_facturado: str
    importe_esperado: str
    diferencia: str
    porcentaje_desvio: float
    detalle_calculo: str
    formula_calculo: Optional[str] = None
    datos_utilizados: Dict[str, Any] = {}
    moneda: str = "ARS"
    version_regla: str = "2.0"
    evidencias: List[Dict[str, Any]] = []


class AuditoriaResponse(BaseModel):
    expediente_id: int
    factura: FacturaCanonica
    hallazgos: List[HallazgoResponse]
    requiere_revision_humana: bool


class MetricasOperativasResponse(BaseModel):
    total_expedientes: int
    total_suministros_unicos: int
    tasa_cierre_aritmetico_pct: float
    tasa_publicacion_automatica_pct: float
    confianza_promedio_pct: float
    total_hallazgos_detectados: int
    monto_reclamable_por_moneda: Dict[str, str]
    desglose_por_hallazgo: Dict[str, int]
    desglose_por_emisor: Dict[str, int]


@app.get("/", response_class=HTMLResponse, tags=["Landing Ciudadana"])
def landing_page():
    html_path = Path("web/index.html")
    if html_path.exists():
        return html_path.read_text(encoding="utf-8")
    return "<h1>Invoice Auditor API activa</h1>"


@app.get("/health", tags=["Sistema"])
def health_check() -> Dict[str, str]:
    return {"status": "ok", "servicio": "invoice-auditor"}


@app.get("/metricas", response_model=MetricasOperativasResponse, tags=["Observabilidad & KPIs"])
def obtener_metricas_operativas():
    """Calcula KPIs únicamente sobre revisiones vigentes (vigente = 1) y cobros indebidos demostrados."""
    with get_connection() as conn:
        exp_rows = conn.execute("""
            SELECT id, emisor, suministro_anon, cierre_aritmetico, confianza, estado, json_canonico_anon
            FROM expedientes_auditoria WHERE vigente = 1
        """).fetchall()

        hall_rows = conn.execute("""
            SELECT h.expediente_id, h.codigo_hallazgo, h.tipo_resultado, h.entra_subtotal_reclamable, h.diferencia
            FROM hallazgos_normativos h
            JOIN expedientes_auditoria e ON h.expediente_id = e.id
            WHERE e.vigente = 1
        """).fetchall()

    total_exp = len(exp_rows)
    if total_exp == 0:
        return MetricasOperativasResponse(
            total_expedientes=0, total_suministros_unicos=0, tasa_cierre_aritmetico_pct=0.0,
            tasa_publicacion_automatica_pct=0.0, confianza_promedio_pct=0.0,
            total_hallazgos_detectados=0, monto_reclamable_por_moneda={},
            desglose_por_hallazgo={}, desglose_por_emisor={},
        )

    suministros_unicos = len({r["suministro_anon"] for r in exp_rows})
    cierres_ok = sum(1 for r in exp_rows if r["cierre_aritmetico"] == 1)
    completas = sum(1 for r in exp_rows if r["estado"] in ("AUDITADA_LIMPIA", "CON_DIFERENCIA", "CON_OPORTUNIDAD", "PUBLICABLE"))
    confianza_avg = sum(float(r["confianza"]) for r in exp_rows) / total_exp

    moneda_por_exp: Dict[int, str] = {}
    desglose_emisor: Dict[str, int] = {}
    for r in exp_rows:
        em = r["emisor"]
        desglose_emisor[em] = desglose_emisor.get(em, 0) + 1
        try:
            moneda_por_exp[r["id"]] = json.loads(r["json_canonico_anon"]).get("moneda", "ARS")
        except Exception:
            moneda_por_exp[r["id"]] = "ARS"

    desglose_hallazgo: Dict[str, int] = {}
    totales_moneda: Dict[str, Decimal] = {}
    for h in hall_rows:
        cod = h["codigo_hallazgo"]
        desglose_hallazgo[cod] = desglose_hallazgo.get(cod, 0) + 1
        if h["tipo_resultado"] == "COBRO_INDEBIDO" and bool(h["entra_subtotal_reclamable"]):
            dif = Decimal(str(h["diferencia"]))
            if dif > Decimal("0.00"):
                mon = moneda_por_exp.get(h["expediente_id"], "ARS")
                totales_moneda[mon] = totales_moneda.get(mon, Decimal("0.00")) + dif

    return MetricasOperativasResponse(
        total_expedientes=total_exp,
        total_suministros_unicos=suministros_unicos,
        tasa_cierre_aritmetico_pct=round((cierres_ok / total_exp) * 100.0, 2),
        tasa_publicacion_automatica_pct=round((completas / total_exp) * 100.0, 2),
        confianza_promedio_pct=round(confianza_avg * 100.0, 2),
        total_hallazgos_detectados=len(hall_rows),
        monto_reclamable_por_moneda={m: f"{v:.2f}" for m, v in sorted(totales_moneda.items())},
        desglose_por_hallazgo=desglose_hallazgo,
        desglose_por_emisor=desglose_emisor,
    )


def _clasificar_hallazgo_api(h: Dict[str, Any]) -> HallazgoResponse:
    tipo_persistido = h.get("tipo_resultado") or "INDICIO_PENDIENTE"
    reclamable_persistido = bool(h.get("entra_subtotal_reclamable", 0))
    evs = json.loads(h["evidencias_json"]) if isinstance(h.get("evidencias_json"), str) else (h.get("evidencias") or [])
    datos_u = json.loads(h["datos_utilizados_json"]) if isinstance(h.get("datos_utilizados_json"), str) else (h.get("datos_utilizados") or {})
    return HallazgoResponse(
        codigo_hallazgo=h.get("codigo_hallazgo", "N/D"),
        tipo_resultado=tipo_persistido,
        entra_subtotal_reclamable=reclamable_persistido,
        componente=h["componente"],
        importe_facturado=h["importe_facturado"],
        importe_esperado=h["importe_esperado"],
        diferencia=h["diferencia"],
        porcentaje_desvio=h["porcentaje_desvio"],
        detalle_calculo=h["detalle_calculo"],
        formula_calculo=h.get("formula_calculo"),
        datos_utilizados=datos_u,
        moneda=h.get("moneda") or "ARS",
        version_regla=h.get("version_regla") or "2.0",
        evidencias=evs,
    )


@app.post("/auditar", response_model=AuditoriaResponse, tags=["Auditoría"])
async def auditar_factura(archivo: UploadFile = File(...)):
    if not archivo.filename:
        raise HTTPException(status_code=400, detail="Nombre de archivo inválido.")
    ext = Path(archivo.filename).suffix.lower()
    if ext not in (".pdf", ".jpg", ".jpeg", ".png", ".webp"):
        raise HTTPException(status_code=400, detail="Formato no soportado.")

    raw_bytes = await archivo.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Archivo vacío.")
    if len(raw_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Archivo demasiado grande (máximo permitido: 10 MB).")

    temp_dir = Path("data/raw")
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp_path = temp_dir / f".tmp_{uuid.uuid4().hex}{ext}"
    temp_path.write_bytes(raw_bytes)

    try:
        factura, hallazgos = procesar_factura(str(temp_path), persistir_db=True)
        registrar_telemetria_piloto(
            canal="api",
            extension=ext,
            tamano_bytes=len(raw_bytes),
            emisor_detectado=factura.emisor.nombre,
            adaptador_usado=factura.extraccion.adaptador,
            confianza=factura.extraccion.confianza,
            cierre_aritmetico=factura.extraccion.cierre_aritmetico,
            estado_resultado=factura.extraccion.estado,
            detalle_tecnico=factura.extraccion.motivo_estado,
        )
    except ValueError as e:
        registrar_telemetria_piloto(
            canal="api",
            extension=ext,
            tamano_bytes=len(raw_bytes),
            emisor_detectado="NO_RECONOCIDO",
            estado_resultado="EMISOR_SIN_ADAPTADOR",
            detalle_tecnico=str(e),
        )
        raise HTTPException(status_code=422, detail=f"No se pudo procesar el documento: {str(e)}")
    finally:
        if temp_path.exists():
            temp_path.unlink()

    with get_connection() as conn:
        row = conn.execute(
            "SELECT id FROM expedientes_auditoria WHERE sha256_archivo = ? AND vigente = 1",
            (factura.extraccion.sha256_archivo,),
        ).fetchone()
        expediente_id = row["id"] if row else 0

    return AuditoriaResponse(
        expediente_id=expediente_id,
        factura=factura,
        hallazgos=[_clasificar_hallazgo_api(h) for h in hallazgos],
        requiere_revision_humana=(factura.extraccion.estado in ("EN_REVISION", "AUDITORIA_INCOMPLETA", "CON_DIFERENCIA")),
    )


@app.get("/expedientes/{identificador}", response_model=AuditoriaResponse, tags=["Expedientes"])
def obtener_expediente(
    identificador: str,
    x_admin_token: Optional[str] = Header(default=None),
):
    """Consulta por SHA-256 del documento o por ID numérico con X-Admin-Token obligatorio (fail-closed)."""
    with get_connection() as conn:
        if identificador.isdigit():
            _verificar_admin_fail_closed(x_admin_token)
            row = conn.execute("SELECT * FROM expedientes_auditoria WHERE id = ?", (int(identificador),)).fetchone()
        else:
            row = conn.execute("SELECT * FROM expedientes_auditoria WHERE sha256_archivo = ? AND vigente = 1", (identificador.lower().strip(),)).fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Expediente no encontrado.")
        hallazgos_rows = conn.execute("SELECT * FROM hallazgos_normativos WHERE expediente_id = ?", (row["id"],)).fetchall()

    factura_obj = FacturaCanonica.model_validate_json(row["json_canonico_anon"])
    return AuditoriaResponse(
        expediente_id=row["id"],
        factura=factura_obj,
        hallazgos=[_clasificar_hallazgo_api(dict(h)) for h in hallazgos_rows],
        requiere_revision_humana=(row["estado"] in ("EN_REVISION", "AUDITORIA_INCOMPLETA", "CON_DIFERENCIA")),
    )

@app.get("/expedientes/{identificador}/informe.pdf", tags=["Expedientes"])
def descargar_informe_pdf(identificador: str, x_admin_token: Optional[str] = Header(default=None)):
    expediente = obtener_expediente(identificador, x_admin_token=x_admin_token)
    pdf_out = f"data/processed/informe_exp_{expediente.expediente_id}.pdf"
    generar_informe_pericial_pdf(
        factura=expediente.factura,
        hallazgos=[h.model_dump() for h in expediente.hallazgos],
        output_path=pdf_out,
    )
    return FileResponse(path=pdf_out, media_type="application/pdf", filename=f"Informe_Auditoria_{expediente.factura.numero_factura}.pdf")

@app.get("/suministros/{suministro_anon}/resumen-patrimonial", tags=["Auditoría Patrimonial"])
def resumen_patrimonial_suministro(
    suministro_anon: str,
    x_admin_token: Optional[str] = Header(default=None),
    x_doc_sha256: Optional[str] = Header(default=None),
):
    """Consolida cobros indebidos vigentes; exige X-Admin-Token administrativo (el hash no acredita identidad)."""
    _verificar_admin_fail_closed(x_admin_token)
    init_db()
    with get_connection() as conn:
        expedientes = conn.execute("""
            SELECT * FROM (
                SELECT id, emisor, numero_factura, periodo_desde, periodo_hasta, json_canonico_anon
                FROM expedientes_auditoria
                WHERE suministro_anon = ? AND vigente = 1
                ORDER BY periodo_desde DESC
                LIMIT 60
            ) sub ORDER BY periodo_desde ASC
        """, (suministro_anon,)).fetchall()

        if not expedientes:
            raise HTTPException(status_code=404, detail="Suministro sin expedientes registrados")

        ids_exp = [e["id"] for e in expedientes]
        placeholders = ",".join("?" for _ in ids_exp)
        hallazgos = conn.execute(f"""
            SELECT h.codigo_hallazgo, h.tipo_resultado, h.entra_subtotal_reclamable, h.evidencia_aplicada,
                   h.componente, h.diferencia, h.detalle_calculo, e.numero_factura, e.json_canonico_anon
            FROM hallazgos_normativos h
            JOIN expedientes_auditoria e ON h.expediente_id = e.id
            WHERE h.expediente_id IN ({placeholders})
        """, ids_exp).fetchall()

    reclamable_por_moneda: Dict[str, Decimal] = {}
    ahorro_evitable_por_moneda: Dict[str, Decimal] = {}
    por_codigo: Dict[str, int] = {}

    for h in hallazgos:
        mon = "ARS"
        try:
            mon = json.loads(h["json_canonico_anon"]).get("moneda", "ARS")
        except Exception:
            pass
        cod = h["codigo_hallazgo"]
        por_codigo[cod] = por_codigo.get(cod, 0) + 1
        dif = Decimal(str(h["diferencia"]))
        if dif > Decimal("0.00"):
            if h["tipo_resultado"] == "COBRO_INDEBIDO" and bool(h["entra_subtotal_reclamable"]):
                reclamable_por_moneda[mon] = reclamable_por_moneda.get(mon, Decimal("0.00")) + dif
            elif h["tipo_resultado"] == "GASTO_EVITABLE":
                ahorro_evitable_por_moneda[mon] = ahorro_evitable_por_moneda.get(mon, Decimal("0.00")) + dif

    return {
        "suministro_anon": suministro_anon,
        "emisor": expedientes[-1]["emisor"],
        "comprobantes_auditados": len(expedientes),
        "rango_fechas": {"desde": expedientes[0]["periodo_desde"], "hasta": expedientes[-1]["periodo_hasta"]},
        "cobros_indebidos_reclamables_por_moneda": {m: f"{v:.2f}" for m, v in sorted(reclamable_por_moneda.items())},
        "gastos_evitables_futuros_por_moneda": {m: f"{v:.2f}" for m, v in sorted(ahorro_evitable_por_moneda.items())},
        "hallazgos_por_codigo": por_codigo,
        "detalle_hallazgos": [{k: v for k, v in dict(h).items() if k != "json_canonico_anon"} for h in hallazgos],
    }

@app.delete("/suministros/{suministro_anon}", tags=["Privacidad & GDPR/LGPD"])
def borrar_datos_suministro(
    suministro_anon: str,
    motivo: str = Query("Solicitud del titular"),
    x_admin_token: Optional[str] = Header(default=None),
):
    """Borrado integral auditado (expedientes, hallazgos, comparaciones y PDFs derivados) con X-Admin-Token obligatorio."""
    _verificar_admin_fail_closed(x_admin_token)
    init_db()
    with get_connection() as conn:
        rows = conn.execute("SELECT id FROM expedientes_auditoria WHERE suministro_anon = ?", (suministro_anon,)).fetchall()
        if not rows:
            raise HTTPException(status_code=404, detail="No existen registros para ese suministro.")
        ids = [r["id"] for r in rows]
        ph = ",".join("?" for _ in ids)
        conn.execute(f"DELETE FROM comparaciones_normativas WHERE expediente_id IN ({ph})", ids)
        conn.execute(f"DELETE FROM hallazgos_normativos WHERE expediente_id IN ({ph})", ids)
        conn.execute("DELETE FROM expedientes_auditoria WHERE suministro_anon = ?", (suministro_anon,))
        conn.commit()

    for eid in ids:
        pdf_derivado = Path(f"data/processed/informe_exp_{eid}.pdf")
        if pdf_derivado.exists():
            pdf_derivado.unlink()

    log_dir = Path("data/processed")
    log_dir.mkdir(parents=True, exist_ok=True)
    with open(log_dir / "borrados_privacidad.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat()} | BORRADO_COMPLETO | {suministro_anon} | expedientes={len(ids)} | motivo={motivo}\n")

    return {"status": "eliminado", "suministro_anon": suministro_anon, "expedientes_eliminados": len(ids)}
