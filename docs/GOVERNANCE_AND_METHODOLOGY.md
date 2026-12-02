# Governance & Methodology

Controles de gobernanza, decisiones metodológicas, restricciones de auditoría, ciclo de vida de evidencias, alineación ITIL 4 y deslinde legal para **Invoice Auditor**.

---

## 1. Resumen de Desafíos Técnicos y Post-Mortem

- **Impuestos municipales y subtotales informativos (Edenor/EDEA):** Corrección en `transforms.py` con lookaheads multilínea y exclusión de subtotales intermedios.
- **Prevención de reclamaciones infladas:** Separación estricta entre `COBRO_INDEBIDO`, `GASTO_EVITABLE`, `INDICIO_PENDIENTE` y abstención honesta (`AUDITORIA_INCOMPLETA`).
- **Inicialización limpia en CI:** Estandarización de `tabla_tarifaria` vía `init_db()` para pruebas deterministas en `pytest`.

---

## 2. Gobernanza Operacional ITIL 4

- **Gestión de Incidentes:** Cuarentena en `EN_REVISION` para facturas con discrepancia aritmética o confianza menor a 0.85.
- **Gestión de Problemas:** Adaptación estructural a cambios regulatorios mediante adaptadores `.yaml` versionados.
- **Habilitación de Cambios:** Integración continua obligatoria en `.github/workflows/ci_validate.yml`.
- **CMDB:** Trazabilidad de cada dosier con hash `SHA-256`, versión del adaptador y vigencia tarifaria.

---

## 3. Alcance Metodológico y Limitaciones

- **Tarifas de prueba:** Las filas `seed_cuadros_ejemplo` validan el motor y no deben usarse para reclamos formales sin resolución oficial (`ENRE`, `OCEBA`, etc.).
- **Aislamiento MATER:** Los contratos de generadores comerciales se procesan por separado de la red residencial.
- **Validación Legal Humana:** Todo dosier `COBRO_INDEBIDO` requiere revisión profesional previa a cualquier presentación formal.

---

## 4. Metacognición y Evolución del Proceso

- Transición de un visor de OCR a un motor de análisis patrimonial y de fugas financieras a 60 meses (`SUM_` series).
- Adopción del principio: *un auditor que no declara sus límites es solo una calculadora con opiniones*.

---

## 5. Honestidad de Auditoría y Verificación

- **Indicios (`INDICIO_PENDIENTE`):** Reglas `H-001`, `H-003`, `H-005`, `H-008` y `H-010` generan alertas sin integrar el subtotal reclamable directo.
- **Comparaciones verificadas:** Consumo activo en kWh (`H-004`) sujeto a tramos y vigencias exactas.
- **Abstención obligatoria (`AUDITORIA_INCOMPLETA`):** Ante falta de tarifas oficiales, solapamientos sin prorrateo o contratos `MATER`.

---

## 6. Principios Guía de ITIL 4 Aplicados

1. **Enfoque en el valor:** Reclamaciones confirmadas (`COBRO_INDEBIDO`) por sobre alertas brutas.
2. **Empezar desde donde estás:** YAML determinista y cierre aritmético como base.
3. **Progreso iterativo con retroalimentación:** Pruebas de regresión obligatorias en `test_seguridad_veredictos.py`.
4. **Visibilidad y colaboración:** Desglose transparente entre cobros indebidos, gastos evitables e indicios.
5. **Pensar y trabajar holísticamente:** Consistencia end-to-end desde el motor hasta el PDF.
6. **Simplicidad y pragmatismo:** Abstención explícita (`AUDITORIA_INCOMPLETA`) frente a presuposiciones fiscales.
7. **Optimizar y automatizar:** Nunca automatizar heurísticas sin validar como reclamo legal.

---

## 7. Deslinde Analítico y Legal

- Herramienta de auditoría técnica, no asesoría legal formal.
- Sin reclamos automáticos no verificados; abstención explícita ante vacíos regulatorios.
- Requisito de validación profesional antes de presentaciones ante entes regulatorios (**ENRE**, **OCEBA**, **ANEEL**, **CNMC**).

---

## 8. Ciclo de Vida de la Evidencia Tarifaria

1. **Entrada en `PENDIENTE`:** Nuevas tarifas importadas vía `scripts.import_tarifas` (las filas de ejemplo no son aprobables).
2. **Aprobación explicita CLI:** Validación mediante `scripts.aprobar_tarifa` con metadatos y hash `SHA-256`.
3. **Escenarios de ejecución:**
   - Sin evidencia aprobada $\rightarrow$ `AUDITORIA_INCOMPLETA`.
   - Con evidencia aprobada $\rightarrow$ Emisión de snapshot `EvidenciaTarifaria` en SQLite, API REST y PDF pericial.
