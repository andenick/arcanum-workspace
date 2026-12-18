---
name: pdf-naming-protocol
description: "Rename a folder of PDFs (or other library files) with messy names to the form `[YYYY] Author - Title.<ext>`. The agent reads the first pages of each file, proposes a name with a confidence level, writes a dry-run plan, applies the renames only after approval, keeps an audit CSV that can reverse every rename, and checks afterwards that nothing was lost. Use when a library holds names such as `652.pdf`, `nd__anon__stem__hash.pdf` or hash-only names and you want readable, consistent filenames."
metadata:
  version: "1.2"
  when-to-use: "A folder of PDFs has unreadable filenames and the user wants them normalized to `[YYYY] Author - Title.<ext>`. Run after the files are in their final folder and before any step where filename readability matters."
  framework_version: "1.0"
allowed-tools: Read, Write, Edit, Bash, Glob, Grep
---

# pdf-naming-protocol: PDF filename normalization

## Invocation

```
/pdf-naming-protocol <folder> [--dry-run] [--scope bulk_only|all]
```

`--dry-run` is the default. Nothing is renamed until the user approves the written plan.

## What it does

For each file in the folder that is in scope:

1. **Scope filter.** Leave alone files that carry an identifier prefix managed by another system (for example a tracking id followed by `__`), and files already in `[YYYY] Author - Title.<ext>` form. This holds in every scope, including `--scope all`. Check every proposed path against these exclusions before any rename.
2. **Read.** Read the first pages (default 3) with your own file-reading tools. For a scanned PDF with no text layer, read the page images. Extract title, author, year and language. Embedded PDF metadata and the old filename are hints only; the title page decides.
3. **Compose.** Build the name from the rules below.
4. **Confidence gate.** If the title page does not give a real title and author, or you cannot compose a name, mark the file `needs_review` and do not rename it.
5. **Plan.** Write the dry-run plan (audit CSV shape below). Stop and show it.
6. **Apply** only after approval, following "Apply, reverse, verify".

## Filename rules (output form)

```
[YYYY] Author - Title.<ext>
```

- `YYYY` is the 4-digit year, or `[nd]` if unknown.
- `Author` is the primary author surname. For 2 authors, join the two surnames with `-`. For 3 or more, use the first surname plus `et al`. An institution is used as the author when it is the author of record. If there is no author, use `anon`.
- `Title` is sentence-cased, at most 10 words, with characters that are illegal in filenames removed, whitespace collapsed and no repeated separators.
- `<ext>` keeps the original extension (.pdf, .html, .xls).

Examples:
- `[1995] Kurz - Theory of Production.pdf`
- `[2011] BLS - PPI Handbook Chapter.pdf`
- `[nd] anon - Annual Report Fragment.pdf`

If two files would receive the same new name, do not overwrite. Mark both `needs_review` and compare them (see "Choosing between candidates").

## Scope: what gets renamed and what is left alone

| Filename pattern | Default scope (`bulk_only`) | `--scope all` |
|---|---|---|
| tracking-id-prefixed names (`<id>__title__source.pdf`) | SKIP | SKIP |
| `[YYYY] Author - Title.pdf` (already normalized) | SKIP | SKIP |
| `[YYYY]__Author__Title__hash.pdf` (legacy bulk) | RENAME | RENAME |
| `nd__anon__<stem>__<hash>.pdf` (poor-metadata bulk) | RENAME | RENAME |
| `<hash>.pdf`, `<digits>.pdf`, anything else | LEAVE | RENAME |

## Choosing between candidates

When you have more than one reading of the same file (for example two independent passes of your own, or two reviewers), decide as follows:

- **Year**: take the majority value. A tie is `needs_review`.
- **Author**: compare as sets of surname tokens; take the set most readings agree on.
- **Title**: compare by word overlap (Jaccard similarity of lower-cased word sets); take the candidate closest to the others.
- **Empirical confidence** = 0.30 x (share of readings agreeing on year) + 0.30 x (share agreeing on author) + 0.40 x (mean title similarity).

Treat confidence of 0.7 or higher with a real title (not a stem, hash or the word "untitled") as production-ready. Anything lower is `needs_review`. With a single reading, you have no empirical confidence: state your own confidence (high, medium or low) in the plan and rename only `high` ones in the first pass; leave the others as `needs_review` for the user.

For a language other than English, keep the title in the original language and give the original script only if the filesystem accepts it.

## Apply, reverse, verify

This skill ships no rename program. You carry out these steps with your own shell and file tools, one file at a time, and you record every step.

1. **Before applying**, confirm the user approved the plan file you wrote. Work only from that file, not from memory.
2. **Record before renaming.** For each file, compute and record its MD5 hash and size, then rename it (a plain move within the same folder, never a copy-and-delete). Refuse to overwrite an existing file.
3. **Log as you go.** Append one row per rename to the audit CSV (shape below), with `action = APPLIED`. Write the CSV by appending only, never rewrite earlier rows. Keep a `.bak` copy of any index or registry file you change.
4. **Repoint references.** If the folder has symbolic links, indexes or a registry listing these files by name, update each to the new name in the same step, and log them.
5. **Reverse.** Any rename can be undone from the audit CSV: move `new_name` back to `old_name`, confirm the MD5 matches the recorded value, and append a row with `action = REVERTED`.
6. **Verify independently.** After the run, do not rely on your own running count. Re-list the folder and check from the audit CSV and the disk alone:
   - every APPLIED row's `new_name` exists and its MD5 equals the recorded MD5;
   - no `old_name` of an APPLIED row still exists;
   - 0 dangling symbolic links and 0 index or registry entries pointing at a missing file;
   - the file count of the folder equals the count before the run (renames never add or remove files);
   - skipped and `needs_review` files are byte-identical in name and hash to before.
   Report the five counts. If any is non-zero or mismatched, stop, report, and revert the affected rows rather than fixing by guesswork.

## Audit CSV shape

One row per file processed, written in the dry run and extended when applied:

`old_name, new_name, md5, size_bytes, year, author, title, language, confidence, decision, action, timestamp`

- `decision`: `rename`, `skip_in_scope_exclusion`, `skip_already_normalized` or `needs_review`.
- `action`: `PROPOSED`, `APPLIED`, `REVERTED` or `NONE`.
- `confidence`: empirical confidence (0 to 1) when you have several readings, otherwise `high`, `medium` or `low`.

## Acceptance criteria

- [ ] Every in-scope file has a `[YYYY] Author - Title.<ext>` filename or is flagged `needs_review`.
- [ ] Tracking-id-prefixed files are unchanged.
- [ ] Every rename appears in the audit CSV with its MD5.
- [ ] Every symbolic link, index entry or registry entry points at the new filename.
- [ ] The independent verification above reports no dangling links, no missing entries and no mismatches.
- [ ] Running the dry run again after applying reports 0 changes (idempotent).

## Idempotency

Re-running on a folder that has already been normalized:
- Files in `[YYYY] Author - Title.<ext>` form are skipped.
- Files renamed in a prior run that still match are skipped.
- New unprocessed files that arrive later are renamed.

## Limits

- Quality depends on what you can read from the title page. Do not guess an author or year from the old filename alone; use `[nd]` or `anon` and record the reason.
- Do not delete originals, and do not rename anything the plan did not list.
- If a step cannot be done safely with the tools you have (no shell, no write access, no hashing), stop after the dry-run plan and say which step is missing.
