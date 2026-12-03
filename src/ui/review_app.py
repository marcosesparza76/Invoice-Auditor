import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import json
import re
from decimal import Decimal
import pandas as pd
import streamlit as st

from src.core.database import get_connection, init_db
from src.pipeline.runner import procesar_factura
from src.pipeline.step1_ingest import ingestar_documento
from src.core.privacy import (
    anonimizar_texto_crudo,
    anonimizar_factura_dict,
    redactar_pdf_fisico,
)


def _hallazgo_a_dict(h) -> dict:
    if isinstance(h, dict):
        return h
    if hasattr(h, "model_dump"):
        return h.model_dump(mode="json")
    return dict(h)


def render_app(page_configured: bool = False) -> None:
    if not page_configured:
        st.set_page_config(
            page_title="Invoice Auditor · Consola Segura & KPIs",
            page_icon="⚡",
            layout="wide",
        )
    init_db()

    st.title("⚡ Consola de Revisión, Depuración y Métricas (Modo Anonimizado)")

    tab_depuracion, tab_metricas = st.tabs([
        "🔍 Depuración HITL y Exportador Golden Set",
        "📊 Tablero de Métricas Operativas y Patrimoniales (KPIs)",
    ])

    with tab_depuracion:
        with st.sidebar:
            st.header("1. Ingesta Segura")
            uploaded_file = st.file_uploader(
                "Subir factura (PDF o Foto JPG/PNG)",
                type=["pdf", "jpg", "jpeg", "png", "webp"],
            )

            st.subheader("Filtro de Anonimización (PII)")
            st.caption("Ingresa titular, calle o número de cuenta para borrarlos del texto y del PDF exportado.")
            pii_input = st.text_area(
                "Términos sensibles (uno por línea)",
                placeholder="Ej:\nKOLLN MARGARITA\nAMEGHINO 857\n7 489 013 487",
                height=110,
            )
            terminos_pii = [line.strip() for line in pii_input.splitlines() if line.strip()]

        if not uploaded_file:
            st.info("Sube una factura PDF o fotografía en el panel izquierdo para extraer, auditar y anonimizar.")
        else:
            ext = Path(uploaded_file.name).suffix.lower()
            raw_bytes = uploaded_file.read()
            temp_path = Path(f"data/raw/.tmp_upload{ext}")
            temp_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path.write_bytes(raw_bytes)

            try:
                factura, hallazgos = procesar_factura(str(temp_path), persistir_db=False)
                texto_crudo, sha256, legibilidad, metodo_ingesta = ingestar_documento(str(temp_path))
            except Exception as e:
                st.error(f"Error en extracción: {e}")
                st.stop()
            finally:
                if temp_path.exists():
                    temp_path.unlink()

            cuentas_detectadas = re.findall(
                r"(?:Cuenta|CUENTA N°:|Med\.\s*Nro\.:|Medidor N°)\s*([\d\s-]{6,15})",
                texto_crudo,
                re.IGNORECASE,
            )
            for c in cuentas_detectadas:
                c_limpia = c.strip()
                if c_limpia and c_limpia not in terminos_pii:
                    terminos_pii.append(c_limpia)

            factura_anon = anonimizar_factura_dict(factura.model_dump(mode="json"))
            texto_anon = anonimizar_texto_crudo(texto_crudo, terminos_pii)

            col_m1, col_m2, col_m3, col_m4, col_m5 = st.columns(5)
            col_m1.metric("Adaptador", factura_anon["extraccion"]["adaptador"])
            col_m2.metric("Método Ingesta", metodo_ingesta)
            col_m3.metric("ID Seudonimizado", factura_anon["suministro"]["valor"])
            col_m4.metric("Confianza", f"{factura_anon['extraccion']['confianza'] * 100:.1f}%")
            col_m5.metric(
                "Estado",
                factura_anon["extraccion"]["estado"],
                delta=f"Delta: {factura_anon['moneda']} {factura_anon['extraccion']['delta']}",
            )

            if hallazgos:
                st.warning("⚠️ Hallazgos de Auditoría Normativa detectados:")
                for h_raw in hallazgos:
                    h = _hallazgo_a_dict(h_raw)
                    cod = h.get("codigo_hallazgo", "H-004")
                    tipo = h.get("tipo_resultado", "INDICIO_PENDIENTE")
                    comp = h.get("componente", "general")
                    formula = h.get("formula_calculo") or h.get("detalle_calculo") or ""
                    st.write(f"- **[{cod} · {tipo}] {comp}**: {formula} (Dif: {h.get('diferencia', '0.00')})")

            st.divider()
            col_izq, col_der = st.columns([1, 1.2])

            with col_izq:
                st.subheader("📄 Texto Extraído (Anonimizado)")
                st.caption("Usa este texto para ajustar patrones Regex en los archivos YAML.")
                st.text_area("Salida limpia (PyMuPDF / OCR)", value=texto_anon, height=540)

            with col_der:
                st.subheader("🧮 Verificación Aritmética y Componentes")

                componentes_editados = []
                suma_actual = Decimal("0.00")

                for i, comp in enumerate(factura_anon["componentes"]):
                    c1, c2 = st.columns([2, 1])
                    concepto = c1.text_input(
                        f"Concepto #{i+1}",
                        value=comp["concepto"],
                        key=f"c_nom_{i}",
                    )
                    importe_str = c2.text_input(
                        f"Importe ({factura_anon['moneda']})",
                        value=str(comp["importe"]),
                        key=f"c_imp_{i}",
                    )

                    try:
                        imp_dec = Decimal(importe_str)
                    except Exception:
                        imp_dec = Decimal("0.00")
                        st.warning(f"Valor inválido en componente #{i+1}")

                    suma_actual += imp_dec
                    componentes_editados.append({
                        "concepto": concepto,
                        "importe": str(imp_dec),
                        "confianza": comp["confianza"],
                    })

                total_facturado = Decimal(str(factura_anon["totales"]["total"]))
                delta_vivo = abs(total_facturado - suma_actual)

                st.markdown("---")
                c_tot1, c_tot2, c_tot3 = st.columns(3)
                c_tot1.metric("Suma Componentes", f"{factura_anon['moneda']} {suma_actual:,.2f}")
                c_tot2.metric("Total Facturado", f"{factura_anon['moneda']} {total_facturado:,.2f}")
                c_tot3.metric("Delta en Vivo", f"{factura_anon['moneda']} {delta_vivo:,.2f}")

                if delta_vivo <= Decimal("0.10"):
                    st.success("✅ Cierre aritmético verificado. Listo para Golden Set.")
                else:
                    st.error("❌ La suma no cierra con el total facturado. Revisa los componentes.")

                st.subheader("💾 Exportar Caso Anonimizado")
                if st.button("Guardar PDF Redactado + JSON en Golden Set", type="primary"):
                    factura_anon["componentes"] = componentes_editados
                    factura_anon["extraccion"]["delta"] = str(delta_vivo)
                    factura_anon["extraccion"]["cierre_aritmetico"] = delta_vivo <= Decimal("0.10")
                    if delta_vivo > Decimal("0.10"):
                        factura_anon["extraccion"]["estado"] = "EN_REVISION"
                    elif hallazgos:
                        factura_anon["extraccion"]["estado"] = "CON_DIFERENCIA"
                    else:
                        factura_anon["extraccion"]["estado"] = "AUDITORIA_INCOMPLETA"

                    golden_dir = Path("tests/golden_set")
                    golden_dir.mkdir(parents=True, exist_ok=True)

                    base_name = (
                        f"{factura_anon['extraccion']['adaptador']}_"
                        f"{factura_anon['suministro']['valor']}_"
                        f"{factura_anon['numero_factura']}"
                    )

                    if ext == ".pdf":
                        pdf_redactado = redactar_pdf_fisico(raw_bytes, terminos_pii)
                        (golden_dir / f"{base_name}.pdf").write_bytes(pdf_redactado)

                    (golden_dir / f"{base_name}.json").write_text(
                        json.dumps(factura_anon, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    st.success(f"Guardado de forma segura en `tests/golden_set/{base_name}`.")

    with tab_metricas:
        st.subheader("📊 Indicadores Clave de Desempeño (KPIs Operativos y Regulatorios)")

        with get_connection() as conn:
            df_exp = pd.read_sql_query("SELECT * FROM expedientes_auditoria WHERE vigente = 1 ORDER BY id DESC", conn)
            df_hal = pd.read_sql_query("SELECT h.* FROM hallazgos_normativos h JOIN expedientes_auditoria e ON h.expediente_id = e.id WHERE e.vigente = 1 ORDER BY h.id DESC", conn)

        if df_exp.empty:
            st.info("Aún no hay expedientes auditados en `data/db/auditor.sqlite`. Ejecutá `pytest` o auditá una factura.")
        else:
            df_exp["moneda"] = df_exp["json_canonico_anon"].apply(
                lambda x: json.loads(x).get("moneda", "ARS") if x else "ARS"
            )

            total_exp = len(df_exp)
            suministros_unicos = df_exp["suministro_anon"].nunique()
            cierres_pct = (df_exp["cierre_aritmetico"].sum() / total_exp) * 100
            auditadas_ok = df_exp["estado"].isin(["AUDITADA_LIMPIA", "CON_DIFERENCIA", "CON_OPORTUNIDAD"]).sum()
            completas_pct = (auditadas_ok / total_exp) * 100

            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Expedientes Auditados", total_exp)
            k2.metric("Suministros Únicos", suministros_unicos)
            k3.metric("Cierre Aritmético", f"{cierres_pct:.1f}%")
            k4.metric("Auditorías Completas", f"{completas_pct:.1f}%")

            st.markdown("#### 💱 Cobro Indebido Reclamable por Divisa (`COBRO_INDEBIDO`)")
            if df_hal.empty:
                st.success("Sin montos reclamables pendientes ($ 0.00 en todas las divisas).")
            else:
                df_hal_mon = df_hal.merge(
                    df_exp[["id", "moneda"]], left_on="expediente_id", right_on="id", how="left"
                )
                df_hal_mon["moneda"] = df_hal_mon["moneda"].fillna("ARS")
                df_hal_mon["diferencia_num"] = pd.to_numeric(df_hal_mon["diferencia"], errors="coerce").fillna(0.0)

                df_reclamable = df_hal_mon[
                    (df_hal_mon["entra_subtotal_reclamable"] == 1) & (df_hal_mon["diferencia_num"] > 0)
                ]

                if df_reclamable.empty:
                    st.info("Sin cobros indebidos documentados que integren subtotal reclamable.")
                else:
                    resumen_monedas = df_reclamable.groupby("moneda")["diferencia_num"].sum().to_dict()
                    cols_mon = st.columns(max(len(resumen_monedas), 1))
                    for idx, (mon, monto) in enumerate(sorted(resumen_monedas.items())):
                        cols_mon[idx].metric(f"Reclamable ({mon})", f"{mon} {monto:,.2f}")

            st.divider()
            col_g1, col_g2 = st.columns(2)

            with col_g1:
                st.markdown("**Distribución por Distribuidora**")
                st.bar_chart(df_exp["emisor"].value_counts())

            with col_g2:
                st.markdown("**Hallazgos por Código Taxonómico (`H-001` – `H-010`)**")
                if not df_hal.empty:
                    st.bar_chart(df_hal["codigo_hallazgo"].value_counts())
                else:
                    st.success("Sin hallazgos normativos en los expedientes actuales.")

            st.subheader("Detalle de Expedientes Auditados")
            estados_disp = sorted(df_exp["estado"].dropna().unique().tolist())
            estados_sel = st.multiselect(
                "Filtrar expedientes por estado",
                options=estados_disp,
                default=estados_disp,
            )
            df_exp_filtrado = df_exp[df_exp["estado"].isin(estados_sel)] if estados_sel else df_exp
            cols_mostrar = [
                "id", "emisor", "numero_factura", "moneda", "era_regulatoria",
                "periodo_desde", "periodo_hasta", "confianza", "estado",
            ]
            st.dataframe(df_exp_filtrado[cols_mostrar], use_container_width=True)

            if not df_hal.empty:
                st.subheader("Detalle de Hallazgos Normativos Detectados")
                tipos_disp = sorted(df_hal_mon["tipo_resultado"].dropna().unique().tolist())
                tipos_sel = st.multiselect(
                    "Filtrar hallazgos por resultado económico",
                    options=tipos_disp,
                    default=tipos_disp,
                )
                df_hal_filtrado = df_hal_mon[df_hal_mon["tipo_resultado"].isin(tipos_sel)] if tipos_sel else df_hal_mon
                cols_hal = [
                    "expediente_id", "moneda", "codigo_hallazgo", "tipo_resultado",
                    "entra_subtotal_reclamable", "componente", "diferencia",
                ]
                cols_hal_ok = [c for c in cols_hal if c in df_hal_filtrado.columns]
                st.dataframe(df_hal_filtrado[cols_hal_ok], use_container_width=True)

            st.divider()
            st.subheader("🏛 Auditoría Patrimonial Consolidada por Suministro (Hasta 60 Meses)")
            suministros_lista = (
                sorted(df_exp["suministro_anon"].dropna().unique().tolist())
                if "suministro_anon" in df_exp.columns
                else []
            )
            if suministros_lista:
                from src.api.main import resumen_patrimonial_suministro
                sum_sel = st.selectbox("Seleccionar Suministro Seudonimizado (SUM_...)", suministros_lista)
                import os as _os
                res_pat = resumen_patrimonial_suministro(sum_sel, x_admin_token=_os.getenv("INVOICE_ADMIN_TOKEN"))
                p1, p2, p3 = st.columns(3)
                p1.metric("Comprobantes Auditados", res_pat["comprobantes_auditados"])
                p2.metric("Rango Histórico", f"{res_pat['rango_fechas']['desde']} → {res_pat['rango_fechas']['hasta']}")
                recl_txt = " | ".join(
                    f"{m} {v}" for m, v in res_pat["cobros_indebidos_reclamables_por_moneda"].items()
                ) or "$ 0.00"
                p3.metric("Cobro Indebido Consolidado", recl_txt)
                if res_pat["detalle_hallazgos"]:
                    st.dataframe(pd.DataFrame(res_pat["detalle_hallazgos"]), use_container_width=True)
            st.divider()
            st.subheader("📊 Telemetría Técnica del Piloto (Sin PII)")
            df_tel = pd.read_sql_query("SELECT * FROM telemetria_piloto ORDER BY id DESC LIMIT 200", conn)
            if df_tel.empty:
                st.caption("Aún no se registraron envíos en telemetria_piloto.")
            else:
                t1, t2, t3 = st.columns(3)
                t1.metric("Envíos Piloto", len(df_tel))
                reconocidos = int((df_tel["emisor_detectado"] != "NO_RECONOCIDO").sum())
                t2.metric("Emisores Reconocidos", f"{reconocidos}/{len(df_tel)}")
                cierres_tel = int((df_tel["cierre_aritmetico"] == 1).sum())
                t3.metric("Cierre Aritmético OK", cierres_tel)
                st.dataframe(
                    df_tel[["fecha_utc", "canal", "jurisdiccion", "extension", "emisor_detectado", "estado_resultado", "confianza", "detalle_tecnico"]],
                    use_container_width=True,
                )


if __name__ == "__main__":
    render_app(page_configured=False)
