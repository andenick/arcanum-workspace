---
name: anu-build
description: Master orchestrator that drives every Anu Framework skill through a methodical 9-stage pipeline (Stage 0 Inventory through Stage 8 Distribution) with computed construction order, mandatory gates, and a 4-file documentation cascade, plus a rebuild-family mode (the C1–C21 family cycle) for rebuilding cohorts of already-consumed series. Replaces anu-rebuild and anu-pipeline. Canonical CLI implementation is this skill's `build.py` (project-agnostic, `--project <path>`); `tools/anu_build.py` keeps its legacy wrapper verbs.
metadata:
  version: "1.4"
  when-to-use: Build, rebuild, or resume any Anu Framework data-construction project
  search-hints: build pipeline orchestrate rebuild resume stage gate cascade
  argument-hint: "[command] [options]"
  requires: anu-research, anu-adequacy, anu-ingestion, anu-extension, anu-replicator, anu-chopped, anu-extenbook, anu-visualize, anu-review, anu-docs, anu-variant, anu-ledger, anu-architecture, anu-publish, anu-drive, anu-archive, anu-doctor, anu-scaffold
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Edit, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Review has 12 weighted dimensions plus D13/D14 gates. The legacy anu/anu_build.py wrapper already routes log writes through append_step_log; the old pending-conversion instruction is superseded. Registry freeze protects the approved baseline; authorized rebuild-family cycles may add/adopt controlled arms with retained baseline and evidence.

# Anu Build v1.4

Master orchestrator for the Anu Framework. Drives every skill through a methodical 9-stage pipeline with computed construction order, mandatory acceptance gates, and a 4-file documentation cascade that enables reliable multi-agent handoffs.

**Replaces**: `anu-rebuild` (mode=rebuild) and `anu-pipeline` (all modes).

---

## Stage Position

**Orchestrator** — calls all 18 other active skills in computed order.

---

## Execution Modes

| Mode | When | Stage 0 behavior |
|------|------|-------------------|
| `fresh` | No predecessor project | Generate manifest from user-provided scope |
| `rebuild` | Predecessor project provided | Absorb salvage, create crosswalk, generate registry skeleton |
| `resume` | Partially-complete project | Read existing state files, re-derive manifest, resume at highest incomplete stage |
| `rebuild-family` | An existing project must rebuild a cohort of series other work already consumes (new arms, extensions, re-derivations) | No Stage 0 re-run: the family runs the 21-stage family cycle C1–C21 under `family_cycle/` (see "Rebuild-family mode (C1–C21)") |

---

## Canonical Stage Sequence

This is the single source of truth for stage numbering across the entire framework.

```
Stage 0:  INVENTORY       -> anu-build native (mode detection, salvage, registry, topo sort, manifest)
Stage 1:  RESEARCH         -> anu-research (mine KB for every series)
Stage 2:  ADEQUACY         -> anu-adequacy (post-research readiness gate) [GATE: score >= 80]
Stage 3:  INGESTION        -> anu-ingestion (registry finalized, DPRs, FPRs, decompositions)
Stage 4:  EXTENSION        -> anu-extension (EPRs, divergence register)
Stage 5:  REPLICATION      -> anu-scaffold + anu-replicator (L01/P02/V03 per series in topo order)
Stage 6:  OUTPUT           -> anu-chopped + anu-extenbook (machine-readable + human-readable)
Stage 7:  VISUALIZATION    -> anu-visualize (interactive app + figure export)
Stage 8:  DISTRIBUTION     -> three sibling channels:
  Stage 8a: PUBLISH        -> anu-publish (GitHub replication repo)
  Stage 8b: DRIVE          -> anu-drive (Google Drive consumer package)
  Stage 8c: ARCHIVE        -> anu-archive (audit-grade transparency package)
  Stage 8 report layer     -> anu-docs + anu-review (GATE_REPORT.json, QUOTE_GATE.json,
                              COLD_READ.md, BEST_ANSWERS.md) — required for any report/brief

FLOATING (invoke at any stage):
  anu-review               -> Quality audit (12 weighted dimensions + D13/D14 gates)
  anu-docs                 -> Per-series documentation (T1/T2/T3 tiers)
  anu-variant              -> Methodology variant tracking

INFRASTRUCTURE (auto-invoked by anu-build after every stage advance):
  anu-ledger               -> Artifact inventory regeneration
  anu-doctor               -> Framework + project consistency audit
  anu-architecture         -> Format standard (invoked at Stage 0 only)
```

---

## Documentation Cascade

The cascade is four append/regenerate files (STEP_LOG, BUILD_NARRATIVE, ANU_BUILD_MANIFEST, SUBSERIES_PLAN); the table below also lists the three related state files (registry, ledger, pipeline-state) for completeness:

| File | Owner | Mutability | Purpose |
|------|-------|------------|---------|
| `Technical/series_registry.json` | anu-ingestion | Read-only after Stage 3 | The contract: every series, subseries, construction step |
| `Technical/ANU_LEDGER.json` | anu-ledger | Regenerated after every step | Per-series artifact + stage state |
| `Technical/PIPELINE_STATE.json` | anu-build | Updated at stage boundaries | Top-level orchestration state |
| `Technical/Build/STEP_LOG.jsonl` | anu-build | Append-only, single writer | Event stream: one line per executed step; ids `STEP-NNNNNN` allocated by `lib/cascade.py::append_step_log` |
| `Technical/Build/BUILD_NARRATIVE.md` | anu-build | Append-only | Human/LLM-readable chronological narrative |
| `Technical/Build/ANU_BUILD_MANIFEST.json` | anu-build | Written once at Stage 0 | Master execution plan with cohorts and gates |
| `Technical/Build/SUBSERIES_PLAN.json` | anu-build | Written at Stage 0, updated on registry changes | Topo-sorted construction graph |

### Reading Order for a Resuming Agent

1. `<project>/README.md` — orientation
2. `Technical/Build/BUILD_NARRATIVE.md` — last 5 entries (what happened recently)
3. `Technical/PIPELINE_STATE.json` — where are we
4. `Technical/Build/ANU_BUILD_MANIFEST.json` — what's the full plan
5. `Technical/ANU_LEDGER.json` — per-series state
6. `Technical/Build/SUBSERIES_PLAN.json` — what's the next concrete step
7. `Technical/series_registry.json` — only when needed for a specific series
8. `Technical/Build/STEP_LOG.jsonl` — only when debugging or reconstructing

---

## Canonical Project Directory Layout

All paths relative to the project's `Technical/` root. This layout is the standard for all Anu Framework projects.

```
Technical/
  series_registry.json              # THE contract (single source of truth)
  ANU_LEDGER.json                   # Per-series artifact inventory
  PIPELINE_STATE.json               # Stage-level orchestration state
  Build/
    BUILD_NARRATIVE.md              # Human/LLM-readable chronological narrative
    STEP_LOG.jsonl                  # Append-only event stream
    ANU_BUILD_MANIFEST.json         # Master execution plan (Stage 0)
    SUBSERIES_PLAN.json             # Topo-sorted construction graph
  research/                         # Stage 1 (anu-research)
    {sid}_research.json
  docs/
    series/
      {sid}_DPR.md                  # Stage 3 (anu-ingestion)
      {sid}_EPR.md                  # Stage 4 (anu-extension)
      {sid}_DECOMPOSITION.md        # Stage 3 (anu-ingestion)
      Fig{C}.{N}_FPR.md            # Stage 3 (anu-ingestion)
    chapters/
      CH{N}_ADEQUACY_REPORT.json   # Stage 2 (anu-adequacy)
  code/
    L01_loaders/
      L01_{sid}_*.py                # Stage 5 (anu-scaffold + agent)
      shared_*_loader.py            # Shared utilities (exempt from LPV triad)
    P02_processors/
      P02_{sid}_*.py                # Stage 5
    V03_validators/
      V03_{sid}_*.py                # Stage 5
  chopped/
    {sid}.csv                       # Stage 6 (anu-chopped)
  viz/
    config/
      app_config.json               # App configuration
      viz_style.json                # Theming/styling
    data/
      catalogs/
        DEFINITIVE_SERIES_CATALOG.json
        SUBSERIES_METADATA.json     # Canonical name (replaces SUBSOURCE_METADATA)
        HDARP_SERIES_LINKAGE.json
        DATA_MANIFEST.json
    shiny/                          # Stage 7 (R variant)
      R/
        config.R, data_loader.R, chart_builder.R,
        helpers.R, validate_data.R, logger.R
      global.R, app.R
      tests/, logs/, docs/
    dash/                           # Stage 7 (Python variant)
      app.py, data_loader.py, chart_builder.py,
      validate_data.py, logger.py
      tests/, logs/, docs/
    check_quality.py                # Quality checklist runner (project-provided, e.g. one per project)
    cascade.py                      # Documentation cascade writer (ships with anu-build)
```

### Relative Path Convention

All config files, data loaders, and framework utilities MUST resolve paths relative to the project root (`Technical/`), never using absolute paths. The standard pattern:

```python
PROJECT_ROOT = Path(__file__).resolve().parents[N]  # Navigate to Technical/
REGISTRY_PATH = PROJECT_ROOT / "series_registry.json"
CHOPPED_DIR = PROJECT_ROOT / "chopped"
DOCS_DIR = PROJECT_ROOT / "docs" / "series"
CODE_DIR = PROJECT_ROOT / "code"
```

```r
# R equivalent
project_root <- normalizePath(file.path(dirname(sys.frame(1)$ofile), ".."))
registry_path <- file.path(project_root, "series_registry.json")
```

---

## Sub-series Construction Protocol (Stage 5)

Construction order is computed, not authored. The algorithm:

1. Walk every `series.{id}.construction` step in `series_registry.json`
2. For each step with `inputs`, create edges from input subseries to output subseries
3. Build a DAG; detect cross-series edges
4. Run Kahn's topological sort to produce layers
5. Within each cohort, process layers 0 through N sequentially

For each series in each cohort, in topo order:
- For each sub-series in topo order (A, B, ..., COMBINED):
  - If `op: load`: invoke L01 via anu-replicator
  - If `op: derive`: invoke P02 with declared `inputs`
  - If `op: splice`: invoke P02 with declared `at_year`, `method`
  - V03 must PASS
  - Append STEP_LOG line, patch LEDGER, append NARRATIVE paragraph

---

## Acceptance Gates

Between every pair of adjacent stages:

1. All required artifacts present for every series in cohort
2. `anu-doctor` project mode (P01–P59, incl. P06b/P09b/P29b/P32b/P40b) zero FAIL-severity failures
3. `anu-review` score for floating dimensions in scope >= 80
4. STEP_LOG closed, LEDGER regenerated, NARRATIVE appended, PIPELINE_STATE advanced
5. `Technical/Handoffs/HANDOFF_YYYYMMDD_HHMMSS.md` written (at session boundaries)

### Data Integrity Gate (between every stage)

- No synthetic, placeholder, approximated, or frozen data in any output
- No `np.random` or fabricated values
- Every value traces to a published source or documented analytical method
- All series with missing data marked `"status": "data_unavailable"` (not filled)

---

## Inputs

| Input | Source | Required |
|-------|--------|----------|
| `series_registry.json` | anu-ingestion output | Yes |
| `Inputs/` directory | User-provided source material | Yes |
| Predecessor project root | User-provided (mode=rebuild only) | Conditional |
| `ANU_LEDGER.json` | anu-ledger (mode=resume) | Conditional |
| `PIPELINE_STATE.json` | Prior anu-build run (mode=resume) | Conditional |

---

## Outputs

| Output | Location | Description |
|--------|----------|-------------|
| `Technical/Build/ANU_BUILD_MANIFEST.json` | Build dir | Master execution plan |
| `Technical/Build/SUBSERIES_PLAN.json` | Build dir | Topo-sorted construction graph |
| `Technical/Build/STEP_LOG.jsonl` | Build dir | Event stream |
| `Technical/Build/BUILD_NARRATIVE.md` | Build dir | Chronological narrative |
| `Technical/PIPELINE_STATE.json` | Technical root | Updated orchestration state |
| `Technical/ANU_LEDGER.json` | Technical root | Updated per-series state |
| All skill outputs from Stages 1–8 | Various | Research JSONs, DPRs, EPRs, L01/P02/V03, chopped, extenbooks, viz, distribution |

---

## Commands

The canonical CLI is this skill's `build.py` (`python skills/anu-build/build.py --project <path> <subcommand>`), decided at v12.4 from a measured diff: it is the newer implementation and the only one that writes the cascade through `lib/cascade.py`.

| Command | CLI (`build.py --project <path> …`) | Description |
|---------|-----|-------------|
| `/anu-build init` | `init --mode fresh\|rebuild\|resume` | Create the cascade, SUBSERIES_PLAN, manifest, ledger |
| `/anu-build plan` | `plan` | Print the topo-sorted construction plan |
| `/anu-build status` | `status` | Stage/cohort/series progress |
| `/anu-build advance` | `advance` | The next action (no execution) |
| `/anu-build run-stage N` | `run-stage N` | Describe stage N and check its gate |
| `/anu-build audit` | `audit` | Read-only gate check of every stage up to the current one |
| `/anu-build handoff` | `handoff` | Write a handoff and a STEP_LOG line |
| `/anu-build family` | `family list` / `family <component> -- <args>` | Rebuild-family mode (C1–C21): run a family-cycle component |

`run-to-completion` is reserved and exits 2 (every stage boundary is a gate). STEP_LOG lines are written only through `lib/cascade.py::append_step_log` (the single writer: allocates `STEP-NNNNNN`, refuses on a pre-hash mismatch or a held lock).

Legacy wrapper verbs — `python tools/anu_build.py --project <path> <subcommand>` (v1.2; project shims such as `Technical/build.py` import `anu_build.main(default_project=...)`). It writes STEP_LOG through the canonical `lib/cascade.py::append_step_log` single writer (v12.4, implemented; checked by D22):

| Command | CLI | Description |
|---------|-----|-------------|
| `/anu-build status` | `python anu_build.py --project <path> status` | Print stage/cohort/series progress |
| `/anu-build advance` | `python anu_build.py --project <path> advance` | Identify the next pipeline action (no execution) |
| `/anu-build validate` | `python anu_build.py --project <path> validate` | Read-only conformance check (wraps anu-doctor project mode) |
| `/anu-build chopped` | `python anu_build.py --project <path> chopped` | Regenerate Anu Chopped CSVs (delegates to `code/O06_output/O01_*`) |
| `/anu-build extenbooks` | `python anu_build.py --project <path> extenbooks` | Regenerate Anu Extenbook workbooks (delegates to `code/O06_output/O02_*`) |
| `/anu-build ledger` | `python anu_build.py --project <path> ledger` | Regenerate `ANU_LEDGER.json` (delegates to `code/S00_setup/S02_*` with inline fallback) |
| `/anu-build viz` | `python anu_build.py --project <path> viz` | Run `viz/check_quality.py` quality checker |
| `/anu-build review` | `python anu_build.py --project <path> review` | Summarise latest `Technical/Handoffs/ANU_REVIEW_*.md` |
| `/anu-build help` | `python anu_build.py help` | Print orchestrator help |

The legacy CLI is also importable: `from anu_build import status, advance, validate, chopped, extenbooks, ledger, viz, review, main, BuildContext, resolve_context`. Each subcommand function takes a `BuildContext` and returns an int exit code.

---

## Rebuild-family mode (C1–C21)

**Standard**: [`ANU_FAMILY_CYCLE_STANDARD.md`](../../docs/ANU_FAMILY_CYCLE_STANDARD.md) (the generic C1–C21 contract, gates, artifacts and the lessons it encodes). **Engine**: `family_cycle/` in this skill. **Proof**: the port was run beside the originating project harness on a synthetic fixture — `<evidence-path>`.

A *family* is a cohort of already-registered series rebuilt together: re-derived from the source of record, extended, compared, adopted without overwriting (new primary + `-RECON-*`), reported and replayed. One family's build stages (C6–C16) are open at a time. The family item is `done` only when its `spec/CYCLE_STATE.json` shows all 21 stages terminal.

| Stages | What happens | Component (`build.py family <name>`) |
|---|---|---|
| C1 | scaffold the family root; census every arm (finite spans, period mismatches, duplicate arm-years); trace dependency edges; baseline hashes | `scaffold`, `census` (anu-extension), `trace`, `state` |
| C2–C5 | source-of-record recipe + independent anchors (`anchor_sources[]`), author extent + method census, audit/refute, live source probe | anu-research, anu-adequacy, anu-extension |
| C6 | freeze estimands, ARM_MATRIX, VALIDATION_CONTRACT (planted faults), BUILD_CONFIG with producer-checked stage commands | `freeze` |
| C7 | pinned-cache loaders (keyless agency adapters), offline == fetched, planted loader faults, declared-source closure | `load-sources`, `faults`, `closure` |
| C8–C13 | component builds and assembly under the arm-inventory guard; independent V1/V2; extension; method comparison; accepted-arm freeze | `guard`, `faults` |
| C14 | integrate + propagate; protected consumers byte-identical; no new doctor failure identity vs the C1 baseline doctor | `preservation`, anu-doctor |
| C15 | local study + staged export (never deployed) | anu-publish |
| C16–C19 | facts pack (letter-only macros), decision tables, render, numerical gate, cold read | `numbers`, `decision-tables`, `report-gate` (anu-docs), `tables-bib-gate`, anu-review cold read |
| C20 | clean-room replay from the declared closure + rights-filtered delivery | `replay-spec` → `replay` (anu-replicator), anu-publish `--sources-roster`, `preservation` |
| C21 | close: every object in one terminal bucket; handoff | `state` (refuses C21 while any stage is open) |

Single-writer rules in this mode: `CYCLE_STATE.json` only through `family_cycle/cycle_state.py` (hash-and-recheck; exit 3 foreign write, exit 4 gate refusal); `ITERATION_LOG.jsonl` only through `cycle_state.py --iterlog-append` (lanes stage rows in `spec/ITERATION_STAGED/<lane>.jsonl`); STEP_LOG only through `lib/cascade.py::append_step_log`. Every family-cycle script takes `--root <project>` and names no project, module or campaign; constants live in `FAMILY.json` (`family_cycle/FAMILY_SCHEMA.json`, template `family_cycle/FAMILY_TEMPLATE.json`).

---

## Stage-Transition Gates

| Gate | Condition |
|------|-----------|
| Stage 0 → 1 | Registry exists, manifest generated, SUBSERIES_PLAN computed, anu-doctor project CLEAN |
| Stage 1 → 2 | Research coverage 100% (all series have research JSONs) |
| Stage 2 → 3 | All adequacy reports score >= 80 |
| Stage 3 → 4 | All DPRs exist, registry finalized, decompositions complete |
| Stage 4 → 5 | EPRs exist for all extending series, divergence register present |
| Stage 5 → 6 | All L01/P02/V03 triads complete, VALIDATION_REPORT.json all PASS, zero scaffold_only |
| Stage 6 → 7 | All chopped CSVs + extenbooks present and validated |
| Stage 7 → 8 | Viz app launches, all series visible, D10 >= 80 |
| Stage 8 done | Publish/Drive/Archive bundles present, anu-review >= 85, D13/D14 >= 90; for every report/brief the **report layer** is present and passing: `GATE_REPORT.json` (anu-docs `scripts/report_gate.py`, re-gate `identity=n/n`), `QUOTE_GATE.json` (anu-docs `scripts/check_quotes.py`, DOC12), `COLD_READ.md` (anu-review cold-read stage, verdict PASS) and the answers-first `BEST_ANSWERS.md` |

---

## Documentation Cascade Writes

| File | When written |
|------|-------------|
| STEP_LOG.jsonl | After every atomic action (series processed, artifact created, gate checked) — through `append_step_log` only; pass the `step_log_hash` read at the start of the turn as `expected_pre_hash` |
| spec/CYCLE_STATE.json (rebuild-family mode) | At every family-cycle stage flip, in the same turn as its gate — through `family_cycle/cycle_state.py` only |
| Stage 8 report layer | GATE_REPORT.json, QUOTE_GATE.json, COLD_READ.md, BEST_ANSWERS.md — after render, in the order fix → log → regenerate → compile → render → gate |
| BUILD_NARRATIVE.md | After every STEP_LOG append (1-3 paragraph summary) |
| ANU_LEDGER.json | After every action that changes per-series state |
| PIPELINE_STATE.json | At stage boundaries and session boundaries |

---

## Integration with Anu Framework

| Upstream Skill | Input Artifact | This Skill Uses It For |
|----------------|----------------|------------------------|
| anu-research | `research/*.json` | Stage 1 gate check |
| anu-adequacy | `ADEQUACY_REPORT.json` | Stage 2 gate check |
| anu-ingestion | `series_registry.json`, DPRs | Stage 3 gate, construction graph |
| anu-extension | EPRs, `EXTENSION_LOG.json` | Stage 4 gate |
| anu-scaffold | L01/P02/V03 stubs | Stage 5 code generation |
| anu-replicator | Validation artifacts | Stage 5 gate |
| anu-chopped | Chopped CSVs | Stage 6 gate |
| anu-extenbook | Extenbook xlsx | Stage 6 gate |
| anu-visualize | Dash/Shiny app | Stage 7 gate |
| anu-publish | `Outputs/Publish/` | Stage 8a gate |
| anu-drive | `Outputs/Drive/` | Stage 8b gate |
| anu-archive | `Outputs/Archive/` | Stage 8c gate |
| anu-review | Review reports | Floating gate checks |
| anu-docs | Per-series docs + Anu Explainers (`docs/explainers/{SID}_EXPLAINER.md`, anu-docs v3.0); report gate + DOC12 quote gate | Floating quality enrichment; explainers REQUIRED before Stage 8a `web`-profile publish (DOC11); report layer REQUIRED for Stage 8 done |
| anu-variant | Variant registry | Floating methodology tracking |
| anu-ledger | `ANU_LEDGER.json` | Per-series state after every action |
| anu-doctor | P01–P59 results | Gate enforcement |
| anu-architecture | Format standard | Stage 0 validation |

---

## Anti-Patterns

- **DO NOT** skip gates — every stage boundary requires explicit gate passage
- **DO NOT** process series out of topo order — downstream series may depend on upstream outputs
- **DO NOT** fabricate data — any missing value must be `data_unavailable`, never synthetic
- **DO NOT** write STEP_LOG or NARRATIVE without the other — they are always written together
- **DO NOT** advance PIPELINE_STATE without regenerating the LEDGER first
- **DO NOT** modify `series_registry.json` after Stage 3 — it is frozen
- **DO NOT** copy from predecessor projects directly — use Inputs/Salvaged/ as the staging area
- **DO NOT** run stages out of order — the stage sequence is invariant
- **DO NOT** let a lane write STEP_LOG, ITERATION_LOG or CYCLE_STATE directly, or choose its own step/iteration id — lanes stage rows; the single writer appends
- **DO NOT** close a family-cycle stage on a lane's claim: the orchestrator re-runs the gate and records hashes of evidence that exists

---

## Data Repository Integration

Stage 0 (Inventory) walks `Inputs/data-repository/` and records every checkout. Stage 8 (Distribution) runs `/data-repository-validate --strict` — pipeline fails if any the data repository checkout drift detected. Other stages do not modify the data repository checkouts.

## Version History

- **v1.0** (May 2026) — Initial release. Consolidates anu-rebuild v1.1 and anu-pipeline v3.2 into a single orchestrator. 9-stage pipeline with computed construction order. 4-file documentation cascade. LLM read-order protocol. Part of Anu Framework v12.0.
- **v1.1** (May 2026) — Added canonical project directory layout with all standard paths relative to `Technical/`. Added relative path convention requirement (no absolute paths). Documented `SUBSERIES_METADATA.json` as canonical name (replaces `SUBSOURCE_METADATA`). Added shared loader convention (`shared_*_loader.py` exempt from LPV triad).
- **v1.3** (June 2026) — Anu Framework v12.2 web-readiness release: registered the Anu Explainer (anu-docs v3.0) in the cascade — explainers are REQUIRED before a Stage 8a `web`-profile publish (DOC11 gate). Headline/matrix/overview version stamps re-synced.
- **v1.4** (2026-09-23, Anu Framework v12.4 + workstream 7) — **Rebuild-family mode (C1–C21)**: `family_cycle/` engine (scaffold, trace, cycle state with gate discipline, restamp, freeze with producer-checked stage commands and spine-carrying ARM_MATRIX, keyless-agency loaders with restamp mode, closure audit, fault catalogue, arm-inventory guard, preservation check, numbers pack, decision tables, tables/bibliography gate, replay-spec bridge) ported from a closed rebuild programme's repaired harness and proven by fixture equivalence; census, report/quote gate, cold-reader brief and clean-room replay reused from anu-extension, anu-docs, anu-review and anu-replicator. `FAMILY_SCHEMA.json` generalised (`anchor_sources[]`). Standard `docs/ANU_FAMILY_CYCLE_STANDARD.md`. STEP_LOG single writer (`append_step_log` allocates `STEP-NNNNNN`, pre-hash + lock refusal). `build.py` declared canonical (BUILD_IMPL_DIFF); `family` subcommand; `run-to-completion` no longer crashes. Stage 8 report layer registered as a deliverable. Follow-up changes: the tables/bibliography checks folded into anu-docs `report_gate.py` (`family_cycle/gate_tables_bib.py` is a thin caller); `tools/anu_build.py` is a wrapper over `build.py` (STEP_LOG lines through `cascade.append_step_log`; anu-doctor D22 covers it); `build.py` joins the generator smoke list; the handoff note and `ANU_BUILD_MANIFEST.json` take the framework number from `tools/VERSION.txt` (`framework_version_label()`, was hard-coded v12.2); templates stamped v12.4.
- **v1.2** (May 2026) — Promoted reference project A's per-project `build.py` into a project-agnostic orchestrator at `tools/anu_build.py` taking `--project <path>`. Resolves all per-project paths from `<project>/Technical/`. Importable surface (`status`, `advance`, `validate`, `chopped`, `extenbooks`, `ledger`, `viz`, `review`, `main`, `BuildContext`, `resolve_context`). reference project A's `Technical/build.py` is now a thin shim that injects `default_project` so per-project UX is unchanged. Other Anu v12.0+ projects can adopt the same shim pattern (5 lines) or invoke `anu_build.py` directly.

---

## Canonical References

- [`ANU_FRAMEWORK_OVERVIEW.md`](../../docs/ANU_FRAMEWORK_OVERVIEW.md) — framework architecture
- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary
- [`SERIES_REGISTRY_SCHEMA.md`](../../docs/SERIES_REGISTRY_SCHEMA.md) — registry schema
- [`SKILL_DEPENDENCY_GRAPH.md`](../../docs/SKILL_DEPENDENCY_GRAPH.md) — skill dependency DAG
- [`ANU_BUILD_PROTOCOL.md`](../../docs/ANU_BUILD_PROTOCOL.md) — multi-agent handoff protocol
- [`ANU_FAMILY_CYCLE_STANDARD.md`](../../docs/ANU_FAMILY_CYCLE_STANDARD.md) — rebuild-family mode, the C1–C21 contract
- [`schemas/anu_build_manifest.schema.json`](../../docs/schemas/anu_build_manifest.schema.json)
- [`schemas/subseries_plan.schema.json`](../../docs/schemas/subseries_plan.schema.json)
- [`schemas/ledger_v12.schema.json`](../../docs/schemas/ledger_v12.schema.json)
- [`schemas/pipeline_state_v12.schema.json`](../../docs/schemas/pipeline_state_v12.schema.json)

---

## Where this framework hands off (cross-framework seams)

- **KB intake (upstream):** the Knowledge_Base an Anu project mines arrives via
  **`/kb-integrate-pipeline`** (KBIP v1.0, method-agnostic — the KB may be HDARP-read or
  Hopper/HL2-read; the engines are distinct and never conflated).
- **Database sibling:** the same KB catalogs feed **`robert-db-build`** (Robert Database Framework
  v1.0) — a parallel consumer, not an Anu stage.
- **Website export (downstream):** `anu-publish`'s **`web` profile** is the formal Anu→website
  contract, consumed by **`/site-kit`** builds; the site-standards governs the public site.

---

*Part of the Anu Framework v12.4 — Master Orchestrator*
*Lineage: anu-rebuild v1.1 + anu-pipeline v3.2 → anu-build v1.0*
