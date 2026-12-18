# Anu Framework — Changelog

The single chronological record of framework-level changes. Per-skill version history lives in each `SKILL.md`; this file records framework-wide events — skill additions, version unifications, new canonical docs, structural changes.

The authoritative current state is always [`ANU_FRAMEWORK_OVERVIEW.md`](ANU_FRAMEWORK_OVERVIEW.md) and [`SKILL_VERSION_MATRIX.md`](SKILL_VERSION_MATRIX.md). `anu-doctor` enforces that they agree with every skill's frontmatter.

---

## 2026-09-23 — v12.4: the rebuild-programme release

Framework 12.3 → 12.4. A large series-rebuild programme exercised the framework end to end and recorded what it had to work around; v12.4 turns those lessons into generic framework code. The rule from 12.3 holds: **no check was softened to keep a previously-green project green.** A claim of "certified / 0 FAIL" issued under `anu-doctor` 2.12 is not a 2.13 claim; re-run with `--stamp` before quoting it.

### Skills changed

- `anu-doctor` 2.12 → **2.13** — project mode is **P01–P59**; framework mode is **D01–D23**.
  - **Scope repairs:** P09b checks magnitude per arm; P22 follows the v12.4 subseries-id grammar and the `role_class` enum; P29/P29b are bidirectional over finite years; P43 accepts scoped per-series validation evidence; P50/P51 take `--export-root`; P40/P40b read `validation.anchor_class` (a `tautological` anchor is never independent); P51(d) forbids shipping a subseries marked `publish:false`; P07/P08 exempt unpublished `data_unavailable*` and `retired*` tombstones.
  - **New checks:** **P52** purge-ledger id reuse, **P53** a V03 PASS without its arm or anchor, and unbounded waivers, **P54** conflicting duplicate (series, arm, year) keys (all FAIL); **P55** bundled-copy parity, **P56** `DIVERGENCE_REGISTER` schema and unregistered deviation prose, **P57** tolerance ceiling (code looser than the registry), **P58** gate report of record against the live JSON (WARN); **P59** research quote contract, RQ1–RQ3 FAIL and RQ4 WARN.
  - **Output and safety:** `--json` prints one JSON document with every item and writes nothing; `--full` prints every item. Framework mode is read-only by default (`--write-estate` opts in to writes). D22 covers three wrappers (`check_project.py`, `check_framework.py`, `anu_build.py`); D20 enforces the replication-package contract.
- **Multi-arm series.** `SERIES_REGISTRY_SCHEMA.md` 2.4.0: hyphen-token subseries grammar, `role` / `role_class`, `seams`, period as a finite span, and a purge ledger. `anu-ingestion` 5.6; `anu-extension` 4.4 (a never-overwrite adoption doctrine, ratio doctrine: extend the components and recompute, and `scripts/census_arms.py`); `anu-chopped` 3.1 (conflicting duplicates FAIL, check V14).
- **Family-cycle engine.** `anu-build` 1.4 adds rebuild-family mode (stages C1–C21, `family_cycle/`, `ANU_FAMILY_CYCLE_STANDARD.md`). The STEP_LOG has a single writer that allocates ids and refuses a write whose pre-hash does not match. All 15 components were proven equivalent to the earlier hand-run procedure.
- **Reproduction and packaging.** `anu-replicator` 4.3 adds `cleanroom_replay.py` (declared-source closure, six negative controls, two offline rounds, and a `REPLAY_RECEIPT.json` carrying an `artifact_identity`). `anu-publish` 2.4: the pre-publication gate runs **P01–P20** (P17(d) subseries parity, P18 builder in tree, P19 redistributable grep, P20 replay receipt) with a roster-driven redistributable subset. `anu-archive` 2.1 carries the receipt and `artifact_identity` into the archive.
- **Report, quote and review layer.** `anu-docs` 3.1 (DOC12 quote gate `check_quotes.py`; `report_gate.py` with DOC13–DOC16, decision rows and cite keys; an answers-first tier). `anu-review` 5.2 (cold-read stage with an independent reader and rendered pages; offset-paste detector). `anu-research` 3.1 (verbatim-only `quote`, name-keyed workbook anchors). `anu-adequacy` 2.1 (independent anchors only; two-reader reconciliation).
- `anu-scaffold` 2.2 — V03 templates write `validation/<sid>.json` and refuse an empty PASS. `anu-drive` 2.1 (docstring).
- Generated files take the framework number from `tools/VERSION.txt` (`framework_version_label()`), never from a hard-coded string.

### Recertification

A golden comparison against a frozen 2.12 copy of the doctor maps every new FAIL and WARN identity to a cause and an owner; none was softened. `RECERTIFICATION.md` carries the 2.13 row.

### Open for the next release

The registry JSON schema is not enforced by any check, and `SKILL.md` bodies over 500 lines stay unsplit pending a change to the D10 length rule.

---

## 2026-12 — 12.3.1: release-version check and a warning for v11.0.0 users (framework version 12.3; folded into 12.4)

- **For users of v11.0.0.** The v11.0.0 archive generator deletes an existing archive folder of the same version (`<Project>_Archive_v<version>`) and writes the ZIP even when validation fails. Since 12.3 the generator refuses an existing archive folder or ZIP and withholds the ZIP after a failed validation, and the 12.4 generator additionally verifies the written package before reporting success. Back up any archive folder before running v11.0.0 again.
- **anu-doctor D23.** `tools/check_framework.py` fails when the README headline version differs from `VERSION`, or when `VERSION` belongs to another framework line. The 12.3 checker accepted a deliberately wrong headline. Expected-red tests: `tests/test_framework_d23.py`. In the plugin layout `VERSION` is the suite release, `.claude-plugin/plugin.json` must carry the same value, and each skill's `metadata.framework_version` carries the framework line.

---

## 2026-10-09 — `anu-review` 5.1 → 5.2: certifier repair (framework version unchanged)

The `anu-review` scripts did not enforce the `SKILL.md` contract: on invalid inputs the runner reported 100% / EXEMPLARY, the EPR parser read `NOT CERTIFIED` as `CERTIFIED` and credited 0% faithfulness like 100%, and D10 was stated with two different formulas. `run_review.py` now scores D1–D12 with the documented weights, applies D13/D14 as gates, and returns a non-band `UNVERIFIED` level when evidence (source-reading receipt, a D13 verdict, any dimension) is missing; the old presence checks are weight-0 diagnostics. `validate_epr.py` reads one exact status enum and flags faithfulness < 50% separately from completeness. D10 is one formula (0.35 / 0.55 / 0.10). Contract tests: `tests/test_anu_review_contract.py`.

---

## 2026-09-05 — v12.3: the enforcement release

The framework described fifteen defect classes that no check actually enforced. A review that read the specs against real projects found each one live somewhere: dead path literals pointing at archived project roots, exceptions swallowed on data paths, credential values sitting in trees, coverage windows the shipped data did not support, units that disagreed with their own source, random-number generators standing in for agency data, README counts that no longer matched their registry, restricted sources shipped under a blanket licence, exports carrying ids their registry did not hold, and validators that passed on any input at all.

v12.3 closes them in code. The rule it follows throughout: **no check was softened to keep a previously-green project green.** A project that was clean under an older doctor and now fails has a defect that was always there and unmeasured.

### Skills changed

- `anu-doctor` v2.7 → **v2.12** — twelve new project-mode checks: **P45** path literals resolve (with an installation-supplied archived-root list, empty by default), **P46** no silently-swallowed exceptions, **P47** UTF-8-safe writers, **P49** no credential values (reported as `path:line` plus the first four characters — the value is never printed), **P06b** status taxonomy on every registry dialect, **P29b** coverage claims backed by the shipped data, **P44** units vs source with magnitude guards, **P09b** data authenticity, **P48** index claims measured against the registry, **P50** rights carried into the export, **P51** export parity, **P40b** anchor independence by expected-red. Two framework-mode checks: **D20** replication-package contract and parity, **D22** entry-point integrity. The doctor is now **read-only by default** (`--write-matrix` and `--stamp` opt in) and carries a **registry-shape gate**: an array-form `series` block is normalised, and anything else exits 3 `UNSUPPORTED-LAYOUT` rather than raising a traceback. Modules that used to crash the checker now get verdicts.
- `anu-publish` v2.1 → **v2.3** — the pre-publication gate runs **P01–P17**, adding **P16_RIGHTS_CARRIED** and **P17_EXPORT_PARITY**. Ships a new generic package generator, `generate_package_registry.py`.
- `anu-ingestion` v5.2 → **v5.5** — the object-keyed `series` block is canonical for project registries, and the status-taxonomy table becomes the *enforced* vocabulary that `anu-doctor` P06b reads, rather than advisory prose.
- Thirteen further skills brought to their current versions: `anu-research` 3.0, `anu-adequacy` 2.0, `anu-extension` 4.2, `anu-replicator` 4.2, `anu-chopped` 3.0, `anu-extenbook` 4.0, `anu-visualize` 6.1, `anu-drive` 2.0, `anu-archive` 2.0, `anu-review` 5.1, `anu-variant` 2.0, `anu-ledger` 3.0, `anu-architecture` 3.0.
- All 21 skills now declare `part-of: Anu Framework v12.3`.

### Canonical docs added

- [`ANU_PACKAGE_SCHEMA.md`](ANU_PACKAGE_SCHEMA.md) — the schema-1.1 replication-package contract that `anu-doctor` D20 enforces. It governs the third publication surface: not the canonical registry, not the web export, but the public `anu/` package a stranger clones.
- [`RECERTIFICATION.md`](RECERTIFICATION.md) — a "certified / 0 FAIL" claim is valid only for the doctor version and date that issued it. `anu-doctor` P48 enforces the rule; `--stamp` writes the machine-readable block it checks against.

### Structural changes

- `SERIES_REGISTRY_SCHEMA.md` reconciled to 2.3.0: `D`/`XS` canonical (`AD` recorded as legacy), the object form of `series` stated as canonical in list form, and a new `validation.expected_red` block that P40b reads.
- Self-tests ship in [`tests/`](../tests) — one expected-red case per new check, so a check that cannot fail is caught before release.

---

## 2026-08-15 — skill release: terminal `retired` status

`anu-doctor` v2.6 → **v2.7** and `anu-ingestion` v5.3 → **v5.4**. `retired[:reason]` becomes a terminal series status and inherits every `data_unavailable*` exemption. A series that was withdrawn is now distinguishable from one whose data was never available — previously both had to be recorded as unavailable, which made the registry describe two different situations with one word. No framework version bump.

---

## 2026-07-10 — skill release: the checkers audited

A remediation pass on the checkers themselves, after a project found the checker agreeing with claims that were not true.

- `anu-doctor` v2.4 → **v2.6** — **P24 repaired and promoted WARN→FAIL**: it had been reading a ledger key that no longer existed, so a stale ledger passed silently. New **P32b** (reference-value key-space shape), **P41** (a registry status must be *earned* by its validator's verdict), **P42** (predecessor ↔ crosswalk bijection, which catches a swapped predecessor link that the forward-only P14 missed), **P43** (validation-report freshness). **P40** redesigned from a metadata predicate into a round-trip census over every published series, with an exemption for series that carry an independent anchor or an honest no-anchor census. **P28** widened to accept namespaced decision ids.
- `anu-publish` v2.1 → **v2.2** — `audit.py` gained the full internal-reference pattern class, and `generate_publish_package.py` gained `--layout` and `--dry-run` so a project whose tree does not match the canonical layout can publish without a manual re-mirror.

No framework version bump: both are skill-level releases.

---

## 2026-06-10 — v12.2: web readiness

Triggered by a downstream website platform overhaul; the framework's public-facing surface had to become a contract rather than a convention.

- **Series ID Spec v2.2** (`anu-ingestion` v5.2): canonical prefixes are now `{D: primary, XS: extra}`; legacy `AS`/`ES`/`AD` are rejected by `anu-doctor` P12. `XS` entries carry `xs_class` (`appendix` | `external_study`) and `xs_attribution`, which drive website sectioning. New mandatory registry fields `display_name`, `publish` and `triage`; per-subseries `label` and `units`; `mixed_*` unit strings banned.
- **`anu-publish` v2.1**: P10 (absolute paths) and P11 (internal references) promoted WARN→FAIL, after workspace paths shipped to a public site under WARN. New **`web` packaging profile** — the formal Anu→website export contract: publish-filtered registry, chopped CSVs, parquet, a generated `data_dictionary.csv`, explainers, scrubbed DPRs and `WEB_MANIFEST.json`. New gates P13 (dictionary present), P14 (units declared), P15 (no unpublished series).
- **`anu-docs` v3.0**: the **Anu Explainer** — the web-facing per-series artifact, five fixed sections, no file paths, no wide tables, quotes anchored in the knowledge base. The DPR is repositioned as the downloadable full-provenance record behind it.
- The canonical **"Two namespaces"** section was added to `ANU_FRAMEWORK_OVERVIEW.md`: series-ID prefixes and pipeline-script prefixes are unrelated vocabularies, and conflating them had already produced wrong copy on a live site.

---

## 2026-05-24 — v12.1: specs and decisions layer

No skill-version bumps — a spec-layer release.

- **Verbatim-quote schema** for research JSONs: quotes are records inside `entries[]` with `entry_type == "verbatim_quote"`; a top-level `verbatim_quotes[]` array and inline legacy fields are deprecated.
- **`validation.reference_values` is year-keyed scalars only.** Non-year statistics move to a companion field, `validation.derived_statistics` (registry schema v2.3.0+). The two had been mixed, which made a shape check impossible to write.
- `anu-doctor`'s checkers become framework-shipped entry points rather than per-project authored scripts.
- `extension_year_range` codified as a field separate from `year_range`, so a book-period range stays stable when extension data is added.
- `artifacts.derived_no_l01` added, for derived series that legitimately have no loader.

---

## 2026-05-16 — v12.0: consolidation into `anu-build`

`anu-rebuild` and `anu-pipeline` were merged into **`anu-build`** — a single master orchestrator with nine stages (0 INVENTORY through 8 DISTRIBUTION), construction order computed by topological sort, mandatory acceptance gates, and a four-file documentation cascade (`STEP_LOG.jsonl`, `BUILD_NARRATIVE.md`, `ANU_BUILD_MANIFEST.json`, `SUBSERIES_PLAN.json`).

Every active `SKILL.md` was rewritten to a common 11-section template, enforced by the new `anu-doctor` D16 check; D17–D19 and project checks P15–P20 followed. Two archived skill folders were deleted.

The merged pair was **not** reduced to redirect stubs in this repository: both still ship complete instructions, because `anu-build` does not restate the pipeline-stage dependency tables or the end-to-end rebuild runbook. The count stated everywhere is **21 shipped = 19 current + 2 superseded**.

---

## 2026-05-15 — v11.0: reference-replication rebuild absorption

The 21-commit reference-replication rebuild — a public-facing replication package taken from blank scaffold to 64/64 PASS with `git push` to GitHub — surfaced 12 friction points the framework had no answer for. v11.0 absorbs them.

### Skill renamed

- `anu-data` → **`anu-architecture`** ("AnuData Architecture" → "Anu Architecture"). The "AnuData" name created a parallel brand inside a framework whose every other skill is named `anu-*` — readers were learning two names for one unified system. Skill folder renamed; project-level default folder `Technical/AnuData/` → `Technical/AnuArchitecture/`; legacy `Technical/AnuData/` folders in existing projects remain valid and are recognized by tooling.

### Skills added (18 → 20)

- **#19 `anu-scaffold`** (v1.0) — generates `L01_loaders/`, `P02_processors/`, `V03_validators/` script stubs from `series_registry.json` entries. Auto-selects template (`direct_column`, `derived`, `matrix_summary`) from the registry's `content_type` and construction blocks. Replaces the 17 one-off generator scripts written by hand during the reference-replication build.
- **#20 `anu-rebuild`** (v1.0) — 6-wave salvage-and-port meta-workflow for taking a predecessor project Anu-Framework-native. Wraps the cadence proven on the reference replication (Foundation → per-cohort → Distribution → Polish) into a reusable skill. Sub-commands: `salvage`, `crosswalk`, `scaffold`, `wave-execute`, `closeout`.

### Skills changed

- `anu-research` v2.0 → **v2.1** — adds `port` sub-command that ingests a predecessor project's research JSONs and rewrites IDs against an external mapping table.
- `anu-ingestion` v4.0 → **v4.1** — adds `migrate-scheme` (cross-project ID remapping with a CSV mapping table) and `batch-create-dpr --cohort` (cohort-level DPR scaffolding from a template). Codifies the series-status taxonomy as an enum.
- `anu-extension` v3.4 → **v3.5** — adds `batch-create-epr --cohort` for cohort-level EPR scaffolding. Integrates with the central `DIVERGENCE_REGISTER.json` via the new shared helper.
- `anu-replicator` v3.0 → **v3.1** — prescribes a `lib/` shared-helpers layout (`lib/data/`, `lib/transforms/`, `lib/validation/`, `lib/io/`) so cross-series patterns (BookColumnLoader, BenchmarkValidator, cached-API readers, IO matrix utilities) live in one canonical place.
- `anu-data` v2.0 → **anu-architecture v2.1** — RENAMED from `anu-data` (AnuData Architecture) to `anu-architecture` (Anu Architecture) for framework-name consistency. Skill folder `anu-data/` → `anu-architecture/`; project-level folder default `Technical/AnuData/` → `Technical/AnuArchitecture/` (legacy `Technical/AnuData/` still recognized). v2.1 also documents canonical cache schemas for BEA NIPA (DataValue comma-stripping, UNIT_MULT exponent application), BLS, and FRED API responses.
- `anu-pipeline` v3.1 → **v3.2** — ships `templates/run.py.j2` that scaffolds a project-level `run.py` with `--validate-only`, `--from <stage>`, `--series <sid>`, and `--health` modes.
- `anu-publish` v1.1 → **v1.2** — ships `audit.py` (port of the reference replication's `S06_publish_scrub_audit.py`). Formalizes `.publish_ignore` as a standard with documented FAIL/WARN scrub patterns.
- `anu-doctor` v1.0 → **v1.1** — adds project mode via `check_project.py`. Ten P##-checks (P01–P10) audit individual data projects for DPR coverage, L01/P02/V03 triad completeness, research-registry alignment, chopped subseries match, status-taxonomy enum compliance, synthetic-data detection, and divergence logging.
- All 20 skill `SKILL.md` headers updated to `part-of: Anu Framework v11.0`.

### Infrastructure added

- **`_shared/`** package (not a skill) — cross-skill helpers. Ships `divergences.py` with `register_divergence(series_id, skill, category, predecessor_value, new_value, rationale)` so any skill can write to `<project>/DIVERGENCE_REGISTER.json`. Categories: ingestion, extension, manual_adjustment, scaffolding, scrub.

### Canonical docs added

- A full SKILL.md specification for the new `anu-rebuild` skill was drafted as an RFC. It was implemented as `skills/anu-rebuild/SKILL.md` (since consolidated into `anu-build`), and the RFC draft — superseded by the skill it specified — is no longer carried in this repository.

---

## 2026-05-14 — v10.0 integration sweep (example-replication Sessions 30–35)

The framework was brought to full internal consistency over six working sessions driven by the example replication.

### Skills added
- **#17 `anu-archive`** (v1.0) — audit-grade transparency distribution channel; ships `generate_archive_package.py`.
- **#18 `anu-doctor`** (v1.0) — framework self-audit; ships `check_framework.py`. Checks D01–D12: version consistency across the frontmatter / matrix / overview triangle, `requires:` integrity, canonical-doc existence, generator-script existence, stage-map coherence, stale-version-string detection.

### Skills changed
- `anu-pipeline` v3.0 → **v3.1** — Stage 8 split into three sibling channels: 8a Publish, 8b Drive, 8c Archive. `anu-docs` added as a floating skill. Stage map updated to 18 skills.
- `anu-review` v4.0 → **v4.1** — D14 (Outward-Facing Intelligibility) formalized as a gate. Clarified D1–D12 as the weighted dimensions (sum 100 %) and D13/D14 as gates scored separately — fixing a pre-existing 110 %-sum bug.
- `anu-extension` v3.3 → **v3.4** — Outputs section tightened to enumerate five concrete artifacts (EPR, EXTENSION_LOG.json, registry block, extended subseries, Divergence Register).
- `anu-drive` v1.0 → **v1.1** — gained an executable generator, `generate_drive_package.py`.
- `anu-publish` v1.0 → **v1.1** — gained an executable generator, `generate_publish_package.py`; validation gate renumbered to P01–P12.
- All skill `SKILL.md` headers unified to `part-of: Anu Framework v10.0` (previously a mix of v6.0/v7.0/v8.0/v9.0).

### Canonical docs added
- `ANU_FRAMEWORK_GLOSSARY.md` — shared vocabulary (56 entries).
- `SERIES_REGISTRY_SCHEMA.md` + `schemas/series_registry.schema.json` — formal registry schema.
- `DATA_PROVENANCE_STANDARDS.md` — DPR / EPR / FPR / VPR record specs.
- `SKILL_VERSION_MATRIX.md` — the authoritative per-skill version / stage / `requires:` table.
- `ANU_FRAMEWORK_CHANGELOG.md` — this file.

### Structural changes
- The **three external distribution channels** (`anu-publish`, `anu-drive`, `anu-archive`) are now formally defined as siblings — same upstream inputs, three audiences. `anu-archive` mirrors the Publish repo and the Drive package and adds the full provenance trail.
- Every skill now carries a `## Canonical references` section linking the shared docs relevant to it.
- The `docs/` set was reconciled — obsolete docs (describing the removed `anu-standard` skill) moved to `docs/_Archive/`; stale current-state version strings corrected across the doc set.
- `anu-ledger` now records distribution events (a `distribution` block tracking which channel shipped which version when).

### Reference implementation
- **the example replication** (`<project>/`) is designated the framework's reference implementation — the most complete Anu Framework project and the known-good example for new projects to copy. It exercises all 18 skills and all three distribution channels.

---

## Earlier history

Pre-v10.0 history is recorded in the individual skill `SKILL.md` Version History sections and in `ANU_FRAMEWORK_OVERVIEW.md`'s changelog block. Notable prior milestones:

- **v9.0** (May 2026) — `anu-publish` added as Stage 8.
- **v8.0** (May 2026) — `anu-pipeline` v3.0 rewrite: Research→Adequacy reorder, Review made floating.
- **v6.0** (April 2026) — Validation (V##) and Manual Adjustment (M##) stages added to the replicator.
- Earlier — the framework grew from the original `anu-standard` (now removed, superseded by `anu-ingestion`) and `anu-shiny` (now archived, superseded by `anu-visualize`).

---

*Maintained alongside `ANU_FRAMEWORK_OVERVIEW.md`. New framework-level events append a dated section at the top.*
