---
name: anu-chopped
description: "Machine-readable CSV output format with structured metadata. Validates and generates Anu Chopped CSVs with Row 1 metadata, Row 2 column IDs, and Row 3+ data. Includes subsource metadata generation for visualization and Concurrent Series (CS) column conventions. Stage 6a of the Anu Framework pipeline; writes STEP_LOG, NARRATIVE, and LEDGER patches on every action."
metadata:
  version: "3.1"
  when-to-use: "User needs to generate, validate, or read machine-readable CSV output files from data construction, or generate SUBSERIES_METADATA.json for visualization."
  search-hints: "chopped csv output machine readable data format metadata validate subsource concurrent series"
  argument-hint: "[action] [target]"
  requires: anu-replicator
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Bash, Glob, Grep, Edit
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

V4 uses ^(S|D|XS|CS)\d{3,4}(-[A-Za-z0-9][A-Za-z0-9_]*)*$ (with the documented S017 exception). validate_chopped.py implements V1–V7 and V14 only; V8–V13 require separate catalog/metadata assessment. Require V14 in acceptance. V11 raw/reindexed pairing applies only to direct level extensions: ratios/rates/derived formulas extend components and must not acquire a reindexed -F ratio. Role semantics come from registry fields. the data repository provenance belongs in subsource metadata, never the wide ID row. Long form has its own header and must not skip it.

# Anu Chopped v3.1

**Stage 6a — OUTPUT**

The machine-readable CSV format for the Anu Framework. Two layouts are valid; each project declares which via `chopped_format` in `series_registry.json`.

## Format Selection

A project picks one layout for ALL its Chopped CSVs and declares it once at the top of `series_registry.json`:

```json
{
  "chopped_format": "wide",   // or "long"
  ...
}
```

Default if absent: `"wide"`. `anu-doctor P04` is format-aware — it reads `chopped_format` and applies the appropriate validation logic.

### Wide-form (canonical default)

The original 3-row structure:
- **Row 1**: series-level metadata (units, period, status per subseries column)
- **Row 2**: column IDs (`Year, S###-A, S###-B, S###-EXT, S###-COMBINED, ...`)
- **Row 3+**: data rows, one per year

Best when subseries cardinality is fixed across years (many years × few subseries). Efficient storage, intuitive for time-series plotting.

### Long-form (alternative)

A normalized "tall" layout:
- **Row 1**: column headers `year, value, subseries_id, source_id, units`
- **Row 2+**: one row per (year, subseries) pair

Best when subseries cardinality varies across years (cross-sectional / variable-cardinality data). More flexible; downstream `anu-visualize` loaders pivot to wide for plotting as needed.

**Neither is strictly better.** Pick the form that fits your data shape. reference project A uses wide; reference project B uses long.

## Stage Position

Stage 6a — OUTPUT

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| Series registry | `series_registry.json` | Yes |
| Processing output (`data_dict`) | From P## scripts (in-memory) | Yes (for generation) |
| Existing Chopped CSVs | `data/final-data/chopped/` | Yes (for validation) |
| SUBSERIES_METADATA.json | `data/final-data/shiny/SUBSERIES_METADATA.json` | Yes (for V10 validation) |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Chopped CSVs | `data/final-data/chopped/` | CSV (3-row header) |
| Chopped catalog | `ANU_CHOPPED_CATALOG.json` | JSON |
| Subsource metadata | `data/final-data/shiny/SUBSERIES_METADATA.json` | JSON |

## Commands

| Command | Description |
|---------|-------------|
| `/anu-chopped validate [file]` | Validate a single Chopped CSV |
| `/anu-chopped validate-all [directory]` | Validate all Chopped CSVs in a directory |
| `/anu-chopped generate [series_id]` | Generate Chopped CSV from registry + data |
| `/anu-chopped catalog [directory]` | Generate/update ANU_CHOPPED_CATALOG.json |
| `/anu-chopped migrate-ids [file]` | Migrate column IDs from v1.0 to v2.0 notation |

---

## Format Specification

### Row Structure

| Row | Content | Description |
|-----|---------|-------------|
| **Row 1** | Metadata | Source descriptions, units, and methodology notes per column |
| **Row 2** | Column IDs | Series and subseries identifiers (e.g., `S001-A`, `S001-B`) |
| **Row 3+** | Data | Numeric values with Year in the first column |

### Column Layout (left to right)

```
Year | S###-A (raw subsource 1) | S###-B (transform/reindex) | ... | S### (final series) | S###-EXT (raw API extension) | S###-F (re-indexed extension) | S###-COMBINED (spliced)
```

### Column ID Notation (v2.0)

- Subseries use dash notation: `S001-A`, `S001-B`, `S001-C`
- Extension (raw): `S001-EXT` — raw API data in native units from the splice year onward
- Extension (re-indexed): `S001-F` — API data re-indexed to overlap with the previous subsource at the splice point. Formula: `S###-F[t] = prev_subsource[splice_year] * (API[t] / API[splice_year])`. **Direct level series only (v12.4):** never emitted for ratio/percentage/rate or `construction: formula|composite` series — those ship their recomputed components (anu-extension v4.4 guard).
- Multi-arm series (v12.4): any hyphen-token arm id (`S001-A-CUR`, `S001-RECON-COMBINED`, …) is a legal column; its meaning is read from the registry `role_class`, and conflicting duplicate `(series, arm, year)` keys are a FAIL, never last-wins.
- Combined: `S001-COMBINED`
- Base series (author's final composite): `S001`
- Concurrent (component) numerator: `CS001-N` — level-data numerator input of a ratio/rate series
- Concurrent (component) denominator: `CS001-D` — level-data denominator input of a ratio/rate series
- Additional component suffixes: `CS001-N2`, `CS001-D2`, `CS001-N3`, `CS001-D3` for multi-ratio series

### Concurrent Series (CS) Columns

When a series is a ratio or rate (e.g., profit rate = NOS / Capital), the chopped CSV may include **Concurrent Series (CS)** columns that expose the level-data components (numerator and denominator). These columns:

- Use the `CS{NNN}-{suffix}` naming convention (e.g., `CS026-N`, `CS026-D`)
- Are defined in the `concurrent_series` block of `series_registry.json`
- Have corresponding `SUBSERIES_METADATA` entries with `is_component: true` and `component_type: "numerator"|"denominator"`
- Live in the **same chopped CSV** as the rate series (not separate files)
- Have units (e.g., `$billions`) that differ from the rate series (e.g., `Rate (decimal)`)

### Row 1 Metadata Generation

Row 1 is **auto-generated from `series_registry.json`** by the Chopped writer. For each column:

- Non-derived subseries: `"{source}, {units}. {methodology_summary_excerpt}"`
- Derived/reindexed subseries: `"Derived from {derived_from}, {transform.type} to {units}. Formula: {transform.formula}"`
- Extension: `"{api} {api_series_id}, {units}. Source: {api_url}. Pulled via {script}. {aggregation_note}"`
- Combined: `"Spliced {base_series} ({base_period}) + {extension_source} (post-{splice_year}), re-indexed to {target_base} at splice year."`

---

## Validation Rules

| Rule | ID | Description |
|------|----|-------------|
| Row 1 exists | V1 | First row contains metadata strings |
| Row 2 exists | V2 | Second row contains column IDs |
| Year column | V3 | First column is "Year" (Row 2) or empty (Row 1) |
| ID format | V4 | All column IDs match the registry `prefix_scheme` pattern `^(S|D|XS|CS)\d{3,4}(-[A-Za-z0-9][A-Za-z0-9_]*)*$` (prefix-agnostic, as anu-doctor P12 does) |
| Numeric data | V5 | All data cells (Row 3+) are numeric or empty |
| No duplicate IDs | V6 | No duplicate column IDs in Row 2 |
| Metadata count | V7 | Row 1 has same number of columns as Row 2 |
| Filename | V8 | Filename follows convention (warning only, not blocking) |
| Final series | V9 | At least one column has base series ID (S###) without suffix (warning for wide_table format) |
| Subsource metadata | V10 | Every column ID in this Chopped CSV has a matching entry in the project's `SUBSERIES_METADATA.json` |
| Extension columns | V11 | Every directly observed level extension must have both `-EXT` (raw) and `-F` (re-indexed) columns in the chopped CSV |
| CS column naming | V12 | CS columns must match `CS\d{3}-(N\d?|D\d?)` pattern |
| CS metadata | V13 | Each CS column must have a SUBSERIES_METADATA entry with `is_component: true` |
| Conflicting duplicate keys | V14 | (v12.4) Two data rows with the same Year and a different finite value in any column FAIL — never last-wins (the writer-side twin of anu-doctor P54) |

`scripts/validate_chopped.py` runs V1–V7 and V14 (V8–V13 are catalog / metadata rules). Since v12.4 its V4 accepts the hyphen-token subseries grammar of `SERIES_REGISTRY_SCHEMA.md` 2.4.0 (`S001-A-CUR`, `S502-RECON-COMBINED`, `-F`, `CS026-N`) with `S`/`D`/`XS`/`CS` prefixes; the v12.3 single-suffix regex rejected legal multi-arm columns.

### Long-form validation

Validation rules V1-V13 above describe the **wide-form** 3-row layout. A project that declares `chopped_format: "long"` is validated differently: Row 1 is the header `year,value,subseries_id,source_id,units`; the distinct `subseries_id` values (column 3) must match the registry's declared subseries for that series. `anu-doctor` P04 is format-aware and applies the long-form check automatically when `chopped_format: "long"` is set (or when Row 1 column 0 is `year`). The wide-form-only rules V2/V3/V4/V6/V7 do not apply to long-form files.

### Validation Script

`scripts/validate_chopped.py` — runs all validation rules, prints pass/fail per rule, returns exit code 0 if all pass.

```bash
python validate_chopped.py path/to/file.csv
python validate_chopped.py --dir path/to/chopped/ch02/
python validate_chopped.py --catalog path/to/ANU_CHOPPED_CATALOG.json
```

---

## Subsource Metadata Generation

Every project that produces Chopped CSVs **MUST** also generate a `SUBSERIES_METADATA.json` file that provides per-column metadata for downstream visualization. This file is **programmatically generated from `series_registry.json`** — never hand-written.

### Purpose

The visualization layer needs richer metadata than Row 1 descriptions alone. Without structured, registry-derived metadata, view mode filtering breaks (wrong subsources shown), trace labels degrade (unlabeled or mislabeled), and users cannot understand how series were constructed.

### Generator Script Pattern

A script (e.g., `generate_subsource_metadata.py`) reads `series_registry.json` and produces `SUBSERIES_METADATA.json`:

```python
# Reads: config/series_registry.json
# Writes: data/final-data/shiny/SUBSERIES_METADATA.json
# Also copies to: visualization app data directory
```

### Required Output Fields Per Column

| Field | Type | Description |
|-------|------|-------------|
| `subsource_id` | string | Compact ID without dash (e.g., `S001A`) |
| `column_name` | string | Chopped CSV column ID with dash (e.g., `S001-A`) |
| `source_name` | string | Human-readable source name |
| `source_text` | string | Full source citation text |
| `period_start` | int/null | First year of data coverage |
| `period_end` | int/null | Last year of data coverage |
| `units` | string/null | Unit description (e.g., "Index 1958=100") |
| `role` | string | One of: `original`, `reindex`, `reindex_to_match`, `splice`, `calculate`, `ratio`, `rescale`, `derived` |
| `is_derived` | bool | Whether this column is derived from another subseries |
| `derived_from` | string/null | Parent subseries ID if derived |
| `transform_type` | string/null | Transform type (reindex, splice, etc.) |
| `transform_detail` | string | Key-value pairs describing transform parameters |
| `is_construction_member` | bool | Whether this subsource participates in the author's construction steps |
| `is_extension` | bool | Whether this subsource is extension data (post-splice-year API data) |
| `parent_series` | string | Parent series ID (e.g., `S001`) |

### Required Output Fields Per Series (Construction Metadata)

| Field | Type | Description |
|-------|------|-------------|
| `series_id` | string | Series ID |
| `name` | string | Human-readable series name |
| `chapter` | int | Chapter number |
| `splice_year` | int/null | Year where extension data is spliced |
| `extension_api` | string/null | API used for extension (e.g., `FRED`) |
| `extension_series` | string/null | API series ID (e.g., `INDPRO`) |
| `extension_method` | string/null | Splice method used |
| `construction_text` | string | Human-readable narrative of how the series was constructed |

### Output JSON Structure

```json
{
  "generated_by": "generate_subsource_metadata.py",
  "source": "series_registry.json",
  "version": "1.0.0",
  "subsources": {
    "S001A": { "subsource_id": "S001A", "column_name": "S001-A", "..." : "..." },
    "S001B": { "..." : "..." }
  },
  "series_construction": {
    "S001": { "series_id": "S001", "construction_text": "...", "..." : "..." }
  }
}
```

### Deriving `is_construction_member`

A subseries has `is_construction_member = true` if it appears in any `construction` step for its parent series (as `input`, `output`, `match_to`, or in `inputs`/`subseries` arrays). This is determined by scanning the registry's `construction` array.

### Deriving `is_extension`

A subseries has `is_extension = true` if it corresponds to the post-splice-year segment of the final series. Two extension columns exist per extended series:

- **`S###-EXT`** (role: `extension_raw`) — Raw API data in native units from the splice year onward
- **`S###-F`** (role: `extension_reindexed`) — API data re-indexed to match the previous subsource at the splice point, using the formula: `S###-F[t] = prev_subsource[splice_year] * (API[t] / API[splice_year])`

Both columns allow visual verification that the extension faithfully continues the original series. The `-F` column should overlap visually with adjacent subsources at the splice point.

Extension subsource metadata is generated by a project-specific script that reads `series_registry.json` extension blocks (e.g., `generate_shiny_subsources.py`). The general standard name for this output is `SUBSERIES_METADATA.json`.

### Deriving `construction_text`

The generator builds a human-readable narrative by walking the `construction` steps and the `extension` config:

- `load` steps: "{id}: {source_name} ({period})"
- `reindex` steps: "{input} reindexed to {base_year}=100 -> {output}"
- `reindex_to_match` steps: "{input} reindexed to match {match_to} at {at_year} -> {output}"
- `splice` steps: "{input1} + {input2} spliced at {at_year} -> {output}"
- Extension: "Extended via {api} {series_id} ({method} at {splice_year})"

### Validation Against Chopped CSVs

The generator MUST validate that every column in every Chopped CSV has a corresponding entry in the output JSON. Missing entries indicate registry gaps that will cause unlabeled traces in the visualization.

---

## Writer Library

`lib/formats/chopped_writer.py` in the Anu Replicator generates Chopped CSVs:

1. Reads `series_registry.json` for metadata and column IDs
2. Generates Row 1 from registry fields (auto-generated, not hand-written)
3. Generates Row 2 from subseries keys
4. Writes data rows from the processed series data

---

## Catalog Format

`ANU_CHOPPED_CATALOG.json` — machine-readable catalog of all Chopped files:

```json
{
  "version": "2.0",
  "generated": "2026-03-07",
  "files": [
    {
      "filename": "Appendix2_IndustrialProduction.csv",
      "chapter": 2,
      "series_id": "S001",
      "subseries_ids": ["S001-A", "S001-B", "S001-C", "S001-D", "S001", "S001-EXT", "S001-COMBINED"],
      "year_range": [1860, 2025],
      "figures": ["Fig2.1"],
      "format": "time_series",
      "research_entry_count": 4,
      "extension_source": "FRED:INDPRO"
    }
  ]
}
```

---

## Templates

- `templates/ANU_CHOPPED_CATALOG_TEMPLATE.json`

## Acceptance Gates

- [ ] Every Chopped CSV passes V1–V13 validation rules
- [ ] `SUBSERIES_METADATA.json` has an entry for every column in every Chopped CSV
- [ ] Extension columns: every direct level extension has both `-EXT` and `-F` columns (V11)
- [ ] CS columns match naming pattern and have metadata entries with `is_component: true` (V12, V13)
- [ ] Row 1 metadata is auto-generated from registry (not hand-written)
- [ ] `ANU_CHOPPED_CATALOG.json` is regenerated after any new Chopped CSV is written
- [ ] Year column contains integer values, not floats

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every validate or generate action | `{action, target, timestamp, status, rules_passed, rules_failed}` |
| `NARRATIVE.md` | Every validate-all or catalog action | Human-readable summary of validation results and any failing rules |
| `ANU_LEDGER.json` | Catalog regeneration or batch validation | Patch: `chopped_coverage` updated with per-series validation status |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Ingestion** (Stage 3) | Upstream — Chopped CSVs validated during import; IDs use v2.0 notation | `series_registry.json` → Chopped writer reads metadata |
| **Anu Replicator** (Stage 5) | Upstream — P## scripts write Chopped CSVs to `data/final-data/chopped/` | `data_dict` → `chopped_writer.py` → Chopped CSV |
| **Anu Extenbook** (Stage 6b) | Peer — Extenbook Data sheet mirrors Chopped structure with Excel formatting | Chopped column layout → Extenbook Data sheet |
| **Anu Visualize** | Downstream — R Shiny app loads Chopped CSVs; `SUBSERIES_METADATA.json` provides per-column metadata | Chopped CSV + SUBSERIES_METADATA.json → Shiny data pipeline |
| **Anu Review** (Stage 7) | Downstream — D7 Chopped Validation dimension scores format compliance | Validation results → review score |

### Pipeline Context

- **Pipeline Stage**: 6a (OUTPUT — validation)
- **Upstream**: Stage 5 Replication (produces Chopped CSVs)
- **Downstream**: Visualization, Stage 7 Review
- **Adequacy Relevance**: L2 (Series Definition) — validates that chopped column IDs match registry subseries
- **Key Handoff**: Validated Chopped CSVs feed into Shiny data pipeline and Extenbook generation

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Hand-write Row 1 metadata instead of generating from registry | Metadata drifts from registry; incorrect source descriptions in outputs |
| 2 | Use v1.0 column ID notation (no dashes) in new files | Breaks downstream parsing that expects v2.0 dash notation |
| 3 | Omit `-EXT` or `-F` columns for extended series | Visualization can't show extension verification traces |
| 4 | Create SUBSERIES_METADATA.json by hand | Manual entries drift from registry; must be programmatically generated |
| 5 | Skip V10 validation (subsource metadata coverage) | Unlabeled traces in visualization; users can't understand series construction |
| 6 | Put CS columns in separate files from the rate series | Breaks the "same CSV" contract; component view mode won't find them |
| 7 | Use float years (2013.0) instead of integers (2013) | Excel and viz apps display years incorrectly |
| 8 | Skip catalog regeneration after writing new Chopped CSVs | Catalog becomes stale; downstream tools miss new files |

## Data Repository Integration

When a Chopped CSV row sources from a the data repository checkout, include `repository_source_id` in the subsource metadata (separate from Row 2, which contains IDs only). Downstream visualization will link back to `<data-repository>/` for source attribution.

## Version History

- **v1.0** (March 2026) — Initial release
- **v1.1** (March 2026) — Version bump for Anu Framework v6.0
- **v1.2** (March 2026) — Added Subsource Metadata Generation standard (V10), SUBSERIES_METADATA.json specification, construction_text derivation
- **v1.3** (March 2026) — Added S###-F re-indexed extension column convention, V11 extension column validation rule, dual extension column requirement (-EXT + -F), subsource metadata generation standard, re-indexing formula documentation
- **v1.4** (March 2026) — Generalized: replaced project-specific subsource metadata naming with generic pattern; clarified SUBSERIES_METADATA.json as the standard name
- **v1.5** (March 2026) — Added Concurrent Series (CS) column convention for ratio/rate series component data (CS{NNN}-N, CS{NNN}-D), V12/V13 validation rules
- **v2.0** (April 2026) — Version bump for Anu Framework v6.0 compatibility (format unchanged)
- **v3.1** (2026-09-23, Anu Framework v12.4 + workstream 7) — `-F` re-index restricted to direct level series; multi-arm column ids legal (semantics from `role_class`); conflicting duplicate `(series, arm, year)` keys FAIL (never last-wins). Also: `scripts/validate_chopped.py` gains V14 (same Year, different finite value → FAIL, NaN-safe); V4 accepts the v12.4 hyphen-token grammar with S/D/XS/CS prefixes and no longer flags the `Year` index column.
- **v3.0** (May 2026) — Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 6a — OUTPUT), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. Renumbered pipeline stage references to v12.0 scheme. All substantive content preserved.

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

---

*Part of the Anu Framework v12.4 — Comprehensive Data Construction Framework*
