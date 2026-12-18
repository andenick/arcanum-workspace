---
name: anu-review
description: Systematic audit tool for reviewing data chapter/module quality across the Anu Framework. 12 weighted dimensions (D1–D12, sum 100%) plus 2 gates (D13 Data Authenticity, D14 Outward-Facing Intelligibility). Scores chapters, identifies gaps, generates action items.
metadata:
  version: "5.4"
  when-to-use: User wants to audit data quality, review a chapter for completeness, or run the 14-dimension quality assessment
  search-hints: review audit quality dimensions score completeness assessment data chapter D14 intelligibility
  argument-hint: "[chapter] or [action] [target]"
  requires: none
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Edit, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

All certification surfaces, including EXEMPLARY, require source-reading receipt, evidenced D1–D12 and D13 PASS. Missing evidence yields UNVERIFIED; author self-check never substitutes for independent cold reading. D10 = 0.35a + 0.55b + 0.10c (100,100,0 gives 90). D14 public terminology rules do not erase mandated internal archive provenance. Resolve D7/D8 paths through declared layouts. Legacy ungated examples are historical and cannot establish current certification.

# Anu Review v5.4

Systematic audit tool for reviewing how well data chapters/modules are integrated into a data construction project. 12 weighted dimensions (D1–D12) plus 2 gates (D13 Data Authenticity, D14 Outward-Facing Intelligibility). Part of the Anu Framework.

---

## Stage Position

**Floating** — can run at any pipeline stage; most valuable after Stage 5 when all data artifacts exist.

---

## Inputs

| Input | Source | Required |
|-------|--------|----------|
| `series_registry.json` | anu-ingestion output | Yes |
| `ANU_LEDGER.json` | anu-ledger output | Recommended (for D12) |
| `PIPELINE_STATE.json` | anu-build output | Recommended |
| `Inputs/KB/ch##_*.md` | HDARP extractions | Yes (for source material reading) |
| All stage artifacts (DPRs, scripts, CSVs, extenbooks, viz) | Prior pipeline stages | Yes |

---

## Outputs

| Output | Location | Description |
|--------|----------|-------------|
| Review report | `Technical/docs/REVIEW_REPORT_ch##.md` | Per-chapter dimension scores, gaps, action items |
| Gap analysis | `Technical/docs/GAP_ANALYSIS_ch##.md` | Prioritized list of missing artifacts |
| Checklist | `Technical/docs/CHECKLIST_ch##.md` | Pass/fail checklist per dimension |
| `PIPELINE_STATE.json` update | `Technical/PIPELINE_STATE.json` | Review score and certification level |
| Cold read (v12.4) | `<report dir>/COLD_READ.md` | PASS / FIX-FIRST verdict by an independent reader over rendered pages (see Cold-Read Stage) |

---

## Commands

| Command | Description |
|---------|-------------|
| `/anu-review [chapter]` | Review single chapter (e.g., `/anu-review 2`) |
| `/anu-review full [project]` | Review entire project |
| `/anu-review compare [ch1] [ch2]` | Compare two chapters |
| `/anu-review gaps [chapter]` | Show only gaps |
| `/anu-review score [chapter]` | Show only score |
| `/anu-review checklist [chapter]` | Show checklist with pass/fail |

---

## When to Use

Apply the Anu Review when:
- Completing a chapter integration
- Auditing existing data construction work
- Comparing implementation quality across chapters
- Identifying gaps in documentation or code
- Preparing for project milestones or handoffs

---

## Review Dimensions

The Anu Review evaluates **12 weighted dimensions** (D1–D12, summing to 100%) plus **2 gates** (D13, D14) that are scored 0–100 and reported alongside the weighted score but not folded into it.

### Weighted dimensions (D1–D12, sum = 100%)

| Dim | Weight | Description |
|-----|--------|-------------|
| D1 KB Completeness | 6% | Knowledge Base extraction quality and coverage |
| D2 Absorption Quality | 5% | Absorbed database coverage and accuracy |
| D3 Research Coverage | 8% | S###_research.json exists and is comprehensive for all series |
| D4 Decomposition Coverage | 9% | S###_DECOMPOSITION.md exists for all series |
| D5 DPR Completeness | 10% | Data Provenance Records quality |
| D6 EPR Completeness | 8% | Extension Provenance Records quality |
| D7 Chopped Validation | 9% | Anu Chopped CSV format compliance (dash notation, Row 1 metadata) |
| D8 Replicator Scripts | 12% | L## and P## scripts exist, run, produce correct output |
| D9 Extenbook Quality | 6% | 4-sheet structure, year formatting, registry-driven colors |
| D10 Viz Integration & Quality | 8% | Data artifacts + 10-point app quality checklist (charts render, no errors, metadata exposition, extension traces, validation passes) |
| D11 Test Coverage | 7% | Automated validation tests passing |
| D12 Documentation | 12% | DPRs, EPRs, decompositions, guides, README completeness |

### Gates (D13, D14 — scored 0–100, reported separately)

| Gate | Description |
|------|-------------|
| D13 Data Authenticity | No synthetic / placeholder / approximated / frozen data in any series |
| D14 Outward-Facing Intelligibility | Externally-distributed artifacts use public names, not internal jargon |

**D13 Data Authenticity Checklist**:
- [ ] No `np.random` calls in any L## or P## script
- [ ] No `"data_quality": "estimated_from_benchmarks"` in series_registry.json
- [ ] No `"status": "synthetic"` in series_registry.json
- [ ] Every CSV value traces to an identifiable source (KB extraction, API, published table)
- [ ] EPRs with faithfulness < 50% are flagged for data acquisition (v5.3: a flagged EPR fails this item whatever its document completeness; the EPR **Certification** field is one exact value of `CERTIFIED` / `CERTIFIED WITH NOTES` / `NOT CERTIFIED`, a missing or conflicting field is rejected, and `NOT CERTIFIED` is never read as a positive status)
- [ ] **Validation-class honesty (v5.1)**: no theoretical or extension-only series is parked under `book_period_validated`. Theoretical curves carry `status: theoretical_validated` (`validation_class: theoretical`); post-book-only series carry `status: extension_only_validated` (`validation_class: extension_only`). A mislabel here is a labeling-honesty defect (an internal review), not a data-fabrication defect, but it still fails D13's honesty bar.

Any synthetic series = automatic INCOMPLETE certification for the project.

**Certification-language rule (v5.1, MANDATORY).** Any project-level assurance headline this review emits — in `REVIEW_REPORT`, `PIPELINE_STATE.certification`, or a published cert — MUST **partition series by `validation_class`** (`book_verified` / `pipeline_consistent` / `theoretical` / `extension_only` / `study_replication`, per anu-ingestion § Validation Class) and MUST NOT report a blanket *"N PASS"* / *"N validated"* that conflates classes. A theoretical curve passing `PASS_THEORETICAL` is not evidence about book-period fidelity; an extension-only series validated against a post-book source is not book-verified. Blending them overstates the book-verified corpus (the ~7% inflation in F-3B-03 / defect 17). Report, e.g., *"91 book_verified / 8 theoretical / 2 extension_only / 8 study_replication / 9 data_unavailable"*, never a single "108 validated".

**D14 Outward-Facing Intelligibility Checklist**:

D14 audits every artifact an external party actually receives — the GitHub repo (`anu-publish`), the Drive package (`anu-drive`), the comprehensive archive (`anu-archive`), the methodology PDF, the codebook, and any project README/CITATION. The rule: external surfaces refer to content by its **public name**.

- [ ] The project's short identifier (e.g. a codename) is expanded at first use or absent
- [ ] No internal infrastructure names leak (Council-member names, internal tool names, internal directory names)
- [ ] Public data sources are cited by their public name and URL (FRED, BEA, BLS, OECD — not internal import folders)
- [ ] Internal acronyms (DPR, EPR, FPR, KB, L##/P##/V##, tier labels, wave labels) are either defined inline or absent from external surfaces
- [ ] DARP / HDARP, where mentioned, are honestly disclosed as the extraction method with the caveat that extraction errors are possible
- [ ] Methodological abbreviations (IROP, HP-filter, NIPA, etc.) are defined in a Notation or Glossary section
- [ ] Series-ID notation (`S###`, `-A`, `-EXT`, `-COMBINED`) is explained at first use
- [ ] **Validation-class honesty on external surfaces (v5.1)**: any "N series validated / N PASS" claim on a public README, methodology PDF, or data-package cert is **partitioned by `validation_class`** (book_verified vs theoretical vs extension_only vs study_replication), never a single conflated count. A blanket "108 validated" that hides 8 theoretical + 2 extension-only series is an outward-facing intelligibility defect (readers over-estimate the book-verified corpus). See the D13 certification-language rule.

Score D14: 100 minus deductions per unexplained internal term weighted by surface visibility (a README first-paragraph leak costs more than a deep-metadata leak). A score < 90 should block external distribution until remediated. See `docs/DATA_PROVENANCE_STANDARDS.md` (External Disclosure Policy) and `ANU_FRAMEWORK_GLOSSARY.md`.

---

## Mandatory Source Material Reading (CRITICAL)

**Before scoring ANY dimension**, the reviewer MUST:

1. **Read the original source material** via the Knowledge Base (`Inputs/KB/`). Every chapter has HDARP-extracted text from the author's book. Read the methodology sections, appendix descriptions, and figure captions.

2. **Cross-check data values** against the author's published figures and tables. Do not rely solely on automated validation — V01 reference value checks cover a sample of points, not every value.

3. **Verify unit conventions**. The author may use decimal (0.09 = 9%) while extensions use percent (9.0). Index bases may differ (2005=100 vs 2017=100). Growth rates vs levels. Always compare a few hand-computed values.

4. **Verify extension methodology matches the author's construction**. Read how the author built each series (what agency, what table, what formula), then confirm the extension uses the same agency, table, and formula. If the extension uses a different source, it must be documented as a proxy with justification.

5. **Check for scale mismatches at splice points**. Compare the last Author value with the first extension value. A relative difference >50% for non-volatile series, or a sign change, requires investigation.

**Why this matters**: In the reference project, automated validation (V01: 383/383 PASS) missed an 88x unit mismatch (S069) and a 5340x scale mismatch (S087) that were only caught by reading the actual data against the book. Source material reading is not optional.

---

## Cold-Read Stage (v12.4)

A report, brief or answers-first layer-1 document is not delivered until an **independent reader who authored nothing** in it has read the **rendered pages** and returned **PASS**. This stage is distinct from D14 (a jargon self-audit) and from the numerical gate (anu-docs `report_gate.py`). It asks whether a reader who was not in the campaign comes away with correct beliefs, and whether every page renders legibly.

| Element | Contract |
|---|---|
| Reader | One independent-reviewer subagent selected using the agent role policy, foreground: Sol in Codex or Opus in Claude are approved counterparts. It wrote none of the report, facts pack, figures or decision inventory; an author is a self-check, never a cold read. Record actual model/provider, role mapping and prior exposure. |
| Evidence | Every page rendered to PNG and read as an image. The PDF hashes are recorded. Reading the `.tex`/`.md` source is reviewing the draft, not the artifact |
| Source checks | **At least 3** printed claims traced to an **original** (page image, KB table, author-workbook row, published table, independent verification report). Report-vs-facts-pack comparisons do not count |
| Verdict | `PASS` or `FIX-FIRST`, with nothing in between |
| FIX-FIRST loop | Factual and structural findings are **fixed now** by the producer, never by the reader. Then the anu-docs order rule runs (fix → stage iteration row → regenerate → compile → render → **gate re-run**), and only then does the reader re-read the pages the fix touched. Editorial preferences are recorded, not applied. Unresolvable findings are recorded with the locus they would need |
| Awareness test | The producer plants one discrepancy in a disposable copy of the text or a page, and the reader must find it without being told where. NOT DETECTED is a finding against the read |
| Output | `COLD_READ.md`: verdict, reader identity, artifacts and hashes, reader-recovery checklist, ≥ 3 source checks, findings table, planted test, re-render recheck, limits, unresolved |

**Standing brief:** `templates/COLD_READER_BRIEF.md` (generic). Copy it into the reader's brief with absolute paths, and never tell the reader what to find. The cold read also checks the anu-docs prose rules (DOC16): figure numbering follows the document, every published ratio names its denominator, and DPR `**Status**` lines match the registry.

## Review Check: Offset-Paste Detector (v12.4)

Salvaged, predecessor or author-supplied extracts can carry a value block pasted at the wrong row: the right values in a correct year frame, shifted by N years. Value checks at a few anchor years miss this, because the shifted values are real numbers. When reviewing any series built from a salvaged or author extract, run two structural tests:

1. **Trailing/leading-NaN test.** Suppose the series has a block of empty years at one end and the source's coverage ends N years later (or starts N years earlier). Test the shift: slide the extract by ±1…±N years against an independent copy of the same line (an author workbook or a printed table). A shift that makes almost all overlapping cells byte-exact, where the unshifted alignment does not, is an offset paste.
2. **Base-year test.** For an index or a nominal/real pair, the base year is the row where the index equals its base value (e.g. 100) or where nominal equals real. If that row carries a year label other than the stated base year, the label axis is offset by the difference.

A detected offset is a **value-changing defect**: fix it in the loader, rebuild, and re-run the anchors. It is never a relabel. When one extract shows an offset, sweep every other file from the same salvage batch.

---

## Scoring Methodology

### Integration Score Calculation (v2.0)

```
Integration Score = Sum of (Dimension_Score × Weight) for D1–D12   (weights sum to 100%)
```

D13 (Data Authenticity) and D14 (Outward-Facing Intelligibility) are **gates**, not weighted dimensions: each is scored 0–100 and reported alongside the Integration Score. D13 failing (any synthetic series) forces INCOMPLETE certification regardless of the weighted score. D14 below 90 blocks external distribution but does not change the chapter's Integration Score — it is reported as a separate project-level number so reviews remain comparable across framework versions.

Uses the weights defined in the dimensions table above. When `ANU_LEDGER.json` exists, the D12 Documentation dimension can reference the Ledger's `coverage` percentages directly.

### Certification Levels

| Level | Score | Description |
|-------|-------|-------------|
| **EXEMPLARY** | ≥95% | Reference implementation, exceeds all standards |
| **COMPLETE** | ≥85% | Fully integrated, meets all core requirements |
| **ADEQUATE** | ≥70% | Functional with documented gaps |
| **INCOMPLETE** | <70% | Requires attention before production use |
| **UNVERIFIED** (v5.3) | n/a | Not a quality band: required evidence is missing (source-reading receipt, a D13 verdict, or a D1–D12 dimension). No certification is implied and the score is provisional |

A score band is only reachable when the gates allow it: any D13 FAIL (or unresolved blocker such as a malformed data file) forces INCOMPLETE; a missing/UNVERIFIED D13, a missing source-reading receipt, or an unverified D1–D12 dimension yields UNVERIFIED, never COMPLETE or EXEMPLARY; EXEMPLARY additionally needs D14 ≥ 90 (otherwise the cap is COMPLETE); D14 < 90 blocks external distribution and a missing D14 leaves it not approved.

### Runner contract (v5.3)

`scripts/run_review.py` implements the contract above. It computes mechanically what files can show (D3, D4, D5, D6, D7, D9, D12, D10a, D13 items 1–3/5/6, D0 presence) and takes the rest from an **evidence receipt** (`--evidence receipt.json`): D1, D2, D8 execution, D10b, D10c, D11, D13 item 4, D14 and the source-reading receipt. A receipt value can only lower a mechanical score. Missing evidence is UNVERIFIED, not PASS. The pre-v5.3 presence checks (data-file existence, R-token scans) remain only as weight-0 diagnostics. `scripts/validate_epr.py` reads the EPR status as one exact enum (see D13) and reports faithfulness separately from document completeness. The runner reads and never writes; it cannot tell whether a receipt is honest, so the mandatory source-material reading remains the reviewer's job.

---

## Dimension Checklists

All checklists reference the Anu Framework v12.4 artifact structure (the v12.2 artifact set plus the v12.4 report-layer, replay-receipt and multi-arm artifacts). Tier 2 series (raw input tables) are exempt from D4, D5, D6, and are scored only on loading script existence.

### D0. v6.0 Artifacts (unweighted gate check)

The following v6.0 artifacts are checked as a gate condition. Absence does not reduce the weighted score but is reported prominently:

- [ ] **Validation phase completeness**: `VALIDATION_REPORT.json` exists with V01-V08 results; no FAIL status on critical checks (V01 reference values, V04 completeness, V08 hash integrity)
- [ ] **Decision log presence**: `DECISION_LOG.md` exists with <decision-ref> format entries for any non-trivial methodological decisions
- [ ] **Assumptions documentation**: `ASSUMPTIONS.md` exists with ASM-D (data), ASM-M (methodological), ASM-R (replication) categories documented
- [ ] **Provenance index quality**: `provenance_index.json` exists with `by_source`, `by_api`, and `by_series` sections; all series in scope have lineage chains
- [ ] **Manual adjustment manifest**: If M## scripts exist, `ADJUSTMENT_MANIFEST.json` documents all adjustments with justifications and decision references

### D1. KB Completeness (6%)

- [ ] KB synthesis file exists for the chapter (`Inputs/KB/ch##_topic.md`)
- [ ] Theoretical framework section present with key equations
- [ ] Data sources and methods documented with appendix references
- [ ] Key quotes from the book extracted and cited
- [ ] Adjustments and methodology notes captured
- [ ] `appendix_methodology_summary.json` updated with chapter entry

**Scoring**: `(Checklist items passed / 6) × 100`

### D2. Absorption Quality (5%)

- [ ] Absorbed database exists (`Technical/absorbed/chapter_##_absorbed.csv`)
- [ ] Long-format with columns: `series_id`, `subseries_id`, `year`, `value`, `source_file`
- [ ] All Tier 1 series in the chapter are represented
- [ ] Row count is reasonable (no empty series, no duplicate rows)
- [ ] Absorption report exists (`Technical/absorbed/chapter_##_absorbed_REPORT.md`)

**Scoring**: `(Checklist items passed / 5) × 100`

### D3. Research Coverage (8%)

For each Tier 1 series in the chapter:

- [ ] `Technical/research/S###_research.json` exists
- [ ] At least one `methodology_description` entry present
- [ ] All original data sources have `source_citation` entries
- [ ] All figures referencing this series have `figure_context` entries
- [ ] `methodology_summary` accurately describes the construction
- [ ] `citations` array has full bibliographic info for every source
- [ ] `cross_references` lists related series

**Scoring**: `(Series with complete research / Total Tier 1 series) × 100`

### D4. Decomposition Coverage (9%)

For each Tier 1 series in the chapter:

- [ ] `Technical/docs/series/S###_DECOMPOSITION.md` exists
- [ ] Quick Reference table complete (series ID, chapter, figures, sources, year range)
- [ ] Sub-component table lists all subseries with source, period, units
- [ ] Construction steps are specific and ordered
- [ ] Construction diagram (Mermaid flowchart) present
- [ ] Source methodology section documents formulas and adjustments

**Scoring**: `(Series with complete decomposition / Total Tier 1 series) × 100`

### D5. DPR Completeness (10%)

For each Tier 1 series in the chapter:

- [ ] `Technical/docs/series/S###_DPR.md` exists
- [ ] Quick Reference table complete
- [ ] Subsources table with source, period, units
- [ ] Year-Source Matrix present
- [ ] Core formula documented
- [ ] Data sources listed (primary and adjustments)
- [ ] Validation notes from pipeline run
- [ ] Related series cross-referenced

**Scoring**: `(Series with complete DPR / Total Tier 1 series) × 100`

### D6. EPR Completeness (8%)

For each Tier 1 series with extension potential:

- [ ] `Technical/docs/series/S###_EPR.md` exists
- [ ] Extension methodology documented (API sources, splice approach)
- [ ] Data sources for extension identified with URLs/endpoints
- [ ] Validation notes (splice quality, correlation checks)
- [ ] If no extension possible, documented as `"extension": null` in registry with reason

**Scoring**: `(Series with EPR / Series needing EPR) × 100`. Series with no extension get full marks.

### D7. Chopped Validation (9%)

For each Tier 1 series in the chapter:

- [ ] `data/final-data/chopped/S###_chopped.csv` exists
- [ ] Row 1 contains metadata strings (auto-generated from registry)
- [ ] Row 2 contains column IDs using dash notation (`S###-A`, not `S###A`)
- [ ] Year column is first column
- [ ] All data cells are numeric or empty
- [ ] No duplicate column IDs
- [ ] `SUBSERIES_METADATA.json` exists and every column ID in this Chopped CSV has a matching entry (V10)

**Scoring**: `(Series with valid Chopped CSV / Total Tier 1 series) × 100`

### D8. Replicator Scripts (12%)

For each series in the chapter (both Tier 1 and Tier 2):

- [ ] Loading script exists (`scripts/loading/L##_load_*.py`)
- [ ] Loading script runs without error and produces `S###_parsed.csv`

For each Tier 1 series:

- [ ] Processing script exists (`scripts/processing/P##_process_*.py`)
- [ ] Processing script runs without error
- [ ] Processing script produces `S###_final.csv`, `S###_chopped.csv`, `S###_extenbook.xlsx`
- [ ] Processing script returns `data_dict` with subseries mapped to pandas Series
- [ ] Cross-chapter dependencies documented in docstring (if any)

**Scoring**: `(Scripts passing / Scripts required) × 100`

### D9. Extenbook Quality (6%)

For each Tier 1 series in the chapter:

- [ ] `data/final-data/extenbooks/S###_extenbook.xlsx` exists
- [ ] Contains 4 sheets: Data, Provenance, Research, Construction
- [ ] Year column formatted as integers (not decimals)
- [ ] Column headers use reindex notation where applicable (`S###-B [R:1958]`)
- [ ] All subseries present as columns in Data sheet

**Scoring**: `(Series with valid Extenbook / Total Tier 1 series) × 100`

### D10. Viz Integration & Quality (8%)

**D10a. Data Artifacts (35% of D10)**

- [ ] Figure CSVs exist in `data/final-data/figures/` for all chapter figures
- [ ] Chapter CSV exists in `data/final-data/shiny/chapter_NN.csv` (if viz export run)
- [ ] `series_catalog.json` includes entries for all chapter series
- [ ] Column names use `viz_column` aliases from registry
- [ ] Per-figure CSVs contain correct columns and year ranges
- [ ] `SUBSERIES_METADATA.json` exists in `data/final-data/shiny/` with entries for all chopped columns
- [ ] `construction_text` is non-empty for all Tier 1 series in `SUBSERIES_METADATA.json`
- [ ] All subsource entries have non-null `period_start`, `period_end`, `source_name`, and `role`

**D10b. Application Quality Checklist (55% of D10)**

- [ ] **Q1: All charts render** — No "Error building chart" messages for any series in the chapter
- [ ] **Q2: No R console errors** — No `$operator is invalid for atomic vectors` or `missing value where TRUE/FALSE needed` in server logs
- [ ] **Q3: Methodology panels populate** — Figure number, page reference, and construction narrative display correctly
- [ ] **Q4: Author quotes display** — With page numbers, no rendering errors, topic tags visible (if project uses quotes)
- [ ] **Q5: Extension data visible** — Extension subsources appear as separate chart traces (not collapsed into the final series). Every extended series must have subsources with `is_extension: true` in the project's `SUBSERIES_METADATA.json`. Chopped CSVs must contain both `-EXT` (raw) and `-F` (re-indexed) columns for extended series.
- [ ] **Q5b: Component data visible** — For ratio/rate series with `concurrent_series` in the registry, verify: (a) CS columns exist in the chopped CSV, (b) CS entries exist in `SUBSERIES_METADATA.json` with `is_component: true` and valid `component_type` ("numerator" or "denominator"), (c) "Show Components" mode renders in the viz app with dual Y-axis (rate on left, level-data on right). Series that are not ratios/rates (indices, levels, averages, deviations) are exempt.
- [ ] **Q6: Year ranges correct** — Chart X-axis matches actual data extent; no aggressive truncation from metadata year ranges
- [ ] **Q7: Trace labels descriptive** — Legend labels describe what the data is (e.g., "Unemployment Rate (FRED UNRATE)"), not just the source identifier
- [ ] **Q8: Data tables complete** — Data tab shows full dataset; CSV download produces all columns and rows
- [ ] **Q9: Metadata validation passes** — `validate_metadata_completeness.py` reports 0 errors for this chapter's series
- [ ] **Q10: Startup validation** — `validate_app_data()` reports 0 errors related to this chapter's data

**D10c. Chart-Readiness Validation (10% of D10; not a bonus)**

- [ ] Every empirical figure has a data resolution path (column map, chopped CSV, or hdarp_variables match)
- [ ] `hdarp_variables` in HDARP_SERIES_LINKAGE.json match actual `series_name` values in chapter CSVs
- [ ] `figure_column_map.json` entries exist for all figures using extended chapter data (supports flat JSON format)
- [ ] `figure_column_map.json` entries include extension column names (`S###-EXT`, `S###-F`) for extended series figures
- [ ] Year-range filtering does not clip data when metadata range predates available data
- [ ] `isTRUE()`/`!is.na()` guards present on all `if()` conditions using values from JSON metadata

**Scoring (one formula, v5.3)**: `D10 = 0.35 × D10a + 0.55 × D10b + 0.10 × D10c`, where each sub-score = `(applicable items passed / applicable items) × 100`. There is **no bonus term**: D10c is a weighted component, so D10 is at most 100 and an all-pass D10a/D10b with a failing D10c scores 90, not 100. Record which items were not applicable and why. D10 then enters the Integration Score at its 8% weight like any other dimension. Every certificate states the three sub-scores it used.

### D11. Test Coverage (7%)

- [ ] Processing scripts include validation checks against `validation.expected_range`
- [ ] Reference values exist in registry for key series (where available)
- [ ] Pipeline run log shows 0 failures for chapter series
- [ ] Overlap correlations documented for extended series (where applicable)
- [ ] Edge cases handled (missing years, NaN values)

**Scoring**: `(Validation checks passing / Total checks) × 100`

### D12. Documentation (12%)

When `ANU_LEDGER.json` exists, use its `coverage` percentages directly. Otherwise:

- [ ] All Tier 1 series have research JSON, decomposition, DPR
- [ ] All extended series have EPR
- [ ] All figures have FPR (`Technical/docs/figures/Fig#.#_FPR.md`)
- [ ] `series_registry.json` entries complete for all series
- [ ] `PIPELINE_STATE.json` updated with current stage status
- [ ] `PROGRESS_LOG.md` has session entries for the chapter work
- [ ] `.claude/instructions.md` Current Status section reflects chapter completion

**Scoring**: Average of Ledger coverage percentages, or `(Docs present / Docs required) × 100`

---

## Review Process

### Step 1: Gather Information

1. Read `series_registry.json` to identify all series and figures for the chapter
2. Classify series into Tier 1 (composite) and Tier 2 (input tables) based on `tier` field or presence of processing scripts
3. Read `ANU_LEDGER.json` for artifact coverage data
4. Read `PIPELINE_STATE.json` for stage completion status
5. Identify which series have extensions vs no extension

### Step 2: Run Dimension Checks

For each of the 12 dimensions:
1. Execute checklist items against the filesystem
2. Record pass/fail for each item
3. Calculate dimension score as a percentage
4. Note specific gaps with file paths

### Step 3: Calculate Overall Score

1. Apply v2.0 dimension weights (D1: 6%, D2: 5%, ... D12: 12%)
2. Sum weighted scores
3. Determine certification level (EXEMPLARY/COMPLETE/ADEQUATE/INCOMPLETE)

### Step 4: Generate Report

1. Populate REVIEW_REPORT template with dimension scores
2. List all gaps in GAP_ANALYSIS sorted by priority
3. Generate action items: HIGH (missing scripts/data), MEDIUM (missing docs), LOW (polish)
4. Compare to previous review score if available in PIPELINE_STATE

---

## Output Templates

### Review Report

See `templates/REVIEW_REPORT_TEMPLATE.md`

### Checklist

See `templates/CHECKLIST_TEMPLATE.md`

### Gap Analysis

See `templates/GAP_ANALYSIS_TEMPLATE.md`

---

## File Locations (Example: the reference project Project)

> **Note**: The paths below are from the reference project project. Other projects will have the same structure under their own `Technical/` directory.

| Content | Location |
|---------|----------|
| DPR/EPR files | `Technical/docs/series/S###_DPR.md`, `S###_EPR.md` |
| Research JSONs | `Technical/research/S###_research.json` |
| Decompositions | `Technical/docs/series/S###_DECOMPOSITION.md` |
| Series registry | `Technical/series_registry.json` |
| Anu Ledger | `Technical/ANU_LEDGER.json` |
| Pipeline state | `Technical/PIPELINE_STATE.json` |
| Replicator scripts | `Technical/ANU_REPLICATOR/scripts/loading/`, `scripts/processing/` |
| Chapter CSVs | `Technical/ANU_REPLICATOR/data/final-data/shiny/chapter_NN.csv` |
| Figure CSVs | `Technical/ANU_REPLICATOR/data/final-data/figures/FigN.M.csv` |
| Extenbooks | `Technical/ANU_REPLICATOR/data/final-data/extenbooks/` |

---

## Example Review Output

```
=============================================================
                 ANU REVIEW REPORT: Chapter 7
=============================================================

Quick Reference:
  Chapter:           7
  Title:             The Theory of Real Competition
  Tier 1 Series:     S034-S038 (5 composites)
  Tier 2 Series:     S215-S217 (3 input tables)
  Figures:           8 (3 Salter + 5 time-series)
  Integration Score: 92%
  Status:            COMPLETE

Dimension Scores:
  D1  KB Completeness:       100%  ch07_real_competition.md
  D2  Absorption Quality:    100%  chapter_07_absorbed.csv (180 rows)
  D3  Research Coverage:     100%  5/5 research JSONs
  D4  Decomposition Coverage:100%  5/5 decompositions
  D5  DPR Completeness:      100%  5/5 DPRs
  D6  EPR Completeness:      N/A   No extensions (NAICS revisions)
  D7  Chopped Validation:    100%  5/5 valid Chopped CSVs
  D8  Replicator Scripts:    100%  L19-L21, P13-P17
  D9  Extenbook Quality:     100%  5/5 Extenbooks
  D10 Viz Integration:        60%  Figure CSVs present, Dash not integrated
  D11 Test Coverage:          80%  Validation ranges checked, no reference values
  D12 Documentation:          93%  Per ANU_LEDGER.json coverage

Gaps Identified:
  1. Viz app not yet rendering Ch7 figures (D10)
  2. No reference values for validation (D11)
  3. FPR for Fig7.10-7.12 could include Salter methodology detail

Action Items:
  [MED]  Integrate Ch7 data into ANU_VIZ Dash app
  [LOW]  Add reference values if Author published specific figures
  [LOW]  Enhance Salter FPRs with cross-sectional methodology

=============================================================
```

---

## Acceptance Gates

| Gate | Condition |
|------|-----------|
| Review requested | At least one pipeline stage complete for the target chapter |
| COMPLETE certification | Integration Score >= 85% AND D13 PASS (no synthetic data) AND a source-reading receipt AND every D1–D12 dimension evidenced (v5.3: otherwise UNVERIFIED) |
| External distribution | D14 >= 90 (outward-facing intelligibility) |
| EXEMPLARY certification | Integration Score >= 95% AND D13 PASS AND D14 >= 90 AND a source-reading receipt AND every D1–D12 dimension evidenced |
| Report / brief delivery (v12.4) | Cold read verdict PASS by a reader who authored nothing, ≥ 3 source checks to originals, planted discrepancy detected, and the last report gate's artifact identity matching the pages read |

---

## Documentation Cascade Writes

| File | When written |
|------|-------------|
| `REVIEW_REPORT_ch##.md` | After every review run |
| `GAP_ANALYSIS_ch##.md` | After every review run (gaps sorted by priority) |
| `PIPELINE_STATE.json` | Updated with review score and certification level |
| `ANU_LEDGER.json` | Regenerated if review discovers missing artifacts |

---

## Integration with Anu Framework

| Upstream Skill | Reviewed Dimension |
|----------------|-------------------|
| **Anu Research** | D3 Research Coverage |
| **Anu Ingestion** | D1, D2, D4, D5 |
| **Anu Extension** | D6 |
| **Anu Chopped** | D7 |
| **Anu Replicator** | D8 |
| **Anu Extenbook** | D9 |
| **Anu Visualize** | D10 |
| **Anu Build** | Pipeline stage tracking |
| **Anu Ledger** | D12 coverage data |
| **Anu Docs** | Per-series doc quality (D12 sub-component) |

---

## Anti-Patterns

- **DO NOT** score any dimension without reading the original source material from the Knowledge Base first
- **DO NOT** rely solely on automated validation (V01) — manual cross-checks against published figures are required
- **DO NOT** certify as COMPLETE (>=85%) if D13 fails (any synthetic data present)
- **DO NOT** approve external distribution if D14 < 90 (internal jargon leaking)
- **DO NOT** skip the gate checks (D0 v6.0 artifacts) — they are reported even when they don't affect the weighted score
- **DO NOT** manually edit Ledger coverage percentages — regenerate the Ledger instead
- **DO NOT** conflate D13/D14 gate scores with the weighted Integration Score — they are reported separately
- **DO NOT** let the author of a report perform its cold read, or read the source instead of the rendered pages. That is a self-check, and it must be recorded as one
- **DO NOT** re-read after a FIX-FIRST round before the render and report gate have been re-run. The reader would verify a stale artifact
- **DO NOT** treat a salvaged extract's anchor-year agreement as proof of alignment. Run the offset-paste detector

---

## Data Repository Integration

D13 Data Authenticity gate verifies every cited the data repository source has a valid `Inputs/data-repository/[SOURCE]/PROVENANCE.md` AND that file SHA-256s match the canonical (run `/data-repository-validate`). D13 failure blocks publication.

## Version History

- **v5.4** (2026-10-16) — Model roles are portable across providers. The independent cold-reader role accepts Sol in Codex or Opus in Claude; cheaper worker choice depends on task/context, and the orchestrator stays as selected in chat. All non-authorship, rendered-page, source, hash, planted-test and repair/reread gates remain. No historical receipt is relabelled or retroactively certified. Framework v12.4 unchanged. See the agent role policy.

- **v1.0** (January 2026) — Initial release (9 dimensions)
- **v1.1** (February 2026) — Added API Configuration dimension
- **v2.0** (March 2026) — 12 dimensions; added Research Coverage, Decomposition Coverage, Replicator Scripts; reweighted all dimensions
- **v3.0** (March 2026) — Full checklist rewrite: replaced 9 legacy R Shiny dimensions with 12 Anu Framework v6.0 dimensions; tier-aware scoring; updated review process to registry-driven workflow
- **v3.1** (March 2026) — Added D7-V10 (SUBSERIES_METADATA.json column coverage); added D10 checks for SUBSERIES_METADATA.json existence, construction_text completeness, and subsource field quality
- **v3.2** (March 2026) — Expanded D10 into D10a (Data Artifacts) and D10b (Application Quality Checklist) with 10-point viz quality assessment
- **v3.3** (March 2026) — Added D10c (Chart-Readiness Validation) with checks for data resolution paths, hdarp_variables matching, figure_column_map coverage, year-range safety, and NA guard requirements
- **v3.4** (March 2026) — Updated Q5 with extension column verification; added D10c check for extension columns in figure_column_map.json; documented flat JSON support
- **v3.5** (March 2026) — Generalized: labeled the reference project file locations as example; fixed Plotly Dash references to R Shiny + Plotly
- **v3.6** (March 2026) — Added Q5b (Component data visible) for ratio/rate series with Concurrent Series (CS) architecture
- **v3.7** (March 2026) — Minor refinements
- **v4.0** (April 2026) — Added D0 v6.0 gate check: validation phase completeness (V01-V08), decision log presence, assumptions documentation, provenance index quality, manual adjustment manifest verification
- **v4.1** (May 2026) — Formalized D14 Outward-Facing Intelligibility as a gate. Clarified D1–D12 are weighted dimensions and D13/D14 are gates scored separately. Refreshed cross-references to Anu Framework v10.0.
- **v5.0** (May 2026) — Rewritten to v12.0 common template. Added stage position, cascade writes, acceptance gates, anti-patterns sections. Updated `part-of` to Anu Framework v12.0.
- **v5.1** (July 2026) — Certification-language rule (from an internal framework review): D13 and D14 now require project-level assurance headlines to **partition series by `validation_class`** (book_verified / pipeline_consistent / theoretical / extension_only / study_replication) rather than emit a blanket "N PASS / N validated". Added D13 validation-class-honesty checklist item (no theoretical/extension-only series parked under `book_period_validated`) and the matching D14 external-surface item. Pairs with anu-ingestion v5.3's new statuses. Spec-layer release (Anu Framework v12.2 unchanged).
- **v5.2** (2026-09-23, Anu Framework v12.4) — New **Cold-Read Stage**: an independent reader who authored nothing reads the rendered PNG pages of a report or brief and checks at least 3 claims against originals. It returns PASS or FIX-FIRST; fixes are applied and the render and gate re-run before any re-read, and a planted-discrepancy awareness test is mandatory. Adds the generic standing brief `templates/COLD_READER_BRIEF.md`, the **Offset-Paste Detector** review check (trailing-NaN shift test + base-year test for salvaged or author extracts), a delivery acceptance gate, and anti-patterns.
- **v5.3** (2026-10-09, repair and re-audit amendment) — **(1) D10 has ONE formula**: `D10 = 0.35·D10a + 0.55·D10b + 0.10·D10c`, no bonus. This is **formula A**, chosen because every certificate issued in an earlier rebuild programme used it (formula B was shown only as a sensitivity). *Superseded wording, retained for the record:* v5.2 headed the sub-scores "D10a (40% of D10)", "D10b (60% of D10)" and "D10c (bonus, adds up to 10% to D10)" while the displayed formula said 35/55/10; the headings were wrong and are withdrawn (formula B = 0.40·D10a + 0.60·D10b plus a bonus of up to 10 points, which can change a band: with D10a = D10b = 100 and D10c = 0 it gave 100 against formula A's 90). Historical scores computed under B are not rewritten. **(2) Runner brought to the contract**: `run_review.py` now scores D1–D12 with the SKILL weights, applies D13/D14 as gates, reports D0, requires a source-reading receipt for any COMPLETE/EXEMPLARY, and returns the new non-band level UNVERIFIED when evidence is missing; the eight legacy presence checks are demoted to weight-0 diagnostics (before the repair they scored 100% / EXEMPLARY on invalid fixtures with no gate). `generate_report.py` no longer describes an ungated result as a reference implementation. **(3) EPR parsing**: `validate_epr.py` reads one exact status enum from a labelled field (NOT CERTIFIED can no longer parse as CERTIFIED), rejects missing or conflicting status, and flags faithfulness < 50% separately from completeness. Not changed: `validate_dpr.py` remains a section-token validator; the cold-read brief wording, a D3-style material-defect veto and a per-claim method matrix are outside this repair and remain open amendment proposals. Anu Framework v12.4 stamp unchanged.

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.
- [`SERIES_REGISTRY_SCHEMA.md`](../../docs/SERIES_REGISTRY_SCHEMA.md) — the formal `series_registry.json` schema.
- [`DATA_PROVENANCE_STANDARDS.md`](../../docs/DATA_PROVENANCE_STANDARDS.md) — DPR / EPR / FPR / VPR record specs.

---

*Part of the Anu Framework v12.4 — Integration Quality Audit Framework*
