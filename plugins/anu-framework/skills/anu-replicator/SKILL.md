---
name: anu-replicator
description: "Self-contained, versioned replication package with four-phase architecture (Loading L## + Processing P## + Validation V## + Manual Adjustment M##). v3.1 prescribes a `lib/` shared-helpers layout (`lib/data/`, `lib/transforms/`, `lib/validation/`, `lib/io/`) so cross-series patterns (BookColumnLoader, BenchmarkValidator, cached-API readers, IO matrix utilities) live in one canonical place rather than being re-implemented per series. A single orchestrator script reproduces all data series without agent intervention; includes hash audit trail and exploration scripts. Stage 5 of the Anu Framework pipeline; writes STEP_LOG, NARRATIVE, and LEDGER patches on every action."
metadata:
  version: "4.3"
  patch-level: "4.3.2"
  when-to-use: "User needs to build or run a self-contained replication package, create reproducible data pipelines, bundle data construction code, or organize shared helpers across L##/P##/V## scripts."
  search-hints: "replicator reproduce package loading processing script bundle reproducible lib helpers shared utilities loader validator cache"
  argument-hint: "[action] [target]"
  requires: anu-ingestion, anu-research, anu-extension
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Apply direct-level-only -F guard everywhere. Formula components must come from their declared component arms, never a combined-ratio fallback. Any M adjustment to validated data requires affected V/anchor checks rerun on the final exported bytes. Failed validation cannot be summarized as completed/certified. Require bundled mirror parity before replay; retain failed replay attempts and all six real controls. Replay closure does not demonstrate OS isolation.

# Anu Replicator v4.3

**Stage 5 — REPLICATION**

A **versioned, self-contained replication package** with a four-phase architecture (Loading, Processing, Validation, Manual Adjustment). No agent is needed to run the replicator — a researcher clones the package, sets API keys, runs `python replicate.py`, and gets complete, validated output with a full SHA-256 hash audit trail.

## Canonical Script Naming

Loader/processor/validator filenames use the **compact form**:

- **L01 loaders**: `L01_<sid>.py`  (e.g., `L01_S001.py`)
- **P02 processors**: `P02_<sid>.py`  (e.g., `P02_S001.py`)
- **V03 validators**: `V03_<sid>.py`  (e.g., `V03_S001.py`)

The phase prefix carries the role; the filename stays compact. **No `_load`, `_construct`, `_validate` suffixes** — those forms are non-canonical and `anu-doctor P02` enforces the compact regex.

If you encounter legacy code with suffixed filenames (`L01_S001_load.py`, `P02_S001_construct.py`, `V03_S001_validate.py`), rename them and update every import / cross-reference. reference project A is already compliant; reference project B has a known per-project migration backlog.

## Stage Position

Stage 5 — REPLICATION

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| Series registry | `series_registry.json` (canonical: `Technical/series_registry.json`; mirror: `config/series_registry.json`) | Yes |
| Research dossiers | `data/user-inputs/research/S###_research.json` | Yes |
| Chopped input CSVs | `data/user-inputs/chopped/` | Yes |
| API configuration | `config/api_config.json` | Yes |
| API keys | `config/api_keys.env` | For API-dependent series |
| Validation config | `config/validation_config.json` | For V## scripts |
| Adjustment manifest | `config/ADJUSTMENT_MANIFEST.json` | For M## scripts |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Final series CSVs | `data/final-data/series/S###_final.csv` | CSV |
| Chopped CSVs | `data/final-data/chopped/` | CSV (Anu Chopped format) |
| Extenbook workbooks | `data/final-data/extenbooks/S###_extenbook.xlsx` | Excel |
| Chapter CSVs (viz) | `data/final-data/shiny/chapter_NN.csv` | CSV |
| Series catalog (viz) | `data/final-data/shiny/series_catalog.json` | JSON |
| Subsource metadata (viz) | `data/final-data/shiny/SUBSERIES_METADATA.json` | JSON |
| Figure CSVs | `data/final-data/figures/FigN.M.csv` | CSV |
| Load log | `data/raw-data/LOAD_LOG.json` | JSON |
| Process log | `data/final-data/PROCESS_LOG.json` | JSON |
| Validation report | `data/final-data/VALIDATION_REPORT.json` | JSON |
| Adjustment manifest | `config/ADJUSTMENT_MANIFEST.json` | JSON |
| Replication report | `data/final-data/reports/REPLICATION_REPORT.md` | Markdown |
| Provenance index | `provenance/provenance_index.json` | JSON |
| Decision log | `docs/DECISION_LOG.md` | Markdown |
| Assumptions log | `docs/ASSUMPTIONS.md` | Markdown |

## Commands

| Command | Description |
|---------|-------------|
| `/anu-replicator init [project]` | Scaffold replicator package structure |
| `/anu-replicator bundle [chapter]` | Bundle user-inputs for a chapter |
| `/anu-replicator create-loader [series_id]` | Generate L## script for a series |
| `/anu-replicator create-processor [series_id]` | Generate P## script for a series |
| `/anu-replicator run` | Execute replicate.py (full: L00 → P00 → V00 → M00) |
| `/anu-replicator run --load-only` | Execute loading phase only |
| `/anu-replicator run --process-only` | Execute processing phase only |
| `/anu-replicator run --validate-only` | Execute validation phase only |
| `/anu-replicator run --manual-only` | Execute manual adjustments only |
| `/anu-replicator run --skip-validation` | Run L00 → P00 → M00, skip V00 |
| `/anu-replicator run --skip-manual` | Run L00 → P00 → V00, skip M00 |
| `/anu-replicator run --full` | Full run including viz export and ledger |
| `/anu-replicator run --provenance` | Generate/update provenance_index.json |
| `/anu-replicator run --series S001 S002` | Specific series only |
| `/anu-replicator run --chapter 2` | All series in a chapter |
| `/anu-replicator run --dry-run` | Verify inputs, don't fetch APIs |
| `/anu-replicator run --report` | Generate report from existing outputs |
| `/anu-replicator validate` | Verify package completeness |

---

## Design Philosophy

1. **Self-contained**: All inputs, code, and configuration in one package
2. **Four-phase**: Loading (L##), Processing (P##), Validation (V##), and Manual Adjustment (M##) are cleanly separated
3. **Numbered scripts**: Execution order is explicit via L##, P##, V##, and M## numbering
4. **Registry-driven**: `series_registry.json` is the single source of truth
5. **Dynamic paths**: All paths resolved via `pathlib`, no hardcoded paths
6. **Detailed reporting**: Every series prints construction tree, validation status, and coverage
7. **Graceful degradation**: Missing API keys skip affected series, never crash the whole run
8. **No synthetic data**: Every value must come from a real source. If data is unavailable, the series is marked `data_unavailable` — never filled with estimated trends, random noise, or interpolated placeholders. Missing data is missing, not fabricated.

---

## Public Distribution Requirements

When a replicator package is intended for public release (GitHub, journal submission):

### Data Acquisition Priority

L## scripts acquire data in this priority order:
1. **PUBLIC API** (FRED, BEA, BLS, World Bank) — always try first
2. **DOWNLOADED FILE** — if API unavailable (document exact URL)
3. **HDARP EXTRACTION** — last resort (methodology text from book PDF)

### L## Script Docstring Standard

Every loading script must include:
```python
"""
L##: [Series Name]
Phase: Loading
Source: [Institution]
Series/Table: [Identifier]
Public URL: [Direct link]
API: [Name] (free key: [registration URL])
Fallback: [Manual download instructions]
Original Data: (the author's public data page)
"""
```

### README Requirements

Project README must include:
1. **Prerequisites**: Python version, `pip install -r requirements.txt`
2. **API Keys**: List all required keys with FREE registration links
3. **Quick Start**: `cp config/api_keys.env.example config/api_keys.env` → edit → `python replicate.py`
4. **Data Sources Table**: Institution, API, URL, series used
5. **License**: Data usage terms

### .gitignore (MANDATORY)

Must exclude: `api_keys.env`, `data/raw-data/api/`, `__pycache__/`

See `docs/GIT_PROTOCOL.md` for the full standard.

---

## Four-Phase Architecture

### Phase 1: Loading (L## scripts)

**Purpose**: Acquire all data — parse user-provided files and fetch API data.

**Input**: `data/user-inputs/` (read-only, human-provided)
**Output**: `data/raw-data/` (machine-fetched, never hand-edited)

Scripts in `scripts/loading/`:

| Script | Description |
|--------|-------------|
| `L00_load_all_data.py` | Orchestrator: discovers and runs all L## scripts in order |
| `L01_<sid>.py` | Loads a specific series (compact form, e.g., `L01_S001.py`) |
| `L02_load_[name].py` | Next series... |
| ... | One L## per series |

Each L## script:
1. Reads `series_registry.json` for its series config
2. Parses user-provided Chopped CSV from `data/user-inputs/chopped/`, validates, writes to `data/raw-data/parsed/S###_parsed.csv`
3. If API extension configured: fetches raw data, saves to `data/raw-data/api/{API}_{SERIES_ID}_{YYYYMMDD}.json`
4. If manual download required: checks `data/user-inputs/chopped/` for file, warns if missing
5. Returns `LoadResult(series_id, status, obs_count, vintage_date, output_files)`

`L00` writes `data/raw-data/LOAD_LOG.json`:

```json
{
  "run_date": "2026-03-07T14:30:00Z",
  "results": [
    {
      "series_id": "S001",
      "status": "SUCCESS",
      "chopped_parsed": "parsed/S001_parsed.csv",
      "api_file": "api/FRED_INDPRO_20260307.json",
      "vintage_date": "2026-03-07",
      "obs_count": 1272
    }
  ]
}
```

### Phase 2: Processing (P## scripts)

**Purpose**: Construct, extend, validate, and format all data series.

**Input**: `data/user-inputs/` + `data/raw-data/`
**Output**: `data/final-data/`

Scripts in `scripts/processing/`:

| Script | Description |
|--------|-------------|
| `P00_process_all_data.py` | Orchestrator: discovers and runs all P## scripts in order |
| `P02_<sid>.py` | Processes a specific series (compact form, e.g., `P02_S001.py`) |
| ... | One P## per series |

Each P## script:
1. Reads `series_registry.json` for construction steps and transforms
2. Loads parsed data from `data/raw-data/parsed/`
3. Loads API data from `data/raw-data/api/`
4. Loads research notes from `data/user-inputs/research/S###_research.json`
5. Executes construction steps in order, verifying each transform against the registry formula
6. Extends with API data using configured splice method
7. **Adds extension columns to `data_dict`**: For every extended series, the P## script must add both `S###-EXT` (raw API data from splice year onward) and `S###-F` (re-indexed API data overlapping with the previous subsource at the splice point) to the `data_dict` before writing chopped CSVs. Formula: `S###-F[t] = prev_subsource[splice_year] * (API[t] / API[splice_year])`
8. Validates against reference values
9. Writes to `data/final-data/series/S###_final.csv`
10. Writes Anu Chopped CSV to `data/final-data/chopped/`
11. Writes Anu Extenbook Excel to `data/final-data/extenbooks/`
12. **Returns result dict including `data_dict`** — a mapping of subseries IDs to pandas Series. This is consumed by the Visualization Export phase.

`P00` writes `data/final-data/PROCESS_LOG.json` (with SHA-256 hashes and timing per series) and `REPLICATION_REPORT.md`.

#### `data_dict` Return Contract

Every P## script **must** include `result["data_dict"] = data_dict` before returning. The `data_dict` maps subseries IDs (e.g., `"S026-A"`) to their pandas Series objects. The Visualization Export phase depends on this to produce chapter-level CSVs with aliased column names.

**Extension column requirement**: For extended series, `data_dict` must include both `S###-EXT` (raw API data) and `S###-F` (re-indexed extension data) in addition to the original subsources. These columns are written into the chopped CSV and consumed by the Shiny app for extension trace visibility.

**Registry completeness requirement**: The `SUBSERIES_METADATA.json` generated during viz export depends on every subseries in `series_registry.json` having non-null `period`, `units`, and `name` fields. Missing fields cause degraded visualization labels (e.g., "?-?" instead of "1860-2010"). Agents must validate registry completeness before running the viz export.

### Phase 3: Validation (V## scripts)

**Purpose**: Verify all processed data against reference values, range checks, continuity constraints, and hash integrity before producing final outputs.

**Input**: `data/final-data/` (P## outputs)
**Output**: `data/final-data/VALIDATION_REPORT.json`

Scripts in `scripts/validation/`:

| Script | Description |
|--------|-------------|
| `V00_validate_all.py` | Orchestrator: discovers and runs all V## scripts in order |
| `V01_reference_values.py` | Compare outputs against published reference values |
| `V02_range_checks.py` | Verify all values fall within expected bounds |
| `V03_continuity.py` | Check year-over-year continuity (no unexplained jumps) |
| `V04_completeness.py` | Verify no missing years or unexpected NaN gaps |
| `V05_cross_series.py` | Validate cross-series consistency constraints |
| `V06_splice_quality.py` | Assess splice point transition quality for extended series |
| `V07_extension_overlap.py` | Verify extension overlap period correlation |
| `V08_hash_integrity.py` | SHA-256 hash verification of all input and output files |

Each V## script returns a `ValidationResult(script_id, status, checks_passed, checks_failed, details)`. `V00` aggregates results into `VALIDATION_REPORT.json`.

#### Independent Validation Anchors (recommended V04-generation design)

A V## that re-reads the same source the L## loader read and asserts `MAE ≈ 0` is a **round trip** — it proves the reshape plumbing, and is structurally blind to wrong-source and corrupt-source defects. For any project shipping published series, add an **independent-anchor** layer alongside the round-trip checks: assert book-**published** values (printed table/figure cells, reported statistics) the round trip cannot reach, plus a splice-continuity guard and grounded level-plausibility rules. Implement it **once** in `lib/validation/` (an underscore-prefixed anchor lib the orchestrator does not auto-discover) driven by `validation.independent_anchors[]` / `validation.plausibility_rules[]` registry blocks, with a standalone suite runner that writes `ANCHOR_SUITE_REPORT.json`. Prove the checks by expected-red (confirm they fire on known defects before fixing).

Reference `lib/validation/` implementation (archived, read-only): `<archived-project-path>` (registry schema in its module docstring). Full pattern — the three check types, the `max(3σ, 5%)` splice threshold, proof-by-expected-red, and adversarial verification of review findings — in `docs/ANU_VALIDATION_ANCHORS_PATTERN.md`.

#### Mutation harness — `mutation_check.py` (v4.2, ships with this skill)

A validator that no longer bites is worse than none, and anchors/validators decay silently as extension
data shifts values on and off a tolerance boundary. The skill ships a **project-root-parameterized,
registry-driven mutation-testing harness** — `anu-replicator/mutation_check.py` — so projects do not
re-write it (reference project B's `<archived-project-path>` is the frozen reference it was generalized from).

It injects three orthogonal corruptions into each series' *processed* parquet and asserts the **union** of
Layer A (round-trip `V03_<sid>.run()`) and Layer B (the independent-anchor suite) catches each one:

| mutation | corruption | probes |
|---|---|---|
| `scale_+1pct` | every `value` × 1.01 | uniform level bias (tolerance-boundary) |
| `shift_year_+1` | every `year` + 1 | temporal misalignment |
| `swap_2_mid` | swap two mid-region rows differing by >1% | internal value corruption |

A mutation is **CAUGHT** if either layer fires, **BLIND** if both stay green (→ nonzero exit), **EXEMPT**
if the blindness is a documented structural exemption (`mutation_exemptions.json`, cited per finding — e.g.
functional-curve series whose `year` is a point index, or cross-sectional series whose `year` is a constant
stamp). It first confirms the **unmutated baseline PASSES** (else `NOT-RUNNABLE` — never certify a series
whose validators already fire on pristine data). **Canonical safety:** a throwaway `<PROJECT>/` mirror is
built under `tempfile`; `<PROJECT>_PROJECT_ROOT` redirects data reads/writes into it while validator *code*
is imported from the canonical tree. Projects without an anchor lib degrade gracefully to Layer-A-only.

```bash
# Point at any Anu project laid out per this standard (paths overridable via flags):
python mutation_check.py --project-root <ROOT> --anchored          # all anchored series (release gate)
python mutation_check.py --project-root <ROOT> --series S214 S801   # scoped to touched series
python mutation_check.py --project-root <ROOT> --sample 20 --seed 7 # stratified sample
```

**Run it after any change to a loader/processor/validator/anchor lib, and in every release gate** —
`--anchored` must be green (all CAUGHT or documented EXEMPT). Defaults match the reference layout
(`Technical/code`, `Technical/data/processed`, `Technical/series_registry.json`, `SalvagedInputs`); override
with `--code-subdir` / `--processed-subdir` / `--registry-subpath` / `--env-var` for projects that deviate.
Doctrine + case studies: `docs/ANU_VALIDATION_ANCHORS_PATTERN.md` §§7–9.

#### Clean-room and portable replay — `cleanroom_replay.py` (v12.4)

"It runs on my tree" is not reproduction: loaders hide declaration gaps (a path constant in code, a
`try/except` that substitutes a default, a read of a sibling project's cache). The skill ships a
generic replay script, `anu-replicator/cleanroom_replay.py`, that rebuilds outputs from a **declared
closure** only and certifies them with a receipt.

**Declared closure.** Two files, all paths project-relative (a portable package resolves its inputs
relative to itself — `lib/paths.py`):
- `SOURCE_REQUESTS.json` — `{"schema_version": 1, "base_dir": "", "sources": [{"source_id", "path",
  "sha256", "rights", "metadata_evidence": [{"path", "sha256"}]}]}`. Every source is pinned by sha256 and
  carries a `rights` declaration (the same rights anu-publish's roster reads). A source whose bytes no
  longer match its pin is **unfrozen** → FAIL. Optional `base_dir` (v12.4): a project-relative directory
  that every source and metadata `path` is relative to (e.g. a family folder whose SOURCE_REQUESTS use
  family-relative paths); empty or absent = the project root. No rebased copy of the file is needed.
- `REPLAY_SPEC.json` — `project_root`, `source_requests`, `code[]`, `config[]`, `stages[]`
  (`{"name", "argv": ["code/build.py", …]}`), `outputs[]` (the accepted artifacts), a real
  `undeclared_read_probe`, optional `closure_allow[]`, `closure_audit_scope[]`, and
  `compare.provenance_columns[]` (columns excluded from value identity, e.g. a build timestamp).
- `external_inputs[]` (optional, 4.3.2) — the only admission for a file outside the project:
  `{"id", "path": <absolute>, "sha256", "rights"}`. Never copied into the room; the guard lets a
  stage read exactly that file (never write it); re-hashed after the rounds (drift → FAIL); the receipt
  records `external_inputs` as id + sha256 + bytes + rights, never the path.

**What one run does** (`python cleanroom_replay.py --spec REPLAY_SPEC.json --workdir <dir> [--receipt <path>]`):

1. Verifies every pin, copies **only** the declared closure into a fresh room (never an accepted
   output — a seeded room FAILs).
2. **Six negative controls** under the audit-hook guard, each counted only if the guard raised
   *and logged* the denial: undeclared read (the probe — a real, undeclared file in the *original*
   tree, outside the room; a probe that 404s, or one that lives inside the room, is vacuous and
   refused), out-of-room write, pinned-source write, network connect, DNS lookup, subprocess.
3. **Declared-closure audit**: the stages run once in a scoped mirror of the project under a
   *recording* hook; any in-project read that is not declared (code, config, SOURCE_REQUESTS,
   sources, metadata evidence, `closure_allow`) and was not produced earlier in the same run is
   **UNDECLARED → FAIL** — including reads hidden behind `try/except` and absolute reads back into the
   original tree. Fix by mirroring every in-tree read into SOURCE_REQUESTS (or `closure_allow`), never
   by widening the room. `--audit-closure` runs this alone. *Produced* is measured (4.3.1,
   closure-audit rule): every file new or changed in the mirror after a stage (sha256 + file-identity
   snapshot before and after each stage), plus every open-for-write, `os.rename` and `os.replace`
   target — so the P47 safe writer (temp file + `os.replace`) counts. `__pycache__/*.pyc` lookups and
   paths that did not exist before the stage are listed under `probes_not_counted`, never counted. A
   file that existed before the stage, was read, is not declared and was not produced by an earlier
   stage is still UNDECLARED, even if the same stage then rewrites it.
   **Reads outside the room are classified too (4.3.2).** Any existing file read outside the
   mirror — an absolute read back into the original tree, into a sibling closure copy, or anywhere on
   disk — that is not the interpreter's own tree (`sys.prefix`/`base_prefix`/`exec_prefix`, stdlib,
   `site.getsitepackages()`, the user site only when it is on `sys.path`) and not a declared
   `external_inputs` pin is **UNDECLARED_OUTSIDE_ROOM → FAIL** (`undeclared[].class`,
   `undeclared_outside_room` count; out-of-root entries carry the absolute path so a FAIL receipt names
   it). Before 4.3.2 only reads under the declared project root were classified, so a producer with a
   hard-coded workspace root replayed from a closure copy passed the audit and was caught only by the
   guarded round (the reference rebuild <family-B> C20 attempt 1). Import-cache lookups, never-existing paths and
   directory opens outside the room are probes. `os.stat` / `Path.exists` raise no audit event and are
   not seen.
4. **Two offline rounds** in the room under the *rejecting* guard (network, processes, out-of-room
   reads and writes all denied; `PYTHONPATH` popped, `TEMP`/`TMP` inside the room, `SOURCE_DATE_EPOCH`
   fixed). **Values and bytes are compared separately**: round 1 vs round 2 must match in both; round 1
   vs the accepted outputs must match in values (CSV: every non-provenance column, rows sorted; JSON:
   canonical) and the byte result is *reported* (`byte_equal_to_accepted` /
   `byte_different_from_accepted`), never silently merged into one verdict. Pinned inputs are re-hashed
   after the rounds (drift → FAIL).
5. Writes `REPLAY_RECEIPT.json` (schema `ANU_REPLAY_RECEIPT_1`) with status `PASS_REPLAY` (accepted
   outputs present and equal in values), `PASS_REPLAY_UNANCHORED` (no accepted outputs to compare —
   not a certification) or `FAIL`, the six control results, the closure audit, the two-run and accepted
   comparisons, and **`artifact_identity`** (`{output: sha256}` of the certified bytes). The receipt
   records `python_version`, never `sys.executable` or any absolute path, so it can ship in an archive.
6. Appends one line per attempt to `<workdir>/REPLAY_ATTEMPTS.jsonl` and keeps every room. **A failed
   attempt is retained, never relabelled**: a fix produces a new attempt with a new id.

`check_receipt(receipt)` (exported by the script) is the single certifying rule; anu-publish P20 and
anu-archive A14 call it. **Portable replay** = run the same spec against a relocated copy of the
closure (another directory or machine): because every declared path is project-relative and the room is
rebuilt from the pins, a portable replay is just a second `--workdir` — its receipt must certify with the
same `artifact_identity`. Isolation is Python audit-hook enforcement, not an OS sandbox against hostile
native extensions. Run it before every release (anu-publish's PUBLISH-READY precondition) and after any
change to a loader's inputs.

#### Bundled-copy parity rule (v12.4)

A replicator package that bundles its own copy of project state (`inputs_bundled/series_registry.json`,
`inputs_bundled/VALIDATION_REPORT.json`, `config/series_registry.json`, bundled anchors) is a second
source of truth, and it goes stale silently: a bundled registry once lagged the live registry on 33 of 35
series in one slice and on 114 of 116 in another, so anchors fixed live were never exercised by the
package. The rule: **every bundled copy equals its live original byte-for-byte (or by canonical JSON), or
carries a documented delta** — a `BUNDLED_DELTAS.json` beside it naming each differing key and why. The
refresh is part of the same change that edits the live file, followed by a diff gate (bundled vs live,
0 undocumented differences) before any replay, publish or archive. The matching project-mode anu-doctor
check ships in the same v12.4 release as **P55 (bundled-copy parity, WARN)**: it compares every
`inputs_bundled/series_registry.json` and `inputs_bundled/VALIDATION_REPORT.json` (depth ≤ 4) with the
live module file and names the ids that differ, are missing or are extra. P55 does not scan `config/`
mirrors and does not read `BUNDLED_DELTAS.json` — a documented delta is reviewed by hand, and the P55 WARN
stands until the copy is regenerated. A bundle must also never ship an artifact named with a purged id
(P52, FAIL).

### Phase 4: Manual Adjustment (M## scripts)

**Purpose**: Apply documented, justified manual adjustments to processed data when automated processing cannot fully replicate the original construction.

**Input**: `data/final-data/` (P## outputs, validated by V##)
**Output**: `data/final-data/` (adjusted files), `ADJUSTMENT_MANIFEST.json`

Scripts in `scripts/manual/`:

| Script | Description |
|--------|-------------|
| `M00_apply_all_adjustments.py` | Orchestrator: discovers and runs all M## scripts in order |
| `M01_adjust_[name].py` | Apply specific documented adjustment |
| ... | One M## per adjustment |

Every manual adjustment MUST be documented in `config/ADJUSTMENT_MANIFEST.json`:

```json
{
  "adjustments": [
    {
      "id": "M01",
      "series_affected": ["S001"],
      "description": "Correct splice discontinuity at 1947",
      "justification": "Original author applied manual correction per appendix note",
      "decision_ref": "<decision-ref>"
    }
  ]
}
```

### Phase 5: Exploration (E## scripts)

**Purpose**: Standalone exploration and analysis scripts that are never deleted. Used for ad-hoc investigation, sensitivity analysis, or alternative methodology exploration.

Scripts in `scripts/exploration/`:

| Script | Description |
|--------|-------------|
| `E01_explore_[topic].py` | Standalone exploration script |
| ... | Any number of E## scripts |

E## scripts are **not run by the orchestrator** (`replicate.py` does not call them). They are standalone, self-documenting scripts that agents or researchers run manually. They are preserved indefinitely as part of the research record.

### Phase 6: Visualization Export

**Purpose**: Produce downstream-ready output files (chapter CSVs, series catalog, per-figure CSVs) that visualization apps consume directly.

**Input**: Processing results (`data_dict` from each P## script) + `series_registry.json`
**Output**: `data/final-data/shiny/` and `data/final-data/figures/`

This phase runs automatically after Processing in `replicate.py`. It uses the `viz_column` alias from the registry to rename subseries IDs to semantic column names that visualization apps expect.

| Writer | Output | Description |
|--------|--------|-------------|
| `shiny_writer.py` | `shiny/chapter_NN.csv` | Wide CSV per chapter: Year + aliased columns |
| `shiny_writer.py` | `shiny/series_catalog.json` | Machine-readable series catalog for the viz app |
| `subsource_metadata_writer.py` | `shiny/SUBSERIES_METADATA.json` | Per-column metadata + construction text for viz (see Anu Chopped) |
| `generate_shiny_subsources.py` | `shiny/SUBSERIES_METADATA.json` | Per-subsource metadata with `is_extension: true` for extension columns; auto-copied to the project's visualization app catalogs directory |
| `figure_writer.py` | `figures/FigN.M.csv` | Per-figure CSV with transforms applied (HP filter, normal-capacity, etc.) |

#### Column Aliasing via `viz_column`

The registry supports a `viz_column` field (also called `shiny_column` in existing implementations) at two levels:

- **Series level** (for single-column composites): `series.S001.viz_column = "IndProd"`
- **Subseries level** (for multi-column figure series): `series.S026.subseries.S026-A.viz_column = "rcorp"`

The visualization export writer reads `data_dict`, looks up each subseries's `viz_column` alias, and writes the chapter CSV with those aliases as column headers. Only aliased columns are included — raw subseries IDs are omitted from the chapter CSV.

---

## Folder Structure

```
ANU_REPLICATOR/
+-- README.md                           # Complete instructions
+-- VERSION                             # "2.0.0"
+-- requirements.txt                    # Pinned Python dependencies
+-- replicate.py                        # Master orchestrator (runs L00 then P00)
+--
+-- config/
|   +-- series_registry.json            # THE single source of truth
|   +-- api_config.json                 # API endpoints, rate limits
|   +-- api_keys.env.example            # Template for API keys
|   +-- validation_config.json          # Tolerance thresholds
+--
+-- data/
|   +-- user-inputs/                    # Human-provided, READ-ONLY during replication
|   |   +-- README.md
|   |   +-- chopped/                    # Original Chopped CSVs
|   |   +-- provenance/                 # DPRs, citations, methodology
|   |   +-- research/                   # S###_research.json files
|   |   +-- INPUT_MANIFEST.md
|   +-- raw-data/                       # L## output, never hand-edit
|   |   +-- README.md
|   |   +-- api/                        # Raw API responses (vintage-dated)
|   |   +-- parsed/                     # Parsed Chopped CSVs
|   |   +-- LOAD_LOG.json
|   +-- final-data/                     # P## output, the deliverables
|       +-- README.md
|       +-- series/                     # Individual series CSVs
|       +-- chopped/                    # Regenerated Chopped CSVs
|       +-- extenbooks/                 # Generated Extenbook Excel files
|       +-- combined/                   # Chapter-level databases
|       +-- shiny/                      # Visualization export (chapter CSVs + catalog + SUBSERIES_METADATA.json)
|       +-- figures/                    # Per-figure CSVs with transforms applied
|       +-- reports/                    # REPLICATION_REPORT.md
|       +-- logs/                       # Timestamped logs
|       +-- PROCESS_LOG.json
+--
+-- scripts/
|   +-- loading/                        # L00..L##
|   +-- processing/                     # P00..P##
|   +-- validation/                     # V00..V08
|   +-- manual/                         # M00..M##
|   +-- exploration/                    # E## (standalone, never deleted)
+--
+-- lib/                                # Shared library
|   +-- paths.py                        # Dynamic path resolution (pathlib)
|   +-- config_loader.py               # Load and validate series_registry.json
|   +-- registry_reader.py             # Query helper functions
|   +-- data/                           # cached-API readers, data_repository_loader.py, fetchers
|   +-- transforms/                     # reindex, splice, aggregate, filters
|   +-- validation/                     # BenchmarkValidator and shared validation helpers
|   +-- io/                             # chopped_writer, extenbook_writer, shiny/figure writers, reporting
+--
+-- validation/
|   +-- reference_values/               # S###_reference.json per series
|   +-- expected_checksums.json
|   +-- tolerance_config.json
+--
+-- provenance/
|   +-- provenance_index.json           # Provenance index (by_source, by_api, by_series with lineage chains)
+--
+-- docs/
    +-- DECISION_LOG.md                 # <decision-ref> format decision records
    +-- ASSUMPTIONS.md                  # ASM-D/M/R category assumption records
```

---

## Dynamic Filepath Handling (lib/paths.py)

All paths use `pathlib.Path` relative to the package root:

```python
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER_INPUTS = ROOT / "data" / "user-inputs"
RAW_DATA    = ROOT / "data" / "raw-data"
FINAL_DATA  = ROOT / "data" / "final-data"
CONFIG      = ROOT / "config"
REGISTRY    = CONFIG / "series_registry.json"

def ensure_dirs():
    for d in [RAW_DATA / "api", RAW_DATA / "parsed",
              FINAL_DATA / "series", FINAL_DATA / "chopped",
              FINAL_DATA / "extenbooks", FINAL_DATA / "combined",
              FINAL_DATA / "shiny", FINAL_DATA / "figures",
              FINAL_DATA / "reports", FINAL_DATA / "logs"]:
        d.mkdir(parents=True, exist_ok=True)
```

---

## Naming Convention for Scripts

| Pattern | Phase | Example |
|---------|-------|---------|
| `L00_load_all_data.py` | Loading orchestrator | Always L00 |
| `L01_<sid>.py` | Loading script (compact form, Decision 0004) | `L01_S001.py` |
| `P00_process_all_data.py` | Processing orchestrator | Always P00 |
| `P02_<sid>.py` | Processing script (compact form, Decision 0004) | `P02_S001.py` |
| `V00_validate_all.py` | Validation orchestrator | Always V00 |
| `V{NN}_{check_name}.py` | Validation script | `V01_reference_values.py` |
| `M00_apply_all_adjustments.py` | Manual adjustment orchestrator | Always M00 |
| `M{NN}_adjust_{name}.py` | Manual adjustment script | `M01_adjust_splice_correction.py` |
| `E{NN}_explore_{topic}.py` | Exploration script (standalone) | `E01_explore_alternative_splice.py` |

Script names include the series name (not just the number) for human readability. The number determines execution order.

---

## Error Handling

| Situation | Behavior |
|-----------|----------|
| API timeout | Retry 3x with exponential backoff, then mark PARTIAL |
| API key missing | Skip API-dependent series, mark PARTIAL with reason |
| Input file missing | Mark series FAILED with exact expected path |
| Validation failure | Series completes but flagged with specific failing checks |
| Manual download needed | Check if file exists, warn if not |
| Extension doesn't reach present | Print WARNING with reason and how many years short |
| Unicode encoding error (Windows) | See Platform Encoding Safety below |

### Platform Encoding Safety

On Windows, the default console encoding is cp1252, which cannot display many Unicode characters. Agents must:

- Avoid Unicode symbols in `notes`, `steps`, and strings printed via `pprint()` — use `'-'` instead of `'\u2212'` (Unicode minus), `'lambda'` instead of `'\u03bb'`
- Use `encoding='utf-8'` when writing text files (CSVs, reports, logs)
- If a `UnicodeEncodeError` occurs during console output, the data files are usually fine — fix the offending string and re-run

---

## Cross-Chapter Dependencies

When a P## script needs data from another chapter (e.g., Ch10's P18 loads Ch7's S215 parsed data, Ch10's P25 loads Ch6's S105 final data), follow these rules:

1. **Use `load_parsed()`** with the dependency series ID — the function resolves the path regardless of which chapter the series belongs to
2. **Document dependencies** in the processing script's docstring: `"Depends on: S215 (Ch7), S105 (Ch6)"`
3. **Record in the registry** using the `source_series` field: `"source_series": ["S215", "S105"]`
4. **Pipeline ordering**: The loading phase for the dependency chapter must have run before the dependent chapter's processing phase. The pipeline should validate this.
5. **Cross-chapter dependencies do not require re-running the dependency chapter** — only the parsed CSVs need to exist in `data/raw-data/parsed/`

---

## Concurrent Series (CS) in Processing Scripts

When a series is a **ratio or rate**, its P## script must also extract the **level-data components** (numerator and denominator) as Concurrent Series (CS) columns. This is defined by the `concurrent_series` block in `series_registry.json`.

**Pattern for P## scripts:**

1. Define a `CS_COLUMN_MAP` dict alongside the standard `COLUMN_MAP`, mapping CS IDs (e.g., `CS026-N`) to their source table columns
2. After the standard extraction loop, iterate over `CS_COLUMN_MAP` and extract each component using the same combined/raw fallback logic
3. Add CS columns to `data_dict` — they will be included in the chopped CSV automatically by `chopped_writer`

**Example (P09 for S026):**
```python
CS_COLUMN_MAP = {
    "CS026-N":  {"table": "S208", "raw": "S208AE", "combined": "S208AE_COMBINED", "label": "Pcorp"},
    "CS026-D":  {"table": "S208", "raw": "S208AT", "combined": "S208AT_COMBINED", "label": "KNCcorp"},
}
```

CS columns are transparent to existing subsource views (filtered out by `is_component: true` flag) and only shown in the "Show Components" view mode.

---

## Registry Sync Protocol

The series registry exists in two locations:

| Location | Role | Read By |
|----------|------|---------|
| `Technical/series_registry.json` | **Canonical** — the single source of truth | Ledger generator, agents, documentation |
| `config/series_registry.json` | **Mirror** — copy inside the Replicator package | `config_loader.py` (with fallback to canonical) |

**Best practice**: Always modify `Technical/series_registry.json`. The Replicator's `lib/paths.py` resolves the canonical path, so `replicate.py` reads from it directly. The `config/` mirror exists for self-contained package distribution. After modifying the canonical registry, copy to `config/` to keep them in sync, or rely on the fallback path resolution. Every mirror or bundled copy is subject to the **bundled-copy parity rule** (Phase 3, § Bundled-copy parity rule): equal to live, or a documented delta.

---

## Agent Orientation

Every folder has a `README.md` explaining:
1. What this folder contains
2. What puts files here (which script, which phase)
3. What reads from here
4. Whether contents are human-provided or machine-generated
5. Whether contents should be edited by hand

---

## Templates

- `templates/L_SCRIPT_TEMPLATE.py` — Loading script template
- `templates/L_SCRIPT_TEMPLATE.py` — Loading script template for repository-sourced series
- `templates/lib/data/data_repository_loader.py` — Canonical the data repository checkout loader
- `templates/P_SCRIPT_TEMPLATE.py` — Processing script template

---

## Console Output Format

The orchestrator prints a detailed banner, per-series construction trees, and a summary table. Key elements:
- API key status check at startup
- Input file verification
- Per-series: subsource tree, construction verification, extension fetch, validation, status
- Summary: SUCCESS / PARTIAL / NO EXTENSION / FAILED counts
- Output file listing

## Acceptance Gates

- [ ] `replicate.py --dry-run` succeeds (all inputs present, registry valid)
- [ ] Every L## script returns a valid `LoadResult`
- [ ] Every P## script returns a result dict with `data_dict` populated
- [ ] All V## scripts produce a `ValidationResult`; `VALIDATION_REPORT.json` written
- [ ] SHA-256 hashes recorded in `PROCESS_LOG.json` for all input and output files
- [ ] No series marked FAILED in the final summary (PARTIAL is acceptable with documented reason)
- [ ] Chopped CSVs, Extenbooks, and final CSVs all written for every processed series
- [ ] `data_dict` includes both `S###-EXT` and `S###-F` columns for every extended series
- [ ] All M## adjustments documented in `ADJUSTMENT_MANIFEST.json` with `decision_ref`
- [ ] Fresh-environment test: clone package, install deps, run `replicate.py` — same outputs
- [ ] *(v12.4)* `cleanroom_replay.py` receipt status `PASS_REPLAY`: six negative controls raised, declared-closure audit 0 UNDECLARED, two offline rounds equal in values and bytes, values equal to the accepted outputs, `artifact_identity` recorded
- [ ] *(v12.4)* Every bundled copy (`inputs_bundled/`, `config/` mirrors) equals live or has a documented delta

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every phase completion (L00, P00, V00, M00) | `{phase, timestamp, status, series_count, success_count, partial_count, failed_count}` |
| `NARRATIVE.md` | Every full or partial run | Human-readable summary of run results, series status, and issues encountered |
| `ANU_LEDGER.json` | Full run completion | Patch: `replication_coverage` updated with per-series status and hash integrity |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Research** (Stage 1) | Upstream — research.json files bundled in `data/user-inputs/research/` | `S###_research.json` → P## scripts load for context |
| **Anu Ingestion** (Stage 3) | Upstream — series_registry.json and DPRs bundled in `data/user-inputs/` | `series_registry.json` → all phases read registry |
| **Anu Extension** (Stage 4) | Upstream — extension methodology defined by Extension skill | Extension config → P## scripts implement splice |
| **Anu Scaffold** (Stage 5 sub-skill) | Sub-skill — generates L##/P##/V## boilerplate | Registry → template-rendered script stubs |
| **Anu Chopped** (Stage 6a) | Downstream — P## scripts write Chopped CSVs using `chopped_writer.py` | `data_dict` → Chopped CSV |
| **Anu Extenbook** (Stage 6b) | Downstream — P## scripts write Extenbook Excels using `extenbook_writer.py` | `data_dict` + registry → Excel workbook |
| **Anu Visualize** | Downstream — viz export writes chapter CSVs, catalog, SUBSERIES_METADATA.json | `data_dict` + registry → `data/final-data/shiny/` |
| **Anu Review** (Stage 7) | Downstream — D8 Replicator Scripts dimension scores script existence and correctness | Scripts + outputs → review score |
| **Anu Build** | Orchestrator — Replicator is Stage 5 of the pipeline | Stage gate checked before Stage 6 |

### Pipeline Context

- **Pipeline Stage**: 5 (REPLICATION)
- **Upstream**: Stage 1 Research, Stage 2 Adequacy, Stage 3 Ingestion, Stage 4 Extension
- **Downstream**: Stage 6a Output (Chopped), Stage 6b Output (Extenbook), Stage 7 Review
- **Adequacy Relevance**: L4 (Construction Logic) — replicator implements the logic L4 validated
- **Key Handoff**: Produces all data outputs consumed by Chopped (validation), Extenbook (generation), Shiny (visualization)

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Generate synthetic data from summary statistics (mean, range, `np.random`) | Violates data authenticity; every value must trace to a real source |
| 2 | Hardcode file paths instead of using `lib/paths.py` | Package breaks when moved to another machine or directory |
| 3 | Skip the `data_dict` return contract in P## scripts | Visualization export phase fails silently; no chapter CSVs produced |
| 4 | Omit `S###-EXT` and `S###-F` columns from `data_dict` for extended series | Chopped CSVs missing extension trace data; Shiny app can't show extension verification |
| 5 | Modify files in `data/user-inputs/` during replication | Destroys read-only originals; breaks reproducibility |
| 6 | Skip V## validation and claim >80% completion | Unvalidated outputs may contain silent errors; the framework requires validation |
| 7 | Re-implement cross-series patterns per script instead of using `lib/` | Duplicated logic diverges over time; bugs fixed in one script persist in others |
| 8 | Use Unicode symbols in console output on Windows | `UnicodeEncodeError` crashes; use ASCII equivalents |
| 9 | Apply manual adjustments without documenting in ADJUSTMENT_MANIFEST.json | Undocumented changes break reproducibility and audit trail |
| 10 | Claim fresh-environment test passed without actually running it | False confidence; dependency or path issues only surface in clean environments |
| 11 | Point the undeclared-read probe at a missing file or at a file inside the room | The control passes vacuously; the probe must be a real undeclared file in the original tree |
| 12 | Relabel a failed replay attempt, or widen the room to make an undeclared read pass | The attempt log loses its evidence; declare the read in SOURCE_REQUESTS and run a new attempt |

## Data Repository Integration

The v3.1+ `lib/data/` layout includes a canonical the data repository loader:

**`lib/data/data_repository_loader.py`** (template, see the data repository revamp Phase 5):

```python
"""Canonical the data repository checkout loader for Anu projects.

Reads files from Inputs/data-repository/[SOURCE]/, validates PROVENANCE.md, and returns
DataFrames or raw bytes. NEVER reads from <data-repository>/ directly.

Failure modes:
- Missing PROVENANCE.md -> DataRepositoryCheckoutError
- Hash mismatch         -> DataRepositoryDriftError
- Expired checkout      -> DataRepositoryExpiredWarning (logged, not raised)
"""

from pathlib import Path

def load_repository_source(source_id: str, project_root: Path) -> dict:
    checkout = project_root / "Inputs" / "data-repository" / source_id
    if not checkout.exists():
        raise FileNotFoundError(f"No checkout: {checkout}")
    # ... validate PROVENANCE, hash files, return dict of file -> bytes/path
```

L## loaders import this helper. P## processors should never bypass it. This guarantees every series construction is hash-stamped against a the data repository canonical version.

Canonical references: `<data-repository>/`, `docs/DATA_REPOSITORY_INTEGRATION_SPECIFICATION.md`.

## Version History

- **v1.0** (January 2026) — Initial release
- **v2.0** (March 2026) — Two-phase architecture, visualization export phase, data_dict contract
- **v2.1** (March 2026) — Added cross-chapter dependencies, platform encoding safety, registry sync protocol; rewrote L/P script templates to match actual implementation patterns
- **v2.2** (March 2026) — Added SUBSERIES_METADATA.json to Visualization Export phase; added registry completeness requirement for viz export
- **v2.3** (March 2026) — Added extension column requirement (S###-EXT + S###-F) in data_dict and chopped CSVs; added generate_shiny_subsources.py to Visualization Export; documented automatic copy to ShinyApp catalogs
- **v2.4** (March 2026) — Generalized: replaced project-specific catalog paths with configurable directory references
- **v2.5** (March 2026) — Added Concurrent Series (CS) processing pattern: CS_COLUMN_MAP convention, level-data extraction from Tier 2 tables, integration with chopped_writer
- **v2.6** (March 2026) — Minor refinements
- **v3.0** (April 2026) — Four-phase architecture (L→P→V→M): added V## validation scripts (V01-V08), M## manual adjustment scripts with ADJUSTMENT_MANIFEST.json, E## exploration scripts, SHA-256 hash audit trail in PROCESS_LOG, new CLI flags (--validate-only, --skip-validation, --full, --manual-only, --skip-manual, --provenance), provenance_index.json, DECISION_LOG.md, ASSUMPTIONS.md
- **v3.1** (May 2026) — Prescribes `lib/` shared-helpers layout: `lib/data/`, `lib/transforms/`, `lib/validation/`, `lib/io/`. Cross-series patterns now live in one canonical place instead of being re-implemented per series. Aligns with `anu-architecture` v2.1 cache-schema documentation.
- **v4.0** (May 2026) — Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 5 — REPLICATION), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. Renumbered pipeline stage references to v12.0 scheme. All substantive content preserved.
- **v4.1** (July 2026) — Added the Independent Validation Anchors note to Phase 3 (Validation): the recommended `lib/validation/` anchor-lib design (independent anchors + splice-continuity + level-plausibility, proof-by-expected-red) that breaks the tautological round-trip validator. Points to `docs/ANU_VALIDATION_ANCHORS_PATTERN.md` and the reference project B reference lib. Additive.
- **v4.2** (July 2026) — Ships `mutation_check.py` as a framework skill script (§ Mutation harness): a project-root-parameterized, registry-driven port of reference project B's reference harness so projects no longer re-write it. Injects scale/shift/swap mutations and asserts the two-layer union (round-trip V03 + anchor suite) catches each, with documented structural exemptions and canonical-tree-safe tempfile mirroring. Additive; upstreamed from the reference project B v1.6 Post-Review Remediation (VALIDATION_ARCHITECTURE.md, ANCHORS_PATTERN §§7–9). Smoke-tested against reference project B (S201, S1603 → 3/3 CAUGHT).
- **v4.3** (2026-09-23, Anu Framework v12.4 + workstream 7) — Ships `cleanroom_replay.py` (§ Clean-room and portable replay): declared-closure room from `REPLAY_SPEC.json` + `SOURCE_REQUESTS.json` (sha256-pinned, rights-declared sources), six negative controls counted only when the guard logs the denial (vacuous probes refused), declared-closure audit in a scoped mirror (any undeclared in-project read → FAIL, incl. try/except-hidden and absolute reads), two offline rounds with values and bytes compared separately, `REPLAY_RECEIPT.json` with `artifact_identity`, attempts retained in `REPLAY_ATTEMPTS.jsonl` (never relabelled); `check_receipt` shared with anu-publish P20 and anu-archive A14. Documents the bundled-copy parity rule. Generic port of a project family-cycle harness (clean-room replay, portable replay, read-closure audit); no project paths or data. Also: optional project-relative `SOURCE_REQUESTS.base_dir`; the bundled-copy rule names anu-doctor P55 (WARN) and P52; `cleanroom_replay.py` in the generator smoke list; `mutation_check.py` touched.
- **v4.3.1** (2026-09-23, patch, Anu Framework v12.4.1) — `cleanroom_replay.py` declared-closure audit: *produced* is now measured (files new or changed after each stage by a before/after sha256 + file-identity snapshot of the mirror, plus open-for-write / `os.rename` / `os.replace` targets, which the guard now logs), so temp + `os.replace` writers (P47) no longer show as undeclared reads; `__pycache__/*.pyc` lookups and paths that did not exist before the stage are listed as `probes_not_counted`. A pre-existing, undeclared, unproduced input is still UNDECLARED → FAIL (read-then-rewrite in one stage included). Found by the reference rebuild <family-A> C20 (`<project>/Technical/COMPARATIVE/SERIES_REBUILD/<family-A>/verification/final/REPRODUCTION_REPORT.md` §3: 24 false undeclared reads = 18 atomic writes + 6 import-cache probes). Tests `tools/tests/test_cr_c20_01_closure_audit.py`. The machine-read `version:` stays `4.3` because anu-doctor D04/D05/D13 accept only MAJOR.MINOR; the patch level is carried in `patch-level:`.
- **v4.3.2** (2026-09-24, patch, Anu Framework v12.4.2) — `cleanroom_replay.py` declared-closure audit classifies reads OUTSIDE the room: every existing file read outside the mirror that is not the interpreter's own tree (prefixes, stdlib, site-packages) and not a declared `external_inputs` pin is `UNDECLARED_OUTSIDE_ROOM` → FAIL (before, only reads under the declared project root were classified, so an absolute read of the original tree from a closure copy passed the audit). New optional `REPLAY_SPEC.external_inputs[]` (absolute path + sha256 + rights; guard allows read-only access, re-hashed after the rounds, receipt records id + sha only). Earlier behaviours kept. Found by the reference rebuild <family-B> C20 (`<project>/Technical/COMPARATIVE/SERIES_REBUILD/<family-B>/verification/final/REPRODUCTION_REPORT.md` §1, attempt-1 receipt `REPLAY_RECEIPT_ATTEMPT1_CANONICAL_CODE.json`). Tests `tools/tests/test_r97_outside_room_reads.py`. `version:` stays `4.3`; `patch-level: "4.3.2"`.

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

---

*Part of the Anu Framework v12.4 — Comprehensive Data Construction Framework*
