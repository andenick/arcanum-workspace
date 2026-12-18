---
name: anu-ledger
description: Auto-generated project manifest that inventories every artifact in an Anu Framework project. Agents read it on entry; the pipeline regenerates it after every stage. Use when orienting to a project, auditing documentation completeness, or before handoff.
metadata:
  version: "3.0"
  when-to-use: User wants to check project health, generate artifact inventory, audit documentation completeness, or orient to an Anu project
  search-hints: ledger manifest inventory artifacts health documentation audit orient project
  argument-hint: "[action] [chapter]"
  requires: anu-ingestion
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Edit, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

The current schema uses artifacts and generated_at, not series_inventory. Ingestion is Stage 3, replication Stage 5, output Stage 6. Resolve script paths from registry/layout. Health denominators exclude explicitly nonapplicable artifacts and retired entries; disclose numerator and denominator, never count missing required artifacts as N/A. EPR applicability follows canonical status including No-Extension records. Orientation actions are advisory until ownership/authorization is established.

# Anu Ledger v3.0

A living, auto-generated project manifest that tells agents exactly what exists, what is missing, and what needs attention. The Ledger is *not* prose documentation — it is a structured JSON file produced by a generator script that scans the project filesystem.

---

## Stage Position

**Infrastructure** — cross-cutting; regenerated after every stage advance by anu-build.

---

## Inputs

| Input | Source | Required |
|-------|--------|----------|
| `series_registry.json` | anu-ingestion output | Yes |
| `PIPELINE_STATE.json` | anu-build output | Yes |
| Project filesystem (all artifact directories) | Prior pipeline stages | Yes |

---

## Outputs

| Output | Location | Description |
|--------|----------|-------------|
| `ANU_LEDGER.json` | `Technical/ANU_LEDGER.json` | Master artifact inventory |
| Mirror copy | `Technical/ANU_REPLICATOR/data/final-data/reports/ANU_LEDGER.json` | Auto-generated during pipeline runs |
| Human-readable report | Console output | Health score, coverage, action items |

---

## Commands

| Command | Description |
|---------|-------------|
| `/anu-ledger generate` | Regenerate `ANU_LEDGER.json` from current filesystem state |
| `/anu-ledger generate --chapter N` | Scope generation to a single chapter |
| `/anu-ledger status` | Print summary: health score, coverage, top action items |
| `/anu-ledger validate` | Check for gaps; exit with error if mandatory artifacts missing |
| `/anu-ledger gaps` | List all missing artifacts sorted by priority |

### Generator Script

The Ledger is produced by `Technical/ANU_REPLICATOR/scripts/utils/ledger_generator.py`:

```bash
cd Technical/ANU_REPLICATOR
python scripts/utils/ledger_generator.py                    # Generate ledger
python scripts/utils/ledger_generator.py --validate         # Validate only (exit code 1 if gaps)
python scripts/utils/ledger_generator.py --chapter 2        # Scope to one chapter
python scripts/utils/ledger_generator.py --report           # Print human-readable report
```

The generator can also be invoked via `replicate.py --ledger`.

---

## Purpose

When an agent enters the workspace, it faces a key question: **what is the current state of this project?** The `.claude/instructions.md` explains *how* things work. The Ledger explains *where things stand right now*.

The Ledger answers:
- Which series have complete artifact sets (research, decomposition, DPR, scripts, outputs)?
- Which artifacts are missing or stale?
- What is the documentation coverage percentage per artifact type?
- What are the highest-priority gaps an agent should address?

---

## When to Use

| Situation | Action |
|-----------|--------|
| Entering a project | Read `ANU_LEDGER.json` after `.claude/instructions.md` |
| Completing a pipeline stage | Regenerate: `/anu-ledger generate` |
| Before `/handoff` | Regenerate to capture session work |
| Auditing a chapter | `/anu-ledger validate --chapter N` |
| Checking what's missing | `/anu-ledger gaps` |

---

## Schema

`ANU_LEDGER.json` conforms to the canonical schema at
[`docs/schemas/ledger_v12.schema.json`](../../docs/schemas/ledger_v12.schema.json)
(`schema_version: "anu-ledger-v12.0"`). The v12 ledger is per-series and
artifact-major:

```json
{
  "schema_version": "anu-ledger-v12.0",
  "generated_at": "YYYY-MM-DDTHH:MM:SSZ",
  "registry_version": "<registry schema version>",
  "series_count": 0,
  "coverage_counts": {
    "research": 0, "dpr": 0, "epr": 0, "loader": 0,
    "processor": 0, "validator": 0, "chopped": 0, "extenbook": 0
  },
  "coverage_pct": {
    "research": 0.0, "dpr": 0.0, "epr": 0.0, "loader": 0.0,
    "processor": 0.0, "validator": 0.0, "chopped": 0.0, "extenbook": 0.0
  },
  "artifacts": {
    "S###": {
      "research": true, "dpr": true, "epr": false,
      "loader": true, "processor": true, "validator": true,
      "chopped": true, "extenbook": true,
      "stage": 6,
      "status_enum": "book_period_validated",
      "last_action_at": "YYYY-MM-DDTHH:MM:SSZ",
      "last_action_step_id": "<step_id in STEP_LOG.jsonl>",
      "artifact_paths": {
        "research": "Technical/research/S###_research.json",
        "dpr": "Technical/docs/series/S###_DPR.md",
        "loader": "code/L01_loaders/L01_S###.py",
        "processor": "code/P02_processors/P02_S###.py",
        "validator": "code/V03_validators/V03_S###.py",
        "chopped": "chopped/S###.csv",
        "extenbook": "extenbooks/Anu_Extenbook_S###.xlsx"
      }
    }
  }
}
```

`schema_version`, `generated_at`, `series_count`, `coverage_counts`,
`coverage_pct`, and `artifacts` are required. Each `artifacts.<SID>` entry
requires the seven booleans `research`/`dpr`/`loader`/`processor`/`validator`/`chopped`/`extenbook`
(`epr` optional). `anu-doctor` P17 checks `schema_version`; P25 checks the
`artifacts` inventory size against the registry series count.

## Artifact Types Tracked

The Ledger checks for the following artifacts per series. **Tier-aware scoring** (v1.1+): Tier 2 series (raw input tables) are only checked for loading scripts and registry entries. They are not penalized for missing DPRs, decompositions, processing scripts, or extenbooks.

### Tier 1 Series (Composite Analytical)

| Artifact | Expected Path Pattern | Required? |
|----------|-----------------------|-----------|
| Research JSON | `Technical/research/S###_research.json` | Yes (Stage 1) |
| Decomposition | `Technical/docs/series/S###_DECOMPOSITION.md` | Yes (Stage 2) |
| DPR | `Technical/docs/series/S###_DPR.md` | Yes (Stage 2) |
| EPR | `Technical/docs/series/S###_EPR.md` | Only if extended |
| Loading script | `scripts/loading/L##_*.py` | Yes (Stage 4) |
| Processing script | `scripts/processing/P##_*.py` | Yes (Stage 4) |
| Reference values | `validation/reference_values/S###_reference.json` | Recommended |
| Validation scripts | `scripts/validation/V##_*.py` | Yes (Stage 4c) |
| Manual adjustment scripts | `scripts/manual/M##_*.py` | If adjustments needed |
| Exploration scripts | `scripts/exploration/E##_*.py` | Optional (never deleted) |
| Chopped CSV | `data/final-data/chopped/S###_*.csv` | Yes (Stage 5) |
| Extenbook | `data/final-data/extenbooks/*S###*.xlsx` | Yes (Stage 5) |

### Tier 2 Series (Raw Input Tables)

| Artifact | Expected Path Pattern | Required? |
|----------|-----------------------|-----------|
| Loading script | `scripts/loading/L##_*.py` | Yes |
| Registry entry | `series_registry.json` with `"tier": 2` | Yes |

Per figure:

| Artifact | Expected Path Pattern | Required? |
|----------|-----------------------|-----------|
| FPR | `Technical/docs/figures/Fig#.#_FPR.md` | Recommended |
| Figure CSV | `data/final-data/figures/Fig#.#.csv` | Yes (Stage 5b) |

### Project-Level Artifacts (v2.2+)

| Artifact | Expected Path | Required? |
|----------|---------------|-----------|
| DECISION_LOG.md | `docs/DECISION_LOG.md` | Yes (if decisions made) |
| ASSUMPTIONS.md | `docs/ASSUMPTIONS.md` | Yes (if assumptions documented) |
| provenance_index.json | `provenance/provenance_index.json` | Recommended |
| VALIDATION_REPORT.json | `data/final-data/VALIDATION_REPORT.json` | Yes (Stage 4c) |
| ADJUSTMENT_MANIFEST.json | `config/ADJUSTMENT_MANIFEST.json` | If M## scripts exist |

---

## Documentation Health Score

Computed as a weighted average of artifact coverage:

```
Health = (research × 15% + decomposition × 10% + dpr × 15% + epr × 10%
          + scripts × 15% + reference_values × 10% + outputs × 15% + fpr × 10%)
```

Where each term is the coverage percentage for that artifact type (0-100). The weights reflect the relative importance of each artifact type to agent comprehension and pipeline correctness.

**Tier-aware adjustment**: Tier 2 series are excluded from the denominator for artifact types they are exempt from (decomposition, DPR, EPR, processing script, extenbook). This prevents Tier 2 tables from artificially deflating the health score. The `series_inventory` shows a `tier` field for each series so agents can distinguish Tier 1 from Tier 2.

| Score | Rating |
|-------|--------|
| >= 90 | GREEN — project well-documented |
| >= 70 | YELLOW — functional with gaps |
| < 70 | FAIL — significant documentation gaps |

---

## The Documentation Contract Pattern

Every Anu Framework skill defines a **Documentation Contract** specifying:

1. **Creates**: What artifacts this skill produces
2. **Expects**: What artifacts must exist before this skill runs
3. **Must Update on Completion**: What documentation/state files this skill must update when it finishes work

The Ledger validates these contracts by checking that each completed stage's expected artifacts actually exist.

---

## Agent Orientation Protocol

When entering a project that uses the Anu Framework:

1. Read `.claude/instructions.md` — understand workflow and rules
2. Read `Technical/ANU_LEDGER.json` — understand current state
3. Read `Technical/PIPELINE_STATE.json` — understand stage progress
4. Read the latest `Technical/Handoffs/HANDOFF_*.md` — understand last session's work
5. Begin work on highest-priority action items from the Ledger

---

## Distribution Events

When any Stage-8 channel ships a package, regenerate the Ledger so it records the event under a `distribution` block:

```json
"distribution": {
  "publish":  {"version": "1.0.0", "shipped": "2026-05-14", "target": "github.com/..."},
  "drive":    {"version": "1.3",   "shipped": "2026-05-14", "package": "CD2_Drive_v1.3"},
  "archive":  {"version": "1.0",   "shipped": "2026-05-14", "package": "CD2_Archive_v1.0"}
}
```

This gives any agent entering the project an immediate view of what has been shipped, in which version, to which channel — without scanning `Outputs/`.

---

## Acceptance Gates

| Gate | Condition |
|------|-----------|
| Generation | `series_registry.json` and `PIPELINE_STATE.json` exist |
| Validation pass | Zero mandatory artifacts missing for completed stages |
| Health GREEN | Documentation health score >= 90 |
| Handoff ready | Ledger regenerated after latest session work |

---

## Documentation Cascade Writes

| File | When written |
|------|-------------|
| `ANU_LEDGER.json` | After every pipeline stage advance, before every handoff |
| Mirror in `reports/` | Simultaneously with canonical copy |
| Console report | On `/anu-ledger status` or `--report` flag |

---

## Integration with Anu Framework

| Upstream Skill | Input Artifact | This Skill Uses It For |
|----------------|----------------|------------------------|
| **Anu Build** | Stage advance events | Trigger for Ledger regeneration |
| **Anu Ingestion** | `series_registry.json` | Series list and structure |
| **Anu Review** | D12 Documentation dimension | Uses Ledger coverage percentages |
| **Anu Research** | `S###_research.json` | Tracks research JSON existence per series |
| **Anu Extension** | EPRs | Tracks EPR existence for extended series |
| **Anu Replicator** | `replicate.py --ledger` | Regenerates after pipeline runs |
| **Anu Chopped** | Chopped CSVs | Tracks catalog freshness |
| **Anu Publish / Drive / Archive** | Distribution events | Records shipped packages in `distribution` block |
| **Anu Doctor** | Sibling | Ledger inventories *project* artifacts; Doctor inventories *framework* consistency |

---

## Anti-Patterns

- **DO NOT** manually edit `ANU_LEDGER.json` — it is always regenerated from the filesystem
- **DO NOT** skip Ledger regeneration after a pipeline stage advance — downstream skills depend on current state
- **DO NOT** use stale Ledger data for anu-review D12 scoring — regenerate first
- **DO NOT** rely on the Ledger mirror in `reports/` as the canonical copy — always read from `Technical/ANU_LEDGER.json`
- **DO NOT** treat Ledger action items as optional — they represent real gaps that affect project health

---

## Data Repository Integration

Ledger manifests inventory every `Inputs/data-repository/[SOURCE]/` checkout with: source_id, repository_version, checkout_date, file_count, expiry_status. Generated by walking `Inputs/data-repository/`.

## Version History

- **v1.0** (March 2026) — Initial release
- **v1.1** (March 2026) — Documented tier-aware scoring for Tier 2 series; split artifact types table into Tier 1 and Tier 2; added tier-aware health score adjustment
- **v2.0** (March 2026) — Generalized: replaced the reference project-specific schema example with generic placeholders; removed stale project-specific notes
- **v2.1** (March 2026) — Minor refinements
- **v2.2** (April 2026) — Added tracking for v6.0 artifacts: V## validation scripts, M## manual adjustment scripts, E## exploration scripts, DECISION_LOG.md, ASSUMPTIONS.md, provenance_index.json, VALIDATION_REPORT.json, ADJUSTMENT_MANIFEST.json
- **v3.0** (May 2026) — Rewritten to v12.0 common template. Added stage position, cascade writes, acceptance gates, anti-patterns sections. Updated `requires` to `anu-ingestion` only. Updated `part-of` to Anu Framework v12.0.

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.
- [`SERIES_REGISTRY_SCHEMA.md`](../../docs/SERIES_REGISTRY_SCHEMA.md) — the formal `series_registry.json` schema.

---

*Part of the Anu Framework v12.4 — Project Documentation Manifest*
