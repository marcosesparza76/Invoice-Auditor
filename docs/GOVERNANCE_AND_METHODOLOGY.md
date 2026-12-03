# 🏛 Governance & Methodology

Governance controls, methodological decisions, audit constraints, evidence lifecycle, ITIL 4 alignment, and legal disclaimer for **Invoice Auditor**.

> 🔙 **Back to main documentation:** [README.md](../README.md)

---

## 1. 🛠 Technical Challenges & Post-Mortem

- **Municipal taxes and informative subtotals (Edenor / EDEA):** Fixed in `transforms.py` using bounded multi-line *lookaheads*, asterisk-padding sanitization (`$*****88.748,61`), and exclusion of intermediate subtotals (`C.F +ENERGIA SIN SUBSIDIO`).
- **Preventing inflated claims:** Strict separation among `COBRO_INDEBIDO`, `GASTO_EVITABLE`, `INDICIO_PENDIENTE`, and honest abstention (`AUDITORIA_INCOMPLETA`).
- **Clean CI initialization:** Standardized tariff queries onto `tabla_tarifaria` via `init_db()` to guarantee deterministic `pytest` execution on ephemeral Linux runners.

---

## 2. ⚙️ ITIL 4 Operational Governance

- **Incident Management:** Automatic quarantine into `EN_REVISION` status for utility bills with arithmetic discrepancies (`delta > max(0.5%, 0.10)`) or weighted extraction confidence below `0.85`.
- **Problem Management:** Structural adaptation to bill layout redesigns or regulatory shifts (e.g., Decree 332/22 to Decree 943/25) via versioned `.yaml` adapters without altering the Python core.
- **Change Enablement:** Mandatory continuous integration in `.github/workflows/ci_validate.yml` running `pytest -v` on every `push` and `pull request`.
- **Configuration Management (CMDB):** End-to-end traceability for every dossier by binding the original file's `SHA-256` binary hash, the exact adapter version, and the documentary validity period of the applied tariff.

---

## 3. 🔬 Methodological Scope & Declared Limitations

- **Test tariffs:** Seed rows (`seed_cuadros_ejemplo` / `EJEMPLO`) validate engine mechanics and can **never** be approved or used for formal claims without importing the official gazetted resolution (`ENRE`, `OCEBA`, `ANEEL`, `CNMC`).
- **MATER isolation:** Wholesale commercial generator or marketer contracts (`Genneia MATER`) share the ingestion layer but are isolated from residential distribution rules.
- **Human Legal Sign-Off:** Every dossier emitted as `COBRO_INDEBIDO` requires professional review and supporting documentation prior to any formal filing.

---

## 4. 🧠 Metacognition & Process Evolution

- **From OCR viewer to financial leakage engine:** Transition from basic text extraction to longitudinal supply-point analysis (`SUM_...`) and 60-month patrimonial consolidation (`H-003` overlapping periods, `H-005` repeated estimates, `H-009` uncredited adjustments).
- **From naive alerts to auditable restraint:** Adoption of the guiding principle: *an auditor that cannot state its own limits is just a calculator with opinions*.

---

## 5. 🔍 Audit Honesty & Verification Scope

- **Leads (`INDICIO_PENDIENTE`):** Rules `H-001` (third-party charges), `H-003` (overlapping periods), `H-005` (consecutive estimated readings), `H-008` (VAT rate anomalies), and `H-010` (meter reading consistency) generate traceable leads without entering the direct claimable subtotal.
- **Verified comparisons:** Active energy consumption in `kWh` (`H-004`) subject to tariff tiers and full coverage of the billed cycle (`vigencia_desde <= periodo.desde` and `vigencia_hasta >= periodo.hasta`).
- **Mandatory abstention (`AUDITORIA_INCOMPLETA`):** Emitted explicitly when approved tariff schedules are missing, component coverage is partial, validity periods cross without a proration rule, or contracts are `MATER`.

---

## 6. 🧭 ITIL 4 Guiding Principles Applied

1. **Focus on value:** Prioritize confirmed economic differences (`COBRO_INDEBIDO`) over raw alert volume.
2. **Start where you are:** Treat declarative `.yaml` extraction and exact arithmetic closure (`Decimal`) as the non-negotiable baseline.
3. **Progress iteratively with feedback:** Require positive, negative, and abstention regression tests (`test_seguridad_veredictos.py`) before onboarding new utilities.
4. **Collaborate and promote visibility:** Keep provable overcharges, avoidable expenses, and pending leads strictly separated across the REST API, executive console, and pericial PDF.
5. **Think and work holistically:** Preserve identical classification (`tipo_resultado`, `entra_subtotal_reclamable`, `evidencias`) end-to-end from the rule engine to SQLite and ReportLab.
6. **Keep it simple and practical:** Abstain explicitly (`AUDITORIA_INCOMPLETA`) in the face of regulatory gaps rather than assuming undocumented tax or proration criteria.
7. **Optimize and automate:** Never automate an unvalidated heuristic as a confirmed legal claim.

---

## 7. ⚖️ Analytical & Legal Disclaimer

- **Technical tool, not legal counsel:** **Invoice Auditor** executes deterministic arithmetic and regulatory checks on submitted documents and tariff resolutions; its outputs constitute technical audit findings, not binding legal opinions.
- **Zero automated claims without backing:** When current schedules, proration rules, or underlying contracts are missing, the engine halts economic calculation and emits `AUDITORIA_INCOMPLETA`.
- **Pre-filing review:** Before initiating administrative claims before utility providers or regulatory bodies (**ENRE**, **OCEBA**, **ANEEL**, **CNMC**), amounts and supporting evidence must be verified by a qualified professional or the account holder.

---

## 8. 🧾 Tariff Evidence Lifecycle

1. **Entry as `PENDIENTE`:** Every tariff imported via `python -m scripts.import_tarifas` enters `tabla_tarifaria` with `PENDIENTE` status (`EJEMPLO` rows are locked against approval).
2. **Explicit approval via CLI:** Audited validation recording the reviewer, regulatory reference, `SHA-256` hash of the official document, and exact location:

```powershell
python -m scripts.aprobar_tarifa --id <ID> --responsable "<Name>" --observacion "<Notes>" --referencia "<Resolution>" --archivo-respaldo "<Path/To/Official.pdf>" --ubicacion "<Annex/Table/Row>"
```

3. **Verified execution scenarios:**
   - **Without approved evidence -> `AUDITORIA_INCOMPLETA`:** The engine abstains and omits clean-account verdicts from the pericial report.
   - **With approved evidence -> `CON_DIFERENCIA` / `AUDITADA_LIMPIA`:** Freezes an immutable snapshot (`EvidenciaTarifaria`) in SQLite, the REST API (`/expedientes/{id}`), and the pericial PDF, keeping avoidable expenses (`H-007`) and leads (`INDICIO_PENDIENTE`) outside the claimable subtotal.

---

## 9. 📌 Verified Scope & Policy Distinctions (Current Release)

- **Validated Fixture Coverage:** Current Golden Set regression fixtures cover 8 anonymized Argentine distribution bills (`Edenor`, `EDEA`). Brazil (`REN 1.000/2021`) and Spain (`2.0TD`) are cataloged at schema level without verified production rate tables.
- **Dimensional & Comparison Constraints:** Economic contrast (`H-004`) currently executes exclusively on single-line `energia_activa` billed in `kWh` against an approved `kWh` tariff row. Fixed charges (`cargo_fijo`) and multi-tier stepped lines trigger explicit abstention (`AUDITORIA_INCOMPLETA`) until proration rules are approved.
- **Full Comparison Persistence:** Every executed normative check—including clean zero-difference audits (`AUDITADA_LIMPIA`)—is persisted in `comparaciones_normativas` alongside `hallazgos_normativos`.
- **Mandatory Human Review (`requiere_revision_humana = True`):** Both incomplete audits and confirmed discrepancies (`CON_DIFERENCIA`) flag `requiere_revision_humana = True`. A calculated difference is only a technical finding prior to legal review and formal filing.
- **Retention vs. Analytical Window vs. Prescription:** Data retention (immediate discard of raw uploads + audited erasure), analytical lookback window (up to 60 bills), and statutory prescription limits are governed as three separate policies.

---

## 10. 🛡️ Revision 2 Hardening Log (December 3, 2026)

Following an independent technical, legal-methodological, and academic review of commit `28ca9b8`, the following boundary controls were implemented and verified in regression tests:

- **CLI Importer & Bytecode Gate (`F01`):** Restored `scripts/import_tarifas.py` CLI entrypoint (`--dry-run` verified via subprocess test), added `scripts/__init__.py`, protected `APROBADA` tariff rows against accidental overwrite or lateral closure during CSV re-imports (inserting a separate `PENDIENTE` revision instead), added idempotent `init_db` migrations for legacy SQLite schemas, and enforced `python -m compileall -q src scripts tests` in CI.
- **Unified Outcome Classification (`F02`):** Eliminated rule-code `OR` shortcuts in `src/ui/landing_upload.py`; citizen portal, API, and PDF dossier now classify a finding as claimable **only** when `tipo_resultado == "COBRO_INDEBIDO"`, `entra_subtotal_reclamable is True`, and `diferencia > 0`.
- **Fail-Closed API Authorization (`F03`):** Numeric dossier lookups (`GET /expedientes/{id}`), supply patrimonial summaries (`GET /suministros/{id}/resumen-patrimonial`), and privacy deletions (`DELETE /suministros/{id}`) strictly fail closed (`HTTP 403`) unless a valid `X-Admin-Token` (against a non-empty `INVOICE_ADMIN_TOKEN`) is provided. Document `SHA-256` is reserved strictly for integrity and single-dossier traceability, never as an access credential for historical summaries or deletion. `DELETE /suministros/{id}` removes `comparaciones_normativas`, `hallazgos_normativos`, `expedientes_auditoria`, and derived PDFs in a single audited transaction.
- **Active-Revision Aggregations & Chronological Window (`F04` / `F05`):** `/metricas` and `src/ui/review_app.py` filter strictly on `vigente = 1` (preventing double-counting across positive revisions), consume aligned patrimonial keys, and retrieve the **latest** 60 bills (`ORDER BY periodo_desde DESC LIMIT 60` then `ASC`).
- **Dimensional & Multi-Line Controls (`F06`):** Enforced strict `concept-unit` validation (`energia_activa` requires `kWh`; `cargo_fijo` requires `mes`/`bimestre` and triggers `AUDITORIA_INCOMPLETA` until proration rules are approved) and blocked multi-line/stepped energy items lacking individual sub-quantities.
- **Cryptographic Document Verification & Clean Audit Persistence (`F07` / `F08`):** `scripts/aprobar_tarifa.py` rejects synthetic digests (`z * 64`) and computes/verifies real `SHA-256` digests from `--archivo-respaldo`. All executed comparisons—including zero-difference clean audits (`AUDITADA_LIMPIA`)—are persisted in `comparaciones_normativas`.
- **Mandatory Human Review Flag & Regulatory Separation (`F09`):** `CON_DIFERENCIA` emits `requiere_revision_humana = True` in `AuditoriaResponse`; `config/eras_regulatorias.yaml` separates Spain `2.0TD` from `PVPC`, flags Brazil `REN 1.000/2021` Art. 323 as pending judicial confirmation, and notes jurisdictional regulation requirements for Argentina Decree 943/2025.
- **Honest Golden Set Metadata:** Automated Ground Truth JSON generation (`scripts/generar_golden_json.py`) explicitly marks `validado_por_humano: false` until manually signed off.
- **Controlled Pilot Telemetry (`telemetria_piloto`):** Public portal and API submissions enforce a 10 MB upload cap and log strictly non-PII technical metrics (file format, detected issuer, confidence, arithmetic closure, and outcome state) without storing raw uploads, account numbers, or user hashes.
- **Batch Resolution Approval (`scripts/aprobar_resolucion_lote.py`):** Enables auditing and approving all `PENDIENTE` (`origen='OFICIAL'`) tariff rows sharing a documentary reference against a single official PDF (`SHA-256`), preserving per-row dimensional checks and audit logs.
- **Real-Time PII-Free Pilot Alerts & Unified Entrypoint:** `streamlit_app.py` defaults to the Citizen Pilot Portal (`landing_upload.py`) while gating the Executive Console behind `INVOICE_ADMIN_TOKEN`, and dispatches non-blocking, PII-free technical notifications to Telegram (`TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`) via standard library `urllib.request`.
- **Automated Tariff Discovery vs. Human Sign-Off (`scripts/vigilancia_tarifaria.py` & `.github/workflows/vigilancia_tarifaria.yml`):** Periodically scans official regulator portals (ENRE, OCEBA/PBA, EPE), downloads new documents with cryptographic `SHA-256` hashing into `vigilancia_regulatoria_log`, and alerts via Telegram without ever auto-approving tariff tables (`APROBADA` still requires explicit human batch sign-off).
