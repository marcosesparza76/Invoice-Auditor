# 🏛 Governance & Methodology

Controles de gobernanza, decisiones metodológicas, restricciones de auditoría, ciclo de vida de evidencias, alineación ITIL 4 y deslinde legal para **Invoice Auditor**.

> 🔙 **Volver a la documentación principal:** [README.md](../README.md)

---

## 1. 🛠 Resumen de Desafíos Técnicos y Post-Mortem

- **Impuestos municipales y subtotales informativos (Edenor / EDEA):** Corrección en `transforms.py` mediante *lookaheads* multilínea acotados, sanitización de relleno con asteriscos (`$*****88.748,61`) y exclusión de subtotales intermedios (`C.F +ENERGIA SIN SUBSIDIO`).
- **Prevención de reclamaciones infladas:** Separación estricta entre `COBRO_INDEBIDO`, `GASTO_EVITABLE`, `INDICIO_PENDIENTE` y abstención honesta (`AUDITORIA_INCOMPLETA`).
- **Inicialización limpia en CI:** Estandarización de las consultas tarifarias sobre `tabla_tarifaria` vía `init_db()` para garantizar ejecución determinista en `pytest` sobre entornos Linux efímeros.

---

## 2. ⚙️ Gobernanza Operacional ITIL 4

- **Gestión de Incidentes:** Cuarentena automática en estado `EN_REVISION` para facturas con discrepancia aritmética (`delta > max(0.5%, 0.10)`) o confianza ponderada menor a `0.85`.
- **Gestión de Problemas:** Adaptación estructural a rediseños de facturas o cambios regulatorios (ej. Decreto 332/22 a Decreto 943/25) mediante adaptadores `.yaml` versionados sin alterar el núcleo Python.
- **Habilitación de Cambios:** Integración continua obligatoria en `.github/workflows/ci_validate.yml` ejecutando `pytest -v` en cada `push` y `pull request`.
- **Gestión de Configuración (CMDB):** Trazabilidad integral de cada dosier vinculando el hash binario `SHA-256` del archivo original, la versión exacta del adaptador y la vigencia documental de la tarifa aplicada.

---

## 3. 🔬 Alcance Metodológico y Limitaciones

- **Tarifas de prueba:** Las filas semilla (`seed_cuadros_ejemplo` / `EJEMPLO`) validan la mecánica del motor y **nunca** pueden aprobarse ni usarse para reclamos formales sin importar la resolución oficial publicada (`ENRE`, `OCEBA`, `ANEEL`, `CNMC`).
- **Aislamiento MATER:** Los contratos mayoristas de generadores o comercializadores comerciales (`Genneia MATER`) comparten la capa de ingesta pero se aíslan de las reglas de distribución residencial.
- **Validación Legal Humana:** Todo dosier emitido como `COBRO_INDEBIDO` requiere revisión profesional y respaldo documental antes de cualquier presentación formal.

---

## 4. 🧠 Metacognición y Evolución del Proceso

- **De visor OCR a motor de fugas financieras:** Transición desde la simple extracción de texto hacia el análisis longitudinal por suministro (`SUM_...`) y consolidación patrimonial a 60 meses (`H-003` solapamientos, `H-005` estimaciones reiteradas, `H-009` ajustes no acreditados).
- **De alertas ingenuas a prudencia auditable:** Adopción del principio rector: *un auditor que no declara sus propios límites es solo una calculadora con opiniones*.

---

## 5. 🔍 Honestidad de Auditoría y Verificación

- **Indicios (`INDICIO_PENDIENTE`):** Las reglas `H-001` (cargos de terceros), `H-003` (períodos solapados), `H-005` (lecturas estimadas consecutivas), `H-008` (anomalías en alícuota de IVA) y `H-010` (consistencia de lectura) generan alertas trazables sin integrar el subtotal reclamable directo.
- **Comparaciones verificadas:** Consumo activo en `kWh` (`H-004`) sujeto a escalones tarifarios y cobertura completa del ciclo facturado (`vigencia_desde <= periodo.desde` y `vigencia_hasta >= periodo.hasta`).
- **Abstención obligatoria (`AUDITORIA_INCOMPLETA`):** Se emite explícitamente ante ausencia de cuadros tarifarios aprobados, cobertura parcial de componentes, cruces de vigencia sin regla de prorrateo o contratos `MATER`.

---

## 6. 🧭 Principios Guía de ITIL 4 Aplicados

1. **Enfoque en el valor:** Priorizar diferencias económicas confirmadas (`COBRO_INDEBIDO`) por sobre el volumen bruto de alertas.
2. **Empezar desde donde estás:** Tomar la extracción declarativa `.yaml` y el cierre aritmético exacto (`Decimal`) como línea base innegociable.
3. **Progreso iterativo con retroalimentación:** Exigir pruebas de regresión positivas, negativas y de abstención (`test_seguridad_veredictos.py`) antes de incorporar nuevas distribuidoras.
4. **Visibilidad y colaboración:** Mantener desglosados cobros indebidos, gastos evitables e indicios en la API REST, la consola ejecutiva y el PDF pericial.
5. **Pensar y trabajar holísticamente:** Preservar idéntica clasificación (`tipo_resultado`, `entra_subtotal_reclamable`, `evidencias`) de extremo a extremo desde el motor hasta SQLite y ReportLab.
6. **Simplicidad y pragmatismo:** Abstenerse explícitamente (`AUDITORIA_INCOMPLETA`) frente a vacíos normativos en lugar de asumir criterios fiscales o de prorrateo no documentados.
7. **Optimizar y automatizar:** Nunca automatizar una heurística no validada como reclamo legal firme.

---

## 7. ⚖️ Deslinde Analítico y Legal

- **Herramienta técnica, no asesoría legal:** **Invoice Auditor** ejecuta controles aritméticos y normativos deterministas sobre documentos aportados y resoluciones tarifarias; sus salidas constituyen hallazgos técnicos de auditoría, no dictámenes jurídicos vinculantes.
- **Cero reclamos automáticos sin respaldo:** Ante falta de cuadros vigentes, reglas de prorrateo o contratos subyacentes, el motor detiene el cálculo económico y emite `AUDITORIA_INCOMPLETA`.
- **Revisión previa a presentaciones:** Antes de iniciar reclamos administrativos ante distribuidoras o entes reguladores (**ENRE**, **OCEBA**, **ANEEL**, **CNMC**), los importes y respaldos deben ser verificados por un profesional habilitado o el titular del suministro.

---

## 8. 🧾 Ciclo de Vida de la Evidencia Tarifaria

1. **Entrada en `PENDIENTE`:** Toda tarifa importada mediante `python -m scripts.import_tarifas` ingresa en `tabla_tarifaria` con estado `PENDIENTE` (las filas `EJEMPLO` están bloqueadas para aprobación).
2. **Aprobación explícita vía CLI:** Validación auditada registrando responsable, referencia normativa, hash `SHA-256` del documento oficial y ubicación exacta:

powershellpython -m scripts.aprobar_tarifa --id <ID> --responsable "<Nombre>" --observacion "<Notas>" --referencia "<Resolucion>" --documento-sha256 "<64-char-SHA256>" --ubicacion "<Anexo/Tabla/Fila>"

3. **Escenarios de ejecución verificados:**
   - **Sin evidencia aprobada $\rightarrow$ `AUDITORIA_INCOMPLETA`:** El motor se abstiene y omite veredictos de cuenta limpia en el informe pericial.
   - **Con evidencia aprobada $\rightarrow$ `CON_DIFERENCIA` / `AUDITADA_LIMPIA`:** Congela un snapshot inmutable (`EvidenciaTarifaria`) en SQLite, la API REST (`/expedientes/{id}`) y el PDF pericial, manteniendo los gastos evitables (`H-007`) e indicios (`INDICIO_PENDIENTE`) fuera del subtotal reclamable.

