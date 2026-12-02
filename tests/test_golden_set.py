import json
from decimal import Decimal
from pathlib import Path
import pytest
import yaml

from src.pipeline.runner import procesar_factura
from src.core.database import init_db, seed_cuadros_ejemplo


def test_validar_sintaxis_todos_los_yaml():
    """Verifica que todos los adaptadores y configuraciones YAML sean válidos y usen conceptos canónicos."""
    with open("config/conceptos_canonicos.yaml", "r", encoding="utf-8") as f:
        canonicos = {c["codigo"] for c in yaml.safe_load(f)["conceptos"]}

    with open("config/eras_regulatorias.yaml", "r", encoding="utf-8") as f:
        eras_validas = {e["id"] for e in yaml.safe_load(f)["eras"]}

    adaptadores = list(Path("adapters").rglob("*.yaml"))
    assert len(adaptadores) > 0, "No se encontraron adaptadores YAML"

    for adp_path in adaptadores:
        with open(adp_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        assert data["era_regulatoria"] in eras_validas, (
            f"Era regulatoria inválida en {adp_path}: {data['era_regulatoria']}"
        )
        for comp in data["campos"]["componentes"]:
            assert comp["concepto_canonico"] in canonicos, (
                f"Concepto no canónico '{comp['concepto_canonico']}' en {adp_path}"
            )


def test_procesar_golden_set_pdfs():
    """
    Ejecuta el pipeline completo contra los PDFs anonimizados del Golden Set
    y verifica igualdad estricta contra el JSON validado por humano (Ground Truth).
    """
    pdfs = sorted(Path("tests/golden_set").glob("*.pdf"))
    if not pdfs:
        pytest.skip("Coloca los PDFs anonimizados en tests/golden_set/ para correr esta prueba")

    init_db()
    seed_cuadros_ejemplo()

    for pdf in pdfs:
        factura, _ = procesar_factura(str(pdf), persistir_db=False)

        assert factura.suministro.valor.startswith("SUM_"), (
            f"El suministro no fue seudonimizado en {pdf.name}"
        )
        assert factura.extraccion.cierre_aritmetico is True, (
            f"Fallo cierre aritmético en {pdf.name}: delta={factura.extraccion.delta}"
        )
        assert factura.extraccion.estado in ("AUDITADA_LIMPIA", "AUDITORIA_INCOMPLETA", "CON_DIFERENCIA", "CON_OPORTUNIDAD"), (
            f"Factura no publicable en {pdf.name}: score={factura.extraccion.confianza}"
        )

        # Validación contra Ground Truth JSON aprobado por humano (bloquea regresiones)
        gt_path = pdf.with_suffix(".json")
        if gt_path.exists():
            gt = json.loads(gt_path.read_text(encoding="utf-8"))
            if gt.get("validado_por_humano", False):
                assert factura.extraccion.adaptador == gt["adaptador"], f"Regresión de adaptador en {pdf.name}"
                assert factura.numero_factura == gt["numero_factura"], f"Regresión de número de factura en {pdf.name}"
                assert factura.periodo.desde.isoformat() == gt["periodo_desde"], f"Regresión periodo_desde en {pdf.name}"
                assert factura.periodo.hasta.isoformat() == gt["periodo_hasta"], f"Regresión periodo_hasta en {pdf.name}"
                assert factura.consumo_facturado_kwh == gt["consumo_facturado_kwh"], f"Regresión consumo kWh en {pdf.name}"
                assert factura.totales.total == Decimal(gt["total"]), f"Regresión total en {pdf.name}"

                extraidos = [(c.concepto, str(c.importe)) for c in factura.componentes]
                esperados = [(c["concepto"], c["importe"]) for c in gt["componentes"]]
                assert extraidos == esperados, f"Regresión en desglose de componentes en {pdf.name}"
