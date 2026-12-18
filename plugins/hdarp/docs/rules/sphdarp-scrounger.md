# SPHDARP Scrounger Standard

**HDARP Framework v6.3**

> **Scope**: this standard governs **HDARP / SPHDARP extraction only** (cloud Claude Read-tool pipeline). The DISTINCT `/hopper` skill (Hopper Line v2, the local RTX-5090 VLM engine) has its own failure taxonomy — quarantine / OCR-fallback / multi-model consensus — and is NOT subject to the SPHDARP retry ladder. Never apply this scrounger ladder to Hopper failures; never call Hopper "HDARP".

**Version**: 6.3
**Created**: 2026-05-06
**Triggered by**: a past silent-degradation incident (agent extraction replaced by a text dump) and a closeout review

## Principle

> The SPHDARP protocol is a scrounger. It does not give up. Every chunk in a PREPARED batch gets full 4-type HDARP extraction (body text + tables + equations + figures) unless the content is **provably duplicate** or **exhaustively impossible to extract**. Confusion, unfamiliarity, scan quality, or partial failure are NOT reasons to defer — they are reasons to try harder.

---

## Two different OCRs share one tool — never confuse them

`/sraffa-ocr` serves **two unrelated jobs**. This ladder governs the first and **says nothing about
the second**. Conflating them once left the Hybrid stage unrun on most documents in a wave: every OCR artifact on disk looked like a ladder outcome, so an unrun mandatory stage was
indistinguishable from a corpus that had simply needed no rescue.

| | **L3 CF rescue** (this ladder, rung 3) | **Stage 5 Hybrid** (not this ladder) |
|---|---|---|
| **scope** | individual **pages** that exhausted L1 bisect + L2 scholarly framing | **every document**, whole, including ones that extracted perfectly |
| **trigger** | agent reading of that page **failed** | end of run. No trigger — it is unconditional |
| **invocation** | `/sraffa-ocr --chunks` | `/sraffa-ocr --augment` |
| **lands** | spliced into the chunk-range body file by an agent, with an L3 marker and `transcription_status: R` | `Knowledge_Base/_OCR_Only/<short_id>/`, a separate tree, untouched by the agent layer |
| **means** | a **degraded** outcome — something the agent could not read | the protocol working as named; **its absence is the defect** |
| **validator** | deduct: pages the agent could not read | **do not deduct.** A sibling is expected on every document |

**How a validator tells them apart on disk:** an OCR artifact **inside** a document's KB directory is
an L3 rescue and must carry its marker and `R` status; an OCR artifact in `_OCR_Only/<short_id>/` is
the Stage-5 sibling and is never scored against the agent extraction. An OCR artifact inside a KB
directory *without* an L3 marker is neither — it is the substitution the anti-silent-degradation rule
forbids, and it FAILs.

**Nothing in this section relaxes the ladder.** L1 bisect and L2 scholarly framing are still
mandatory before any page reaches L3; a document already carrying a Stage-5 sibling gets **no**
credit toward the ladder and is not thereby excused from full agent extraction. **A Stage-5 sibling
is never a substitute for a failed agent read.**

**Where each is defined:** the two-layer body-text rule and the augmentation-vs-substitution test are
canonical in `docs/rules/hdarp-processing.md` ("Hybrid body text = two layers"); the lifecycle
position of Stage 5 is in `CLAUDE.md`; the modes are in `commands/sraffa-ocr.md`. Do not
restate any of them here.

---

## Three Acceptable Non-Extraction Outcomes

Only these three outcomes are acceptable reasons for a chunk to not have full HDARP extraction:

### 1. DUPLICATE — Already Extracted Elsewhere
- The exact same content (same PDF, same pages) exists in another batch/wave and has already been fully extracted to the Knowledge Base
- Verified by: MD5 hash match OR manual confirmation that KB already contains this content
- Action: Mark batch DEPRECATED with `reason: "duplicate_of_BATCH_XXXX"`, log in notes
- NOT acceptable: "This looks similar" or "probably the same book" — must be confirmed identical

#### 1a. ROLLING_OVERLAP — splitter-overlap chunk (v6.2)
- A sub-case of DUPLICATE *within a single document*: a prepared chunk whose pages are **wholly contained** in an adjacent chunk that has already been extracted this run (a `/preparehdarp` splitter artifact - seen at chunk boundaries of long books).
- Acceptable resolution: write the chunk-range body file with an **explicit overlap marker** that names the canonical chunk and defers to it (e.g. `<!-- chunk_195: rolling overlap of pp.364-365, extracted in chunk_194 -->`). Do **NOT** re-digest or fabricate net-new content.
- This counts as EXTRACTED (not skipped); the batch proceeds to COMPLETE. The validator treats a documented overlap marker as legitimate (≤1-pt deduction max), NOT as silent degradation.
- NOT acceptable: marking a chunk overlap without confirming page-containment against the adjacent chunk.

### 2. CF_EXHAUSTED — Content Filter After Full Retry Ladder
- The chunk hit content filter AND all three recovery levels were attempted:
  - L1: bisect_chunk() recursively down to single pages (every sub-chunk tried)
  - L2: Single-page Sonnet with scholarly/analytical framing (every failing page tried)
  - L3: If L1+L2 both fail on a specific page, THEN and only then log to ocr_pending_queue
    (the **L3 CF rescue** — `/sraffa-ocr --chunks`. This is NOT the Stage-5 Hybrid pass; see
    "Two different OCRs share one tool" above)
- The bar: a chunk is only CF_EXHAUSTED when every single page in it has been individually attempted with scholarly framing and every one of those pages independently triggered CF
- NOT acceptable: giving up after 1-2 CF hits without bisecting; giving up after bisecting once without trying scholarly framing; deferring the whole batch because some chunks hit CF
- Batch status stays COMPLETE (not DEFERRED_TO_OCR). Only the specific failing pages go to OCR queue. All other pages in the batch must have extraction.

### 3. QUARANTINED — Physically Impossible to Read
- The PDF is genuinely corrupt (0 bytes, unreadable by any tool, crashes PyMuPDF)
- NOT acceptable: "scan quality is poor" — poor scans get EasyOCR/Sraffa 4.0
- NOT acceptable: "Gothic typeface" — try scholarly framing, try OCR, try page-by-page
- NOT acceptable: "too large" — chunk it smaller
- The bar: you cannot open the file at all, or the file contains zero recoverable pixels/text

---

## Everything Else Gets Extracted

| Excuse | Why It's Wrong | What To Do Instead |
|--------|---------------|-------------------|
| "Agent doesn't know what this is" | Confusion is not impossibility | Read it anyway, describe what you see |
| "Scanned/image-heavy" | That's what Sraffa 4.0 is for | Use EasyOCR GPU or vision OCR |
| "Too many pages" | That's what chunking is for | Chunk smaller |
| "Content filter on first try" | That's what the retry ladder is for | Bisect, scholarly framing, page-by-page |
| "Timeout" | That's what bisection is for | Bisect the chunk, retry smaller pieces |
| "PyMuPDF returns no text" | It's a scan, not a failure | Use vision/OCR extraction |
| "This looks like a duplicate" | Confirm it, don't assume it | Check MD5 hash or KB directory before skipping |
| "Low quality scan" | Extract what you can | Use `[UNREADABLE]` markers for genuinely illegible passages, extract everything else |
| "Billing/entitlement error" | Transient, not permanent | Retry after 30s, then 5 min, then queue for next session |
| "MEGA_DOC (>100 chunks)" | Classification is informational only | Process with chunk-range parallelism like any other document |

---

## Mandatory Retry Behavior

When any extraction attempt fails:

```
FAILURE
  |-- Content Filter?
  |     YES -> L1 bisect (recursive to 1 page)
  |             |-- Still CF? -> L2 scholarly framing per page
  |             |                 |-- Still CF? -> L3 log specific pages to OCR queue
  |             |                 '-- Success -> commit output
  |             '-- Success -> commit output
  |     NO  |
  |-- Timeout?
  |     YES -> Bisect chunk, retry smaller pieces
  |             |-- Still timeout? -> Single-page agents
  |             |                     |-- Still timeout? -> Sraffa 4.0 OCR on that page
  |             |                     '-- Success -> commit
  |             '-- Success -> commit
  |     NO  |
  |-- Billing/Entitlement?
  |     YES -> Retry 30s -> Retry 5min -> Queue for next session
  |     NO  |
  |-- API Overload (5xx / overloaded_error)?
  |     YES -> Retry immediately (transient)
  |     NO  |
  |-- Socket close / connection reset / read timeout (transport)?
  |     YES -> Retry immediately (transient); if it recurs, reset batch to PREPARED and retry next round
  |     NO  |
  |-- 1M-context / entitlement gate (model-tier billing wall)?
  |     YES -> Retry 30s -> 5min -> reset to PREPARED, retry next round (NOT CF, NOT quarantine)
  |     NO  |
  |-- File not found / corrupt?
  |     YES -> Check actual filename on disk (naming mismatches are common)
  |             |-- Found under different name? -> Use correct name, retry
  |             '-- Truly missing/corrupt? -> QUARANTINE (only this chunk)
  |     NO  |
  '-- Unknown error -> STOP and report to user. Do NOT silently skip.
```

**None of the transient branches (overload, socket close, 1M-context/billing gate, timeout) are fabrication or method-substitution triggers.** On any transient, retry or reset-to-PREPARED — NEVER generate substitute content from memory and NEVER fall back to a PyMuPDF text dump (see `docs/rules/hdarp-processing.md` anti-silent-degradation rule).

---

## The 4-Type Completeness Rule

Every chunk extraction must produce or explicitly confirm absence of ALL FOUR content types:

1. **Body text** -> `FULL_TEXT_chunks_XXX_YYY.md` with chunk boundary markers
2. **Tables** -> `CSV_Tables/table_XXX_YYY_NN.csv` OR note in body text "No tables present"
3. **Equations** -> `equations/equations_chunks_XXX_YYY.tex` OR note "No equations present"
4. **Figures** -> `figures/figures_chunks_XXX_YYY.md` OR note "No figures present"

A chunk with body text only and no mention of the other three types is INCOMPLETE.

---

## Legacy Status Migration

Batches found in these legacy statuses during any SPHDARP run must be surfaced to the user, not silently skipped:

- `DEFERRED_TO_OCR` -> Alert user: "BATCH_XXXX is in legacy DEFERRED_TO_OCR status. Reset to PREPARED for agent processing?"
- `PARTIAL_DEFERRED` -> Same alert
- `IN_PROGRESS` from a different wave -> Alert user: "BATCH_XXXX is IN_PROGRESS from Wave_XX but current scope is Wave_YY. Process it?"

---

## Validator Scrounger Check

The Opus validator adds one check beyond the existing anti-auto-validation rule:

> "Did this batch go through genuine agent extraction, or was it processed by a non-HDARP method?"

Check: body text files must contain chunk boundary markers (`<!-- chunk NNN -->` or `[CHUNK_NNN_START]`). PyMuPDF text dumps do not contain these markers. If no chunk markers are found, FAIL the validation and reset to PREPARED.

## A missing Stage-5 sibling is NOT a scrounger outcome

A document lacking its mandatory verbatim OCR sibling is **not** DUPLICATE, CF_EXHAUSTED or
QUARANTINED, and its absence never justifies deferring or skipping a chunk. Stage 5 runs **after**
this ladder has finished, over the whole document, and cannot change any extract/defer decision the
ladder makes. Conversely, a present sibling never excuses an incomplete agent extraction. The gate
for the sibling lives in `/hdarp-wrapup`, not here.

## Native RDB metadata is NOT a scrounger outcome (v6.3)

A missing or incomplete `RDB_METADATA*.jsonl` native-enrichment line (HDARP v6.3 — see
`docs/rules/hdarp-processing.md` "Native RDB Enrichment Capture") is **NOT** one of the three
acceptable non-extraction outcomes and does **NOT** justify deferring or skipping a chunk. It is a
**WARN-level validation deduction** only, fixable later by `enrichhdarp` Type E (native-metadata
backfill). The scrounger ladder governs the 4 content types (body/tables/equations/figures); native
metadata rides on the Tables type and never changes a chunk's extract/defer decision.

<!-- HDARP Framework v6.2: version stamps unified across the command suite; prior stamps retained in history above. -->
<!-- HDARP Framework v6.3 (2026-06-13): native RDB metadata capture is WARN-only and not a non-extraction outcome (see hdarp-processing.md). -->
