# Local-Model Enrichment Triage

**Robert Database Framework v1.0 · status: scaffold complete, default OFF, the GPU run is gated on you.**

This routing cuts the biggest Opus-token sink in the Robert DB pipeline
(`robert-db-enrich`). Instead of an Opus subagent drafting metadata for **every**
table, a local model (gemma-4-31B, GBNF-constrained) DRAFTS each table's metadata
**on your own GPU**; a deterministic checker + confidence gate auto-commits the easy
majority as JSONL patches and routes only the low-confidence minority to Opus. The
principle: **"LLM proposes, deterministic checker disposes."**

> The scaffold ships with **no GPU execution**. Everything below the "GPU smoke
> test" line is what **you** run after launching the local server. The harness
> never launches a server, never loads a model, never runs inference.

---

## Files

| File | Role |
|---|---|
| `scripts/triage/rdb_triage_route.py` | **Routing harness** (CPU orchestration). `call_local_model()` is the single GPU seam: a thin POST to a *running* llama-server; `mock_local_model()` is the no-GPU stand-in for `--mock`. |
| `scripts/triage/patch_record.gbnf` | **GBNF grammar** constraining the local draft to ONE PATCH_CONTRACT record, schema-valid by construction (vocab enumerations baked in; `V` un-emittable). |
| `tests/test_triage_route.py` | **CPU dry-run**: proves AUTO vs REVIEW routing, that AUTO patches pass the **real** `rdb_merge_patches.validate_line`/`merge_line`, and that the flag defaults OFF. |
| `docs/CONFIG_SPEC.md` | documents the `kb.enrich_triage` config block (default OFF). |
| `docs/LOCAL_TRIAGE.md` | this file. |

Nothing in the existing engine (`rdb_merge_patches.py`, `rdb_harvest.py`,
`rdb_lib.py`, schema) is changed by the triage scaffold. The PATCH_CONTRACT is
preserved verbatim: the harness emits exactly the same JSONL the Opus subagents
emit, and the **same merger** consumes it.

---

## The flag / mode

- **Config key:** `kb.enrich_triage.mode` in `robertdb_config.json`.
- **Values:** `off` (DEFAULT) · `draft`.
- **Default OFF** means the Opus-subagent enrichment path is unchanged; this
  scaffold is inert until a project opts in. `--mock` is always allowed (it is a
  CPU test that writes nothing to the DB).

---

## How routing works (per table)

1. **Context load (CPU, read-only):** the harness reads the table's CSV header +
   the matching chunk body text (`FULL_TEXT*.md` / `Text/*.md`). No DB writes: it
   opens `robertdb.sqlite` read-only just to SELECT pending tables + relpaths.
2. **Local draft (GPU seam):** `call_local_model()` POSTs the drafting prompt +
   the GBNF grammar to the running llama-server. The grammar guarantees the reply is
   one contract-shaped JSON object with only in-vocab values. **The model never emits
   `table_uid`/`doc_id`/`run_id`**: the harness injects those deterministically,
   removing the worst hallucination surface (a wrong uid).
3. **Deterministic check:** `check_draft()` re-validates shape + vocab (a cheap
   mirror of the merger). Any structural problem means REVIEW, never a crash.
4. **Confidence gate:** `gate()` decides AUTO vs REVIEW (policy below).
5. **Emit:** AUTO writes a PATCH_CONTRACT line in
   `enrichment/patches/<run_id>/<doc_id>.jsonl` (merged by `rdb_merge_patches.py`
   unchanged). REVIEW writes a line in `enrichment/triage/<run_id>/review_queue.jsonl`
   with reasons, for Opus subagents. A `TRIAGE_REPORT.json` summarizes the split.

---

## Confidence gate policy

A draft is **AUTO-accepted** only if ALL hold (else it goes to Opus REVIEW):

| Condition | Default | Rationale |
|---|---|---|
| `enrichment_confidence` >= floor | `high` | the local model's own honesty signal |
| every `from_source` claim is **grounded** (the value's text appears in the provided source) | `on` | catches the costliest error, a fabricated "verbatim" title |
| `transcription_status` not in {R, X} | enforced | hard-to-read tables always get Opus eyes |
| not (recovered-nothing **and** conf < high) | enforced | an all-`not_captured` draft from an unsure model means it could not parse, so review |

Overridable per project under `kb.enrich_triage.gate`. `max_auto_fraction` is
reported (not per-table enforced) so a project can require an Opus spot-check
ratio. The gate is **conservative by design**: it AUTOs the easy majority and
refuses to silently auto-commit a shaky draft. The honesty contract is enforced, not
bypassed: unsure fields become `null`+`not_captured` or `agent_inferred`.

### Provenance tagging (verification_status)

- **AUTO (local)** patches carry `verification_status=auto_local` in
  `quality_observations` (a sidecar the merger preserves to `organize_inbox.jsonl`).
  This distinguishes locally drafted auto rows from Opus-reviewed and human-verified rows.
- **REVIEW** tables are enriched by an Opus subagent exactly as before; their patches
  carry the normal `from_source`/`agent_inferred` bases.
- The local model **can never** claim `transcription_status='V'`: the grammar omits
  it. `V` remains reserved for the formal `robert-db-audit` spot-check, which is the
  ONLY path that lifts an `auto_local` row to verified.

The schema's `xtables.verification_status` enum
(`unverified|spot_checked_ok|spot_checked_issue|human_verified`) is unchanged;
`auto_local` rides in the observations sidecar so no schema migration is needed.
If you want `auto_local` as a first-class enum value, add it to the schema CHECK
and have the merger set it.

---

## CPU dry-run (no GPU; run this to verify the scaffold)

```bash
PYTHONIOENCODING=utf-8 python skills/robert-db/tests/test_triage_route.py
```

Expected:

```
PASS routing: auto=1 review=2 auto_fraction=33%
PASS auto patch shape + provenance stamp
PASS real merger accepts + merges the auto patch (contract preserved)
PASS review queue routes ungrounded + low-conf to Opus with reasons
PASS flag default OFF: live run refused without config opt-in
ALL TRIAGE TESTS PASSED
```

You can also dry-run against a real project DB with the mock model (writes mock
patches you can inspect, harmless to delete):

```bash
PYTHONIOENCODING=utf-8 python skills/robert-db/scripts/triage/rdb_triage_route.py \
    --config <project>/Technical/RobertDB/robertdb_config.json \
    --run-id TRIAGE_MOCK_01 --doc <DOC_ID> --mock --limit 20
```

---

## GPU smoke test + live wiring (you run this; one launch at a time)

> Follow your local llama-server rules: **one** server launch, no blanket
> `taskkill` of llama-server, restart the server every ~200 generations, ensure
> `ctx >= parallel x prompt`. Disable thinking (`reasoning_format:"none"`, already
> set in `call_local_model()`): `<think>` conflicts with grammar-constrained decoding.

**1. Launch the gemma-4-31B server (once):**

```powershell
# adjust the gguf path to your on-disk gemma-4-31B
& "<llama.cpp>\llama-server.exe" `
    -m "<MODELS>\gemma-4-31B-Q4_K_M.gguf" `
    -ngl 99 -c 8192 --parallel 4 --host 127.0.0.1 --port 8080
```

**2. Smoke-test the seam (single table, mock-off):**

```bash
PYTHONIOENCODING=utf-8 python skills/robert-db/scripts/triage/rdb_triage_route.py \
    --config <project>/Technical/RobertDB/robertdb_config.json \
    --run-id TRIAGE_SMOKE_01 --doc <DOC_ID> --endpoint http://localhost:8080 --limit 1
```

This requires `kb.enrich_triage.mode: "draft"` in the config (else it refuses;
that is the default-OFF guard). Confirm `TRIAGE_REPORT.json` shows a clean split
and the AUTO patch validates with the merger dry-run:

```bash
PYTHONIOENCODING=utf-8 python skills/robert-db/scripts/rdb_merge_patches.py \
    --config <project>/Technical/RobertDB/robertdb_config.json \
    --run-id TRIAGE_SMOKE_01 --dry-run
```

**3. Production round:** drop `--limit`, run per document, dry-run-merge, then
merge for real. The Opus REVIEW queue (`review_queue.jsonl`) becomes the input to
the normal `robert-db-enrich` Opus subagent batch, so only those tables cost Opus
tokens.

---

## Expected Opus-token reduction

The Opus cost of `robert-db-enrich` is roughly linear in tables drafted. If the gate
AUTOs a fraction *f* of tables, Opus drafting drops to about `(1 - f)` of the
all-Opus cost plus a small spot-check sample. On large corpora the recovery-pass
tables dominate; the local model's measured drafting quality (gemma-4-31B,
ref_match 0.481, **0% hallucination** on the evaluation set) suggests a conservative
gate can safely AUTO a large share of clean born-digital / single-language tables
while still routing every Cyrillic/scanned/ambiguous table to Opus. **Calibrate
*f* empirically:** run a few hundred tables, have Opus review a stratified sample
of the AUTO bucket, and tighten/loosen the gate from the observed false-AUTO rate
before trusting it at scale. Do **not** assume a number: the honest claim is
"AUTO the high-confidence grounded majority, measure the residual error, expand
coverage as the false-AUTO rate proves low."

---

## Rollback (fully reversible)

1. **Disable:** set `kb.enrich_triage.mode: "off"` (or remove the block). The
   enrich path reverts to Opus-only with zero other change. This alone fully
   neutralizes the feature.
2. **Discard a triage run's output:** delete
   `enrichment/patches/<run_id>/` and `enrichment/triage/<run_id>/`. Nothing else
   references them. If you already merged a run, the merge is **idempotent and
   no-downgrade**: a later Opus enrich run can only upgrade those fields, never be
   blocked by an `agent_inferred`/`auto_local` value. To hard-revert merged rows,
   re-run enrichment for the affected docs (the Opus path overwrites with
   `from_source` where it finds it; no-downgrade protects the good values).
3. **Remove the scaffold entirely:** delete `scripts/triage/`,
   `tests/test_triage_route.py`, and the `kb.enrich_triage` config block. The
   engine is untouched.

---

## Invariants this scaffold preserves

- **Subagents/harness NEVER touch the DB.** The harness opens `robertdb.sqlite`
  read-only and writes only JSONL into `enrichment/`. `rdb_merge_patches.py`
  remains the sole writer.
- **PATCH_CONTRACT verbatim.** Auto patches are validated by the real merger in the
  test; no new merge logic, no schema change.
- **Honesty contract.** `NOT CAPTURED` is first-class; ungrounded `from_source`
  claims are routed to Opus, not silently downgraded; `V` is un-emittable locally.
- **One database per project; no cross-project bleed.** The harness is
  config-driven and project-agnostic like every other engine script.
