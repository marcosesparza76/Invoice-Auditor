import json
from datetime import date
from decimal import Decimal
from typing import List, Dict, Any, Tuple

from src.core.schema import FacturaCanonica
from src.core.database import get_connection, init_db

TOLERANCIA_DIFERENCIA = Decimal("5.00")


def _analizar_patrones_longitudinales(factura: FacturaCanonica) -> List[Dict[str, Any]]:
    init_db()
    hallazgos_hist: List[Dict[str, Any]] = []

    with get_connection() as conn:
        previos = conn.execute("""
            SELECT numero_factura, periodo_desde, periodo_hasta, json_canonico_anon
            FROM expedientes_auditoria
            WHERE suministro_anon = ? AND numero_factura != ?
            ORDER BY periodo_desde DESC
            LIMIT 24
        """, (factura.suministro.valor, factura.numero_factura)).fetchall()

    # H-001: Cargo ajeno al suministro -> INDICIO_PENDIENTE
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
        })

    # H-003: Solapamiento de períodos -> INDICIO_PENDIENTE (sin proporcional del total como perjuicio)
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
                "detalle_calculo": (
                    f"Solapamiento de {dias_solapados} día(s) ({inicio_solape} al {fin_solape}) "
                    f"con factura N° {row['numero_factura']}. Requiere conciliación cargo a cargo."
                ),
                "evidencia_aplicada": f"Serie histórica SUM_ · Comprobante relacionado N° {row['numero_factura']}.",
            })
            break

    # H-005: Lecturas estimadas reiteradas -> INDICIO_PENDIENTE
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
                "detalle_calculo": f"Lectura estimada reiterada ({estimadas_previas + 1} ciclos seguidos). Requiere lectura real y reconciliación.",
                "evidencia_aplicada": "Historial de lecturas estimadas consecutivas.",
            })

    # H-009: Regla económica desactivada hasta implementar conciliación completa de notas de crédito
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
                "evidencia_aplicada": "Pendiente regla fiscal jurisdiccional y condición frente al IVA.",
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
                })

    return hallazgos_puntuales


def auditar_normativa(factura: FacturaCanonica) -> Tuple[List[Dict[str, Any]], str, str]:
    if not factura.extraccion.cierre_aritmetico or factura.extraccion.confianza < 0.85 or factura.extraccion.estado == "EN_REVISION":
        return [], "EN_REVISION", "Confianza insuficiente o cierre aritmético fallido; evaluación económica bloqueada."

    if factura.emisor.tipo in ("generadora_mater", "comercializador_mater"):
        return [], "AUDITORIA_INCOMPLETA", "Contrato MATER requiere validación contra condiciones contractuales particulares."

    hallazgos: List[Dict[str, Any]] = []
    hallazgos.extend(_analizar_patrones_longitudinales(factura))
    hallazgos.extend(_auditar_componentes_puntuales(factura))

    if not factura.consumo_facturado_kwh or factura.consumo_facturado_kwh <= 0:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin consumo kWh verificado para contraste tarifario."

    with get_connection() as conn:
        if factura.nivel_subsidio:
            tarifas = conn.execute("""
                SELECT * FROM tabla_tarifaria
                WHERE pais = ? AND era_regulatoria = ? AND emisor = ? AND clase_tarifaria = ?
                  AND (nivel_subsidio = ? OR nivel_subsidio IS NULL OR nivel_subsidio = '')
                  AND vigencia_desde <= ? AND (vigencia_hasta IS NULL OR vigencia_hasta >= ?)
                ORDER BY vigencia_desde ASC
            """, (
                factura.pais, factura.era_regulatoria, factura.emisor.nombre, factura.clase,
                factura.nivel_subsidio, factura.periodo.hasta.isoformat(), factura.periodo.desde.isoformat()
            )).fetchall()
        else:
            tarifas = conn.execute("""
                SELECT * FROM tabla_tarifaria
                WHERE pais = ? AND era_regulatoria = ? AND emisor = ? AND clase_tarifaria = ?
                  AND vigencia_desde <= ? AND (vigencia_hasta IS NULL OR vigencia_hasta >= ?)
                ORDER BY vigencia_desde ASC
            """, (
                factura.pais, factura.era_regulatoria, factura.emisor.nombre,
                factura.clase, factura.periodo.hasta.isoformat(), factura.periodo.desde.isoformat()
            )).fetchall()

    if not tarifas:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin cuadro tarifario vigente para país, emisor, clase y subsidio."

    controles_completados = 0
    for comp in factura.componentes:
        if comp.concepto not in ("cargo_fijo", "energia_activa"):
            continue
        reglas = [t for t in tarifas if t["componente"] == comp.concepto]
        if not reglas:
            return hallazgos, "AUDITORIA_INCOMPLETA", f"Falta tarifa vigente para el componente '{comp.concepto}'."
        if len(reglas) > 1:
            return hallazgos, "AUDITORIA_INCOMPLETA", "El período atraviesa cambios tarifarios. Cálculo por tramos pendiente."

        regla = reglas[0]
        if date.fromisoformat(regla["vigencia_desde"]) > factura.periodo.desde or (
            regla["vigencia_hasta"] and date.fromisoformat(regla["vigencia_hasta"]) < factura.periodo.hasta
        ):
            return hallazgos, "AUDITORIA_INCOMPLETA", f"La tarifa de '{comp.concepto}' no cubre el período completo."

        unidad = regla["unidad"].lower()
        if unidad in ("mes", "ars/mes", "bimestre", "ars/bimestre"):
            return hallazgos, "AUDITORIA_INCOMPLETA", f"Convención de prorrateo para '{comp.concepto}' ({unidad}) pendiente de homologación."
        if unidad not in ("kwh", "ars/kwh"):
            return hallazgos, "AUDITORIA_INCOMPLETA", f"Unidad tarifaria no soportada: {regla['unidad']}."

        tarifa_unit = Decimal(regla["valor"])
        esperado = (tarifa_unit * Decimal(factura.consumo_facturado_kwh)).quantize(Decimal("0.01"))
        diferencia = comp.importe - esperado
        controles_completados += 1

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
                "detalle_calculo": f"Facturado: {comp.importe:.2f} vs Esperado: {esperado:.2f} ({tarifa_unit}/kWh x {factura.consumo_facturado_kwh} kWh)",
                "evidencia_aplicada": f"Tabla tarifaria vigente ({regla['vigencia_desde']}..{regla['vigencia_hasta'] or 'vigente'}) · {regla['fuente_url']}",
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
                "detalle_calculo": f"Diferencia a favor del usuario o bonificación ({comp.importe:.2f} vs {esperado:.2f}). No reclamable.",
                "evidencia_aplicada": f"Tabla tarifaria vigente ({regla['vigencia_desde']})",
            })

    if controles_completados == 0:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Ningún componente pudo contrastarse completamente."
    if any(h["tipo_resultado"] == "COBRO_INDEBIDO" and h["entra_subtotal_reclamable"] for h in hallazgos):
        return hallazgos, "CON_DIFERENCIA", "Diferencia económica demostrada contra cuadro tarifario vigente."
    if hallazgos:
        return hallazgos, "CON_OPORTUNIDAD", "Sin cobro indebido demostrado, pero existe gasto evitable o indicio."
    return hallazgos, "AUDITADA_LIMPIA", "Todos los controles aplicables se completaron sin diferencias."
