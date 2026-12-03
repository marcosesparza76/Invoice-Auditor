import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import List, Dict, Any, Tuple
import yaml

from src.core.transforms import TRANSFORMS
from src.core.privacy import seudonimizar_id
from src.core.database import init_db, get_connection
from src.pipeline.step1_ingest import ingestar_documento
from src.pipeline.step5_verify import auditar_normativa
from src.core.schema import (
    FacturaCanonica, EmisorCanonico, SuministroCanonico,
    PeriodoCanonico, LecturaCanonico, ComponenteCanonico,
    TotalesCanonicos, MetadataExtraccion
)


def cargar_adaptadores(adapters_dir: str = "adapters") -> List[Dict[str, Any]]:
    adaptadores = []
    for path in Path(adapters_dir).rglob("*.yaml"):
        with open(path, "r", encoding="utf-8") as f:
            adaptadores.append(yaml.safe_load(f))
    return adaptadores


def paso2_identificar(texto: str, adaptadores: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Selecciona el adaptador correcto según match_texto."""
    mejor_adaptador = None
    max_matches = 0
    for adp in adaptadores:
        patterns = adp["emisor"]["match_texto"]
        matches = sum(1 for p in patterns if p.lower() in texto.lower())
        if matches == len(patterns) and matches > max_matches:
            max_matches = matches
            mejor_adaptador = adp
    if not mejor_adaptador:
        raise ValueError("No se encontró adaptador compatible para el documento.")
    return mejor_adaptador


def _aplicar_regla(texto: str, regla: Dict[str, Any]) -> Any:
    match = re.search(regla["patron"], texto, re.IGNORECASE | re.MULTILINE)
    if not match:
        if regla.get("opcional", False):
            return None
        raise ValueError(f"Campo obligatorio no encontrado con patrón: {regla['patron']}")

    raw_val = match.groups() if len(match.groups()) > 1 else match.group(1)
    transform_name = regla.get("transformar")
    if transform_name:
        return TRANSFORMS[transform_name](raw_val)
    return raw_val.strip()


def procesar_factura(
    file_path: str,
    adapters_dir: str = "adapters",
    persistir_db: bool = True,
    reprocesar: bool = False,
) -> Tuple[FacturaCanonica, List[Dict[str, Any]]]:
    """
    Ejecuta las 6 capas del pipeline:
    Ingesta -> Identificación -> Extracción -> Normalización ->
    Verificación Dual (5A Cierre + 5B Normativa con abstención honesta) -> Persistencia.
    """
    init_db()
    texto, sha256, legibilidad, metodo_ingesta = ingestar_documento(file_path)

    if persistir_db and not reprocesar:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT id, json_canonico_anon FROM expedientes_auditoria WHERE sha256_archivo = ? AND vigente = 1 ORDER BY revision_num DESC LIMIT 1",
                (sha256,)
            ).fetchone()
            if row:
                factura_cache = FacturaCanonica.model_validate_json(row["json_canonico_anon"])
                hallazgos_rows = conn.execute(
                    "SELECT * FROM hallazgos_normativos WHERE expediente_id = ?",
                    (row["id"],)
                ).fetchall()
                return factura_cache, [dict(h) for h in hallazgos_rows]

    adaptadores = cargar_adaptadores(adapters_dir)
    adp = paso2_identificar(texto, adaptadores)
    campos_cfg = adp["campos"]
    confianzas = []

    num_factura = _aplicar_regla(texto, campos_cfg["numero_factura"])
    f_emision = _aplicar_regla(texto, campos_cfg["fecha_emision"])
    f_vto = _aplicar_regla(texto, campos_cfg["fecha_vencimiento"])
    suministro_raw = _aplicar_regla(texto, campos_cfg["identificador_suministro"])
    medidor_raw = _aplicar_regla(texto, campos_cfg["medidor"]) if "medidor" in campos_cfg else None
    clase = _aplicar_regla(texto, campos_cfg["clase_tarifaria"])
    periodo_dict = _aplicar_regla(texto, campos_cfg["periodo"])
    lec_ant = _aplicar_regla(texto, campos_cfg["lectura_anterior"]) if "lectura_anterior" in campos_cfg else None
    lec_act = _aplicar_regla(texto, campos_cfg["lectura_actual"]) if "lectura_actual" in campos_cfg else None

    suministro_anon = seudonimizar_id(suministro_raw)
    medidor_anon = seudonimizar_id(medidor_raw) if medidor_raw else None
    cons_bim = _aplicar_regla(texto, campos_cfg["consumo_bimestral_kwh"]) if "consumo_bimestral_kwh" in campos_cfg else None
    cons_fac = _aplicar_regla(texto, campos_cfg["consumo_facturado_kwh"]) if "consumo_facturado_kwh" in campos_cfg else cons_bim

    componentes_obj: List[ComponenteCanonico] = []
    for comp_cfg in campos_cfg["componentes"]:
        importe = _aplicar_regla(texto, comp_cfg)
        if importe is not None:
            componentes_obj.append(ComponenteCanonico(
                concepto=comp_cfg["concepto_canonico"],
                importe=importe,
                confianza=comp_cfg["confianza"]
            ))
            confianzas.append(comp_cfg["confianza"])

    tot_cfg = campos_cfg["totales"]
    sub_energia = _aplicar_regla(texto, tot_cfg["subtotal_energia"]) if "subtotal_energia" in tot_cfg else None
    sub_impuestos = _aplicar_regla(texto, tot_cfg["subtotal_impuestos"]) if "subtotal_impuestos" in tot_cfg else None
    total_pagar = _aplicar_regla(texto, tot_cfg["total"])

    extra_data = {"metodo_ingesta": metodo_ingesta}
    for k, ext_cfg in adp.get("extra", {}).items():
        val = _aplicar_regla(texto, ext_cfg)
        if val is not None:
            extra_data[k] = str(val) if isinstance(val, Decimal) else val

    suma_componentes = sum((c.importe for c in componentes_obj), Decimal("0.00"))
    delta = abs(total_pagar - suma_componentes)
    tolerancia = max(total_pagar * Decimal("0.005"), Decimal("0.10"))
    cierre_ok = delta <= tolerancia

    campos_ok_ratio = sum(confianzas) / len(confianzas) if confianzas else 0.0
    score = round(
        0.5 * campos_ok_ratio +
        0.3 * (1.0 if cierre_ok else 0.0) +
        0.2 * legibilidad,
        4
    )
    estado_preliminar = "LEIDA" if (cierre_ok and score >= 0.85) else "EN_REVISION"

    factura = FacturaCanonica(
        pais=adp["pais"],
        era_regulatoria=adp["era_regulatoria"],
        emisor=EmisorCanonico(
            nombre=adp["emisor"]["nombre"],
            cuit=adp["emisor"].get("cuit"),
            tipo=adp["emisor"]["tipo"]
        ),
        suministro=SuministroCanonico(valor=suministro_anon, medidor=medidor_anon),
        numero_factura=num_factura,
        fecha_emision=f_emision,
        fecha_vencimiento=f_vto,
        periodo=PeriodoCanonico(**periodo_dict),
        moneda=adp["moneda"],
        clase=clase,
        nivel_subsidio=extra_data.get("nivel_subsidio"),
        consumo_bimestral_kwh=cons_bim,
        consumo_facturado_kwh=cons_fac,
        lectura=LecturaCanonico(anterior=lec_ant, actual=lec_act),
        componentes=componentes_obj,
        totales=TotalesCanonicos(
            subtotal_energia=sub_energia,
            subtotal_impuestos=sub_impuestos,
            total=total_pagar
        ),
        extra=extra_data,
        extraccion=MetadataExtraccion(
            adaptador=adp["id"],
            version=adp["version"],
            sha256_archivo=sha256,
            fecha_proceso=datetime.now(timezone.utc),
            confianza=score,
            cierre_aritmetico=cierre_ok,
            delta=delta,
            estado=estado_preliminar
        )
    )

    if estado_preliminar != "LEIDA":
        hallazgos = []
        estado = "EN_REVISION"
        motivo_estado = "Confianza insuficiente o cierre aritm?tico fallido."
    else:
        hallazgos, estado, motivo_estado = auditar_normativa(factura)

    factura.extraccion.estado = estado
    factura.extraccion.motivo_estado = motivo_estado

    if persistir_db:
        import json as _json
        with get_connection() as conn:
            prev_row = conn.execute(
                "SELECT id, revision_num FROM expedientes_auditoria WHERE sha256_archivo = ? AND vigente = 1 ORDER BY revision_num DESC LIMIT 1",
                (sha256,)
            ).fetchone()
            rev_num = (int(prev_row["revision_num"]) + 1) if prev_row else 1
            prev_id = int(prev_row["id"]) if prev_row else None
            if prev_row:
                conn.execute("UPDATE expedientes_auditoria SET vigente = 0 WHERE sha256_archivo = ?", (sha256,))

            cur = conn.execute("""
                INSERT INTO expedientes_auditoria (
                    sha256_archivo, suministro_anon, emisor, numero_factura,
                    era_regulatoria, periodo_desde, periodo_hasta, adaptador_version,
                    cierre_aritmetico, delta_aritmetico, confianza, estado,
                    json_canonico_anon, fecha_proceso, revision_num, vigente, expediente_previo_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """, (
                sha256, suministro_anon, factura.emisor.nombre, num_factura,
                factura.era_regulatoria, factura.periodo.desde.isoformat(),
                factura.periodo.hasta.isoformat(), f"{adp['id']}@{adp['version']}",
                1 if cierre_ok else 0, str(delta), score, estado,
                factura.model_dump_json(), datetime.now(timezone.utc).isoformat(),
                rev_num, prev_id
            ))
            expediente_id = cur.lastrowid
            for h in hallazgos:
                conn.execute("""
                    INSERT INTO hallazgos_normativos (
                        expediente_id, codigo_hallazgo, tipo_resultado,
                        entra_subtotal_reclamable, evidencia_aplicada, evidencias_json,
                        formula_calculo, datos_utilizados_json, moneda, version_regla,
                        componente, importe_facturado,
                        importe_esperado, diferencia, porcentaje_desvio, detalle_calculo
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    expediente_id,
                    h.get("codigo_hallazgo", "H-004"),
                    h.get("tipo_resultado", "INDICIO_PENDIENTE"),
                    1 if h.get("entra_subtotal_reclamable") else 0,
                    h.get("evidencia_aplicada", ""),
                    _json.dumps(h.get("evidencias", []), ensure_ascii=False),
                    h.get("formula_calculo"),
                    _json.dumps(h.get("datos_utilizados", {}), ensure_ascii=False),
                    h.get("moneda", factura.moneda),
                    h.get("version_regla", "2.0"),
                    h["componente"],
                    h["importe_facturado"],
                    h["importe_esperado"],
                    h["diferencia"],
                    h["porcentaje_desvio"],
                    h["detalle_calculo"],
                ))

            for comp_eval in factura.extra.get("comparaciones_normativas", []):
                conn.execute("""
                    INSERT INTO comparaciones_normativas (
                        expediente_id, componente, tarifa_id, importe_facturado,
                        importe_esperado, diferencia, formula_calculo,
                        datos_utilizados_json, evidencia_json, resultado, version_regla
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    expediente_id,
                    comp_eval["componente"],
                    comp_eval.get("tarifa_id"),
                    comp_eval["importe_facturado"],
                    comp_eval["importe_esperado"],
                    comp_eval["diferencia"],
                    comp_eval["formula_calculo"],
                    _json.dumps(comp_eval.get("datos_utilizados", {}), ensure_ascii=False),
                    _json.dumps(comp_eval.get("evidencia", {}), ensure_ascii=False),
                    comp_eval["resultado"],
                    comp_eval.get("version_regla", "2.0"),
                ))

    return factura, hallazgos
