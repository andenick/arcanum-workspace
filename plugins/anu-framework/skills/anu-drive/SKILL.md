---
name: anu-drive
description: "Consumer-facing Google Drive distribution package. Generates a shareable folder with master data file (all final series), individual Extenbooks, LaTeX-compiled methodology PDF with clickable per-series documentation, codebook CSV, and plain-text README/CITATION. Designed for non-technical scholars who need constructed data without GitHub or command-line access."
metadata:
  version: "2.1"
  when-to-use: "User wants to share constructed data with a scholar via Google Drive, create a consumer-friendly data package, generate a methodology PDF documenting all series, or produce a single shareable folder from Anu Framework outputs"
  search-hints: "drive share google folder package consumer scholar distribution methodology pdf extenbook codebook"
  argument-hint: "[generate|validate|update|manifest] [project_path]"
  requires: anu-replicator, anu-chopped, anu-extenbook
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Bash, Glob, Grep, Edit
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

The Drive master CSV names/IDs/units dialect is distinct from two-header Chopped. Missing eligible final CSVs fail package completeness, even if a currency note is emitted. Workbook shape is four required sheets plus optional Validation. Local generation records prepared, never shipped.

# Anu Drive v2.1

**Stage 8b — DISTRIBUTION (Drive)**

Generate a single shareable folder that a non-technical scholar can open in Google Drive and immediately understand, browse, and use all constructed data — without touching a command line, cloning a repo, or installing any software. One of three sibling distribution channels.

| Channel | Skill | Audience | Barrier |
|---------|----------|---------|---------|
| Publish | `anu-publish` | Technical researchers | Requires Git, Python, API keys |
| **Drive (this skill)** | **`anu-drive`** | **Scholars, collaborators, reviewers** | **None — just open the folder** |
| Archive | `anu-archive` | Auditors, journal data editors (attached to GitHub Release) | Requires understanding of provenance records |

A project may ship any subset. `anu-archive` mirrors this Drive package into its `data/` directory.

### Design Principles

1. **Zero-setup**: A scholar receives a Google Drive link and can start working immediately
2. **Self-documenting**: The methodology PDF explains every series without external references
3. **Machine-readable**: The master CSV can be imported into R, Python, Stata, or Excel with one command
4. **Explorable**: Curious scholars can drill into individual Extenbooks to see full construction
5. **Programmatic**: Everything is generated from `series_registry.json` — no manual assembly
6. **Scrubbed**: No API keys, no absolute paths, no internal the workspace references

## Stage Position

Stage 8b — DISTRIBUTION (Drive)

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| series_registry.json | `Technical/series_registry.json` | Yes |
| Final CSVs | `Technical/ANU_REPLICATOR/data/final-data/series/*_final.csv` | Yes |
| Extenbooks | `Technical/ANU_REPLICATOR/data/final-data/extenbooks/*_extenbook.xlsx` | Yes |
| Chopped CSVs | `Technical/ANU_REPLICATOR/data/final-data/chopped/` | Yes |
| Methodology PDF | `Technical/*_Methodology_*.pdf` or prior Drive package | No |
| tectonic binary | `tools/tectonic.exe` | No (for LaTeX compilation) |
| Replicator run completed | All L## and P## complete | Yes |
| Validation passed | All V## checks pass | Yes |

**Fallback paths**: The generator also checks `Technical/chopped/` + `Technical/extenbooks/` if the canonical `Technical/ANU_REPLICATOR/data/final-data/` layout is absent, and accepts `{SID}.csv` filenames if `{SID}_final.csv` is empty. Auto-detects Chopped 3-row CSV format vs standard 1-row header.

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Drive package folder | `Outputs/{ProjectName}_Drive_v{VERSION}/` | Directory |
| Master workbook | `{drive}/[ProjectName]_All_Series_v{VERSION}.xlsx` | Excel (single sheet: time-series only) |
| Master CSV | `{drive}/[ProjectName]_All_Series_v{VERSION}.csv` | CSV (UTF-8 BOM, CRLF) |
| Codebook | `{drive}/[ProjectName]_Codebook_v{VERSION}.csv` | CSV (16 columns, UTF-8 BOM) |
| Methodology PDF | `{drive}/[ProjectName]_Methodology_v{VERSION}.pdf` | PDF (LaTeX-compiled) |
| README | `{drive}/README.txt` | Plain text (NOT markdown) |
| Citation | `{drive}/CITATION.txt` | Plain text |
| Series library | `{drive}/Series/S{NNN}_{descriptor}.xlsx` | Excel Extenbooks |
| Supplementary (optional) | `{drive}/Supplementary/*.xlsx` | Excel (non-time-series) |

## Generator Script

This skill ships an executable generator at `generate_drive_package.py` (alongside this SKILL.md). It is the canonical implementation of the `/anu-drive generate` command.

```bash
python generate_drive_package.py <project_root> [--version X.Y]
```

It reads `{project}/Technical/series_registry.json`, pulls every `*_final.csv` from the series directory and every `*_extenbook.xlsx` from the extenbooks directory, and writes a complete package to `{project}/Outputs/{PROJECT}_Drive_v{VERSION}/`. It is **idempotent** — re-running on an unchanged registry produces an identical package. It prints a currency note listing any registry series that lack a final CSV and were therefore not shipped.

The generator synthesizes a `drive_config` block from top-level registry fields (`author`, `original_work`, `book`) if absent, with `CC-BY-4.0` license default.

## Folder Structure

```
{ProjectName}_Drive_v{VERSION}/
│
├── README.txt
├── CITATION.txt
├── {ProjectName}_All_Series_v{VERSION}.xlsx
├── {ProjectName}_All_Series_v{VERSION}.csv
├── {ProjectName}_Codebook_v{VERSION}.csv
├── {ProjectName}_Methodology_v{VERSION}.pdf
│
├── Series/
│   ├── S001_{descriptor}.xlsx
│   ├── S002_{descriptor}.xlsx
│   └── ...
│
└── Supplementary/                    # (optional) Non-time-series data
    ├── {descriptor}_cross_section.xlsx
    └── ...
```

### Naming Conventions

| Component | Pattern | Example |
|-----------|---------|---------|
| Root folder | `{ProjectName}_Drive_v{VERSION}` | `MyProject_Drive_v1.0` |
| Master workbook | `{ProjectName}_All_Series_v{VERSION}.xlsx` | `CD2_All_Series_v1.0.xlsx` |
| Master CSV | `{ProjectName}_All_Series_v{VERSION}.csv` | `CD2_All_Series_v1.0.csv` |
| Codebook | `{ProjectName}_Codebook_v{VERSION}.csv` | `CD2_Codebook_v1.0.csv` |
| Methodology PDF | `{ProjectName}_Methodology_v{VERSION}.pdf` | `CD2_Methodology_v1.0.pdf` |
| Citation file | `CITATION.txt` (fixed name) | `CITATION.txt` |
| Extenbook file | `S{NNN}_{snake_case_name}.xlsx` | `S001_industrial_production.xlsx` |

**Snake-case conversion rule**: Take the series `name` field from `series_registry.json`, lowercase it, replace spaces and hyphens with underscores, strip parentheses and special characters, truncate to 50 characters.

### Version Numbering

| Source | Priority | Example |
|--------|----------|---------|
| CLI argument `--version X.Y` | 1 (highest) | `--version 2.1` |
| `series_registry.json` field `"drive_version"` | 2 | `"drive_version": "1.0"` |
| Date-based fallback | 3 (lowest) | `2026-05-12` |

## Component 1: Master Data File

The master data file is the entry point for scholars who want to use the data immediately.

### Sheet 1: All Time Series

| Row | Content | Description |
|-----|---------|-------------|
| **Row 1** | Human-readable series names | e.g., "US Industrial Production Index (1860-2025)" |
| **Row 2** | Series IDs | e.g., `S001`, `S002`, `S003` |
| **Row 3** | Units | e.g., "Index 1958=100", "Percent", "Billions USD" |
| **Row 4+** | Data | Year in Column A, series values in subsequent columns |

**What to include**: Only the FINAL constructed series — no subseries, no intermediates, no concurrent components. The user sees clean, ready-to-use data.

**What to exclude**: Series with `"status": "data_unavailable"` in the registry. Cross-sectional / theoretical / panel-indexed series are excluded from the master and ship only as individual workbooks in `Series/`.

**Formatting**:

| Element | Format |
|---------|--------|
| Row 1 (names) | Bold, #4472C4 background, white text, text wrap |
| Row 2 (IDs) | Bold, #D9E2F3 background |
| Row 3 (units) | Italic, #F2F2F2 background |
| Year column | Integer format (no commas, no decimals) |
| Data cells | Number format matching units (2 decimal places for indices/rates, 0 for integers, 1 for percentages) |
| Empty cells | Leave blank (no "N/A", no ".", no 0) |
| Freeze panes | Freeze at Row 4, Column B |
| Column width | Auto-fit to content, minimum 12 |

### CSV Duplicate

The CSV file contains only Sheet 1 in standard Anu Chopped format (Row 1: names, Row 2: IDs, Row 3: units, Row 4+: data). Encoding: UTF-8 with BOM. Line endings: CRLF.

## Component 2: Series Library

The `Series/` folder contains one Extenbook per series, allowing scholars to drill into the full construction of any individual series.

Each Extenbook retains its full 4-sheet structure:

| Sheet | What It Shows the Scholar |
|-------|---------------------------|
| **Data** | All subsource columns, transformations, and the final series |
| **Provenance** | Where every data point came from — sources, APIs, quality ratings, citations |
| **Research** | Original author's quotes and methodology notes |
| **Construction** | Step-by-step build log: load → rebase → splice → extend |

### Scrubbing

Before copying, verify that no Extenbook contains absolute paths, API keys, or internal the workspace references. The Provenance sheet's "References" section may contain internal paths — these should be stripped or replaced with relative references.

## Component 3: Methodology PDF

The methodology PDF provides complete, hyperlinked documentation of every series. Structure:

```
METHODOLOGY PDF
├── Title Page
├── Abstract / Introduction
├── Table of Contents (clickable)
├── Chapter 1: Data Overview
│   ├── 1.1 Project Description
│   ├── 1.2 Source Work
│   ├── 1.3 Coverage Summary
│   └── 1.4 Series Summary Table
├── Chapter 2: Series Documentation (2-4 pages per series)
│   ├── S001 — {Name}
│   │   ├── Definition & Purpose
│   │   ├── Source Data
│   │   ├── Construction Process
│   │   ├── Extension (if applicable)
│   │   └── Output Summary
│   └── S0NN — {Name}
├── Appendix A: Data Sources
├── Appendix B: File Manifest
├── Appendix C: Using This Data (Excel, R, Python, Stata)
└── Appendix D: Version History
```

### Construction Step Rendering

| Registry Step Type | LaTeX Rendering |
|-------------------|-----------------|
| `load` | "**Load** {subseries_id} from {source_name} ({period})" |
| `reindex` | "**Reindex** {input} to base year {base_year} = {base_value}, producing {output}" |
| `reindex_to_match` | "**Reindex** {input} to match {match_to} at year {at_year}, producing {output}" |
| `splice` | "**Splice** {input_1} and {input_2} at {at_year} using {method} method, producing {output}" |
| `calculate` | "**Calculate** {output} using formula: ${formula}$" |
| `ratio` | "**Compute** {output} = {numerator} ÷ {denominator}" |
| `rescale` | "**Rescale** {input} by factor {factor}, producing {output}" |

### LaTeX Packages Required

```latex
\usepackage[margin=1in]{geometry}
\usepackage[hidelinks]{hyperref}
\usepackage{booktabs}
\usepackage{longtable}
\usepackage{fancyhdr}
\usepackage{titlesec}
\usepackage{enumitem}
\usepackage{xcolor}
\usepackage{bookmark}
\usepackage[T1]{fontenc}
\usepackage{lmodern}
```

### PDF Features

| Feature | Implementation |
|---------|---------------|
| Clickable TOC | `\hyperref` + `\tableofcontents` |
| PDF bookmarks | `\bookmark` package — sidebar navigation |
| Section links from summary table | `\hyperref[sec:S001]{S001}` links to `\label{sec:S001}` |
| Page numbers | Bottom center via `\fancyhf` |
| Header | "{Project Name} — Methodology" on left, "v{VERSION}" on right |

## Component 4: README.txt

A plain-text file (NOT Markdown) that renders correctly in Google Drive preview, Notepad, and any text viewer. Contains: WHAT IS THIS, HOW TO USE THIS DATA (Quick Start, Deep Dive, Full Methodology, Programmatic Use, Variable Reference, Citing), CONTENTS listing, CONTACT, LICENSE.

## Component 5: CITATION.txt

Plain-text citation file with three blocks: formatted citation (APA-style), BibTeX entry, and original work citation. Fields mapped from `series_registry.json` → `drive_config`.

## Component 6: Codebook

A formal data dictionary in CSV format — one row per series — documenting every variable in the master data file. 16 columns: `series_id`, `name`, `definition`, `units`, `frequency`, `coverage_start`, `coverage_end`, `n_observations`, `content_type`, `chapter`, `figures`, `source_primary`, `source_extension`, `extended`, `splice_year`, `notes`. Encoding: UTF-8 with BOM. Sort: by `series_id` ascending. Empty values: leave blank.

## Generation Process

1. **Read Configuration** — Load `series_registry.json` and project metadata
2. **Create Folder Structure** — `Outputs/{ProjectName}_Drive_v{VERSION}/Series/`
3. **Generate Master Data File** — Collect all final time-series, build Year × Series DataFrame
4. **Copy and Rename Extenbooks** — `S{NNN}_extenbook.xlsx` → `S{NNN}_{descriptor}.xlsx`
5. **Generate LaTeX Methodology Document** — Auto-generate from registry
6. **Compile PDF** — `tectonic methodology.tex`; keep .tex in `Technical/`, only PDF ships
7. **Generate CSV** — Export Sheet 1 as UTF-8 BOM CSV
8. **Generate README.txt** — Fill template with project metadata
9. **Generate CITATION.txt** — Fill template with registry metadata
10. **Generate CODEBOOK.csv** — One row per series, 16 columns
11. **Validate** — Run D01-D17 validation rules
12. **Remove Build Artifacts** — Delete .tex, .aux, .log; remove empty `Supplementary/`

## Commands

| Command | Purpose |
|---------|---------|
| `/anu-drive generate [project_path]` | Generate a complete Drive package from project outputs |
| `/anu-drive validate [drive_folder]` | Validate an existing Drive package against all rules |
| `/anu-drive update [drive_folder]` | Regenerate specific components (master file, PDF, or README) |
| `/anu-drive manifest [project_path]` | Preview what would be generated without creating files |

### Generate Options

| Flag | Description | Default |
|------|-------------|---------|
| `--version X.Y` | Set package version | From registry or date |
| `--no-csv` | Skip CSV generation (Excel only) | Include CSV |
| `--no-supplementary` | Skip non-time-series data | Include all |
| `--series S001,S002` | Generate for specific series only | All series |
| `--draft` | Skip PDF compilation (placeholder PDF) | Full compilation |

## Acceptance Gates

| Gate | Criteria | Effect |
|------|----------|--------|
| SHARE-READY | All D01-D17 FAIL-severity rules pass, scrubbing verified | Package is ready for external sharing via Google Drive |
| DRAFT | D01 (folder structure) + D07/D08/D09 (scrubbing) pass | Package is usable for internal review; methodology PDF may be placeholder |
| NOT READY | Any FAIL-severity rule fails | Package must not be shared; fix blocking issues first |

## Validation Rules

| Rule | ID | Description | Severity |
|------|----|-------------|----------|
| Folder structure | D01 | Root contains README.txt, CITATION.txt, codebook CSV, master XLSX, master CSV, methodology PDF, Series/ | FAIL |
| Master file completeness | D02 | Every series with `status != "data_unavailable"` and `content_type == "time_series"` present | FAIL |
| Series library completeness | D03 | Every series in the master file has a corresponding Extenbook in Series/ | FAIL |
| Naming convention | D04 | All files follow the naming patterns | WARN |
| Methodology PDF integrity | D05 | PDF opens, has TOC, has one section per series, has all four appendices | FAIL |
| README accuracy | D06 | README file listing matches actual folder contents | WARN |
| No secrets | D07 | No API keys, tokens, or passwords in any file | FAIL |
| No absolute paths | D08 | No drive-letter paths, `/home/`, `\\` paths in any text file | FAIL |
| No the workspace references | D09 | No "the data repository", "Council", "the workspace", "reference project I" in any file | FAIL |
| CSV/XLSX consistency | D10 | CSV and XLSX Sheet 1 contain identical data | FAIL |
| Year formatting | D11 | Year column contains integers only | FAIL |
| No empty series | D12 | No series column is entirely blank | WARN |
| Extenbook sheet count | D13 | Every Extenbook has exactly 4 sheets | WARN |
| PDF page count | D14 | Methodology PDF has at least (N_series * 2 + 10) pages | WARN |
| Supplementary cleanup | D15 | Supplementary/ folder is absent if empty | WARN |
| Citation file | D16 | CITATION.txt exists with formatted citation and BibTeX entry | FAIL |
| Codebook completeness | D17 | Codebook CSV has 16 columns, correct headers, one row per series | FAIL |

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every action (generate, validate, update) | `{action, project, version, timestamp, gate_result, validation_results}` |
| `NARRATIVE.md` | Every action | Human-readable summary of generation results, missing series, and validation status |
| `ANU_LEDGER.json` | Stage 8b completion | Patch: `drive_coverage` updated; package marked as prepared with version and series count |
| `PIPELINE_STATE.json` | Generate/validate completion | `stage_8b_drive` block updated with gate result, version, artifact path |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Replicator** (Stage 5) | Upstream — source of all constructed data and Extenbooks | `data/final-data/` → master file + Series/ |
| **Anu Chopped** (Stage 6a) | Upstream — master CSV follows Chopped format conventions | Chopped CSVs → master CSV format |
| **Anu Extenbook** (Stage 6b) | Upstream — individual series files are Extenbooks with standardized renaming | Extenbooks → `Series/` folder |
| **Anu Publish** (Stage 8a) | Sibling channel — Publish targets GitHub, Drive targets Google Drive | Independent outputs from same upstream |
| **Anu Archive** (Stage 8c) | Sibling channel — Archive mirrors the Drive package into its `data/` directory | Drive package → Archive `data/` |
| **Anu Review** | Quality gate — Drive package should only be generated after review score >= 85% | Review score → generate prerequisite |
| **Anu Ledger** | Coverage tracker — Drive generation is a ledger event | Ledger updated on completion |
| **Anu Research** (Stage 1) | Content source — research.json entries populate the methodology PDF | `S###_research.json` → methodology theoretical context |
| **Anu Build** | Orchestrator — Drive is Stage 8b | Stage gate checked; `PIPELINE_STATE.json` updated |

### Pipeline Context

- **Pipeline Stage**: 8b (DISTRIBUTION — Drive)
- **Upstream**: Stage 5 Replicator, Stage 6 Chopped + Extenbook
- **Downstream**: Stage 8c Archive (mirrors Drive into `data/`)
- **Key Handoff**: The Drive folder IS the handoff — it leaves the workspace and goes to the recipient

## Scrubbing Protocol

### Automatic Scrubbing (during generation)

1. **Path sanitization**: Replace all absolute paths with relative references or remove entirely
2. **API key removal**: Strip any API keys found in Extenbook Provenance sheets
3. **Internal reference removal**: Remove references to internal organizational platforms, infrastructure directories, or project-specific tooling
4. **Agent references**: Remove Claude Code / agent workflow references from any metadata

### Manual Review Checklist

- [ ] Open each Extenbook Provenance sheet — verify no internal paths in References section
- [ ] Open master Excel — verify no hidden sheets, no comments with internal info
- [ ] Open methodology PDF — verify no internal tool references
- [ ] Open README.txt — verify contact info is correct and intended for external sharing

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Include raw API data | Clutters the package, may contain API keys; only include final constructed series |
| 2 | Include .tex source in the Drive package | Non-technical users can't use LaTeX; compile to PDF, keep .tex in Technical/ |
| 3 | Include Python scripts | This isn't a replication package; use anu-publish for that channel |
| 4 | Manually create Extenbooks | Diverges from registry, will be stale; always generate from Replicator output |
| 5 | Use Markdown for README | Renders as plain text in many viewers; use .txt with ASCII formatting |
| 6 | Use version "latest" or omit version | Recipients can't track which data they have; always version explicitly |
| 7 | Include `data_unavailable` series | Confusing empty columns; exclude entirely, note in methodology |
| 8 | Include agent handoff docs | Internal workflow artifacts; strip all HANDOFF_*.md files |

## Data Repository Integration

Google Drive distribution does NOT include the data repository source data (consumers can `/data-repository-checkout` themselves). Drive bundles include only project-derived series + the project's PROVENANCE manifests as breadcrumbs.

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-05-12 | Initial release — folder structure, master file spec, series library, methodology PDF, README template, validation rules, generation process, LaTeX specification |
| 1.1 | 2026-05-14 | Shipped `generate_drive_package.py` — canonical generator. Master XLSX single sheet (time-series only); cross-sectional series ship as individual workbooks. Validation rules advisory in v1.1. |
| 1.1.1 | 2026-05-15 | Generator robustness: fallback paths, auto-detect Chopped format, synthesize drive_config from top-level registry fields. Validated against Author-Tonak (reference project A) project layout. |
| 2.0 | 2026-05-16 | Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 8b — DISTRIBUTION Drive), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. All substantive content preserved including 6 components, 12-step generation process, D01-D17 validation rules, LaTeX specification, scrubbing protocol, and codebook specification. |
| 2.1 | 2026-09-23 | Anu Framework v12.4: `generate_drive_package.py` docstring no longer names a framework version (it said v12.2); the release of record is `tools/VERSION.txt`. No behaviour change. |

---

## Canonical references

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.
- [`SERIES_REGISTRY_SCHEMA.md`](../../docs/SERIES_REGISTRY_SCHEMA.md) — the formal `series_registry.json` schema.

---

*Part of the Anu Framework v12.4 — Consumer Distribution Package*
