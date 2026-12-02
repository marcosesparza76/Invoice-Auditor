import calendar
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Tuple, Dict


def parse_moneda_ar(valor_str: str) -> Decimal:
    """
    Convierte importes argentinos y corporativos ('32.096,47', '160.48', '-223,54', '*****88.748,61')
    a Decimal exacto de 2 decimales.
    """
    limpio = valor_str.strip().replace("$", "").replace("*", "").replace(" ", "")
    if "," in limpio and "." in limpio:
        limpio = limpio.replace(".", "").replace(",", ".")
    elif "," in limpio:
        limpio = limpio.replace(",", ".")
    return Decimal(limpio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def parse_decimal_ar(valor_str: str) -> Decimal:
    """Convierte decimales de precisión media ('0,96', '1056.75000') a Decimal."""
    limpio = valor_str.strip().replace(",", ".")
    return Decimal(limpio)


def parse_entero(valor_str: str) -> int:
    limpio = valor_str.strip().replace(".", "").replace(",", "")
    return int(limpio)


def parse_mwh_a_kwh_entero(valor_str: str) -> int:
    """Convierte energía facturada en MWh ('544,008') a kWh enteros (544008)."""
    limpio = valor_str.strip().replace(".", "").replace(",", ".")
    kwh = (Decimal(limpio) * Decimal("1000")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(kwh)


def parse_fecha_dmy(fecha_str: str) -> date:
    return datetime.strptime(fecha_str.strip(), "%d/%m/%Y").date()


def parse_fecha_dmy_puntos(fecha_str: str) -> date:
    """Convierte fechas separadas por puntos ('15.03.2025') a date."""
    return datetime.strptime(fecha_str.strip(), "%d.%m.%Y").date()


def parse_rango_fechas_dmy(grupos: Tuple[str, str]) -> Dict[str, date]:
    desde = parse_fecha_dmy(grupos[0])
    hasta = parse_fecha_dmy(grupos[1])
    dias = (hasta - desde).days
    return {"desde": desde, "hasta": hasta, "dias": max(dias, 1)}


def parse_periodo_mes_anio(periodo_str: str) -> Dict[str, date]:
    """Convierte '01-2025' al rango completo del mes (2025-01-01 a 2025-01-31)."""
    mes_str, anio_str = periodo_str.strip().split("-")
    mes = int(mes_str)
    anio = int(anio_str)
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    desde = date(anio, mes, 1)
    hasta = date(anio, mes, ultimo_dia)
    return {"desde": desde, "hasta": hasta, "dias": ultimo_dia}


def limpiar_espacios(valor_str: str) -> str:
    return "".join(valor_str.split())


def unir_guion(grupos: Tuple[str, str]) -> str:
    return f"{grupos[0].strip()}-{grupos[1].strip()}"


TRANSFORMS = {
    "moneda_ar": parse_moneda_ar,
    "decimal_ar": parse_decimal_ar,
    "entero": parse_entero,
    "mwh_a_kwh_entero": parse_mwh_a_kwh_entero,
    "fecha_dmy": parse_fecha_dmy,
    "fecha_dmy_puntos": parse_fecha_dmy_puntos,
    "rango_fechas_dmy": parse_rango_fechas_dmy,
    "periodo_mes_anio": parse_periodo_mes_anio,
    "limpiar_espacios": limpiar_espacios,
    "unir_guion": unir_guion,
}
