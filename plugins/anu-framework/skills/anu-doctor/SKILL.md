---
name: anu-doctor
description: "Two-mode self-audit. **Framework mode** (`check_framework.py`): verifies the Anu Framework is internally consistent — skill versions match the matrix/overview, `requires:` resolves, `part-of:` matches current version, canonical docs exist, no archived skill references, generator scripts present. **Project mode** (`check_project.py`): verifies an individual data project is internally consistent — DPR coverage, L01/P02/V03 triad, registry alignment, chopped match, synthetic-data detection."
metadata:
  version: "2.13"
  when-to-use: "After editing any SKILL.md, the framework overview, or the version matrix; before a framework release; OR after editing series_registry.json, code/ scripts, or research JSONs in a project; or when an agent reports a cross-reference that does not resolve"
  search-hints: "doctor audit framework consistency version matrix requires cross-reference integrity self-check lint project registry triad coverage"
  argument-hint: "[framework|project] [--fix]"
  requires: none
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Edit, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

P23 writes SERIES_CORRESPONDENCE_MATRIX.json only with --write-matrix. Project --json prints stdout and writes nothing; framework --json writes its requested report. P36 is field-based (extension block/year_range_extension/extension_* role), with source_study external-study exemption. Current P36 executable still restricts extended statuses to validated_book_and_extension and its partial form: extension_only_validated compatibility is unresolved; do not claim it passes. Count 19 active + two redirects, not 21 active. Certification is scoped to checker version/date.

# Anu Doctor v2.13

**v2.13 (2026-09-23, Anu Framework v12.4)** — the scope-and-harvest release. Project mode is now **P01–P59**: eight new checks **P52–P59** (purge-ledger id reuse, V03 PASS without arm/anchor + unbounded waivers, conflicting duplicate keys, bundled-copy parity, DIVERGENCE_REGISTER schema, tolerance ceiling, gate report of record, research quote contract), scope repairs to P09b (per arm), P22 (v12.4 subseries grammar + `role_class`), P29/P29b (bidirectional, finite years), P43 (scoped evidence), P40/P40b (`anchor_class`), P50/P51 (`--export-root`; P51(d) subseries clause), and the P07/P08 unpublished-tombstone exemption. Output: `--json` (stdout, every item, writes nothing) and `--full`. Framework mode is read-only by default (`--write-estate` opts in to `D20_ESTATE_REPORT.csv`); D22 covers three wrappers. A "certified / 0 FAIL" claim issued under 2.12 is not a 2.13 claim.

**v2.8–v2.12 (2026-09-05, Anu Framework v12.3)** — the checker release that closes the 15 unenforced defect classes found by the 2026-09-04 skeptical review. Project mode gains **P06b, P09b, P29b, P40b, P44–P51** (twelve checks, each with an expected-red test), a registry-shape gate (list-form registries normalised; `UNSUPPORTED-LAYOUT` exits 3), and becomes **read-only by default** (`--write-matrix`, `--stamp` opt in). Framework mode gains **D20** (replication-package contract, `docs/ANU_PACKAGE_SCHEMA.md`) and **D22** (wrapper integrity). Certification semantics: a "certified / 0 FAIL" claim is valid only for the doctor version and date that issued it (P48 enforces). Details in Version History.

Two-mode self-audit for framework and project consistency. "Entirely integrated across all skills" is not a state you reach once — it is a property you have to *keep*. Anu Doctor turns integration from a recurring manual cleanup into an invariant the framework enforces on itself.

**v2.6 (2026-07-10)** — reference project B post-v1.6 A2 WARN-closeout (three project-mode checks widened; no new checks; framework stays v12.2). **P28 namespace convention**: the decision-log filename pattern now accepts TD.5 namespaced ids `<PREFIX>-NNNN_slug.md` (e.g. `PRJ-0020_…`, `FW-0007_…`) alongside old-style bare `NNNN_slug.md`, and skips the `DECISION_NAMESPACE.md` convention file; the 4-digit integer stays canonical for the sequential/gap check (DECISION_NAMESPACE rule 1). **P40 census + anchors-key exemption**: a `publish:true` loader-shared-round-trip series is now also exempt when it carries an honest no-printed-anchor census (`validation.independent_anchor_census.status == "no_printed_anchor_available"` — a printed figure with no per-year value structurally cannot have an independent printed anchor) OR a `validation.anchors` re-measured-from-book block (a key variant of `independent_anchors`); the residual WARN then names only series lacking BOTH an anchor and a census entry. On reference project B this drops P40 44 → 7. **P32b** unchanged in code; reference project B S1301 acknowledged via `year_column_is_index`. Self-tests extended: `tools/tests/test_project_checks_v25.py` (test_P28 + P40 census/anchors cases; 10/10 groups).

**v2.5 (2026-07-10)** — reference project B v1.6 remediation of the P1-priority checker defects. **P24 repaired + promoted to FAIL**: reads the real `generated_at` ledger key (legacy `generated`/`last_updated` fallbacks retained), scans null-ts STEP_LOG entries for the newest parseable timestamp, and now also compares the ledger against `registry.last_updated` and the newest chopped-CSV mtime — a stale ledger is a FAIL, not a vacuous PASS. **New P32b** shape-guards `reference_values` keys: time_series/derived must be 4-digit-year keyed (FAIL), theoretical/cross_sectional point-index keys WARN unless acknowledged (`year_column_is_index`/`derived_statistics`). **P40 redesigned**: a round-trip census over ALL `publish:true` series — flags any whose V03 benchmarks a data file its L01 also loads, exempting series that carry an independent anchor (registry `independent_anchors`/`plausibility_rules` or an inline V03 `ANCHORS=`/`TRUTH=` block; kills the XS-inline-anchor false positives). **New P41**: registry status must be *earned* — a `book_period_validated` status is a FAIL when the VALIDATION_REPORT verdict is `PASS_DATA_UNAVAILABLE`/book-period-empty (and vice versa; the interim `validation_class` field is honoured). **New P42**: `predecessor_ids` ↔ MIGRATION crosswalk bijection (catches the S707/S711 `cd_id` swap). **New P43**: VALIDATION_REPORT freshness vs chopped CSVs (WARN; >30 days with newer chopped ⇒ FAIL). Self-tests: `tools/tests/test_project_checks_v25.py`.

**v2.3 (2026-05-19, evening)** added seven project-mode checks (P30-P36) following the reference project A/reference project B comprehensive hyper-review session: rollup freshness (P30), DPR↔registry status sync (P31), V03↔registry reference-value match (P32, enforces registry-side `validation.reference_values`), no nested .git in Inputs/ (P33), orphan figures (P34), PROJECT_INDEX.md presence (P35), and the extension binary invariant (P36: subseries with -EXT iff `extension` block populated and complete; see `SERIES_REGISTRY_SCHEMA.md` § Extension Binary Invariant and `anu-extension/SKILL.md` § Binary State). Also: P04 is now format-aware (reads `chopped_format` from registry; see `anu-chopped/SKILL.md` § Format Selection) and the P02 LPV triad regex requires compact `L01_<sid>.py` naming (see `anu-replicator/SKILL.md` § Canonical Script Naming; descriptive `_load`/`_construct`/`_validate` suffixes are non-canonical). Historical context: `docs/{reference project A,reference project B}_HYPER_REVIEW_2026-05-19.md`.

**v2.2 (2026-05-19)** added six project-mode checks (P24-P29) targeting integrity-of-state failures observed in the reference project A/reference project B parallel build review: stale ledgers (P24), exemplar-only ledgers (P25), hand-populated PIPELINE_STATE (P26), `anu_doctor_status: not_run` while stages are complete (P27), retroactive decision approvals (P28), and registry/chopped year_range drift (P29). See `docs/ANU_REBUILD_LESSONS_v1.md`.

---

## Stage Position

**Infrastructure** — does not touch project data; audits the framework itself and individual project consistency. Auto-invoked by anu-build after every stage advance.

---

## Inputs

| Input | Source | Required |
|-------|--------|----------|
| `skills/anu-*/SKILL.md` | All skill files | Yes (framework mode) |
| `docs/ANU_FRAMEWORK_OVERVIEW.md` | Framework docs | Yes (framework mode) |
| `docs/SKILL_VERSION_MATRIX.md` | Framework docs | Yes (framework mode) |
| `series_registry.json` | Project root | Yes (project mode) |
| Project code and doc directories | Project filesystem | Yes (project mode) |

---

## Outputs

| Output | Location | Description |
|--------|----------|-------------|
| Console report | stdout | Per-check summary with PASS/FAIL/WARN |
| `FRAMEWORK_AUDIT.json` | Working directory (optional) | Machine-readable report (`--json` flag) |
| Auto-fixes | In-place edits | Only for D03 (part-of drift) and D12 (stale version strings) when `--fix` passed |

---

## Commands

| Command | Description |
|---------|-------------|
| `/anu-doctor` | Run framework checker, summarize results |
| `/anu-doctor --fix` | Run checker; auto-fix D03 and D12; re-run |
| `/anu-doctor --json` | Machine-readable JSON report |
| `/anu-doctor project --project <root>` | Run project checker on a data project |
| `/anu-doctor project --project <root> --json` | Project checker with JSON output (stdout, every item) |
| `/anu-doctor project --project <root> --full` | Project checker, console, every item (no truncation) |

### CLI

```bash
python check_framework.py            # run all D##-checks, report, exit non-zero on FAIL — READ-ONLY (v2.13)
python check_framework.py --json     # also write FRAMEWORK_AUDIT.json beside the checker
python check_framework.py --write-estate   # also write D20_ESTATE_REPORT.csv (v2.13; opt-in)
python check_framework.py --no-write       # force read-only (overrides --write-estate / --json / --fix)
python check_framework.py --fix      # auto-fix mechanically-fixable checks, re-run

python check_project.py --project <project_root>    # run all P##-checks (read-only since v2.8)
python check_project.py --project <root> --json     # one JSON document on stdout: every check, every item; writes nothing (v2.13)
python check_project.py --project <root> --full     # console: every item of every check (default prints 5 per check) (v2.13)
python check_project.py --project <root> --export-root <dir>   # P50/P51 score <dir> (relative to the project or absolute); default = module-named sub-export, else newest; the scored path is printed either way (v2.13)
python check_project.py --project <root> --write-matrix   # opt in to writing SERIES_CORRESPONDENCE_MATRIX.json (v2.8)
python check_project.py --project <root> --stamp          # write the anu_doctor_certification block (v2.8; see P48)
python check_framework.py --d20-strict               # evaluate legacy (schema 1.0) packages with full 1.1 severities (v2.8)
# exit codes: 0 clean · 1 FAIL present (or WARN with --strict) · 2 no registry · 3 UNSUPPORTED-LAYOUT
# --json exit codes are identical; the JSON carries "exit_code", "summary", "checks[*].items" (untruncated),
# and on exit 2/3 an "error" string instead of "checks".
```

---

## Framework Mode Checks (D##)

The skill ships an executable checker at `check_framework.py` (alongside this SKILL.md). It runs the following checks against `skills/` and `docs/`:

| # | Check | Severity |
|---|---|---|
| D01 | Every `anu-*/SKILL.md` has a parseable YAML frontmatter with `name`, `version`, `part-of` | FAIL |
| D02 | The `name:` field matches the skill's directory name | FAIL |
| D03 | Every `part-of:` equals the current framework version (read from `ANU_FRAMEWORK_OVERVIEW.md`) | FAIL |
| D04 | Every skill's frontmatter `version:` matches its row in `SKILL_VERSION_MATRIX.md` | FAIL |
| D05 | Every skill's frontmatter `version:` matches its row in `ANU_FRAMEWORK_OVERVIEW.md`'s skill table | FAIL |
| D06 | `SKILL_VERSION_MATRIX.md` and `ANU_FRAMEWORK_OVERVIEW.md` agree on skill count and per-skill version | FAIL |
| D07 | Every `requires:` entry names a skill directory that exists and is not archived/removed | FAIL |
| D08 | No active skill body references an archived/removed skill by name without an "archived"/"superseded" qualifier | WARN |
| D09 | Every canonical doc cross-referenced from a SKILL.md exists on disk | FAIL |
| D10 | Generator-script claims resolve: hard-claims FAIL if missing; command-style WARN if absent; project-provided mentions not flagged | FAIL / WARN |
| D11 | The `anu-pipeline` stage map names only skills that exist | FAIL |
| D12 | No stale framework-version string (`Anu Framework v1.x` … `v11.x`, `v12.0`–`v12.2`; v12.2 added at v12.4) appears outside a Version History / changelog block | WARN |
| D13 | The body headline `# Anu <Name> ... vN.N` matches the frontmatter `version:` | FAIL |
| D14 | Every `SKILL.md` ships an evolution-log section (`## Version History`, `## Changelog`, or `## Skill Evolution Log`) | WARN |
| D15 | The `requires:`-graph across all skills is acyclic | FAIL |
| D16 | Every active `SKILL.md` has all 11 v12.0-template sections (Stage Position, Inputs, Outputs, Commands, Acceptance Gates, Documentation Cascade Writes, Integration with Anu Framework, Anti-Patterns, Data Repository Integration, Version History, Canonical References) | FAIL |
| D17 | `docs/schemas/skill_graph.json` exists, parses as JSON, and covers every active skill | FAIL |
| D18 | `docs/schemas/anu_build_manifest.schema.json` exists and parses as JSON | FAIL |
| D19 | Each active skill's `Stage Position` tag agrees with anu-build's canonical stage table | WARN |
| D20 | **Replication-package contract & parity** (`docs/ANU_PACKAGE_SCHEMA.md` §7, v2.8): for every `anu/series_registry.json` under `<site-estate>/*/` and `<project-estate>/*/`: (a) parses, `schema_version` ∈ {1.0, 1.1}, array `series` with unique ids; (b) `series_count` and the README count sentence == `len(series)`; (c) package ids ⊆ source `publish:true ∪ data_unavailable` and source `publish:true` ⊆ package ids; (d) the named generator exists and `--check` re-runs identical (scratch copy; the framework label `anu-publish/generate_package_registry.py` is re-run read-only against `source_registry`); (e) per-series `units`, `coverage`, `quality.status`, `construction.scripts` valid; (f) `rights` present, `redistribution != "no"`, `source.license` non-null. Schema-1.1 packages FAIL as specified; legacy 1.0 packages are fully evaluated into `D20_ESTATE_REPORT.csv` but contribute one aggregated WARN (+FAIL only on a D20.a hard failure); `--d20-strict` applies full severities; `d20_acknowledgements.json` (dated, gate-named) downgrades a user-gated package to a named WARN. | FAIL / WARN |
| D22 | **Wrapper integrity** (v2.8; v12.4 adds `anu_build.py`): `tools/check_project.py`, `check_framework.py` and `anu_build.py` each contain a `SKILL_IMPL` assignment resolving to an existing file in the skills folder (`anu-doctor/…`, `anu-build/build.py`) and define no `check_` function of their own — the skill folder is the canonical implementation; the `anu/` files are CLI wrappers. v12.4: a wrapper also opens no file in append mode (the STEP_LOG single writer is `anu-build/lib/cascade.py::append_step_log`) and carries no absolute drive-letter path literal. | FAIL |
| D23 | **Release-version agreement**: the README headline `**Version X.Y[.Z]**`, when present, equals the root `VERSION` file. In the plugin layout `.claude-plugin/plugin.json` must carry the same suite release (the framework line lives in the `metadata.framework_version` of each skill); in a classic layout the X.Y of `VERSION` must equal the framework line and a README headline is required. A tree with no root `VERSION` passes | FAIL |

(D21 is the project-mode robustness gate — registry-shape validation, `UNSUPPORTED-LAYOUT` exit 3, read-only default — implemented in `check_project.py`; it is listed under project mode below.)

Each run prints a per-check summary and exits non-zero if any FAIL-severity check fails. (Deprecated redirect stubs are skipped by D04/D05/D13/D16/D19.)

---

## Project Mode Checks (P##)

P##-checks verify that an individual data project is internally consistent:

| # | Check | Severity |
|---|---|---|
| P01 | Every `series_registry.json` entry has a corresponding `S###_DPR.md` | FAIL |
| P02 | Every series has an L01 loader, P02 processor, AND V03 validator (the LPV triad). `shared_*_loader.py` files are exempt from triad matching. | FAIL |
| P03 | Research JSON subseries declarations match the registry's subseries list | FAIL |
| P04 | Chopped CSV Row 2 column IDs match the registry's subseries declarations. **Pipeline-stage-aware**: `-EXT`/`-COMBINED` subseries are exempt (WARN not FAIL) when extension stage (Stage 4) is incomplete per `PIPELINE_STATE.json`. | FAIL |
| P05 | No stale references to renamed/removed series in code or docs | WARN |
| P06 | `status:` field values come from the standardized enum (includes `study_complete`, `extension_methodology_documented`, `retired[:reason]` v2.7) | FAIL |
| P07 | Every series has a validation artifact `data/intermediate/validation/<sid>.json` (skipped when that directory is absent); v12.4: a `data_unavailable*` / `retired*` series with `publish: false` is exempt — a published one still needs its artifact | WARN |
| P08 | Provenance chain is intact in `PROVENANCE_INDEX.json` (each series has a DPR and a processor or loader); v12.4: the same `data_unavailable*` / `retired*` + `publish: false` exemption as P07 | WARN |
| P09 | No synthetic-data heuristics in code (`np.random`, "estimated trend", "linear interpolation placeholder") | FAIL |
| P10 | Documented divergences are also logged in `DIVERGENCE_REGISTER.json` | WARN |
| P12 | Every series ID matches the registry's declared `prefix_scheme` (supports nested-dict prefix declarations) | FAIL |
| P13 | Declared `status` is consistent with artifacts that should exist (e.g. `status: loaded` => L01 exists; `study_complete` => EPR exists) | FAIL |
| P14 | In rebuild projects (`MIGRATION/crosswalk.csv` present): every crosswalk row with `status: confirmed` has been acted on | WARN |
| P15 | `Build/ANU_BUILD_MANIFEST.json` exists and has valid schema | WARN/FAIL |
| P16 | `SUBSERIES_PLAN.json` topo-sort is acyclic and covers every subseries | FAIL |
| P17 | `ANU_LEDGER.json` and `PIPELINE_STATE.json` schema versions match framework | WARN |
| P18 | Every entry in `STEP_LOG.jsonl` parses as valid JSON | FAIL |
| P19 | Every non-stub L01 has `loader=true` in the ledger | WARN |
| P20 | `BUILD_NARRATIVE.md` last timestamp approximates `STEP_LOG.jsonl` last timestamp | WARN |
| P21 | Every series entry has minimum required fields: `name`, `chapter` (>= 0), `status`, `units`, `content_type`, `subseries` | FAIL |
| P22 | Subseries IDs follow the **v12.4 grammar** (v2.13): `<parent id>` followed by one or more hyphen tokens `-[A-Za-z0-9][A-Za-z0-9_]*` — the suffix carries no semantics (`-A-CUR`, `-B-RECON`, `-RECON-EXT-MARX`, `-pi-prime-RECON`, `-VAR-FROZEN77`, `-PRINTED-A`, `-SIC`, `-GROSS-A` are all well-formed); an id outside it (e.g. containing `/`) or not prefixed by its parent ⇒ WARN; an optional `role_class` outside {book, book_printed, current, extension, extension_proxy, combined, recon, legacy, variant, modelled, derived, component, overlay, theoretical} ⇒ WARN (free-text `role` unchecked); `extension.output_subseries`/`combined_subseries` must name an existing subseries; name/period/units present. The v2.12 "`-B` beside `-EXT`" conflict is retired. | WARN |
| P23 | Series-to-downstream artifact correspondence matrix: DPR, EPR (if applicable), L01, P02, V03, chopped CSV. Writes `SERIES_CORRESPONDENCE_MATRIX.json` only with `--write-matrix` | WARN |
| P24 | `ANU_LEDGER.generated_at` is fresh relative to the newest `STEP_LOG.jsonl` timestamp, `registry.last_updated`, `PIPELINE_STATE.last_updated`, **and the newest chopped-CSV mtime**. Reads the real `generated_at` key (legacy `generated`/`last_updated` fallbacks); an unparseable/absent timestamp is itself a FAIL | **FAIL** |
| P25 | `ANU_LEDGER` series-inventory size matches the registry series count (no exemplar-only ledgers) | FAIL |
| P26 | Every `PIPELINE_STATE` stage marked complete is backed by `STEP_LOG` entries for that stage (honours per-stage `verification_method: filesystem_inventory`) | FAIL |
| P27 | `framework_audit.anu_doctor_status` is not `not_run` when any stage beyond Stage 0 is complete | FAIL |
| P28 | Decision documents follow `NNNN_*.md` numbering and carry an approval timestamp; no retroactive approvals | WARN |
| P29 | Registry `year_range` matches the chopped CSV min/max year per series, both directions (equality, or containment under `extension_year_range`); since v2.13 only rows that ship a finite value count as years (a year row with blank cells is not data) | WARN |
| P30 | Registry top-level `by_status` / `by_content_type` rollups match per-series data | WARN |
| P31 | Each DPR markdown `Status:` line matches the registry `series[sid].status` | WARN |
| P32 | V03 hardcoded reference values match registry `validation.reference_values` | FAIL |
| P32b | `reference_values` key-space matches the series axis: `time_series`/`derived` MUST be 4-digit-year keyed (else FAIL); `theoretical`/`cross_sectional` point-index keys WARN unless acknowledged (`year_column_is_index` / `validation.derived_statistics` / `reference_key_type:index`) | FAIL/WARN |
| P33 | `Inputs/` contains no nested `.git` directories | WARN |
| P34 | Every top-level figure is referenced by at least one series | WARN |
| P35 | `PROJECT_INDEX.md` exists at the project root | WARN |
| P36 | Extension binary invariant: extension state is detected from registry fields, requiring a complete extension block; source-study external-study exemption applies | FAIL |
| P37 | Every `Inputs/data-repository/[SOURCE]/` checkout has a valid `PROVENANCE.md` (schema + files present) | FAIL |
| P38 | Every `Inputs/data-repository/` checkout's file SHA-256s match `PROVENANCE.md` (strict re-hash) | FAIL |
| P39 | No code hardcodes `<data-repository>/` paths (reads go through `Inputs/data-repository/`) | WARN |
| P40 | **Round-trip census** over ALL `publish: true` series (redesigned in v2.5): flags any series whose `V03_<sid>` benchmarks a data file its `L01_<sid>` also reads (a loader-shared / self-referential validator), **exempting** series that carry an independent anchor — registry `validation.independent_anchors`/`plausibility_rules`/`anchors` OR an inline `ANCHORS=`/`TRUTH=` block in the V03 file — OR an honest no-printed-anchor census (`validation.independent_anchor_census.status == "no_printed_anchor_available"`, v2.6): a printed figure with no per-year value structurally cannot have an independent printed anchor, so its loader-shared round-trip is RESOLVED-HONEST. Residual WARN = series lacking BOTH an anchor and a census entry. v12.4: `validation.anchor_class` (anu-adequacy L5 classes `printed_independent`, `author_workbook`, `tautological`, `none_registered`) — `tautological` cancels the registry/inline anchor exemption (pipeline-produced reference values are not independent), `none_registered` counts as the honest census. Nudges the independent-anchor pattern; see `docs/ANU_VALIDATION_ANCHORS_PATTERN.md`. | WARN |
| P41 | Registry status is **earned**: cross-checks each series' registry `status` against its `VALIDATION_REPORT.json` verdict — a `book_period_validated` status while the verdict is `PASS_DATA_UNAVAILABLE`/book-period-empty (or the reverse) is a FAIL. Honours the interim `validation_class` field. | FAIL |
| P42 | `predecessor_ids` ↔ `MIGRATION/*_crosswalk.csv` **bijection**: every `predecessor_ids.cd_id`/`cd2_id` must positively map (AS/ES→XS resolved) to its own series in a crosswalk; every crosswalk `source_id` must exist in the registry. Catches the S707/S711 `cd_id` swap that forward-only P14 missed. | FAIL |
| P43 | `VALIDATION_REPORT.json` is not older than any chopped CSV it grades (WARN); older than 30 days while newer chopped output exists ⇒ FAIL. Since v2.13 a chopped `<sid>.csv` newer than the whole-module report is fresh when **per-series validation evidence** (a scoped V03 rerun) is at least as new: JSON under `data/intermediate/validation/`, `validation/`, `validation_reports/`, `verification/v03/`, or `VALIDATION_REPORT_<scope>.json`, naming the series by file stem (`<sid>`, `V03_<sid>`, `<sid>_V03`, `<sid>_validation`) or by `series_id` / `series_ids` / a `series` map; timestamp = `generated_at`/`validated_at`/`run_at`/`timestamp`/`ts_utc`/`completed_at`, else mtime; a record whose own verdict is FAIL is not evidence. | WARN/FAIL |
| D21 | **Doctor robustness** (v2.8): registry shape is validated before any check — object `series` (canonical) or an array keyed `series_id`/`id`/`sid`/`name` (normalised to a dict view, reported as `_series_layout: list`); anything else prints `UNSUPPORTED-LAYOUT: <reason>` and exits **3**, never a traceback. `SERIES_CORRESPONDENCE_MATRIX.json` is written only with `--write-matrix`; the certification block `{doctor_version, checks, failures, warnings, at}` is written only with `--stamp` (into `PIPELINE_STATE.json["anu_doctor_certification"]`, else `ANU_DOCTOR_CERTIFICATION.json`). The doctor is read-only by default. | exit 3 |
| P06b | **Status taxonomy, every dialect** (v2.10): `status` must be a row of the anu-ingestion v5.4 taxonomy table (`CANONICAL_STATUS_V54`); absent on a `publish:true`/publish-absent series ⇒ FAIL (WARN on `publish:false`); a form P06's regex still accepts but the table does not list (the `validated:<scope>` colon forms) ⇒ WARN naming the canonical replacement; prohibited synthetic/estimated forms ⇒ FAIL. P06 unchanged. | FAIL / WARN |
| P09b | **Data authenticity** (v2.10): (a) a producer that imports `random`/`numpy.random` or calls `default_rng` while the series' `source` names an external agency ⇒ FAIL unless `synthetic_illustration: true` AND `publish: false`; (b) ≥10 shipped observations all identical or all zero ⇒ WARN; (c) magnitude, **per arm since v2.13**: each arm's own finite max vs the arm's own reference (`validation.reference_values_by_subseries[arm]`, `subseries[arm].source_table_max`), falling back to the entry-level `validation.reference_values` / `source_table_max`; mixed-unit series are tested per unit group (the entry reference applies to the unit group of `validation.reference_subseries`, else of the entry `units`) instead of being skipped. > 100× a declared `source_table_max` ⇒ FAIL; > 100× reference *cells* ⇒ FAIL only when the arm's median is also > 100× (whole-arm mis-scale), else WARN (outliers / unrepresentative cells — register a `source_table_max`); an entry-level fallback that does not name the arm (no entry `source_table_max`, not the `reference_subseries`, not a book arm `<sid>-<letter>`) ⇒ WARN (reference scope). Files with no arm columns keep the whole-file test (multi-scale ones stay untested). P09 unchanged. | FAIL / WARN |
| P29b | **Coverage on every dialect** (v2.10): every declared window (`year_range`, `coverage{start,end}` / `{first_observation,last_real_observation}`, `observation_start/end`, `start_year/end_year`, `book_period`, `extension_period`, per-subseries `period`) vs the shipped file's actual min/max (chopped, declared `file_path`/`output_file`, or `Outputs/*_Web_v*/data/`); bounds outside the data by more than one declared period ⇒ FAIL; data not locatable ⇒ WARN `coverage unverifiable` (never PASS). Exempt: `data_unavailable*`, `retired*`, theoretical; `book_period` on `extension_only_validated`. **Bidirectional since v2.13**: shipped finite years outside every declared window (the union, incl. `year_range_extension` / `extension_year_range` / `validation.extension_year_range`) ⇒ FAIL (strict, no period tolerance); a per-subseries `period` is compared with that arm's OWN finite years (wide column or long-form `subseries_id` group) in both directions; "data" = years carrying a finite value in the series' own columns; the reverse direction runs only on the file the series SHIPS, never on a declared input cache; a `cross_sectional` series' year column is a label inside its study window, so only the reverse direction applies to it. | FAIL / WARN |
| P40b | **Anchor independence by expected-red** (v2.12): every `publish:true` series with a V03 needs a declared expected-red case — registry `validation.expected_red {perturbation: shuffle|negate|scale, factor?, target?, input_arg?, input_env?}`, a `tests/expected_red_<sid>.py`, or a `mutation_check.py` matrix covering the sid; absent ⇒ WARN (migration tier; NOTE-level under an honest `independent_anchor_census` or, v12.4, `validation.anchor_class: none_registered`; never NOTE-level for `anchor_class: tautological`; an `anchor_class` outside the four-value enum ⇒ WARN). A registry-declared case is executed on a perturbed scratch copy of the validator's input (seed 20260905, ≤60 s, network-free, ≤25 series/run); a validator that PASSES on perturbed input is vacuous ⇒ FAIL. Module-wide `V##_*validate*.py` scripts are censused when no per-series V03 exists. | FAIL / WARN |
| P44 | **Units vs source and magnitude** (v2.10): `units` non-empty and not `mixed_*` (FAIL); registry `units` vs the recorded source unit (`source_units`, `units_by_measure`, uniform subseries units, DPR `Units:` line) on normalised token sets ⇒ disagreement FAIL; magnitude guards on shipped values by unit class — `per_1000` [0,1000], `percent` [−100,1000], `ratio|share|fraction|decimal` [−10,10], `index` ≤1e5, `billions_` ≤1e6, `millions_` ≤1e9, `basis_points` [−10000,10000] ⇒ FAIL; prose unit strings (>6 tokens) ⇒ WARN only. | FAIL / WARN |
| P45 | **Path literals resolve** (v2.9): string constants in `.py` matching `^[A-Za-z]:[\\/]` or containing a configured workspace-root segment; a segment naming an archived/renamed root (configured per installation) ⇒ FAIL anywhere; on data/validator paths (`code, L_load, P_process, V_validate, lib, pipeline, scripts, src`, or `^(L|P|V|M)\d{2}` files) an absolute or workspace-rooted literal that does not exist ⇒ WARN (exempt: `os.environ`/`getenv` in the statement, `*_URL`/`*_DOC*` targets, docstrings, URLs). | FAIL / WARN |
| P46 | **No silent exceptions** (v2.9): an `except` handler whose body is only `pass` / `continue` / bare-or-`None` `return` / `print` / `logging|logger|warnings` calls ⇒ FAIL on data/validator paths or for any bare `except:`, WARN elsewhere. | FAIL / WARN |
| P47 | **UTF-8 writers** (v2.9): `json.dump(s)` without `ensure_ascii=False`; `open(…, "w"/"a")` without `encoding=`; `write_text` without `encoding=` ⇒ FAIL when the target names `series_registry` / `MANIFEST` / `data_dictionary` / `LEDGER` / `PIPELINE_STATE` / `DIVERGENCE_REGISTER` / `SUBSERIES_METADATA`, else WARN. | FAIL / WARN |
| P48 | **Index claims** (v2.11): `README.md`, `PROJECT_INDEX.md`, `Technical/PROJECT_INDEX.md`, `(Technical/)Handoffs/CURRENT_STATUS.md` parsed for `N series`, `N/N certified|validated|passing`, `0 FAIL` / `N FAIL`, `N published` and compared exactly to the registry (total or `publish:true`) and to the `--stamp` certification block; mismatch ⇒ FAIL; a `REVIEW-CORRECTION`-annotated line ⇒ WARN "annotated, pending rewrite"; a certification claim without doctor version + ISO date ⇒ WARN; history/changelog sections and fenced code skipped; a project-level doc measured against a nested module registry ⇒ WARN. See `RECERTIFICATION.md`. | FAIL / WARN |
| P49 | **No secrets** (v2.9): every text file under the project (excluding `Inputs`, `_snapshots`, `.git`, `data`, virtualenvs, >2 MB) scanned for provider key patterns (FRED/BLS 32-hex after `fred`/`bls`/`api_key`, BEA UUID, Census 40-hex anchored on `census|api_key`, JWT, `sk-`, `ghp_`, `cfut_`, generic `key|secret|token|password = <16+ chars>` minus placeholders and identifiers); any hit ⇒ FAIL reporting `path:line` and the value's FIRST 4 characters only. | FAIL |
| P50 | **Rights carried** (v2.11, export-aware): for the newest `Outputs/*_Web_v*` export, every exported series whose source/citation carries rights text (`licen[cs]e|rights|redistribut|personal communication|not cleared|USER GATE|licensing_gate|crown|non-commercial|CC-BY|restricted`) must have a non-empty per-series `rights` value in BOTH the manifest record and `data_dictionary.csv` ⇒ else FAIL; `redistribution: no` / `not cleared` / `USER GATE` still exported ⇒ FAIL "withhold"; rights text + `publish:true` + no registry-level rights field ⇒ WARN. No export ⇒ WARN `no web export found`. Mirrors anu-publish P16. Since v2.13 `--export-root <dir>` selects the export scored (a `<dir>/<module>/` sub-export is used when present; a missing dir ⇒ WARN), and the detail always prints the scored path and how it was selected. | FAIL / WARN |
| P51 | **Export parity** (v2.11, export-aware): (a) exported series id set == registry `publish:true` set, both directions reported; (b) every `counts.*` integer in `WEB_MANIFEST.json` / `MANIFEST.json` / the shipped registry copy recomputed from the shipped files (unverifiable keys skipped, never guessed); (c) the shipped registry copy carries no `publish:false` entry that is not a `data_unavailable` tombstone; (d) (v12.4) a `publish:false` **subseries** of a `publish:true` series is never shipped — not as a CSV/parquet column (header row 1 or 2), a `data_dictionary.csv` row, or a key in the shipped registry copy (the same clause as anu-publish P17(d), so project mode and the publish gate agree). Newest export by version; a module-named sub-export wins; a project-level export over a nested module registry is scored in module-subset scope. Since v2.13 `--export-root <dir>` overrides the selection (so a staging tree is never scored by accident), and the scored path is printed. Mirrors anu-publish P17. | FAIL / WARN |
| P52 | **Purge-ledger id reuse** (v2.13): every `*PURGED_SERIES_LEDGER.csv` at the module, `Technical/` or project root (and their `audit/`, `docs/`) reserves its ids (`purged_id`/`series_id`/`id`; a `module` column scopes an id to that module). A purged id that is a LIVE registry series/subseries id (tombstones with `retired*`/`data_unavailable`/`purged` status are fine), a live `replicator/**` artifact named with it, or a live id in a bundled registry under `replicator/` ⇒ FAIL. No ledger ⇒ PASS. | FAIL |
| P53 | **V03 PASS must have exercised its arms and anchors; waivers must be bounded** (v2.13): in `VALIDATION_REPORT.json`, a PASS record with `n_missing > 0` or a MISSING/SKIP/NOT_RUN/NO_DATA check; PASS with no anchor exercised; an anchor sub-block (naming a `subseries` or carrying `n_pass`) with zero checks; an arm-aware record that never mentions an arm the registry anchors (`reference_values_by_subseries`, `anchor_map`) ⇒ FAIL. Any `waivers` / `waived_years` / `known_divergence_years` / `exempt_years` (report record or registry `validation`) with no bound / max_abs / max_rel / max_change / tolerance / limit / expires beside it (or in each waiver entry) ⇒ FAIL. | FAIL |
| P54 | **Conflicting duplicate keys** (v2.13): in `chopped/`, `data/final-data/(chopped/)`, `data/chopped/`, two rows with the same key and different finite values ⇒ FAIL. Long form key = raw time cell + every non-value, non-attribute column (series/arm/panel dimensions such as month, country, industry, vintage; units/source_id/note/label/status are attributes); wide form key = (column, raw time cell, non-numeric or dimension-named columns). Identical duplicates are counted, not failed. | FAIL |
| P55 | **Bundled-copy parity** (v2.13): every `**/inputs_bundled/series_registry.json` and `…/VALIDATION_REPORT.json` (depth ≤ 4) must equal the live module file byte-for-byte; otherwise WARN naming differing / missing / extra ids; a bundled report with no live counterpart ⇒ WARN. | WARN |
| P56 | **DIVERGENCE_REGISTER schema + registered-deviation prose** (v2.13): each register entry needs a unique id (`id`/`divergence_id`/`div_id`) and a status (`normalized_status`, else `status`, else `resolution_status`) in {open, active, registered, accepted, resolved, closed, superseded, retired, pending, rejected, withdrawn, wontfix} ⇒ else WARN. In module `.py` files, "registered deviation/divergence" prose citing a `DIV-…`/`ADR-###` id (within 3 lines) that is not in the register (as an id, id prefix, or recorded alias) ⇒ WARN; such prose in a file that cites no register id at all ⇒ WARN. | WARN |
| P57 | **Tolerance ceiling** (v2.13): a declared relative tolerance (`validation.tolerance_rel`/`rel_tol`/numeric `tolerance`/`tolerances.rel`) > 0.10 without `tolerance_justification` ⇒ WARN; a VALIDATION_REPORT record that applied a looser `rel_tol` than declared ⇒ WARN; a `V03*<sid>*.py` literal relative tolerance (`rel_tol = …`, `rtol=…`) looser than the series' declared one ⇒ WARN (the class-table laundering pattern). | WARN |
| P58 | **Gate report of record vs live JSON** (v2.13): a `*_REPORT.md` in the module (and, for a nested module, project-level shared reports ≤ 2 levels up) quoting both a PASS and a FAIL count must match a headline (PASS, FAIL) tally of the JSON it summarizes (same-stem sibling, or a result-named sibling JSON it cites: report/result/tally/gate/summary/verdict/outcome). Fenced code, REVIEW-CORRECTION / superseded / expected-red lines, scoped claims (family/cohort/subset/scoped) and claims under half the size of every headline tally are skipped ⇒ else WARN. | WARN |
| P59 | **Research quote contract** (v2.13, Anu v12.4): every `research/*_research.json` and `Technical/research/*_research.json` entry is run through anu-research `scripts/validate_research_quotes.py` — RQ1 `quote` verbatim only (paraphrase/inference text in `quote`), RQ2 `verbatim_check: true` needs `verifier`, `locator` and ISO-8601 UTC `checked_utc`, RQ3 no quote sourced from an agent-written KB digest ⇒ FAIL; RQ4 `confidence: exact_quote` with an empty `quote` and unreadable research files ⇒ WARN; no research files ⇒ not applicable. | FAIL / WARN |

(There is no P11 — the number was skipped when project mode was first numbered. P32b is a shape-guard companion to P32; P06b / P09b / P29b / P40b are every-dialect or expected-red companions to P06 / P09 / P29 / P40, added in v2.10–v2.12. D21 is a project-mode gate numbered in the D series because it governs the doctor itself.)

Project mode replaces ad-hoc per-project verification scripts.

---

## When to Run

- After editing any `SKILL.md` frontmatter (version bump, requires change)
- After editing `ANU_FRAMEWORK_OVERVIEW.md` or `SKILL_VERSION_MATRIX.md`
- After adding, renaming, archiving, or removing a skill
- Before any framework release or handoff
- As the gate at the end of a framework-integration session
- After editing `series_registry.json`, code/ scripts, or research JSONs in a project

---

## Examples

### Framework mode — clean run

```
$ python check_framework.py
============================================================
  Anu Doctor - Framework Self-Audit
============================================================
  framework version: v12.4
  active skills:     21

  D01  20/20  [PASS]
  D02  20/20  [PASS]
  ...
  D15  1/1    [PASS]

  Summary: 0 failures, 0 warnings
============================================================
```

### Framework mode — drift detected

```
  D13  19/20  [FAIL]
        - anu-chopped: headline v1.4 != frontmatter v2.0
  D04   1/20  [FAIL]
        - anu-chopped: matrix v2.0 disagrees with frontmatter v1.4

  Summary: 2 failures, 0 warnings
```

### Project mode — DPR coverage gap

```
$ python check_project.py --project /path/to/project
  P01  62/64  [FAIL]
        - S063 has no DPR file
        - S064 has no DPR file
```

### JSON output for CI

```
$ python check_framework.py --json
{
  "framework_version": "v12.0",
  "active_skills": 19,
  "results": [
    {"check": "D01", "skill": "anu-research", "severity": "FAIL", "ok": true, "detail": "..."},
    ...
  ],
  "summary": {"fails": 0, "warns": 0}
}
```

---

## Acceptance Gates

| Gate | Condition |
|------|-----------|
| Framework clean | Zero FAIL-severity checks in D01–D23 (D20 legacy packages aggregate to one WARN; acknowledged packages are named WARNs) |
| Project clean | Zero FAIL-severity checks in P01–P59 (incl. P06b, P09b, P29b, P32b, P40b) and exit code 0 (not 3) |
| Certification | A `--stamp` block naming `doctor_version` and `at`; any public "certified / 0 FAIL" claim carries both (P48, `RECERTIFICATION.md`) |
| Auto-fix safe | Only D03 (part-of drift) and D12 (stale version strings) are auto-fixable |
| Release gate | Framework mode CLEAN required before any framework version bump |

---

## Documentation Cascade Writes

| File | When written |
|------|-------------|
| `FRAMEWORK_AUDIT.json` | After `--json` runs (optional) |
| `D20_ESTATE_REPORT.csv` | Framework runs with `--write-estate` only (v2.13; framework mode is read-only by default) — written beside the checker |
| Auto-fixed SKILL.md files | After `--fix` for D03/D12 only |
| `SERIES_CORRESPONDENCE_MATRIX.json` | Project mode, only with `--write-matrix` (v2.8) |
| `PIPELINE_STATE.json["anu_doctor_certification"]` / `ANU_DOCTOR_CERTIFICATION.json` | Project mode, only with `--stamp` (v2.8) |
| Console report | Every run (always) |

---

## Integration with Anu Framework

| Upstream Skill | Input Artifact | This Skill Uses It For |
|----------------|----------------|------------------------|
| **All 21 skill folders** | `SKILL.md` files | D01–D19 audit every skill's frontmatter and body |
| **Replication packages** | `anu/series_registry.json` under `PublicRepos/*/` and `<project-estate>/*/` | D20 contract & parity against `docs/ANU_PACKAGE_SCHEMA.md` |
| **Anu Publish** | `generate_package_registry.py`; web exports | D20.d re-runs the framework generator; P50/P51 mirror publish gates P16/P17 |
| **Anu Build** | Stage advance events | Auto-invoked after every stage for P##-checks |
| **Anu Ledger** | Sibling | Ledger inventories *project* artifacts; Doctor inventories *framework* consistency |

---

## Anti-Patterns

- **DO NOT** edit a `SKILL.md` without running anu-doctor before committing — drift accumulates silently
- **DO NOT** use `--fix` to clear all warnings without investigation — it only auto-fixes D03 and D12; other failures need human judgment
- **DO NOT** bump a skill's `version:` field without adding a Version History entry — D14 catches missing sections but not missing entries
- **DO NOT** rename a skill folder without updating `ANU_FRAMEWORK_OVERVIEW.md` and `SKILL_VERSION_MATRIX.md` — D02 and D06 catch it post-hoc
- **DO NOT** add a `requires:` entry without confirming the dependency isn't cyclic — D15 catches cycles but they're harder to back out
- **DO NOT** skip anu-doctor in CI on the assumption that local checks are enough

---

## Version History

- **v1.0** (May 2026) — Initial release. 12 checks (D01–D12) covering frontmatter validity, version consistency, `requires:` integrity, archived-skill references, canonical-doc existence, generator-script existence, stage-map coherence, stale-version-string detection.
- **v1.1** (May 2026) — Added project mode via `check_project.py`. Ten P##-checks (P01–P10) audit individual data projects for DPR coverage, L01/P02/V03 triad completeness, research-registry alignment, chopped subseries match, status-taxonomy enum compliance, synthetic-data detection, and divergence logging.
- **v1.2** (May 2026) — Added D13 (headline vs frontmatter version match), D14 (evolution-log section required), D15 (requires-graph acyclic). Added P12 (prefix-scheme conformance), P13 (status-vs-artifacts consistency), P14 (crosswalk completeness for rebuild projects).
- **v2.0** (May 2026) — Rewritten to v12.0 common template. Added stage position, cascade writes, acceptance gates, anti-patterns sections. Updated `part-of` to Anu Framework v12.0. `requires:` remains `none`.
- **v2.1** (May 2026) — P04 now pipeline-stage-aware (extension subseries exempt when Stage 4 incomplete). P02 excludes `shared_*_loader.py` from triad matching. P06/P13 support `study_complete` and `extension_methodology_documented` statuses. New P21 (minimum required fields), P22 (subseries suffix convention), P23 (series-to-downstream correspondence matrix). P23 writes `SERIES_CORRESPONDENCE_MATRIX.json`.
- **v2.2** (May 2026) — Six project-mode checks P24–P29 (ledger freshness, ledger inventory completeness, STEP_LOG/PIPELINE_STATE consistency, anu-doctor-mandatory-before-advance, decision-log numbering, year-range integrity) from the reference project A/reference project B parallel-build review.
- **v2.3** (May 2026) — Seven project-mode checks P30–P36 (rollup freshness, DPR↔registry status sync, V03↔registry reference values, no nested .git, orphan figures, PROJECT_INDEX presence, extension binary invariant) + three the data repository checks P37–P39, plus framework checks D16–D19 (v12.0 11-section template, skill-graph JSON, build-manifest schema, stage-tag agreement). P04 made format-aware; P02 triad requires compact naming.
- **v2.4** (July 2026) — One opt-in project-mode check P40 (independent validation-anchor coverage): when a project has adopted the anchor-lib pattern (`code/V03_validators/_v03_anchor_lib.py` present), WARN on any published extension-block series that carries no independent check of any kind; SKIPPED for non-adopting projects so it stays signal not noise. Upstreamed from the reference project B v1.5 campaign; see `docs/ANU_VALIDATION_ANCHORS_PATTERN.md`.
- **v2.6** (2026-07-10) — reference project B post-v1.6 A2 WARN closeout. **P28** decision-log filename pattern widened to accept TD.5 namespaced ids (`<PREFIX>-NNNN_slug.md`) + the `DECISION_NAMESPACE.md` convention file (DECISION_NAMESPACE rule 1: the 4-digit integer stays canonical for the gap check). **P40** gains two exemptions: an honest no-printed-anchor census (`validation.independent_anchor_census.status == "no_printed_anchor_available"`) and a `validation.anchors` re-measured-from-book block; on reference project B this drops P40 from 44 → 7 (the 7 residuals genuinely lack both an anchor and a census entry). No new checks; framework stays v12.2. Self-tests extended (test_P28 + P40 census/anchors cases; 10/10 groups).
- **v2.8–v2.12** (2026-09-05, Anu Framework v12.3, from an internal review's 15 unenforced defect classes). **v2.8** D21 registry-shape gate (list-form registries normalised; `UNSUPPORTED-LAYOUT` exit 3 — ten previously crashing modules now get verdicts), `--write-matrix` (P23 write opt-in), `--stamp` certification block, D22 wrapper integrity (`tools/*` confirmed as wrappers; the skill folder is canonical). **v2.9** P45 path literals, P46 silent exceptions, P47 UTF-8 writers, P49 no-secrets (first-4-chars-only). **v2.10** P06b status taxonomy on every dialect (`CANONICAL_STATUS_V54` transcribed from anu-ingestion; `validated:<scope>` colon forms are legacy), P29b coverage on every dialect, P44 units vs source + magnitude guards, P09b data authenticity (random producers under agency sources — the reference project C root case). **v2.11** P48 index claims + re-certification semantics (`RECERTIFICATION.md`), P50 rights carried, P51 export parity (mirrored in anu-publish as P16/P17). **v2.12** P40b anchor independence by expected-red (estate finding: 200 validators, none declares an expected-red case; Leontief V01 passes on wrong-year matrices). Framework mode: **D20** replication-package contract & parity (`docs/ANU_PACKAGE_SCHEMA.md`; `D20_ESTATE_REPORT.csv`; `--d20-strict`; `d20_acknowledgements.json`). Self-tests: `anu/tests/test_project_checks_v27.py`, `v28_static.py`, `v28_registry.py`, `v28_publish.py`, `v28_anchors.py`, `test_framework_d20.py` — 159 tests, one expected-red per check. Golden regression (four estate projects): every pre-existing check id unchanged; every new FAIL mapped to a review finding.
- **v2.13** (2026-09-23, Anu Framework v12.4). **scope repairs**: P09b magnitude per arm (`reference_values_by_subseries`, subseries `source_table_max`, per-unit-group testing, median rule), P22 rewritten to the v12.4 subseries-id grammar + `role_class` enum (the "-B beside -EXT" rule retired), P29/P29b bidirectional over finite years (cross-sectional forward direction skipped), P43 accepts scoped per-series validation evidence, P50/P51 `--export-root`; `--json` (stdout, every item, writes nothing) and `--full`; framework mode read-only by default (`--write-estate`, `--no-write`). **new checks**: **P52** purge-ledger id reuse (FAIL), **P53** V03 PASS without its arm/anchor + unbounded waivers (FAIL), **P54** conflicting duplicate keys (FAIL), **P55** bundled-copy parity (WARN), **P56** DIVERGENCE_REGISTER schema + unregistered deviation prose (WARN), **P57** tolerance ceiling / code looser than registry (WARN), **P58** gate report of record vs live JSON (WARN). **Further changes**: **P59** research quote contract (RQ1–RQ3 FAIL, RQ4 WARN), P40/P40b `anchor_class` (`printed_independent`, `author_workbook`, `tautological`, `none_registered`), **P51(d)** publish:false subseries never shipped, **P07/P08 exemption** for `data_unavailable*`/`retired*` series with `publish: false` (a published tombstone still fires), **D22** extended to `anu/anu_build.py` with no-append and no-absolute-path invariants, wrapper `anu/check_project.py` forwards every flag and writes only under `--json-out`, D12 stale-version regex widened to v12.2, `DOCTOR_VERSION = "2.13"`. Tests: `anu/tests/test_doctor_v12_4_scope.py`, `test_doctor_v12_4_new.py`, `test_af7_change_requests.py`. Golden recertification against the frozen 2.12 copy: `RECERTIFICATION_V12_4.md`, `NEW_FAIL_MAPPING_V12_4.csv`.
- **v2.7** (2026-08-15) — `retired[:reason]` terminal status accepted (`VALID_STATUS_RE`) and inherits every `data_unavailable*` exemption (anu-ingestion 5.3→5.4).
- **v2.5** (2026-07-10) — reference project B v1.6 remediation of the P1 checker defects. **P24 repaired + WARN→FAIL**: reads the real `generated_at` ledger key, scans null-ts STEP_LOG entries for the newest timestamp, adds `registry.last_updated` + newest-chopped-mtime comparisons — a stale ledger now FAILs instead of silently passing. **New P32b**: `reference_values` key-space shape guard (year-keyed for time-series/derived; acknowledged point-index for theoretical/cross_sectional). **P40 redesigned** from a metadata predicate to a round-trip census over all `publish:true` series, with inline-`ANCHORS=` exemption (kills the XS false positives). **New P41** (status↔validator-verdict consistency), **P42** (predecessor↔crosswalk bijection — catches the S707/S711 swap), **P43** (VALIDATION_REPORT freshness). Self-tests: `tools/tests/test_project_checks_v25.py`. Adoption run on reference project B Technical fired P24/P41/P42 FAIL + P32b/P40/P43 WARN as designed.

---

## Data Repository Integration

`check_project.py` adds a the data repository compliance check:

1. **Enumerate** every `Inputs/data-repository/[SOURCE]/` checkout in the project.
2. **For each checkout, verify**:
   - PROVENANCE.md exists
   - PROVENANCE.md has the required YAML frontmatter fields (see `<data-repository>/`)
   - `canonical_path` resolves to an existing folder
   - Each file's recorded sha256 matches its current sha256
   - `expiry` is not in the past
3. **Cross-check the project**:
   - Grep project scripts for hardcoded `<data-repository>/` paths (anti-pattern — should read from `Inputs/data-repository/`)
   - Detect projects bypassing the data repository via custom API clients (compare against `<data-repository>/` collector names)

Outputs a the data repository compliance subscore in the project health report. Failures block `anu-build` Stage 8 (distribution).

Canonical reference: `docs/DATA_REPOSITORY_INTEGRATION_SPECIFICATION.md`.

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.
- [`ANU_PACKAGE_SCHEMA.md`](../../docs/ANU_PACKAGE_SCHEMA.md) — the replication-package contract D20 enforces.

---

*Part of the Anu Framework v12.4 — Framework + Project Self-Audit*
