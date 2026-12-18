---
name: anu-extension
description: "Framework for maximally faithful data series extension with live API data. Defines methodology, EPR documentation, divergence tracking, and certification. Extension logic is implemented in Anu Replicator P## processing scripts. Integrates with DIVERGENCE_REGISTER.json (always instantiated once any series is extended; empty array is a valid state) so extension-time divergences are visible to anu-review D13. EPRs are authored per-series by the agent. Stage 4 of the Anu Framework pipeline; writes STEP_LOG, NARRATIVE, and LEDGER patches on every action."
metadata:
  version: "4.4"
  when-to-use: "User needs to extend historical data series with modern API data from FRED, BEA, BLS, or other sources; author EPRs; or log an extension-phase divergence to the project register."
  search-hints: "extension extend series api fred bea bls modern data update epr divergence splice faithfulness certification"
  argument-hint: "[action] [series_id]"
  requires: anu-ingestion, anu-research
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Grep, Glob, WebSearch, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Raw/reindexed dual columns apply only to direct levels; derived formulas recompute from extended components and never splice/reindex the ratio itself. Distinguish source_study extension from this_project work and retain the EPR exemption for source-study work. A registered divergence never waives a critical failed method or certifies it. Absent source-byte pin means nonreproducible, even if execution continues with a warning. P36 currently conflicts with extension_only_validated; retain that limitation, do not invent a passing status.

# Anu Extension v4.4

**Stage 4 — EXTENSION**

A rigorous framework for extending economic data series with complete fidelity to original construction methodology. Every extension must be traceable, documented, and validated. Extension methodology is defined here; implementation lives in Anu Replicator P## processing scripts. The framework ensures that extended data is **exactly** what would have been produced if the original methodology were applied to new data.

## Binary State (canonical)

A series is **either extended or not**, and the `extension` object is the single authoritative descriptor of that state. When a series carries a this-project extension, the `extension` block MUST be the populated source of truth — there is no alternative channel (no `via_subseries: true`, no implicit extension by naming convention).

### Detecting the extended state — REGISTRY FIELDS, never subseries name suffixes (v4.2)

The extended state is detected from **registry fields**, NOT from subseries ID name suffixes. A series is treated as extended if **any** of these field signals is present:

1. `series.extension` is non-null (`!= null` and `!= {}`), **OR**
2. `series.year_range_extension` is non-null / non-empty (a populated post-book range), **OR**
3. **any** subseries carries a `role` beginning with `extension_` (canonical roles: `extension_raw`, `extension_reindexed`).

> **Do NOT key the invariant on subseries ID suffixes** (`-EXT`, `-COMBINED`, `-F`, `-ext`, `-A`…`-D`). Naming conventions vary across projects (reference project B extends via lettered `-A/-B/-C/-D` + lowercase `-ext` columns and a populated `year_range_extension`), and case-sensitive suffix matching silently misses them. The pre-v4.2 name-based check let ≥14 genuinely-extended live-API series pass while `extension: null` — the invariant it was meant to guarantee was defeated. Field-based detection is mandatory. (VINTAGE_MANIFEST `pinned_fetch_active:true` is a corroborating live-API signal but is not itself the invariant trigger.)

**When extended** (any field signal present), the `extension` object MUST be populated with all required fields (`api`, `api_series_id`, `frequency`, `aggregation`, `splice_year`, `splice_method`, `output_subseries`, `combined_subseries`, `vintage_policy`, `provenance{...}`); `series.status` MUST be `validated_book_and_extension` (or `_partial`); the reindexed/raw extension subseries MUST carry `role: extension_raw` / `role: extension_reindexed`; an EPR file MUST exist at `Technical/docs/series/{sid}_EPR.md` with all 6 provenance fields populated. A field signal present with `extension: null` (or a mismatched non-extension status) is a **P36 FAIL** — the canonical block must be made truthful.

**When not extended**, `extension: null`; `series.status` MUST be one of `book_period_validated`, `study_complete`, `data_unavailable`, `pending:<dep>`, `book_period_partial:<reason>`; no populated `year_range_extension`; no subseries with an `extension_*` role; no EPR file (except the No-Extension EPR that some statuses require).

### External-study exemption (`xs_class: external_study`)

An `xs_class: external_study` series (a replication of another study's own series) MAY carry a non-null `extension` block **describing the SOURCE STUDY's own extension**, not a this-project temporal extension. To disambiguate, every such block MUST set:

- `extension.performed_by: "source_study"` — the block documents the external study's extension/provenance; the series carries **no this-project extension** and MAY keep `status: study_complete`. **Exempt** from the this-project extension requirements above (validated_book_and_extension status, this-project EPR, extension subseries roles). This resolves the prior spec self-contradiction whereby `study_complete` *required* an EPR whose canonical input is the `provenance` block, while the invariant table *forbade* a non-null `extension`. The block is a legitimate provenance carrier under the permissive (`additionalProperties: true`) schema.
- `extension.performed_by: "this_project"` — this project performed the extension; the full this-project requirements apply exactly as for `S`-series.

`performed_by` is **required** whenever an `external_study` series carries a non-null `extension` (absent ⇒ P36 WARN: default-interpret as `source_study` but flag for annotation). For all non-`external_study` series `performed_by` is implicitly `this_project`.

`anu-doctor P36` (FAIL) enforces this invariant. See `docs/SERIES_REGISTRY_SCHEMA.md` § Extension Binary Invariant.

## Stage Position

Stage 4 — EXTENSION

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| DPR for series | `Technical/docs/series/S###_DPR.md` | Yes |
| Series registry with extension config | `Technical/series_registry.json` | Yes |
| Research JSON | `Technical/research/S###_research.json` | Yes |
| KB chapter files (HDARP extractions) | `Inputs/KB/ch##_topic.md` | Yes |
| KB methodology files (HDARP extractions) | `Inputs/KB/` | Yes |
| Adequacy report (L3 check) | `Technical/docs/chapters/CH{N}_ADEQUACY_REPORT.json` | Recommended |
| Historical baseline data | Project chopped CSVs | Yes |
| API keys | `Technical/ANU_REPLICATOR/config/api_keys.env` | If using API |
| Transition analysis tools | `Technical/scripts/tools/` fetcher utilities | If using API |

## Outputs

| # | Artifact | Path / Pattern | Format |
|---|----------|---------------|--------|
| 1 | EPR — Extension Provenance Record | `Technical/docs/series/S###_EPR.md` | Markdown |
| 2 | Extension log | `Technical/ANU_REPLICATOR/data/final-data/logs/EXTENSION_LOG.json` | JSON |
| 3 | Updated registry extension block | `Technical/series_registry.json` (canonical) + `Technical/ANU_REPLICATOR/config/series_registry.json` (mirror) | JSON |
| 4 | Extended subseries data | `Technical/ANU_REPLICATOR/data/raw-data/api/` (cache) + `data/final-data/chopped/` (CSV columns) | JSON + CSV |
| 5 | Divergence Register | `Technical/docs/DIVERGENCE_REGISTER.json` | JSON |

**DIVERGENCE_REGISTER.json is ALWAYS required once any series in the project is extended** (regardless of whether any divergence exceeds the >5% threshold). It is a required Output #5 and the machine-readable input to anu-review D13 — not a conditional artifact. An **empty register is a valid, expected state**: when no significant divergence exists, the file MUST still be instantiated as `{"schema_version": "1.0", "project": "<name>", "divergences": []}`. Significant divergences (>5% impact or a methodological break) populate the `divergences[]` array with ADR entries. The skill ships an executable generator at `generate_divergence_register.py` (reads registry extension blocks + machine-readable EPR divergence stats; emits a skeleton for agent completion when stats are not machine-readable), with `--dry-run` to preview a register for a read-only project. This removes the prior ambiguity where the file was listed as an unconditional Output yet gated conditionally, letting D13's input silently not exist.

**Sync requirement**: When `series_registry.json` is updated, the canonical copy and the replicator mirror must remain identical.

**Pre-publication**: Before `anu-publish` ships, every series with `extension` ≠ `null` MUST have a corresponding EPR file. `anu-ledger` enforces this with a `missing_epr` action item.

### EPR Specification

Full EPR field definitions, Concept Match Justification guidance, and the No-Extension EPR pattern are in `docs/DATA_PROVENANCE_STANDARDS.md`.

A **No-Extension EPR** documents a deliberate non-extension decision (cross-sectional data, theoretical constructs, etc.).

EPR mandatory fields: Series ID, Original Range, Extension Range, API/Source, Concept Match Justification, Splice Method, Splice Year, Faithfulness Assessment, Known Divergences, Reference Values.

EPRs are authored per-series by the agent. Batch automation was considered and rejected: each EPR documents a methodology choice, splice rationale, and concept-match justification that benefit from per-series authoring.

### Extension Log Schema

```json
{
  "anu_extension_version": "1.0",
  "project": "[Project Name]",
  "extensions": [
    {
      "extension_id": "EXT001",
      "series_id": "S001",
      "timestamp": "YYYY-MM-DDTHH:MM:SSZ",
      "agent": "[model-name]",
      "session": "[session-id]",
      "original_period": "YYYY-YYYY",
      "extension_period": "YYYY-YYYY",
      "methodology_match": true,
      "transition_status": "SEAMLESS",
      "faithfulness_score": 98,
      "certification": "CERTIFIED",
      "epr_file": "path/to/EPR.md",
      "transform_ids": ["T101", "T102"],
      "validation_result": "PASS",
      "notes": ""
    }
  ]
}
```

### Dual Extension Columns

Every extended series produces two columns in chopped CSVs. The **`role` field** — not the ID suffix — is the machine-readable extension signal (P36 keys on `role`, so a project may use any ID convention as long as the roles are set):
- `S###-EXT` (role: `extension_raw`) — raw API data in native units from the splice year onward
- `S###-F` (role: `extension_reindexed`) — API data re-indexed to match the previous subsource at the splice point
- Re-indexing formula: `S###-F[t] = prev_subsource[splice_year] * (API[t] / API[splice_year])`
- **Guard (v4.4):** `-F` re-indexing applies only to directly observed level series (`construction: direct`). It is **forbidden** for ratio, percentage and rate series and for any `construction: formula|composite` series — those are extended by extending every component and recomputing the formula (binding workspace rules: `docs/rules/anu-framework.md` "No Lazy Splices on Derived Quantities"; `docs/rules/python-data-quality.md` "Formula Fidelity").
- Projects using lettered/lowercase extension columns (`-A`…`-D`, `-ext`) MUST still stamp `role: extension_raw`/`extension_reindexed` on the extension subseries so the binary invariant is detectable without relying on the suffix.

Automatic subsource registration: a project-specific generator script reads `series_registry.json` extension blocks and auto-generates `SUBSERIES_METADATA.json` entries with `is_extension: true` for both `-EXT` and `-F` columns.

### Year-Source Attribution

Every data point must be attributed to its source:

| Year Range | Subsource | Source Name | API Endpoint | Notes |
|------------|-----------|-------------|--------------|-------|
| `start`-`splice_year` | S{NNN}-A..D | Original subsources | None | From chopped table or author's data |
| `splice_year`-`end` | S{NNN}-EXT | API source (raw) | `API:SERIES_ID` | Raw API data in native units |
| `splice_year`-`end` | S{NNN}-F | API source (re-indexed) | `API:SERIES_ID` | Re-indexed to overlap previous subsource at splice year |

### Concurrent Series (CS) and Extensions

CS component columns (`CS026-N`, `CS026-D`) represent level-data inputs of ratio/rate series:
- **v4.4 (reverses v4.3):** a ratio or rate is extended by extending its numerator and denominator — each from its own source, each with its own EPR entry and seam — and recomputing the ratio. Never extend, splice or re-index the ratio itself. (The v4.3 text "extend the ratio itself" contradicted the binding workspace rules and is withdrawn; the reference rebuild lesson L68.)
- CS components inherit their time range from Tier 2 source tables.
- CS columns have `is_component: true` in `SUBSERIES_METADATA.json` and are excluded from standard extension views.
- In the EPR, report each component's seam and the recomputed ratio's seam; a ratio seam that the component seams do not explain is a finding, not a tolerance.

### API Data Integration

**Fetcher Utilities** (located in `Technical/scripts/tools/`): `fred_fetcher.py`, `bea_fetcher.py`, `unified_fetcher.py`.

**API Key Management**: All keys in `Technical/ANU_REPLICATOR/config/api_keys.env`. Load via `api_config.py`. Available: FRED_API_KEY, BEA_API_KEY.

**API Data Cache**: All API-fetched data cached in `Inputs/API/`:
- `Inputs/API/FRED/` — one CSV per series
- `Inputs/API/BEA/` — BEA API data
- Cache format: `year,SERIES_ID` (CSV with annual averages)

**API Provenance Requirements**: API Endpoint, Source URL, Fetch Timestamp (ISO 8601), Data Vintage, Parameters, Response Hash (SHA256).

### Vintage Pinning (vintage-pin Pattern)

A live-API extension (FRED/BEA/BLS) is **not reproducible** unless the vintage it was fetched at is pinned. Latest-vintage fetches drift on every agency revision, so a byte-stable re-run becomes impossible and the repro hash goes meaningless. Record, per `series × api_id`, the shipped retrieval date and the ALFRED realtime date to pin in a project vintage manifest (`config/VINTAGE_MANIFEST.json`), and route every loader through one pin-resolution helper (`realtime_window(series_id, api_id)`) that fetches with `realtime_start == realtime_end == <pin>`. A loader that forgets to register a pin must warn loudly and fall back to latest (explicitly non-reproducible), never ship unpinned silently. Gate coverage with a check that asserts every live-API loader has a manifest entry.

**Hard-won semantics (read before setting a pin):**

- A pin is a **per-`(series, id)` shipped retrieval date, NOT a blanket campaign date** — each id's own retrieval date, which may differ across ids in the same series.
- ALFRED's `realtime_end` **also gates which observation months exist**, not just which revision you get. Pinning to a date *later* than the shipped fetch pulls extra partial-year months, changing partial-year averages and breaking byte-reproduction. Pin = shipped retrieval date reproduces the shipped chopped exactly.
- A deliberate vintage refresh (VREF) is a **separate, logged decision** with a numeric-change record and recoverable pre-refresh pins — never an accident of picking the wrong pin date.

Reference implementation (archived, read-only): `<archived-project-path>{config/VINTAGE_MANIFEST.json, code/utils/vintage_manifest.py}`. Full rationale: `docs/ANU_VALIDATION_ANCHORS_PATTERN.md` § 5.

### Splice-Continuity Validation

Step 8's transition analysis is the author-time splice check; its machine-enforced companion is the **splice-continuity guard** — for any book→extension series, flag a level break at the splice year when `|Δ across splice| > max(3 × σ(trailing 5 within-book YoY % changes), 5%)`. The extension block *is* the trigger (splice year from `extension.splice_year`); no extra registry block is needed. This is the check that catches a silent book→extension discontinuity a round-trip validator cannot see (the reference project B S1401 −22.2% break). See `docs/ANU_VALIDATION_ANCHORS_PATTERN.md` §§ 1–2 and the reference lib (archived, read-only) `<archived-project-path>`.

### Multi-Arm Rebuilds and the Adoption Pattern (v4.4)

When a series is *rebuilt* rather than first extended — a new construction replaces an inherited one — the
series becomes **multi-arm**: several constructions of the same named quantity coexist, each identified by
its `role_class` (`SERIES_REGISTRY_SCHEMA.md` 2.4.0 "Arm roles"), never by its id suffix. The rules below
were proven on a large series-rebuild programme (six families, 2026-09).

1. **Adoption never overwrites (the adoption pattern).** A new primary arm is added on the book's own concept
   from public sources; the arm it supersedes is kept **byte-for-byte** as a `recon` arm (`-RECON-*`, or
   `-LEGACY-*` when a `-RECON` id already exists). The registry `extension.provenance` / construction block is
   rewritten to the measured truth *at adoption* — a stale construction block silently turns the seam check
   into SKIP-NO-DATA. Where no source-supported candidate passes verification, the legacy arm stays primary,
   relabelled honestly with `proxy: true`.
2. **Book arms are frozen anchors.** A `book` arm's values change only by a transcription correction proven
   against the page image and registered as a divergence. Book-internal inconsistencies stay registered,
   never "fixed".
3. **Protected consumers.** Before a rebuild writes anything, list every downstream arm that reads the
   series (confirmed code edges, not registry text) with its sha256; after adoption each must be
   byte-identical, or the change is a registered divergence routed for a dated amendment — never a silent
   repair. Family briefs and C1 inputs are hypotheses: re-derive the consumer list from code.
4. **Every join is a declared seam.** Record each join in the series `seams` block with its measured step;
   a step above the splice-continuity threshold carries a divergence id. **Formula consumers never read a
   `combined` arm** — they read its components; a `combined` arm is for presentation only.
5. **Period = finite span, both directions.** Recompute every arm's period from its finite cells
   (`scripts/census_arms.py`); a declared period that exceeds *or omits* shipped years is a defect.
   Pass `--root <project>` when the census is baseline evidence: `source_path` is then written
   project-relative, so the `ARM_CENSUS.csv` hash is stable across clones.
6. **Adoption accounting states one partition** (retained / new / recon / retired per arm) and bridges any
   second framing to it explicitly — two unbridged framings sum to the wrong total.
7. **Vintage pin quarantine.** A re-fetch whose bytes differ under the same filename (agencies serve revised
   vintages under unchanged names) is quarantined as a new pin with a divergence entry — never an in-place
   overwrite of the pinned cache.
8. **Builders fail before they replace.** A producer asserts its expected arm set and finite-year set before
   and after writing; a reduced or duplicated arm set fails the stage (base builders have silently dropped
   later-added variant arms). Never run an inherited builder against canonical files "to test availability".

### Subsource Types

| Type | API | Source Location |
|------|-----|-----------------|
| `historical` | None | `Inputs/[ChoppedSource]/ch##/*.csv` |
| `original` | None | `data/raw-data/parsed/S###_parsed.csv` |
| `fred` | FRED:SERIES_ID | FRED API |
| `bea_nipa` | BEA:NIPA:TABLE | BEA API |
| `bea_fixed_assets` | BEA:FixedAssets:TABLE | BEA API |
| `bea_gdp_industry` | BEA:GDPbyIndustry:TABLE | BEA API |
| `calculated` | None | Derived from other series |
| `component` | None | Level-data input of a ratio/rate (CS columns) |

### Visualization Requirements

Extension data MUST be visible in the Shiny/Plotly visualization app:

1. **Separate Trace**: Every extension subsource must appear as its own chart trace, not silently merged
2. **Distinct Labeling**: Extension traces must show API source and time range
3. **Extension View Mode**: "Final Extension" view filters to extension subsources only
4. **All Sources View**: Must include extension traces alongside original subsources
5. **Splice Point Visibility**: Overlap or transition must be visually apparent
6. **Chart-Readiness**: Extension subsources must have entries in `SUBSERIES_METADATA.json` and columns in chopped CSVs
7. **Column Map Coverage**: `figure_column_map.json` must include extension column names
8. **Source URL Links**: Every extension subsource in `SUBSERIES_METADATA.json` MUST include a `source_url` field

Validated by Anu Review D10b Q5 (Extension data visible), D10c (chart-readiness), and Q7 (Trace labels descriptive).

### Divergence Tracking

**Divergence Categories**:
- `source_methodology_change` — Agency changed calculation/collection
- `coverage_change` — What's included/excluded changed
- `classification_change` — Industry/sector classification updated
- `base_year_change` — Reference period shifted
- `discontinuity` — Data break with no documented cause
- `definition_change` — Conceptual change in what's measured

Register entry fields: `adr_id`, `series_id`, `category`, `description`, `impact`, `resolution_status`, `resolution_date`.

Divergences do NOT block extension. Extensions proceed with "CERTIFIED WITH NOTES" status. Decisions are made at end of chapter/project.

### Error Codes

| Code | Description | Resolution |
|------|-------------|------------|
| `EXT_NO_DPR` | No DPR exists for series | Create DPR first using anu-ingestion |
| `EXT_NO_HDARP` | HDARP extractions missing | Run HDARP on required documents |
| `EXT_METHODOLOGY_MISMATCH` | Cannot match methodology | Document difference, seek review |
| `EXT_TRANSITION_FAILED` | Transition analysis failed | Investigate data quality, methodology |
| `EXT_VALIDATION_FAILED` | Validation tests failed | Review extension, fix issues |
| `EXT_UNCERTAINTY` | Methodology unclear | Stop, do not guess, seek clarification |

### Templates

| Template | Purpose |
|----------|---------|
| `EPR_TEMPLATE.md` | Extension Provenance Record |
| `ADR_TEMPLATE.md` | Divergence ADR (Analytical Divergence Record) |
| `TRANSITION_ANALYSIS_TEMPLATE.md` | Transition analysis report |
| `METHODOLOGY_COMPARISON_TEMPLATE.md` | Old vs new methodology |
| `EXTENSION_CERTIFICATION_TEMPLATE.md` | Final certification |
| `EXTENSION_SCRIPT_TEMPLATE.py` | Per-series extension script template |

## Commands

| Command | Description |
|---------|-------------|
| `/anu-extension plan [series_id]` | Create comprehensive extension plan |
| `/anu-extension understand [series_id]` | Document agent's understanding of the series |
| `/anu-extension compare-methodology [series_id]` | Compare original vs current methodology |
| `/anu-extension book-context [series_id]` | Extract all relevant book context |
| `/anu-extension extend [series_id]` | Execute extension with full documentation |
| `/anu-extension transition-analysis [series_id]` | Run transition analysis at splice points |
| `/anu-extension validate [series_id]` | Run full validation suite |
| `/anu-extension certify [series_id]` | Generate final certification and EPR |
| `/anu-extension log-divergence [series_id]` | Document a methodology divergence |
| `/anu-extension list-divergences` | Show all divergences in the project |
| `/anu-extension resolve-divergence [ADR-###]` | Record resolution decision for a divergence |
| `/anu-extension generate-script [series_id]` | Generate extension script for a series |
| `/anu-extension fetch-live [series_id]` | Execute live API pull |
| `/anu-extension validate-api [series_id]` | Validate API configuration |
| `/anu-extension run-script [series_id]` | Execute extension script |

### 10-Step Extension Workflow

#### Step 1: Prerequisite Check

- [ ] Verify DPR exists for series
- [ ] Verify HDARP extractions exist for book content
- [ ] Verify HDARP extractions exist for methodology PDFs
- [ ] If missing, document what is needed and STOP

#### Step 2: Agent Understanding Document

Agent writes comprehensive explanation:
1. What do I think this data is? (Economic meaning and significance)
2. What was the original data source? (Exact source name, table, line items, period, units)
3. How was it constructed? (Step-by-step transformation chain)
4. What figures use this data? (All figures referencing this series)
5. What does the source say about it? (Relevant quotes from chapters and appendices)

#### Step 3: Book Context Extraction

From HDARP book extractions, gather:

| Content | Source | Purpose |
|---------|--------|---------|
| Chapter quotes | `Inputs/KB/ch##_topic.md` | Context and interpretation |
| Appendix quotes | `Inputs/KB/ch18_appendices.md` | Methodology details |
| Variable definitions | `Inputs/KB/appendix_methodology_summary.json` | Exact formulas |
| Formulas | `series_registry.json` construction steps | Transformation specifications |
| Figure usage | `series_registry.json` figures field | Visual representation |

#### Step 4: Original Methodology Documentation

From HDARP methodology extractions:
1. Identify original vintage (methodology documentation from original data period)
2. Extract key quotes (definition, calculation methodology, special procedures)
3. Document original formulas (mathematical expressions, variable definitions, units, base years)

Source location: `Inputs/KB/`

#### Step 5: Current Methodology Research

1. Read current HDARP methodology extractions
2. Web search for comprehensive revisions and methodology updates
3. Compare old vs new: side-by-side with impact assessment (HIGH / MEDIUM / LOW / NONE)

#### Step 5.5: Divergence Check

After methodology research, assess divergences:
1. Identify divergences (methodology changes, coverage changes, discontinuities)
2. Assess significance (quantify impact, consider theoretical analysis implications)
3. Log if necessary: >5% impact or methodological break → entry in `DIVERGENCE_REGISTER.json` with ADR-### identifier. Minor <5% → note in EPR only. **The register file itself is always present once the project has any extension** — an ADR entry is added only for significant divergences, but the file exists (as `{"divergences": []}` if none) so D13 always has its input. Seed/refresh it with `generate_divergence_register.py`.
4. Continue extension — divergences do NOT block extension

#### Step 5.7: Author-Extent Research (added v4.3)

Before planning OUR extension, determine the ORIGINAL AUTHOR'S OWN extent — did the author
(or co-authors, students, or correspondents) already continue this series past the book's span?
Mine, in order: (a) later editions/chapters by the same authors (renumbered-table vintages);
(b) their journal papers and working papers (journal > WP vintage; re-anchor to journal when both
exist); (c) unpublished workbooks and correspondence holdings in the project's Inputs (licensing-gated:
characterize, never redistribute); (d) successor applications by other authors citing the method.

Three possible findings, each changing the extension design:

| Finding | Extension design consequence |
|---|---|
| **Author extent exists** (e.g. a later update workbook) | It becomes the COMPARISON ANCHOR (never an input without clearance). Our build must be measured against it in the overlap; the gap is the build's headline acceptance number. Licensing gates carry verbatim. |
| **Partial extent** (author stops mid-way, e.g. at 2015) | Build past it from agency data with the taxonomy fixed; the author line anchors everything up to their endpoint; the post-endpoint years have no author check — say so in the EPR. |
| **No extent** | Agency data, fixed taxonomy, documented proxies — and EXPECT a one-signed vintage ceiling: statistical agencies reclassify (concepts retired, lines merged), so a faithful modern rebuild of an old series typically cannot reproduce the original's level. Measure the ceiling, name each reclassification, register it. A one-signed overlap gap is a FINDING, not a failure. |

**Refute before naming a ceiling (v4.4).** A one-signed residual is a descriptive result, not causal proof. Before an EPR attributes a gap to a "vintage ceiling" or reclassification, record a written attempt to refute that reading — concept drift in our own build, a unit or scale error, a missing component, a wrong source line, an estimator mismatch — and keep every alternative that survives as open (a lesson from a large rebuild programme).

Also record what the authors' OWN extension practice was (they re-base to current agency tables, follow
replacement lines when concepts vanish, replace constants with the agency's new annual series, footnote
every deviation) — our build should answer "how would the author extend this?" the same way.

Worked example: a large extension study anchored on a later partial-extent workbook by the original authors; the narrow rebuild halved the author gap, and the one-signed book-overlap ceiling decomposed into three named agency reclassifications.

#### Step 5.8: Extension Readiness Presentation (added v4.3)

When an extension involves judgment calls, lagging sources, or owner decisions, present a four-panel
readiness note to the owner BEFORE Step 7 (execution) — the panels are cheap and each is measured, never
asserted:

1. **Pull-ability probe** — for EVERY input source, query it live and state the last year actually
   served TODAY (tables lag each other; the binding constraint is the slowest one). Name what is
   blocked and on what.
2. **Completeness map** — per span: complete / blocked-and-why / permanently-absent (with the named
   reclassifications) / author-line endpoint.
3. **Questions for the owner** — each a real decision (auto-extend on publication? vintage
   pin-vs-revise? ask the author for their continuation — often the single highest-leverage
   acquisition?).
4. **Author-method synthesis** — how the source authors themselves extended (from Step 5.7), so the
   owner can see the build mirrors their practice.

#### Step 6: Transformation Replication Plan

1. List all original transformations (from DPR, appendix methodology, TRANSFORMATION_LOG.json)
2. Identify equivalent current operations
3. Flag non-replicable items with alternatives
4. Document rationale for each choice

#### Step 7: Extension Execution

1. Fetch new data via documented API endpoints; record timestamp and vintage
2. Apply transformations from plan; log in TRANSFORMATION_LOG.json (T101, T102, ...)
3. Intermediate validation: check value ranges, verify units and base years

#### Step 8: Transition Analysis

1. **Connection Ratio**: `Extension_Value(overlap_start) / Original_Value(overlap_start)` — Target: 0.95-1.05
2. **Growth Rate Continuity**: `|Extension_Growth - Original_Growth|` at transition — Target: <5%
3. **Trend Alignment**: Correlation in overlap period — Target: >0.95
4. **Level Difference**: Percent difference at transition point — Target: <3%

Classification: SEAMLESS (all pass), ACCEPTABLE (minor deviations), PROBLEMATIC (significant deviations), FAILED (methodology mismatch).

#### Step 9: Validation Suite

1. Range validation (min/max against expected bounds)
2. Cross-reference validation (compare to related series)
3. Automated tests (run test suite)
4. Documentation completeness (all EPR sections, quotes, transformations)

#### Step 10: Certification

Faithfulness Score:
```
(Methodology_Match × 30%) + (Source_Match × 20%) + (Transformation_Replication × 20%) +
(Transition_Quality × 20%) + (Documentation_Completeness × 10%)
```

| Status | Threshold |
|--------|-----------|
| CERTIFIED | Score >= 90%, all criteria met |
| CERTIFIED WITH NOTES | Score >= 75%, documented deviations |
| NOT CERTIFIED | Score < 75% or critical failures |

Generate EPR, update EXTENSION_LOG.json, update DPR with extension info.

### Live Pull Workflow

```python
from api_config import get_api_key
from tools.unified_fetcher import UnifiedDataFetcher
fetcher = UnifiedDataFetcher()
df = fetcher.get_series("FRED:INDPRO", start_year=2011, end_year=2025)
```

Record provenance → apply transformations → splice with baseline → run transition analysis.

### Registry Integration

Extension config in `series_registry.json`:

```json
{
  "S001": {
    "name": "Industrial Production Index",
    "source": "FRED",
    "series_id": "INDPRO",
    "transform": "annual_average"
  }
}
```

Per-series `extension` object: `{api, api_series_id, splice_year, splice_method, units_match, reference_values}`. Must be `null` for non-extendable series.

## Acceptance Gates

| Gate | Criteria |
|------|----------|
| DPR prerequisite | `S###_DPR.md` exists for the series |
| HDARP prerequisite | Book and methodology extractions available via HDARP |
| EPR completeness | All EPR sections filled; all quotes documented; all transformations logged |
| Faithfulness score | Score >= 75% for certification (>= 90% for full CERTIFIED) |
| Transition analysis | SEAMLESS or ACCEPTABLE classification |
| Registry sync | Canonical and replicator mirror `series_registry.json` are identical |
| Visualization readiness | Extension subsources in `SUBSERIES_METADATA.json` with `source_url`; columns in chopped CSVs |
| Divergence register present | `DIVERGENCE_REGISTER.json` exists once any series is extended (empty `{"divergences": []}` is valid); all significant divergences (>5% impact) entered as ADR entries |

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every action (plan, extend, certify, log-divergence, etc.) | `{action, series_id, timestamp, status, faithfulness_score, certification}` |
| `NARRATIVE.md` | Every action | Human-readable summary of extension decisions, splice rationale, and methodology comparison |
| `ANU_LEDGER.json` | Stage 4 completion for a series/cohort | Patch: `extension_coverage` updated; EPR counts refreshed; divergence tally updated |

Must also update on completion: `series_registry.json` extension config if methodology changed. Regenerate Ledger (`/anu-ledger generate`).

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Ingestion** (Stage 3) | Upstream — registry and DPRs must exist | `series_registry.json`, `S###_DPR.md` → extension prerequisites |
| **Anu Research** (Stage 1) | Upstream — research provides methodology context | `S###_research.json` → EPR methodology comparison |
| **Anu Replicator** | Implementer — P## scripts implement extension logic | `series_registry.json` extension config → P## execution |
| **Anu Chopped** | Consumer — extended series written to Chopped format | `S###-EXT`, `S###-F` columns in chopped CSVs |
| **Anu Extenbook** | Consumer — extension columns visible | Extension data in Extenbook sheets |
| **Anu Visualize** | Consumer — extension traces as separate chart traces | Visualization Requirements enforced (D10b Q5, D10c, Q7) |
| **Anu Review** | Scorer — D6 EPR Completeness; D10b Q5 extension visibility; D13 divergence tracking | `S###_EPR.md`, `DIVERGENCE_REGISTER.json` → review scores |
| **Anu Build** | Orchestrator — Extension is Stage 4 | Stage gate checked before Stage 5 |

### Pipeline Context

- **Pipeline Stage**: 4 (EXTENSION)
- **Upstream**: Stage 3 Ingestion
- **Downstream**: Stage 5 Replication
- **Key Handoff**: Creates EPRs consumed by Extenbook, Review; updates `series_registry.json` extension config; creates `DIVERGENCE_REGISTER.json` entries consumed by Review D13

### Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.
- [`SERIES_REGISTRY_SCHEMA.md`](../../docs/SERIES_REGISTRY_SCHEMA.md) — the formal `series_registry.json` schema.
- [`DATA_PROVENANCE_STANDARDS.md`](../../docs/DATA_PROVENANCE_STANDARDS.md) — DPR / EPR / FPR / VPR record specs.

## Data Repository Integration

Series extension uses live data from the canonical source. Two cases for the data repository sources:

**Case A — the data repository has a live collector for the source** (see `<data-repository>/` for live collectors as of last regen):
- Re-run the data repository collector to get latest data, refresh your `Inputs/data-repository/[SOURCE]/` checkout, then run your extension script.
- The EPR (Extension Provenance Record) records `repository_source_id` and the new `repository_authoritative_counts_snapshot` timestamp.

**Case B — the data repository's data is static (no live collector)**:
- The series cannot be extended via the data repository without first adding/restoring a collector. Either propose a new collector (see `OPEN_APIS/`) or document the extension limitation in the EPR.

If the data repository's REST API gets deployed (currently dormant per workspace decision 2026-05), Case A can shift to direct API calls — the EPR field structure stays the same.

Canonical reference: `docs/DATA_REPOSITORY_INTEGRATION_SPECIFICATION.md`.

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Guess when methodology is unclear | Produces unfaithful extension; stop and seek clarification instead |
| 2 | Fabricate data when source is unavailable | Series status should be `data_unavailable`; acceptable alternatives: digitize, fetch API, request from authors |
| 3 | Use `np.random` in any data construction script | Always wrong; synthetic data violates authenticity |
| 4 | Generate fake annual data from summary statistics (mean, range) | Not real data; cannot be validated |
| 5 | Read PDFs directly instead of using HDARP extractions for content extraction; or treat an agent-written KB digest as verbatim | Content comes from the extraction pipeline; but a **verbatim quotation is verified against the page text layer or page image**, never against a digest (v4.4: the reference rebuild lessons L57, L21 — a digest-only check produced a false misquote finding and missed a real one) |
| 6 | Hardcode `<data-repository>/` paths instead of consuming an `Inputs/data-repository/[SOURCE]/` checkout | Bypasses PROVENANCE + drift detection; consume the data repository via the checkout contract (see Data Repository Integration) — a checkout is the supported path |
| 7 | Extend, splice or re-index a ratio/rate directly instead of extending its components | A derived quantity must be recomputed from extended components (v4.4; reverses the v4.3 row, which contradicted the workspace rules) |
| 8 | Hardcode API keys in scripts | Use `api_keys.env` and `api_config.py`; never hardcode |
| 9 | Skip transition analysis at splice points | Unvalidated splices can introduce discontinuities; all four metrics must be checked |
| 10 | Silently merge extension traces into composite series in visualization | Extension must be visible as separate traces; validated by Review D10b Q5 |
| 11 | Batch-automate EPR creation | EPRs document methodology choices and splice rationale; per-series authoring required |
| 12 | Proceed without DPR or research JSON | Both are prerequisites; extension without them produces undocumented artifacts |
| 13 | Omit `source_url` from extension subsource metadata | Users cannot verify data at the source; links must be clickable in visualization |

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-01-28 | Initial Anu Extension Standard |
| 1.1 | 2026-02-03 | API Data Integration: live pulls, per-series scripts, year-source attribution |
| 2.0 | 2026-03-07 | Replicator integration, registry-driven config, Research prerequisite, dash notation |
| 2.1 | 2026-03-08 | Removed legacy paths; updated KB paths to Inputs/KB/; fixed "Anu Standard" → "Anu Ingestion" |
| 2.2 | 2026-03-12 | Added Visualization Requirements: extension subsources as separate chart traces; Review D10b Q5 cross-reference |
| 2.3 | 2026-03-12 | Added chart-readiness and column map coverage; Review D10c cross-reference |
| 2.4 | 2026-03-15 | Dual extension columns (S###-EXT raw + S###-F re-indexed), re-indexing formula, automatic subsource registration |
| 3.0 | 2026-03-15 | Generalized: replaced project-specific hardcoding with placeholders; generic Year-Source template |
| 3.1 | 2026-03-15 | Added Concurrent Series (CS) extension rules |
| 3.2 | 2026-03-16 | External replicability: removed the data repository references; API cache in Inputs/API/; source_url requirement |
| 3.3 | 2026-04-07 | Version bump for Anu Framework v11.0 alignment |
| 3.4 | 2026-05-13 | Outputs section tightened to five concrete artifacts |
| 3.5 | 2026-05-15 | Integrated with DIVERGENCE_REGISTER.json via _shared/divergences.py; batch-create-epr rejected |
| 4.0 | 2026-05-16 | Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 4 — EXTENSION), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. Renumbered pipeline stage to Stage 4. All substantive content preserved including 10-step workflow, API integration, visualization requirements, divergence tracking, and certification system. |
| 4.1 | 2026-07-02 | Added Vintage Pinning (vintage-pin pattern) subsection with the hard-won ALFRED pin semantics (pin = per-id shipped retrieval date; `realtime_end` gates observation months) and a Splice-Continuity Validation note, both pointing to `docs/ANU_VALIDATION_ANCHORS_PATTERN.md`. Additive. |
| 4.2 | 2026-07-10 | **reference project B framework-review remediation .** (1) Binary invariant now detects the extended state from **registry fields** (`extension` non-null OR `year_range_extension` populated OR any subseries `role` starting `extension_`), **never** subseries ID name suffixes — closes the case-sensitive `-EXT`/`-COMBINED` escape that let 14 live-FRED series pass with `extension:null`. (2) **External-study exemption**: `xs_class: external_study` series MAY carry a non-null `extension` block for the SOURCE study's own extension, marked `extension.performed_by: "source_study"` (vs `"this_project"`), resolving the `study_complete`-EPR-vs-binary-invariant self-contradiction. (3) `DIVERGENCE_REGISTER.json` is now **unconditionally required once any series is extended** (empty `{"divergences": []}` is a valid state), reconciling the unconditional-Output-vs-conditional-gate ambiguity; shipped `generate_divergence_register.py` (skill root) seed/skeleton generator. P36 detection change specified in `tools/SERIES_REGISTRY_SCHEMA.md`. |
| 4.3 | 2026-09-15 | **Author-Extent Research + Extension Readiness Presentation.** Added Step 5.7 Author-Extent Research (determine the original author's own continuation — later editions, journal/WP vintages, licensing-gated workbooks, correspondence — before planning our extension) and Step 5.8 Extension Readiness Presentation (four measured panels: pull-ability probe, completeness map, owner questions, author-method synthesis). Worked example: a large extension study (2026-09). Matrix and overview synced 2026-09-22. |
| 4.4 | 2026-09-23 | **Multi-arm rebuilds.** New section "Multi-Arm Rebuilds and the Adoption Pattern" (never-overwrite adoption, frozen book arms, protected consumers, declared seams with formula consumers never reading `combined`, period = finite span both directions, one-partition adoption accounting, vintage-pin quarantine, fail-before-replace builders); `-F` re-index guard (direct level series only); ratio doctrine reversed to extend-components-and-recompute (aligns with the binding workspace rules); Step 5.7 refute-before-ceiling; anti-pattern 5 verbatim-quote rule; `scripts/census_arms.py` (generic arm census; `--root` writes project-relative `source_path`). Also: `generate_divergence_register.py` seeds `id` (= `adr_id`) and `status: "pending"` (anu-doctor P56 enum). Source: a large series-rebuild programme lessons. Released in Anu Framework v12.4. |

---

*Part of the Anu Framework v12.4 — Maximum Faithfulness Data Extension*
