from datetime import datetime, timezone
import uuid

from src.core.schema import FacturaCanonica
from src.pipeline.step5_verify import auditar_normativa
from src.core.database import init_db, get_connection


def _crear_factura_base(num_factura: str, sum_id: str, desde: str, hasta: str, dias: int, componentes: list, tipo_lectura: str = "real", total: str = "10000.00") -> FacturaCanonica:
    return FacturaCanonica.model_validate({
        "pais": "AR",
        "era_regulatoria": "ar-decreto943-2026",
        "moneda": "ARS",
        "emisor": {"nombre": "Distribuidora Test S.A.", "cuit": "30-11111111-1", "tipo": "distribuidora"},
        "suministro": {"valor": sum_id},
        "numero_factura": num_factura,
        "fecha_emision": desde,
        "fecha_vencimiento": hasta,
        "clase": "T1R",
        "periodo": {"desde": desde, "hasta": hasta, "dias": dias},
        "lectura": {"tipo": tipo_lectura, "anterior": 1000, "actual": 1200, "consumo_kwh": 200},
        "consumo_facturado_kwh": 200,
        "componentes": [{"confianza": 0.99, **c} for c in componentes],
        "totales": {"subtotal_energia": "8000.00", "subtotal_impuestos": "2000.00", "total": total},
        "extraccion": {
            "adaptador": "test-adapter",
            "version": "1.0",
            "metodo_ingesta": "test",
            "sha256_archivo": uuid.uuid4().hex,
            "fecha_proceso": datetime.now(timezone.utc).isoformat(),
            "confianza": 0.99,
            "cierre_aritmetico": True,
            "delta": "0.00",
            "estado": "PUBLICABLE",
        },
    })


def test_deteccion_patrones_dinero_perdido():
    init_db()
    sum_test = f"SUM_TEST_{uuid.uuid4().hex[:8]}"

    f_previa = _crear_factura_base(
        num_factura="0001-00000001",
        sum_id=sum_test,
        desde="2026-01-01",
        hasta="2026-01-31",
        dias=30,
        componentes=[{"concepto": "energia_activa", "importe": "8000.00"}],
        tipo_lectura="estimada",
        total="10000.00",
    )

    valores_fila = {
        "pais": f_previa.pais,
        "era_regulatoria": f_previa.era_regulatoria,
        "emisor": f_previa.emisor.nombre,
        "suministro_anon": sum_test,
        "numero_factura": f_previa.numero_factura,
        "periodo_desde": "2026-01-01",
        "periodo_hasta": "2026-01-31",
        "moneda": "ARS",
        "total_facturado": "10000.00",
        "cierre_aritmetico": 1,
        "confianza_global": 0.99,
        "estado_publicacion": "PUBLICABLE",
        "sha256_archivo": uuid.uuid4().hex,
        "json_canonico_anon": f_previa.model_dump_json(),
    }

    with get_connection() as conn:
        info_cols = conn.execute("PRAGMA table_info(expedientes_auditoria)").fetchall()
        cols_ok, vals_ok = [], []
        for col in info_cols:
            cname = col["name"]
            if cname == "id":
                continue
            if cname in valores_fila:
                cols_ok.append(cname)
                vals_ok.append(valores_fila[cname])
            elif col["notnull"] and col["dflt_value"] is None:
                cols_ok.append(cname)
                vals_ok.append(0 if "INT" in col["type"].upper() else "test")
        placeholders = ",".join("?" for _ in cols_ok)
        conn.execute(f"INSERT INTO expedientes_auditoria ({','.join(cols_ok)}) VALUES ({placeholders})", vals_ok)
        conn.commit()

    f_patologica = _crear_factura_base(
        num_factura="0001-00000002",
        sum_id=sum_test,
        desde="2026-01-21",
        hasta="2026-02-20",
        dias=30,
        componentes=[
            {"concepto": "energia_activa", "importe": "8000.00"},
            {"concepto": "cargo_no_regulado", "importe": "1500.00"},
            {"concepto": "energia_reactiva", "importe": "950.00"},
            {"concepto": "impuesto_iva", "importe": "2400.00"},
        ],
        tipo_lectura="estimada",
        total="12850.00",
    )

    hallazgos, estado_aud, _ = auditar_normativa(f_patologica)
    assert estado_aud == "AUDITORIA_INCOMPLETA"
    codigos = {h["codigo_hallazgo"] for h in hallazgos}
    por_cod = {h["codigo_hallazgo"]: h for h in hallazgos}
    assert por_cod["H-001"]["tipo_resultado"] == "INDICIO_PENDIENTE" and por_cod["H-001"]["entra_subtotal_reclamable"] is False
    assert por_cod["H-003"]["tipo_resultado"] == "INDICIO_PENDIENTE" and por_cod["H-003"]["entra_subtotal_reclamable"] is False
    assert por_cod["H-005"]["tipo_resultado"] == "INDICIO_PENDIENTE" and por_cod["H-005"]["entra_subtotal_reclamable"] is False
    assert por_cod["H-007"]["tipo_resultado"] == "GASTO_EVITABLE" and por_cod["H-007"]["entra_subtotal_reclamable"] is False
    assert por_cod["H-008"]["tipo_resultado"] == "INDICIO_PENDIENTE" and por_cod["H-008"]["entra_subtotal_reclamable"] is False

    assert "H-001" in codigos, "No detectó cargo ajeno / no regulado (H-001)"
    assert "H-003" in codigos, "No detectó solapamiento de días facturados (H-003)"
    assert "H-005" in codigos, "No detectó lectura estimada reiterada (H-005)"
    assert "H-007" in codigos, "No detectó penalidad por energía reactiva (H-007)"
    assert "H-008" in codigos, "No detectó exceso de IVA sobre energía (H-008)"
