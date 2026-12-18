# Anu Framework — Skill Version Matrix

**Framework version:** v12.4
**Last verified:** 2026-09-23 (Anu v12.4 release). Filesystem census: 21 `anu-*` skill folders with `SKILL.md` — 19 active skills listed below and 2 deprecated redirect stubs. All 21 frontmatter records declare `part-of: Anu Framework v12.4`; all per-skill versions match this matrix and `ANU_FRAMEWORK_OVERVIEW.md`. `python skills/anu-doctor/check_framework.py` (read-only default) across D01–D22: 0 failures; 3 WARN (D20 — 13 legacy schema-1.0 replication packages aggregated, plus two sites acknowledged). `pytest tools/tests skills/tests`: 283 passed, 0 failed. Golden sweep vs a frozen anu-doctor 2.12: every new FAIL/WARN identity mapped.
**Previous verification (v12.3):** 2026-09-05. All 21 frontmatter records declared `part-of: Anu Framework v12.3`; all per-skill versions match this matrix and `ANU_FRAMEWORK_OVERVIEW.md`. `python skills/anu-doctor/check_framework.py` across D01–D22: 0 failures; 2 WARN (D20 — 13 legacy schema-1.0 replication packages aggregated, plus one site acknowledged).
**Verification history:** 2026-09-23 (Anu v12.4: anu-doctor 2.12→2.13 [P52–P59 scope repairs, `--json`/`--full`, framework read-only default, D22 over 3 wrappers], anu-extension 4.3→4.4, anu-ingestion 5.5→5.6, anu-chopped 3.0→3.1 [multi-arm grammar, seams, adoption doctrine], anu-build 1.3→1.4 [rebuild-family mode C1–C21], anu-replicator 4.2→4.3, anu-publish 2.3→2.4 [P01–P20], anu-archive 2.0→2.1 [replay receipt, A14/A15], anu-docs 3.0→3.1, anu-review 5.1→5.2, anu-research 3.0→3.1, anu-adequacy 2.0→2.1 [report/quote/cold-read layer], anu-scaffold 2.1→2.2 [V03 scoped evidence], anu-drive 2.0→2.1 [docstring only]; unchanged: anu-architecture, anu-extenbook, anu-ledger, anu-variant, anu-visualize and the two stubs). Prior: 2026-09-05 (Anu v12.3, from an internal review: anu-doctor 2.7→2.12 [D20 package contract, D21 shape gate/read-only default/`--stamp`, D22 wrapper integrity; P06b, P09b, P29b, P40b, P44–P51 — twelve project checks each with an expected-red test; 159 tests], anu-publish 2.2→2.3 [P16 rights carried, P17 export parity, `generate_package_registry.py`], anu-ingestion 5.4→5.5 [object `series` canonical, taxonomy enforcement text]; new `ANU_PACKAGE_SCHEMA.md`; `SERIES_REGISTRY_SCHEMA.md` reconciled [D/XS canonical, 2.3.0, `expected_red`]; golden regression on four estate projects — every pre-existing check id unchanged, every new FAIL mapped to a review finding). Prior: 2026-08-15. Prior: 2026-07-10 (reference project B post-v1.6 A2 WARN closeout — anu-doctor 2.5→2.6: P28 namespaced-decision-id pattern, P40 census + `anchors`-key exemptions [follow-up]; no new checks, framework stays v12.2; verified by `anu-doctor/check_framework.py` — 0 failures / 0 warnings across D01–D19, 21 skill folders [19 active + 2 deprecated redirect stubs]). Prior: 2026-07-10 (reference project B post-v1.6 C3 doctrine propagation — anu-replicator 4.1→4.2 ships `mutation_check.py` as a framework skill script [generalized from reference project B's reference harness; smoke-tested S201/S1603 → 3/3 CAUGHT]; ANU_VALIDATION_ANCHORS_PATTERN 1.0→1.1 [v1.6 proof points §§7–9]). Prior: 2026-07-10 (reference project B v1.6 remediation — anu-doctor 2.4→2.5: P24 repair+FAIL, new P32b/P41/P42/P43, P40 round-trip redesign). Prior: 2026-07-02 (reference project B v1.5 framework-propagation — anu-extension 4.0→4.1 + anu-replicator 4.0→4.1 [independent-anchor / splice-continuity / vintage-pinning pattern] + anu-doctor 2.3→2.4 [project check P40]). Prior: 2026-05-24 (v12.1 spec bump — Decisions 0007 + 0008; anu-doctor wrappers at `tools/`; `extension_year_range` + `derived_no_l01` conventions; stock-form primary).
**Purpose:** the single at-a-glance source of truth for which version of each skill is current. Every `SKILL.md` frontmatter `version:` field is authoritative; this table mirrors them. `ANU_FRAMEWORK_OVERVIEW.md` should agree with this matrix. `anu-doctor` enforces that agreement automatically (checks D04, D05, D06).

**Current-state semantics:** the framework version is **v12.4**. “Active skills” means the 19 callable, non-deprecated skills in the first table. The two deprecated redirect stubs remain as folders only for compatibility and are not active skills. Therefore the complete on-disk census is **19 active + 2 deprecated redirect stubs = 21 skill folders**. Older v12.0 and v12.1 references below are release-history records, not current-version claims. The doctor’s legacy console label `active skills: 21` means “skill folders checked,” including both stubs.

## The 19 active skills

| # | Skill | Version | Stage | `requires:` | Notes |
|---|---|---|---|---|---|
| 1 | anu-research | 3.1 | 1 — RESEARCH | none | Mine KB for quotes, references, methodology per series; verbatim-only `quote` contract (RQ1–RQ4, `validate_research_quotes.py`; doctor P59), name-keyed workbook anchors (`workbook_anchor.py`) |
| 2 | anu-adequacy | 2.1 | 2 — ADEQUACY (gate) | anu-research | Post-research readiness gate (score >= 80 to advance); L5 scores independent anchors only (`anchor_class`), two-reader anchor reconciliation |
| 3 | anu-ingestion | 5.6 | 3 — INGESTION | anu-research | Registry, DPRs, FPRs, decompositions, status taxonomy (theoretical_validated / extension_only_validated / retired[:reason]; enforced vocabulary for P06b), validation_class; object `series` canonical (array dialect tolerated on read); multi-arm id grammar + `role`/`role_class`, `seams`, purge ledger / `retracted_subseries` |
| 4 | anu-extension | 4.4 | 4 — EXTENSION | anu-ingestion, anu-research | EPRs, divergence register (always-present; seeded `id`/`status`), field-based binary invariant, external-study `performed_by`, API integrations, vintage pinning, author-extent research + extension readiness (5.7/5.8); multi-arm rebuilds + adoption doctrine, ratio doctrine = extend components, `scripts/census_arms.py` |
| 5 | anu-scaffold | 2.2 | 5 — REPLICATION (sub) | anu-ingestion | Generate L01/P02/V03 stubs from registry entries; V03 templates write scoped evidence `validation/<sid>.json` and refuse an empty PASS |
| 6 | anu-replicator | 4.3 | 5 — REPLICATION | anu-ingestion, anu-research, anu-extension | L01/P02/V03 reproduction package + independent-anchor validation + mutation harness (`mutation_check.py`) + clean-room/portable replay (`cleanroom_replay.py`, `REPLAY_RECEIPT.json`), bundled-copy parity rule; patch 4.3.1 (2026-09-23): closure audit measures *produced* (before/after snapshot + `os.replace` targets), ignores `__pycache__/*.pyc` and never-existing probes; patch 4.3.2 (2026-09-24): any existing file read outside the room (not interpreter/stdlib/site-packages, not a declared `external_inputs` pin) is `UNDECLARED_OUTSIDE_ROOM` → FAIL |
| 7 | anu-chopped | 3.1 | 6a — OUTPUT | anu-replicator | Machine-readable CSV format; multi-arm column ids; conflicting duplicate keys FAIL (V14) |
| 8 | anu-extenbook | 4.0 | 6b — OUTPUT | anu-ingestion, anu-research | Human-readable 4-sheet Excel workbooks |
| 9 | anu-visualize | 6.1 | 7 — VISUALIZATION | anu-chopped, anu-replicator | Interactive visualization (Plotly Dash / R Shiny) |
| 10 | anu-publish | 2.4 | 8a — DISTRIBUTION | anu-replicator, anu-chopped | GitHub replication channel + `web` export (gate P01–P20: P16 rights carried, P17 export parity incl. (d) subseries, P18 builder in tree, P19 redistributable grep, P20 replay receipt); roster-driven redistributable subset; `generate_package_registry.py` (schema-1.1 replication packages); audit pattern-set, scrub_dprs.py, `--layout`/`--dry-run` |
| 11 | anu-drive | 2.1 | 8b — DISTRIBUTION | anu-replicator, anu-chopped, anu-extenbook | Google Drive consumer channel |
| 12 | anu-archive | 2.1 | 8c — DISTRIBUTION | anu-replicator, anu-publish, anu-drive | Audit-grade transparency channel; replay receipt + `artifact_identity` in the manifest (A14/A15) |
| 13 | anu-review | 5.4 | Floating | none | Quality audit (14 dimensions + D13/D14 gates); validation-class-partitioned certification; cold-read stage (`COLD_READER_BRIEF.md`), offset-paste detector |
| 14 | anu-docs | 3.1 | Floating | anu-research, anu-ingestion | Per-series documentation (T1/T2/T3 tiers); report layer — DOC12 `check_quotes.py`, `report_gate.py` (DOC13–DOC16, decision rows, cite keys), answers-first tier |
| 15 | anu-variant | 2.0 | Floating | none | Methodology variant tracking (VPRs) |
| 16 | anu-ledger | 3.0 | Infrastructure | anu-ingestion | Artifact inventory + per-series stage tracking |
| 17 | anu-architecture | 3.0 | Infrastructure | anu-ingestion, anu-replicator | Format standard; BEA/BLS/FRED cache schemas |
| 18 | anu-doctor | 2.13 | Infrastructure | none | Framework (D01–D23: D20 package contract, D22 wrapper integrity over 3 wrappers; read-only by default, `--write-estate`) + project (P01–P59 incl. P06b/P09b/P29b/P32b/P40b; P52–P59 new in 2.13; D21 shape gate, read-only default, `--json`/`--full`/`--export-root`, `--stamp` certification) self-audit |
| 19 | anu-build | 1.4 | Orchestrator | all 18 above | Master orchestrator: 9-stage pipeline + 4-file cascade (STEP_LOG single writer); rebuild-family mode C1–C21 (`family_cycle/`, `ANU_FAMILY_CYCLE_STANDARD.md`) |

All 19 active skills declare `part-of: Anu Framework v12.4`; the 2 deprecated redirect stubs also declare v12.4 for current framework compatibility.

## Deprecated skills (redirect stubs, not counted in the 19)

| Skill | Last Active Version | Redirect To |
|---|---|---|
| anu-rebuild | 1.1 | anu-build (mode=rebuild) |
| anu-pipeline | 3.2 | anu-build |

## Retired skill folders (deleted in v12.0)

| Skill folder | Deleted in | Superseded by |
|---|---|---|
| `anu-shiny-archived-20260509` | v12.0 | anu-visualize v5.0+ |
| `anu-standard-v2-removed-20260509` | v12.0 | anu-ingestion v4.0+ |

## Robert Database Framework — Skill Version Matrix

**Framework version:** Robert Database Framework **v1.0** (established 2026-06-11).
Standard: `docs/ROBERT_DATABASE_FRAMEWORK_OVERVIEW.md`. Engine (single
canonical copy): `skills/robert-db/scripts/rdb_*.py`. Distinct from Anu — see
the overview's Anu-interop section. All eight declare
`part-of: Robert Database Framework v1.0`.

| # | Skill | Version | Stage | `requires:` | Notes |
|---|---|---|---|---|---|
| 1 | robert-db | 1.0 | Index | none | Framework index; pick a sub-skill |
| 2 | robert-db-init | 1.0 | 1 — INIT | none | Scaffold + create robertdb.sqlite from config |
| 3 | robert-db-harvest | 1.0 | 2 — HARVEST | robert-db-init | Mechanical table harvest; chains quality + views |
| 4 | robert-db-enrich | 1.0 | 3 — ENRICH | robert-db-harvest | Agent batches → JSONL patches → merge |
| 5 | robert-db-organize | 1.0 | 4 — ORGANIZE | robert-db-harvest | Taxonomy (user-ratified) + concordances |
| 6 | robert-db-audit | 1.0 | 5 — AUDIT | robert-db-organize | QA gate + honesty checks + spot-check |
| 7 | robert-db-publish | 1.0 | 6 — PUBLISH | robert-db-audit | Data Package v2 + mirror (grep-verified) |
| 8 | robert-db-build | 1.0 | Orchestrator | robert-db-init | Runs 1–6, resumable from BUILD_STATE.json |

## The three external distribution channels

Skills 10, 11, 12 are siblings — same upstream inputs, three audiences:

| Channel | Skill | Audience | Generator script |
|---|---|---|---|
| GitHub replication repo | anu-publish | Developers (`git clone` + run) | `generate_publish_package.py` |
| Google Drive package | anu-drive | Scholars (open files, no code) | `generate_drive_package.py` |
| Comprehensive archive | anu-archive | Auditors (attached to GitHub Release), future-proof | `generate_archive_package.py` |

## How to keep this matrix true

1. When a skill's `SKILL.md` frontmatter `version:` changes, update this table and `ANU_FRAMEWORK_OVERVIEW.md` in the same commit. Same-commit propagation is required; if the matrix lags by even one commit, `anu-doctor check_framework.py` will fail D04/D05 and CI blocks the merge.
2. The frontmatter `version:` is authoritative — if any other reference disagrees, fix the reference.
3. `anu-doctor` checks D04, D05, D06 enforce agreement automatically. Run `python skills/anu-doctor/check_framework.py` locally before pushing a version bump; expect 0 failures, 0 warnings.
4. **Patch-version bumps (e.g. v2.2 → v2.3) still require this propagation.** Two drift incidents have been caught by D04/D05 this way (2026-05-19): skills moved ahead of matrix on five v6.0→v6.1 / v5.0→v5.1 / v2.0→v2.1 / v2.0→v2.2 / v1.0→v1.1 changes, then again on anu-doctor v2.2→v2.3.
5. The `Last verified:` line above must be updated to the date of the most recent successful `anu-doctor check_framework.py` run.

---

*Maintained alongside `ANU_FRAMEWORK_OVERVIEW.md`. Part of the Anu Framework v12.4.*
