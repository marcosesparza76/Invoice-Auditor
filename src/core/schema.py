from datetime import date, datetime
from decimal import Decimal
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field


TipoResultadoEconomico = Literal[
    "COBRO_INDEBIDO",
    "GASTO_EVITABLE",
    "INDICIO_PENDIENTE",
]

EstadoAuditoria = Literal[
    "RECIBIDA",
    "RECHAZADA",
    "EN_REVISION",
    "LEIDA",
    "AUDITORIA_INCOMPLETA",
    "AUDITADA_LIMPIA",
    "CON_DIFERENCIA",
    "CON_OPORTUNIDAD",
    "PUBLICABLE",
    "REVISION_HUMANA",
]


class EmisorCanonico(BaseModel):
    nombre: str
    cuit: Optional[str] = None
    tipo: str


class SuministroCanonico(BaseModel):
    tipo: str = "cuenta"
    valor: str
    medidor: Optional[str] = None


class PeriodoCanonico(BaseModel):
    desde: date
    hasta: date
    dias: int


class LecturaCanonico(BaseModel):
    anterior: Optional[int] = None
    actual: Optional[int] = None
    tipo: str = "real"


class ComponenteCanonico(BaseModel):
    concepto: str
    importe: Decimal
    confianza: float


class TotalesCanonicos(BaseModel):
    subtotal_energia: Optional[Decimal] = None
    subtotal_impuestos: Optional[Decimal] = None
    total: Decimal


class HallazgoAuditoria(BaseModel):
    codigo_hallazgo: str
    tipo_resultado: TipoResultadoEconomico
    entra_subtotal_reclamable: bool = False
    componente: str
    importe_facturado: str
    importe_esperado: str
    diferencia: str
    porcentaje_desvio: float = 0.0
    detalle_calculo: str
    evidencia_aplicada: Optional[str] = None


class MetadataExtraccion(BaseModel):
    adaptador: str
    version: str
    sha256_archivo: str
    fecha_proceso: datetime
    confianza: float
    cierre_aritmetico: bool
    delta: Decimal
    estado: str = "LEIDA"
    motivo_estado: Optional[str] = None


class FacturaCanonica(BaseModel):
    pais: str
    era_regulatoria: str
    emisor: EmisorCanonico
    suministro: SuministroCanonico
    numero_factura: str
    fecha_emision: date
    fecha_vencimiento: date
    periodo: PeriodoCanonico
    moneda: str
    clase: str
    nivel_subsidio: Optional[str] = None
    consumo_bimestral_kwh: Optional[int] = None
    consumo_facturado_kwh: Optional[int] = None
    lectura: LecturaCanonico
    componentes: List[ComponenteCanonico]
    totales: TotalesCanonicos
    extra: Dict[str, Any] = Field(default_factory=dict)
    extraccion: MetadataExtraccion
