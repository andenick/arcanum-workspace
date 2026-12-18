---
description: "HDARP/DARP PDF processing rules (cloud Claude Read-tool pipeline ONLY): chunking, model assignment, content types, Sraffa 4.0 routing. Hopper Line v2 (local VLM, /hopper) is a DISTINCT engine governed separately — see the Hopper Line v2 protocol."
paths:
  - "scripts/**"
  - "HDARP*"
  - "DARP*"
  - "SRAFFA*"
  - "**/*hdarp*"
  - "**/*darp*"
---

# HDARP Processing Rules

**HDARP Framework v6.3**

## Mandatory Chunking
- PDFs >10 pages OR >1MB MUST be chunked before processing (NO EXCEPTIONS)
- One chunk at a time: read ONE chunk, process it, write output, compact if threshold met

## Model Assignment
- Sonnet for DARP processors (cost-efficient, high accuracy)
- Opus for validators (quality assurance requires strongest model)
- Set `model` parameter explicitly in Agent prompts

## Content Types (ALL 4 MANDATORY per chunk)
- Tables: extract to CSV with proper headers (or explicit "no tables" marker file)
- Equations: extract to LaTeX notation (or explicit "no equations" marker file)
- Figures: describe in Markdown with context (or explicit "no figures" marker file)
- Body text: full structured extraction by **agent reading** of the chunk PDF, with chunk boundary
  markers — plus its mandatory Sraffa 4.0 verbatim OCR sibling (see "Hybrid body text = two layers" below)

**ALL 4 types MUST be checked for EVERY chunk.** A chunk processed for body text only is NOT a complete HDARP extraction. The absence of tables/equations/figures must be explicitly confirmed per-chunk, not silently omitted.

**PyMuPDF `page.get_text()` is NOT body text extraction.** It is a preprocessing triage step for Sraffa 4.0 digital page routing. Body text extraction requires agent reading of the chunk PDF with structured output including chunk markers, page references, and quality assessment.

## Hybrid body text = two layers (augmentation, NEVER substitution)

**The H in HDARP and in SPHDARP is Hybrid.** Body text is **two readings of the same pages**, not one:

1. **Agent-read layer — the HDARP body text.** Agent reading of the chunk PDF, written to
   `Knowledge_Base/<doc>/FULL_TEXT_chunks_NNN_NNN.md` with chunk-boundary markers, page references
   and quality assessment. This is the only layer that can be validated as HDARP; the 4-type
   completeness rule, the scrounger ladder and the 27-point rubric all score this layer.
2. **Sraffa 4.0 verbatim layer — the OCR sibling.** A **mandatory end-of-run pass over EVERY
   document**, not a content-filter fallback and not conditional on scan quality. Routed per the
   Sraffa 4.0 Routing section below, executed by `/sraffa-ocr`, and landing in a **separate tree**,
   `Knowledge_Base/_OCR_Only/<short_id>/` — never inside the document's own KB directory, so it can
   never be mistaken for, or validated as, the agent layer.

**One stage, four names — the alias list (introduced here once; this is the canonical section).** The
Sraffa 4.0 verbatim layer above is the single thing the rest of the suite calls, all synonymously:

| name | where it is used |
|---|---|
| **Hybrid Stage 5** — *canonical; prefer this* | lifecycle step 5; `hdarp-wrapup.md`; this rule |
| **`/sraffa-ocr --augment`** = **Mode 4** | `sraffa-ocr.md` — the executable form |
| **content type D2** (the agent layer is **D1**) | `sphdarp.md`'s 4-content-type processor template, and its **Phase 5** |
| **the verbatim sibling** / **the Sraffa 4.0 verbatim layer** | this rule, and prose across the commands |

Grep any one of them to reach every site in the suite. **At each site write the canonical name plus at
most one parenthetical alias** — "Hybrid Stage 5 (D2)" — and never coin a fifth name. None of these is
the scrounger ladder's **L3 OCR rescue**, which is a different thing (see immediately below).

**The augmentation clause — read it against the ANTI-SILENT-DEGRADATION RULE below, which it does not
weaken by one word.** That rule forbids **substitution**: putting a machine text dump *in place of*
agent extraction, labelling it HDARP, and validating it. That prohibition stays absolute. This clause
permits only **augmentation**: running OCR *alongside* an extraction that is already complete, into a
separate tree, under its own labels — adding to what the agent produced and replacing nothing. Three
checkable facts tell them apart:

| | substitution (FORBIDDEN) | augmentation (MANDATORY) |
|---|---|---|
| **when** | instead of agent reading, typically after it failed | after agent extraction is complete |
| **where** | the document's own KB directory, named as HDARP body text | `Knowledge_Base/_OCR_Only/<short_id>/`, its own tree |
| **what it claims** | to BE the extraction | to be a second, verbatim reading of the same pages |

**So:** an OCR layer standing where the agent layer is missing or failed is a substitution and a
violation. An OCR layer standing beside a complete agent layer is the protocol working as named. A
missing OCR sibling makes a document incomplete — it is never a reason to accept a dump instead.

**A third, distinct thing:** the scrounger ladder's **L3 OCR rescue** for individual pages that
exhausted the content-filter ladder is neither of the above — it is a recorded per-page recovery
spliced into the body with `transcription_status: R`. Governed by `docs/rules/sphdarp-scrounger.md`;
do not confuse it with the Hybrid sibling.

## Extraction Modes (v6.2)

Body-text extraction has two modes. Tables/equations/figures are extracted identically in both; only the body-text treatment differs. **Both modes require all 4 content types + chunk-boundary markers.**

- **Verbatim mode** (default for public-domain and technical sources): faithful structured full-text extraction.
- **Analytical-digest mode** (default for **in-copyright trade books**, OR any document where a 5-chunk range would exceed the output budget): a neutral, encyclopedic, **paraphrased** digest of each chunk — summarize arguments, events, data, and themes in your own words. Short genuine quotes only (<~15 words, and only if visible verbatim on the page); **never** fabricate quotes, letters, poems, or anecdotes; paraphrase inflammatory rhetoric in neutral terms. Digest mode simultaneously (a) avoids verbatim reproduction of copyrighted text and (b) keeps output within the token budget.

**Output-token discipline (CRITICAL — mitigates the 32k cap):** the Claude output-token limit is ~32,000 per agent turn; a verbose 5-chunk extraction can exceed it and hard-fail (observed in practice). Therefore every processor MUST keep total output **under ~18,000 tokens** and **write incrementally to disk** chunk-by-chunk (do not hold the whole batch in memory before writing). If a range is too dense to fit, narrow the chunk range, do not truncate silently.

Record the mode used in the per-document detail as `extraction_method` (`verbatim` | `analytical_digest`).

**Modes govern the agent-read layer ONLY.** The Sraffa 4.0 OCR sibling (see "Hybrid body text = two
layers" above) is **always verbatim and never carries an extraction mode** — it is a transcription of
the page, so there is nothing for a mode to select. A document extracted in `analytical_digest` mode
still gets a verbatim sibling; that is the point of the Hybrid.

## Native RDB Enrichment Capture (v6.3 — CRITICAL, added 2026-06-13)

**Why:** downstream database enrichment was re-reading every extracted table to recover
metadata HDARP already had in front of it at read time — wasted compute. From v6.3, HDARP
extraction **captures that metadata natively, as part of the initial read + check + validate**,
into a per-document sidecar that `robert-db-harvest` ingests directly (collapsing the separate
enrich pass to a thin verification). Canonical spec:
`skills/robert-db/docs/NATIVE_ENRICHMENT_CONTRACT.md`.

**The capture rule (every table-producing processor — sphdarp/phdarp/spdarp/pdarp, and sraffa-ocr when it reconstructs a table CSV):** as each table CSV is written,
append ONE JSON line for it to the doc's sidecar
(`Knowledge_Base/<doc>/RDB_METADATA.jsonl`, or `RDB_METADATA_chunks_NNN_NNN.jsonl` for a
chunk-range agent), recording what the agent can honestly assess **from the chunk it is already
reading**:
- `source_relpath` (CSV path relative to project root) + `doc_id` — REQUIRED keys.
- `title_raw` (verbatim, pre-1918 orthography preserved) / `title_translit` / `title_en`,
  `page` + `page_basis`, `units`, `footnotes`, `period_coverage`, `geography`.
- `field_basis{}` for every field present — `from_source` ONLY if visible verbatim in the
  CSV/table-note/chunk body; translations & transliterations are `agent_inferred`; anything not
  visibly present is `null` + `not_captured`. **NOT CAPTURED is first-class; never fabricate.**
- `obs_status` (SDMX code for the SOURCE datum) and `transcription_status` (YOUR read fidelity:
  emit `H`/`L`/`R`/`X`, assessed per table — **do not default to `L`**; `V` is RESERVED for the
  formal audit spot-check and must never be emitted by extraction).
- optional `columns[]`, `taxonomy_suggestions[]`, `concordance_hint`, `quality_observations[]`.

This **annotates the existing Tables content type — it does NOT change the 4-type completeness
rule.** `fullread` (body-only) emits no sidecar. Marker / "NO TABLES" CSVs need no line.

**Size:** one line per table, written incrementally as CSVs are produced (never buffered);
footnotes ≤ ~2000 chars; a dense chunk-range is split into shards, never trimmed of fields.

**Validation severity:** the 4-type completeness rule remains the HARD gate. Missing/incomplete
native metadata is a **WARN-level deduction** (≈ −2/27) recorded in `validation_notes`, never a
hard fail — so legacy/in-flight campaigns are not retroactively failed and can be backfilled by
`enrichhdarp` Type E. See the validator check in `sphdarp.md` Phase 3.25 + `hdarp-wrapup.md` Phase 3.

## Sraffa 4.0 Routing

**What this routing serves:** the **verbatim OCR sibling** of "Hybrid body text = two layers" above
(and, separately, the scrounger ladder's L3 per-page rescue). It never produces the agent-read HDARP
body text.

- Digital pages: PyMuPDF instant extraction
- Scanned pages: EasyOCR GPU with mandatory Agent QA
- QA failures only: escalate to Chandra 2 (NF4 on RTX 3080, 150 DPI)

## Compaction Strategy
- LARGE files (>20 chunks): compact every 3-5 chunks
- SMALL/MEDIUM files: compact every 5-10 chunks
- Emergency compact at 80% context fill

## ANTI-SILENT-DEGRADATION RULE (CRITICAL — added 2026-05-06)

**Background:** A past SPHDARP run silently switched from full agent extraction to a PyMuPDF text dump when agents failed on scanned PDFs. It then validated the text-only output as full HDARP, marked many batches VERIFIED and deleted the chunk PDFs. The result was a set of books with no tables, equations or figure descriptions, while the recorded quality scores claimed near-full marks. The rule below exists to prevent a repeat.

**The Rule:**

1. **NEVER substitute PyMuPDF/fitz `page.get_text()` for SPHDARP agent extraction.** PyMuPDF is a preprocessing step, NOT a replacement for HDARP. If agents fail, diagnose and fix the failure — do not silently downgrade.

2. **NEVER validate output missing content types.** Full HDARP requires ALL 4 types checked per chunk. A FULL_TEXT.md file alone is NOT valid HDARP output.

3. **NEVER mark a batch VERIFIED without confirming all 4 content types were attempted.** The validator must check for CSV_Tables/, equations/, and figures/ directories with real content or explicit "none found" markers.

4. **If agent extraction fails, STOP and report.** Do not switch to bulk text extraction, invent new processing approaches, mark failed batches COMPLETE, or validate batches processed with a non-HDARP method. Report what failed, why, and what the user should do.

5. **If PyMuPDF is used for triage**, label output `PYMUPDF_TEXT_DUMP.md` (NOT `FULL_TEXT.md`), keep batch status PREPARED, and never delete chunk PDFs.

**Violation of this rule is grounds for session termination and full reprocessing.**

## Related: Scrounger Standard

See `docs/rules/sphdarp-scrounger.md` for the full acceptable-outcomes taxonomy and mandatory retry behavior tree. The scrounger standard defines exactly three acceptable non-extraction outcomes (DUPLICATE, CF_EXHAUSTED after full ladder, QUARANTINED) and requires aggressive retry for everything else.

## v6.1 — Mandatory Per-Document Processing Detail (CRITICAL — added 2026-05-25)

Every HDARP/SPHDARP extraction MUST record, and integration MUST aggregate, a per-document processing-detail record. This is not optional metadata — a document is not "complete" until its detail row exists. Required fields per document:

- **Identity & lineage:** `source_md5` (content hash of the source PDF — the universal key), `document_id`, `source_pdf`, `batch_id`.
- **Chunking:** `chunks_split` (how many chunks the PDF was divided into), `chunks_processed`, `chunks_complete`.
- **Content captured (counts, per the 4+ types):** `tables_count`, `equations_count`, `figures_count`, `full_text_bytes`, `full_text_chunks`, `handwriting_count` (if applicable). Absence is recorded as `0`, never omitted.
- **Quality & status:** `quality_score`, `status` (PREPARED/COMPLETE/VERIFIED/…), `process_type`, `process_version` (e.g. `HDARP v6.2`), `pdf_type` (born_digital/scanned/mixed).
- **Provenance:** `preparation_date`, `processing_date`, `completion_date`, `processing_agent`, `validator`, `cf_retry_count`, `output_location` (path to the KB extraction).

Canonical storage: project-level `HDARP_MASTER_CATALOG.csv` + `HDARP_Integration/DOCUMENT_AUDIT.csv` (these already hold most fields), aggregated into the md5-keyed processing log (per PDF and run) and KB catalog (per KB doc, with `source_md5`) of your library. Keep the PDF-to-KB provenance model in your library architecture notes.

## v6.1 — Full-Mirror Library Sync (CRITICAL — added 2026-05-25)

Integration (`/hdarp-integrate`, `hdarp-integrate-pipeline`) robert-sync MUST do BOTH, not just the first:

1. **Mirror** the source PDFs + the KB extraction (standard layout: `<doc>/{FULL_TEXT.md, CSV_Tables/, equations/, figures/}`) + the catalogs into the library. Keep one canonical copy of each PDF per project folder in the library, name files consistently, and key each PDF by its md5 so catalogs tie out. The KB is mirrored to `<library>/<Project>/Knowledge_Base/`. Register the project and its PDFs in the library project and PDF registries.
2. **Merge** the rows of the project into the cross-project catalog indexes of the library, and update the project registry and the library state file.

**Known failure (do not repeat):** a sync can mark a project `synced` in the registry and copy catalogs while silently skipping the index merge, leaving the project absent from cross-project search. After any library sync, verify that the project appears in each cross-project index; never trust the registry alone. The library is the canonical post-extraction home for all future KB work.

<!-- HDARP Framework v6.2: version stamps unified across the command suite; prior stamps retained in history above. -->
<!-- HDARP Framework v6.3 (2026-06-13): added "Native RDB Enrichment Capture" — extraction emits the RDB_METADATA*.jsonl sidecar (see skills/robert-db/docs/NATIVE_ENRICHMENT_CONTRACT.md) so robert-db-harvest ingests honest metadata directly and enrich becomes a verification pass. WARN-severity in validation; 4-type rule unchanged. -->
