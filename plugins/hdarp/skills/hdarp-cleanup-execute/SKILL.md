---
name: hdarp-cleanup-execute
description: Assess and, only with explicit authorization, remove regenerable chunk PDFs from VERIFIED HDARP batches with catalog sync. Use as the careful, preview-first procedure behind the /hdarp-cleanup command when disk space is short.
metadata:
  framework_version: "6.4"
---

# hdarp-cleanup-execute

## When to use

Use this skill to assess regenerable chunk PDFs in VERIFIED batches. A storage warning is a
reason to inspect. It grants no authority to delete. Start with a read-only preview.

The plugin bundles no cleanup executable. The `/hdarp-cleanup` command carries the catalog
verification and status-update steps; this skill adds the safety procedure around it.

## Procedure

1. Record a baseline: free space on the drive that holds the project, and the size of each
   project's chunk folders (`Technical/HDARP_Processing/<doc>/chunks/`).
2. List candidates read-only. A candidate is a chunk PDF (or the document's preparation
   `manifest.json`) in a batch whose status is VERIFIED in `BATCH_STATE.json`.
3. Apply the knowledge-base gate to every candidate: `Knowledge_Base/<doc>/` must hold a
   confirmed extraction (body text with chunk markers, plus the tables, equations and
   figures content or their explicit "none" markers). If it does not, keep the chunks,
   even when the batch says VERIFIED, because they may be the only copy of the data.
4. Check each proposed target against the approved scope, the VERIFIED batch, the retained
   extraction, the original source PDF and recovery evidence. Hold ambiguous or fuzzy
   matches. If the preview cannot identify the exact set, stop at the estimate.
5. Stop unless the owner has authorized the exact deletion set. Confirm that every current
   file hash still matches the reviewed list and that recovery material exists. Treat
   deletion as destructive: catalog and batch-state backups alone cannot restore removed
   files. If any condition fails, report the hold.
6. After an authorized run, compare actual free space before and after, and confirm that the
   `Knowledge_Base/` size is unchanged and nothing under `Inputs/` was modified.

## Pitfalls

- Size estimates based on a flat per-document heuristic overcount, typically by 3 to 5
  times. Report the bytes actually reclaimed.
- Document names in `BATCH_STATE.json` can carry encoding damage (UTF-8 read as Latin-1), so
  exact name matching fails for non-Latin titles. Use a normalized-name fallback (strip
  punctuation, lowercase, first 50 characters).
- Projects that use a box-state lifecycle instead of `BATCH_STATE.json` are outside the scope
  of `/hdarp-cleanup`. Do not clean them with this procedure.
- Document folders with no matching batch must be skipped: VERIFIED status cannot be
  confirmed for them.
- Never delete `Knowledge_Base/` content or `RDB_METADATA*.jsonl` sidecars. Only chunk PDFs
  and the regenerable preparation manifest may be removed.

## Verification

1. A preview changes no files and reclaims no space.
2. `BATCH_STATE.json` shows the increased archived count and `artifacts_cleaned` flags, with
   timestamped `.bak` backups beside it.
3. `Knowledge_Base/` directory sizes are unchanged before and after.
4. No file under `Inputs/` was modified.
