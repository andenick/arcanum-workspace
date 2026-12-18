---
name: anu-publish
description: "Publication pipeline that transforms internal Anu Framework projects into clean, publishable artifacts. Handles scrubbing (API keys, internal paths, framework-internal references via .publish_ignore; path/the workspace leaks are FAIL-severity; relative workspace paths + HDARP/agent-ID/phase jargon + HTML comments detected too), packaging (data-only, data+pipeline, data+pipeline+viz, full, plus the web profile — the formal Anu→website export contract with parquet + data_dictionary + WEB_MANIFEST), validation (pre-publication gate P01-P20), and formatting (README, CITATION.cff, LICENSE). Ships generate_publish_package.py, audit.py, and scrub_dprs.py."
metadata:
  version: "2.4"
  when-to-use: "User wants to prepare a data project for public release, scrub sensitive data from a repo, validate a package for publication, or generate publication artifacts (CITATION.cff, LICENSE)"
  search-hints: "publish release package scrub validate public repo github export citation license audit publish-ignore"
  argument-hint: "[audit|package|validate] [project] [profile]"
  requires: anu-replicator, anu-chopped
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Bash, Glob, Grep, Edit
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Preserve existing versioned export bytes: stage a new dated candidate or snapshot before any authorized replacement. Resolve export names from the actual generator/layout. MIT code licensing does not license third-party data. A missing certifying replay receipt prevents PUBLISH-READY even where static checks warn. Packaging is prepared, never an implicit push or shipped status.

# Anu Publish v2.4

**Stage 8a — DISTRIBUTION (Publish)**

Transform an internal Anu Framework project into a clean, publishable artifact. Handles the full lifecycle from audit through export. One of three sibling distribution channels that consume the same upstream outputs and serve different audiences.

| Channel | Skill | Audience | What ships |
|---|---|---|---|
| **Publish (this skill)** | `anu-publish` | Developers who `git clone` and run the pipeline | Scrubbed code + data + CI, GitHub-ready |
| Drive | `anu-drive` | Scholars who open files, never run code | Master workbook, codebook, methodology PDF, per-series workbooks |
| Archive | `anu-archive` | Auditors, journal data editors (attached to GitHub Release) | Everything: code + data + full provenance trail + manifest + checksums |

A project may ship any subset. `anu-archive` typically runs last, mirroring the Publish repo into its `code/` directory and the Drive package into its `data/` directory.

**Core Principle**: Every published value must be reproducible. A researcher who clones the exported repo, installs dependencies, provides their own (free) API keys, and runs the pipeline must get the same results. No internal tools, private databases, or the workspace infrastructure should be required. No placeholders, no approximations, no frozen values, no synthetic data.

## Stage Position

Stage 8a — DISTRIBUTION (Publish)

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| Replicator package | `Technical/ANU_REPLICATOR/` | Yes |
| series_registry.json | `Technical/series_registry.json` | Yes |
| Chopped CSVs | `Technical/ANU_REPLICATOR/data/final-data/chopped/` | Yes |
| Extenbooks | `Technical/ANU_REPLICATOR/data/final-data/extenbooks/` | Yes (for `data+pipeline+viz` and `full` profiles) |
| Per-series provenance docs | `Technical/docs/series/*_DPR.md`, `*_EPR.md`, `*_DECOMPOSITION.md` | Yes (for `full` profile) |
| .publish_ignore | `{project_root}/.publish_ignore` | No |
| Visualization app | `Technical/ShinyApp/` or `Technical/ANU_VIZ/` | No (for `data+pipeline+viz` profile) |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Export directory | `Outputs/{Project}_Publish_v{VERSION}/` | Directory tree |
| README.md | `{export}/README.md` | Markdown |
| CITATION.cff | `{export}/CITATION.cff` | YAML |
| LICENSE | `{export}/LICENSE` | Text |
| MANIFEST.json | `{export}/MANIFEST.json` | JSON (file list with SHA-256) |
| .gitignore | `{export}/.gitignore` | Text |
| PUBLISH_AUDIT.json | `{export}/PUBLISH_AUDIT.json` (with `--json`) | JSON |

## Generator Scripts

This skill ships three executables alongside this SKILL.md:

**`audit.py`** — canonical implementation of `/anu-publish audit`. Walks the project tree, applies `.publish_ignore` exclusion rules, greps every remaining text file for internal references. Exit non-zero on any FAIL finding. Runs BEFORE `package` so agents identify leaks early.

```bash
python audit.py                       # report findings (exit non-zero on FAIL)
python audit.py --strict              # also fail on WARN-severity hits
python audit.py --report json         # machine-readable
python audit.py --project <path>      # audit a different project root
python audit.py --path-severity warn  # relax relative-path leaks to WARN
python audit.py --jargon-severity fail --jargon-config jargon.json
```

Scrub pattern classes (each with a **configurable severity**; any FAIL → exit 1):

| Class | Pattern | Default severity | Flag |
|---|---|---|---|
| Absolute path / tool-name | drive-letter and user-profile paths, internal infrastructure directory names, internal tool names and the publisher user name (see `audit.py`) | FAIL | (always on) |
| **Relative workspace path** (v2.2) | path-like `Technical/…`, `Inputs/…`, `<internal-dir>/…` (needs a 2nd segment or a file extension so prose like "the Technical/ folder" is not flagged) | FAIL | `--path-severity` |
| **Internal jargon** (v2.2) | `HDARP`, agent-IDs (subagent-style identifiers), Anu phase jargon (`**Phase**: N`, `Pipeline stage`, `(Ingestion)`, `SPHDARP`, …; extend via `--jargon-config` `{"phase_tokens":[…]}`) | WARN | `--jargon-severity` |
| **HTML comment** (v2.2) | `<!-- … -->` in shipped `.md` | WARN | `--comment-severity` |
| Decision code | `DEC-[A-Z0-9]+` | WARN | (always on) |

This closes the pattern gap (P11 internal-reference class): the v2.1 audit detected only absolute-path + `the workspace` leaks and returned PASS on DPRs that leak `HDARP`, relative paths, and agent-IDs. On the reference project B served bundle the new detectors reproduce the review's counts exactly (67 relative-path / 35 agent-ID / 29 HDARP DPR files).

The `.publish_ignore` file at the project root excludes internal coordination artifacts (one fnmatch glob per line; trailing `/` marks directory subtrees). Default excludes typically include `MIGRATION/`, internal plan docs, and runtime JSON files.

**`scrub_dprs.py`** (v2.2) — emits publication-safe copies of per-series DPRs when a scrubbed DPR *is* wanted (the `full` profile / transparency bundles). The **preferred** remediation is still to ship the Anu Explainer only and exclude raw DPRs; use this when DPRs must ship. It strips HTML comments, replaces relative workspace paths with plain-English source names via a substitution map (`--subs-map`), neutralises agent-IDs / `HDARP` / phase jargon, and keeps methodology substance verbatim. **Idempotent** (a second pass is a no-op). Run `audit.py` on the output to confirm a clean scrub.

```bash
python scrub_dprs.py --docs-dir <docs/series> --out-dir <scrubbed> [--subs-map map.json]
```

**`generate_publish_package.py`** — canonical implementation of `/anu-publish package` and `/anu-publish validate`. Assembles the export, scrubs it, writes the manifest, runs the pre-publication gate in one pass.

```bash
python generate_publish_package.py <project_root> \
    [--profile data-only|data+pipeline|data+pipeline+viz|full|web] \
    [--version X.Y.Z] [--json] [--layout layout.json] [--dry-run]
```

It reads `{project}/Technical/series_registry.json` for `drive_config` metadata (project name, author, institution, license, original work, repo URL) and writes a clean GitHub export to `{project}/Outputs/{Project}_Publish_v{VERSION}/` (replacing any existing directory at that version). The `web` profile writes to `{project}/Outputs/{Project}_Web_v{VERSION}/` instead.

v12.4-candidate flags: `--sources-roster <SOURCE_ROSTER.csv|.json>` and `--public-rights-tokens` drive the redistributable subset; `--builder <project-relative builder.py>` declares a project export builder (default: this framework generator); `--replay-receipt <REPLAY_RECEIPT.json>` supplies the clean-room replay receipt; `--forbidden-terms a,b` and `--workspace-root <dir>` extend the redistributable grep. See § Redistributable subset, builder and replay (below).

**`--layout`** (v2.2) accepts a JSON mapping `{chopped_dir, extenbooks_dir, replicator_dir, docs_dir}` (paths relative to the project root) so a project whose tree does **not** match the canonical `Technical/ANU_REPLICATOR/…` layout can publish without a manual re-mirror. Unspecified keys auto-detect across known layouts, including the flat `Technical/{chopped,extenbooks,replicator}` layout (reference project B). **`--dry-run`** resolves the layout and reports would-copy counts without writing anything (read-only) — use it to confirm a non-canonical tree resolves before packaging.

## Publication Profiles

| Profile | Includes | Use Case |
|---------|----------|----------|
| `data-only` | Final data (chopped CSVs, extenbooks), registry, docs, README, CITATION.cff, LICENSE, MANIFEST.json | Researchers who want the data |
| `data+pipeline` *(default)* | Above + replicator code: `loading/`, `processing/`, `lib/`, `config/`, `validation/`, `replicate.py`, `requirements.txt` | Researchers who want to reproduce |
| `data+pipeline+viz` | Above + the visualization app under `visualization/` | Full interactive experience |
| `full` | Above + per-series provenance docs (`docs/series/*_DPR.md`, `*_EPR.md`, `*_DECOMPOSITION.md`) | Maximum transparency |
| `web` | **Not a superset** — the formal Anu→website export contract consumed by vizsite-family `build_cache.py`: publish-filtered `series_registry.json`, `chopped/` CSVs, `parquet/` per-series files, generated `data_dictionary.csv`, `docs/explainers/*_EXPLAINER.md`, scrubbed `docs/series/*_DPR.md`, `MIGRATION/crosswalk.csv` (if present), `WEB_MANIFEST.json` | Websites + the future the data repository API (single source of truth for public naming and downloads) |

### The `web` profile contract

- **Publish-filtered**: series with `publish: false` (triage culls) are excluded from the registry copy, data files, and docs — enforced by gate P15.
- **Downloads contract: CSV + parquet are the primary floor** (`downloads_contract` in WEB_MANIFEST.json). **xlsx is PERMITTED as a convenience format**, aligning with the site-standards `DOWNLOAD_AND_FORMATS` (CSV/XLSX/Parquet). **JSON is never a public download format.** (precedence ruling: where the strict "CSV+parquet only" web-profile floor and the site-standards appear to conflict on xlsx, **the site-standards governs the public site** — xlsx is an allowed addition, not a violation; the CSV+parquet floor remains mandatory. A `downloads_contract` that includes `"xlsx"` is compliant; annotate WEB_MANIFEST accordingly.)
- **`data_dictionary.csv` is generated from the registry** (one row per series and subseries: `series_id, subseries_id, display_name, label, units, period_start, period_end, source, construction_type, license, notes`) — never hand-written, so naming is identical across site display, downloads, zips, and API (`ANU_NAMING_STANDARD.md`).
- **`WEB_MANIFEST.json`** carries series counts (total + by prefix) that the site's `build_cache.py` asserts against — replacing hardcoded expected-count constants.
- Requires `pandas` + `pyarrow` for the parquet conversion.

## Redistributable subset, builder and replay (v12.4)

Four rules, each implemented in `generate_publish_package.py` and gated (P17(d), P18–P20):

1. **The source roster drives the redistributable subset.** Rights are decided upstream, per
   source, in a roster (`SOURCE_ROSTER.csv` with `source_id,rights`, or `.json`, or a registry
   top-level `source_roster` list). Series name their sources with `source_id` / `source_ids` (on the
   series or on a published subseries). A source is **redistributable** only when its `rights` cell
   **opens** with a public token (`public`, `open`, `cc0`, `ccby` by default — `--public-rights-tokens`)
   **and** carries no restriction marker (`restricted`, `not cleared`, `USER GATE`, `personal
   communication`, `non-commercial`/`-NC`/`-ND`, `proprietary`, `licensed … copy/data/workbook`,
   `internal only`, `private`). A series is admitted only when **every** source it declares is
   redistributable; a series whose source is absent from the roster, or that declares no source, is
   **internal by default**. Excluded series are turned `publish:false` for this build
   (`publish_withheld_reason: "rights: …"`), their data files are removed, they are dropped from every
   shipped registry copy, and each is **listed** in `MANIFEST.json` →
   `redistributable_subset.excluded[]` with its source ids and reason — withheld, never silently
   missing. The source registry on disk is never edited. This is the upstream half of P16 (which only
   sees rights text that survived into the registry): the flattened export cannot drop a rights field
   it never received.
2. **Subseries-level parity.** P17 compares series *and* subseries: a `publish:false` subseries of a
   `publish:true` series never ships — its column is stripped from every shipped CSV (and therefore
   from the web profile's parquet), it has no `data_dictionary.csv` row, and it is removed from every
   shipped registry copy. P17(d) FAILs if the id appears as a CSV/parquet column header, a dictionary
   `subseries_id`, or a registry-copy subseries key.
3. **The export builder is committed in-tree and runnable.** An export that nothing in the tree can
   regenerate is not reproducible (an export builder once lived only in a session scratchpad). The
   builder is either the framework generator itself (recorded as `anu-publish/generate_publish_package.py`
   with its sha256) or a project script passed with `--builder`, which must resolve **inside the project
   tree**, exist, answer `--help` with exit 0, and — where git can tell — be tracked. The manifest's
   `builder` block records kind, project-relative path, sha256 and VCS state, never an absolute path.
   **A publish without an in-tree builder FAILs (P18).**
4. **Redistributable grep.** After assembly the whole export is scanned for the project's and the
   workspace's absolute path prefixes (both slash styles and the JSON-escaped form), for every
   `--forbidden-terms` entry, and — in every shipped `.json`/`.jsonl` — for **absolute interpreter
   paths** (`<drive>:/…/python.exe`, `…\\.venv\\Scripts\\python.exe`, `/usr/bin/python3` …). Record a
   runtime by version, never by `sys.executable`: a receipt or manifest that names the interpreter's
   path leaks the machine layout. Any hit FAILs P19. P10/P11 remain the generic scrub; P19 is the
   project-aware and JSON-aware layer on top.

**Replay receipt.** anu-replicator's `cleanroom_replay.py` writes `REPLAY_RECEIPT.json`
(schema `ANU_REPLAY_RECEIPT_1`). Pass it with `--replay-receipt`; the manifest records its status,
attempt id, sha256 and `artifact_identity` (+ its canonical sha256). P20 applies the replicator's own
`check_receipt` rule. A certifying receipt is the precondition for PUBLISH-READY (§ Acceptance Gates).

## Phase 1: Audit (`/anu-publish audit`)

Scan the project and produce an `AUDIT_REPORT.md`:

### 1A. Secret Detection
- Grep all files for patterns: API keys, tokens, passwords, `.env` files with real values
- Check: `config/api_keys.env` — must NOT be in the export, `api_keys.env.example` MUST exist
- Flag any hardcoded API keys in scripts (e.g., `FRED_API_KEY = "abc123"`)

### 1B. Path Sanitization
- Grep for absolute paths (drive-letter paths, `/home/`, `\\`)
- Grep for internal references: `the data repository`, `reference project I`, `<internal-dir>/`, `the workspace`
- Grep for personal identifiers: email addresses, usernames
- All `lib/paths.py` references should be relative (via `Path(__file__).resolve().parent`)

### 1C. Documentation Completeness
- README.md exists and has: Quick Start, Dependencies, Data Sources, License
- LICENSE file exists
- CITATION.cff exists (or will be generated)
- ASSUMPTIONS.md exists
- DECISION_LOG.md exists
- Per-series: decomposition + DPR for all series, EPR for all extended series

### 1D. Reproducibility Check
- `requirements.txt` lists all imports (cross-check against actual `import` statements)
- `python replicate.py --dry-run` succeeds
- All V## validation checks pass
- No `np.random` or synthetic data in any script

### 1E. Data Integrity
- No `data_unavailable` series shipped without documentation explaining why
- All chopped CSVs have valid metadata rows
- Hash integrity (V08) passes

## Phase 2: Package (`/anu-publish package`)

### 2A. Create Export Directory

```
{project_name}_export_{profile}_{date}/
```

### 2B. Copy Files per Profile

Based on selected profile, copy files from the internal project structure to the export directory. Apply scrubbing rules during copy:

| Source (Internal) | Destination (Export) | Scrub |
|-------------------|---------------------|-------|
| `Technical/ANU_REPLICATOR/` | Root of export | Remove `__pycache__/` |
| `config/api_keys.env` | EXCLUDED | Ship `api_keys.env.example` only |
| `data/raw-data/api/` | EXCLUDED | Regenerated by pipeline |
| All `.py` files | Same relative path | Scan for hardcoded paths/keys |

### 2C. Generate Publication Artifacts

If not already present, generate:
- **README.md** — from `PUBLICATION_README.template` + project metadata
- **LICENSE** — from `LICENSE.template` (default: MIT)
- **CITATION.cff** — from `CITATION.cff.template` + registry metadata
- **CHANGELOG.md** — from git log or PROGRESS_LOG.md
- **.gitignore** — standard exclusions

### 2D. Decouple from the workspace

- Replace any remaining the workspace path references with relative paths
- Remove `.claude/`, `.codex/`, `.cursor/` directories
- Remove HANDOFF_*.md files (internal workflow)
- Remove PROGRESS_LOG.md (replaced by CHANGELOG.md)

## Phase 3: Validate (`/anu-publish validate`)

Pre-publication gate — the `generate_publish_package.py` generator runs checks **P01-P20** (P16/P17 added in v2.3; P17(d) subseries parity and P18–P20 added in v2.4, Anu v12.4). FAIL-severity checks must all pass; WARN-severity checks should be reviewed before release. The generator exits non-zero on any FAIL. (These P-ids are the publish gate's own namespace; anu-doctor's project-mode P-ids are a different series — its P50/P51 mirror P16/P17 here.)

| Check | Severity | Description |
|-------|----------|-------------|
| P01_README_EXISTS | FAIL | README.md present at export root |
| P02_LICENSE_EXISTS | FAIL | LICENSE file present |
| P03_CITATION_PARSEABLE | FAIL | CITATION.cff present with `cff-version`, `title`, `authors` keys |
| P04_MANIFEST_VALID | FAIL | MANIFEST.json present and valid JSON |
| P05_DATA_PRESENT | FAIL | `data/` contains at least one CSV (`web`: `chopped/` CSVs + `parquet/` files) |
| P06_CODEBOOK_PRESENT | WARN | `data/codebook.csv` present (non-web profiles; `web` uses P13) |
| P07_ENTRY_POINT | FAIL (pipeline profiles) | `replicate.py` runnable entry point present |
| P08_REQUIREMENTS | FAIL (pipeline profiles) | `requirements.txt` present |
| P09_NO_SECRETS | FAIL | No API keys, tokens, or passwords in any text file |
| P10_NO_ABSOLUTE_PATHS | **FAIL** (v2.1; was WARN) | No drive-letter paths, `/home/`, `/Users/`, or UNC paths — workspace paths shipped to the public web while this was WARN |
| P11_NO_ARCANUM_REFS | **FAIL** (v2.1; was WARN) | No references to the workspace, internal infrastructure directories, internal project names, the private data store or the publisher user name |
| P12_NO_BUILD_ARTIFACTS | FAIL | No `__pycache__/`, internal staging dirs (`inputs_bundled/`, `SalvagedInputs/`), or `api_keys.env`/`.env` leaked into the export |
| P13_DICTIONARY_PRESENT | FAIL (`web`) | `data_dictionary.csv` present — mandatory for every public dataset per `ANU_NAMING_STANDARD.md` |
| P14_UNITS_DECLARED | FAIL | Every published series + subseries declares units; `mixed_*` unit strings banned (declare per-subseries units — `UNITS_VALIDATION_STANDARD.md`) |
| P15_NO_UNPUBLISHED_SERIES | FAIL (`web`) | No `publish: false` series data files in the web export |
| P16_RIGHTS_CARRIED | FAIL (`web`) / WARN (classic) | v2.3 — every exported series whose source/citation carries rights text (`licen[cs]e`, `rights`, `redistribut`, `personal communication`, `not cleared`, `USER GATE`, `licensing_gate`, `crown`, `non-commercial`, `CC-BY`, `restricted`) has a non-empty per-series `rights` value in BOTH the manifest record and `data_dictionary.csv`; a series whose source says `redistribution: no` / `not cleared` / `USER GATE` must be withheld |
| P17_EXPORT_PARITY | FAIL | v2.3 — exported series id set == registry `publish:true` set (both directions reported); every `counts.*` integer in the manifests and the shipped registry copy recomputed from the shipped files (unverifiable keys skipped, never guessed); the shipped registry copy carries no `publish:false` entry that is not a `data_unavailable` tombstone; **(d, v2.4) subseries parity** — no `publish:false` subseries of a `publish:true` series ships as a CSV/parquet column, a `data_dictionary.csv` row, or a shipped-registry subseries key |
| P18_BUILDER_IN_TREE | FAIL | v2.4 — the export builder (framework generator, or `--builder` project script) is inside the project tree, exists, answers `--help` with exit 0, and is not git-untracked; no builder recorded → FAIL |
| P19_REDISTRIBUTABLE_GREP | FAIL | v2.4 — no project/workspace absolute path prefix and no `--forbidden-terms` entry in any shipped text file; no absolute interpreter path in any shipped JSON |
| P20_REPLAY_RECEIPT | FAIL / WARN | v2.4 — the `--replay-receipt` certifies (`PASS_REPLAY`, two rounds, six negative controls raised, closure audit PASS, `artifact_identity` present) → PASS; present but not certifying → FAIL; absent → WARN (promoted to FAIL after one estate sweep) |

Deeper checks that require executing the pipeline — `DRY_RUN_PASSES` (`python replicate.py --dry-run` exits 0), `VALIDATION_PASSES` (all V## checks pass), `REQUIREMENTS_COMPLETE` (imports cross-checked against `requirements.txt`), and `NO_SYNTHETIC_DATA` (no `np.random` or placeholders) — are run by the `/anu-publish audit` phase, not the static package gate.

Output: console summary + `PUBLISH_AUDIT.json` (with `--json`) carrying PASS/WARN/FAIL per check.

## Templates

### CITATION.cff Template

```yaml
cff-version: 1.2.0
message: "If you use this data, please cite it as below."
title: "{project_title}"
version: "{version}"
date-released: "{date}"
authors:
  - family-names: "{author_last}"
    given-names: "{author_first}"
    orcid: "{orcid}"
    affiliation: "{institution}"
repository-code: "{repo_url}"
license: MIT
keywords:
  - economics
  - data-replication
  - reproducible-research
references:
  - type: book
    authors:
      - family-names: "{original_author_last}"
        given-names: "{original_author_first}"
    title: "{original_title}"
    year: "{original_year}"
    publisher:
      name: "{publisher}"
```

### Publication README Structure

```markdown
# {Project Title}

{One paragraph description}

## Quick Start

1. Clone: `git clone {repo_url}`
2. Install: `pip install -r requirements.txt`
3. API Keys: `cp config/api_keys.env.example config/api_keys.env`
4. Run: `python replicate.py`

## API Keys (Free Registration)

| API | Register | Required For |
|-----|----------|-------------|
| ... | ... | ... |

## Data Sources

| Source | Series | URL |
|--------|--------|-----|
| ... | ... | ... |

## Series Coverage

| Chapter | Series | Extended |
|---------|--------|----------|
| ... | ... | ... |

## Methodology

{Brief description of the replication approach}

## Citation

{BibTeX and plain text citation}

## License

{License text}
```

## Commands

| Command | Purpose |
|---------|---------|
| `/anu-publish audit [project]` | Scan project for publication readiness — flag secrets, internal paths, missing docs |
| `/anu-publish package [project] [profile]` | Generate a clean export directory in the selected profile |
| `/anu-publish validate [export_dir]` | Run pre-publication gate checks on an export |

## Acceptance Gates

| Gate | Criteria | Effect |
|------|----------|--------|
| PRECONDITION — replay receipt | A **certifying replay receipt** exists for the release's replicator state: anu-replicator `cleanroom_replay.py` status `PASS_REPLAY` (declared-source closure, six negative controls raised, closure audit PASS, two offline rounds equal in values and bytes, values equal to the accepted outputs), passed with `--replay-receipt` so P20 is PASS and the manifest carries its `artifact_identity` | Without it the package is at most NOT READY → re-run the replay; P20's absent-receipt WARN does not satisfy this precondition |
| PUBLISH-READY | The replay-receipt precondition holds, all P01-P20 FAIL-severity checks pass (incl. P18 in-tree builder and P19 redistributable grep), the source roster was applied (`redistributable_subset.applied: true`) for any profile shipping third-party data, and audit.py returns 0 | Package is ready for `git init` + push |
| WARN-CLEAN | All FAIL checks pass, all WARN checks also pass | Package is pristine — no caveats |
| NOT READY | Any FAIL-severity check fails, or no certifying replay receipt | Package must not be published; fix blocking issues first |

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every action (audit, package, validate) | `{action, project, profile, timestamp, gate_result, check_results}` |
| `NARRATIVE.md` | Every action | Human-readable summary of audit findings, scrub hits, and validation results |
| `ANU_LEDGER.json` | Stage 8a completion | Patch: `publish_coverage` updated; package marked as prepared with profile and version |
| `PIPELINE_STATE.json` | Package/validate completion | `stage_8a_publish` block updated with gate result, profile, version, artifact path |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Replicator** (Stage 5) | Upstream — produces the package that anu-publish exports | `ANU_REPLICATOR/` → export root |
| **Anu Chopped** (Stage 6a) | Upstream — chopped CSVs included in all profiles | Chopped CSVs → `data/` in export |
| **Anu Review** | Quality gate — review score should be >= 85% before publishing | Review score → publish prerequisite |
| **Anu Ledger** | Coverage tracker — artifact coverage should be complete before publishing | Ledger → completeness check |
| **Anu Drive** (Stage 8b) | Sibling channel — Drive targets scholars, Publish targets developers | Independent outputs from same upstream |
| **Anu Archive** (Stage 8c) | Sibling channel — Archive mirrors the Publish repo into its `code/` directory | Publish export → Archive `code/` |
| **Anu Build** | Orchestrator — Publication is Stage 8a | Stage gate checked; `PIPELINE_STATE.json` updated |

### Pipeline Context

- **Pipeline Stage**: 8a (DISTRIBUTION — Publish)
- **Upstream**: Stage 5 Replicator, Stage 6 Chopped + Extenbook, Stage 7 Visualize (optional)
- **Downstream**: Stage 8c Archive (mirrors Publish into `code/`)
- **Prerequisite**: anu-review score should be >= 85% before publishing

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Ship `api_keys.env` or `.env` files with real values | Secret leak; always ship `.env.example` only |
| 2 | Leave absolute paths (drive-letter or user-profile paths) in exported code | Breaks on any other machine; use `pathlib` relative resolution |
| 3 | Include `__pycache__/`, `.git/`, `.claude/`, `.codex/` in the export | Bloat and internal artifacts; the generator excludes these automatically |
| 4 | Claim >80% completion without a passing P01-P20 gate | The gate is the objective measure; subjective estimates are unreliable |
| 5 | Skip the audit phase and go straight to packaging | Audit catches secrets and internal references before they reach the export |
| 6 | Include synthetic or placeholder data in the export | Every value must trace to a published source; `data_unavailable` series are excluded, not faked |
| 7 | Include HANDOFF_*.md or PROGRESS_LOG.md in the export | Internal workflow artifacts; replace with CHANGELOG.md |
| 8 | Build the export with a script that lives in a session scratchpad | Nothing in the tree can regenerate the export; P18 FAILs — commit the builder in-tree |
| 9 | Decide redistributability per exported file by name, or let the export flattening carry rights | Rights get dropped in flattening; decide per source in the roster and let the subset filter withhold (and list) restricted series |
| 10 | Record `sys.executable` (or any absolute path) in a shipped receipt/manifest JSON | Leaks the machine layout; P19 FAILs — record `python_version` instead |
| 11 | Ship a `publish:false` subseries as a column because its parent series is public | Subseries parity is part of P17; strip the column, the dictionary row and the registry key |

## Data Repository Integration

Published manifests MUST pin the data repository version at construction time. Before packaging, run `python data_repository_loader.py validate <project>` — fail the pre-publication gate if any drift is detected.

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-05-13 | Initial release — scrub rules, four packaging profiles, pre-publication validation gate, CITATION.cff and README templates |
| 1.1 | 2026-05-14 | Added the `generate_publish_package.py` executable generator; renumbered the validation gate as P01-P12 to mirror the generator's static checks |
| 1.2 | 2026-05-15 | Added `audit.py` as canonical pre-publication scrub implementation; formalized `.publish_ignore` exclusion manifest with documented FAIL/WARN scrub pattern set. Friction-Point-4 absorbed from reference project A build experience. |
| 2.0 | 2026-05-16 | Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 8a — DISTRIBUTION Publish), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. All substantive content preserved including audit phases, packaging profiles, P01-P12 gate, and templates. |
| 2.1 | 2026-06-10 | Scrub hardening + the web export contract. **P10 (absolute paths) and P11 (the workspace refs) promoted WARN→FAIL** (workspace paths had shipped to the public web under WARN). audit.py FAIL patterns extended (user-profile and storage-drive paths, publisher user name). P12 now also rejects internal staging dirs (`inputs_bundled/`, `SalvagedInputs/`). New **`web` packaging profile** — publish-filtered registry + chopped CSV + parquet + generated `data_dictionary.csv` + explainers + scrubbed DPRs + `WEB_MANIFEST.json` (downloads contract: CSV + parquet only). New gates: P13 DICTIONARY_PRESENT (web), P14 UNITS_DECLARED (no `mixed_*` units), P15 NO_UNPUBLISHED_SERIES (web). |
| 2.2 | 2026-07-10 | **audit pattern-set completion** — `audit.py` now detects the full P11 internal-reference class: relative workspace paths (`Technical/`, `SalvagedInputs/`, `Inputs/`, `<internal-dir>/` — FAIL), internal jargon (`HDARP`, agent-IDs, Anu phase jargon — WARN), and HTML comments in shipped `.md` (WARN), each with a configurable severity (`--path-severity`/`--jargon-severity`/`--comment-severity`, `--jargon-config`). On the reference project B served bundle the new detectors reproduce the review's counts exactly (67 relative-path / 35 agent-ID / 29 HDARP DPR files) where v2.1 returned PASS. **New `scrub_dprs.py`** — idempotent, publication-safe DPR copies (path→plain-English source names, jargon/agent-ID/HDARP/HTML-comment stripped, methodology verbatim). **downloads-contract ruling** — xlsx PERMITTED as a convenience format per the site-standards (CSV+parquet remain the mandatory floor; JSON never); the site-standards governs the public site. **layout-configurability** — `generate_publish_package.py --layout` (JSON `{chopped_dir, extenbooks_dir, replicator_dir, docs_dir}`) + `--dry-run` so non-canonical trees (reference project B's flat `Technical/{chopped,extenbooks,replicator}`) publish without a manual re-mirror. |
| 2.3 | 2026-09-05 | **Anu v12.3 — rights and parity gates.** Gate extended to **P01–P17**: **P16_RIGHTS_CARRIED** (every exported series whose source/citation carries rights text has a per-series `rights` value in both the manifest record and `data_dictionary.csv`; `redistribution: no` / `not cleared` / `USER GATE` series are withheld) and **P17_EXPORT_PARITY** (exported id set == registry `publish:true` set both ways; every `counts.*` recomputed from shipped files; no `publish:false` non-tombstone in the shipped registry copy) — from the 2026-09-04 review classes `rights-dropped-in-export` and `export-vs-registry-parity` (Rachel/the reference rebuild exports shipped restricted sources under blanket licences; reference project K shipped 48 ids over a 28-id registry; reference project D's manifest carried reference project E's count). New **`generate_package_registry.py`** — the generic replication-package generator (`docs/ANU_PACKAGE_SCHEMA.md` §6): dialect-A (object) or dialect-B (array) project registry → schema-1.1 `anu/series_registry.json` for the `publish:true` set plus `data_unavailable` tombstones, deterministic, `--check` mode, leak guard, never infers metadata the source registry does not record. anu-doctor P50/P51 mirror P16/P17 in project mode; framework check D20 enforces the package contract estate-wide. Text: L308/L347 "P01-P12" → "P01-P15" (F1). |
| 2.4 | 2026-09-23 | **Rights roster, subseries parity, in-tree builder, redistributable grep, replay receipt.** `generate_publish_package.py`: source-roster-driven redistributable subset (`--sources-roster`/registry `source_roster`, `--public-rights-tokens`; per-source `rights`, restricted or unrostered → withheld as `publish:false` for the build, files removed, listed in `MANIFEST.json` `redistributable_subset.excluded`); subseries-level parity (publish:false subseries columns stripped from shipped CSV/parquet, dictionary and registry copies; P17(d)); **P18_BUILDER_IN_TREE** (a publish without an in-tree, runnable builder FAILs; `--builder`); **P19_REDISTRIBUTABLE_GREP** (project/workspace path prefixes, `--forbidden-terms`, absolute interpreter paths in shipped JSON); **P20_REPLAY_RECEIPT** (anu-replicator `cleanroom_replay.py` receipt; absent → WARN, non-certifying → FAIL). Acceptance Gates now name the certifying replay receipt as the PUBLISH-READY precondition; PUBLISH-READY text P01-P15 → P01-P20; frontmatter description P01-P15 → P01-P20. Upstreamed generically from a project's family-cycle delivery harness (lessons: builder left in a scratchpad; rights dropped by export flattening; interpreter path in a shipped JSON). Framework release string in the manifest/README read from `tools/VERSION.txt` (`framework_version_label()`; was hard-coded v12.2). Released in Anu Framework v12.4. |

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

---

## Where this framework hands off (cross-framework seams)

- **KB intake (upstream):** project KBs arrive via **`/kb-integrate-pipeline`** (KBIP v1.0,
  method-agnostic — HDARP-read or Hopper/HL2-read; never conflate the engines).
- **Database sibling:** KB catalogs also feed **`robert-db-build`** (Robert Database Framework v1.0).
- **Website export (downstream):** this skill's **`web` profile** is the formal Anu→website export
  contract consumed by **`/site-kit`**; **the site-standards governs the public site** (precedence
  ruling, restated above at the xlsx-downloads rule).

---

*Part of the Anu Framework v12.4 — Publication Pipeline*
