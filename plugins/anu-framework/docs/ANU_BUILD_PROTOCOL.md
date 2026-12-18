# Anu Build Protocol — Multi-Agent Handoff Standard

**Version**: 1.0
**Date**: 2026-05-16
**Location**: `docs/ANU_BUILD_PROTOCOL.md`
**Part of**: Anu Framework v12.0

---

## Purpose

This document defines the formal protocol for multi-agent handoffs during an `anu-build` run. It ensures that any agent — regardless of model, context window, or prior history — can resume a build without information loss.

---

## Core Invariants

1. **Every atomic action produces exactly three writes**: STEP_LOG append, LEDGER patch, NARRATIVE append.
2. **Every stage boundary produces exactly two additional writes**: PIPELINE_STATE advance, Handoff document.
3. **No file is read-write by two skills simultaneously**: each cascade file has exactly one owner.
4. **Construction order is deterministic**: given the same registry, the same topo sort produces the same build order.
5. **State is recoverable from event stream**: STEP_LOG.jsonl is the append-only source of truth; all other state files can be regenerated from it plus the registry.

---

## Agent Session Lifecycle

### Starting a Session

```
1. Read <project>/README.md                      # 30 seconds
2. Read Technical/Build/BUILD_NARRATIVE.md (last 5)     # 30 seconds
3. Read Technical/PIPELINE_STATE.json                    # 10 seconds
4. Read Technical/Build/ANU_BUILD_MANIFEST.json          # 10 seconds
5. Read Technical/ANU_LEDGER.json                        # 10 seconds
6. Read Technical/Build/SUBSERIES_PLAN.json              # 10 seconds
7. Run `/anu-build status`                               # verify understanding
8. Run `/anu-build advance`                              # get next action
```

Total cold-start: ~2 minutes of reading. The agent now knows:
- What the project is (README)
- What happened recently (NARRATIVE)
- Where we are in the pipeline (PIPELINE_STATE)
- What the full plan looks like (MANIFEST)
- Per-series progress (LEDGER)
- What to build next (SUBSERIES_PLAN)

### During a Session

For each action:
1. Execute the skill (anu-research, anu-ingestion, etc.)
2. Verify the output (V03 PASS, artifact exists, etc.)
3. Write the triple: STEP_LOG → LEDGER → NARRATIVE
4. If at a stage boundary: check gate → advance PIPELINE_STATE

### Ending a Session

```
1. Run `/anu-build handoff`
2. This automatically:
   a. Writes a STEP_LOG entry with action=handoff
   b. Writes a NARRATIVE entry summarizing the session
   c. Creates Technical/Handoffs/HANDOFF_YYYYMMDD_HHMMSS.md
```

---

## Documentation Cascade — Detailed Contracts

### STEP_LOG.jsonl

**Owner**: anu-build
**Location**: `Technical/Build/STEP_LOG.jsonl`
**Mutability**: Append-only (never edit or delete lines)

Line schema:
```json
{
  "ts": "2026-05-16T21:30:00+00:00",
  "step_id": "stage5-cohort5A-S607-splice-0042",
  "mode": "resume",
  "stage": 5,
  "cohort": "5A",
  "series": "S607",
  "action": "splice_extension",
  "inputs": ["data/source/book_tables/Table6_3_Extended.csv"],
  "outputs": ["data/final/S607.csv"],
  "doctor_check_ids": ["P02", "P07"],
  "outcome": "pass",
  "artifacts_emitted": ["data/final/S607.csv", "data/intermediate/S607.csv"],
  "notes": "S607-COMBINED spans 1952-2024. NSW turns positive in early 1990s."
}
```

Step ID convention: `stage{N}-cohort{ID}-{series}-{action}-{seq:04d}`

### BUILD_NARRATIVE.md

**Owner**: anu-build
**Location**: `Technical/Build/BUILD_NARRATIVE.md`
**Mutability**: Append-only

Entry format:
```markdown
### [2026-05-16T21:30:00Z] step_id: stage5-cohort5A-S607-splice-0042

Spliced S607 extension data (NSW) from `Table6_3_Extended.csv`. The
extension covers 1990-2024 using the same NIPA methodology as the book
period. S607-COMBINED now spans 1952-2024 with 73 annual observations.
NSW was negative throughout the book period (1952-1989), first turns
positive in 1975 (brief recession spike), then permanently positive in
the early 1990s. By 2024, NSW had risen to +$1.2 trillion. V03 PASS.
```

### ANU_LEDGER.json

**Owner**: anu-ledger (via anu-build orchestration)
**Location**: `Technical/ANU_LEDGER.json`
**Mutability**: Regenerated after every action that changes per-series state

v12.0 per-series entry:
```json
{
  "S607": {
    "research": true,
    "dpr": true,
    "epr": true,
    "loader": true,
    "processor": true,
    "validator": true,
    "chopped": true,
    "extenbook": true,
    "stage": 6,
    "status_enum": "validated_book_and_extension",
    "last_action_at": "2026-05-16T21:30:00Z",
    "last_action_step_id": "stage5-cohort5A-S607-splice-0042",
    "artifact_paths": {
      "research": "research/S607_research.json",
      "dpr": "docs/series/S607_DPR.md",
      "epr": "docs/series/S607_EPR.md",
      "loader": "code/L01_loaders/L01_S607_net_social_wage.py",
      "processor": "code/P02_processors/P02_S607_net_social_wage.py",
      "validator": "code/V03_validators/V03_S607_net_social_wage.py",
      "chopped": "chopped/S607.csv",
      "extenbook": "extenbooks/S607_extenbook.xlsx",
      "intermediate": "data/intermediate/S607.csv",
      "final": "data/final/S607.csv"
    }
  }
}
```

### PIPELINE_STATE.json

**Owner**: anu-build
**Location**: `Technical/PIPELINE_STATE.json`
**Mutability**: Updated at stage boundaries and session boundaries

See `schemas/pipeline_state_v12.schema.json` for the full schema.

---

## Error Recovery

### Agent crashes mid-step
1. STEP_LOG may have a partial last line — the next agent detects this by checking if the last line parses as valid JSON.
2. If invalid, truncate the last line and write a recovery entry.
3. LEDGER and NARRATIVE may be stale — regenerate LEDGER from disk, write a NARRATIVE recovery note.

### Gate failure
1. The gate check identifies which series/artifacts are missing.
2. The agent writes a STEP_LOG entry with `outcome: fail` and the failure details.
3. The agent writes a NARRATIVE entry explaining the failure and the remediation plan.
4. The agent does NOT advance PIPELINE_STATE.

### Rollback
Rolling back a stage is NOT supported via anu-build. If a stage was incorrectly marked complete:
1. Manually edit PIPELINE_STATE.json to set the stage status back to `in_progress`.
2. Write a STEP_LOG entry explaining the rollback.
3. Re-run the gate check.

---

## Concurrency

- **Within a stage**: Series within the same topo layer can be processed in parallel by different agents, provided each agent claims series via STEP_LOG (first-writer-wins).
- **Across stages**: Stages are strictly sequential. No two stages run simultaneously.
- **Floating skills**: Can run concurrently with any stage, provided they don't modify cascade files.

---

*Part of the Anu Framework v12.0 — see `anu-build/SKILL.md`*
