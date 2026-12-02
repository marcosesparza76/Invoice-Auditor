import json
from pathlib import Path
from src.pipeline.runner import procesar_factura
from src.core.database import init_db, seed_cuadros_ejemplo


def exportar_ground_truth_golden_set(golden_dir: str = "tests/golden_set") -> None:
    init_db()
    seed_cuadros_ejemplo()
    carpeta = Path(golden_dir)
    pdfs = sorted(carpeta.glob("*.pdf"))

    if not pdfs:
        print(f"⚠️ No hay PDFs en '{carpeta}'.")
        return

    for pdf in pdfs:
        factura, _ = procesar_factura(str(pdf), persistir_db=False)
        gt_data = {
            "archivo": pdf.name,
            "validado_por_humano": False,
            "adaptador": factura.extraccion.adaptador,
            "emisor": factura.emisor.nombre,
            "moneda": factura.moneda,
            "era_regulatoria": factura.era_regulatoria,
            "numero_factura": factura.numero_factura,
            "clase": factura.clase,
            "periodo_desde": factura.periodo.desde.isoformat(),
            "periodo_hasta": factura.periodo.hasta.isoformat(),
            "consumo_facturado_kwh": factura.consumo_facturado_kwh,
            "total": str(factura.totales.total),
            "componentes": [
                {"concepto": c.concepto, "importe": str(c.importe)}
                for c in factura.componentes
            ],
        }
        json_path = pdf.with_suffix(".json")
        json_path.write_text(json.dumps(gt_data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"✅ Ground Truth generado: {json_path.name} (Total: {factura.moneda} {factura.totales.total})")


if __name__ == "__main__":
    exportar_ground_truth_golden_set()
