# ⚡ Invoice Auditor — Motor de Hallazgos de Dinero Perdido en Facturas Eléctricas

![CI · Validación de Adaptadores y Golden Set](https://github.com)

**Tesis del proyecto:** leer la factura es el paso previo. El producto es encontrar dinero perdido de forma sistemática y demostrable.

**Invoice Auditor** identifica cobros indebidos y gastos evitables en facturas eléctricas, con cálculos reproducibles y evidencia por período. Cuando no puede demostrar una diferencia, lo declara explícitamente (`AUDITORIA_INCOMPLETA`).

No es un OCR ni un dashboard genérico: es un motor determinístico de reglas que, para cada factura, responde una sola pregunta: **¿esta cuenta se puede demostrar, y si no cierra, cuánto dinero hay y de qué tipo?**

## 1. Qué es y qué no es

| Es | No es |
| :--- | :--- |
| Un motor determinístico de reglas con evidencia por período | Un modelo de lenguaje que "interpreta" la factura |
| Un auditor que distingue **cobro indebido** de **gasto evitable** y de **indicio** | Una lista de alertas donde todo suma al mismo total |
| Un sistema que puede decir *"no puedo afirmarlo"* (`AUDITORIA_INCOMPLETA`) | Un generador de veredictos optimista |
| Un lector protegido por regresiones contra Golden Set validado | Una app que depende de scrapers o integraciones frágiles |

**Principio rector:** sin evidencia suficiente no hay conclusión. Un resultado limpio (`AUDITADA_LIMPIA`) solo se emite cuando los controles tarifarios y normativos se completaron.

## 2. Los Tres Resultados Económicos (No se mezclan)

| Resultado | Qué significa | ¿Entra al subtotal reclamable? |
| :--- | :--- | :--- |
| **`COBRO_INDEBIDO`** | Diferencia documentada contra norma, contrato o cuadro vigente, con cálculo reproducible (`H-003`, `H-004`, `H-006`, `H-008`, `H-009`). | **Sí** |
| **`GASTO_EVITABLE`** | Dinero que se puede dejar de pagar con una intervención técnica (`H-002` potencia, `H-007` energía reactiva). | **No** (se informa aparte como ahorro futuro) |
| **`INDICIO_PENDIENTE`** | Patrón anómalo que requiere contrato, lectura real o norma para convertirse en diferencia (`H-001`, `H-005`, `H-010`). | **No** (no se le asigna monto reclamable) |

## 3. Catálogo de Hallazgos (`H-001` – `H-010`)

| ID | Qué detecta | Resultado | Evidencia mínima |
| :--- | :--- | :--- | :--- |
| **H-001** | Cargo ajeno al suministro (seguros, asistencias, tasas municipales incluidas indebidamente) | `INDICIO_PENDIENTE` → `COBRO_INDEBIDO` si falta consentimiento | Condiciones contractuales, norma aplicable, comprobante de alta |
| **H-002** | Potencia o capacidad contratada superior a la demanda máxima registrada | `GASTO_EVITABLE` | Demanda máxima de últimos 12 meses y condiciones contractuales |
| **H-003** | Cargo o período duplicado (solapamiento de `periodo_desde`/`periodo_hasta` en mismo `SUM_`) | `COBRO_INDEBIDO` | Serie documental del mismo suministro y trazabilidad cargo a cargo |
| **H-004** | Tarifa o categoría incorrecta (precio unitario o escalón distinto al vigente) | `COBRO_INDEBIDO` | Cuadro tarifario independiente, clase, nivel de subsidio y vigencia |
| **H-005** | Lectura estimada reiterada (2 o más ciclos consecutivos) | `INDICIO_PENDIENTE` | Lecturas reales, tipo de lectura por ciclo y reconciliación |
| **H-006** | Prorrateo excesivo (días facturados distintos a los reales o cuadro nuevo retroactivo) | `COBRO_INDEBIDO` | Convención de días del régimen y fórmula explícita |
| **H-007** | Penalidad por factor de potencia / energía reactiva | `GASTO_EVITABLE` | Umbral y fórmula locales, mediciones y evaluación capacitiva |
| **H-008** | Base imponible incorrecta (IVA o tasas sobre conceptos exentos o mal alcanzados) | `COBRO_INDEBIDO` | Regla fiscal por jurisdicción y condición del usuario |
| **H-009** | Crédito o refacturación reconocida en factura previa y no acreditada | `COBRO_INDEBIDO` | Nota de crédito o ajuste emitido y comprobante del ciclo posterior |
| **H-010** | Consumo facturado inconsistente con las lecturas del mismo ciclo | `INDICIO_PENDIENTE` | Lectura anterior, lectura actual y consumo facturado del ciclo |

*(Nota sobre MATER: la facturación mayorista en el Mercado a Término comparte el lector y el esquema canónico, pero está aislada de reglas de distribución residencial).*

## 4. Arquitectura de Seis Capas

1. **Ingesta (`PyMuPDF` / `OpenCV + RapidOCR/PaddleOCR`):** Prioriza texto vectorial nativo y calcula huella `SHA-256` del binario.
2. **Identificación:** Cruce por marcadores regulatorios inmutables en encabezado (nunca por logos ni códigos QR).
3. **Extracción Declarativa (`adapters/*.yaml`):** Regex acotadas y transformadores estrictos de `Decimal` y fechas.
4. **Normalización Canónica (`FacturaCanonica`):** Seudonimización salteada de PII (`SUM_...`) y mapeo de conceptos (`config/conceptos_canonicos.yaml`).
5. **Verificación Dual y Longitudinal:**
   - **5A (Cierre Aritmético):** Autotest exacto (`delta <= max(0.5%, 0.10)`).
   - **5B (Contraste Normativo + Memoria `SUM_`):** Evalúa `H-001` a `H-010` con abstención explícita cuando falta tarifa oficial.
6. **Gobierno y Estados Explícitos:** Asigna estado post-auditoría (`RECIBIDA`, `RECHAZADA`, `EN_REVISION`, `LEIDA`, `AUDITORIA_INCOMPLETA`, `AUDITADA_LIMPIA`, `CON_DIFERENCIA`, `CON_OPORTUNIDAD`).

## 5. Gobierno del Servicio (ITIL 4 Aplicado)

- **Incident Management:** Documentos sin cierre aritmético o sin emisor entran a `EN_REVISION` (cuarentena HITL).
- **Problem Management:** Incidentes repetidos por rediseño de factura o cambio regulatorio se resuelven versionando el adaptador `.yaml`.
- **Change Enablement:** Todo cambio en `.yaml`, conceptos o cuadros pasa por `pytest` contra el Golden Set con Ground Truth `.json`.
- **Service Configuration Management (CMDB):** Cada expediente vincula `sha256_archivo` + versión exacta del adaptador + vigencia tarifaria.
- **Information Security Management:** PII seudonimizada con sal (fail-closed en producción), consentimiento explícito desmarcado por defecto, cero retención de PDFs crudos en campaña y borrado a pedido auditado (`DELETE /suministros/{suministro_anon}`).

## 6. Puesta en Marcha

```powershell
python -m venv .venv && .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Suite de regresión (sintaxis YAML + Golden Set Ground Truth + Patrones H-001..H-010)
python -m pytest -v

# Importar cuadro tarifario oficial
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv --dry-run
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv

# API REST + Landing Ciudadana (http://127.0.0.1:8000)
uvicorn src.api.main:app --reload --port 8000

# Consola Interna HITL y Agregador Patrimonial de 60 Meses (puerto 8502)
streamlit run src/ui/review_app.py --server.port 8502
```

## 7. Lo que este repositorio no demuestra

- **Tarifas de desarrollo:** Las tarifas sembradas automáticamente (`seed_cuadros_ejemplo`) sirven para probar el motor, no para sostener un reclamo formal sin cargar la resolución oficial vigente.
- **Cobertura completa de Brasil y España:** Aunque existen adaptadores iniciales (`adapters/br/enel_rj_2026.yaml`), la validación con cuadros homologados de ANEEL y CNMC es trabajo en curso.
- **Validez legal automática:** Todo monto identificado como `COBRO_INDEBIDO` requiere revisión humana y respaldo documental antes de presentarse ante la distribuidora o el ente regulador.

## Licencia

Distribuido bajo licencia **MIT** (`LICENSE`).
