# Anu Replication Package Contract (`anu/` packages) — Schema 1.1

**Part of**: Anu Framework v12.3 · **Created**: 2026-09-05 · **Enforced by**: `anu-doctor` framework check **D20** (`check_framework.py`) and, per package, `anu/scripts/build_registry.py --check`.
**Companion specs**: `SERIES_REGISTRY_SCHEMA.md` (the project's canonical registry — the *source*), `anu-publish/SKILL.md` (web export profile — a *different* artifact). This document governs the third surface: the public **replication package** that ships in a repository as an `anu/` directory.

---

## 1. What a package is, and is not

A replication package is a **derived, public, self-contained** rendering of a project's published series: one `anu/series_registry.json` plus the scripts, provenance records and README a stranger needs to rebuild the data from public sources. It is derived **from** the project's canonical `series_registry.json` (the `publish:true` set) and must never be edited by hand. It is **not** the web export (`<project>/Outputs/<project>_Web_vX.Y.Z/`, governed by anu-publish P01–P20) and **not** the canonical registry.

A survey of existing replication packages (2026-09-05) found 15 packages, 12 under `<site-estate>/<repo>/anu/` and 3 in-project. All declared `schema_version` 1.0 or 1.1 (one declared none). Only one named a generator that exists and re-runs byte-identical; most had no generator at all, and some shipped ids their project registry lacked or drifted on `tier` fields. None was governed by an Anu spec before this document.

## 2. Layout (required unless marked optional)

```
anu/
  series_registry.json      # THE contract — schema 1.1 below
  README.md                 # human entry; carries exactly one series-count sentence (§5)
  scripts/                  # L## loaders, P## processors, V## validators (+ M## merges where study-based)
    build_registry.py       # the generator (§6); legacy name _build_registry.py accepted
    README.md               # run order, key requirements (optional if README.md covers it)
  dpr/                      # one Data Provenance Record per source family
  requirements.txt
  Makefile                  # optional; if present MUST expose `validate` (runs every V##) and `registry-check`
  data/                     # produced by the scripts; gitignored (raw/, processed/, final/)
```

## 3. `series_registry.json` — top level

| Field | Type | Required | Rule |
|---|---|---|---|
| `schema_version` | string | yes | `"1.1"` for new/regenerated packages; `"1.0"` accepted as legacy until the package is next regenerated |
| `project` | string | yes | Project short code (lower-case slug used by the repo) |
| `generated_at` | string | yes | ISO-8601 UTC (`2026-09-05T14:03:00Z`); date-only accepted for 1.0 |
| `generator` | string | yes (1.1) | Repo-relative path of the script that wrote this file (`anu/scripts/build_registry.py`) |
| `source_registry` | string | yes (1.1) | Repo- or workspace-relative path of the canonical project registry the package derives from; the literal `"none: package is authoritative"` is allowed only for packages whose project has no Anu registry (for example packages whose data comes from an external site) and makes D20's parity test inapplicable, not passed |
| `series_count` | integer | yes (1.1) | MUST equal `len(series)` |
| `series` | array | yes | List of series objects (§4). **Array form is canonical for packages** (unlike the project registry, where the object form is canonical — `SERIES_REGISTRY_SCHEMA.md` §Top-Level). `series_id` values MUST be unique |
| `site` | string | optional | Serving hostname, if any |
| `counts_from_web_package`, `fetcher_inventory`, `derived_from`, `_studies`, `convention`, `note` | any | optional | Informational; never used as the count of record |

## 4. `series[]` — per series

| Field | Type | Required | Rule |
|---|---|---|---|
| `series_id` | string | yes | Equals the id in the source registry; unique in the array |
| `title` | string | yes | Public display name (`display_name` in the source registry) |
| `description` | string | recommended | |
| `publish` | boolean | yes (1.1) | Every entry in a package is public, so this is `true` unless the entry is a documented `data_unavailable` tombstone kept for id stability (then `false`). A package MUST NOT contain a series the source registry marks `publish:false` and not `data_unavailable` |
| `units` | string | yes | Non-empty; no `mixed_*` strings — use `units_by_measure` (object) when sub-measures differ, with `units` set to the dominant unit |
| `frequency` | string | yes | `annual` / `quarterly` / `monthly` / `daily` / `irregular` / `cross_sectional` |
| `source` | object | yes | `{name, url, retrieved, license}`; `license` non-null (string; `"unknown"` is allowed but makes `rights.redistribution` `"unknown"`) |
| `rights` | object | yes (1.1) | `{license, redistribution: "yes"|"no"|"unknown", attribution_required: bool, notes}`. A series with `redistribution:"no"` MUST NOT be in a package; `"unknown"` is a WARN and must be listed in the README |
| `construction` | object | yes | `{method: "direct"|"formula"|"composite"|"derived", scripts: [repo-relative paths], transformations: [strings]}`; every listed script MUST exist in the repo |
| `coverage` | object | yes | Either `{start, end}` (integers = years, or ISO dates) or `{first_observation, last_real_observation, cadence}`; both bounds MUST parse; D20 compares them to the shipped data file when `output_file` is present |
| `quality` | object | yes | `{status: "verified"|"provisional"|"known_issue"|"data_unavailable", notes}`; `known_issue`/`data_unavailable` MUST carry non-empty `notes` |
| `output_file` (or `construction.output_file`) | string | recommended | Repo-relative; if present it MUST exist or be gitignored-and-documented |
| `dpr` | string | recommended | Path under `anu/dpr/` |

## 5. README rule

`anu/README.md` (or, where absent, `anu/scripts/README.md`) states the series count **once** in the form `N registered series` / `N series`. That N MUST equal `series_count` and `len(series)`. A per-status breakdown is allowed and MUST sum to N (reference project D-web's "80 (65 shipped + 15 known gaps)" is the model).

## 6. Generator convention

- Path `anu/scripts/build_registry.py` (legacy `_build_registry.py` accepted), named in `generator`.
- Reads the canonical project registry named in `source_registry` (plus provenance/subsource metadata) and writes `anu/series_registry.json` for the `publish:true` set only. Never edits canonical files.
- Deterministic: two runs on the same inputs differ only in `generated_at`. Key order and indentation fixed (`json.dumps(..., indent=1, ensure_ascii=False, sort_keys=False)`; `encoding="utf-8"`).
- `--check`: regenerate to memory, compare with the committed file ignoring `generated_at`, exit 0 if identical, 1 with a field-level diff otherwise. `make registry-check` calls it.
- Framework-provided generic generator (F7 deliverable): `skills/anu-publish/generate_package_registry.py --project <root> --out <repo>/anu/series_registry.json [--check]` — handles dialect-A (object) and dialect-B (array) project registries and emits schema 1.1. Projects with their own generator keep it but must satisfy the same `--check` contract.

## 7. What D20 asserts (framework mode, whole estate)

For every `anu/series_registry.json` under `<site-estate>/*/` and `<project-estate>/*/anu/`:

| # | Predicate | Severity |
|---|---|---|
| D20.a | file parses; `schema_version` ∈ {1.0, 1.1}; `series` is an array with unique `series_id` | FAIL |
| D20.b | `series_count` (when present) == `len(series)`; README count sentence == `len(series)` | FAIL |
| D20.c | `source_registry` resolves (or is the literal `none:` sentinel); when it resolves, package ids ⊆ source `publish:true ∪ data_unavailable` ids, and the source `publish:true` set ⊆ package ids | FAIL (each direction reported) |
| D20.d | `generator` named, exists, and `--check` exits 0 (run from a scratch copy; network-free) | FAIL if named-and-fails; WARN if absent (legacy 1.0) |
| D20.e | every series: `units` non-empty, `coverage` parses, `quality.status` in vocabulary, `construction.scripts` exist | FAIL |
| D20.f | every series: `rights` present (1.1) with `redistribution != "no"`; `source.license` non-null | FAIL (1.1) / WARN (1.0) |

**Severity on the console** (implemented 2026-09-05): schema-1.1 packages carry the severities above; legacy 1.0 (or unstamped) packages are evaluated in full into `D20_ESTATE_REPORT.csv` but contribute one aggregated WARN (`N legacy (1.0) packages not yet on schema 1.1`) plus a FAIL only when D20.a hard-fails (unparseable, or duplicate/missing ids). `--d20-strict` applies full severities to everything. **Dated acknowledgements**: a 1.1-stamped package whose fix is user-gated may be listed in `anu-doctor/d20_acknowledgements.json` (`package, reason, gate, acknowledged_at, expires`); it is then reported as a *named* WARN carrying the gate and date, never as PASS, and strict mode ignores the file. **Framework generator label**: a package whose `generator` is `anu-publish/generate_package_registry.py` (the script does not ship inside repos) has D20.d evaluated by re-running that generator's read-only `--check` against the resolved `source_registry`.

## 8. Migration 1.0 → 1.1

Add `generator`, `source_registry`, `series_count`, per-series `publish` and `rights`; keep everything else. Run the generator with `--check` before committing. **Publishing the regenerated package is a user gate** (nothing is pushed without the user's explicit instruction). The regenerated file may sit in the repo working tree, uncommitted, until then.

## 9. Relationship to the other two surfaces

| Surface | Spec | Shape of `series` | Who writes it |
|---|---|---|---|
| Canonical project registry `Technical/series_registry.json` | `SERIES_REGISTRY_SCHEMA.md` v2.3.0 | object keyed by id | anu-ingestion / hand-curated |
| Web export `Outputs/<P>_Web_vX.Y.Z/` (manifest + dictionary + chopped) | anu-publish P01–P20 (+ anu-doctor P50/P51 rights & parity, v12.3; P51(d) subseries, v12.4) | n/a (manifest) | `generate_publish_package.py --profile web` |
| Replication package `anu/series_registry.json` | **this document** | array | `anu/scripts/build_registry.py` |

Parity chain: package ids == export ids == canonical `publish:true` ids. P51 checks export↔canonical; D20 checks package↔canonical; a package↔export mismatch therefore always shows up in one of the two. Since v12.4 P51 (and publish P17(d)) also refuse a `publish:false` subseries of a published series in any shipped column, dictionary row or registry copy.

## 10. Replay receipt and artifact identity (v12.4)

A reproduction claim travels as a **replay receipt**, not as prose. anu-replicator's `cleanroom_replay.py` rebuilds the outputs from a declared source closure (`REPLAY_SPEC.json` + `SOURCE_REQUESTS.json`, every source sha256-pinned with a `rights` declaration; optional `base_dir`) in a fresh room, twice, under six negative controls and a declared-closure audit, and writes `REPLAY_RECEIPT.json` (schema **`ANU_REPLAY_RECEIPT_1`**) with status `PASS_REPLAY` / `PASS_REPLAY_UNANCHORED` / `FAIL` and **`artifact_identity`** — the sha256 of every certified output. `check_receipt()` in that script is the single certifying rule.

| Surface | Gate | What it asserts |
|---|---|---|
| anu-publish (`generate_publish_package.py`) | **P18** builder-in-tree (FAIL) | the export builder is a script inside the project tree that answers `--help` |
| | **P19** redistributable grep (FAIL) | no workspace/project absolute path or `--forbidden-terms` entry in shipped text; no absolute interpreter path in shipped JSON |
| | **P20** replay receipt (FAIL / WARN) | `--replay-receipt` certifies; present-but-failing FAIL; absent WARN (promoted after one estate sweep) |
| anu-archive (`generate_archive_package.py`) | **A14** (FAIL / WARN) | the manifest's `replay_receipt` resolves to `validation/REPLAY_RECEIPT.json`, its sha256 matches and it certifies |
| | **A15** (FAIL) | every archived copy of a certified artifact carries the certified sha256 (`artifact_identity.artifacts[].archived_paths`) |

The receipt records `python_version`, never `sys.executable` or any absolute path, so it can ship inside a package or archive. Both generators stamp the framework version from `tools/VERSION.txt` (v12.4; previously hard-coded).
