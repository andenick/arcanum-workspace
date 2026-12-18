# Anu Framework v12.4 — Complete Architecture Overview

**Version**: 12.4
**Release date**: 2026-09-23 (v12.3: 2026-09-05; v12.2: June 10, 2026)
**Last verified**: 2026-09-23 — all 21 frontmatter `part-of` values are v12.4; `anu-doctor/check_framework.py` D01–D22: 0 failures, with warnings only for legacy-package aggregation and acknowledged site packages.
**Location**: `docs/ANU_FRAMEWORK_OVERVIEW.md`

> **Current-state authority.** The current framework is **v12.4**. “19 active skills” counts callable, non-deprecated skills; the 2 deprecated compatibility redirects are folders but not active skills, so the on-disk total is **21 skill folders**. References to v12.0 and v12.1 in dated changelog entries and historical examples remain historical evidence, not current-version claims. The doctor’s legacy console label `active skills: 21` denotes all checked skill folders, including the two redirect stubs.

> **Changelog 2026-10-16 (anu-review v5.4, framework v12.4 unchanged).** the agent role policy resolves provider names into task roles: Sol in Codex is eligible for Opus-equivalent independent cold reading; the orchestrator stays selected in chat, and cheaper workers depend on task/context. All independence, rendered-page, source, hash and planted-test gates remain. Historical certificates are not upgraded by this policy.

> **Changelog 2026-09-23 (v12.4 — the rebuild-programme release).** Framework v12.3 → v12.4, harvesting the lessons of a large series-rebuild programme into generic framework code. (1) **anu-doctor 2.12 → 2.13.** Project mode is **P01–P59**. Scope repairs: P09b magnitude per arm, P22 rewritten to the v12.4 subseries-id grammar and `role_class` enum, P29/P29b bidirectional over finite years, P43 accepts scoped per-series validation evidence, P50/P51 `--export-root`; `--json` (stdout, every item, writes nothing) and `--full`; framework mode is read-only by default (`--write-estate`). New checks: **P52** purge-ledger id reuse, **P53** V03 PASS without its arm/anchor + unbounded waivers, **P54** conflicting duplicate keys (FAIL); **P55** bundled-copy parity, **P56** DIVERGENCE_REGISTER schema, **P57** tolerance ceiling, **P58** gate report of record vs live JSON (WARN, promotion to FAIL after one estate sweep); **P59** research quote contract (RQ1–RQ3 FAIL). P40/P40b read `validation.anchor_class`; P51(d) forbids shipping a publish:false subseries; P07/P08 exempt unpublished `data_unavailable*`/`retired*` tombstones; D22 covers three wrappers (`anu/anu_build.py` joined). (2) **Multi-arm series**: `SERIES_REGISTRY_SCHEMA.md` 2.4.0 — hyphen-token subseries grammar, `role`/`role_class`, `seams`, period = finite span, purge ledger; anu-ingestion 5.6, anu-extension 4.4 (never-overwrite adoption doctrine, ratio doctrine = extend components and recompute, `scripts/census_arms.py`), anu-chopped 3.1 (conflicting duplicates FAIL, V14). (3) **Family-cycle engine**: anu-build 1.4 rebuild-family mode C1–C21 (`family_cycle/`, `docs/ANU_FAMILY_CYCLE_STANDARD.md`), STEP_LOG single writer with id allocation and pre-hash refusal, 15/15 components equivalence-proven. (4) **Reproduction and packaging**: anu-replicator 4.3 `cleanroom_replay.py` (declared-source closure, six negative controls, two offline rounds, `REPLAY_RECEIPT.json` with `artifact_identity`), anu-publish 2.4 gate **P01–P20** (P17(d) subseries parity, P18 builder in tree, P19 redistributable grep, P20 replay receipt) and a roster-driven redistributable subset, anu-archive 2.1 receipt + `artifact_identity` (A14/A15). (5) **Report, quote and review layer**: anu-docs 3.1 (DOC12 `check_quotes.py`, `report_gate.py` DOC13–DOC16 with decision rows and cite keys), anu-review 5.2 (cold-read stage, offset-paste detector), anu-research 3.1 (verbatim-only `quote`, name-keyed workbook anchors), anu-adequacy 2.1 (independent anchors only, two-reader reconciliation). (6) anu-scaffold 2.2 (V03 templates write `validation/<sid>.json` and refuse an empty PASS); anu-drive 2.1 (docstring). Generated files take the framework number from `tools/VERSION.txt` (`framework_version_label()`), never a hard-coded string. Golden recertification against a frozen 2.12 copy — every new FAIL/WARN identity mapped to a cause and an owner, none softened. Open for v12.5: the registry JSON schema is not enforced by any check (finding); SKILL.md bodies over 500 lines stay unsplit pending a D10 change. Consequence: a "certified / 0 FAIL" claim issued under anu-doctor 2.12 is not a 2.13 claim; re-run (`--stamp`) before quoting it.
>
> **Changelog 2026-06-10 (v12.2).** Framework v12.1 → v12.2 — the **web-readiness release** (triggered by the data platform platform overhaul). (1) **Series ID Spec v2.2** (anu-ingestion v5.2): canonical prefixes now `{D: primary, XS: extra}`; legacy `AS`/`ES`/`AD` rejected by anu-doctor P12; XS entries carry `xs_class` (`appendix` | `external_study`) + `xs_attribution`, which drive website sectioning (XS sections render after all primary series, split appendix vs other-study). New mandatory registry fields: `display_name`, `publish`, `triage`; per-subseries `label`+`units`, `mixed_*` units banned. (2) **anu-publish v2.1**: P10/P11 scrub gates promoted WARN→FAIL (workspace paths had shipped to the public web); new `web` packaging profile — the formal Anu→website export contract (publish-filtered registry + chopped CSV + parquet + generated `data_dictionary.csv` + explainers + scrubbed DPRs + `WEB_MANIFEST.json`; downloads contract CSV+parquet only); new gates P13 (dictionary), P14 (units), P15 (no unpublished series). (3) **anu-docs v3.0**: the **Anu Explainer** — web-facing per-series artifact with fixed five-section template and hard Web-Format Rules (no file paths, no wide tables, KB-anchored quotes); DPR repositioned as downloadable full-provenance "agent context"; DOC11/DOC12 gates. (4) New canonical standards under `docs/standards/`: SITE_SPEC_PROTOCOL, SITE_BUILD_ORCHESTRATION, STUDY_PAGE_STANDARD, ANU_NAMING_STANDARD, EDUCATIONAL_DISCLAIMER_STANDARD, UNITS_VALIDATION_STANDARD, PANEL_CONSTRUCTION_RUBRIC. (5) Canonical **"Two namespaces"** section added below — series-ID prefixes vs pipeline-stage prefixes are different vocabularies; site explainers must copy from it.
>
> **Changelog 2026-05-24 (v12.1).** Framework v12.0 → v12.1. Decision-doc folder reactivated for *new* canonical decisions (the 0001–0006 set remains archived/integrated into specs). Two new decisions added: **Decision FW-0007** — canonical verbatim-quote schema for research JSONs (records inside `entries[]` with `entry_type == "verbatim_quote"`; top-level `verbatim_quotes[]` and inline-legacy fields deprecated) — migrated across all 64 reference project A research JSONs in v1.1 Phase 1; and **Decision FW-0008** — `validation.reference_values` is year-keyed scalars only, non-year statistics split into a new companion field `validation.derived_statistics` (registry schema v2.3.0+). *(Editor's note, 2026-07-10: these are the **framework-global** decisions `docs/decisions/0007…`/`0008…`, now namespaced `FW-0007`/`FW-0008` — not reference project B's project-local `PRJ-0007`/`PRJ-0008`, which are different documents. See the decisions README + `DECISION_NAMESPACE.md`.)* New framework-level capabilities promoted from reference project A v1.1 + v1.2: `anu-doctor` standard scripts now ship at `tools/check_framework.py` and `check_project.py` as canonical wrappers (no longer per-project authoring); `extension_year_range` field convention codified (per reference project A P29 fix — separate from `year_range` so book-period min/max stays stable when extension data is added); `artifacts.derived_no_l01` exemption flag for derived series that legitimately have no L01 loader (per reference project A P23 fix); stock-form primary support for rate-of-profit series (`DIV-X012` pattern — `construction: "stock_form"` allowed where the source measured a stock rather than a flow). check_framework continues to PASS on 21 skill folders (19 active + 2 deprecated redirect stubs). No skill-version bumps required — v12.1 is a spec/decisions-layer release.
>
> **Changelog 2026-05-16 (v12.0).** Framework v11.0 → v12.0. Major consolidation: `anu-rebuild` + `anu-pipeline` merged into **anu-build** — a single master orchestrator with 9 stages (0 INVENTORY through 8 DISTRIBUTION), computed construction order via topological sort, mandatory acceptance gates, and a 4-file documentation cascade (STEP_LOG.jsonl, BUILD_NARRATIVE.md, ANU_BUILD_MANIFEST.json, SUBSERIES_PLAN.json). All 18 active SKILL.md files rewritten to a common 11-section template enforced by new anu-doctor D16 check. Two archived skill folders (`anu-shiny-archived-20260509`, `anu-standard-v2-removed-20260509`) deleted. anu-doctor extended with D16–D19 (framework) and P15–P20 (project) checks. New canonical docs: `ANU_BUILD_PROTOCOL.md`, `SKILL_DEPENDENCY_GRAPH.md`, `ANU_AUDIT_REPORT_20260516.md`, plus 5 JSON schemas. LEDGER and PIPELINE_STATE schemas extended to v12.0. Skill count: 20 → 19 (net: −anu-rebuild −anu-pipeline +anu-build = −1). All 18 active stage/floating/infrastructure skills version-bumped. Deprecated skills retained as redirect stubs.
>
> **Changelog 2026-05-15 (v11.0).** Framework v10.0 → v11.0. Two new skills: anu-scaffold and anu-rebuild. Ten existing skills version-bumped. `anu-data` renamed to `anu-architecture`.
>
> **Changelog 2026-05-14 (v10.0).** Integration sweep: anu-pipeline v3.1, anu-review v4.1, new SKILL_VERSION_MATRIX.md.

---

## What is the Anu Framework?

The Anu Framework is a **19-active-skill framework (plus 2 deprecated redirect stubs = 21 skill folders) for agent-driven data construction, empirical research, and reproducible publication** that produces outputs reproducible without agents. It covers the full lifecycle from research through distribution, orchestrated by `anu-build` — a master skill that drives every other skill through a methodical 9-stage pipeline with computed construction order, mandatory gates, and a documentation cascade that enables reliable multi-agent handoffs.

---

## 19 Active Skills

| # | Skill | Version | Stage | Location | Purpose |
|---|-------|---------|-------|----------|---------|
| 1 | **Anu Research** | v3.1 | Stage 1 | `anu-research/SKILL.md` | Mine KB for quotes, references, methodology per series; verbatim-only `quote` contract (doctor P59), name-keyed workbook anchors |
| 2 | **Anu Adequacy** | v2.1 | Stage 2 (gate) | `anu-adequacy/SKILL.md` | Post-research statistical readiness gate; independent anchors only, two-reader anchor reconciliation |
| 3 | **Anu Ingestion** | v5.6 | Stage 3 | `anu-ingestion/SKILL.md` | Registry, DPRs, FPRs, decompositions, status taxonomy (+theoretical_validated / extension_only_validated / retired; enforced vocabulary for P06b), validation_class, Series ID Spec v2.2 (D/XS); object `series` canonical; multi-arm grammar, `role_class`, `seams`, purge ledger |
| 4 | **Anu Extension** | v4.4 | Stage 4 | `anu-extension/SKILL.md` | Extension methodology, EPRs, always-present divergence register, field-based binary invariant + external-study `performed_by`, vintage pinning; multi-arm rebuilds + adoption doctrine, `census_arms.py` |
| 5 | **Anu Scaffold** | v2.2 | Stage 5 (sub) | `anu-scaffold/SKILL.md` | Generate L01/P02/V03 stubs from registry entries; V03 scoped evidence |
| 6 | **Anu Replicator** | v4.3 | Stage 5 | `anu-replicator/SKILL.md` | L01/P02/V03 reproduction package + independent-anchor validation + mutation harness (`mutation_check.py`) + clean-room/portable replay (`cleanroom_replay.py`, replay receipt) |
| 7 | **Anu Chopped** | v3.1 | Stage 6a | `anu-chopped/SKILL.md` | Machine-readable CSV format; multi-arm columns; conflicting duplicates FAIL |
| 8 | **Anu Extenbook** | v4.0 | Stage 6b | `anu-extenbook/SKILL.md` | Human-readable 4-sheet Excel workbooks |
| 9 | **Anu Visualize** | v6.1 | Stage 7 | `anu-visualize/SKILL.md` | Interactive visualization (Plotly Dash / R Shiny) |
| 10 | **Anu Publish** | v2.4 | Stage 8a | `anu-publish/SKILL.md` | GitHub replication channel + `web` export contract (P01–P20 gate: P16 rights carried, P17 export parity incl. (d) subseries, P18 builder in tree, P19 redistributable grep, P20 replay receipt); roster-driven redistributable subset; `generate_package_registry.py` (schema-1.1 replication packages, `ANU_PACKAGE_SCHEMA.md`); audit pattern-set, scrub_dprs.py, `--layout`/`--dry-run` |
| 11 | **Anu Drive** | v2.1 | Stage 8b | `anu-drive/SKILL.md` | Google Drive consumer channel |
| 12 | **Anu Archive** | v2.1 | Stage 8c | `anu-archive/SKILL.md` | Audit-grade transparency channel; replay receipt + `artifact_identity` (A14/A15) |
| 13 | **Anu Review** | v5.4 | Floating | `anu-review/SKILL.md` | Quality audit (14 dimensions + D13/D14 gates); validation-class-partitioned certification; cold-read stage, offset-paste detector |
| 14 | **Anu Docs** | v3.1 | Floating | `anu-docs/SKILL.md` | Per-series documentation (T1/T2/T3 tiers) + the Anu Explainer (web-facing) + report layer (DOC12 `check_quotes.py`, `report_gate.py`) |
| 15 | **Anu Variant** | v2.0 | Floating | `anu-variant/SKILL.md` | Methodology variant tracking (VPRs) |
| 16 | **Anu Ledger** | v3.0 | Infrastructure | `anu-ledger/SKILL.md` | Artifact inventory + per-series stage tracking |
| 17 | **Anu Architecture** | v3.0 | Infrastructure | `anu-architecture/SKILL.md` | Format standard (BEA/BLS/FRED cache schemas) |
| 18 | **Anu Doctor** | v2.13 | Infrastructure | `anu-doctor/SKILL.md` | Framework (D01–D23) + project (P01–P59 incl. P06b/P09b/P29b/P32b/P40b; P52–P59 new in 2.13) self-audit; read-only by default (both modes); `--json`/`--full`/`--export-root`; `--stamp` certification; D20 package contract |
| 19 | **Anu Build** | v1.4 | Orchestrator | `anu-build/SKILL.md` | Master orchestrator: 9-stage pipeline + cascade (STEP_LOG single writer); rebuild-family mode C1–C21 |

All skills are located under `skills/`. The authoritative per-skill version matrix is [`SKILL_VERSION_MATRIX.md`](SKILL_VERSION_MATRIX.md). `anu-doctor` enforces that the matrix, this table, and every skill's frontmatter stay in agreement.

**Code is source of truth.** When framework executable code (`check_project.py`, `check_framework.py`, SKILL.md frontmatter `version:` fields, the schema validator) diverges from human-readable documentation, the code wins — docs get updated to match. anu-doctor's D-checks are the mechanical enforcement layer. There is no separate decision-log channel: decisions land directly in the canonical spec (`SERIES_REGISTRY_SCHEMA.md`, the affected `SKILL.md`, the framework rules file) with rationale in commit messages.

### Deprecated skills (redirect stubs)

| Skill | Former Version | Redirect |
|-------|---------------|----------|
| anu-rebuild | v1.1 | → `anu-build` (mode=rebuild) |
| anu-pipeline | v3.2 | → `anu-build` |

### Retired skill folders (deleted in v12.0)

- `anu-shiny-archived-20260509` — superseded by anu-visualize v5.0
- `anu-standard-v2-removed-20260509` — superseded by anu-ingestion v4.0

---

## Architecture

### Data Flow

```
                    Anu Architecture (format standard)
                    ==================================

KB/HDARP Extractions
        |
        v
  Stage 0: [Anu Build]        -->  ANU_BUILD_MANIFEST.json, SUBSERIES_PLAN.json
        |
        v
  Stage 1: [Anu Research]     -->  S###_research.json
        |
        v
  Stage 2: [Anu Adequacy]     -->  ADEQUACY_REPORT.json [GATE: score >= 80]
        |
        v
  Stage 3: [Anu Ingestion]    -->  series_registry.json, DPRs, Decompositions
        |
        v
  Stage 4: [Anu Extension]    -->  Extension methodology, EPRs
        |
        v
  Stage 5: [Anu Scaffold]     -->  L01/P02/V03 stubs
           [Anu Replicator]   -->  L01/P02/V03 package, VALIDATION_REPORT.json
        |
        +---> Stage 6a: [Anu Chopped]    -->  Validated CSVs
        +---> Stage 6b: [Anu Extenbook]  -->  4-sheet Excel workbooks
        |
        v
  Stage 7: [Anu Visualize]    -->  Interactive app + figure exports
        |
        v
  Stage 8a: [Anu Publish]     -->  GitHub replication repo
  Stage 8b: [Anu Drive]       -->  Google Drive consumer package
  Stage 8c: [Anu Archive]     -->  Audit-grade transparency package

  FLOATING:  [Anu Review]     -->  Quality audit at ANY stage
  FLOATING:  [Anu Docs]       -->  Per-series documentation (T1/T2/T3 tiers)
  FLOATING:  [Anu Variant]    -->  Methodology variant tracking

  INFRASTRUCTURE:
  [Anu Ledger]    -->  Artifact inventory (auto-regenerated after every step)
  [Anu Doctor]    -->  Framework + project consistency audit
  [Anu Build]     -->  Orchestrates all of the above via 4-file cascade
```

### Documentation Cascade (NEW in v12.0)

Every anu-build step produces exactly three writes:
1. **STEP_LOG.jsonl** — append-only event stream (one JSON line per action)
2. **ANU_LEDGER.json** — per-series artifact state (regenerated)
3. **BUILD_NARRATIVE.md** — chronological human/LLM-readable narrative (appended)

Plus at stage boundaries:
4. **PIPELINE_STATE.json** — top-level orchestration state (updated)

See [`ANU_BUILD_PROTOCOL.md`](ANU_BUILD_PROTOCOL.md) for the full multi-agent handoff specification.

### Data Integrity Constraints (MANDATORY)

**No Synthetic Data**: No skill may generate synthetic, estimated, or placeholder data. Every value must trace to a published source or documented analytical method. If data is unavailable, status is `data_unavailable` and the output is empty.

**No Proxies**: Extensions must use the EXACT same data source the original author used. Substitutions require a Concept Match Justification and `"proxy": true` flag.

**No Lazy Splices on Formulas**: If the original computed a formula, the extension must compute the same formula with extended components. Growth-rate splice is only valid for directly-observed time series.

**Content Type Classification**: Every series must be classified as `time_series`, `cross_sectional`, `theoretical`, or `derived`. Extensions only apply to `time_series`.

### Single Source of Truth: series_registry.json

Every output format reads from `series_registry.json`. See [`SERIES_REGISTRY_SCHEMA.md`](SERIES_REGISTRY_SCHEMA.md) for the schema specification.

### Two Namespaces (CANONICAL — site explainers copy from here)

The framework uses two **unrelated** letter-prefix vocabularies. Conflating them produces wrong public copy (it happened on live sites — a series-ID first letter was presented as a pipeline stage).

**1. Series-ID prefixes** identify *what a data series is* (Series ID Spec v2.2, anu-ingestion):

| Prefix | Meaning |
|---|---|
| `D` (project alias: `S`) | Primary series — from the book or study being replicated |
| `XS` | Extra series — book-appendix series (`xs_class: appendix`) or series from another study (`xs_class: external_study`) |

**2. Pipeline-script phase prefixes** identify *what a script does* (anu-architecture):

| Prefix | Meaning |
|---|---|
| `S##` | Setup |
| `L##` | Loading — fetch/read raw source data |
| `P##` | **Processing — and processing only** (construction, transformation) |
| `V##` | Validation — check outputs against benchmarks |
| `M##` | Manual adjustment (documented) |
| `A##` | Analysis |
| `O##` | Output |
| `E##` | Exploration |

A series ID's first letter says **nothing** about pipeline stages, and a script prefix says nothing about series classification. Public-facing "how this was built" copy must describe the pipeline using the script-phase table (counts derived from the replicator script inventory), and describe the catalog using the series-ID table — never by counting series IDs' first letters.

---

## What v12.4 adds — rebuild programmes, reproduction and report integrity

v12.4 turns the practices a multi-family rebuild programme had to invent into framework features. Each is generic (no project paths or data in any skill folder) and each has an expected-red test under `tools/tests/`.

| Feature | Where | What it guarantees |
|---|---|---|
| **Multi-arm series** | `SERIES_REGISTRY_SCHEMA.md` 2.4.0; anu-ingestion 5.6, anu-extension 4.4, anu-chopped 3.1; doctor P22/P29b | A series may carry book, current, extension, combined, recon, legacy and variant arms (`<sid>-<tokens>`, meaning from `role_class`); `seams` record where arms join; `period` is the finite span in both directions; purged ids are reserved forever (P52). |
| **Adoption doctrine** | anu-extension § Multi-Arm Rebuilds | A new primary never overwrites the old arm — the old arm is byte-preserved as `-RECON-*`/`-LEGACY-*`, the seam is re-measured before and after, protected consumers are listed. |
| **Family cycle (C1–C21)** | anu-build 1.4 `family_cycle/`; `ANU_FAMILY_CYCLE_STANDARD.md` | A rebuild family runs a fixed 21-stage cycle with gate discipline (`cycle_state.py`), frozen build spec, declared sources, fault catalogue, preservation check, numbers pack and decision tables; `python anu-build/build.py family list`. |
| **Clean-room replay** | anu-replicator 4.3 `cleanroom_replay.py` | A package is rebuilt in a room that can read only declared, sha256-pinned sources; six negative controls must be denied; two offline rounds compare values and bytes separately. |
| **Replay receipt + `artifact_identity`** | `REPLAY_RECEIPT.json`; anu-publish P20; anu-archive A14/A15; `ANU_PACKAGE_SCHEMA.md` §10 | A gate records the sha256 of the artifacts it certified; publish needs a certifying receipt (absent = WARN until promoted), the archive checks every archived copy carries the certified bytes. |
| **Publish gate P01–P20** | anu-publish 2.4 | Rights roster decides the redistributable subset; publish:false subseries never ship (P17(d), doctor P51(d)); the builder is in the project tree (P18); no internal or interpreter paths ship (P19). |
| **Report gate** | anu-docs 3.1 `scripts/report_gate.py`, `scripts/check_quotes.py` | Every quoted span matches a verified QUOTE_LEDGER row (DOC12, `quotes=n/n`); letter-only macros, tracer, tamper and rendered-text checks; decision rows and cite keys counted; report-of-record counts must equal the live JSON (doctor P58). |
| **Cold read** | anu-review 5.4 § Cold-Read Stage, `templates/COLD_READER_BRIEF.md` | A reader who authored nothing reads the rendered pages, checks ≥ 3 claims against originals and returns PASS or FIX-FIRST before delivery. |
| **Quote and anchor contracts** | anu-research 3.1, anu-adequacy 2.1; doctor P40/P40b/P59 | `quote` is verbatim only with verifier/locator/time; anchors are classed (`printed_independent`, `author_workbook`, `tautological`, `none_registered`) and a tautological anchor never counts as independent. |

---

## Data Repository Integration (across all stages)

**the data repository** (`<data-repository>/`) is the workspace's canonical economic data repository. The Anu Framework consumes the data repository as its primary external data source. Integration touches every stage:

| Stage | How it touches the data repository |
|---|---|
| **Stage 1 — anu-research** | Research JSONs cite the data repository sources by `repository_source_id` (matches `AUTHORITATIVE_COUNTS.json` keys). |
| **Stage 2 — anu-adequacy** | +1 score if cited source is in the data repository and live; -1 if cited but absent from the data repository and OPEN_APIS. |
| **Stage 2.5 — Data Acquisition from the data repository** | Project creates `Inputs/data-repository/[SOURCE]/` checkouts per `INPUTS_DATA_REPOSITORY_CONTRACT.md`. PROVENANCE.md records `repository_source_id`, version, file hashes. |
| **Stage 3 — anu-ingestion** | L## loaders import `lib/data/data_repository_loader.py`. Never read `<data-repository>/` directly. |
| **Stage 4 — anu-extension** | EPRs record the data repository source + snapshot timestamp. Extension refreshes the checkout when the data repository's canonical updates. |
| **Stage 5 — anu-replicator** | `lib/data/data_repository_loader.py` is the canonical helper. Hash-stamps every load against the data repository version. |
| **Stage 6 — anu-chopped / anu-extenbook** | Output formats record `repository_source_id` in subsource metadata. |
| **Stage 7 — anu-review** | D13 Data Authenticity gate checks: every repository-sourced series has valid PROVENANCE + non-drifting hashes. |
| **Stage 8 — anu-publish / anu-archive** | Published manifests include the `repository_version` pinned at construction time. |

**Canonical references**:
- `<data-repository>/` — the only valid count source
- `<data-repository>/` — checkout contract (PROVENANCE fields)
- `docs/DATA_REPOSITORY_INTEGRATION_SPECIFICATION.md` — cross-workspace governance

**Anti-patterns** (anu-doctor flags):
- Project ingests data via custom API clients that duplicate the data repository collectors
- Hardcoded paths into `<data-repository>/`
- Reading through another project's checkout instead of maintaining own
- Citing hand-curated record counts ("64.9M") instead of pointing at `AUTHORITATIVE_COUNTS.json`

---

## How to Build a New Project

```
/anu-build init --project <path> --mode fresh
/anu-build run-to-completion
```

Or step by step:
1. `/anu-build init --mode fresh` — Stage 0: generate manifest + construction plan
2. `/anu-build run-stage 1` — Research
3. `/anu-build run-stage 2` — Adequacy gate
4. `/anu-build run-stage 3` — Ingestion
5. `/anu-build run-stage 4` — Extension
6. `/anu-build run-stage 5` — Replication (L01/P02/V03 in topo order)
7. `/anu-build run-stage 6` — Output (chopped + extenbooks)
8. `/anu-build run-stage 7` — Visualization
9. `/anu-build run-stage 8` — Distribution (publish + drive + archive)

Run `/anu-build status` at any point to see progress. Run `/anu-build handoff` to close a session.

---

## Reference Implementations

- **the reference project** (`<project>/`) — replication of Anwar Author's *Capitalism: Competition, Conflict, Crises* (2016). Most complete project; exercises all skills. The v11.0 reference.
- **reference project A** (`<project>/`) — replication of Author & Tonak's *Measuring the Wealth of Nations* (1994). 64 series, first project built end-to-end on anu-build v12.0.

---

## Paper Target Ledger (Replication Contract Phase)

**Added 2026-05-27 (additive).**

Empirical-paper replication projects under the Anu Framework — where Python
output must agree with a published paper's tables/figures and/or a canonical
Stata log — should adopt the **Paper Target Ledger Protocol**
([`protocols/PAPER_TARGET_LEDGER_PROTOCOL.md`](protocols/PAPER_TARGET_LEDGER_PROTOCOL.md))
during the contract-gate / W2.5-equivalent phase (roughly Stage 3 ingestion +
Stage 5 replicator, between data load and headline comparison).

The protocol codifies five documented "target is the bug" failure modes from
a worked replication study:

1. **Hand-typed transcription error** (sign-flipped targets)
2. **Wrong Stata log block** (rolling-window vs full-sample IRLS)
3. **Wrong paper table row** (Baseline vs Richer Model)
4. **Misread-prior-conclusion** (a handoff inverted a remediation note's verdict)
5. **Bar-chart visual-read** (bar-chart heights treated as precise)

Operational rule: **first 10 minutes on the target, not the code.** When Python
selectively disagrees with a target while other metrics match, the first
hypothesis is that the target is wrong. Reference implementation:
`<project>/Technical/AnuData/studies/<study>/code/lib/target_ledger.py`
(study-local; promotion to a shared framework module pending maintainer approval).

Adoption is opt-in until the next framework-level review. Projects in the
"protocol does not apply" category (no canonical Stata source; first-of-its-kind
extraction with no published table; pipeline contract-gates) remain valid.

---

## Canonical References

- [`SKILL_VERSION_MATRIX.md`](SKILL_VERSION_MATRIX.md) — per-skill version table
- [`ANU_FRAMEWORK_GLOSSARY.md`](ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary
- [`SERIES_REGISTRY_SCHEMA.md`](SERIES_REGISTRY_SCHEMA.md) — registry schema
- [`ANU_PACKAGE_SCHEMA.md`](ANU_PACKAGE_SCHEMA.md) — replication-package (`anu/`) contract, schema 1.1; enforced by anu-doctor D20 (v12.3); §10 replay receipt, `artifact_identity`, publish P18–P20, archive A14–A15 (v12.4)
- [`ANU_FAMILY_CYCLE_STANDARD.md`](ANU_FAMILY_CYCLE_STANDARD.md) — the C1–C21 rebuild-family contract (anu-build 1.4, v12.4)
- [`ANU_VALIDATION_ANCHORS_PATTERN.md`](ANU_VALIDATION_ANCHORS_PATTERN.md) — independent anchors; §10 anchor classes and two-reader reconciliation (v12.4)
- [`SKILL_DEPENDENCY_GRAPH.md`](SKILL_DEPENDENCY_GRAPH.md) — skill dependency DAG
- [`ANU_BUILD_PROTOCOL.md`](ANU_BUILD_PROTOCOL.md) — multi-agent handoff protocol
- [`DATA_PROVENANCE_STANDARDS.md`](DATA_PROVENANCE_STANDARDS.md) — provenance chain spec
- [`protocols/PAPER_TARGET_LEDGER_PROTOCOL.md`](protocols/PAPER_TARGET_LEDGER_PROTOCOL.md) — paper-target ledger discipline for replication projects

---

*Anu Framework v12.4 — Data Construction, Empirical Research, and Reproducible Publication*
*Location: docs/ANU_FRAMEWORK_OVERVIEW.md*
