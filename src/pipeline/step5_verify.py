import json
from datetime import date, datetime
from decimal import Decimal
from typing import List, Dict, Any, Tuple

from src.core.schema import FacturaCanonica, EvidenciaTarifaria
from src.core.database import get_connection, init_db
from src.core.tariff_selector import validar_era_regulatoria, seleccionar_tarifa_aplicable

TOLERANCIA_DIFERENCIA = Decimal("5.00")
VERSION_REGLA_TARIFARIA = "2.0-evidencia-estricta"


def _analizar_patrones_longitudinales(factura: FacturaCanonica) -> List[Dict[str, Any]]:
    init_db()
    hallazgos_hist: List[Dict[str, Any]] = []

    with get_connection() as conn:
        previos = conn.execute("""
            SELECT numero_factura, periodo_desde, periodo_hasta, json_canonico_anon
            FROM expedientes_auditoria
            WHERE suministro_anon = ? AND numero_factura != ? AND vigente = 1
            ORDER BY periodo_desde DESC
            LIMIT 24
        """, (factura.suministro.valor, factura.numero_factura)).fetchall()

    cargos_no_reg = [c for c in factura.componentes if c.concepto == "cargo_no_regulado" and c.importe > Decimal("0.00")]
    if cargos_no_reg:
        total_no_reg = sum((c.importe for c in cargos_no_reg), Decimal("0.00"))
        repeticiones = sum(
            1 for row in previos
            if any(comp.get("concepto") == "cargo_no_regulado" and Decimal(str(comp.get("importe", "0"))) > 0
                   for comp in json.loads(row["json_canonico_anon"]).get("componentes", []))
        )
        hallazgos_hist.append({
            "codigo_hallazgo": "H-001",
            "tipo_resultado": "INDICIO_PENDIENTE",
            "entra_subtotal_reclamable": False,
            "componente": "cargo_no_regulado",
            "importe_facturado": f"{total_no_reg:.2f}",
            "importe_esperado": "0.00",
            "diferencia": "0.00",
            "porcentaje_desvio": 0.0,
            "detalle_calculo": f"Indicio de cargo ajeno al suministro por {factura.moneda} {total_no_reg:.2f} (previas: {repeticiones}).",
            "evidencia_aplicada": "Pendiente contrato o comprobante de consentimiento expreso.",
            "evidencias": [],
            "moneda": factura.moneda,
            "version_regla": VERSION_REGLA_TARIFARIA,
        })

    for row in previos:
        p_desde_prev = date.fromisoformat(row["periodo_desde"])
        p_hasta_prev = date.fromisoformat(row["periodo_hasta"])
        inicio_solape = max(factura.periodo.desde, p_desde_prev)
        fin_solape = min(factura.periodo.hasta, p_hasta_prev)
        dias_solapados = (fin_solape - inicio_solape).days
        if dias_solapados > 1:
            hallazgos_hist.append({
                "codigo_hallazgo": "H-003",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": "periodo_duplicado",
                "importe_facturado": f"{factura.totales.total:.2f}",
                "importe_esperado": f"{factura.totales.total:.2f}",
                "diferencia": "0.00",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Solapamiento de {dias_solapados} día(s) ({inicio_solape} al {fin_solape}) con factura N° {row['numero_factura']}.",
                "evidencia_aplicada": f"Serie histórica SUM_ · Comprobante N° {row['numero_factura']}.",
                "evidencias": [],
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })
            break

    if factura.lectura.tipo == "estimada":
        estimadas_previas = 0
        for row in previos:
            if json.loads(row["json_canonico_anon"]).get("lectura", {}).get("tipo") == "estimada":
                estimadas_previas += 1
            else:
                break
        if estimadas_previas >= 1:
            hallazgos_hist.append({
                "codigo_hallazgo": "H-005",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": "lectura_estimada_reiterada",
                "importe_facturado": f"{factura.totales.total:.2f}",
                "importe_esperado": f"{factura.totales.total:.2f}",
                "diferencia": "0.00",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Lectura estimada reiterada ({estimadas_previas + 1} ciclos seguidos). Requiere lectura real.",
                "evidencia_aplicada": "Historial de lecturas estimadas consecutivas.",
                "evidencias": [],
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })

    return hallazgos_hist


def _auditar_componentes_puntuales(factura: FacturaCanonica) -> List[Dict[str, Any]]:
    hallazgos_puntuales: List[Dict[str, Any]] = []

    reactiva = sum((c.importe for c in factura.componentes if c.concepto == "energia_reactiva" and c.importe > 0), Decimal("0.00"))
    if reactiva > Decimal("0.00"):
        hallazgos_puntuales.append({
            "codigo_hallazgo": "H-007",
            "tipo_resultado": "GASTO_EVITABLE",
            "entra_subtotal_reclamable": False,
            "componente": "energia_reactiva",
            "importe_facturado": f"{reactiva:.2f}",
            "importe_esperado": "0.00",
            "diferencia": f"{reactiva:.2f}",
            "porcentaje_desvio": 100.0,
            "detalle_calculo": f"Gasto potencialmente reducible por energía reactiva ({factura.moneda} {reactiva:.2f}), sujeto a evaluación técnica.",
            "evidencia_aplicada": "Cargo energia_reactiva liquidado en comprobante.",
            "evidencias": [],
            "moneda": factura.moneda,
            "version_regla": VERSION_REGLA_TARIFARIA,
        })

    iva_cobrado = sum((c.importe for c in factura.componentes if c.concepto == "impuesto_iva" and c.importe > 0), Decimal("0.00"))
    if iva_cobrado > Decimal("0.00") and factura.totales.subtotal_energia and factura.totales.subtotal_energia > Decimal("0.00"):
        ratio_iva = (iva_cobrado / factura.totales.subtotal_energia).quantize(Decimal("0.0001"))
        if ratio_iva > Decimal("0.275"):
            hallazgos_puntuales.append({
                "codigo_hallazgo": "H-008",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": "impuesto_iva",
                "importe_facturado": f"{iva_cobrado:.2f}",
                "importe_esperado": f"{iva_cobrado:.2f}",
                "diferencia": "0.00",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Relación IVA / subtotal energía ({ratio_iva * 100:.2f}%) requiere verificación de base imponible y condición fiscal.",
                "evidencia_aplicada": "Pendiente regla fiscal jurisdiccional.",
                "evidencias": [],
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })

    if factura.lectura.anterior is not None and factura.lectura.actual is not None and factura.consumo_facturado_kwh is not None:
        if factura.lectura.actual >= factura.lectura.anterior:
            diff_lecturas = factura.lectura.actual - factura.lectura.anterior
            if abs(diff_lecturas - factura.consumo_facturado_kwh) > 2:
                hallazgos_puntuales.append({
                    "codigo_hallazgo": "H-010",
                    "tipo_resultado": "INDICIO_PENDIENTE",
                    "entra_subtotal_reclamable": False,
                    "componente": "consistencia_lecturas",
                    "importe_facturado": str(factura.consumo_facturado_kwh),
                    "importe_esperado": str(diff_lecturas),
                    "diferencia": "0.00",
                    "porcentaje_desvio": 0.0,
                    "detalle_calculo": f"Consumo facturado ({factura.consumo_facturado_kwh} kWh) difiere de resta de lecturas ({diff_lecturas} kWh).",
                    "evidencia_aplicada": "Lectura anterior, lectura actual y consumo liquidado.",
                    "evidencias": [],
                    "moneda": factura.moneda,
                    "version_regla": VERSION_REGLA_TARIFARIA,
                })

    return hallazgos_puntuales


def auditar_normativa(factura: FacturaCanonica) -> Tuple[List[Dict[str, Any]], str, str]:
    if not factura.extraccion.cierre_aritmetico or factura.extraccion.confianza < 0.85 or factura.extraccion.estado == "EN_REVISION":
        return [], "EN_REVISION", "Confianza insuficiente o cierre aritmético fallido; evaluación económica bloqueada."

    if factura.emisor.tipo in ("generadora_mater", "comercializador_mater"):
        return [], "AUDITORIA_INCOMPLETA", "Contrato MATER requiere validación contra condiciones contractuales particulares."

    era_ok, motivo_era = validar_era_regulatoria(
        pais=factura.pais,
        era_id=factura.era_regulatoria,
        periodo_desde=factura.periodo.desde,
        periodo_hasta=factura.periodo.hasta,
    )
    if not era_ok:
        return [], "AUDITORIA_INCOMPLETA", motivo_era or "ERA_INCOMPATIBLE_CON_PERIODO"

    hallazgos: List[Dict[str, Any]] = []
    hallazgos.extend(_analizar_patrones_longitudinales(factura))
    hallazgos.extend(_auditar_componentes_puntuales(factura))

    if not factura.consumo_facturado_kwh or factura.consumo_facturado_kwh <= 0:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin consumo kWh verificado para contraste tarifario."

    componentes_a_auditar = [c for c in factura.componentes if c.concepto in ("cargo_fijo", "energia_activa")]
    if not componentes_a_auditar:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin componentes tarifarios contrastables en la factura."

    selecciones: List[Tuple[Any, Dict[str, Any]]] = []
    for comp in componentes_a_auditar:
        sel = seleccionar_tarifa_aplicable(
            pais=factura.pais,
            emisor=factura.emisor.nombre,
            era_regulatoria=factura.era_regulatoria,
            clase_tarifaria=factura.clase,
            componente=comp.concepto,
            nivel_subsidio=factura.nivel_subsidio,
            periodo_desde=factura.periodo.desde,
            periodo_hasta=factura.periodo.hasta,
        )
        if sel["estado"] != "APLICABLE":
            return hallazgos, "AUDITORIA_INCOMPLETA", f"{sel['estado']}: {sel['motivo']}"
        selecciones.append((comp, sel["tarifa"]))

    for comp, tarifa in selecciones:
        tarifa_unit = Decimal(str(tarifa["valor"]))
        consumo = Decimal(factura.consumo_facturado_kwh)
        esperado = (tarifa_unit * consumo).quantize(Decimal("0.01"))
        diferencia = comp.importe - esperado
        formula = f"{tarifa_unit} {tarifa['unidad']} * {consumo} kWh = {esperado} {factura.moneda}"

        evidencia_obj = EvidenciaTarifaria(
            tarifa_id=int(tarifa["id"]),
            tarifa_version=str(tarifa.get("version") or "1.0"),
            origen=str(tarifa["origen"]),
            referencia_documental=str(tarifa["referencia_documental"]),
            fuente_url=tarifa.get("fuente_url"),
            documento_sha256=str(tarifa["documento_sha256"]),
            ubicacion_documental=str(tarifa["ubicacion_documental"]),
            vigencia_desde=date.fromisoformat(str(tarifa["vigencia_desde"])),
            vigencia_hasta=date.fromisoformat(str(tarifa["vigencia_hasta"])) if tarifa.get("vigencia_hasta") else None,
            valor_aplicado=tarifa_unit,
            unidad=str(tarifa["unidad"]),
            validada_por=str(tarifa["validada_por"]),
            validada_en=datetime.fromisoformat(str(tarifa["validada_en"])),
        )
        evidencia_dump = evidencia_obj.model_dump(mode="json")
        resumen_ev = (
            f"{evidencia_obj.referencia_documental} ({evidencia_obj.ubicacion_documental}) · "
            f"SHA256:{evidencia_obj.documento_sha256[:12]} · Validada por {evidencia_obj.validada_por}"
        )

        if diferencia > TOLERANCIA_DIFERENCIA:
            pct = float((diferencia / esperado) * Decimal("100")) if esperado > 0 else 0.0
            hallazgos.append({
                "codigo_hallazgo": "H-004",
                "tipo_resultado": "COBRO_INDEBIDO",
                "entra_subtotal_reclamable": True,
                "componente": comp.concepto,
                "importe_facturado": f"{comp.importe:.2f}",
                "importe_esperado": f"{esperado:.2f}",
                "diferencia": f"{diferencia:.2f}",
                "porcentaje_desvio": round(pct, 2),
                "detalle_calculo": f"Facturado: {factura.moneda} {comp.importe:.2f} vs Esperado: {factura.moneda} {esperado:.2f} ({formula})",
                "evidencia_aplicada": resumen_ev,
                "evidencias": [evidencia_dump],
                "formula_calculo": formula,
                "datos_utilizados": {"consumo_kwh": factura.consumo_facturado_kwh, "valor_unitario": str(tarifa_unit), "unidad": tarifa["unidad"]},
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })
        elif diferencia < -TOLERANCIA_DIFERENCIA:
            hallazgos.append({
                "codigo_hallazgo": "H-004",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": comp.concepto,
                "importe_facturado": f"{comp.importe:.2f}",
                "importe_esperado": f"{esperado:.2f}",
                "diferencia": f"{diferencia:.2f}",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Diferencia a favor del usuario ({factura.moneda} {comp.importe:.2f} vs {factura.moneda} {esperado:.2f}). No reclamable.",
                "evidencia_aplicada": resumen_ev,
                "evidencias": [evidencia_dump],
                "formula_calculo": formula,
                "datos_utilizados": {"consumo_kwh": factura.consumo_facturado_kwh, "valor_unitario": str(tarifa_unit)},
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })

    if any(h["tipo_resultado"] == "COBRO_INDEBIDO" and h["entra_subtotal_reclamable"] for h in hallazgos):
        return hallazgos, "CON_DIFERENCIA", "Diferencia económica demostrada contra tarifa aprobada y vigente."
    if hallazgos:
        return hallazgos, "CON_OPORTUNIDAD", "Control tarifario completado sin cobro indebido; existen gastos evitables o indicios."
return hallazgos, "AUDITADA_LIMPIA", "Control tarifario de energía completado sin diferencias dentro del alcance declarado."


def _auditar_componentes_puntuales(factura: FacturaCanonica) -> List[Dict[str, Any]]:
    hallazgos_puntuales: List[Dict[str, Any]] = []

    reactiva = sum((c.importe for c in factura.componentes if c.concepto == "energia_reactiva" and c.importe > 0), Decimal("0.00"))
    if reactiva > Decimal("0.00"):
        hallazgos_puntuales.append({
            "codigo_hallazgo": "H-007",
            "tipo_resultado": "GASTO_EVITABLE",
            "entra_subtotal_reclamable": False,
            "componente": "energia_reactiva",
            "importe_facturado": f"{reactiva:.2f}",
            "importe_esperado": "0.00",
            "diferencia": f"{reactiva:.2f}",
            "porcentaje_desvio": 100.0,
            "detalle_calculo": f"Gasto potencialmente reducible por energía reactiva ({factura.moneda} {reactiva:.2f}), sujeto a evaluación técnica.",
            "evidencia_aplicada": "Cargo energia_reactiva liquidado en comprobante.",
            "evidencias": [],
            "moneda": factura.moneda,
            "version_regla": VERSION_REGLA_TARIFARIA,
        })

    iva_cobrado = sum((c.importe for c in factura.componentes if c.concepto == "impuesto_iva" and c.importe > 0), Decimal("0.00"))
    if iva_cobrado > Decimal("0.00") and factura.totales.subtotal_energia and factura.totales.subtotal_energia > Decimal("0.00"):
        ratio_iva = (iva_cobrado / factura.totales.subtotal_energia).quantize(Decimal("0.0001"))
        if ratio_iva > Decimal("0.275"):
            hallazgos_puntuales.append({
                "codigo_hallazgo": "H-008",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": "impuesto_iva",
                "importe_facturado": f"{iva_cobrado:.2f}",
                "importe_esperado": f"{iva_cobrado:.2f}",
                "diferencia": "0.00",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Relación IVA / subtotal energía ({ratio_iva * 100:.2f}%) requiere verificación de base imponible y condición fiscal.",
                "evidencia_aplicada": "Pendiente regla fiscal jurisdiccional.",
                "evidencias": [],
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })

    if factura.lectura.anterior is not None and factura.lectura.actual is not None and factura.consumo_facturado_kwh is not None:
        if factura.lectura.actual >= factura.lectura.anterior:
            diff_lecturas = factura.lectura.actual - factura.lectura.anterior
            if abs(diff_lecturas - factura.consumo_facturado_kwh) > 2:
                hallazgos_puntuales.append({
                    "codigo_hallazgo": "H-010",
                    "tipo_resultado": "INDICIO_PENDIENTE",
                    "entra_subtotal_reclamable": False,
                    "componente": "consistencia_lecturas",
                    "importe_facturado": str(factura.consumo_facturado_kwh),
                    "importe_esperado": str(diff_lecturas),
                    "diferencia": "0.00",
                    "porcentaje_desvio": 0.0,
                    "detalle_calculo": f"Consumo facturado ({factura.consumo_facturado_kwh} kWh) difiere de resta de lecturas ({diff_lecturas} kWh).",
                    "evidencia_aplicada": "Lectura anterior, lectura actual y consumo liquidado.",
                    "evidencias": [],
                    "moneda": factura.moneda,
                    "version_regla": VERSION_REGLA_TARIFARIA,
                })

    return hallazgos_puntuales


def auditar_normativa(factura: FacturaCanonica) -> Tuple[List[Dict[str, Any]], str, str]:
    if not factura.extraccion.cierre_aritmetico or factura.extraccion.confianza < 0.85 or factura.extraccion.estado == "EN_REVISION":
        return [], "EN_REVISION", "Confianza insuficiente o cierre aritmético fallido; evaluación económica bloqueada."

    if factura.emisor.tipo in ("generadora_mater", "comercializador_mater"):
        return [], "AUDITORIA_INCOMPLETA", "Contrato MATER requiere validación contra condiciones contractuales particulares."

    era_ok, motivo_era = validar_era_regulatoria(
        pais=factura.pais,
        era_id=factura.era_regulatoria,
        periodo_desde=factura.periodo.desde,
        periodo_hasta=factura.periodo.hasta,
    )
    if not era_ok:
        return [], "AUDITORIA_INCOMPLETA", motivo_era or "ERA_INCOMPATIBLE_CON_PERIODO"

    hallazgos: List[Dict[str, Any]] = []
    hallazgos.extend(_analizar_patrones_longitudinales(factura))
    hallazgos.extend(_auditar_componentes_puntuales(factura))

    if not factura.consumo_facturado_kwh or factura.consumo_facturado_kwh <= 0:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin consumo kWh verificado para contraste tarifario."

    componentes_a_auditar = [c for c in factura.componentes if c.concepto in ("cargo_fijo", "energia_activa")]
    if not componentes_a_auditar:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin componentes tarifarios contrastables en la factura."

    selecciones: List[Tuple[Any, Dict[str, Any]]] = []
    for comp in componentes_a_auditar:
        sel = seleccionar_tarifa_aplicable(
            pais=factura.pais,
            emisor=factura.emisor.nombre,
            era_regulatoria=factura.era_regulatoria,
            clase_tarifaria=factura.clase,
            componente=comp.concepto,
            nivel_subsidio=factura.nivel_subsidio,
            periodo_desde=factura.periodo.desde,
            periodo_hasta=factura.periodo.hasta,
        )
        if sel["estado"] != "APLICABLE":
            return hallazgos, "AUDITORIA_INCOMPLETA", f"{sel['estado']}: {sel['motivo']}"
        selecciones.append((comp, sel["tarifa"]))

    for comp, tarifa in selecciones:
        tarifa_unit = Decimal(str(tarifa["valor"]))
        consumo = Decimal(factura.consumo_facturado_kwh)
        esperado = (tarifa_unit * consumo).quantize(Decimal("0.01"))
        diferencia = comp.importe - esperado
        formula = f"{tarifa_unit} {tarifa['unidad']} * {consumo} kWh = {esperado} {factura.moneda}"

        evidencia_obj = EvidenciaTarifaria(
            tarifa_id=int(tarifa["id"]),
            tarifa_version=str(tarifa.get("version") or "1.0"),
            origen=str(tarifa["origen"]),
            referencia_documental=str(tarifa["referencia_documental"]),
            fuente_url=tarifa.get("fuente_url"),
            documento_sha256=str(tarifa["documento_sha256"]),
            ubicacion_documental=str(tarifa["ubicacion_documental"]),
            vigencia_desde=date.fromisoformat(str(tarifa["vigencia_desde"])),
            vigencia_hasta=date.fromisoformat(str(tarifa["vigencia_hasta"])) if tarifa.get("vigencia_hasta") else None,
            valor_aplicado=tarifa_unit,
            unidad=str(tarifa["unidad"]),
            validada_por=str(tarifa["validada_por"]),
            validada_en=datetime.fromisoformat(str(tarifa["validada_en"])),
        )
        evidencia_dump = evidencia_obj.model_dump(mode="json")
        resumen_ev = (
            f"{evidencia_obj.referencia_documental} ({evidencia_obj.ubicacion_documental}) · "
            f"SHA256:{evidencia_obj.documento_sha256[:12]} · Validada por {evidencia_obj.validada_por}"
        )

        if diferencia > TOLERANCIA_DIFERENCIA:
            pct = float((diferencia / esperado) * Decimal("100")) if esperado > 0 else 0.0
            hallazgos.append({
                "codigo_hallazgo": "H-004",
                "tipo_resultado": "COBRO_INDEBIDO",
                "entra_subtotal_reclamable": True,
                "componente": comp.concepto,
                "importe_facturado": f"{comp.importe:.2f}",
                "importe_esperado": f"{esperado:.2f}",
                "diferencia": f"{diferencia:.2f}",
                "porcentaje_desvio": round(pct, 2),
                "detalle_calculo": f"Facturado: {factura.moneda} {comp.importe:.2f} vs Esperado: {factura.moneda} {esperado:.2f} ({formula})",
                "evidencia_aplicada": resumen_ev,
                "evidencias": [evidencia_dump],
                "formula_calculo": formula,
                "datos_utilizados": {"consumo_kwh": factura.consumo_facturado_kwh, "valor_unitario": str(tarifa_unit), "unidad": tarifa["unidad"]},
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })
        elif diferencia < -TOLERANCIA_DIFERENCIA:
            hallazgos.append({
                "codigo_hallazgo": "H-004",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": comp.concepto,
                "importe_facturado": f"{comp.importe:.2f}",
                "importe_esperado": f"{esperado:.2f}",
                "diferencia": f"{diferencia:.2f}",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Diferencia a favor del usuario ({factura.moneda} {comp.importe:.2f} vs {factura.moneda} {esperado:.2f}). No reclamable.",
                "evidencia_aplicada": resumen_ev,
                "evidencias": [evidencia_dump],
                "formula_calculo": formula,
                "datos_utilizados": {"consumo_kwh": factura.consumo_facturado_kwh, "valor_unitario": str(tarifa_unit)},
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })

    if any(h["tipo_resultado"] == "COBRO_INDEBIDO" and h["entra_subtotal_reclamable"] for h in hallazgos):
        return hallazgos, "CON_DIFERENCIA", "Diferencia económica demostrada contra tarifa aprobada y vigente."
    if hallazgos:
        return hallazgos, "CON_OPORTUNIDAD", "Control tarifario completado sin cobro indebido; existen gastos evitables o indicios."
    return hallazgos, "AUDITADA_LIMPIA", "Control tarifario de energía completado sin diferencias dentro del alcance declarado."


def _auditar_componentes_puntuales(factura: FacturaCanonica) -> List[Dict[str, Any]]:
    hallazgos_puntuales: List[Dict[str, Any]] = []

    reactiva = sum((c.importe for c in factura.componentes if c.concepto == "energia_reactiva" and c.importe > 0), Decimal("0.00"))
    if reactiva > Decimal("0.00"):
        hallazgos_puntuales.append({
            "codigo_hallazgo": "H-007",
            "tipo_resultado": "GASTO_EVITABLE",
            "entra_subtotal_reclamable": False,
            "componente": "energia_reactiva",
            "importe_facturado": f"{reactiva:.2f}",
            "importe_esperado": "0.00",
            "diferencia": f"{reactiva:.2f}",
            "porcentaje_desvio": 100.0,
            "detalle_calculo": f"Gasto potencialmente reducible por energía reactiva ({factura.moneda} {reactiva:.2f}).",
            "evidencia_aplicada": "Cargo energia_reactiva liquidado en comprobante.",
            "evidencias": [],
            "moneda": factura.moneda,
            "version_regla": VERSION_REGLA_TARIFARIA,
        })

    iva_cobrado = sum((c.importe for c in factura.componentes if c.concepto == "impuesto_iva" and c.importe > 0), Decimal("0.00"))
    if iva_cobrado > Decimal("0.00") and factura.totales.subtotal_energia and factura.totales.subtotal_energia > Decimal("0.00"):
        ratio_iva = (iva_cobrado / factura.totales.subtotal_energia).quantize(Decimal("0.0001"))
        if ratio_iva > Decimal("0.275"):
            hallazgos_puntuales.append({
                "codigo_hallazgo": "H-008",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": "impuesto_iva",
                "importe_facturado": f"{iva_cobrado:.2f}",
                "importe_esperado": f"{iva_cobrado:.2f}",
                "diferencia": "0.00",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Relación IVA / subtotal energía ({ratio_iva * 100:.2f}%) requiere verificación fiscal.",
                "evidencia_aplicada": "Pendiente regla fiscal jurisdiccional.",
                "evidencias": [],
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })

    if factura.lectura.anterior is not None and factura.lectura.actual is not None and factura.consumo_facturado_kwh is not None:
        if factura.lectura.actual >= factura.lectura.anterior:
            diff_lecturas = factura.lectura.actual - factura.lectura.anterior
            if abs(diff_lecturas - factura.consumo_facturado_kwh) > 2:
                hallazgos_puntuales.append({
                    "codigo_hallazgo": "H-010",
                    "tipo_resultado": "INDICIO_PENDIENTE",
                    "entra_subtotal_reclamable": False,
                    "componente": "consistencia_lecturas",
                    "importe_facturado": str(factura.consumo_facturado_kwh),
                    "importe_esperado": str(diff_lecturas),
                    "diferencia": "0.00",
                    "porcentaje_desvio": 0.0,
                    "detalle_calculo": f"Consumo facturado ({factura.consumo_facturado_kwh} kWh) difiere de resta de lecturas ({diff_lecturas} kWh).",
                    "evidencia_aplicada": "Lectura anterior, lectura actual y consumo liquidado.",
                    "evidencias": [],
                    "moneda": factura.moneda,
                    "version_regla": VERSION_REGLA_TARIFARIA,
                })

    return hallazgos_puntuales


def auditar_normativa(factura: FacturaCanonica) -> Tuple[List[Dict[str, Any]], str, str]:
    if not factura.extraccion.cierre_aritmetico or factura.extraccion.confianza < 0.85 or factura.extraccion.estado == "EN_REVISION":
        return [], "EN_REVISION", "Confianza insuficiente o cierre aritmético fallido; evaluación económica bloqueada."

    if factura.emisor.tipo in ("generadora_mater", "comercializador_mater"):
        return [], "AUDITORIA_INCOMPLETA", "Contrato MATER requiere validación contra condiciones contractuales particulares."

    era_ok, motivo_era = validar_era_regulatoria(
        pais=factura.pais, era_id=factura.era_regulatoria,
        periodo_desde=factura.periodo.desde, periodo_hasta=factura.periodo.hasta,
    )
    if not era_ok:
        return [], "AUDITORIA_INCOMPLETA", motivo_era or "ERA_INCOMPATIBLE_CON_PERIODO"

    hallazgos: List[Dict[str, Any]] = []
    hallazgos.extend(_analizar_patrones_longitudinales(factura))
    hallazgos.extend(_auditar_componentes_puntuales(factura))

    if not factura.consumo_facturado_kwh or factura.consumo_facturado_kwh <= 0:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin consumo kWh verificado para contraste tarifario."

    componentes_a_auditar = [c for c in factura.componentes if c.concepto in ("cargo_fijo", "energia_activa")]
    if not componentes_a_auditar:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin componentes tarifarios contrastables."

    selecciones: List[Tuple[Any, Dict[str, Any]]] = []
    for comp in componentes_a_auditar:
        sel = seleccionar_tarifa_aplicable(
            pais=factura.pais, emisor=factura.emisor.nombre, era_regulatoria=factura.era_regulatoria,
            clase_tarifaria=factura.clase, componente=comp.concepto, nivel_subsidio=factura.nivel_subsidio,
            periodo_desde=factura.periodo.desde, periodo_hasta=factura.periodo.hasta,
        )
        if sel["estado"] != "APLICABLE":
            return hallazgos, "AUDITORIA_INCOMPLETA", f"{sel['estado']}: {sel['motivo']}"
        selecciones.append((comp, sel["tarifa"]))

    for comp, tarifa in selecciones:
        tarifa_unit = Decimal(str(tarifa["valor"]))
        consumo = Decimal(factura.consumo_facturado_kwh)
        esperado = (tarifa_unit * consumo).quantize(Decimal("0.01"))
        diferencia = comp.importe - esperado
        formula = f"{tarifa_unit} {tarifa['unidad']} * {consumo} kWh = {esperado} {factura.moneda}"

        evidencia_obj = EvidenciaTarifaria(
            tarifa_id=int(tarifa["id"]),
            tarifa_version=str(tarifa.get("version") or "1.0"),
            origen=str(tarifa["origen"]),
            referencia_documental=str(tarifa["referencia_documental"]),
            fuente_url=tarifa.get("fuente_url"),
            documento_sha256=str(tarifa["documento_sha256"]),
            ubicacion_documental=str(tarifa["ubicacion_documental"]),
            vigencia_desde=date.fromisoformat(str(tarifa["vigencia_desde"])),
            vigencia_hasta=date.fromisoformat(str(tarifa["vigencia_hasta"])) if tarifa.get("vigencia_hasta") else None,
            valor_aplicado=tarifa_unit,
            unidad=str(tarifa["unidad"]),
            validada_por=str(tarifa["validada_por"]),
            validada_en=datetime.fromisoformat(str(tarifa["validada_en"])),
        )
        evidencia_dump = evidencia_obj.model_dump(mode="json")
        resumen_ev = f"{evidencia_obj.referencia_documental} ({evidencia_obj.ubicacion_documental}) · SHA256:{evidencia_obj.documento_sha256[:12]} · Validada por {evidencia_obj.validada_por}"

        if diferencia > TOLERANCIA_DIFERENCIA:
            pct = float((diferencia / esperado) * Decimal("100")) if esperado > 0 else 0.0
            hallazgos.append({
                "codigo_hallazgo": "H-004",
                "tipo_resultado": "COBRO_INDEBIDO",
                "entra_subtotal_reclamable": True,
                "componente": comp.concepto,
                "importe_facturado": f"{comp.importe:.2f}",
                "importe_esperado": f"{esperado:.2f}",
                "diferencia": f"{diferencia:.2f}",
                "porcentaje_desvio": round(pct, 2),
                "detalle_calculo": f"Facturado: {factura.moneda} {comp.importe:.2f} vs Esperado: {factura.moneda} {esperado:.2f} ({formula})",
                "evidencia_aplicada": resumen_ev,
                "evidencias": [evidencia_dump],
                "formula_calculo": formula,
                "datos_utilizados": {"consumo_kwh": factura.consumo_facturado_kwh, "valor_unitario": str(tarifa_unit), "unidad": tarifa["unidad"]},
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })
        elif diferencia < -TOLERANCIA_DIFERENCIA:
            hallazgos.append({
                "codigo_hallazgo": "H-004",
                "tipo_resultado": "INDICIO_PENDIENTE",
                "entra_subtotal_reclamable": False,
                "componente": comp.concepto,
                "importe_facturado": f"{comp.importe:.2f}",
                "importe_esperado": f"{esperado:.2f}",
                "diferencia": f"{diferencia:.2f}",
                "porcentaje_desvio": 0.0,
                "detalle_calculo": f"Diferencia a favor del usuario ({factura.moneda} {comp.importe:.2f} vs {factura.moneda} {esperado:.2f}). No reclamable.",
                "evidencia_aplicada": resumen_ev,
                "evidencias": [evidencia_dump],
                "formula_calculo": formula,
                "datos_utilizados": {"consumo_kwh": factura.consumo_facturado_kwh, "valor_unitario": str(tarifa_unit)},
                "moneda": factura.moneda,
                "version_regla": VERSION_REGLA_TARIFARIA,
            })

    if any(h["tipo_resultado"] == "COBRO_INDEBIDO" and h["entra_subtotal_reclamable"] for h in hallazgos):
        return hallazgos, "CON_DIFERENCIA", "Diferencia económica demostrada contra tarifa aprobada y vigente."
    if hallazgos:
        return hallazgos, "CON_OPORTUNIDAD", "Control tarifario completado sin cobro indebido; existen gastos evitables o indicios."
    return hallazgos, "AUDITADA_LIMPIA", "Control tarifario de energía completado sin diferencias dentro del alcance declarado."
