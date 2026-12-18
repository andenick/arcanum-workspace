# Anu Family Cycle Standard (C1–C21) — anu-build "rebuild-family" mode

**Status**: Anu Framework v12.4 (released 2026-09-23). Engine: `skills/anu-build/family_cycle/`. Orchestrator entry: `python anu-build/build.py family <component> -- <args>` (`family list` prints the roster).
**Provenance**: generalised from the repaired harness of the reference rebuild Series Rebuild programme (six families closed 2026-09-15…09-22, repairs of 2026-09-23 included). Equivalence of the port with that harness on a synthetic fixture: `<evidence-path>` (15/15 components equal or with a documented intended difference).

## 1. When to use it

A **family** is a cohort of already-registered series (and their arms) that share sources and a construction method and are rebuilt together: re-derived from the source of record, extended to each defensible endpoint, compared with other methods, adopted without overwriting what came before, reported, and replayed from a clean room. Use rebuild-family mode when an Anu project must *change the values or arms of series that other work already consumes*. For a first build of a project, use the ordinary 9-stage pipeline (Stages 0–8) instead.

## 2. Standing rules

1. **One family at a time.** Build stages C6–C16 of at most one family are open at any moment. The next family may run its read-only C2–C3 while the current one is in C17–C21.
2. **The cycle is the definition of a family item.** Its state row is `in_progress` from C1 to C21 and `done` only when `CYCLE_STATE.json` shows all 21 stages terminal (`done | deferred-with-evidence | impossible-with-proof | cancelled`). A stale cycle state (no stage touched for 14 days) is a defect.
3. **Protected preserved consumers.** Every accepted arm of an earlier family, and every file another consumer reads, is byte-preserved in every later family's C14 and C20 checks. A value change to a protected arm is a defect, not a finding: it is registered as a divergence and routed, never repaired in place. The FAMILY.json list is a **hypothesis** at C1 — re-derive it from `DEPENDENCY_EDGES.csv` before C6 (L61).
4. **Source-period arms are frozen anchors.** No family rewrites a book/source-period arm except by a transcription correction proven against the page image and registered as a divergence.
5. **Adoption pattern.** Value changes ship only as a new primary arm plus the old arm preserved byte-for-byte as `-RECON-*` (or `-LEGACY-*`), seam re-measured before/after in the EPR. Overwrite is forbidden (anu-extension "Multi-Arm Rebuilds and the Adoption Pattern").
6. **Every producer runs under the arm-inventory guard** (`wire_component_arms.py`) before and after it writes; a builder must fail *before* replacing, never drop arms another step appended (L76). **Exit code 0 is never a gate** — a fault run that exits 0 by design is read from its own verdict (L52).
7. **Independent anchors before any validator PASS is cited.** A validator whose reference values are copies of pipeline output is tautological. C2 supplies printed cells or author-workbook cells keyed by *name* (`workbook!sheet!column!year`, case-sensitive), declared in `anchor_sources[]`.
8. **Registry period == finite span.** A subseries `period` that differs from the finite span of its chopped cells is a C1 census FAIL the family must close.
9. **Modules never share an interpreter.** Each module's code runs in its own process.
10. **Single writer, hash-and-recheck.** Canonical state files (the project's state file, module registries, divergence registers, citation registry, quote ledger, `CYCLE_STATE.json`, `ITERATION_LOG.jsonl`, `STEP_LOG.jsonl`) have exactly one writer. The writer re-reads and re-hashes before every write and refuses on a mismatch; when mtimes move under you, a second writer may be live (L24). Lanes *stage* rows; the orchestrator appends and allocates ids (L47).
11. **Gate lines carry counts** (`faults=4/4`, `preserved=12/12`), never adjectives.
12. **Doctor pinning.** C14/C20 "no new failure identity" compares against the anu-doctor version recorded in the family's C1 baseline; a newer doctor runs alongside as information.
13. **Upstream only what is generic and rights-clean.** Author workbooks are comparison-only inputs unless C6 admits a cell as an anchor; nothing licensed enters a redistributable package (anu-publish roster rights).

## 3. Family root

`<campaign_root>/` (from FAMILY.json) with `evidence/ research/ spec/ sources/ code/ data/ verification/ staging/`, created by `scaffold_family.py`. Engine scripts stay in `anu-build/family_cycle/`; family code (loaders, builders, checkers) lives in the family's `code/`.

## 4. The cycle C1–C21

| Stage | Produces (under the family root unless noted) | Gate that closes it | Engine |
|---|---|---|---|
| **C1 Baseline** | `evidence/BASELINE.json`, `FILE_MANIFEST.csv` (path, sha256), `ARM_CENSUS.csv`, `DEPENDENCY_EDGES.csv`, `SCOPE.md`, doctor baseline per module; snapshot; `spec/CYCLE_STATE.json` initialised | one census row per actual arm; every protected consumer listed with its hash; period≠finite-span mismatches listed; zero unconfirmed edges into a protected consumer | `scaffold_family.py`, anu-extension `census_arms.py`, `trace_dependencies.py`, `cycle_state.py` |
| **C2 Source-of-record recipe + independent anchors** | `research/BOOK_RECIPE.md`, `BOOK_ANCHORS.csv`, `BOOK_SOURCE_DISCREPANCIES.csv`, `BOOK_QUOTE_CANDIDATES.csv` | every target column inventoried incl. missing cells; anchors never read candidate or chopped output; two readers reconcile | anu-research (`workbook_anchor.py`), anu-adequacy |
| **C3 Author-extent + method census** | `research/AUTHOR_EXTENT.csv`, `METHOD_COMPARISON.csv`, `SOURCE_ROSTER.csv` (with `rights`), `AUTHOR_METHOD_SYNTHESIS.md` | every admitted author line has extent + method evidence or an explicit unknown; no workbook silently promoted to a build input | anu-extension Step 5.7 |
| **C4 Audit existing arms + refute proposed defects** | `evidence/CURRENT_BUILD_AUDIT.csv`, `REFUTATION_A.md`, `REPAIR_SCOPE.json`, `ARM_VERDICTS.csv` | every target arm has a formula/source verdict; every serious finding reproduced in a disposable copy or refuted | — |
| **C5 Live source probe + readiness** | `research/SOURCE_PROBE.csv`, `COMPLETENESS_MAP.csv`, `EXTENSION_READINESS.md`, cached probes `sources/probes/` | every required input has a live probe or exact failure evidence; spans from coverage, never from a header; an unavailable API credential is not unavailable data when a keyless bulk file succeeds (L27) | anu-extension Step 5.8 |
| **C6 Freeze estimands + candidate matrix + contract** | `spec/BUILD_SPEC.md`, `BUILD_CONFIG.json`, `ARM_MATRIX.csv`, `DECISION_LOG.csv`, `VALIDATION_CONTRACT.json` (planted faults per stage), `SOURCE_REQUESTS.json`, the freeze row of `ITERATION_LOG.jsonl`; `verification/SPEC_CHECKS.json` | every admitted arm fully defined; no variant selected by fit; adoption rule and protected consumers written into the contract; every frozen stage command accepted by its producer (`--check-stage-commands`) | `freeze_build_spec.py` |
| **C7 Loaders + pinned caches** | `sources/SOURCE_MANIFEST.json`, `sources/NORMALIZED_INPUTS.csv`, `verification/loaders/*` | offline == fetched-cached; planted `missing_required_year`, `wrong_unit`, `changed_source_id` fail; no credential in any artifact; declared-source closure PASS | `load_sources.py` + `source_adapters.py`, `run_fault_catalogue.py`, `audit_read_closure.py` |
| **C8 Component builds** | `data/<COMPONENT>_COMPONENTS.csv`, bridges, build reports, checks | component provenance per candidate-year; identities within `1e-10·max(1,|ref|)` or recorded as source-intrinsic; planted faults fail | family code under the guard |
| **C9 Assemble target series + identities** | `data/SERIES_CANDIDATES.csv`, `SERIES.csv`, `IDENTITY_RESULTS.csv`, `BOOK_COMPARISON.csv`, `DIAGNOSTIC_COVERAGE.csv` | zero unexplained arithmetic failures; coverage == exact component intersection (no inner-join masking, no interpolation) | family code, `wire_component_arms.py` |
| **C10 Independent V1 + repair** | `verification/V1/independent_check.py` (imports no producer helper), `FINDINGS.csv`, `VERIFICATION_REPORT.md`, `FAULT_TESTS.json`, `REFUTATION_B.md` | executed-check count > 0; planted faults fire; no unresolved BLOCKER/MAJOR | `run_fault_catalogue.py` |
| **C11 Extend to each defensible endpoint** | `data/EXTENDED_SERIES.csv`, `EXTENSION_COVERAGE.csv`, `TRANSITION_DIAGNOSTICS.csv`, `research/EXTENSION_REPORT.md` | every extension year has a completeness verdict; every seam diagnosed, never smoothed; ratios extended by numerator and denominator, never re-index-spliced | anu-extension |
| **C12 Compare methods, decompose gaps, register claims** | `data/AUTHOR_COMPARISONS.csv`, `GAP_DECOMPOSITION.csv`, `SENSITIVITY_RESULTS.csv`, `research/FINDINGS_MEMO.md`, `spec/CLAIM_REGISTER.csv` | decompositions foot; each claim has a test and a verdict; a C12 producer writes only under `data/` (L53) | — |
| **C13 Independent V2 + accepted-arm freeze** | `verification/V2/…`, `spec/ACCEPTED_ARMS.json` with `prohibited_inferences` | every admitted arm checked at named years; a method missing the bar is removed, never the bar lowered; the register is a freeze (L53) | `run_fault_catalogue.py` |
| **C14 Integrate + propagate** | `staging/REGISTRY_CHANGESET.json`, `ADOPTION_MAP.csv`, registry/divergence/citation edits (snapshotted), `verification/integration/PRESERVATION_CHECKS.json`, regenerated chopped/DPR/EPR | every accepted arm maps to a registry entry and all consumers; protected consumers byte-identical; zero dangling arm refs; no new doctor failure identity vs the C1 baseline | `check_preservation.py`, `wire_component_arms.py`, anu-doctor |
| **C15 Local study + staged export + regression** | internal study, staged web export (never the live tree), `data/FIGURE_FACTS.json`, regression report | export assertions PASS with count assertions proven by expected-red; licensing gates carried verbatim; nothing deployed | anu-publish |
| **C16 Synthesis, decision inventory, facts pack** | `research/FINAL_RESEARCH_NOTES.md`, `DECISION_INVENTORY.csv`, `data/REPORT_FACTS.json`, `FACT_CATALOGUE.csv`, `_numbers.tex` (letter-only macros) + `_numbers_source.json`, `_bibliography.tex`, `_decision_tables.tex` | every fact maps to an accepted artifact; regeneration byte-identical; every quote ledgered with `used_in` | `gen_numbers_pack.py`, `gen_decision_tables.py` |
| **C17 Render report + answers brief** | report + brief `.tex`/`.pdf`, figures, `verification/report/BUILD_ACCEPTANCE.json` | every page renders, 0 LaTeX errors; every number via a macro (no hand-typed decimals in the body) | anu-docs |
| **C18 Numerical gate** | `verification/report/GATE_REPORT.json` (anu-docs `report_gate.py`: macro names, tracer, tamper, rendered text, DOC12 quotes, artifact identity) + `TABLES_BIB_GATE.json` (`gate_tables_bib.py`) | tracer n/n; tamper fires; rendered text n/n; quotes n/n ledgered and verbatim; decision rows == inventory rows; 0 unresolved cite keys | anu-docs `report_gate.py`, `check_quotes.py`; `gate_tables_bib.py` |
| **C19 Cold read, FIX-FIRST** | `verification/report/COLD_READ.md` + rendered page images read by a reader who authored nothing | verdict recorded; FIX-FIRST fixes applied and C17–C18 re-run; reader names ≥ 3 things checked against sources | anu-review cold-read stage, `templates/COLD_READER_BRIEF.md` |
| **C20 Clean-room replay + delivery** | snapshot, `verification/final/{REPLAY_SPEC.json, REPLAY_RECEIPT.json, PRESERVATION_REPORT.md, DELIVERY_MANIFEST.json, PACKAGE_CHECKS.json}`, study delivery with a rights-filtered `redistributable/` | two offline rounds reproduce accepted data (values and bytes reported separately); six negative controls raise; no undeclared input; protected consumers unchanged; redistributable subset grep-clean | `make_replay_spec.py` → anu-replicator `cleanroom_replay.py`; anu-publish (`--sources-roster`); `check_preservation.py` |
| **C21 Close** | `evidence/CLOSEOUT.md`, `FINAL_DISPOSITIONS.csv`, progress-log entry, handoff, project index row, state-row flip | every object in one terminal bucket (no residual travels in prose alone, L20); index counts equal artifacts; handoff with actual model identity and UTC | `cycle_state.py` refuses C21 while any stage is open |

**Report order rule (C16–C19)**: fix → stage the iteration row → regenerate → compile → render → gate → nothing. A re-gate asserts the certified artifact hashes (`--verify-identity`).

## 5. `CYCLE_STATE.json`

```json
{"family_id": "<FAMILY_ID>", "plan": "<plan path or empty>", "state_row": "<row id>", "writer": "orchestrator",
 "sha256_of_previous_write": "<digest of the canonical bytes with this field = 64 zeros>",
 "stages": [{"stage_id": "C1", "status": "pending|in_progress|done|deferred-with-evidence|impossible-with-proof|cancelled",
             "started_utc": "", "closed_utc": "", "gate_evidence_paths": [], "gate_result": "",
             "artifact_hashes": {}, "blocked_on": "", "iteration_refs": []}]}
```

Written only by `cycle_state.py`. Exit codes: 3 = foreign write (content *or* a formatting rewrite of the canonical bytes); 4 = gate refusal:

* `done` with an absent evidence path is refused unless `--allow-missing-evidence "<why the absence is the evidence>"` (the reason is appended to `gate_result`). A terminal bookkeeping state cannot convert an absence into a product (L30); a lane's claim is not evidence until the orchestrator re-runs it (L06).
* `deferred-with-evidence` / `impossible-with-proof` need at least one existing evidence path.
* C21 `done` is refused while any of C1–C20 is not terminal.

Evidence hashes: a file is its sha256; a directory is `dir:` + sha256 of its sorted `relpath<TAB>sha256` manifest, with the state file itself (and its lock/tmp siblings) left out — a hash cannot cover itself. `restamp_dir_hashes.py` repairs legacy `MISSING` directory entries without touching status or timestamps.

`ITERATION_LOG.jsonl`: lanes write `spec/ITERATION_STAGED/<lane>.jsonl`; the orchestrator runs `cycle_state.py --iterlog-append`, which allocates the next free `IT-NNNN` under an exclusive lock and hash-and-recheck. The freeze keeps every row logged before it and gives its own row the next id (L48).

## 6. `FAMILY.json`

Schema: `family_cycle/FAMILY_SCHEMA.json` (JSON Schema 2020-12; template `family_cycle/FAMILY_TEMPLATE.json`). Required: `family_id, display_name, item_row, campaign_root, snapshot_prefix, module_targets[], series_cohort{}, protected_consumers[], registry_id_pattern, candidate_classes[], definition_dimensions[], diagnostic_years[], era_boundaries[], seam_years[], source_endpoints[], review_findings[], divergences[], doctor_baseline_ids[], output_study_root, report_doc_names[], cancellable, extension_ceiling_policy`.

Generalisations over the originating harness: independent anchors are declared in the optional **`anchor_sources[]`** (`anchor_set_id`, `kind` ∈ printed_table | author_workbook | agency_release | other, `series_ids`, `locator`, `pages`, `kb_csv`, `sheet`, `key_columns`, `rights`) — the legacy `book_loci{}` / `workbook_sheets{}` are still accepted but no longer required; module names, state-row ids and relative paths are free strings; optional `plan`. `harness` carries the operational keys: `python`, `operand_fields`, `stages[]` (`stage, script, output, extra_args, spec_flag`), `code_modules`, `config_files`, `accepted_outputs`, `provenance_columns`, `undeclared_read_probe`, `closure_allow`, `source_requests(_proposed)`, `source_manifest`, `normalized_inputs`, `delivery{}`.

`spec_flag`: `'auto'` (default) passes `--spec BUILD_CONFIG.json` only when the producer's argparse declares it; a string passes that flag; `null` passes none. A frozen stage command never passes a flag its producer rejects (L42); the freeze runs every producer with `--help` and refuses on FAIL. ARM_MATRIX spine fields (`role, era, unit, source_ids, rights, admissibility, reason`) are carried from each candidate's definition, so `matrix_rules` on spine fields fire.

## 7. Sources (C7)

`SOURCE_REQUESTS.json` pins every source by path + sha256 + rights; `source_adapters.py` reads only declared selectors. Keyless agency formats are the standard (L77): `bea_xlsx`, `sut_matrix_xlsx`/`bea_hist_sut_xlsx`, `bea_api_io_json`, `declared_long_csv` (= `fred_csv`, `bea_api_long_csv`, `bea_nipa_flatfile_csv`), `bls_flatfile_tsv` (annual = BLS M13, else the mean of exactly 12 months; a partial year is rejected), `bls_json`, `frb_txt`, `csv`/`anchor_csv`, `author_xlsx`, `file_only`. No adapter zero-fills.

* A manifest cannot be a declared source of the spec that declares it: both the freeze and the loader refuse a declared source equal to the family's own `SOURCE_MANIFEST.json` / `NORMALIZED_INPUTS.csv` (L40).
* After **any** adapter/loader code change, every closed family's manifest is restamped with `load_sources.py --mode restamp`, which rewrites the code hashes only when the normalized bytes are unchanged and refuses otherwise (L41).
* `audit_read_closure.py` runs producers under an audit hook: every in-project read must be declared, family-internal, `closure_allow`-listed or engine — an undeclared read hidden behind `try/except` still FAILs.

## 8. Report layer = Stage 8 deliverable

For a family (and for any Anu report built from a numbers pack) the report layer is a Stage 8 deliverable, complete only when all of these exist and pass: `GATE_REPORT.json` (anu-docs `report_gate.py`, with a re-gate `identity=n/n`), `QUOTE_GATE.json` (anu-docs `check_quotes.py`, DOC12), `COLD_READ.md` (anu-review cold-read stage, verdict PASS after FIX-FIRST) and the answers-first `BEST_ANSWERS.md` (layer-1 claims only if they survived the gates). The family cycle adds `TABLES_BIB_GATE.json` (decision rows, cite keys).

## 9. Lessons encoded (the reference rebuild lessons register ids)

| Lesson | Mechanism |
|---|---|
| L06 a lost lane's "97/97 match" did not reproduce | the orchestrator re-runs gates; `cycle_state.py` records hashes of evidence it reads itself; `done` needs existing evidence |
| L20 open items disappear between handoffs | C21 refuses while stages are open; `FINAL_DISPOSITIONS.csv` puts every object in one terminal bucket |
| L24 mtimes moving under you mean a second writer | hash-and-recheck + exclusive locks on CYCLE_STATE, ITERATION_LOG and STEP_LOG |
| L27 unavailable credential ≠ unavailable data | C5 probes keyless bulk files; keyless adapters are the format standard |
| L30 a terminal state cannot turn an absence into a product | `done` refused with absent evidence unless the absence is stated as the evidence |
| L40 a manifest cannot be a declared source of its own spec | freeze and loader refuse it |
| L41 adapter changes restamp every closed family | `load_sources.py --mode restamp` (bytes-unchanged only) |
| L42 frozen `--spec` accepted by no producer | `spec_flag` + `--check-stage-commands`, run by the freeze |
| L47 concurrent lanes collide on ITERATION_LOG ids | staged rows + `--iterlog-append`; STEP_LOG ids allocated by `cascade.append_step_log` |
| L48 the freezer initialised ITERATION_LOG | the freeze keeps earlier rows |
| L50 preservation must normalise separators | `check_preservation.py` folds `\` to `/` |
| L52 a fault run exits 0 by design | read `all_fired` / the producer's verdict, never the exit code |
| L53 C12 writes only under `data/`; the C13 register is a freeze | stage table + closure audit |
| L61 briefs and C1 inputs are hypotheses | protected consumers re-derived from DEPENDENCY_EDGES before C6 |
| L76 builders must fail before replacing; never drop appended arms | arm-inventory guard before and after every writer |
| L77 keyless agency adapters as format standards | `source_adapters.py` |

## 10. Engine roster

| Component | Script | Stage | Origin |
|---|---|---|---|
| scaffold | `family_cycle/scaffold_family.py` | C1 | ported |
| census | `anu-extension/scripts/census_arms.py` | C1 | reused |
| trace | `family_cycle/trace_dependencies.py` | C1 | ported |
| state | `family_cycle/cycle_state.py` (+ `restamp_dir_hashes.py`) | all | ported, gate discipline added |
| freeze | `family_cycle/freeze_build_spec.py` + `FAMILY_SCHEMA.json` | C6 | ported, schema generalised |
| sources | `family_cycle/load_sources.py` + `source_adapters.py` | C7 | ported (adapters AST-identical), restamp added |
| closure | `family_cycle/audit_read_closure.py` | C7–C9, C20 | ported |
| faults | `family_cycle/run_fault_catalogue.py` | C7–C13 | ported |
| guard | `family_cycle/wire_component_arms.py` | C8–C14 | ported |
| preservation | `family_cycle/check_preservation.py` | C14, C20 | new |
| numbers / decision tables | `family_cycle/gen_numbers_pack.py`, `gen_decision_tables.py` | C16 | ported (project names out of the default banned list) |
| report gate | `anu-docs/scripts/report_gate.py`, `check_quotes.py` | C18 | reused |
| tables + bibliography gate | `family_cycle/gate_tables_bib.py` | C18 | thin caller since v12.4: the checks live in anu-docs `report_gate.py` (`--inventory`, `--decision-tex`, `--citations`, `--allow-cite`) |
| cold reader brief | `anu-review/templates/COLD_READER_BRIEF.md` | C19 | reused |
| replay | `family_cycle/make_replay_spec.py` → `anu-replicator/cleanroom_replay.py` | C20 | reused + bridge |
| delivery / rights | `anu-publish/generate_publish_package.py --sources-roster` | C20 | reused |

Every script takes `--root <project>` (or explicit paths) and answers `--help`; none names a project, module or campaign.
