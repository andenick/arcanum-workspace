---
name: anu-architecture
description: "Standardized framework for bespoke econometric data construction and analysis projects. Scaffolds folder structure, creates orchestrators, manages 8-phase script pipelines (S/L/P/V/M/A/O/E). Documents canonical cache schemas for BEA NIPA, BLS, and FRED responses."
metadata:
  version: "3.0"
  when-to-use: "User needs to set up a new data analysis/econometric project, run a research pipeline, scaffold an Anu Architecture workspace, check Anu Architecture project status, or parse a cached BEA/BLS/FRED API response with the canonical schema."
  search-hints: "anu-architecture architecture data econometrics panel analysis pipeline scaffold init research study cache bea bls fred schema reader"
  argument-hint: "[init|status|run|checklist|version] [project_path]"
  requires: anu-ingestion, anu-replicator
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Edit, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Individual script discovery is 01–99: explicitly exclude the XX00 orchestrator from its own glob. Missing API credentials without a usable pinned cache leave loading incomplete. Preserve raw, final and adjusted data separately; Setup S-prefix is a script namespace, not a series-ID error.

# Anu Architecture v3.0

Standardized, self-contained architecture for bespoke econometric data construction and analysis projects. Lives inside a project's `Technical/AnuArchitecture/` folder and provides a unified, chronological, self-documenting framework where every script, dataset, output, and decision is tracked in a single contained structure.

*Lineage: an earlier prototype v1.0 -> v1.1 -> AnuData v2.0 (May 2026) -> Anu Architecture v2.1 (May 2026) -> Anu Architecture v3.0 (May 2026)*

---

## Stage Position

**Infrastructure** — invoked at Stage 0 (INVENTORY) by anu-build for format standard validation; provides the architectural foundation for original research projects.

---

## Inputs

| Input | Source | Required |
|-------|--------|----------|
| User responses to interactive prompts | `/anu-architecture init` | Yes (for init) |
| `project_registry.json` | Prior init or manual creation | Yes (for status/run) |
| `Inputs/` directory | framework-standard project | Yes |
| `CHECKLIST.md` | Prior init | Yes (for status) |

---

## Outputs

| Output | Location | Description |
|--------|----------|-------------|
| Full folder structure | `Technical/AnuArchitecture/` | 8-phase scaffold |
| Master orchestrator | `run.R` / `run.py` / `run.do` | Single-entry-point pipeline runner |
| `project_registry.json` | Root of AnuArchitecture | Study configuration and datasets |
| Phase orchestrators | `code/{phase}/XX00_*.ext` | Auto-discovery runners per phase |
| `DECISION_LOG.md` | Root | Structured decision record |
| `CHECKLIST.md` | Root | Auto-populated validation checklist |
| Documentation templates | `docs/` | METHODOLOGY.md, DATA_SOURCES.md, VARIABLE_CODEBOOK.md, ASSUMPTIONS.md |
| L## / A## stubs | `code/loading/`, `code/analysis/` | Per-source and per-study script stubs |

---

## Commands

| Command | Description |
|---------|-------------|
| `/anu-architecture init` | Interactive project setup: prompts for language, studies, data sources |
| `/anu-architecture status` | Check current state: scripts, data, outputs, study progress |
| `/anu-architecture checklist` | Display CHECKLIST.md with completion status |
| `/anu-architecture version up` | Archive current state, increment version, update VERSION_LOG.md |
| `/anu-architecture version log` | Display VERSION_LOG.md evolution history |
| `/anu-architecture version archive` | List all archived versions with dates and descriptions |

---

## Core Principles

1. **Containment**: Everything in one folder. Zip it and hand it to a reviewer.
2. **Chronological Legibility**: Numbered scripts run in a defined order. Anyone can reconstruct the pipeline.
3. **Separation of Concerns**: Raw data is never modified. Manual adjustments are clearly delineated from programmatic processing.
4. **Reproducibility Without Agents**: The entire pipeline runs via a single master orchestrator (e.g., `Rscript run.R` or `python run.py`) without AI agent intervention.
5. **Audit Trail**: Every transformation, parameter choice, and model run is logged in structured JSON.
6. **Exploration Preservation**: Exploratory work feeds `data/scratch/` (ephemeral); conclusions go to DECISION_LOG.md. E## scripts are never deleted — they are the permanent record of the research process.
7. **No Synthetic Data**: Every value in every CSV must come from a real, documented source. If data is unavailable, the series is `data_unavailable` — never filled with trends, noise, or estimates. `np.random` in a data construction script is always wrong.
8. **Public Reproducibility**: Every L## script must either call a public API or include a comment with the public download URL. No private data paths in the pipeline.
9. **Source Specification Before Code**: Before writing any L## or P## script, produce a Source Specification listing: variable name, source agency, table/series ID, units, frequency, URL, and date range.
10. **No Proxies Without Justification**: If the exact source is unavailable, document why and what proxy is used. Proxies must be flagged in project_registry.json with `"proxy": true` and a justification.

---

## Relationship to Anu Framework

Anu Architecture is a **first-class skill within the Anu Framework**, complementing Anu Replicator:

| | Anu Replicator | Anu Architecture |
|---|---|---|
| **Purpose** | Replicate published data series | Original econometric research and empirical analysis |
| **Phases** | L## + P## + V## + M## (4 phases) | S## + L## + P## + V## + M## + A## + O## + E## (8 phases) |
| **Central config** | `series_registry.json` | `project_registry.json` |
| **Language** | Python only | Any (R, Python, Stata, Mixed — user-configured) |
| **Validation** | Reference value checks inside P## | Dedicated V## phase with standardized checklist |
| **Analysis** | Not applicable (replication only) | Full econometric estimation, robustness, diagnostics |
| **Home** | `Technical/ANU_REPLICATOR/` | `Technical/AnuArchitecture/` |

A project can have **both** `Technical/ANU_REPLICATOR/` and `Technical/AnuArchitecture/`. They share the L##/P## naming convention and auto-discovery pattern but serve different purposes.

### Legacy folder name

Projects scaffolded before the May 2026 rename used `Technical/AnuData/` rather than `Technical/AnuArchitecture/`. Both layouts are functionally identical; the framework does not force a migration.

---

## The Eight Prefixes

| Prefix | Name | Purpose | Reads From | Writes To |
|--------|------|---------|------------|-----------|
| **S##** | Setup | Package installation, workspace config, environment variables, API keys, path validation | (system) | `logs/setup/` |
| **L##** | Load | Load raw data from files AND APIs into standardized format. Handles caching, vintage tracking. | `data/user-inputs/` + external APIs + project `Inputs/` | `data/raw-data/` |
| **P##** | Process | Clean, transform, merge, reshape, construct analysis-ready datasets | `data/raw-data/` | `data/int-data/` + `data/final-data/` |
| **V##** | Validate | Data integrity, completeness, distributions, cross-checks. Also model diagnostics after analysis. | `data/final-data/` or `outputs/analysis/` | `logs/validation/` + `outputs/validation/` |
| **M##** | Manual Adjust | Documented, justified manual corrections with full audit trail. Never modify `final-data/`. | `data/final-data/` | `data/adjusted-final-data/` |
| **A##** | Analyze | Econometric estimation, statistical tests, model fitting. Includes robustness and comparison. | `data/final-data/` or `data/adjusted-final-data/` | `outputs/analysis/` |
| **O##** | Output | Publication-quality tables, figures, reports, LaTeX, PDF generation. **Runs LAST.** | `outputs/analysis/` | `outputs/deliverables/` |
| **E##** | Explore | Standalone exploratory scripts. Outputs are ephemeral (`data/scratch/`). Never deleted. | Any | `data/scratch/` |

## Running Order

```
S## -> L## -> P## (+ E## runs concurrently) -> V## -> M## -> A## -> V## (diagnostics) -> O## (LAST)
```

---

## Script Conventions

- **XX00**: Orchestrator script — auto-discovers and runs XX01-XX99 via glob pattern `XX[0-9][0-9]_*.ext`
- **XX01-XX99**: Individual scripts, numbered to reflect execution order
- **Numbers mean execution order, nothing else.** No reserved ranges, no semantic sub-bands.
- Every script must include a standard header block declaring Purpose, Inputs, Outputs, and Dependencies.
- Naming pattern: `XX##_descriptive_name.ext` (e.g., `L01_load_failing_banks.py`)
- **Letter suffixes (A01b, P03b) are NOT allowed** — they are invisible to the orchestrator glob and break pipeline discovery. Renumber instead.
- **Only the 8 defined phase prefixes are valid**: S, L, P, V, M, A, O, E.

## Script Header Standard

Every script (XX01+, not XX00 orchestrators) must begin with a header block:

```python
"""
P07: Construct Marxian Variables
================================
Phase:   Processing
Purpose: Compute lending rate, economy profit rate, and interest-profit
         spread for Marxian credit theory tests.

Inputs:
  - data/int-data/unified_panel.parquet  (from P04)
  - data/raw-data/fred_macro.parquet     (from L07)

Outputs:
  - data/int-data/unified_panel.parquet  (adds 3 columns)

Dependencies:
  - P04 must have run (unified_panel must exist)
  - L07 must have run (fred_macro must exist)

Studies: STUDY_04_COINTEGRATION
"""
```

Required fields: Script ID & title, Phase, Purpose, Inputs (with source script in parentheses), Outputs, Dependencies.

## Renumbering Protocol

When inserting, removing, or reordering scripts within a phase, complete ALL steps:

1. **Rename files** to new numbers
2. **Update script headers** — script ID lines and Dependencies references
3. **Update project_registry.json** — all script ID references
4. **Update CHECKLIST.md** — all `XX##: description` lines
5. **Update DECISION_LOG.md** — search for old script IDs, add DEC entry documenting the renumbering
6. **Update VERSION_LOG.md** — add note to current version entry (do NOT rewrite historical entries)
7. **Preserve logs** — do NOT rename references in old log entries
8. **Verify orchestrator** — run `--dry-run` to confirm correct discovery order

---

## Folder Structure

```
Technical/AnuArchitecture/
|
+-- README.md                          # Project overview, running instructions
+-- run.R                              # Master orchestrator (language-specific)
+-- project_registry.json              # Single source of truth for study config
+-- DECISION_LOG.md                    # Structured record of all design decisions
+-- CHECKLIST.md                       # Auto-generated validation/analysis checklist
|
+-- code/                              # ALL scripts
|   +-- setup/          S##
|   +-- loading/        L##
|   +-- processing/     P##
|   +-- validation/     V##
|   +-- manual/         M##
|   +-- analysis/       A##
|   +-- outputs/        O##
|   +-- exploration/    E##
|
+-- data/                              # ALL data
|   +-- user-inputs/
|   +-- raw-data/
|   |   +-- LOAD_LOG.json
|   +-- int-data/
|   |   +-- PROCESSING_LOG.json
|   +-- final-data/
|   |   +-- DATA_DICTIONARY.md
|   +-- adjusted-final-data/
|   |   +-- ADJUSTMENT_MANIFEST.json
|   +-- scratch/
|
+-- outputs/                           # ALL outputs (internal to Anu Architecture)
|   +-- validation/
|   +-- analysis/
|   +-- exploration/
|   +-- deliverables/
|       +-- tables/
|       +-- figures/
|       +-- reports/
|       +-- OUTPUT_CATALOG.json
|
+-- utils/                             # Shared utility code
|   +-- paths.R
|   +-- config_loader.R
|   +-- transforms/
|   +-- estimators/
|   +-- diagnostics/
|   +-- io/
|   +-- logging/
|
+-- logs/                              # Execution and audit logs
|   +-- setup/
|   +-- validation/
|   +-- runs/
|
+-- shiny/                             # Interactive visualization (optional)
|
+-- tests/                             # Automated tests (optional)
|
+-- docs/                              # Study documentation
    +-- METHODOLOGY.md
    +-- DATA_SOURCES.md
    +-- VARIABLE_CODEBOOK.md
    +-- ASSUMPTIONS.md
```

---

## project_registry.json

Single source of truth for study configuration:

```json
{
  "version": "3.0.0",
  "project": "Project Name",
  "architecture": "Anu Architecture v3.0",
  "language": "R",
  "author": "Author Name",

  "studies": {
    "STUDY_01": {
      "name": "Study Name",
      "method": "Estimation method",
      "dependent_variable": "variable_name",
      "key_prediction": "description",
      "analysis_scripts": ["A01"],
      "status": "PENDING"
    }
  },

  "datasets": {
    "main_panel": {
      "description": "Dataset description",
      "loading_scripts": ["L01", "L02"],
      "processing_scripts": ["P01", "P02"],
      "format": "parquet"
    }
  }
}
```

---

## Data Flow

```
Project Inputs/ (read-only, standard project layout)
    | L## (loads, never modifies source)
data/raw-data/
    | P## (transforms)
data/int-data/ (intermediate checkpoints)
    | P## (final construction)
data/final-data/ (analysis-ready)
    | V## (validates)
    | M## (manual adjustments if needed)
data/adjusted-final-data/ (if adjustments applied)
    | A## (estimation + robustness)
outputs/analysis/ (results)
    | V## (model diagnostics)
    | O## (LAST -- formats for publication)
outputs/deliverables/ (tables, figures, reports)
    | manual promote
Project Outputs/YYYY.MM.DD Description/ (the workspace convention)
```

**Primary data format**: Apache Parquet (fast, compact, preserves types). CSV only for `data/user-inputs/` (human-editable) and final deliverables when CSV is the target format.

---

## Manual Adjustment Standards

Every M## adjustment requires **all five** of:

1. **Specific reason**: Why this adjustment is necessary (not "data looks wrong")
2. **Evidence**: Source documentation proving the adjustment is correct
3. **Original values**: Exact values before adjustment
4. **Adjusted values**: Exact values after adjustment
5. **Reversibility**: Can this be undone? How?

Adjustments are written to `data/adjusted-final-data/` — **never** to `final-data/`. The `ADJUSTMENT_MANIFEST.json` records every adjustment with all five fields.

---

## DECISION_LOG.md Format

```markdown
## <decision-ref>: Decision Title (YYYY-MM-DD)

**Decision**: What was decided.

**Rationale**: Why this choice was made.

**Alternatives Considered**:
- Alternative 1 (rejected: reason)
- Alternative 2 (rejected: reason)

**Impact**: What this decision affects going forward.
```

---

## Master Orchestrator

The master orchestrator (`run.R`, `run.py`, or `run.do`) is the single entry point:

```
Rscript run.R                    # Full pipeline: S -> L -> P -> V -> M -> A -> V -> O
Rscript run.R --setup-only       # Just S##
Rscript run.R --load-only        # Just L##
Rscript run.R --from P           # Resume from processing phase
Rscript run.R --test A01         # Run specific script
Rscript run.R --dry-run          # Show what would execute
Rscript run.R --report           # Status report from last run
```

---

## `/anu-architecture init` — Interactive Setup

When invoked, the skill interactively prompts the user for project configuration. **Language is NOT hardcoded** — the skill asks the user to specify their preferred language(s).

### Interactive Prompts

```
/anu-architecture init

> Project name?
> Language? [R / Python / Stata / Mixed]
> Location? [Technical/AnuArchitecture] (default)
> How many studies/tests?
> Study names? (comma-separated)
> Data sources? (comma-separated)
> Include Shiny visualization? [y/N]
> Include automated tests? [y/N]
```

### What `/anu-architecture init` Creates

1. Full folder structure (see above)
2. Master orchestrator (`run.R`, `run.py`, or `run.do`)
3. `project_registry.json` with study stubs
4. All XX00 orchestrator scripts (S00, L00, P00, V00, M00, A00, O00)
5. `utils/paths.R` (or `.py`) with all path constants
6. `README.md` with running instructions
7. `DECISION_LOG.md` (empty template)
8. `CHECKLIST.md` (auto-populated from study configuration)
9. `docs/` templates: METHODOLOGY.md, DATA_SOURCES.md, VARIABLE_CODEBOOK.md, ASSUMPTIONS.md
10. L## stubs for each data source
11. A## stubs for each study
12. `.gitignore` (ignore data/raw-data/, data/int-data/, data/scratch/, logs/)

---

## Public Reproducibility Requirements

### Data Acquisition Priority (MANDATORY for L## scripts)

1. **PUBLIC API** — Always try first (FRED, BEA, BLS, World Bank, IMF). Requires user-provided API key from `config/api_keys.env`.
2. **DOWNLOADED FILE** — If API unavailable or key missing. Script must document the exact public URL.
3. **HDARP EXTRACTION** — Last resort, for methodology text or historical data only available in the book PDF.

### L## Script Source Documentation (MANDATORY)

Every L## script header must include:
```
Source: [Institution Name]
Series/Table: [Specific identifier]
Public URL: [Direct link to data page]
Description: [What this data is]
```

### API Key Management

- Store keys in `config/api_keys.env` (ALWAYS gitignored)
- Ship `config/api_keys.env.example` with placeholder values and FREE registration URLs
- L## scripts MUST gracefully degrade when keys are missing (warn, don't crash)

---

## Evolutionary Versioning (Snake-Shedding Model)

For long-running research projects, Anu Architecture supports evolutionary versioning — discrete versions where each is a complete, self-contained state.

### Version Numbering

```
v0.1  -- Planning (plan document, study definitions)
v0.2  -- Initialized (Anu Architecture scaffolded, environment validated)
v0.3  -- Data loaded (all L## complete, LOAD_LOG verified)
v0.4  -- Panel constructed (all P## complete, validation passed)
v0.5  -- Exploration complete (E## analysis done, specifications refined)
v1.0  -- FIRST COMPLETE PIPELINE (all studies estimated, scorecard produced)
v1.1+ -- Iterations (new data, revised specifications, additional KB entries)
v2.0  -- MAJOR REVISION (structural changes, new theories, new data sources)
```

### Archive Structure

```
Technical/AnuArchitecture/
+-- _archive/
|   +-- v0.1_YYYY-MM-DD/
|   +-- v0.2_YYYY-MM-DD/
+-- _version_history/
    +-- VERSION_LOG.md
    +-- MIGRATION_NOTES.md
```

---

## Assumptions Register

```markdown
## Data Assumptions
- ASM-D01: [Description] -- Source: [KB doc / paper / data inspection]

## Methodological Assumptions
- ASM-M01: [Description] -- Source: [methodology paper]

## Theoretical Assumptions
- ASM-T01: [Description] -- Source: [theory paper]
```

---

## Acceptance Gates

| Gate | Condition |
|------|-----------|
| Init complete | Folder structure created, orchestrator runs `--dry-run` successfully, project_registry.json valid |
| Data loaded | All L## complete, LOAD_LOG.json entries present, no errors |
| Panel constructed | All P## complete, V## data quality pass, PROCESSING_LOG.json complete |
| Analysis complete | All A## run, V## diagnostics pass, CHECKLIST.md items checked |
| Output ready | All O## run, OUTPUT_CATALOG.json populated, deliverables in `outputs/deliverables/` |

---

## Documentation Cascade Writes

| File | When written |
|------|-------------|
| `LOAD_LOG.json` | After every L## script execution |
| `PROCESSING_LOG.json` | After every P## script execution |
| `DECISION_LOG.md` | After every non-trivial methodological decision |
| `CHECKLIST.md` | Items checked off as phases complete |
| `ADJUSTMENT_MANIFEST.json` | After every M## manual adjustment |
| `project_registry.json` | Study status updates after A## completion |
| `OUTPUT_CATALOG.json` | After every O## deliverable generation |
| Run logs (`logs/runs/`) | After every script execution (structured JSON) |

---

## Integration with Anu Framework

| Upstream Skill | Input Artifact | This Skill Uses It For |
|----------------|----------------|------------------------|
| **Anu Ingestion** | `series_registry.json` | Shared naming conventions (L##/P##) |
| **Anu Replicator** | L##/P## patterns | Borrows naming, glob-based auto-discovery, paths pattern |
| **Anu Build** | Stage 0 validation | Validates format standard at project init |
| **Anu Ledger** | Artifact inventory | Can track AnuArchitecture artifacts |
| **Anu Doctor** | Project mode checks | P##-checks validate AnuArchitecture projects |

---

## Anti-Patterns

- **DO NOT** run O## before A## and V## are complete — outputs must reflect validated analysis
- **DO NOT** modify files in `data/raw-data/` — raw data is immutable once loaded
- **DO NOT** use letter suffixes (A01b, P03b) — invisible to orchestrator glob; renumber instead
- **DO NOT** invent new phase prefixes — only S, L, P, V, M, A, O, E are valid
- **DO NOT** write manual adjustments to `data/final-data/` — always use `data/adjusted-final-data/`
- **DO NOT** use `np.random` or fabricated values in data construction scripts
- **DO NOT** reference private data sources in L## scripts intended for public repos
- **DO NOT** skip the Dependencies field in script headers — it is the safety mechanism for renumbering
- **DO NOT** delete E## exploration scripts — they are the permanent record of the research process

---

## Skill Evolution Log

### Learning L001 (2026-04-05, first applied research project)

**Context**: First real-world application (as an earlier prototype) to a research project.

**Findings**:
1. Added evolutionary versioning (snake-shedding model) for long-running research projects.
2. Added assumptions register for defensible claims.
3. V## phase explicitly split into "data quality" (pre-analysis) and "model diagnostics" (post-analysis).
4. E## exploration scripts confirmed as invaluable — "never delete" rule is essential.
5. Source attribution must be first-class — every decision needs a citation trail.
6. The project_registry.json "studies" structure works well for multi-test projects.

### Learning L002 (2026-05-09, Anu Framework Integration)

**Context**: Renamed from the earlier prototype name to AnuData Architecture and integrated as a first-class Anu Framework skill.

### Learning L003 (2026-05-15, Framework-Name Consistency)

**Context**: Renamed from AnuData Architecture to Anu Architecture for framework-name consistency. Skill folder renamed `anu-data/` to `anu-architecture/`; project-level folder default became `Technical/AnuArchitecture/`; existing projects with `Technical/AnuData/` remain valid.

---

## Version History

- **v1.0** (April 2026) — Initial release (earlier prototype name, v1.0)
- **v1.1** (April 2026) — Added evolutionary versioning, assumptions register, version commands
- **v2.0** (May 2026) — Renamed to AnuData Architecture; integrated as Anu Framework skill
- **v2.1** (May 2026) — Renamed to Anu Architecture for framework-name consistency; documented canonical cache schemas for BEA NIPA, BLS, FRED
- **v3.0** (May 2026) — Rewritten to v12.0 common template. Added stage position, cascade writes, acceptance gates, anti-patterns sections. Updated `part-of` to Anu Framework v12.0.

---

## Data Repository Integration

the data repository checkouts are first-class cached inputs. When this skill scaffolds an Anu project and documents canonical cache schemas, treat each `Inputs/data-repository/[SOURCE]/` checkout as a cache entry with:

- **Schema source**: `<data-repository>/[SOURCE]/README.md` (per-source schema, when populated by the data repository revamp Phase 3.4)
- **Invalidation criterion**: PROVENANCE.md `expiry` field, or hash mismatch with canonical
- **Refresh procedure**: re-checkout from `<data-repository>/[SOURCE]/` (future: `/data-repository-checkout SOURCE` command)

Existing BEA NIPA / BLS / FRED cache schemas in this skill should cross-reference the corresponding `data-repository/DATA/{BEA|BLS|FRED}/` canonical layouts. Where the project-local cache schema diverges from the data repository's, document why.

Canonical reference: `docs/DATA_REPOSITORY_INTEGRATION_SPECIFICATION.md`.

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

---

*Part of the Anu Framework v12.4 — Bespoke Econometric Research Architecture*
*Lineage: an earlier prototype v1.0 (2026-04-05) -> v1.1 (2026-04-06) -> AnuData v2.0 (2026-05-09) -> Anu Architecture v2.1 (2026-05-15) -> Anu Architecture v3.0 (2026-05-16)*
