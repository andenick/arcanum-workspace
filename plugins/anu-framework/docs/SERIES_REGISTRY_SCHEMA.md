# Anu Framework `series_registry.json` Schema Specification

**Schema version**: 2.4.0
**Spec version**: 2.0 (May 2026)
**Last updated**: 2026-09-23 (Anu v12.4: multi-arm series — subseries id grammar, `role`/`role_class`, `seams`, period = finite span, recon byte-preservation, purge-ledger exclusion). Prior: 2026-09-05 (Anu v12.3: D/XS canonical prefixes reconciled with anu-ingestion — `AD` legacy; `version` table row 2.3.0; canonical object shape for `series` stated, array dialect tolerated on read; `validation.expected_red` documented for anu-doctor P40b). Prior: 2026-05-19 (v2.3.0 — integrated decisions 0002/0003/0005: validation.reference_values required; extension binary invariant; chopped_format enum)
**Authoritative JSON Schema**: [`../schemas/series_registry.schema.json`](../schemas/series_registry.schema.json)
**Reference implementation**: `<project>/Technical/series_registry.json`

---

## Overview

The `series_registry.json` is the single source of truth for every Anu Framework data project. It is produced by `/anu-ingestion` during Stage 2 of the Anu Pipeline and consumed by every downstream stage and artifact: the L## loaders, the P## processors, Anu Chopped CSVs, Anu Extenbooks, the visualization layer (Shiny/Dash), the Anu Replicator, the Anu Ledger, and the Anu Drive distribution package. Every value that reaches an end user must be traceable through this file.

Until now the registry's shape has been described only informally in `anu-ingestion/SKILL.md` (lines ~80-220) and learned by reading the reference project reference implementation. This document gives the contract a formal name and a machine-readable JSON Schema (Draft 2020-12) so that loaders can validate registries on read, CI can gate registry edits, and new projects can scaffold conformant registries from day one. The schema is intentionally permissive in places (`additionalProperties: true` on most objects) so existing projects continue to parse; required fields and enums are enforced strictly where the contract is settled.

Conventions: series IDs follow the prefix scheme declared in the registry's `prefix_scheme` block. **Canonical prefixes are `D` (Data Series, primary; common project alias `S`) and `XS` ("Extra Series": appendix series and series from other studies), per Series ID Spec v2.2 (`anu-ingestion/SKILL.md`, `docs/rules/anu-framework.md`).** `AD`, `AS` and `ES` are **LEGACY** prefixes — `anu-doctor` P12 rejects them; migrate with the AS/ES→XS recipe in anu-ingestion `migrate-scheme`. The single-letter `D` and two-letter `XS` avoid collision with `anu-architecture`'s eight phase prefixes (S/L/P/V/M/A/O/E). Project-specific prefix extensions are documented per-project in `MIGRATION/PREFIX_SCHEME.md` and declared in the registry's `prefix_scheme` block. Every `XS` entry carries `xs_class: "appendix"|"external_study"` and `xs_attribution`. Validating regex (series id; v12.4 subseries grammar appends any number of hyphen tokens): `^(D|XS|<project_ext>)\d{3,4}(-[A-Za-z0-9][A-Za-z0-9_]*)*$` — see "Subseries id grammar (v12.4)". `anu-doctor` P12 validates conformance. *(Reconciled 2026-09-05, Anu v12.3 plan F1: this paragraph previously named `AD` canonical, contradicting anu-ingestion.)* Figure IDs use the compact `Fig{C}.{N}` form with optional letter suffix (`Fig2.4A`). Source ref IDs are uppercase identifiers (`BEA_1966_LTEG`). Years are integers; periods are `[start, end]` integer pairs. Examples below illustrate the schema; substitute your project's prefix scheme as appropriate.

---

## Top-Level Structure

| Field | Type | Required | Description |
|---|---|---|---|
| `version` | string | yes | Registry schema version. Currently `"2.3.0"` (matches the header of this document; older registries may still carry `"2.1.0"`/`"2.2.0"`). |
| `project` | string | yes | Short project code (used for internal references; not the public-facing slug). |
| `prefix_scheme` | object | yes (v11.0+) | Declares which prefixes the project uses. Canonical: `{"primary": "D", "additional": "XS"}` (`AD` is legacy). Projects may add a third prefix documented in `MIGRATION/PREFIX_SCHEME.md` if their data genuinely requires it (should be rare). |
| `notation` | string | no | Documentation string describing the series-ID notation in use. |
| `generated` | string (date) | no | ISO date `YYYY-MM-DD` the registry was generated. |
| `architecture` | string | no | Free-text framework version label, e.g., `"Anu Framework v12.0"`. |
| `chopped_format` | enum | no (default `"wide"`) | One of `"wide"` or `"long"`. Declares the Anu Chopped CSV layout this project emits. **Wide-form** (canonical default): Row 1 = series-level metadata; Row 2 = column IDs `Year, S###-A, S###-B, ...`; Row 3+ = data. **Long-form**: header row `year, value, subseries_id, source_id, units`; one row per (year, subseries) pair. Long-form is preferred when subseries cardinality varies across years. `anu-doctor P04` is format-aware and reads this field. |
| `drive_config` | object | no (recommended) | Distribution metadata consumed by `/anu-drive`. If absent, `anu-drive` synthesizes from top-level fields; explicit `drive_config` is preferred. |
| `series` | object | yes | Map of series ID -> series object. Property names MUST match the project's declared `prefix_scheme` (canonical: `^(D\d{3}\|XS\d{3,4})$` for series keys; subseries ids follow the v12.4 grammar). **Canonical shape is an object keyed by series ID.** A JSON *array* of series objects (each carrying `series_id`/`id`) is a non-canonical layout found in web-registry and replication-package dialects; `anu-doctor` ≥ v2.8 normalises it on read and reports `_series_layout: list` rather than crashing, and any other shape is reported as `UNSUPPORTED-LAYOUT` (exit 3). New registries MUST use the object form. |
| `figures` | object | no | Map of figure ID -> figure spec. Property names MUST match `^Fig\d+\.\d+[A-Z]?$`. |
| `sources` | object | no | Map of source ref_id -> source descriptor. Property names MUST be uppercase identifiers. |

Top-level skeleton:

```json
{
  "version": "2.2.0",
  "project": "<project-code>",
  "prefix_scheme": {
    "primary": "D",
    "additional": "XS"
  },
  "notation": "{PREFIX}{NNN}-{LETTER} with R:{YYYY} for reindexed display",
  "generated": "2026-MM-DD",
  "drive_config": { "...": "..." },
  "series":   { "D001": { "...": "..." }, "XS1001": { "...": "..." } },
  "figures":  { "Fig2.1": { "...": "..." } },
  "sources":  { "BEA_1966_LTEG": { "...": "..." } },
  "architecture": "Anu Framework v11.0"
}
```

### `drive_config`

Consumed only by `/anu-drive`. Schema:

| Field | Type | Required | Description |
|---|---|---|---|
| `project_title` | string | yes | Full title used in cover sheets and folder names. |
| `drive_version` | string | no | Drive-package version (e.g., `"1.0"`). |
| `author` | object | yes | `{first_name, last_name}`. |
| `institution` | string | no | Author institution. |
| `email` | string | no | Contact email. |
| `original_work` | object | no | `{author, title, year, publisher}` describing the original work being replicated. |
| `repo_url` | string | no | GitHub URL for the matching publication. |
| `license` | string | no | License string, e.g., `"MIT (Code) + CC-BY-4.0 (Data)"`. |

---

## Series Object

Every entry under `series` is one base series. The series must identify its data origin via at least one of `source_file`, `source_series`, or `source_columns`.

### Minimum Required Fields (enforced by anu-doctor P21)

Every series entry MUST contain these fields. Absence is a FAIL-severity issue.

| Field | Type | Constraint |
|---|---|---|
| `name` | string | Non-empty. |
| `chapter` | integer | `>= 0`. Chapter 0 is reserved for framework-derived, cross-cutting, or external analytical series not attributable to a single chapter (e.g., Extra Series using the canonical `XS` prefix, or legacy `AD`/`AS`). |
| `status` | string | Must be a value from the Status Taxonomy (see below). |
| `units` | string | Non-empty. Series-level units; subseries may override. |
| `content_type` | string | One of: `time_series`, `cross_sectional`, `theoretical`, `derived`. |
| `year_range` | `[int, int]` | Required when `content_type` is `time_series` or `derived`. |
| `subseries` | object | Must be present. May be `{}` only for tier-2 input tables that declare a `subseries_note`. |
| `figures` | array of string | Figure IDs that depend on this series. May be empty for tier-2 input tables. |
| `validation` | object | Reference values and expected ranges. |

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes | Human-readable name. |
| `chapter` | integer | yes | Chapter number in the underlying work. `0` = cross-cutting / analytical / additional series not tied to a specific chapter. |
| `figures` | array of string | yes | Figure IDs that depend on this series. May be empty for tier-2 input tables. |
| `tier` | integer (1 or 2) | no | Two-tier classification (see Tiers below). Absent or `1` for analytical series; `2` for raw input tables. |
| `source_file` | string | conditional | Path to source CSV under the Chopped root. |
| `source_series` | string or array | conditional | Parent series ID(s) for composite series. |
| `source_columns` | object | conditional | Map of logical role -> parent subseries column ID. |
| `year_range` | `[int, int]` | conditional | Series lifetime. **Required** when `content_type` is `time_series` or `derived`. |
| `data_type` | string | no | Content classification (see Enums). |
| `content_type` | string | yes | Framework content classification. One of: `time_series`, `cross_sectional`, `theoretical`, `derived`. |
| `units` | string | yes | Series-level units (subseries may override). |
| `status` | string | yes | Pipeline status from the Status Taxonomy (see below). |
| `description` | string | no | One-line description. |
| `subseries_note` | string | no | Free-text used when `subseries` is empty (typical for wide tier-2 tables). |
| `subseries` | object | yes | Map of subseries ID -> subseries object. May be empty for wide tier-2 tables. |
| `construction` | array | no | Ordered construction steps. |
| `construction_steps` | array | no | Legacy/free-text variant. |
| `extension` | object or null | yes | Modern-API extension config, or **explicitly `null`** if not extended. See the **Extension Binary Invariant** under the Extension Object section. |
| `validation` | object | yes | Reference values and expected ranges. |
| `concurrent_series` | object | no | Numerator/denominator components for ratio series. |
| `proxy` | boolean | no | True if extension uses a proxy. Requires `proxy_justification`. |
| `proxy_justification` | string | conditional | Required when `proxy=true`. |
| `viz_column` / `shiny_column` | string | no | Visualization column name. |
| `source_refs` | array of string | no | Top-level `sources` keys. |
| `kb_references` | array of string | no | Knowledge Base anchors. |
| `decision_refs`, `assumption_refs` | array of string | no | Cross-references into research JSONs. |
| `index_axis` | string | no | For `cross_sectional` series: dimension name (e.g., `"industry"`). |
| `catalog_id` | string | no | Cross-reference to external catalog. |

Example series header (the reference project `S001`, lines 25-31):

```json
"S001": {
  "name": "US Industrial Production Index",
  "chapter": 2,
  "figures": ["Fig2.1"],
  "source_file": "ch02/Appendix2_IndustrialProduction.csv",
  "year_range": [1860, 2025],
  "data_type": "time_series"
}
```

### Tier patterns

Three patterns produce a valid series object:

1. **Tier-1 single-source analytical** — `source_file` + `construction` + optional `extension`. Example: `S001`.
2. **Tier-1 composite** — `source_series` (array of parent IDs) and/or `source_columns` instead of `source_file`. Example: `S027` (lines 3188-3300) reads from `S013` via `source_columns`.
3. **Tier-2 input table** — `"tier": 2`, `source_file`, minimal `construction` (`load` only), `subseries` often empty plus a `subseries_note`. Example: `S206` (line 1377).

---

## Subseries Object

Property keys under `subseries` must be valid subseries IDs (e.g., `S001-A`, `S001-EXT`, `S001-COMBINED`). Each subseries documents one column of source or derived data.

### Subseries Suffix Convention

| Suffix | Semantic | Cardinality |
|---|---|---|
| `-A` through `-Z` | Source data components, intermediate transforms, reindexed variants. Letter assignment is sequential per series. | 0..26 per series |
| `-EXT` | Extension data from a modern API. Must match `extension.output_subseries` when the series has an `extension` block. | 0..1 per series |
| `-COMBINED` | Final spliced series combining book-period and extension data. Must match `extension.combined_subseries`. | 0..1 per series |

`-B` is a **regular component letter**, not a synonym for `-EXT`. Legacy projects that used `-B` for extension data must migrate to `-EXT` via `/anu-ingestion migrate-ids`.

**Subseries id grammar (v12.4, 2026-09-23).** The v12.3 regex `^{PREFIX}\d{3,4}(-[A-Z]|-EXT|-COMBINED)?$` is **superseded** by
`^{PREFIX}\d{3,4}(-[A-Za-z0-9][A-Za-z0-9_]*)*$` — any sequence of hyphen-separated alphanumeric/underscore tokens. Measured reason: a multi-arm rebuild legitimately needs ids such as `S1401-A-CUR`, `S1401-B-RECON`, `S502-RECON-COMBINED`, `S506-VAR-FROZEN77`, `S504-PRINTED-A`, `S1507-pi-prime-COMBINED` (398 of 719 subseries in the reference rebuild golden registries failed the old regex, all of them valid arms). **Arm semantics are never read from the suffix** — they are read from `role_class` (below), exactly as anu-extension 4.2 made extension detection field-based. Ids containing any other character (e.g. `/`) remain non-conforming (anu-doctor P22 WARN).

### Arm roles (`role`, `role_class`) — v12.4

A series may carry several **arms** — alternative constructions of the same named quantity over different spans, sources or definitions. Each subseries MAY carry a free-text `role` (project vocabulary) and SHOULD carry a controlled `role_class`:

| `role_class` | Meaning |
|---|---|
| `book` | The source-of-record arm over the author's own period (the book / appendix / workbook column). Frozen: values change only by a page-image-proven transcription correction registered as a divergence. |
| `book_printed` | The printed cells themselves, kept beside a `book` arm that was derived or interpolated. |
| `current` | A construction on current public sources over *its own* span, on the author's concept, never joined to the book arm. |
| `extension` | A continuation of the book arm past its last year, chained or re-measured at a declared seam. |
| `extension_proxy` | An extension on a proxy source (`proxy: true` + `proxy_justification` required). |
| `combined` | A presentation arm joining two or more arms; every join is a declared seam. Formula consumers never read a `combined` arm (they read its components). |
| `recon` | A superseded arm preserved **byte-for-byte** when a new primary replaced it (adoption pattern). |
| `legacy` | As `recon`, used when a `-RECON` id already exists. |
| `variant` | A named methodological alternative (sensitivity); never a primary. |
| `modelled` | A model output, not an observation (`modelled_variant__not_observed…` class). |
| `derived` | Arithmetic on other arms of the same series (smoothing, reindex, ratio of arms). |
| `component` | An input column (numerator, denominator, operand) carried for transparency. |
| `overlay` / `theoretical` | Reference curves and theoretical constructs (never extended). |

### Series `seams` block — v12.4

Every join between arms is declared at series level: `seams: [{year, left_arm, right_arm, kind, measured_step, div_id, note}]` with `kind` ∈ `basis | vintage | concept | classification | splice | declared_gap`. A seam is **measured, never smoothed**; `measured_step` is the relative step on overlapping/adjacent observations; when `|measured_step|` exceeds the anu-extension splice-continuity threshold (`max(3σ, 5%)`), `div_id` names the DIVERGENCE_REGISTER entry. A `declared_gap` seam (e.g. 1990–1997 with no accepted bridge) is measured *across* the gap, never skipped. Machine form: `series_registry.schema.json` `$defs/series.properties.seams`.

### Period = finite span — v12.4

A subseries `period` MUST equal the first and last year that carry a finite value in the shipped chopped file — in **both** directions: declaring years the data lacks and shipping years the period omits are both defects (anu-doctor P29/P29b bidirectional from doctor 2.13). A rebuild's census recomputes periods from finite cells (`anu-extension/scripts/census_arms.py`), never from headers.

Every non-empty subseries entry MUST have the following CRITICAL fields: `name` (non-empty string), `period` (`[int, int]`), and `units` (non-empty string). Absence of any CRITICAL field is a FAIL in anu-doctor P22.

| Field | Type | Required | Criticality | Description |
|---|---|---|---|---|
| `name` | string | yes | CRITICAL | Descriptive name. Empty/null breaks viz trace labels. |
| `source` | string or null | yes | required | Original source citation; `null` if derived. |
| `period` | `[int, int]` | yes | CRITICAL | Year range. |
| `units` | string | yes | CRITICAL | Units, e.g., `"Index 1958=100"`. |
| `is_reindexed` | boolean | yes | required | Whether this is a reindexed version of another subseries. |
| `derived_from` | string or null | recommended | required | Parent subseries ID or `"A+B"` notation. |
| `transform` | object or null | recommended | required | Transform spec when derived. |
| `color` | string | recommended | recommended | Hex color for plotting. |
| `api` | string or null | no | optional | API source name if applicable. |
| `loading_script` | string | conditional | required when raw | `L##` script ID. |
| `processing_script` | string | conditional | required when derived | `P##` script ID. |
| `is_extension` | boolean | no | optional | True for the `-EXT` subseries. |
| `reindex_base_year` | integer or null | no | optional | Base year when `is_reindexed=true`. |
| `source_refs` | array of string | no | optional | Top-level `sources` keys. |
| `viz_column` / `shiny_column` | string | no | optional | Per-subseries viz column name. |
| `confidence` | enum | no | optional | `"high" | "medium" | "low"`. |
| `note` | string | no | optional | Free-text note (e.g., "intentionally skipped"). |
| `role` | string | no | recommended (multi-arm series) | Free-text arm role in the project's vocabulary (v12.4). |
| `role_class` | enum | no | recommended (multi-arm series) | Controlled arm class — see "Arm roles" below (v12.4). |

CRITICAL fields are required for correct visualization. Anu Chopped v1.2 emits warnings when any are missing.

Example subseries (the reference project `S001-B`, lines 57-79):

```json
"S001-B": {
  "name": "S001-A reindexed to 1958=100",
  "source": null,
  "period": [1860, 1918],
  "units": "Index 1958=100",
  "api": null,
  "is_reindexed": true,
  "reindex_base_year": 1958,
  "derived_from": "S001-A",
  "transform": {
    "type": "reindex",
    "input": "S001-A",
    "base_year": 1958,
    "formula": "S001-B[t] = S001-A[t] * (100 / S001-A[1958])"
  },
  "color": "#1f77b4",
  "processing_script": "P01",
  "source_refs": [],
  "confidence": "high"
}
```

### Subseries `transform` block

Required when `derived_from` is non-null. The `type` field carries one of:

| `type` | Required parameters | Meaning |
|---|---|---|
| `reindex` | `input`, `base_year`, `formula` | Rebase to `base_year` = 100. |
| `reindex_to_match` | `input`, `match_to`, `at_year`, `formula` | Scale `input` so it equals `match_to` at `at_year`. |
| `splice` | `inputs`, `at_year`, `formula` | Combine two subseries at a join year. |
| `calculated` | `inputs`, `formula` | General computation; documentation in `formula`. |
| `ratio` | `formula` | Ratio of two inputs. |
| `complement` | `formula` | Algebraic complement, e.g., `1 - x`. |
| `fitted_curve` | `formula` | Fitted analytical curve. |
| `annual_average` | `input`, `frequency` | Aggregate sub-annual to annual. |
| `deflate` | `input`, `deflator`, `base_year` | Real-deflation transform. |

---

## Construction Steps

`construction` is an ordered array of step objects executed by the P## processor. Each step has an integer `step` ordinal and a string `op`. Required additional parameters vary by `op`.

Generic shape:

```json
{ "step": 1, "op": "load", "subseries": ["S001-A"], "desc": "Load BEA LTEG TA15 data" }
```

### `op: "load"`
Load a source CSV column or columns into a subseries.

| Field | Required | Notes |
|---|---|---|
| `subseries` | yes | Array of subseries IDs to load. |
| `desc` | recommended | Human-readable summary. |
| `source` | no | Override `source_file` for this step. |

### `op: "reindex"`
Rebase a subseries to a new base year.

| Field | Required | Notes |
|---|---|---|
| `input` | yes | Source subseries ID. |
| `output` | yes | Output subseries ID. |
| `base_year` | yes | Year to set = 100. |

### `op: "reindex_to_match"`
Scale one subseries to equal another at a chosen year.

| Field | Required | Notes |
|---|---|---|
| `input` | yes | Subseries to be rescaled. |
| `match_to` | yes | Subseries whose level to match. |
| `at_year` | yes | Year at which the two should equal. |
| `output` | yes | Output subseries ID. |

### `op: "splice"`
Join two subseries at a year.

| Field | Required | Notes |
|---|---|---|
| `inputs` | yes | `[before_subseries, after_subseries]`. |
| `at_year` | yes | Join year. |
| `output` | yes | Output subseries ID. |
| `method` | no | E.g., `"use_second_from_splice_year"`. |

### `op: "calculate"`
General-purpose calculation step. `formula` lives in the `transform` block of the output subseries.

| Field | Required | Notes |
|---|---|---|
| `inputs` | yes | Input subseries IDs. |
| `output` | yes | Output subseries ID. |
| `desc` | recommended | What is computed. |

### `op: "rescale"`
Apply a linear/scalar rescaling. Same shape as `calculate`.

### `op: "extract"`
Used by composite series (`source_series`-pattern) to pull specific columns from a parent series.

| Field | Required | Notes |
|---|---|---|
| `input` | yes | Parent series ID (e.g., `"S013"`). |
| `columns` | yes | Array of parent subseries IDs to extract. |

### `op: "extend"`
Marker step indicating that extension columns are merged in (typically when `extension.pre_computed=true`). Documented via `desc`.

### `op: "verify"`
Run reference-value checks defined in `validation`. No parameters.

### `op: "transpose"`
Reshape a wide cross-sectional table into long format. No parameters required.

### `op: "output"`
Terminal step that writes a final artifact.

| Field | Required | Notes |
|---|---|---|
| `output` | yes | Output filename. |

### `op: "normal_capacity"`
Capacity-adjusted derivation used in figure-level transforms (see the reference project `Fig6.5/6.6`).

### `op: "aggregate"`, `op: "combine"`
Reserved for future aggregation/combination semantics. Use `calculate` until a project requires distinguishing them.

A multi-step `construction` example (the reference project `S001`, lines 125-167):

```json
"construction": [
  { "step": 1, "op": "load", "subseries": ["S001-A"], "desc": "Load BEA LTEG TA15" },
  { "step": 2, "op": "reindex", "input": "S001-A", "output": "S001-B", "base_year": 1958 },
  { "step": 3, "op": "load", "subseries": ["S001-C"], "desc": "Load FRB G-17 (1919-2010)" },
  { "step": 4, "op": "reindex_to_match", "input": "S001-C", "match_to": "S001-B", "at_year": 1919, "output": "S001-D" },
  { "step": 5, "op": "splice", "inputs": ["S001-B", "S001-D"], "at_year": 1919, "output": "S001",
    "method": "use_second_from_splice_year" }
]
```

---

## Extension Object

The `extension` block on a series declares how the original series is carried forward using a modern API. `/anu-extension` consumes it to produce the EPR (Extension Provenance Record) at `Technical/docs/series/S###_EPR.md`. Set to `null` when no extension is planned.

| Field | Type | Required | Description |
|---|---|---|---|
| `api` | string | yes | API/agency identifier (`FRED`, `BEA`, `BLS`, `MeasuringWorth`, `OECD`, `IMF`, ...). |
| `api_series_id` | string | yes if scripted | Native API series identifier. |
| `frequency` | enum | yes if scripted | `annual` \| `quarterly` \| `monthly` \| `daily` \| `weekly`. |
| `aggregation` | enum or null | yes | `annual_average` \| `annual_sum` \| `end_of_period` \| `start_of_period` \| `null`. |
| `splice_year` | integer | yes | Year at which extension takes over. |
| `splice_method` | enum | yes | `growth_rate` \| `direct` \| `level` \| `ratio`. |
| `output_subseries` | string | yes | Subseries ID for the extension (matches `^{parent}-EXT$`, prefix-agnostic — see the general SID regex above). |
| `combined_subseries` | string | yes | Subseries ID for the spliced output (matches `^{parent}-COMBINED$`, prefix-agnostic). |
| `reindexed_subseries` | string | no | Optional reindex-to-match subseries ID. |
| `vintage_policy` | enum | yes | `latest` \| `specific` \| `alfred`. |
| `alfred_date` | string (date) | conditional | Required when `vintage_policy="alfred"`. |
| `last_pulled` | string (date) | recommended | ISO date of last successful pull. |
| `manual_download` | boolean | no | True if extension data is fetched by hand. |
| `pre_computed` | boolean | no | True if extension is pre-merged into source CSV upstream. |
| `tables` | array | no | Agency table IDs when `pre_computed=true`. |
| `note` | string | no | Free-text rationale. |
| `provenance` | object | yes | EPR provenance block (see below). |

Provenance sub-object (mandatory fields):

| Field | Description |
|---|---|
| `shaikh_source` | Original source citation in the underlying work. |
| `shaikh_appendix_ref` | Appendix/figure cross-reference. |
| `extension_source` | Modern source name. |
| `extension_url` | Modern source URL. |
| `conceptual_continuity` | Why the extension measures the same concept. |
| `vintage_note` | Notes about base-year/vintage differences. |

Example extension (the reference project `S001`, lines 169-189):

```json
"extension": {
  "api": "FRED",
  "api_series_id": "INDPRO",
  "frequency": "monthly",
  "aggregation": "annual_average",
  "splice_year": 2010,
  "splice_method": "growth_rate",
  "output_subseries": "S001-EXT",
  "combined_subseries": "S001-COMBINED",
  "vintage_policy": "latest",
  "last_pulled": "2026-05-04",
  "reindexed_subseries": "S001-F",
  "provenance": {
    "shaikh_source": "BEA (1966, table A15) + FRB G-17",
    "shaikh_appendix_ref": "Appendix 2.1, Fig 2.1",
    "extension_source": "FRED INDPRO",
    "extension_url": "https://fred.stlouisfed.org/series/INDPRO",
    "conceptual_continuity": "Same underlying FRB G.17 Industrial Production Index",
    "vintage_note": "FRED base 2017=100; growth-rate splice eliminates base dependency"
  }
}
```

EPR location convention: the EPR markdown is written to `Technical/docs/series/S###_EPR.md` and bundled into the Replicator at `data/user-inputs/EPR/`. The `provenance` block is the canonical input.

### Extension Binary Invariant

**A series is either extended or not.** The `extension` object is the single authoritative descriptor of that state. There is no "alternative channel" pattern (no `via_subseries: true`, no implicit extension by naming convention).

**Detection is on REGISTRY FIELDS, not subseries ID name suffixes** (anu-extension v4.2). A series is treated as extended if **any** of: (a) `series.extension` is non-null (`!= null`, `!= {}`); (b) `series.year_range_extension` is populated (non-null / non-empty); (c) any subseries carries a `role` starting `extension_` (`extension_raw`, `extension_reindexed`). anu-doctor P36 keys on these field signals — **never** on `-EXT`/`-COMBINED`/`-F`/`-ext` suffix matching, which is case-sensitive and silently misses lettered/lowercase extension-column conventions. (VINTAGE_MANIFEST `pinned_fetch_active:true` is a corroborating live-API signal, not the primary trigger.)

| When | `extension` value | Required co-state | Forbidden co-state |
|------|-------------------|-------------------|---------------------|
| Extended (any field signal a/b/c present) | object carrying the full extension block (`api`, `api_series_id`, `frequency`, `aggregation`, `splice_year`, `splice_method`, `output_subseries`, `combined_subseries`, `vintage_policy`, `provenance{...}`). **anu-doctor P36 hard-gates the subset** `api` / `splice_year` / `splice_method` / `provenance` / `output_subseries` / `combined_subseries`; the remaining fields are required by this spec but not P36-enforced. | `series.status` ∈ {`validated_book_and_extension`, `validated_book_and_extension_partial`}; extension subseries carry `role: extension_raw` / `role: extension_reindexed`; EPR exists at `docs/series/{sid}_EPR.md` with all 6 provenance fields populated | — |
| Not extended | **`null`** | `series.status` ∈ {`book_period_validated`, `study_complete`, `data_unavailable`, `pending:<dep>`, `book_period_partial:<reason>`} | No populated `year_range_extension`; no subseries with an `extension_*` role; no EPR file |

**External-study exemption** (`xs_class: external_study`): such a series MAY carry a non-null `extension` block describing the **source study's own** extension/provenance rather than a this-project temporal extension. It MUST set `extension.performed_by`:
- `"source_study"` → block documents the external study's extension; the series has no this-project extension and MAY keep `status: study_complete`; **exempt** from the Extended-row co-state requirements (validated_book_and_extension status, this-project EPR, extension-role subseries). Resolves the `study_complete`-requires-EPR (canonical input = `provenance` block) vs binary-invariant-forbids-non-null-`extension` self-contradiction.
- `"this_project"` → this project performed the extension; full Extended-row requirements apply.
`performed_by` is required whenever an `external_study` series has a non-null `extension` (absent ⇒ P36 WARN, default-interpret `source_study`). Non-`external_study` series are implicitly `this_project`.

`anu-doctor P36` (FAIL) enforces the invariant: if any extension field signal is present then the `extension` block must be non-null and complete and the status must be an extended status (unless the external-study `source_study` exemption applies); if `extension: null` then no `year_range_extension`/`extension_*`-role subseries. Detection + test cases: `tools/SERIES_REGISTRY_SCHEMA.md`.

---

## Validation Object

Drives the post-construction validator and the anu-review D8 dimension. **Every series MUST carry `validation.reference_values` and `validation.tolerance` in the registry.** The round-trip-vs-XLSX pattern (V03 reading the book workbook at runtime) is operationally fine but does **not** substitute for the registry-side audit-trail field. `anu-doctor P32` (FAIL) enforces that V03 hardcoded benchmarks and registry `reference_values` agree.

| Field | Type | Required | Description |
|---|---|---|---|
| `reference_values` | object or array | yes | Year-keyed values for assertion checks. |
| `expected_red` | object or array | recommended (anu-doctor P40b, v12.3) | Declares how the series' V03 validator is proven non-vacuous: `{"perturbation": "shuffle"\|"negate"\|"scale", "factor": 2.0, "target": "<data file or subseries>", "input_arg": "--input", "input_env": "<ENV_VAR>"}`. anu-doctor runs the validator on a perturbed scratch copy of the named input (seed 20260905) and FAILs the series if the validator still passes. Absent ⇒ WARN "no expected-red case declared" (migration tier). Alternatives: `tests/expected_red_<sid>.py` (recorded, not executed) or a `mutation_check.py` matrix covering the sid. |
| `expected_range` | `[number, number]` | yes | Hard min/max bounds for the constructed series. |
| `tolerance` | number | yes | Relative tolerance for `reference_values` (canonical default 0.01 = 1%). |
| `round_trip_against` | string | no | Optional supplementary field naming a book workbook path (e.g., `"Inputs/Book/Tables/Table2.1.xlsx"`) — declares the round-trip lineage; does not substitute for `reference_values`. |
| `target_end_year` | integer or null | no | Required end-year after extension. |
| `row_count` | object | no | For `cross_sectional` series: `{expected, tolerance}`. |
| `note` | string | no | Free-text. |
| `anchor_class` | string | recommended (v12.4) | What kind of anchor `reference_values` is — `printed_independent` (cells read from the printed page image / text layer, keyed by table, row and column label), `author_workbook` (author-supplied workbook cells keyed by header name), `tautological` (values copied from or produced by the pipeline being validated — **never** an independent anchor), `none_registered` (no independent anchor exists; recorded honestly, never back-filled). Scored by anu-adequacy L5; read by anu-doctor P40 (`tautological` cancels the anchor exemption) and P40b (`none_registered` = honest census; other values WARN). The doctor folds `-` to `_` and reads any `none…` value (e.g. `none__<reason>`) as `none_registered`. |
| `anchor_keys` | array of string | recommended with `author_workbook` (v12.4) | One key per anchor cell, `workbook!sheet!column!year` — name-keyed, case-sensitive header, row-aligned year column (anu-research Workbook Anchors; `scripts/workbook_anchor.py`). |
| `anchor_reconciliation` | object | recommended with printed/workbook anchors (v12.4) | Two-reader reconciliation result: `{"cells": n, "reconciled": n, "unexplained": 0}` — two blind reads by different readers, 0 unexplained disagreements (anu-adequacy L5). An anchor set with `unexplained > 0` scores as if absent. |
| `reference_values_by_subseries` | object | no (v12.4) | Per-arm reference cells `{arm_id: {year: value}}` for a multi-arm series. anu-doctor P09b compares each arm's own finite max against its own reference cells. Reference cells are **samples**, not bounds. |
| `reference_subseries` | string or array | no (v12.4) | The arm(s) `reference_values` belongs to when it is not the series' primary arm (P09b). |
| `tolerance_justification` | string | required when the relative tolerance > 0.10 (v12.4, P57) | Why a loose tolerance is acceptable. Relative-tolerance precedence the doctor reads: `tolerance_rel` > `rel_tol` > numeric `tolerance` > `tolerances.rel`. Code tolerances must never be looser than the declared one. |
| `waivers` / `waived_years` / `known_divergence_years` / `exempt_years` | array or object | no (v12.4, P53) | A waiver must carry a bound key — `*_bound`, `max_abs`, `max_rel`, `max_change`, `tolerance`, `limit` or `expires`. An unbounded waiver is a FAIL (a V03 PASS that exercised nothing). |

Per-subseries (v12.4): `subseries[arm].source_table_max` (number) is the declared **maximum** of the arm's source table; P09b uses it as that arm's reference max (falling back to the entry-level value).

`reference_values` may take either of two forms:

**Object form** (used throughout the reference project for time-series):
```json
"reference_values": {
  "1860": 1.636761,
  "1924": 30.131291,
  "2026": 504.014601
}
```

**Array form** (also valid; useful for explicit per-row tolerance):
```json
"reference_values": [
  {"year": 1860, "expected": 1.636761, "tolerance": 0.01},
  {"year": 2026, "expected": 504.014601, "tolerance": 0.05}
]
```

Full example (the reference project `S001`, lines 190-210):

```json
"validation": {
  "reference_values": { "1860": 1.636761, "2026": 504.014601 },
  "expected_range": [0, 600],
  "target_end_year": 2025
}
```

---

## Concurrent Series (`concurrent_series`)

When a series is a ratio/rate (`r = N / D`), the `concurrent_series` block defines the level-data numerator(s) and denominator(s). Keys match `^CS\d{3}(-[A-Z][0-9]?)?$` and the CS number mirrors the parent series number (`S026` -> `CS026-N`, `CS026-D`).

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes | Human-readable component name. |
| `source_table` | string | yes | Series ID of the source table (e.g., `"S208"`). |
| `source_column` | string | yes | Subseries column ID in that table. |
| `combined_column` | string | no | Spliced/extended column ID. |
| `component_type` | enum | yes | `"numerator"` or `"denominator"`. |
| `units` | string | yes | Component units. |
| `formula_role` | string | no | One-line description of the role in the parent formula. |

Multi-part ratios use suffixes `-N2`, `-D2`, etc. Example (the reference project `S026`, lines 3143-3180):

```json
"concurrent_series": {
  "CS026-N": {
    "name": "Corporate Profits (Pcorp)",
    "source_table": "S208",
    "source_column": "S208AE",
    "combined_column": "S208AE_COMBINED",
    "component_type": "numerator",
    "units": "$billions",
    "formula_role": "Numerator of rcorp = Pcorp / KNCcorp(-1)"
  },
  "CS026-D": { "...": "..." }
}
```

Processing scripts must extract CS columns into `data_dict` and Anu Chopped writers include them in the chopped CSV.

---

## Figures Block

The top-level `figures` map (keys `Fig{C}.{N}[A-Z]?`) describes each visualization's data binding.

| Field | Type | Required | Description |
|---|---|---|---|
| `chapter` | integer | yes | Chapter number. |
| `page` | integer | no | Page in the underlying work. |
| `caption` | string | yes | Figure caption. |
| `type` | enum | no | `time_series` \| `cross_sectional` \| `scatter` \| `scatter_plot` \| `bar_chart` \| `line_chart` \| `grouped_bar_chart` \| `distribution` \| `theoretical`. |
| `y_scale` | enum | no | `linear` \| `log` \| `logarithmic`. |
| `columns` | object | yes | Map of role -> `{series, subseries, label}`. |
| `axes` | object | no | `{x: {label, range}, y: {label, scale, range, format}}`. |
| `transforms` | array | no | Figure-level transforms (e.g., `normal_capacity`). |
| `source_file` | string | no | Override source CSV for cross-sectional figures. |

Example (the reference project `Fig2.1`, lines 12389-12415):

```json
"Fig2.1": {
  "chapter": 2,
  "page": 57,
  "caption": "US Industrial Production Index, 1860-2010",
  "type": "time_series",
  "y_scale": "log",
  "columns": {
    "IndProd": { "series": "S001", "label": "Industrial Production Index" }
  },
  "axes": {
    "x": { "label": "Year", "range": [1860, 2010] },
    "y": { "label": "Index", "scale": "logarithmic" }
  },
  "transforms": []
}
```

---

## Sources Block

The top-level `sources` map records every primary or secondary source cited by `source_refs` arrays elsewhere in the registry. Key must equal the entry's `ref_id`.

| Field | Type | Required | Description |
|---|---|---|---|
| `ref_id` | string | yes | Equal to map key. |
| `type` | enum | yes | `government_publication` \| `journal_article` \| `book` \| `database` \| `dataset` \| `working_paper` \| `press_release` \| `other`. |
| `author` | string | recommended | Author or institution. |
| `title` | string | recommended | Title. |
| `year` | integer or null | no | Publication year. |
| `publisher` | string | no | Publisher. |
| `note` | string | no | Pin-cite / table reference. |
| `url` | string | no | Canonical URL. |

Example (the reference project `BEA_1966_LTEG`, lines 15214-15223):

```json
"BEA_1966_LTEG": {
  "ref_id": "BEA_1966_LTEG",
  "type": "government_publication",
  "author": "Bureau of Economic Analysis",
  "title": "Long Term Economic Growth, 1860-1970",
  "note": "BEA LTEG 1860-1970, TA15 p.185",
  "year": 1966,
  "publisher": "U.S. Department of Commerce",
  "url": "https://fraser.stlouisfed.org/title/long-term-economic-growth-1860-1970-5494"
}
```

---

## Status Taxonomy

The `status` field on every series tracks its position in the data pipeline. Each status implies a set of required artifacts.

| Status | Meaning | Required Artifacts | EPR Required? |
|---|---|---|---|
| `data_unavailable` | No data exists for this series | DPR only | No |
| `data_available` | Raw data identified, not yet loaded | DPR | No |
| `loaded` | L01 loader exists and runs | DPR, L01 | No |
| `book_period_validated` | V03 validator passes for book period | DPR, L01, P02, V03 | No |
| `book_period_partial:{reason}` | Partial book data (e.g., `1948_1961`) | DPR, L01, P02, V03 | No |
| `validated_book_and_extension` | Book + extension data validated | DPR, EPR, L01, P02, V03 | **Yes** |
| `validated_book_and_extension_partial` | Extension exists but incomplete | DPR, EPR, L01, P02, V03 | **Yes** |
| `study_complete` | External/additional series fully validated, no temporal extension needed | DPR, EPR, L01, P02, V03 | **Yes** (documents why no extension) |
| `benchmark_only_matrix_derived` | Calculated from matrix/benchmark data | DPR, P02, V03 | No |
| `extension_methodology_documented` | EPR written but extension not yet run | DPR, EPR | No |
| `pending:{dependency}` | Blocked on upstream series | DPR | No |

The `study_complete` status is for series that are fully validated but have no temporal extension -- they are complete as-is (e.g., cross-study comparisons, external study replications). It requires an EPR that documents why no extension is needed, but does NOT imply `-EXT`/`-COMBINED` subseries exist. `anu-doctor` P13 treats it as valid.

---

## Computed Fields (Not Stored in Registry)

### `extension_status` Derivation Rule

`extension_status` is a display-friendly classification used by visualization applications and quality checkers. It is **never stored** in the registry -- it is derived at runtime from `status` and `extension`. Every consumer (data loaders, quality checkers, ledger writers) MUST implement this same derivation. A canonical implementation lives in `lib/anu_registry_utils.py`.

```
DERIVATION RULE (extension_status):
  status contains "validated_book_and_extension" AND extension != null  -> "extended"
  extension != null AND status == "book_period_validated"               -> "extended"
  status == "book_period_validated" AND extension == null               -> "verified"
  status contains "partial"                                             -> "partial"
  status == "benchmark_only_matrix_derived"                             -> "calculated"
  status == "data_unavailable"                                          -> "not_applicable"
  status == "study_complete"                                            -> "study_complete"
  otherwise                                                             -> "conceptual"
```

---

## Enumerations

| Enum | Allowed values | Notes |
|---|---|---|
| `data_type` (series) | `time_series`, `cross_sectional`, `cross_sectional_panel`, `panel`, `quarterly`, `quarterly_annualised`, `mixed`, `placeholder`, `theoretical`, `derived` | Pipeline gating: only `time_series` flows through extension. |
| `content_type` (series, framework-rules alias) | `time_series`, `cross_sectional`, `theoretical`, `derived` | Recorded in `docs/rules/anu-framework.md`. |
| `tier` | `1`, `2` | 1 = composite analytical; 2 = raw input table. |
| `confidence` (subseries) | `high`, `medium`, `low` | Used by anu-review D9. |
| `transform.type` | `reindex`, `reindex_to_match`, `splice`, `calculated`, `ratio`, `complement`, `fitted_curve`, `annual_average`, `deflate` | Some projects also use `combined`; emit `calculated` instead. |
| `construction[].op` | `load`, `reindex`, `reindex_to_match`, `splice`, `calculate`, `rescale`, `extract`, `extend`, `verify`, `transpose`, `output`, `normal_capacity`, `aggregate`, `combine` | `aggregate`/`combine` reserved; prefer `calculate`. |
| `extension.frequency` | `annual`, `quarterly`, `monthly`, `daily`, `weekly` | |
| `extension.aggregation` | `annual_average`, `annual_sum`, `end_of_period`, `start_of_period`, `null` | `null` when source is already annual. |
| `extension.splice_method` | `growth_rate`, `direct`, `level`, `ratio` | `growth_rate` is the default; only valid when the original was itself directly observed (see `anu-framework.md` "No Lazy Splices"). |
| `extension.vintage_policy` | `latest`, `specific`, `alfred` | |
| `concurrent_series_component.component_type` | `numerator`, `denominator` | |
| `figure.type` | `time_series`, `cross_sectional`, `scatter`, `scatter_plot`, `bar_chart`, `line_chart`, `grouped_bar_chart`, `distribution`, `theoretical` | |
| `figure.y_scale` | `linear`, `log`, `logarithmic` | `log` and `logarithmic` are accepted aliases. |
| `source.type` | `government_publication`, `journal_article`, `book`, `database`, `dataset`, `working_paper`, `press_release`, `other` | |

### Review-score / certification levels

The registry itself does not currently carry a per-series `review_score`. Quality scoring lives in the anu-review artifacts and the Anu Ledger. When future versions surface a certification field, the canonical levels are:

| Level | Meaning |
|---|---|
| `gold` | All 13 anu-review dimensions pass; KB-verified. |
| `silver` | D1-D8 pass; data authenticity verified; minor doc gaps. |
| `bronze` | Constructed and validated; documentation incomplete. |
| `provisional` | Constructed but unverified against source. |
| `data_unavailable` | No data; series marked as unavailable per anu-framework rule. |

---

## Required Cross-Field Invariants

Validators SHOULD enforce these beyond the JSON Schema:

1. Every subseries ID under `series[X].subseries` MUST start with the parent series ID and a dash, or equal the parent ID exactly (for the base output column).
2. Every `extension.output_subseries` MUST match `^{parent}-EXT$`; every `extension.combined_subseries` MUST match `^{parent}-COMBINED$`.
3. Every value in a `source_refs` array MUST be a key in the top-level `sources` block.
4. Every `figures[]` entry on a series MUST be a key in the top-level `figures` block (when `figures` is present).
5. When `proxy = true`, `proxy_justification` MUST be a non-empty string.
6. When `extension` is non-null, `data_type` MUST be `time_series` (extensions do not apply to cross-sectional or theoretical series).
7. When `derived_from` is non-null, `transform` MUST be non-null and `transform.type` MUST be set.
8. Every subseries MUST have non-null `name`, `period`, and `units` (CRITICAL fields). The Anu Chopped `SUBSERIES_METADATA.json` generator emits warnings for any null.
9. Every series MUST have the minimum required fields: `name`, `chapter` (>= 0), `status` (from taxonomy), `units`, `content_type`.
10. `year_range` MUST be present when `content_type` is `time_series` or `derived`, UNLESS `status` starts with `data_unavailable` (no data exists, so no defensible year_range can be stated).
11. `chapter: 0` is valid for additional/cross-cutting series (canonical XS prefix; legacy AD/AS). Validators must not treat `0` as falsy.
12. (v12.4) Every subseries `period` equals its finite span in the shipped chopped file, both directions.
13. (v12.4) Every `seams[].left_arm` / `right_arm` is a subseries id of the same series; a seam whose `|measured_step|` exceeds the splice-continuity threshold names a `div_id` present in the project's DIVERGENCE_REGISTER.
14. (v12.4) A `recon`/`legacy` arm is byte-identical to the arm it preserves (checked against the adoption snapshot); no arm is ever overwritten by a rebuild.
15. (v12.4) No id listed in the project's `PURGED_SERIES_LEDGER.csv` (or equivalent purge ledger) appears as a series or subseries id in the registry or any bundled/replicator copy (anu-doctor purge-ledger check P52). Ledger columns: `purged_id` plus an optional `module` (ids are per-module namespaces).
16. (v12.4) `DIVERGENCE_REGISTER.json` entries carry a unique `id` (or `divergence_id` / `div_id`) and a `status` (or `normalized_status`) from {open, active, registered, accepted, resolved, closed, superseded, retired, pending, rejected, withdrawn, wontfix} (anu-doctor P56, WARN). The anu-extension seeder writes `status: "pending"` beside its `resolution_status: "PENDING_AGENT_COMPLETION"`.
17. (v12.4) A subseries id follows the v12.4 grammar above (`<sid>` followed by hyphen-separated `[A-Za-z0-9][A-Za-z0-9_]*` tokens) and its `role_class` is one of the 14 classes above (anu-doctor P22 constant `ROLE_CLASS_ENUM_V124`; the doctor and this table change in the same release).

---

## Validation Report (`Technical/VALIDATION_REPORT.json`)

The validation report records per-series V03 validator outcomes. Schema v2.2.0 formalizes the status enum that previously lived only in project-level convention (reference project B v1.0 introduced it; this version makes it canonical).

### Status enum

| Status | Meaning | Allowed when |
|---|---|---|
| `PASS` | Numerical reference values match within tolerance | Series has `reference_values` in `validation` block |
| `FAIL` | Reference value check failed | Always |
| `MISSING` | V03 validator did not run | Always |
| `PASS_THEORETICAL` | Shape + bounds checks pass; no point-to-point comparison (theoretical curves, simulation outputs) | Series `content_type == "theoretical"` |
| `PASS_CROSS_SECTIONAL_UNAVAILABLE` | Cross-sectional series with no reference panel available | Series `content_type == "cross_sectional"` AND no `reference_values` |
| `PASS_DATA_UNAVAILABLE` | Series status is `data_unavailable`; no data, no values to validate | Series `status == "data_unavailable"` |
| `SKIP_PENDING_DEPENDENCY` | Upstream series unresolved; validator deferred | Series `status` starts with `pending:` |

Aggregate status counts in the report's `by_status` block MUST equal `series_count`. Any series in the registry that does not appear in `results` SHOULD be reported as `MISSING`. P29 (year-range integrity) cross-checks the report against the chopped CSVs.

Example:

```json
{
  "schema_version": "anu-validation-report-v2.2",
  "generated_at": "2026-05-19T00:00:00Z",
  "registry_version": "2.2.0",
  "series_count": 118,
  "by_status": {
    "PASS": 97,
    "PASS_THEORETICAL": 8,
    "PASS_CROSS_SECTIONAL_UNAVAILABLE": 2,
    "PASS_DATA_UNAVAILABLE": 11
  },
  "results": { "S201": { "...": "..." } }
}
```

Anti-pattern (caught by P25/P26): a validation report that claims `PASS` on every series while the ledger has only one entry — i.e., the report was authored without the validators actually running. anu-build emits the validation report only as a side-effect of V03 execution; hand-authored reports are explicitly out of contract.

---

## Project-Level Conventions

Schema v2.2.0 documents the adjacent files an Anu project SHOULD carry beyond the registry itself. None of these live inside `series_registry.json`, but anu-doctor P24-P29 and anu-scaffold v3.1+ expect them.

### Required at project root

| Path | Purpose | Required for |
|---|---|---|
| `README.md` | Project overview, quick start, structure | All projects |
| `PROJECT_INDEX.md` | One-line per top-level directory; the navigation page | All projects (P-check pending) |
| `Inputs/` | Read-only source material (FLAT structure) | All projects (framework mandate) |
| `Technical/` | Active build directory | All projects (framework mandate) |
| `Outputs/` | Distribution packages | All projects (framework mandate) |

### Required for rebuild projects (where a predecessor exists)

| Path | Purpose |
|---|---|
| `REBUILD_PLAN.md` | The N-phase plan driving the rebuild, with effort estimates and gate criteria |
| `NEXT_STEPS_PLAN.md` | Forward roadmap (v1.1 / v2.0 backlog) — distinct from current handoff |
| `INPUTS_README.md` | Documents the legacy structure that the deny rule protects |
| `SalvagedInputs/` | Curated subset of predecessor artifacts retained as ground-truth references |
| `.claude/settings.json` with `Write(Inputs/**)` deny rule | Settings-enforced legacy protection (not policy-stated) |
| `Technical/MIGRATION/{predecessor}_to_{current}_crosswalk.csv` | Series-ID mapping with status (`confirmed`/`pending`/`dropped`) |

### Required under `Technical/`

| Path | Purpose | Validated by |
|---|---|---|
| `series_registry.json` | This document's subject | All P-checks |
| `PIPELINE_STATE.json` | 9-stage tracker | P17, P26 |
| `ANU_LEDGER.json` | Per-series artifact inventory | P19, P24, P25 |
| `VALIDATION_REPORT.json` | V03 outcomes (see above) | (informational) |
| `SERIES_CORRESPONDENCE_MATRIX.json` | Computed by P23 |
| `Build/STEP_LOG.jsonl` | Append-only event log | P18, P20, P26 |
| `Build/BUILD_NARRATIVE.md` | Human-readable build narrative | P20 |
| `Build/ANU_BUILD_MANIFEST.json` | Stage dependencies + artifact schema | P15 |
| `Build/SUBSERIES_PLAN.json` | Topo-sorted subseries construction order | P16 |
| `docs/series/{sid}_DPR.md` | One per series | P01 |
| `docs/series/{sid}_EPR.md` | One per series with extension or study_complete status | P13 |
| `docs/decisions/{NNNN}_{slug}.md` | Numbered methodology decisions with rationale + approval timestamp | P28 |
| `Handoffs/HANDOFF_{YYYYMMDD_HHMMSS}.md` | Session handoffs (standard) | (informational) |

### Decision document convention (P28)

Each decision file MUST:
1. Be named `NNNN_{slug}.md` where `NNNN` is a four-digit sequential index starting at `0001`. The slug may use `kebab-case` or `snake_case`; mixing the two within a project is allowed but discouraged.
2. Open with a YAML or markdown frontmatter block containing at minimum `decision_id`, `title`, `status` (`proposed`/`approved`/`rejected`/`superseded`), `proposed_at` (ISO timestamp), and `approved_at` (ISO timestamp, present only when `status == "approved"`).
3. Contain a **Rationale** section.
4. List the **Affected series** (or **Affected stages**) explicitly.

P28 cross-checks `approved_at` against the STEP_LOG: if any step log entry depends on a decision (mentioning the decision_id in `notes` or `inputs`) and its `ts` precedes the decision's `approved_at`, the approval is retroactive and flagged WARN.

### SalvagedInputs/ convention

For rebuild projects, the predecessor's artifacts are frozen under `Inputs/` (deny-listed). Anything worth carrying forward as a reference is migrated to `SalvagedInputs/` with explicit provenance:

```
SalvagedInputs/
├── MANIFEST.md                       # Top-level inventory with source attribution
├── book_data/                        # Published values from the underlying work (V03 ground truth)
├── extension_benchmarks/             # Predecessor final CSVs (cross-source check inputs)
├── methodology_decisions/            # Predecessor decision logs / methodology JSONs
└── figures_reference/                # Figure metadata (HDARP, etc.)
```

`SalvagedInputs/` is read-only at agent runtime but writable at scaffold time. It is NOT under the `Write(Inputs/**)` deny rule.

### `.claude/settings.json` deny rule template

For rebuild projects, anu-scaffold v3.1+ emits:

```json
{
  "permissions": {
    "deny": [
      "Write(Inputs/**)",
      "Edit(Inputs/**)"
    ]
  }
}
```

This is settings-enforced, not policy-stated. Agents will be blocked from modifying legacy inputs without a settings override.

---

## Version and Migration

| Schema version | Notable changes | Migration |
|---|---|---|
| `1.x` (deprecated) | `S001A` form, no `sources` block, no `concurrent_series`. | Run `/anu-ingestion migrate-ids` to rewrite series IDs to v2.0 dash notation. Hand-author a `sources` block from existing free-text citations. |
| `2.0.0` | Top-level `sources` block with `SRC-*`-style ref IDs, per-subseries `source_refs`, `concurrent_series` for ratio series, `tier` field, `data_type` enum, `extension.provenance` sub-object. | Native. |
| `2.1.0` | Minimum required fields enforced (P21). Status Taxonomy with artifact requirements table. `study_complete` status. Subseries suffix convention (`-EXT`/`-COMBINED` semantics). `extension_status` derivation rule (computed, not stored). Chapter 0 convention for additional series. `figures` as canonical (not `figure_ids`). `subseries` as canonical (not `subsources`). `SUBSERIES_METADATA.json` replaces `SUBSOURCE_METADATA.json`. New anu-doctor checks P21-P23. | Ensure all series have `status`, `units`, `content_type`. Rename `figure_ids` to `figures`, `subsources` to `subseries` in catalogs. Rename `SUBSOURCE_METADATA.json` to `SUBSERIES_METADATA.json`. |
| `2.2.0` | **Validation report status enum** formalized (see §Validation Report below). **Project-level convention block** documents required adjacent files (`docs/decisions/NNNN_*.md`, `SalvagedInputs/` for rebuild projects, `.claude/settings.json` deny rules, `PROJECT_INDEX.md` at root). New anu-doctor checks P24-P29 covering ledger freshness (P24), ledger inventory completeness (P25), STEP_LOG/PIPELINE_STATE consistency (P26), anu-doctor mandatory before stage advance (P27), decision-log numbering and sign-off (P28), year-range vs chopped CSV integrity (P29). | Additive; no migration required. |
| `2.3.0` | **Decisions 0001-0006 land in schema**. Top-level `chopped_format: "wide"\|"long"` enum (default `wide`) per Decision 0005. `validation.reference_values` is now REQUIRED per series per Decision 0002 (round-trip-against-XLSX is supplementary, not substitute). Extension binary invariant per Decision 0003: subseries with `-EXT`/`-COMBINED` IFF `extension` block populated with required fields (`api`, `splice_year`, `splice_method`, `provenance`, `output_subseries`, `combined_subseries`). L01/P02/V03 file naming canonical form per Decision 0004: compact `<phase>_<sid>.py` (no `_load`/`_construct`/`_validate` suffix). 4-sheet anu-extenbook is the canonical workbook format (Decision 0001). New anu-doctor checks P30-P36. | Run `anu-doctor --check P30,P31,P32,P33,P34,P35,P36` to surface gaps. Projects with descriptive-suffixed L01/P02/V03 filenames require a bulk rename to the compact form per Decision 0004, plus full extension-block backfill per Decision 0003. |

| `2.4.0` (current; Anu v12.4, 2026-09-23) | **Multi-arm series.** Subseries id grammar relaxed to hyphen-token sequences (the v12.3 single-suffix regex is superseded); arm semantics carried by `role` / controlled `role_class` (14 classes), never by suffix; series-level `seams` block (kind, measured step, divergence id); period = finite span in both directions; recon/legacy byte-preservation (adoption pattern); purge-ledger id exclusion. Source: lessons from a large series-rebuild programme. | Additive: no existing registry becomes invalid (golden-sweep verified). Adopt `role_class` and `seams` when a series gains a second arm. |

A future `2.5.0` may add an explicit `review_score`/`certification` field at the series level, formalize `aggregate`/`combine` ops as distinct from `calculate`, and tighten `transform.type` to require either `input` or `inputs`.

---

## Validation

Validate any candidate registry against the JSON Schema at:

`schemas/series_registry.schema.json`

Reference command (Python):

```python
import json, jsonschema
schema   = json.load(open("schemas/series_registry.schema.json"))
registry = json.load(open("<project>/Technical/series_registry.json"))
jsonschema.Draft202012Validator(schema).validate(registry)
```

The reference implementation `<project>/Technical/series_registry.json` is the canonical sample-of-truth and is expected to validate cleanly. When this spec and the schema disagree with the reference project registry, the registry wins until the next dated revision of this document.
