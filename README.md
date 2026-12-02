# ⚡ Invoice Auditor — Deterministic Utility Bill Financial Leakage & Regulatory Audit Engine


[![CI · Validación de Adaptadores y Golden Set](https://github.com/marcosesparza76/Invoice-Auditor/actions/workflows/ci_validate.yml/badge.svg)](https://github.com/marcosesparza76/Invoice-Auditor/actions/workflows/ci_validate.yml) 

[![License: MIT](https://img.shields.io/badge/License-MIT-amber.svg)](LICENSE)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://python.org)

## 📋 Overview

**Core Thesis:** Reading the bill is only the prerequisite. The actual product is finding lost money systematically and demonstrably.

**Invoice Auditor** is a deterministic, rule-driven ingestion, anonymization, arithmetic verification, and financial leakage audit engine for electricity utility bills across **Argentina, Brazil, and Spain**. It transforms unstructured PDFs and mobile captures into legally traceable audit dossiers, identifying provable overcharges (`COBRO_INDEBIDO`) and avoidable technical expenses (`GASTO_EVITABLE`) with reproducible calculations and per-period evidence—and when a difference cannot be proven, it explicitly abstains (`AUDITORIA_INCOMPLETA`).

Unlike black-box LLM wrappers, fragile web scrapers, or optimistic alert lists, this engine answers one question per bill: **Can this account be proven—and if it does not reconcile, how much money is at stake and under which exact category?**

## 🎯 Key Objectives

1. **Deterministic Financial Leakage Detection (`H-001` – `H-010`):** Detect unauthorized add-ons, overlapping billing periods, tariff schedule overcharges, uncredited adjustments, excessive VAT bases, and reactive power penalties using exact `Decimal` math.
2. **Strict Separation of Economic Outcomes:** Never inflate claims by mixing provable overcharges (`COBRO_INDEBIDO`) with future technical savings (`GASTO_EVITABLE`) or unverified leads (`INDICIO_PENDIENTE`).
3. **Honest Abstention & Post-Audit Governance:** Emit clean verdicts (`AUDITADA_LIMPIA`) only when independent tariff tables and regulatory controls actually ran; otherwise declare `AUDITORIA_INCOMPLETA`.
4. **Declarative Multi-Country Architecture:** Support regional utility formats (Edenor, EDEA, Edesur, Edelap, CALP Pinamar, EPE Santa Fe, Genneia MATER in Argentina; Enel Rio / Búzios in Brazil) purely via versioned `.yaml` adapters without modifying Python runtime code.
5. **Privacy by Design & CI/CD Regression Gate:** Pseudonymize PII in memory with salted SHA-256 tokens (`SUM_...`), enforce explicit unchecked consent, support audited on-demand erasure (`DELETE /suministros/{id}`), and gate every commit via `pytest` against a binary-redacted Golden Set.

## 📊 Separation of Economic Outcomes (Never Mixed)

| Economic Outcome | What It Means | Enters Claimable Subtotal? |
| :--- | :--- | :---: |
| **`COBRO_INDEBIDO`** | Documented overcharge against regulation, contract, or official tariff table with reproducible math (`H-003`, `H-004`, `H-006`, `H-008`, `H-009`). | **Yes** |
| **`GASTO_EVITABLE`** | Avoidable ongoing expense reducible via technical intervention (`H-002` contracted power, `H-007` reactive power / capacitor bank). | **No** *(reported separately as future savings)* |
| **`INDICIO_PENDIENTE`** | Anomalous pattern requiring contract, actual meter reading, or local ordinance to confirm (`H-001` third-party charges, `H-005` consecutive estimates, `H-010` reading consistency). | **No** *(zero claimable amount assigned)* |

## 🗂 Repository Structure

```text
invoice-auditor/
├── .github/
│   └── workflows/
│       └── ci_validate.yml             # Linux CI regression gate (YAML, Golden Set, H-001..H-010)
├── .streamlit/
│   └── config.toml                     # Executive dark boardroom theme configuration
├── adapters/
│   ├── ar/                             # Argentine utility adapters (Edenor, EDEA, Edesur, Edelap, CALP, EPE, Genneia MATER)
│   ├── br/                             # Brazilian utility adapters (Enel Rio / Búzios REN 1.000/2021)
│   └── es/                             # Spanish tariff adapters (2.0TD)
├── config/
│   ├── catalogo_hallazgos.yaml         # Standardized H-001 to H-010 finding taxonomy & evidence rules
│   ├── conceptos_canonicos.yaml        # Canonical billing line-item dictionary
│   └── eras_regulatorias.yaml          # Regulatory regime boundaries (Decree 332/22, 943/25, MATER, REN 1.000)
├── data/
│   └── templates/                      # CSV templates for official gazetted tariff schedules
├── scripts/
│   ├── anonimizar_lote.py              # 1-to-1 synthetic PII redaction & image quality gate
│   ├── generar_golden_json.py          # Ground Truth JSON fixture generator
│   └── import_tarifas.py               # Bulk official tariff schedule loader (--dry-run supported)
├── src/
│   ├── api/
│   │   └── main.py                     # FastAPI REST service (/auditar, /expedientes, /resumen-patrimonial, /metricas)
│   ├── core/
│   │   ├── database.py                 # SQLite persistence & official tariff lookup engine
│   │   ├── privacy.py                  # Salted SHA-256 pseudonymization (fail-closed in prod) & binary redaction
│   │   ├── schema.py                   # Pydantic v2 canonical models & explicit audit states
│   │   └── transforms.py               # Exact multi-currency Decimal & date parsers (ARS, USD, BRL, EUR)
│   ├── pipeline/
│   │   ├── image_preprocessor.py       # OpenCV Laplacian sharpness, CLAHE & deskew gate
│   │   ├── step1_ingest.py             # Zero-OCR PyMuPDF + RapidOCR/PaddleOCR hybrid router
│   │   ├── step5_verify.py             # Dual verification (5A Arithmetic Closure + 5B Leakage & Tariff Audit)
│   │   └── runner.py                   # 6-layer deterministic orchestrator
│   ├── reports/
│   │   └── pdf_report.py               # ReportLab formal pericial PDF dossier generator
│   └── ui/
│       ├── landing_upload.py           # Citizen upload portal with explicit unchecked consent
│       └── review_app.py               # Internal HITL & 60-month patrimonial aggregation console
├── tests/
│   ├── golden_set/                     # Physically redacted PDFs + validated Ground Truth JSONs
│   ├── test_golden_set.py              # YAML schema & strict Golden Set regression tests
│   └── test_patrones_dinero_perdido.py # Pathological leakage suite (H-001, H-003, H-005, H-007, H-008)
├── web/
│   └── index.html                      # Lightweight citizen-facing landing page
├── streamlit_app.py                    # Streamlit Community Cloud entry point
├── pyproject.toml                      # Pytest path & project configuration
├── requirements.txt                    # Python dependencies
├── LICENSE                             # MIT License
└── README.md                           # Project documentation
```

## ⚙ Prerequisites & Quickstart

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Run deterministic regression suite (YAML + Golden Set + Leakage Patterns)
python -m pytest -v

# 3. Dry-run & import official gazetted tariff schedules
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv --dry-run
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv

# 4. Launch Executive Streamlit Console (http://localhost:8502)
streamlit run streamlit_app.py --server.port 8502

# 5. Launch FastAPI REST Service & Citizen Portal (http://127.0.0)
uvicorn src.api.main:app --reload --port 8000
```

## 📄 Supported Input Formats (PDFs & Mobile Photos)

**Invoice Auditor** does not only process digital PDFs. Both the core pipeline (`step1_ingest.py`) and the REST API (`POST /auditar`) accept:
- **Native Vector PDFs (`.pdf`):** Extracted directly via `PyMuPDF` (`>= 150 chars/page`) with zero OCR overhead and exact `Decimal` fidelity.
- **Scanned PDFs & Mobile Captures (`.jpg`, `.jpeg`, `.png`, `.webp`):** Routed through `src/pipeline/image_preprocessor.py` (**OpenCV** Laplacian blur gate, **CLAHE** contrast equalization, and automatic **deskew**) before running hybrid OCR (`RapidOCR` / `PaddleOCR`). Low-legibility captures are flagged and quarantined in `EN_REVISION` rather than guessed.

## 🔒 Two-Layer Anonymization & Privacy Architecture

1. **Runtime Pseudonymization & Erasure (`src/core/privacy.py`):**
   - **Salted Supply Tokens (`seudonimizar_id`):** Account numbers and meter IDs are hashed in memory using `SHA-256(INVOICE_PRIVACY_SALT + value)` into irreversible `SUM_...` tokens. In `production` mode, the service **fails closed** if `INVOICE_PRIVACY_SALT` is missing or left at its default value.
   - **Raw Text Scrubbing (`anonimizar_texto_crudo`):** Tax IDs (`CUIT` / `DNI` / `CPF`) and payment barcodes are masked before logging or storage.
   - **Zero Raw Retention & Audited Erasure:** Public portal uploads require explicit unchecked consent, delete the temporary uploaded file immediately after analysis, and support audited on-demand deletion via `DELETE /suministros/{suministro_anon}` (logged to `data/processed/borrados_privacidad.log`).
2. **Destructive Golden Set Anonymization (`scripts/anonimizar_lote.py`):**
   - Before adding real utility bills to `tests/golden_set/`, `redactar_pdf_fisico()` applies **true binary PyMuPDF redactions** (`page.add_redact_annot` + `page.apply_redactions()`), permanently destroying underlying PII text strings from the PDF stream (never merely drawing a visual black box) and replacing identifiers 1-to-1 with synthetic values.

## 🛠 Environment Configuration

Create a `.env` file or export these variables in PowerShell before running in production:

```powershell
\$env:INVOICE_ENV = "production"                        # Enforces fail-closed privacy salt check
\$env:INVOICE_PRIVACY_SALT = "replace-with-32char-secret"
\$env:INVOICE_ADMIN_TOKEN = "replace-with-admin-token"  # Protects numeric /expedientes/{id} lookups
```

## 💻 Usage Examples (CLI, Python & REST API)

```powershell
# 1. Anonymize a batch of real PDFs or photos before adding to Golden Set
python -m scripts.anonimizar_lote --input-dir data/raw --output-dir tests/golden_set

# 2. Import an official tariff schedule (always enters as PENDIENTE)
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv

# 3. Explicitly approve a verified tariff row with documentary hash & location
python -m scripts.aprobar_tarifa --id 1 --responsable "Auditor" --observacion "Verified against ENRE annex" --referencia "Res. ENRE 120/2026" --documento-sha256 "<64-char-sha256>" --ubicacion "Anexo I, Fila 4"

# 4. Run single-bill audit from Python
python -c "from src.pipeline.runner import procesar_factura; f, h = procesar_factura('tests/golden_set/edenor_anon_02.pdf', persistir_db=False); print(f.extraccion.estado, len(h))"

# 5. Submit a PDF or JPG/PNG bill via REST API (with uvicorn running on port 8000)
curl.exe -X POST "http://127.0.0" -F "archivo=@tests/golden_set/edenor_anon_02.pdf"
```

## 📑 Audit Report Schema & Field Reference

Every audit response (`AuditoriaResponse` via REST API, SQLite `expedientes_auditoria`, and the pericial PDF dossier) exposes structured, reproducible fields:

### Top-Level Dossier Fields (`FacturaCanonica` & `MetadataExtraccion`)

| Field | Type | Description |
| :--- | :--- | :--- |
| `extraccion.estado` | `str` | Final post-audit state: `EN_REVISION`, `AUDITORIA_INCOMPLETA`, `AUDITADA_LIMPIA`, `CON_DIFERENCIA`, or `CON_OPORTUNIDAD`. |
| `extraccion.motivo_estado` | `str` | Human-readable explanation of why the state was assigned (e.g., missing approved tariff, period crossing rate changes, or confirmed overcharge). |
| `extraccion.cierre_aritmetico` | `bool` | `True` if `abs(billed_total - sum(components)) <= max(0.5%, 0.10)`. If `False`, economic evaluation is blocked. |
| `extraccion.delta` | `Decimal` | Exact arithmetic discrepancy between printed total and sum of extracted line items. |
| `extraccion.confianza` | `float` | Weighted extraction confidence (`0.0`–`1.0`). Scores `< 0.85` quarantine the bill in `EN_REVISION`. |
| `extraccion.sha256_archivo` | `str` | 64-character SHA-256 fingerprint of the original uploaded file (used as non-enumerable lookup key). |
| `suministro.valor` | `str` | Irreversible salted pseudonym (`SUM_...`) grouping historical bills of the same supply point. |
| `era_regulatoria` | `str` | Active tariff regime ID (e.g., `ar-segmentacion-2022`, `ar-decreto943-2026`, `br-ren1000-2021`). |

### Finding & Evidence Fields (`HallazgoAuditoria` & `EvidenciaTarifaria`)

| Field | Type | Description |
| :--- | :--- | :--- |
| `codigo_hallazgo` | `str` | Rule identifier from `config/catalogo_hallazgos.yaml` (`H-001` through `H-010`). |
| `tipo_resultado` | `str` | Economic classification: `COBRO_INDEBIDO`, `GASTO_EVITABLE`, or `INDICIO_PENDIENTE`. |
| `entra_subtotal_reclamable` | `bool` | `True` **only** when `tipo_resultado == "COBRO_INDEBIDO"` with complete documentary evidence and `diferencia > 0`. |
| `importe_facturado` / `importe_esperado` | `str` | Exact `Decimal` strings comparing billed amount vs. deterministic normative expectation in the bill's `moneda`. |
| `diferencia` | `str` | Signed discrepancy (`facturado - esperado`). Negative values (in user's favor) never enter claimable subtotals. |
| `formula_calculo` | `str` | Reproducible arithmetic formula (e.g., `170.3730 kWh * 200 kWh = 34074.60 ARS`). |
| `evidencias[]` | `list` | Immutable snapshot of the approved tariff (`tarifa_id`, `origen`, `referencia_documental`, `documento_sha256`, `ubicacion_documental`, `vigencia_desde`, `vigencia_hasta`, `validada_por`, `validada_en`). |

## ⚙️ Technical Architecture: Core Functions & Data Processing Flow

```text
[PDF / JPG / PNG]
       │
       ▼
1. ingestar_documento()           (src/pipeline/step1_ingest.py)
   ├─ Computes SHA-256 binary hash.
   ├─ PyMuPDF extracts native vector text (>= 150 chars/page) OR
   └─ preprocesar_imagen() + RapidOCR/PaddleOCR rescues scanned/mobile images.
       │
       ▼
2. paso2_identificar()            (src/pipeline/runner.py)
   └─ Matches immutable header markers & Tax IDs against adapters/**/*.yaml.
       │
       ▼
3. _aplicar_regla() + seudonimizar_id()  (runner.py & src/core/privacy.py)
   ├─ Extracts dates, kWh, and signed Decimal amounts (transforms.py).
   └─ Hashes supply/meter IDs into salted SUM_... tokens before persistence.
       │
       ▼
4. Verificar Cierre Aritmético    (runner.py)
   └─ Validates sum(componentes) == totales.total; blocks audit if delta > tolerance.
       │
       ▼
5. auditar_normativa()            (src/pipeline/step5_verify.py)
   ├─ Isolates wholesale MATER contracts (generadora_mater / comercializador_mater).
   ├─ validar_era_regulatoria() checks country & era date boundaries.
   ├─ _analizar_patrones_longitudinales() & _auditar_componentes_puntuales() flag H-001..H-010.
   └─ seleccionar_tarifa_aplicable() (src/core/tariff_selector.py) enforces 9-step approval & coverage gate.
       │
       ▼
6. Persist & Render Dossier       (database.py, main.py, src/reports/pdf_report.py)
   ├─ Stores revisioned expediente + evidencias_json snapshot in SQLite (vigente = 1).
   └─ generar_informe_pericial_pdf() builds a 6-point verifiable ReportLab PDF dossier.
```

## 🛠 Technical Challenges & Post-Mortem

1. **Multi-Line Municipal Taxes & Informative Subtotals (Edenor & EDEA):**
   - *Issue:* `PyMuPDF` split municipal contribution clauses across lines, while EDEA printed intermediate subtotals (`C.F +ENERGIA SIN SUBSIDIO`), negative advance deposits, and asterisk padding (`$*****88.748,61`).
   - *Solution:* Replaced single-line wildcards with bounded multi-line lookaheads, excluded informative subtotals from component rules, and implemented signed `Decimal` parsing with padding sanitization in `transforms.py`.
2. **Preventing Inflated Claims & False Clean Verdicts:**
   - *Issue:* Mixing reactive power surcharges (`H-007`) or unverified add-ons (`H-001`) into claimable totals overstated recoverable amounts, while missing tariff rows previously defaulted to `PUBLICABLE`.
   - *Solution:* Enforced strict separation into `COBRO_INDEBIDO`, `GASTO_EVITABLE`, and `INDICIO_PENDIENTE`, and introduced post-audit honest abstention (`AUDITORIA_INCOMPLETA`).
3. **Clean CI Database Initialization:**
   - *Issue:* Running `pytest` on a fresh Linux runner without a pre-existing SQLite file raised `no such table: cuadros_tarifarios`.
   - *Solution:* Unified all tariff lookups onto `tabla_tarifaria` initialized automatically by `init_db()` and seeded deterministically during tests.

## 🏛 ITIL 4 Operational Governance

- **Incident Management:** Bills failing arithmetic closure (`delta > max(0.5%, 0.10)`) or scoring `< 0.85` confidence are quarantined in `EN_REVISION` for HITL inspection.
- **Problem Management:** Layout redesigns or regulatory shifts (e.g., Decree 332/22 to Decree 943/25) are resolved structurally via versioned `.yaml` adapters.
- **Change Enablement:** Every pull request and push triggers `.github/workflows/ci_validate.yml` running `pytest -v`.
- **Service Configuration Management (CMDB):** Every audit dossier binds binary `SHA-256`, exact adapter version, and tariff resolution validity dates.

## 🔬 Methodological Scope & Declared Limitations

- **Development Seed Tariffs:** Built-in sample rows (`seed_cuadros_ejemplo`) validate engine mechanics and must not be used for formal legal claims without importing the official gazetted resolution (`ENRE` / `OCEBA` / `ANEEL` / `CNMC`).
- **Wholesale MATER Isolation:** Commercial generator contracts (`Genneia MATER`) share the ingestion and canonical layer but are isolated from residential distribution rules.
- **Human Legal Sign-Off:** Every `COBRO_INDEBIDO` dossier requires human review and supporting contractual/regulatory documentation before filing with a utility or regulator.

## 🧠 Process Evaluation & Metacognition

1. **From OCR Wrapper to Financial Leakage Engine:** Recognized that reading PDFs is commodity infrastructure; true user value lies in longitudinal `SUM_` series analysis (`H-003` overlapping periods, `H-005` repeated estimates, `H-009` uncredited adjustments) and 60-month patrimonial consolidation.
2. **From Naive Alerts to Auditable Restraint:** Adopted the rule that *an auditor that cannot state its own limits is just a calculator with opinions*, leading to explicit `AUDITORIA_INCOMPLETA` states and strict separation of recoverable vs. avoidable costs.

## 🌐 Cross-Industry Reusability

The underlying architecture (**Declarative YAML Parsers + Exact Decimal Arithmetic Closure + Salted PII Pseudonymization + SQLite/Postgres Evidence Store + FastAPI/Streamlit**) serves as a reusable template for:
- **Water, Gas & Telecom Auditing:** Detecting duplicate billing cycles, unauthorized value-added services, and tax-base errors.
- **Commercial Real Estate & Condos (PropTech):** Auditing multi-meter common-area utility bills and power-factor penalties across building portfolios.
- **Corporate FinOps & Logistics:** Reconciling freight invoices and recurring SaaS/cloud billing against contracted rate cards.

## ❓ Technical FAQ

**1. Why use deterministic YAML + Regex rules instead of an LLM to extract bills?**
LLMs hallucinate digits, silently round decimals, and cannot guarantee exact arithmetic closure. Declarative YAML rules combined with `Decimal` balance checks guarantee 100% reproducibility and legal traceability.

**2. How is user privacy protected when uploading real bills?**
Supply IDs and meter numbers are hashed in memory using a salted SHA-256 function (`SUM_...`) that fails closed in production if unconfigured. Public portal uploads require explicit unchecked consent, discard raw PDFs immediately after extraction, and support audited deletion via `DELETE /suministros/{suministro_anon}`.

## 🤝 Contributing & License

Contributions, new utility `.yaml` adapters, and anonymized test fixtures are welcome. Distributed under the **MIT License** (`LICENSE`).

## 🔍 Audit Honesty & Current Verification Scope

- **Rules Producing Leads Only (`INDICIO_PENDIENTE`):** `H-001` (third-party add-ons without contract check), `H-003` (overlapping billing periods pending line-by-line reconciliation), `H-005` (consecutive estimated readings), `H-008` (VAT ratio anomalies pending jurisdictional tax rules), and `H-010` (meter reading vs. billed kWh consistency) never enter the claimable subtotal on their own.
- **Verified Economic Comparisons:** Single-period `kWh` active energy comparisons (`H-004`) when an unambiguous, non-stepped official tariff row covers the entire billing cycle (`vigencia_desde <= periodo.desde` and `vigencia_hasta >= periodo.hasta`).
- **Mandatory Abstention Cases (`AUDITORIA_INCOMPLETA`):** Missing tariff tables, partial component coverage (e.g., fixed charge present without energy rate), multi-tier period crossings without tranche proration, unhomologated monthly/bi-monthly day conventions, and wholesale `MATER` contracts (`generadora_mater` / `comercializador_mater`).
- **Pending Engineering Work:** Multi-tranche tariff proration across mid-cycle rate changes, documented fiscal rules for `H-008`, credit-note reconciliation for `H-009`, and contracted demand curves for `H-002`.

## 🧭 ITIL 4 Guiding Principles Applied

1. **Focus on Value:** Measure confirmed economic differences (`COBRO_INDEBIDO`), not raw alert counts.
2. **Start Where You Are:** Leverage deterministic YAML extraction and arithmetic closure as the non-negotiable baseline.
3. **Progress Iteratively with Feedback:** Enforce positive, negative, and abstention regression tests (`test_seguridad_veredictos.py`) before adding new utilities.
4. **Collaborate and Promote Visibility:** Separate recoverable overcharges, avoidable technical expenses, and unverified leads across API, UI, and PDF reports.
5. **Think and Work Holistically:** Preserve identical finding classification (`tipo_resultado`, `entra_subtotal_reclamable`, `evidencia_aplicada`) from rule engine to SQLite and final PDF dossier.
6. **Keep It Simple and Practical:** Abstain explicitly (`AUDITORIA_INCOMPLETA`) instead of guessing proration conventions or tax rules.
7. **Optimize and Automate:** Never automate an unvalidated heuristic as a confirmed legal claim.

## ⚖️ Analytical & Legal Disclaimer

- **Technical Audit Tool, Not Legal Counsel:** **Invoice Auditor** provides deterministic arithmetic and regulatory rule checks based on publicly available tariff resolutions and user-supplied documents. Its outputs (`COBRO_INDEBIDO`, `GASTO_EVITABLE`, `INDICIO_PENDIENTE`) constitute technical audit findings—not formal legal advice or binding administrative rulings.
- **No Unverified Automated Claims:** Where tariff schedules, multi-tranche proration rules, fiscal criteria, or underlying contracts are missing, the engine explicitly abstains (`AUDITORIA_INCOMPLETA`).
- **Verification Before Filing:** Before submitting any administrative claim before a utility provider or regulatory body (such as **ENRE**, **OCEBA**, **ANEEL**, or **CNMC**), all flagged figures and supporting documentation must be independently reviewed and validated by a qualified professional or the account holder.


## 🧾 Governed Tariff Evidence Lifecycle (Import -> Approval -> Audit)

- **Two-Step Evidence Gate:** Tariff rows imported via `python -m scripts.import_tarifas` always enter `tabla_tarifaria` as `PENDIENTE`. Sample seed rows (`EJEMPLO`) can never be approved or used for recoverable claims.
- **Explicit Approval CLI:** Official or contractual rows must be approved via `python -m scripts.aprobar_tarifa --id <ID> --responsable "<Name>" --observacion "<Notes>" --referencia "<Resolution>" --documento-sha256 "<64-char-SHA256>" --ubicacion "<Annex/Table/Row>"`.
- **Two Verified Execution Scenarios:**
  1. **Without Approved Evidence (`AUDITORIA_INCOMPLETA`):** When no `APROBADA` tariff row covers the bill's country, issuer, regulatory era, class, subsidy tier, and full billing period, the engine abstains explicitly and omits clean verdicts from the PDF report.
  2. **With Approved Official Reference (`CON_DIFERENCIA` / `AUDITADA_LIMPIA`):** Once a gazetted resolution is approved with its SHA-256 hash and document location, `auditar_normativa` freezes an immutable `EvidenciaTarifaria` snapshot inside the finding, SQLite storage, REST API (`/expedientes/{id}`), and pericial PDF dossier—marking every confirmed overcharge as *pending review for potential claim* while keeping avoidable reactive power (`H-007`) and leads (`INDICIO_PENDIENTE`) outside the claimable subtotal.


## Governance & Methodology

Detailed governance, audit limitations, engineering rationale,
ITIL controls and evidence lifecycle documentation are available in:

- [docs/GOVERNANCE_AND_METHODOLOGY.md](docs/GOVERNANCE_AND_METHODOLOGY.md)


## 8. Usage Examples & Environment Setup
# (Comandos de configuración, anonimización, importación de tarifas y pruebas de auditoría vía CLI o REST)

## 9. Audit Report Schema
# (Esquemas detallados para extracción, hallazgos y evidencias tarifarias)

## 10. Technical Architecture
# (Flujo de 6 pasos desde ingesta de documentos hasta persistencia en SQLite y generación de ReportLab PDF)

## 11. Cross-Industry Reusability
# (Reutilización en auditoría de gas, agua, telecomunicaciones, Real Estate y FinOps)

## 12. FAQ & 13. Contributing & License
# (Preguntas frecuentes, contribuciones bajo licencia MIT)

## 14. Governance & Methodology
# Documentación completa en: docs/GOVERNANCE_AND_METHODOLOGY.md
