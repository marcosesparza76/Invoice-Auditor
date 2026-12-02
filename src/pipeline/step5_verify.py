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

    # Abstenci?n honesta: sin cuadro tarifario vigente no se emite AUDITADA_LIMPIA
    if not tarifas:
        if any(h["tipo_resultado"] == "COBRO_INDEBIDO" for h in hallazgos):
            return hallazgos, "CON_DIFERENCIA", "Cobro indebido detectado (contraste tarifario parcial sin cuadro cargado)."
        if hallazgos:
            return hallazgos, "CON_OPORTUNIDAD", "Oportunidad o indicio detectado (sin cuadro tarifario completo)."
        return hallazgos, "AUDITORIA_INCOMPLETA", "Sin cuadro tarifario independiente cargado para esta clase y vigencia."

    for comp in factura.componentes:
        if comp.concepto not in ("cargo_fijo", "energia_activa"):
            continue
        reglas = [t for t in tarifas if t["componente"] == comp.concepto]
        if not reglas:
            continue

        regla = reglas[-1]
        tarifa_unit = Decimal(regla["valor"])
        unidad = regla["unidad"].lower()
        if unidad in ("mes", "ars/mes"):
            meses = (Decimal(factura.periodo.dias) / Decimal("30")).quantize(Decimal("0.01"))
            esperado = (tarifa_unit * meses).quantize(Decimal("0.01"))
            detalle = f"{tarifa_unit} /mes x {meses} meses ({factura.periodo.dias} d?as)"
        elif unidad in ("bimestre", "ars/bimestre"):
            bimestres = (Decimal(factura.periodo.dias) / Decimal("60")).quantize(Decimal("0.01"))
            esperado = (tarifa_unit * bimestres).quantize(Decimal("0.01"))
            detalle = f"{tarifa_unit} /bimestre x {bimestres} bimestres ({factura.periodo.dias} d?as)"
        elif unidad in ("kwh", "ars/kwh"):
            esperado = (tarifa_unit * Decimal(factura.consumo_facturado_kwh)).quantize(Decimal("0.01"))
            detalle = f"{tarifa_unit} /kWh x {factura.consumo_facturado_kwh} kWh"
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
        return hallazgos, "CON_DIFERENCIA", "Diferencia econ?mica demostrada contra norma o cuadro vigente."
    if hallazgos:
        return hallazgos, "CON_OPORTUNIDAD", "Sin cobro indebido demostrado, pero existe gasto evitable o indicio."
    return hallazgos, "AUDITADA_LIMPIA", "Todos los controles aplicables se completaron sin diferencias."
