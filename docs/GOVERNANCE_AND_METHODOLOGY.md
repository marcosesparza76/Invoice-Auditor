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
python -m scripts.aprobar_tarifa --id <ID> --responsable "<Name>" --observacion "<Notes>" --referencia "<Resolution>" --documento-sha256 "<64-char-SHA256>" --ubicacion "<Annex/Table/Row>"
```

3. **Verified execution scenarios:**
   - **Without approved evidence -> `AUDITORIA_INCOMPLETA`:** The engine abstains and omits clean-account verdicts from the pericial report.
   - **With approved evidence -> `CON_DIFERENCIA` / `AUDITADA_LIMPIA`:** Freezes an immutable snapshot (`EvidenciaTarifaria`) in SQLite, the REST API (`/expedientes/{id}`), and the pericial PDF, keeping avoidable expenses (`H-007`) and leads (`INDICIO_PENDIENTE`) outside the claimable subtotal.
