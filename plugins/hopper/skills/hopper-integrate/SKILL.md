---
name: hopper-integrate
description: Land, tag and catalog a finished Hopper Line v2 knowledge base into a project knowledge base and its ledgers, tagged read_method=Hopper. Use when a Hopper extraction is finished and must be folded into a project folder with provenance sidecars, catalogs, ledger rows and a dated safe package. It does not extract and does not use the GPU.
license: MIT
compatibility: Standard-library Python 3.10 or newer. Works on any folder of Hopper outputs. The ledger step needs a ledger folder set with HOPPER_LEDGER_ROOT.
metadata:
  framework_version: "HL2 1.0"
allowed-tools: Read, Write, Bash, Glob, Grep, Edit
---

# /hopper-integrate: Hopper on-ramp to a knowledge base

The extraction method is published at https://github.com/andenick/hopper-line (`method/`,
`harness/`, `results/`). This skill starts after an extraction exists. It adds sidecars and
catalogs; it never edits the body text, tables, equations or figures that Hopper produced.

This skill pairs with the `kbip` plugin (the method-agnostic knowledge-base integration
pipeline), which it hands off to at the end.

## Usage

```
/hopper-integrate <project> --dry-run        # default
/hopper-integrate <project> --apply
/hopper-integrate <project> --apply --zip
```

`--dry-run` is the default. It still writes the catalogs to the output folder, so give it an
isolated `--out` when you want a scratch preview. Tags, ledger rows and package combine happen
only with `--apply`.

## Paths

Set these once, or pass the flags:

- `HOPPER_PROJECTS_ROOT`: folder holding `<project>/Knowledge_Base` (default `projects`).
- `HOPPER_LEDGER_ROOT`: folder holding the shared ledgers (default `ledgers`).
- `--kb-root` and `--out` override the per-project defaults.

The scripts live in the plugin under `engine/`:
`hopper_integrate.py`, `kbip_backfill.py`, `kbip_catalog.py`, `kbip_ledgers.py`,
`kbip_safepackage.py`, `hopper_to_rdb.py`. All use the standard library only.

## Steps, in order

0. **Land.** If the documents are already under the project's `Knowledge_Base/`, verify that
   each `DOC*` folder has its `manifest.json` and `hdarp/` four-artifact subfolder (the historical
   on-disk name of the four-artifact view). If they are still in the extraction output folder,
   copy them (never move). Never re-extract.
1. **Tag.** `kbip_backfill.py <KB>` writes, per document, `RDB_METADATA.jsonl`, `READ_METHOD.json`,
   a `manifest.read_method` field and a read-method header in each `FULL_TEXT_chunks_*.md`.
   Idempotent and additive. Keep the extraction version recorded in the receipt; do not infer it.
2. **Catalog.** `kbip_catalog.py <KB> <OUT> --batch <ID>` writes the document, table, equation,
   figure, chart-data and classification catalogs and a cross-reference index. Read-only on the KB.
3. **Ledgers.** `kbip_ledgers.py <OUT>/DOCUMENT_AUDIT.csv --project <P> --batch <ID>` is a dry run
   by default; add `--apply` to append. Rows are keyed by source MD5, so a replay adds nothing,
   and each ledger is backed up before it is appended to.
4. **Safe package.** `kbip_safepackage.py <KB> --project <P> [--zip]` runs a per-document gate
   (four artifacts, chunk markers, schema-valid sidecars, read-method present) and combines only
   if the gate passes.
5. **Hand off** to the `kb-integrate-pipeline` skill of the `kbip` plugin with `--engine hopper`.

`hopper_integrate.py` chains steps 1 to 4 with `--dry-run` and `--apply`.

## Rules

- Tag every artifact `read_method=Hopper`. Hopper is its own engine.
- Archive, never delete: land copies, ledgers are backed up, earlier packages are kept.
- Every step is idempotent and keyed by source MD5.
- No models load and no GPU is used in this skill.
- Method details and the evidence behind the extraction are in the public repository above.
