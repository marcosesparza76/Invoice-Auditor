from datetime import date
from pathlib import Path
from typing import Dict, Any, Optional
import yaml

from src.core.database import get_connection, DB_PATH

UNIDADES_SOPORTADAS = {"kwh", "ars/kwh"}


def validar_era_regulatoria(
    pais: str,
    era_id: str,
    periodo_desde: date,
    periodo_hasta: date,
) -> tuple[bool, Optional[str]]:
    """Valida que la era regulatoria exista, pertenezca al país, cubra el período y tenga convención de fechas."""
    if periodo_desde > periodo_hasta:
        return False, "ERA_INCOMPATIBLE_CON_PERIODO: fecha inicial supera fecha final."

    eras_path = Path("config/eras_regulatorias.yaml")
    if not eras_path.exists():
        return False, "ERA_INCOMPATIBLE_CON_PERIODO: catálogo de eras no disponible."

    data = yaml.safe_load(eras_path.read_text(encoding="utf-8"))
    era = next((e for e in data.get("eras", []) if e.get("id") == era_id), None)
    if not era:
        return False, f"ERA_INCOMPATIBLE_CON_PERIODO: era '{era_id}' inexistente."

    if era.get("pais") != pais:
        return False, f"ERA_INCOMPATIBLE_CON_PERIODO: era '{era_id}' no pertenece a '{pais}'."

    if not era.get("convencion_fechas"):
        return False, f"ERA_INCOMPATIBLE_CON_PERIODO: convención de fechas no definida para '{era_id}'."

    vig_desde = date.fromisoformat(str(era["vigencia_desde"]))
    vig_hasta = date.fromisoformat(str(era["vigencia_hasta"])) if era.get("vigencia_hasta") else None

    if periodo_desde < vig_desde or (vig_hasta and periodo_hasta > vig_hasta):
        return False, f"ERA_INCOMPATIBLE_CON_PERIODO: el período ({periodo_desde}..{periodo_hasta}) excede la era '{era_id}'."

    return True, None


def seleccionar_tarifa_aplicable(
    pais: str,
    emisor: str,
    era_regulatoria: str,
    clase_tarifaria: str,
    componente: str,
    nivel_subsidio: Optional[str],
    periodo_desde: date,
    periodo_hasta: date,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Selector explícito en 9 pasos. Contesta si existe una única referencia aprobada
    y aplicable para un componente y período dados.
    """
    with get_connection(db_path) as conn:
        # Pasos 1 a 4: País, Emisor, Era regulatoria, Clase tarifaria y Componente
        filas = conn.execute(
            """
            SELECT * FROM tabla_tarifaria
            WHERE pais = ?
              AND emisor = ?
              AND era_regulatoria = ?
              AND clase_tarifaria = ?
              AND componente = ?
            ORDER BY vigencia_desde ASC
            """,
            (pais, emisor, era_regulatoria, clase_tarifaria, componente),
        ).fetchall()

    if not filas:
        return {
            "estado": "SIN_TARIFA",
            "tarifa": None,
            "motivo": f"Sin tarifa registrada para {emisor} ({clase_tarifaria} / {componente}).",
        }

    # Paso 5: Subsidio y condiciones relevantes (nunca inferir generalidad de un campo vacío)
    filas_sub = []
    for r in filas:
        req_sub = int(r["requiere_nivel_subsidio"]) if r["requiere_nivel_subsidio"] is not None else 1
        sub_fila = (r["nivel_subsidio"] or "").strip()
        if req_sub == 0 and sub_fila == "GENERAL_DECLARADO":
            filas_sub.append(r)
        else:
            if not nivel_subsidio or not str(nivel_subsidio).strip():
                return {
                    "estado": "SUBSIDIO_DESCONOCIDO",
                    "tarifa": None,
                    "motivo": "La tarifa requiere nivel de subsidio verificado.",
                }
            if sub_fila.lower() == str(nivel_subsidio).strip().lower():
                filas_sub.append(r)

    if not filas_sub:
        return {
            "estado": "SIN_TARIFA",
            "tarifa": None,
            "motivo": f"Sin tarifa para nivel de subsidio '{nivel_subsidio}' en '{componente}'.",
        }

    # Paso 6: Vigencia completa y detección de cruce de tramos
    solapadas = []
    for r in filas_sub:
        v_desde = date.fromisoformat(r["vigencia_desde"])
        v_hasta = date.fromisoformat(r["vigencia_hasta"]) if r["vigencia_hasta"] else None
        if v_desde <= periodo_hasta and (v_hasta is None or v_hasta >= periodo_desde):
            solapadas.append(r)

    if not solapadas:
        return {
            "estado": "COBERTURA_INCOMPLETA",
            "tarifa": None,
            "motivo": f"Ninguna tarifa cubre el período {periodo_desde}..{periodo_hasta}.",
        }

    # Paso 7: Aprobación documental (rechaza EJEMPLO y PENDIENTE/RECHAZADA)
    aprobadas = [
        r for r in solapadas
        if r["estado_validacion"] == "APROBADA" and r["origen"] != "EJEMPLO"
    ]
    if not aprobadas:
        return {
            "estado": "TARIFA_NO_APROBADA",
            "tarifa": None,
            "motivo": f"La tarifa de '{componente}' es de ejemplo o está pendiente de aprobación documental.",
        }

    if len(aprobadas) > 1:
        vigs = {(r["vigencia_desde"], r["vigencia_hasta"]) for r in aprobadas}
        if len(vigs) > 1:
            return {
                "estado": "CALCULO_POR_TRAMOS_PENDIENTE",
                "tarifa": None,
                "motivo": "El período atraviesa cambios tarifarios. Cálculo por tramos pendiente.",
            }
        # Paso 8: Ausencia de ambigüedad
        return {
            "estado": "TARIFAS_AMBIGUAS",
            "tarifa": None,
            "motivo": f"Existen múltiples filas aprobadas superpuestas para '{componente}'.",
        }

    elegida = dict(aprobadas[0])
    v_desde = date.fromisoformat(elegida["vigencia_desde"])
    v_hasta = date.fromisoformat(elegida["vigencia_hasta"]) if elegida["vigencia_hasta"] else None
    if v_desde > periodo_desde or (v_hasta is not None and v_hasta < periodo_hasta):
        return {
            "estado": "COBERTURA_INCOMPLETA",
            "tarifa": None,
            "motivo": f"La tarifa aprobada de '{componente}' cubre parcialmente el período.",
        }

    # Paso 9: Compatibilidad dimensional concepto-unidad y convención soportada
    unidad_norm = (elegida["unidad"] or "").strip().lower()
    if componente == "energia_activa" and unidad_norm != "kwh":
        return {
            "estado": "DIMENSION_INCOMPATIBLE",
            "tarifa": None,
            "motivo": f"energia_activa requiere unidad kWh (recibido: {elegida['unidad']}).",
        }
    if componente == "cargo_fijo" or unidad_norm not in UNIDADES_SOPORTADAS:
        return {
            "estado": "UNIDAD_NO_SOPORTADA",
            "tarifa": None,
            "motivo": f"Componente '{componente}' ({elegida['unidad']}) pendiente de convención de prorrateo aprobada.",
        }

    return {
        "estado": "APLICABLE",
        "tarifa": elegida,
        "motivo": None,
    }
