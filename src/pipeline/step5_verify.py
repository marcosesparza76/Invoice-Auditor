import json
from datetime import date
from decimal import Decimal
from typing import List, Dict, Any, Tuple

from src.core.schema import FacturaCanonica
from src.core.database import get_connection, init_db


def _analizar_patrones_longitudinales(factura: FacturaCanonica) -> List[Dict[str, Any]]:
    """
    Analiza serie histórica del mismo suministro (SUM_):
    - H-001: Cargo ajeno al suministro (INDICIO_PENDIENTE, no reclamable sin contrato/consentimiento).
    - H-003: Solapamiento de períodos facturados (COBRO_INDEBIDO, reclamable).
    - H-005: Lecturas estimadas reiteradas (INDICIO_PENDIENTE, sin monto asignado).
    - H-009: Crédito o refacturación reconocida y no acreditada en ciclo posterior (COBRO_INDEBIDO).
    """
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

    # H-001: Cargo ajeno al suministro -> INDICIO_PENDIENTE (nunca suma al subtotal reclamable)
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
            "detalle_calculo": (
                f"Indicio de cargo ajeno al suministro por {factura.moneda} {total_no_reg:.2f} "
                f"(previas: {repeticiones}). Requiere verificar consentimiento/habilitación."
            ),
        })

    # H-003: Solapamiento de días facturados -> COBRO_INDEBIDO
    for row in previos:
        p_desde_prev = date.fromisoformat(row["periodo_desde"])
        p_hasta_prev = date.fromisoformat(row["periodo_hasta"])
        inicio_solape = max(factura.periodo.desde, p_desde_prev)
        fin_solape = min(factura.periodo.hasta, p_hasta_prev)
        dias_solapados = (fin_solape - inicio_solape).days
        if dias_solapados > 1:
            costo_diario = factura.totales.total / Decimal(max(factura.periodo.dias, 1))
            perjuicio_est = (costo_diario * Decimal(dias_solapados)).quantize(Decimal("0.01"))
            hallazgos_hist.append({
                "codigo_hallazgo": "H-003",
                "tipo_resultado": "COBRO_INDEBIDO",
                "entra_subtotal_reclamable": True,
                "componente": "periodo_duplicado",
                "importe_facturado": f"{factura.totales.total:.2f}",
                "importe_esperado": f"{(factura.totales.total - perjuicio_est):.2f}",
                "diferencia": f"{perjuicio_est:.2f}",
                "porcentaje_desvio": round((dias_solapados / max(factura.periodo.dias, 1)) * 100.0, 2),
                "detalle_calculo": f"Solapamiento de {dias_solapados} día(s) con factura N° {row['numero_factura']}.",
            })
            break

    # H-005: Lectura estimada reiterada -> INDICIO_PENDIENTE (sin monto asignado)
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
                "detalle_calculo": f"Lectura estimada reiterada ({estimadas_previas + 1} ciclos seguidos). Requiere reconciliación.",
            })

    # H-009: Crédito o bonificación reconocida en factura previa y no acreditada
    if previos:
        try:
            data_ult = json.loads(previos["json_canonico_anon"])
            creditos_pend = [
                Decimal(str(comp.get("importe", "0")))
                for comp in data_ult.get("componentes", [])
                if comp.get("concepto") == "bonificacion_ajuste" and Decimal(str(comp.get("importe", "0"))) < Decimal("0.00")
            ]
            if creditos_pend and not any(c.concepto == "bonificacion_ajuste" and c.importe < 0 for c in factura.componentes):
                monto_cred = abs(sum(creditos_pend, Decimal("0.00")))
                hallazgos_hist.append({
                    "codigo_hallazgo": "H-009",
                    "tipo_resultado": "COBRO_INDEBIDO",
                    "entra_subtotal_reclamable": True,
                    "componente": "credito_no_acreditado",
                    "importe_facturado": f"{factura.totales.total:.2f}",
                    "importe_esperado": f"{(factura.totales.total - monto_cred):.2f}",
                    "diferencia": f"{monto_cred:.2f}",
                    "porcentaje_desvio": round(float((monto_cred / max(factura.totales.total, Decimal("1"))) * Decimal("100")), 2),
                    "detalle_calculo": f"Ajuste/crédito previo de {factura.moneda} {monto_cred:.2f} (factura N° {previos['numero_factura']}) sin reflejo posterior.",
                })
        except Exception:
            pass

    return hallazgos_hist

def _auditar_componentes_puntuales(factura: FacturaCanonica) -> List[Dict[str, Any]]:
    """
    - H-007: Penalidad por energía reactiva -> GASTO_EVITABLE (no entra al subtotal reclamable).
    - H-008: Base imponible / tope IVA -> COBRO_INDEBIDO (entra al subtotal reclamable).
    - H-010: Consistencia interna entre lecturas y consumo facturado -> INDICIO_PENDIENTE.
    """
    hallazgos_puntuales: List[Dict[str, Any]] = []

    # H-007: Energía reactiva -> GASTO_EVITABLE (nunca se suma como cobro indebido reclamable)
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
            "detalle_calculo": f"Gasto evitable por energía reactiva / bajo coseno fi ({factura.moneda} {reactiva:.2f}). No reclamable como cobro indebido.",
        })

    # H-008: Control de base imponible / tope IVA -> COBRO_INDEBIDO
    iva_cobrado = sum((c.importe for c in factura.componentes if c.concepto == "impuesto_iva" and c.importe > 0), Decimal("0.00"))
    if iva_cobrado > Decimal("0.00") and factura.totales.subtotal_energia and factura.totales.subtotal_energia > Decimal("0.00"):
        es_res = any(k in factura.clase.upper() for k in ("T1R", "B1", "RESIDENCIAL", "1C"))
        aliq = Decimal("0.21") if es_res else Decimal("0.27")
        iva_max = (factura.totales.subtotal_energia * aliq).quantize(Decimal("0.01"))
        if iva_cobrado > iva_max + Decimal("2.00"):
            exceso = iva_cobrado - iva_max
            hallazgos_puntuales.append({
                "codigo_hallazgo": "H-008",
                "tipo_resultado": "COBRO_INDEBIDO",
                "entra_subtotal_reclamable": True,
                "componente": "impuesto_iva",
                "importe_facturado": f"{iva_cobrado:.2f}",
                "importe_esperado": f"{iva_max:.2f}",
                "diferencia": f"{exceso:.2f}",
                "porcentaje_desvio": round(float((exceso / iva_max) * Decimal("100")), 2),
                "detalle_calculo": f"IVA ({iva_cobrado:.2f}) supera tope legal de {int(aliq*100)}% sobre subtotal energía ({factura.totales.subtotal_energia:.2f}).",
            })

    # H-010: Consistencia interna entre lecturas y consumo facturado -> INDICIO_PENDIENTE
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
                    "detalle_calculo": f"Consumo facturado ({factura.consumo_facturado_kwh} kWh) difiere de resta de lecturas ({diff_lecturas} kWh). Verificar constante de medidor.",
                })

    return hallazgos_puntuales


def auditar_normativa(factura: FacturaCanonica) -> Tuple[List[Dict[str, Any]], str, str]:
    """
    Capa 5B: Motor Determinístico de Auditoría con Abstención Honesta.
    Retorna: (hallazgos, estado_auditoria, motivo_estado)
    """
    hallazgos: List[Dict[str, Any]] = []
    hallazgos.extend(_analizar_patrones_longitudinales(factura))
    hallazgos.extend(_auditar_componentes_puntuales(factura))

    # Aislamiento MATER: contratos mayoristas no comparten reglas de distribución residencial
    if factura.emisor.tipo == "comercializador_mater":
        estado = "CON_DIFERENCIA" if any(h["tipo_resultado"] == "COBRO_INDEBIDO" for h in hallazgos) else "AUDITORIA_INCOMPLETA"
        return hallazgos, estado, "Contrato MATER requiere validación contra condiciones contractuales particulares."

    if not factura.consumo_facturado_kwh or factura.consumo_facturado_kwh <= 0:
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin consumo kWh verificado para contraste tarifario."

    with get_connection() as conn:
        cols_tarifas = [r["name"] for r in conn.execute("PRAGMA table_info(cuadros_tarifarios)").fetchall()]
        if "nivel_subsidio" in cols_tarifas and factura.nivel_subsidio:
            tarifas = conn.execute("""
                SELECT * FROM cuadros_tarifarios
                WHERE pais = ? AND era_regulatoria = ? AND emisor = ? AND clase = ?
                  AND (nivel_subsidio = ? OR nivel_subsidio IS NULL)
                  AND vigencia_desde <= ? AND (vigencia_hasta IS NULL OR vigencia_hasta >= ?)
            """, (
                factura.pais, factura.era_regulatoria, factura.emisor.nombre, factura.clase,
                factura.nivel_subsidio, factura.periodo.hasta.isoformat(), factura.periodo.desde.isoformat()
            )).fetchall()
        else:
            tarifas = conn.execute("""
                SELECT * FROM cuadros_tarifarios
                WHERE pais = ? AND era_regulatoria = ? AND emisor = ? AND clase = ?
                  AND vigencia_desde <= ? AND (vigencia_hasta IS NULL OR vigencia_hasta >= ?)
            """, (
                factura.pais, factura.era_regulatoria, factura.emisor.nombre,
                factura.clase, factura.periodo.hasta.isoformat(), factura.periodo.desde.isoformat()
            )).fetchall()

    # Abstención honesta: sin cuadro tarifario vigente no se emite AUDITADA_LIMPIA
    if not tarifas:
        if any(h["tipo_resultado"] == "COBRO_INDEBIDO" for h in hallazgos):
            return hallazgos, "CON_DIFERENCIA", "Cobro indebido detectado (contraste tarifario parcial sin cuadro cargado)."
        if hallazgos:
            return hallazgos, "CON_OPORTUNIDAD", "Oportunidad o indicio detectado (sin cuadro tarifario completo)."
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin cuadro tarifario independiente cargado para esta clase y vigencia."

    for comp in factura.componentes:
        if comp.concepto not in ("cargo_fijo", "energia_activa"):
            continue
        regla = next((t for t in tarifas if t["concepto"] == comp.concepto), None)
        if not regla:
            continue

        tarifa_unit = Decimal(regla["valor_unitario"])
        unidad = regla["unidad"]
        if unidad == "ARS/mes":
            meses = (Decimal(factura.periodo.dias) / Decimal("30")).quantize(Decimal("0.01"))
            esperado = (tarifa_unit * meses).quantize(Decimal("0.01"))
            detalle = f"{tarifa_unit} ARS/mes x {meses} meses ({factura.periodo.dias} días)"
        elif unidad == "ARS/bimestre":
            bimestres = (Decimal(factura.periodo.dias) / Decimal("60")).quantize(Decimal("0.01"))
            esperado = (tarifa_unit * bimestres).quantize(Decimal("0.01"))
            detalle = f"{tarifa_unit} ARS/bimestre x {bimestres} bimestres ({factura.periodo.dias} días)"
        elif unidad == "ARS/kWh":
            esperado = (tarifa_unit * Decimal(factura.consumo_facturado_kwh)).quantize(Decimal("0.01"))
            detalle = f"{tarifa_unit} ARS/kWh x {factura.consumo_facturado_kwh} kWh"
        else:
            continue

        diferencia = comp.importe - esperado
        if abs(diferencia) > Decimal("5.00"):
            pct = float((diferencia / esperado) * Decimal("100")) if esperado > 0 else 0.0
            codigo = "H-004" if comp.concepto == "energia_activa" else "H-006"
            hallazgos.append({
                "codigo_hallazgo": codigo,
                "tipo_resultado": "COBRO_INDEBIDO",
                "entra_subtotal_reclamable": True,
                "componente": comp.concepto,
                "importe_facturado": f"{comp.importe:.2f}",
                "importe_esperado": f"{esperado:.2f}",
                "diferencia": f"{diferencia:.2f}",
                "porcentaje_desvio": round(pct, 2),
                "detalle_calculo": f"Facturado: {comp.importe:.2f} vs Esperado: {esperado:.2f} ({detalle})"
            })

    if any(h["tipo_resultado"] == "COBRO_INDEBIDO" for h in hallazgos):
        return hallazgos, "CON_DIFERENCIA", "Diferencia económica demostrada contra norma o cuadro vigente."
    if hallazgos:
        return hallazgos, "CON_OPORTUNIDAD", "Sin cobro indebido demostrado, pero existe gasto evitable o indicio."
    return hallazgos, "AUDITADA_LIMPIA", "Todos los controles aplicables se completaron sin diferencias."
