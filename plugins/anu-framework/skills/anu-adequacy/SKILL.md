---
name: anu-adequacy
description: "Post-research readiness gate that validates whether data sources, series definitions, and construction logic are sufficient to proceed to ingestion. Produces an ADEQUACY_REPORT.json with six-layer scoring. Stage 2 of the Anu Framework pipeline; writes STEP_LOG, NARRATIVE, and LEDGER patches on every action."
metadata:
  version: "2.1"
  when-to-use: "User wants to check if a chapter is ready for pipeline processing, or validate Knowledge Base sufficiency after research."
  search-hints: "adequacy readiness gate validate knowledge base sufficient ready post-research layer score"
  argument-hint: "[action] [chapter]"
  requires: anu-research
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Bash, Glob, Grep, Edit
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Gate precedence: L6 BLOCKED vetoes the weighted score; any scored layer below 60 blocks, any below 70 caps at INSUFFICIENT. Stage 3 requires overall >=80 and no blocking layer/veto. Page completeness 94.6% fails the >=95% check; footnotes 88.9% fail >=90%. L6 must be explicitly recorded, never silently inferred from five layer scores.

# Anu Adequacy v2.1

**Stage 2 — ADEQUACY GATE**

A post-research readiness check that validates whether the Knowledge Base, series definitions, data sources, construction logic, and validation data are sufficient to construct all series in a chapter with full traceability. Produces an `ADEQUACY_REPORT.json` artifact that gates entry to Stage 3 (Ingestion). Without this check, agents discover missing information mid-pipeline, producing artifacts with gaps that compound through downstream stages.

## Stage Position

Stage 2 — ADEQUACY GATE

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| KB chapter/appendix files | `Inputs/KB/` | Yes |
| Research JSONs for chapter series | `Technical/research/S###_research.json` | Yes |
| Chapter investigation or series list | Project-specific scoping document | Yes |
| Project directory structure | `Inputs/`, `Technical/` | Yes |
| series_registry.json (if exists) | `Technical/series_registry.json` | Optional |
| Chopped tables/data | `Technical/Knowledge_Base/tables/` or project data dirs | Optional |
| External validation datasets | `Inputs/ExternalSources/` | Optional |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Adequacy report | `Technical/docs/chapters/CH{N}_ADEQUACY_REPORT.json` | JSON |
| Pipeline state update | `PIPELINE_STATE.json` → `stage_2_adequacy` | JSON patch |

### Adequacy Report Schema

```json
{
  "project": "[PROJECT_ID]",
  "chapter": 5,
  "assessment_date": "2026-03-22",
  "assessor": "agent",
  "version": "1.0",
  "overall_adequacy": "BLOCKED",
  "overall_score": 92.45,
  "layers": {
    "L1_source_text": {
      "score": 95,
      "status": "PASS",
      "checks": {
        "chapter_pages": {
          "expected": 56,
          "found": 53,
          "pct": 94.6,
          "status": "FAIL",
          "detail": "Pages 95-150; missing page_097, page_098, page_142"
        },
        "appendix_pages": { "expected": 12, "found": 12, "pct": 100.0, "status": "PASS" },
        "tables_extracted": { "expected": 5, "found": 5, "pct": 100.0, "status": "PASS", "detail": "page_310_table_E2.csv is primary" },
        "equations_extracted": { "expected": 4, "found": 4, "pct": 100.0, "status": "PASS" },
        "footnotes_captured": { "expected": 18, "found": 16, "pct": 88.9, "status": "FAIL" }
      },
      "gaps": ["page_097 and page_098 not in KB"]
    },
    "L2_series_definition": { "score": 100, "status": "PASS", "checks": {}, "gaps": [] },
    "L3_data_availability": { "score": 85, "status": "PASS", "checks": {}, "gaps": ["BEA SIC-era tables pre-1997 not available via API"] },
    "L4_construction_logic": { "score": 95, "status": "PASS", "checks": {}, "gaps": [] },
    "L5_validation_data": { "score": 88, "status": "PASS", "checks": {}, "gaps": ["No external validation for intermediate accounts T507-T510"] },
    "L6_data_authenticity": { "status": "BLOCKED", "checks": {}, "gaps": ["Illustrative report: authenticity readiness not yet assessed"] }
  },
  "blocking_gaps": ["L6 authenticity readiness not yet assessed"],
  "non_blocking_gaps": [
    "BEA SIC-era API gap affects extension only",
    "T507-T510 lack external validation (book-period intermediates)"
  ],
  "recommendation": "CANNOT PROCEED - assess L6 and remediate failed completeness checks",
  "remediation_checklist": []
}
```

### Overall Score Calculation

```
overall_score = (L1 * 0.25) + (L2 * 0.20) + (L3 * 0.25) + (L4 * 0.15) + (L5 * 0.15)
```

Weights reflect pipeline impact: source text and data availability are most critical.

### Adequacy Thresholds

| Rating | Score | Pipeline Gate |
|--------|-------|---------------|
| EXEMPLARY | >=95 | PROCEED |
| ADEQUATE | 80-94 | PROCEED (gaps documented) |
| INSUFFICIENT | 60-79 | REMEDIATE FIRST |
| BLOCKED | <60 | CANNOT PROCEED |

**Gate rule**: Any layer scoring below 60 makes the overall rating BLOCKED regardless of the weighted average. Any layer scoring below 70 caps the overall rating at INSUFFICIENT.

### Six Adequacy Layers

#### Layer 1: Source Text Completeness

**Question**: Do we have all book pages, appendix pages, and methodology text needed to understand every series?

| Check | Method | Pass Criteria |
|-------|--------|---------------|
| Chapter narrative pages | Glob KB for page files covering the chapter's page range | >=95% of chapter page range has KB entries |
| Appendix/methodology pages | Glob KB for appendix pages referenced by the chapter | All referenced appendix pages present |
| Tables extracted | Cross-check expected data tables against KB tables/ directory | All referenced tables have CSV or structured extraction |
| Equations extracted | Cross-check key formulas against KB equations/ directory | All key equations have TEX/TXT extraction |
| Footnotes/endnotes | Verify methodology footnotes are findable in KB text | >=90% of cited footnotes locatable |

**How to assess**: Determine the chapter's page range from the book's table of contents or chapter investigation document. Glob `Technical/Knowledge_Base/text/` for `page_NNN_*.md` files. Count coverage. Check `Technical/Knowledge_Base/tables/` and `Technical/Knowledge_Base/equations/` for referenced items.

**Layer score**: Weighted average of check pass rates (pages 40%, tables 25%, equations 15%, appendix 10%, footnotes 10%).

#### Layer 2: Series Definition Completeness

**Question**: Is every series fully defined with subseries, construction steps, and dependencies?

| Check | Method | Pass Criteria |
|-------|--------|---------------|
| Series inventory complete | Count registry entries vs. expected from chapter investigation | 100% of expected series registered |
| Subseries defined | Each registry entry has non-empty `subseries` array | No empty subseries |
| Construction documented | Each series has construction steps or decomposition reference | All have construction logic |
| Dependencies explicit | Cross-references and upstream dependencies listed | No orphan references |
| ID convention consistent | All IDs follow the canonical prefix scheme | No conflicts or gaps |

**How to assess**: Read `series_registry.json` (if it exists) or the chapter investigation document. Count expected vs. registered series. Verify each has subseries definitions and construction metadata. If the project has not yet created `series_registry.json`, score based on whether the chapter investigation or scoping document defines all expected series.

**Layer score**: Binary checks — each either passes (100%) or fails (0%). Average across all checks.

#### Layer 3: Data Source Availability

**Question**: Can we actually obtain the raw data needed to construct each series?

| Check | Method | Pass Criteria |
|-------|--------|---------------|
| Book-period data present | Check absorbed CSV or Inputs/ for original digitized data | All book-period values accessible |
| API endpoints identified | For each extendable series, BEA/FRED/BLS table IDs documented | All extension sources identified |
| API data fetchable | Test API calls or verify cached data in Inputs/ | >=90% of API sources return data |
| External benchmarks located | Check Inputs/ExternalSources/ for validation datasets | Benchmarks for >=80% of key series |
| Structural breaks cataloged | Known methodology changes documented with bridge strategy | All breaks identified |

**How to assess**: Check `Inputs/` for source data files. If a `data_coverage_matrix.csv` exists, read it. For API sources, check if table IDs are documented in research JSONs or registry entries. Check `Inputs/ExternalSources/` for benchmark datasets.

**Layer score**: Weighted (book-period 30%, API identified 25%, API fetchable 20%, benchmarks 15%, breaks 10%).

#### Layer 4: Construction Logic Verifiability

**Question**: Can we trace every output value back to its inputs through documented transformations?

| Check | Method | Pass Criteria |
|-------|--------|---------------|
| Decompositions exist | Glob for S###_DECOMPOSITION.md or T###_DECOMPOSITION.md | 100% of series have decompositions |
| Flow diagrams present | Check each decomposition has a Mermaid diagram | All have flow diagrams |
| Input chain complete | Verify terminal nodes in diagrams map to Layer 3 sources | No dangling inputs |
| Formulas documented | Key calculations present | All derived series have explicit formulas |

**How to assess**: Glob `Technical/docs/series/` for decomposition files. Read each and verify Mermaid blocks exist. Cross-check terminal nodes against data sources identified in Layer 3. If decompositions don't exist yet (pre-Ingestion), assess from the chapter investigation and KB methodology descriptions — the question is: "Could an agent write the decomposition from available information?"

**Layer score**: Weighted (decompositions 40%, diagrams 20%, chain complete 25%, formulas 15%).

#### Layer 5: Validation Data Sufficiency

**Question**: How will we know if our replication is correct?

| Check | Method | Pass Criteria |
|-------|--------|---------------|
| Figures mapped to series | Each figure in scope has associated series IDs | All figures mapped |
| Published values accessible | Author's original data in KB or absorbed CSV | Book-period benchmarks available as **independent** anchors (printed or author-workbook cells, two-reader reconciled, 0 unexplained disagreements); pipeline-produced anchors score 0 |
| External validation sources | Independent estimates identified | >=1 external source per key series |
| Tolerance thresholds defined | Acceptable deviation documented | Thresholds set for key series |
| Cross-chapter constraints | Inter-series rules documented | Consistency rules defined |

**How to assess**: Check `FIGURE_SERIES_CATALOG.json` for figure-to-series mappings. Check absorbed CSVs for benchmark data. Check `Inputs/ExternalSources/` for independent validation datasets. Review chapter investigation for tolerance discussions.

**Layer score**: Weighted (figures 20%, published values 30%, external sources 25%, tolerances 15%, constraints 10%).

**Anchor independence and two-reader reconciliation (v12.4).** The "published values accessible" check scores only **independent** anchors:

| Anchor class | What it is | Scores |
|---|---|---|
| `printed_independent` | Cells read from the printed page image or text layer, keyed by table, row and column label | Full, once two-reader reconciled |
| `author_workbook` | Author-supplied workbook cells keyed `workbook!sheet!column!year` by header name (anu-research Workbook Anchors) | Full, once two-reader reconciled |
| `tautological` | `reference_values` copied from or produced by the pipeline being validated (e.g. a single year read back from the project's own output) | **0**. It validates the pipeline against itself; its V-check PASS is uninformative |
| `none_registered` | No independent anchor exists | 0, recorded honestly, never back-filled |

**Two-reader reconciliation criterion.** For printed and author cells, two independent reads are made by different readers (agent or human), each blind to the other and to the pipeline values. The two readings are reconciled cell by cell. The criterion is **0 unexplained disagreements**. Every disagreement is either resolved against the page image and recorded with its resolution, or the cell is excluded from the anchor set and listed. Report it as a count: `anchors_reconciled=<agreeing + resolved>/<cells>, unexplained=0`. An anchor set with unexplained disagreements scores as if absent. One read, or two reads by the same reader, is not reconciled. When a brief's stated anchor values disagree with the file it cites, the file wins and the discrepancy is recorded.

Record in the adequacy report, under `L5_validation_data.checks.anchor_independence`: `{"cells": n, "reconciled": n, "unexplained": 0, "tautological_series": [...], "none_registered_series": [...]}`.

#### Layer 6: Data Authenticity Readiness

**Question**: Will the planned data construction use only real data, or are synthetic placeholders planned?

| Check | Method | Pass Criteria |
|-------|--------|---------------|
| No synthetic series planned | Review series_registry.json status fields | No series has `"status": "synthetic"` |
| HDARP tables extracted | Verify all annual data tables in KB are parsed to CSV | 100% of available annual tables extracted |
| Data gaps documented | Review GAP_REGISTER for data availability | Each gap has an acquisition plan (API, digitize, request) |

**If any series would require synthetic data**: BLOCKED. The agent must acquire real data before proceeding.

**How to assess**: Grep series_registry.json for `synthetic` or `estimated_from_benchmarks`. Grep P## scripts for `np.random`. Check that every gap in the GAP_REGISTER has a resolution plan that doesn't involve fabrication.

**Layer score**: Binary — PASS (no synthetic planned) or BLOCKED (synthetic required).

### Remediation Guidance

When gaps are found, the adequacy report includes a `remediation_checklist`:

| Gap Type | Remediation |
|----------|-------------|
| Missing KB pages | Run HDARP extraction or manual transcription for missing page range |
| Missing tables | Extract tables from book PDF using HDARP table extraction |
| Missing equations | Manually transcribe equations from book into TEX format |
| Undefined series | Create chapter investigation document defining all series |
| Missing API source IDs | Research BEA/FRED/BLS table catalogs for equivalent modern tables |
| No benchmark data | Search literature for independent estimates; check ExternalSources/ |
| Structural break undocumented | Research methodology changes; document bridge strategy |
| Missing decomposition source info | Mine KB more thoroughly; may need additional page extractions |

## Commands

| Command | Description |
|---------|-------------|
| `/anu-adequacy check [chapter]` | Run full six-layer adequacy assessment for a chapter |
| `/anu-adequacy layer [N] [chapter]` | Run a single layer check (1-6) |
| `/anu-adequacy remediate [chapter]` | Generate remediation checklist from existing report |
| `/anu-adequacy status [chapter]` | Show current adequacy status and score |

## Acceptance Gates

| Gate | Criteria | Effect |
|------|----------|--------|
| EXEMPLARY | `overall_score` >= 95, all layers PASS | PROCEED — no gaps |
| ADEQUATE | `overall_score` 80-94, all layers >= 70 and no L6 veto | PROCEED — gaps documented in `non_blocking_gaps` |
| INSUFFICIENT | `overall_score` 60-79, or any layer < 70 | REMEDIATE FIRST — `remediation_checklist` populated |
| BLOCKED | `overall_score` < 60, or any layer < 60 | CANNOT PROCEED — blocking gaps must be resolved |

The adequacy report gates entry to Stage 3 (Ingestion):
- ADEQUATE or EXEMPLARY → proceed to ingestion
- INSUFFICIENT → REMEDIATE FIRST; do not advance to ingestion
- BLOCKED → refuse to start ingestion

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every action (check, layer, remediate) | `{action, chapter, timestamp, overall_score, rating, layer_scores}` |
| `NARRATIVE.md` | Every action | Human-readable summary of assessment results, gaps found, and remediation needed |
| `ANU_LEDGER.json` | Stage 2 completion for a chapter | Patch: `adequacy_coverage` updated; chapter marked as assessed |
| `PIPELINE_STATE.json` | Assessment completion | `stage_2_adequacy` block updated with score, rating, artifact path |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Research** (Stage 1) | Upstream — research must exist before adequacy check | `S###_research.json` → adequacy assessment inputs |
| **Anu Ingestion** (Stage 3) | Downstream — gated by adequacy rating | `ADEQUACY_REPORT.json` → ingestion prerequisite check |
| **Anu Review** | Scorer — D0 unweighted gate check | `ADEQUACY_REPORT.json` → D0 reports score (does not affect 12-dimension weighted score) |
| **Anu Build** | Orchestrator — Adequacy is Stage 2 | Stage gate checked; `PIPELINE_STATE.json` updated |
| **Anu Research** (adequacy_refs) | Cross-check — review verifies research used adequacy-identified sources | `ADEQUACY_REPORT.json` layers → research `adequacy_refs` field |

### Pipeline Context

- **Pipeline Stage**: 2 (ADEQUACY GATE)
- **Upstream**: Stage 1 Research
- **Downstream**: Stage 3 Ingestion (gated), all subsequent stages
- **Key Handoff**: `ADEQUACY_REPORT.json` consumed by Ingestion (prerequisite gate), Review (D0), Pipeline (`stage_2_adequacy`)

### Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

## Data Repository Integration

Adequacy scoring (ADEQUACY_REPORT.json six-layer model) treats **data source availability in the data repository** as a positive signal. For each cited source:

- **+1 if `source_type: data_repository` and `repository_source_id` resolves in `<data-repository>/`**
- **+0 if the source exists but is "configured-no-data" or "configured-only" per `<data-repository>/`** (the data repository knows about it but hasn't ingested)
- **-1 if the source is cited but does not exist in the data repository and is not in `<data-repository>/`** (no plan to acquire)

This encourages projects to either consume from the data repository or propose new the data repository sources, rather than scraping APIs project-locally.

Canonical reference: `docs/DATA_REPOSITORY_INTEGRATION_SPECIFICATION.md`.

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Proceed to ingestion with a BLOCKED rating | Agents will discover missing information mid-pipeline; gaps compound downstream |
| 2 | Skip individual layers to inflate the overall score | Gate rule catches this: any layer < 60 forces BLOCKED regardless of average |
| 3 | Accept synthetic data plans in Layer 6 | Series with `"status": "synthetic"` must be resolved before proceeding |
| 4 | Assess adequacy without research JSONs | Stage 2 requires Stage 1 output; adequacy without research is incomplete |
| 5 | Leave `remediation_checklist` empty when score is INSUFFICIENT | Agents need actionable remediation steps to fix gaps |
| 6 | Ignore Layer 6 (Data Authenticity) because other layers pass | A single BLOCKED layer overrides the entire assessment |
| 7 | Treat INSUFFICIENT as ADEQUATE because the score is "close" | The threshold is 80; below it, remediation is required regardless of proximity |
| 8 | Run adequacy on a chapter with no KB material at all | The check requires some KB to assess; with zero KB, the answer is trivially BLOCKED |
| 9 | Count pipeline-produced `reference_values` as validation data | Tautological anchors: every V-check passes and proves nothing. They score 0 at L5 |
| 10 | Accept a single read of printed or author cells as an anchor set | Misreads and swapped columns pass undetected. Require two independent reads with 0 unexplained disagreements |

## Version History

- **v1.0** (March 2026) — Initial release. Five-layer assessment framework. Learned from ST2 and the reference project gap analysis.
- **v1.1** (March 2026) — Added Anu Framework Context section; integrated with full suite awareness
- **v1.2** (April 2026) — Version bump for Anu Framework v11.0 alignment; noted validation phase integration
- **v2.0** (May 2026) — Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 2 — ADEQUACY GATE), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. Renumbered pipeline stage to Stage 2 (post-research, pre-ingestion). All substantive content preserved including six adequacy layers and remediation guidance.
- **v2.1** (2026-09-23, Anu Framework v12.4) — L5 "published values" now scores only independent anchors. Adds anchor classes (`printed_independent`, `author_workbook`, `tautological` = 0, `none_registered` = 0) and the **two-reader anchor reconciliation** criterion: two blind reads, 0 unexplained disagreements, reported as a count under `checks.anchor_independence`. Anti-patterns 9–10. anu-doctor P40/P40b read the same `anchor_class` values.

---

*Part of the Anu Framework v12.4 — Post-Research Readiness Gate*
