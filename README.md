# ⚡ Invoice Auditor — Deterministic Utility Bill Financial Leakage & Regulatory Audit Engine

[![CI · Validación de Adaptadores y Golden Set](https://github.com/marcosesparza76/Invoice-Auditor/actions/workflows/ci_validate.yml/badge.svg)](https://github.com/marcosesparza76/Invoice-Auditor/actions/workflows/ci_validate.yml) 

[![License: MIT](https://img.shields.io/badge/License-MIT-amber.svg)](LICENSE)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://python.org)

## 1. 📋 Overview

**Core Thesis:** Reading the bill is only the prerequisite. The actual product is finding lost money systematically and demonstrably.

**Invoice Auditor** is a deterministic, rule-driven ingestion, anonymization, arithmetic verification, and financial leakage audit engine designed for electricity utility bills (currently validated on anonymized **Argentine** distribution fixtures, with extensible schema support for Brazil and Spain). It transforms unstructured PDFs and mobile captures into legally traceable audit dossiers, identifying provable overcharges (`COBRO_INDEBIDO`) and avoidable technical expenses (`GASTO_EVITABLE`) with reproducible calculations—and explicitly abstaining (`AUDITORIA_INCOMPLETA`) whenever regulatory or tariff evidence is incomplete.

Unlike black-box LLM wrappers, fragile web scrapers, or optimistic alert lists, this engine answers one question per bill: **Can this account be proven—and if it does not reconcile, how much money is at stake and under which exact category?**

## 2. 🎯 Key Objectives

1. **Deterministic Financial Leakage Detection (`H-001` – `H-010`):** Detect unauthorized add-ons, overlapping billing periods, tariff schedule overcharges, uncredited adjustments, excessive VAT bases, and reactive power penalties using exact `Decimal` math.
2. **Strict Separation of Economic Outcomes:** Never inflate claims by mixing provable overcharges (`COBRO_INDEBIDO`) with future technical savings (`GASTO_EVITABLE`) or unverified leads (`INDICIO_PENDIENTE`).
3. **Honest Abstention & Post-Audit Governance:** Emit clean verdicts (`AUDITADA_LIMPIA`) only when approved tariff tables and regulatory controls actually ran; otherwise declare `AUDITORIA_INCOMPLETA`.
4. **Declarative Multi-Country Architecture:** Support regional utility formats (Edenor, EDEA, Edesur, Edelap, CALP Pinamar, EPE Santa Fe, Genneia MATER in Argentina; Enel Rio / Búzios in Brazil; 2.0TD in Spain) purely via versioned `.yaml` adapters without modifying Python runtime code.
5. **Privacy by Design & CI/CD Regression Gate:** Pseudonymize PII in memory with salted SHA-256 tokens (`SUM_...`), enforce explicit unchecked consent, support audited on-demand erasure (`DELETE /suministros/{id}`), and gate every commit via `pytest` against a binary-redacted Golden Set.

## 3. 📊 Separation of Economic Outcomes

| Economic Outcome | What It Means | Enters Claimable Subtotal? |
| :--- | :--- | :---: |
| **`COBRO_INDEBIDO`** | Documented overcharge against regulation, contract, or official tariff table with reproducible math (`H-003`, `H-004`, `H-006`, `H-008`, `H-009`). | **Yes** |
| **`GASTO_EVITABLE`** | Avoidable ongoing expense reducible via technical intervention (`H-002` contracted power, `H-007` reactive power / capacitor bank). | **No** *(reported separately as future savings)* |
| **`INDICIO_PENDIENTE`** | Anomalous pattern requiring contract, actual meter reading, or local ordinance to confirm (`H-001` third-party charges, `H-005` consecutive estimates, `H-010` reading consistency). | **No** *(zero claimable amount assigned)* |

## 4. 🗂 Repository Structure

```text
invoice-auditor/
├── .github/workflows/
│   ├── ci_validate.yml                 # Linux CI regression gate (YAML, Golden Set, H-001..H-010)
│   └── vigilancia_tarifaria.yml        # Scheduled ENRE/OCEBA/EPE tariff watcher & Telegram alert
├── .streamlit/config.toml              # Executive dark boardroom theme configuration
├── adapters/
│   ├── ar/                             # Argentine utility adapters (Edenor, EDEA, Edesur, Edelap, CALP, EPE, Genneia MATER)
│   ├── br/                             # Brazilian utility adapters (Enel Rio / Búzios REN 1.000/2021)
│   └── es/                             # Spanish tariff adapters (2.0TD)
├── config/
│   ├── catalogo_hallazgos.yaml         # Standardized H-001 to H-010 finding taxonomy & evidence rules
│   ├── conceptos_canonicos.yaml        # Canonical billing line-item dictionary
│   └── eras_regulatorias.yaml          # Regulatory regime boundaries (Decree 332/22, 943/25, MATER, REN 1.000)
├── data/
│   ├── tarifas_oficiales/              # Downloaded official tariff PDFs/CSVs & SHA-256 evidence
│   └── templates/                      # CSV templates for official gazetted tariff schedules
├── docs/
│   └── GOVERNANCE_AND_METHODOLOGY.md   # ITIL 4 controls, audit limits, post-mortem & legal disclaimer
├── scripts/
│   ├── anonimizar_lote.py              # 1-to-1 synthetic PII redaction & image quality gate
│   ├── aprobar_resolucion_lote.py      # CLI batch resolution approval against official PDF SHA-256
├── aprobar_tarifa.py               # CLI explicit tariff approval with SHA-256 & annex reference
│   ├── generar_golden_json.py          # Ground Truth JSON fixture generator
│   ├── import_tarifas.py               # Bulk official tariff schedule loader (--dry-run supported)
└── vigilancia_tarifaria.py         # Automated ENRE/OCEBA/EPE tariff downloader & SHA-256 watcher
├── src/
│   ├── api/main.py                     # FastAPI REST service (/auditar, /expedientes, /resumen-patrimonial, /metricas)
│   ├── core/
│   │   ├── database.py                 # SQLite persistence & official tariff lookup engine
│   │   ├── privacy.py                  # Salted SHA-256 pseudonymization (fail-closed in prod) & binary redaction
│   │   ├── schema.py                   # Pydantic v2 canonical models & explicit audit states
│   │   ├── tariff_selector.py          # 9-step tariff approval & period coverage gate
│   │   └── transforms.py               # Exact multi-currency Decimal & date parsers (ARS, USD, BRL, EUR)
│   ├── pipeline/
│   │   ├── image_preprocessor.py       # OpenCV Laplacian sharpness, CLAHE & deskew gate
│   │   ├── step1_ingest.py             # Zero-OCR PyMuPDF + RapidOCR/PaddleOCR hybrid router
│   │   ├── step5_verify.py             # Dual verification (5A Arithmetic Closure + 5B Leakage & Tariff Audit)
│   │   └── runner.py                   # 6-layer deterministic orchestrator
│   ├── reports/pdf_report.py           # ReportLab formal pericial PDF dossier generator
│   └── ui/
│       ├── landing_upload.py           # Citizen upload portal with explicit unchecked consent
│       └── review_app.py               # Internal HITL & 60-month patrimonial aggregation console
├── tests/
│   ├── golden_set/                     # Physically redacted PDFs + validated Ground Truth JSONs
│   ├── test_golden_set.py              # YAML schema & strict Golden Set regression tests
│   └── test_patrones_dinero_perdido.py # Pathological leakage suite (H-001, H-003, H-005, H-007, H-008)
├── web/index.html                      # Lightweight citizen-facing landing page
├── streamlit_app.py                    # Streamlit Community Cloud entry point
├── pyproject.toml                      # Pytest path & project configuration
├── requirements.txt                    # Python dependencies
├── LICENSE                             # MIT License
└── README.md                           # Project documentation
```

## 5. ⚙ Quick Start

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Run deterministic regression suite (YAML + Golden Set + Leakage Patterns)
python -m pytest -v

# 3. Watch/download official tariff updates & import gazetted schedules
python -m scripts.vigilancia_tarifaria --solo-detectar
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv --dry-run
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv

# 4. Launch Unified Pilot App (Citizen Portal by default + Admin Console via INVOICE_ADMIN_TOKEN)
streamlit run streamlit_app.py --server.port 8501

# 5. Launch FastAPI REST Service & Citizen Portal (http://127.0.0.1:8000)
uvicorn src.api.main:app --reload --port 8000
```

## 6. 📄 Supported Input Formats

**Invoice Auditor** processes both digital documents and mobile captures through `src/pipeline/step1_ingest.py` and `POST /auditar`:

- **Native Vector PDFs (`.pdf`):** Extracted directly via `PyMuPDF` (`>= 150 chars/page`) with zero OCR overhead and exact `Decimal` fidelity.
- **Scanned PDFs & Mobile Captures (`.jpg`, `.jpeg`, `.png`, `.webp`):** Routed through `src/pipeline/image_preprocessor.py` (**OpenCV** Laplacian blur gate, **CLAHE** contrast equalization, and automatic **deskew**) before running hybrid OCR (`RapidOCR` / `PaddleOCR`). Low-legibility captures are quarantined in `EN_REVISION` rather than guessed.

## 7. 🔒 Privacy Architecture

1. **Runtime Pseudonymization & Erasure (`src/core/privacy.py`):**
   - **Namespaced & Idempotent Supply Tokens (`seudonimizar_id`):** Account numbers and meter IDs are hashed in memory using `SHA-256(INVOICE_PRIVACY_SALT + country + issuer + value)` into idempotent `SUM_...` tokens (preventing cross-utility collisions and double-hashing). In `production` mode, the service **fails closed** if `INVOICE_PRIVACY_SALT` is missing or left at its default value.
   - **Raw Text Scrubbing (`anonimizar_texto_crudo`):** Tax IDs (`CUIT` / `DNI` / `CPF`) and payment barcodes are masked before logging or storage.
   - **Zero Raw Retention, 10 MB Upload Cap & PII-Free Pilot Telemetry:** Public portal and REST API uploads enforce a strict **10 MB** file size cap, require explicit unchecked consent, record PII-free technical metrics (`telemetria_piloto` table + optional non-blocking Telegram push alert via `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` with format, issuer match, arithmetic closure, and status without account IDs or file hashes), delete temporary files immediately after analysis, and support audited on-demand deletion (`X-Admin-Token` required) via `DELETE /suministros/{suministro_anon}`, purging `comparaciones_normativas`, `hallazgos_normativos`, `expedientes_auditoria`, and derived PDFs (logged to `data/processed/borrados_privacidad.log`).
2. **Destructive Golden Set Anonymization (`scripts/anonimizar_lote.py`):**
   - Before adding real utility bills to `tests/golden_set/`, `redactar_pdf_fisico()` applies **true binary PyMuPDF redactions** (`page.add_redact_annot` + `page.apply_redactions()`), permanently destroying underlying PII text strings from the PDF stream and replacing identifiers 1-to-1 with synthetic values.

## 8. 💻 Usage Examples

### Production Environment Variables (PowerShell)

```powershell
$env:INVOICE_ENV = "production"                        # Enforces fail-closed privacy salt check
$env:INVOICE_PRIVACY_SALT = "replace-with-32char-secret"
$env:INVOICE_ADMIN_TOKEN = "replace-with-admin-token"  # Protects numeric /expedientes/{id} lookups
```

### CLI, Python & REST API Workflows

```powershell
# 1. Anonymize a batch of real PDFs or photos before adding to Golden Set
python -m scripts.anonimizar_lote --input-dir data/raw --output-dir tests/golden_set

# 2. Import an official tariff schedule (always enters as PENDIENTE)
python -m scripts.import_tarifas data/templates/cuadro_tarifario_template.csv

# 3. Explicitly approve a verified tariff row (or an entire official resolution in batch) with documentary SHA-256
python -m scripts.aprobar_tarifa --id 1 --responsable "Auditor" --observacion "Verified against ENRE annex" --referencia "Res. ENRE 120/2026" --archivo-respaldo "data/raw/res_enre_120_2026.pdf" --ubicacion "Anexo I, Fila 4"
python -m scripts.aprobar_resolucion_lote --referencia "Res. MyP 682/26" --responsable "Auditor" --observacion "Verified against official annex" --archivo-respaldo "data/raw/res_myp_682_26.pdf"

# 4. Run single-bill audit from Python
python -c "from src.pipeline.runner import procesar_factura; f, h = procesar_factura('tests/golden_set/edenor_anon_02.pdf', persistir_db=False); print(f.extraccion.estado, len(h))"

# 5. Submit a PDF or JPG/PNG bill via REST API (with uvicorn running on port 8000)
curl.exe -X POST "http://127.0.0.1:8000/auditar" -F "archivo=@tests/golden_set/edenor_anon_02.pdf"
```

## 9. 📑 Audit Report Schema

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
| `datos_utilizados` / `version_regla` | `dict` / `str` | Structured inputs (`consumo_kwh`, `valor_unitario`, `unidad`), currency (`moneda`), and rule version (`2.0`) persisted across SQLite and REST API. |
| `comparaciones_normativas` | `table` | Persists **every** executed tariff comparison in SQLite—including clean zero-difference audits (`AUDITADA_LIMPIA`)—for full reproducibility. |

## 10. ⚙️ Technical Architecture

```text
[PDF / JPG / PNG]
       │
       ▼
1. ingestar_documento()                  (src/pipeline/step1_ingest.py)
   ├─ Computes SHA-256 binary hash.
   ├─ PyMuPDF extracts native vector text (>= 150 chars/page) OR
   └─ preprocesar_imagen() + RapidOCR/PaddleOCR rescues scanned/mobile images.
       │
       ▼
2. paso2_identificar()                   (src/pipeline/runner.py)
   └─ Matches immutable header markers & Tax IDs against adapters/**/*.yaml.
       │
       ▼
3. _aplicar_regla() + seudonimizar_id()  (runner.py & src/core/privacy.py)
   ├─ Extracts dates, kWh, and signed Decimal amounts (transforms.py).
   └─ Hashes supply/meter IDs into salted SUM_... tokens before persistence.
       │
       ▼
4. Verificar Cierre Aritmético           (runner.py)
   └─ Validates sum(componentes) == totales.total; blocks audit if delta > tolerance.
       │
       ▼
5. auditar_normativa()                   (src/pipeline/step5_verify.py)
   ├─ Isolates wholesale MATER contracts (generadora_mater / comercializador_mater).
   ├─ validar_era_regulatoria() checks country & era date boundaries.
   ├─ _analizar_patrones_longitudinales() & _auditar_componentes_puntuales() flag H-001..H-010.
   └─ seleccionar_tarifa_aplicable() enforces 9-step approval, coverage, and dimensional (concept-unit) gate; blocks fixed/multi-line items without proration rules.
       │
       ▼
6. Persist & Render Dossier              (database.py, main.py, src/reports/pdf_report.py)
   ├─ Stores revisioned expediente, full comparaciones_normativas (including clean audits), and evidencias_json in SQLite (vigente = 1), protected by fail-closed X-Admin-Token auth (document SHA-256 is reserved strictly for integrity/traceability, never as access credential).
   └─ generar_informe_pericial_pdf() builds a 6-point verifiable ReportLab PDF dossier.
```

## 11. 🌐 Cross-Industry Reusability

The underlying engine (**Declarative YAML Parsers + Exact Decimal Arithmetic Closure + Salted PII Pseudonymization + SQLite/Postgres Evidence Store + FastAPI/Streamlit**) serves as a reusable template for:

- **Water, Gas & Telecom Auditing:** Detecting duplicate billing cycles, unauthorized value-added services, and tax-base errors.
- **Commercial Real Estate & Condos (PropTech):** Auditing multi-meter common-area utility bills and power-factor penalties across building portfolios.
- **Corporate FinOps & Logistics:** Reconciling freight invoices and recurring SaaS/cloud billing against contracted rate cards.

## 12. ❓ FAQ

**1. Why use deterministic YAML + Regex rules instead of an LLM to extract bills?**
LLMs hallucinate digits, silently round decimals, and cannot guarantee exact arithmetic closure. Declarative YAML rules combined with `Decimal` balance checks ensure deterministic arithmetic reproducibility within the verified scope; legal enforceability requires human review and primary documentary backing.

**2. How is user privacy protected when uploading real bills?**
Supply IDs and meter numbers are hashed in memory using a salted SHA-256 function (`SUM_...`) that fails closed in production if unconfigured. Public portal uploads require explicit unchecked consent, discard raw PDFs immediately after extraction, and support audited deletion via `DELETE /suministros/{suministro_anon}`.

## 13. 🤝 Contributing & License

Contributions, new utility `.yaml` adapters, and anonymized test fixtures are welcome. Distributed under the **MIT License** (`LICENSE`).

## 14. 🏛 Governance & Methodology

Detailed governance, technical post-mortem, audit scope & limitations, ITIL 4 controls, tariff evidence lifecycle, and legal disclaimer are available in:

- [docs/GOVERNANCE_AND_METHODOLOGY.md](docs/GOVERNANCE_AND_METHODOLOGY.md)

