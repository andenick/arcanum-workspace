---
name: anu-visualize
description: "Interactive visualization standard supporting R Shiny + Plotly and Plotly Dash. Registry-driven multi-source charts with chopped data, methodology panels, author quotes, extension data, dual-axis support, L00/P00 data pipeline, and data validation. Use when building, configuring, or reviewing data visualization apps."
metadata:
  version: "6.1"
  when-to-use: "User needs to build interactive visualizations, create Plotly Dash charts, or configure R Shiny data apps"
  search-hints: "visualize plotly visualization chart interactive dashboard app data plot shiny dash"
  argument-hint: "[action] [target]"
  requires: anu-chopped, anu-replicator
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Choose loader by declared wide/long format; skip the metadata row only for wide data. Test partial extension status before its nonpartial parent; retain partial status. Exclude retired and publish:false series/arms from public views/downloads. Derived/source-study semantics come from fields. Quotes require verified source ledger. Empty filters show a message; the legacy <70% range rule has no verified general interpretation and must not silently remove series without a declared project decision.

# Anu Visualize v6.1

**Stage 7 — VISUALIZATION**

Interactive visualization for data construction projects. The app is registry-driven: all trace labels, colors, metadata panels, and construction details come from canonical JSON files (series catalog, subseries metadata, series linkage, and optionally project-specific files like author quotes). Supports both R Shiny + Plotly and Plotly Dash frameworks. Renamed from Anu Shiny v4.3.

## Chopped format handling

The data loader reads `chopped_format` from `series_registry.json` (`"wide"` default, `"long"` alternative — see `anu-chopped/SKILL.md` § Format Selection) and pivots long-form to wide internally for plotting. Project authors pick the form once at registry-construction time; the visualization layer accepts both. `anu-doctor P04` is format-aware and validates the chopped CSVs against the declared form.

## Stage Position

Stage 7 — VISUALIZATION

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| Chopped CSVs | `Technical/ANU_REPLICATOR/data/final-data/chopped/` | Yes |
| Chapter extended CSVs | `data/[SOURCE]/chapter_XX_extended.csv` | Yes |
| Series catalog | `data/[SOURCE]/catalogs/DEFINITIVE_SERIES_CATALOG.json` | Yes |
| Subseries metadata | `data/[SOURCE]/catalogs/SUBSERIES_METADATA.json` | Yes |
| Series linkage | `data/[SOURCE]/catalogs/HDARP_SERIES_LINKAGE.json` | Yes |
| App config | `config/app_config.json` | Yes |
| Author quotes (optional) | `data/[SOURCE]/catalogs/[PROJECT]_QUOTES_MASTER.json` | No |
| Data manifest | `data/[SOURCE]/DATA_MANIFEST.json` | No |
| series_registry.json | `Technical/series_registry.json` | Yes |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Visualization app | `Technical/ShinyApp/` or `Technical/ANU_VIZ/` | R Shiny or Plotly Dash |
| Load log | `data/logs/LOAD_LOG.json` | JSON |
| Process log | `data/logs/PROCESS_LOG.json` | JSON |
| Validation report | `tests/` output | Text/JSON |

## Supported Frameworks

| Framework | Language | Use Case | Example |
|-----------|----------|----------|---------|
| **R Shiny + Plotly** | R | Full-featured data exploration with methodology panels | the reference project ShinyApp |
| **Plotly Dash** | Python | Lightweight visualization, Python-native projects | the reference project ANU_VIZ |

The standard is framework-agnostic — the same canonical JSON files, data pipeline, and quality checklist apply regardless of framework choice.

## Application Structure

```
Technical/ShinyApp/                    # (R Shiny variant)
+-- app.R                              # Main Shiny app (UI + server logic)
+-- global.R                           # Global setup, library loads
+-- [PROJECT].Rproj                    # RStudio project file
+-- L00.py                             # Master data loader orchestrator
+-- P00.py                             # Master data processor orchestrator
+-- R/
|   +-- data_loader.R                  # Load all JSON/CSV data at startup
|   +-- chart_builder.R               # Plotly chart construction
|   +-- helpers.R                      # safe_field(), safe_str(), UI helpers
|   +-- validate_data.R               # Startup data integrity checks
|   +-- config.R                       # Path resolution ([PROJECT]_PATHS)
|   +-- data_loader_standards.R        # Loading standards/conventions
|   +-- logger.R                       # Structured logging
+-- scripts/
|   +-- loading/                       # Per-chapter loader scripts (L01-L##)
|   +-- processing/                    # Per-chapter processor scripts (P01-P##)
+-- config/
|   +-- app_config.json                # Color palettes, figure registries
+-- data/
|   +-- [SOURCE]/                      # Project-specific absorbed data
|       +-- catalogs/                  # Canonical JSON metadata files
|       +-- chapter_XX_extended.csv    # Wide-format chapter data
|       +-- DATA_MANIFEST.json         # SHA-256 manifest
+-- tests/                             # Validation scripts
+-- logs/                              # Runtime log files
+-- docs/                              # Series mapping documentation
```

## Canonical Data Files (Single Sources of Truth)

| File | Purpose | Key Fields |
|------|---------|------------|
| `DEFINITIVE_SERIES_CATALOG.json` | Master series metadata | series_id, name, chapter, figures, time_period, extension_status (derived), subseries |
| `SUBSERIES_METADATA.json` | Per-subseries metadata | subseries_id, column_name, source_name, source_text, source_url, period, role, is_construction_member, is_extension, parent_series |
| `HDARP_SERIES_LINKAGE.json` | Figure-to-series-to-data mapping | figure_id, chapter, page_number, full_caption, hdarp_variables, linked_series, data_columns, axis specs, year_range |
| `[PROJECT]_QUOTES_MASTER.json` | Author quotes organized by chapter/figure (optional) | quotes_by_chapter, page_number, text, topic_tags |
| `config/app_config.json` | App configuration | color_palettes, figure_column_map, figure_file_registry, figure_cross_chapter, figure_highlight_series |

### Data Loader Contract (R and Python)

Both R and Python data loaders MUST implement these rules identically:

1. **Registry as primary source**: Read `series_registry.json` directly. The registry is the single source of truth.
2. **Derive `extension_status`**: Use the canonical derivation rule from `SERIES_REGISTRY_SCHEMA.md` (never read it as a stored field):
   - `status` contains "validated_book_and_extension" AND `extension` != null -> "extended"
   - `extension` != null AND `status` == "book_period_validated" -> "extended"
   - `status` == "book_period_validated" AND `extension` == null -> "verified"
   - `status` contains "partial" -> "partial"
   - `status` == "benchmark_only_matrix_derived" -> "calculated"
   - `status` == "data_unavailable" -> "not_applicable"
   - `status` == "study_complete" -> "study_complete"
   - otherwise -> "conceptual"
3. **Map `year_range`**: Registry `year_range` [start, end] -> catalog `time_period_start` / `time_period_end`.
4. **Use canonical field names**: `figures` (not `figure_ids`), `subseries` (not `subsources`). Fall back with deprecation warning: `meta.get("figures", meta.get("figure_ids", []))`.
5. **Chopped CSV loading**: Use `skip=1` convention (Row 1 = metadata, Row 2 = headers, Row 3+ = data).
6. **Path resolution**: All paths relative to `Technical/` project root per the canonical directory layout in `anu-build/SKILL.md`.

A canonical Python implementation of the derivation functions lives in `lib/anu_registry_utils.py`. R equivalents in `viz/shiny/R/anu_utils.R`.

### JSON Loading Rules

ALL `fromJSON()` calls MUST use `simplifyVector = FALSE` and `simplifyDataFrame = FALSE` to prevent jsonlite from converting nested lists to atomic vectors.

### figure_column_map.json Loading

Supports two JSON formats:
- **Wrapped format**: `{ "figure_column_map": { "Fig2.1": [...], ... } }`
- **Flat format**: `{ "Fig2.1": [...], ... }`

Uses dual-path resolution, checking `[PROJECT]_PATHS$anu_visualize` first (ANU_REPLICATOR output), then `[PROJECT]_PATHS$catalogs` (app catalogs).

## Chart Types

### 1. Chopped Chart (`build_chopped_chart`)
Multi-source chart for series with subseries breakdowns. Each subseries gets its own trace with descriptive labels.

### 2. Time Series Chart (`build_time_series_chart`)
Standard time series from extended chapter CSVs. Supports single and multi-column figures.

### 3. Sector Overlay Chart
For figures with >10 series: semi-transparent gold traces with a bold white highlight series.

### 4. Scatter Chart (`build_scatter_chart`)
Log-log scatter plots with 45-degree reference lines.

### 5. Dual-Axis Support
Subseries are grouped by units. When two distinct unit types are detected, a secondary Y-axis is added.

## UI Panels

### Methodology Panel
Book figure reference, construction formula (LaTeX), HP filter lambda, source documents, construction narrative.

### Author Quotes Panel
Quotes from the project's quotes master JSON with page references.

### Extension Panel
Extension status, pull date, and API sources.

### Data Table
Interactive table with CSV download functionality.

### Series Browser
Browse all series by chapter with summary cards.

## View Modes

| Mode | Filter Logic | Shows |
|------|-------------|-------|
| Full View | Show composite + all segments | Default: everything |
| All Sources | All segment columns | Every subseries trace + composite overlay |
| Final Series | Composite column only | Single final series line |
| Author Construction | `is_construction_member == true` | Only author's original subseries |
| Final Extension | `is_extension == true` | Only extension data |
| Individual | Match by subseries ID | User-selected subseries |
| Show Components | `is_component == true` | Concurrent Series (CS) level-data inputs on dual Y-axis |

## Safe Field Access Pattern

All field accesses in UI rendering MUST use defensive helpers:

```r
safe_field(obj, "field_name", default = NULL)
safe_str(obj, "field_name", default = "")
```

All `renderUI` blocks MUST be wrapped in `tryCatch`.

## Data Validation (Startup)

The app runs `validate_app_data()` at startup (8-check standard):

1. **Structural checks**: All canonical JSON files exist and loaded
2. **Cross-reference integrity**: subseries parent_series exist in catalog
3. **Value sanity**: year ranges valid, chapters in range
4. **Chart readiness**: figures have data column mappings
5. **Manifest verification**: SHA-256 hash comparison
6. **Chopped CSV coverage**: Every series ID in the registry has a chopped CSV (or `data_unavailable` / `pending:*` status)
7. **Extension derivation sanity**: The `extension_status` derivation produces at least 1 "extended" series (if the project has any extension blocks)
8. **Style config**: `viz_style.json` exists and has required keys (font_family, colors, axis defaults)

## Quality Checklist (Pre-Launch)

- [ ] **Q1: All charts render** — No "Error building chart" messages
- [ ] **Q2: No console errors** — No `$operator is invalid` or runtime errors
- [ ] **Q3: Methodology panels populate** — Figure number, page, construction info visible
- [ ] **Q4: Author quotes display** — With page numbers, no rendering errors (if applicable)
- [ ] **Q5: Extension data visible** — Extension subseries appear as separate traces
- [ ] **Q6: Year ranges correct** — Chart X-axis matches data extent
- [ ] **Q7: Trace labels descriptive** — Labels show data description, not code names
- [ ] **Q8: Data tables complete** — Download CSV produces full data
- [ ] **Q9: Validation passes** — `validate_metadata_completeness.py` exits with code 0
- [ ] **Q10: Startup validation** — `validate_app_data()` reports 0 errors
- [ ] **Q11: Source URLs present** — Every extension subseries has a `source_url`
- [ ] **Q12: Source links clickable** — Subseries details panel renders clickable links
- [ ] **Q13: Catalog completeness** — Every series in the registry has a corresponding entry in the viz catalog (data loader built it)
- [ ] **Q14: Figure renderability** — Every figure referenced in `figures` arrays across the registry can be rendered by the viz app

## Year Range Filtering Safety

1. Only apply when the metadata range overlaps with the actual data range
2. Only apply when the filter would keep <70% of rows
3. Never narrow data to a range that doesn't match available data

## Color Palettes

Colors are loaded from `config/app_config.json`:
- **Accent color**: GBA Purple `#543c8a`
- `sources`: BEA=#1f77b4, FRED=#2ca02c, MeasuringWorth=#ff7f0e, etc.
- `multi_series`: Gold, cyan, orange, green, red, purple cycle
- `subsource`: Extended 16-color palette for chopped charts
- `status`: verified=#28a745, partial=#ffc107, needs_review=#dc3545

## Data Pipeline (L00/P00)

- **`python L00.py`** — Runs all `scripts/loading/L##_ch*.py` loaders
- **`python P00.py`** — Runs all `scripts/processing/P##_ch*.py` processors
- Both support chapter filtering: `python P00.py ch05 ch07`
- Results logged to `data/logs/LOAD_LOG.json` and `data/logs/PROCESS_LOG.json`

## Commands

| Command | Description |
|---------|-------------|
| `/anu-visualize init [project]` | Scaffold visualization app structure |
| `/anu-visualize validate` | Run metadata completeness validation |
| `/anu-visualize check-quality` | Run quality checklist interactively |

## Acceptance Gates

| Gate | Criteria | Effect |
|------|----------|--------|
| LAUNCH-READY | All 14 quality checklist items pass, `validate_app_data()` reports 0 errors | App is ready for external use |
| DRAFT | Q1 + Q2 + Q10 pass (charts render, no errors, startup validation) | App is usable for internal review |
| NOT READY | Any of Q1, Q2, Q10 fails | App must not be shared; fix blocking issues first |

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every action (init, validate, check-quality) | `{action, project, timestamp, quality_score, checklist_results}` |
| `NARRATIVE.md` | Every action | Human-readable summary of quality checklist status and data validation results |
| `ANU_LEDGER.json` | Stage 7 completion | Patch: `visualization_coverage` updated; app marked as launched or draft |
| `PIPELINE_STATE.json` | Validation completion | `stage_7_visualization` block updated with quality score, checklist status |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Chopped** (Stage 6a) | Upstream — app loads chopped CSVs for detailed subseries data | Chopped CSVs → chart data source |
| **Anu Extenbook** (Stage 6b) | Upstream — Extenbook metadata informs series documentation | Extenbook catalogs → methodology panels |
| **Anu Replicator** (Stage 5) | Upstream — reads chapter CSVs and catalog from `data/final-data/shiny/` | Replicator output → viz data pipeline |
| **Anu Extension** (Stage 4) | Upstream — extension subsources must appear as visible chart traces | Extension data → extension traces |
| **Anu Review** | Scorer — D10 Viz Quality dimension scores app completeness | Quality checklist → D10 review score |
| **Anu Build** | Orchestrator — Visualization is Stage 7 | Stage gate checked; `PIPELINE_STATE.json` updated |

### Pipeline Context

- **Pipeline Stage**: 7 (VISUALIZATION)
- **Upstream**: Stage 5 Replicator, Stage 6 Chopped + Extenbook
- **Downstream**: Stage 8 Distribution (Publish / Drive / Archive)
- **Adequacy Relevance**: L5 (Validation Data) — viz enables visual validation against published figures

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Check `api` field to determine if something is an extension | Use `is_extension` boolean; `api` field may be absent on non-extension subseries |
| 2 | Use `source_name` string matching to categorize subseries | Brittle; use `role`, `is_extension`, `is_construction_member` fields instead |
| 3 | Default to showing all subseries when a filter returns empty | Show informational message; showing everything defeats the filter's purpose |
| 4 | Mix CS component columns with regular subseries columns in standard view modes | CS columns use different units; combine only in Show Components mode with dual Y-axis |
| 5 | Hardcode project-specific series IDs or figure mappings in app code | Use registry-driven JSON lookups; hardcoding breaks when applied to other projects |
| 6 | Skip `validate_app_data()` at startup | Silent data integrity failures lead to wrong charts; always validate on launch |
| 7 | Use `simplifyVector = TRUE` in `fromJSON()` calls | Converts nested lists to atomic vectors, breaking metadata access patterns |

## Data Repository Integration

Multi-source Plotly charts can use the data repository's per-source license info from `DATA/[SOURCE]/README.md` for attribution footers. Methodology panels should link to the data repository canonical URL.

## Version History

- **v1.0** (January 2026) — Initial R Shiny implementation (as "Anu Shiny")
- **v2.0** (March 2026) — Registry-driven design, multi-source charts
- **v3.0** (March 2026) — Quality checklist, safe field access, chart-readiness validation
- **v4.0** (March 2026) — Generalized: removed project-specific hardcoding, added Components view mode
- **v4.3** (April 2026) — Anu Framework v6.0 compatibility
- **v5.0** (May 2026) — Renamed from Anu Shiny to Anu Visualize. Added Plotly Dash as supported framework. Anu Framework v7.0 integration.
- **v6.0** (May 2026) — Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 7 — VISUALIZATION), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. All substantive content preserved including chart types, view modes, quality checklist, and data pipeline.
- **v6.1** (May 2026) — Unified field names: `subseries` (not `subsources`), `figures` (not `figure_ids`), `SUBSERIES_METADATA.json` (not `SUBSOURCE_METADATA`). Added Data Loader Contract (6-rule standard for R + Python parity). Added `extension_status` derivation rule reference. Added Q13 (catalog completeness) and Q14 (figure renderability) to quality checklist. Expanded startup validation to 8 checks. Cross-references SERIES_REGISTRY_SCHEMA.md v2.1.0 and anu_registry_utils.py.

---

## Example: the reference project Project

| Placeholder | the reference project Value |
|-------------|-----------|
| `[PROJECT]` | `the reference project` |
| `[SOURCE]` | `<absorbed-source>` |
| `SUBSERIES_METADATA.json` | `SHINY_SUBSOURCES.json` (116 subseries) |
| `[PROJECT]_QUOTES_MASTER.json` | `EXAMPLE_QUOTES_MASTER.json` |

## Canonical references

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.
- [`SERIES_REGISTRY_SCHEMA.md`](../../docs/SERIES_REGISTRY_SCHEMA.md) — the formal `series_registry.json` schema.

---

*Part of the Anu Framework v12.4 — Interactive Visualization*
*Lineage: Anu Shiny v1.0-v4.3 -> Anu Visualize v6.0*
