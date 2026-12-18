---
name: anu-research
description: "Systematically mine every quote, reference, footnote, methodology description, and piece of information relevant to constructing a particular data series. Includes an agent-executed port procedure for migrating predecessor research JSONs under a new ID scheme. Stage 1 of the Anu Framework pipeline; writes STEP_LOG, NARRATIVE, and LEDGER patches on every action."
metadata:
  version: "3.1"
  when-to-use: "Agent needs to mine a Knowledge Base for quotes, methodology, footnotes, or research context before constructing a data series; OR port research JSONs from a predecessor project under a new ID scheme."
  search-hints: "research mine quotes methodology footnote knowledge base series dossier port predecessor migrate"
  argument-hint: "[action] [series_id]"
  requires: none
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Bash, Glob, Grep, Edit
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Both compact and full verbatim_quote entries must satisfy the original-source and independent-verifier quote contract. Compact content is not a quotation merely because it exists. SID migration changes structured identifiers only; preserve quotation/source bytes and reverify any changed evidence. Pipeline-derived values cannot serve as independent anchors. Research-only work may precede adequacy; construction may not bypass its gate.

# Anu Research v3.1

## Stage Position

Stage 1 — RESEARCH

---

Before constructing or extending any data series, an agent must deeply understand what the original author did. This skill produces a structured `S###_research.json` dossier capturing direct quotes, appendix methodology descriptions, footnote citations, figure context, data caveats, reindexing notes, splicing notes, and cross-references. The research dossier is the foundation for all downstream outputs.

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| KB chapter files | `Inputs/KB/ch##_topic.md` | Yes |
| KB appendix files | `Inputs/KB/ch18_appendices.md` | Yes |
| KB methodology summary | `Inputs/KB/appendix_methodology_summary.json` | Yes |
| Series ID assignment | `series_registry.json` or Chopped CSV README | Yes |
| Chopped CSV for series | Project Chopped directory | Yes |
| Adequacy report | `Technical/docs/chapters/CH{N}_ADEQUACY_REPORT.json` | Recommended |
| Crosswalk CSV (port only) | `MIGRATION/crosswalk.csv` | Port procedure only |
| Predecessor research JSONs (port only) | `Inputs/Salvaged/<predecessor>/research/*.json` | Port procedure only |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Research dossier | `Technical/research/S###_research.json` | JSON |
| Workbook anchor blocks (when author workbooks exist) | project-chosen, e.g. `Technical/research/ANCHOR_BLOCKS.json` + a checks file | JSON |
| Porting log (port only) | `MIGRATION/PORTING_LOG.md` | Markdown |

### Research JSON Schema — Full Format

The v2.0 schema adds `entry_id`, `subseries_affected`, `confidence`, `source_refs`, and `kb_reference` fields to each entry. These fields enable cross-referencing with the SourceReference system in `series_registry.json` and the provenance index.

```json
{
  "series_id": "S001",
  "series_name": "US Industrial Production Index",
  "chapter": 2,
  "figures": ["Fig2.1"],
  "research_date": "2026-03-07",
  "researcher": "agent",
  "kb_sources_searched": [
    "ch02_turbulent_trends.md",
    "ch18_appendices.md",
    "appendix_methodology_summary.json"
  ],
  "entries": [
    {
      "entry_id": "R001",
      "type": "methodology_description",
      "source_location": "Appendix 2, p. 843",
      "quote": "The industrial production index is constructed from...",
      "relevance": "primary_construction",
      "subseries_affected": ["S001-A", "S001-B", "S001-C", "S001-D"],
      "confidence": "exact_quote",
      "source_refs": ["SRC-BEA-LTEG", "SRC-FRB-INDPRO"],
      "kb_reference": "ch02_turbulent_trends.md#section-industrial-production"
    }
  ],
  "citations": [
    {
      "citation_id": "C001",
      "full_citation": "Bureau of Economic Analysis, Long Term Economic Growth, 1860-1970, Table A-15, p.185",
      "short_cite": "BEA LTEG 1966, TA15",
      "subseries": ["S001-A"],
      "type": "primary_source"
    }
  ],
  "methodology_summary": "The author constructs the series by splicing two industrial production indices...",
  "known_issues": [],
  "cross_references": ["S007 (uses same BEA LTEG source for manufacturing)"],
  "adequacy_refs": {
    "L1_kb_pages": ["page_120_methodology.md", "page_310_table_E2.csv"],
    "L3_data_sources": ["BEA NIPA Table 6.2D", "BEA LTEG Table A-15"],
    "L5_validation": ["Mohun_2013_exploitation_rates.csv"]
  }
}
```

### v2.0 Entry Fields (Full Format)

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `entry_id` | string | Yes | Unique ID within the file (R001, R002, ...) |
| `type` | string | Yes | Entry classification (see entry type table below) |
| `source_location` | string | Yes | Page/section reference in KB |
| `quote` | string | Yes (may be `""`) | **Verbatim only**: the exact printed words, re-read from the page text layer or page image. Empty when the entry is a paraphrase or inference |
| `paraphrase` | string | When `confidence` ≠ `exact_quote` | The agent's restatement. A paraphrase never goes in `quote` (v12.4) |
| `relevance` | string | Yes | How this relates to construction |
| `subseries_affected` | array | Yes (v2.0) | Which subseries IDs this finding impacts |
| `confidence` | string | Yes (v2.0) | `exact_quote` (requires a non-empty `quote`), `paraphrase`, or `inference` (text in `paraphrase`) |
| `source_refs` | array | New (v2.0) | SourceReference IDs from `series_registry.json` sources block (e.g., `["SRC-BEA-LTEG"]`) |
| `kb_reference` | string | New (v2.0) | Path to the KB file and section where this finding originates |
| `quote_source` | string | With a `quote` (v12.4) | The file the quote was re-read from: a PDF (page text layer) or a declared verbatim page file. **Never an agent-written KB digest** (`FULL_TEXT*`, summaries, syntheses) |
| `verbatim_check` | bool | Optional | `true` asserts a second read confirmed the quote verbatim. **`true` requires `verifier`, `locator` and `checked_utc`**; a flag without its evidence is a defect |
| `verifier` / `locator` / `checked_utc` | string | With `verbatim_check: true` | Who re-read it (not the entry's author); `pdf_page=N` (or page image id); ISO-8601 UTC time of the re-read |

### Entry Types

| Type | Description |
|------|-------------|
| `methodology_description` | How the series was constructed |
| `source_citation` | Citation of an original data source |
| `figure_context` | How the series appears in a figure or narrative |
| `data_caveat` | Known limitations, adjustments, or warnings |
| `reindexing_note` | Why/how a base year change was made |
| `splicing_note` | How two series were combined |
| `units_note` | Unit definitions, conversions, or clarifications |
| `cross_reference` | Reference to another series sharing sources |
| `errata` | Known errors or corrections |

### Confidence Levels

| Confidence | Meaning |
|------------|---------|
| `exact_quote` | Verbatim text from the source, in `quote` |
| `paraphrase` | Faithful restatement of the source, in `paraphrase` (never in `quote`) |
| `inference` | Deduced from context, not explicitly stated, in `paraphrase` |

### Research JSON Schema — Compact Format

When creating research files for many series in a chapter simultaneously, a streamlined entry format is acceptable.

```json
{
  "series_id": "S034",
  "series_name": "US Industry Average Rates of Profit",
  "chapter": 7,
  "figures": ["Fig7.15"],
  "research_date": "2026-03-06",
  "researcher": "agent",
  "kb_sources_searched": ["ch07_real_competition.md", "ch18_appendices.md"],
  "entries": [
    {
      "entry_type": "methodology_description",
      "content": "Average rate of profit for 30 competitive US industries...",
      "source_ref": "Appendix 7.1, section III (Author 2008)"
    },
    {
      "entry_type": "source_citation",
      "content": "BEA GDP-by-Industry tables (NAICS) 1987-2005...",
      "source_ref": "BEA NIPA, Wealth Tables"
    }
  ],
  "citations": [
    {
      "id": "Author_2008",
      "full": "Author, Anwar. 2008. 'Competition and Industrial Rates of Return.'"
    }
  ],
  "methodology_summary": "S034 computes the cross-sectional average ROP...",
  "known_issues": ["Data only covers 1987-2005"],
  "cross_references": ["Appendix7_ropdataUSind.csv (S217)"],
  "adequacy_refs": {
    "L1_kb_pages": ["ch07_real_competition.md", "ch18_appendices.md"],
    "L3_data_sources": ["BEA GDP-by-Industry NAICS tables"],
    "L5_validation": []
  }
}
```

Compact `content` is **paraphrase by definition**. A compact entry that carries verbatim words must also carry the full-format `quote`, `quote_source` and `locator` fields; `content` is never cited as a quotation. Compact entries use `entry_type`/`content`/`source_ref` instead of `entry_id`/`type`/`source_location`/`quote`/`relevance`/`subseries_affected`/`confidence`. Compact citations use `id`/`full` instead of `citation_id`/`full_citation`/`short_cite`/`subseries`/`type`. Both formats are valid and consumed correctly by downstream outputs.

### adequacy_refs Field

The optional `adequacy_refs` object traces research findings back to adequacy-verified sources across three layers:

- **L1_kb_pages**: KB files that were the primary sources for this research (links to Adequacy Layer 1)
- **L3_data_sources**: Raw data sources identified for construction/extension (links to Adequacy Layer 3)
- **L5_validation**: External validation datasets identified for this series (links to Adequacy Layer 5)

This field is populated during research and later cross-checked by Anu Review to verify that all adequacy-identified sources were actually used.

### Quote Contract (v12.4)

Research JSONs feed every quotation a project later prints, so the quote contract starts here. `scripts/validate_research_quotes.py <file|dir>` checks it (exit 1 on any failure; prints `files=<n> failures=<n>`):

| Rule | Check |
|---|---|
| RQ1 | `quote` is verbatim only. An entry with `confidence: paraphrase`/`inference` and a non-empty `quote` FAILs; its text belongs in `paraphrase` |
| RQ2 | `verbatim_check: true` requires non-empty `verifier`, `locator` and an ISO-8601 UTC `checked_utc`. A verbatim flag set without a recorded re-read is how fabricated "verified" quotes enter a project |
| RQ3 | An agent-written KB digest is never a quote source. A `quote` whose `quote_source` (or `kb_reference`) names `FULL_TEXT*`, `*summary*`, `*digest*` or `*synthesis*` FAILs. Re-read the page text layer (PyMuPDF `page.get_text()`) or the page image |
| RQ4 | `confidence: exact_quote` requires a non-empty `quote` |

Rules the script cannot see: consolidated KB text files can embed stale or fabricated chunks. Sweep a consolidated file against its shards before trusting it, and never quote from it. On table and concordance pages the text layer can be offset vertically, so adjudicate those pages on the image. A quote that later reaches a document is copied into the project QUOTE_LEDGER and gated by anu-docs DOC12 — a script shipped by anu-docs, not by this skill (`anu-docs/scripts/check_quotes.py`).

### Workbook Anchors (v12.4)

When research identifies author-supplied workbook cells as validation anchors, each anchor is keyed **`workbook!sheet!column!year`**, where `column` is the header TEXT the author wrote. `scripts/workbook_anchor.py` (`resolve()`, `assert_distinct_columns()`) is the generic reference implementation for sheets whose years run down a column:

1. **By name, never by fit.** The variable column is found by exact header text only. A generator that cannot find the named column FAILs and lists the headers the sheet carries. It never falls back to the column whose values fit.
2. **Case-sensitive keys.** Only whitespace is normalised (runs → one space, NBSP → space). `wage share` ≠ `Wage Share`, and the sheet name is matched the same way.
3. **Governing year column by row alignment.** Among the columns that carry a run of year cells, the governing one is the column whose year rows coincide with the most non-empty numeric rows of the variable. Ties go to the nearest year column on the left. Never guess "the first numeric column" or "the nearest column": a monthly date line beside an annual table will otherwise collapse the axis. A pin (`year_column="B"`) must itself be a year column.
4. **Ambiguity is refused.** A header that heads two columns needs a pinned header cell, and that cell must still carry the text. Stacked blocks with identical headers are told apart by the author's block title, never by position.
5. **Duplicate years that disagree are excluded, never averaged.** Record the workbook's sha256 and the read time with every block.
6. **Exact-name matching cannot refuse a swap onto another real header.** Also run the two-legs-one-column guard (`assert_distinct_columns`). Compare every anchor against the shipped value of the same leg in a separate checks file, and read that file, not only the generator's exit code.
7. **Anchors produced by the pipeline itself are tautological.** A `reference_values` block copied from pipeline output validates nothing (`anchor_class: tautological`). Score it at anu-adequacy L5 as 0.

### Programmatic Incorporation

The `S###_research.json` is consumed by every downstream output:

| Output | How Research is Used |
|--------|---------------------|
| **Anu Extenbook** | "Research" sheet: one row per entry with columns entry_id, type, source_location, quote, subseries_affected |
| **Anu Chopped CSV** | Row 1 metadata: methodology_summary appended to source description |
| **Anu Visualize (Dash)** | "Research Notes" panel: filterable table of all entries for selected series |
| **Anu Replicator** | Console output: prints methodology_summary in series header; P## scripts load research for context |
| **DPR** | Citations section populated from research.json citations array |
| **EPR** | Methodology comparison section references research entries |
| **series_registry.json** | Research file path recorded; entry count tracked |

Template file: `templates/RESEARCH_TEMPLATE.json`

## Commands

| Command | Description |
|---------|-------------|
| `/anu-research mine [series_id]` | Mine KB for all references to a series |
| `/anu-research mine-chapter [chapter]` | Mine KB for all series in a chapter |
| `/anu-research validate [series_id]` | Check research.json completeness |
| `/anu-research summary [series_id]` | Print methodology summary |
| `/anu-research citations [series_id]` | List all citations for a series |
| `/anu-research cross-refs [series_id]` | Find cross-references to other series |

### Mining Workflow

#### Step 0: Verify Adequacy

Before beginning research, check if `Technical/docs/chapters/CH{N}_ADEQUACY_REPORT.json` exists for the chapter. If it exists and `overall_adequacy` is ADEQUATE or EXEMPLARY, proceed. If INSUFFICIENT or BLOCKED, run `/anu-adequacy check [chapter]` first to identify and remediate gaps. If no report exists, warn the user and proceed with research (adequacy can be assessed retroactively).

#### Step 1: Identify the Series

Determine the series ID, chapter, and associated figures. Check the `series_registry.json` if it exists, or the Chopped CSV README.

#### Step 2: Search Knowledge Base

For the given series, systematically search:

1. **Appendix methodology text** — The primary source. Search for the series name, figure number, and data source names. Extract every sentence that describes how the data was constructed.
2. **Chapter body text** — Search for figure references (e.g., "Figure 2.1"), data discussions, and interpretive context.
3. **Footnotes and endnotes** — Search for source citations, data access dates, and methodological notes.
4. **Other chapters** — Search for cross-references where this series or its sources appear in other chapters.
5. **Bibliography** — Identify full citations for all sources mentioned.

#### Step 3: Classify Each Finding

Classify each finding by type using the Entry Types table above. Two entry formats are supported: Full Format (preferred for complex multi-subseries construction) and Compact Format (acceptable for batch creation).

#### Step 4: Record Confidence Level

Assign a confidence level to each entry using the Confidence Levels table above.

#### Step 5: Compile Citations

For each original data source referenced, create a citation entry with:
- `citation_id` (C001, C002, ...)
- `full_citation` (complete bibliographic reference)
- `short_cite` (abbreviated form for inline use)
- `subseries` (which subseries this source feeds)
- `type` (primary_source, secondary_source, methodology_reference)

#### Step 6: Write Methodology Summary

Synthesize all findings into a concise `methodology_summary` paragraph that explains the complete construction in plain language.

#### Step 7: Write S###_research.json

Save the compiled research to `Technical/research/S###_research.json` using one of the supported output formats.

### Port Procedure (agent-executed, no script)

When the agent is rebuilding a predecessor project (`anu-build` mode=rebuild, Wave W.1), the predecessor's per-series research JSONs are often worth salvaging. The framework provides no automated porter — the agent decides per-file what to do.

For each predecessor research JSON in the cohort's scope:

1. **Look up the new SID** in `MIGRATION/crosswalk.csv`. If `new_id` is blank (`deferred` status) or `dropped`, skip this file and note in `MIGRATION/PORTING_LOG.md`.

2. **Decide the port mode** by reading the predecessor's research content:
   - **`verbatim`** — content is accurate, just needs SID find-and-replace. Use when the predecessor's research is high-quality and the new project doesn't change construction substantively.
   - **`rewrite`** — content needs substantive editing (methodology changed, new sources added, errors corrected). Copy the predecessor's JSON as a starting point, then edit.
   - **`re-mine`** — predecessor's research is too sparse, wrong, or built against a different KB. Discard; follow the normal fresh-mine procedure.

3. **For verbatim or rewrite ports**:
   - Read the predecessor JSON
   - Find-and-replace `<old_id>` → `<new_id>` inside the JSON (both as keys and inside content strings)
   - Add to the top-level metadata:
     ```json
     "ported_from": "<old_id>",
     "ported_at": "2026-MM-DD",
     "port_mode": "verbatim" | "rewrite"
     ```
   - Write to `Technical/research/<new_id>_research.json`
   - If `rewrite`: edit the content as needed before saving

4. **For re-mine**: follow the normal mining procedure. Don't reference the predecessor file.

5. **Log every decision** in `MIGRATION/PORTING_LOG.md`:
   ```
   | new_id | old_id | mode | reason |
   |--------|--------|------|--------|
   | S001   | T001   | verbatim | book content unchanged; only SID rewritten |
   | S007   | T007   | rewrite  | predecessor missed Appendix B-3 methodology |
   | S012   | T012   | re-mine  | predecessor research is 80% empty |
   | (drop) | T099   | dropped  | predecessor series not carried into rebuild |
   ```

## Acceptance Gates

### Per-Series Quality Gates

For each `S###_research.json`:

- [ ] At least one `methodology_description` entry exists
- [ ] All original data sources have corresponding `source_citation` entries
- [ ] All figures referencing this series have `figure_context` entries
- [ ] `methodology_summary` accurately describes the full construction
- [ ] `citations` array has full bibliographic info for every source
- [ ] `cross_references` lists all related series
- [ ] `kb_sources_searched` lists all KB files consulted

For full-format entries (preferred when time permits):

- [ ] All reindexing operations have `reindexing_note` entries
- [ ] All splicing operations have `splicing_note` entries
- [ ] `confidence` is set correctly for every entry (prefer `exact_quote`)
- [ ] `subseries_affected` is populated for each entry
- [ ] `scripts/validate_research_quotes.py` reports `failures=0` (quote contract RQ1–RQ4, v12.4; anu-doctor P59)

### Port Completion Gates

- Every confirmed crosswalk row results in either a research JSON at the new SID, or a logged `dropped`/`deferred` decision
- Ported research JSONs have `ported_from`, `ported_at`, `port_mode` metadata
- `MIGRATION/PORTING_LOG.md` accounts for every predecessor research file
- `anu-doctor project` P03 (research-JSON ↔ registry alignment) PASSes after the port + registry update

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every action (mine, validate, port) | `{action, series_id, timestamp, status, entry_count}` |
| `NARRATIVE.md` | Every action | Human-readable summary of what was mined/ported and key findings |
| `ANU_LEDGER.json` | Stage 1 completion for a series/cohort | Patch: `research_coverage` updated for processed series |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Adequacy** (Stage 2) | Downstream — adequacy validates research sufficiency | `S###_research.json` → adequacy assessment |
| **Anu Ingestion** (Stage 3) | Downstream — research is prerequisite for decomposition | `S###_research.json` → decomposition documents, DPRs |
| **Anu Extension** (Stage 4) | Downstream — EPRs reference research entries | `S###_research.json` → methodology comparison in EPRs |
| **Anu Replicator** | Consumer — P## scripts load research for context | `S###_research.json` → console reporter prints methodology summary |
| **Anu Extenbook** | Consumer — Research sheet auto-generated | `S###_research.json` → Research sheet rows |
| **Anu Visualize** | Consumer — Research Notes panel reads entries | `S###_research.json` → filterable research table |
| **Anu Review** | Scorer — D3 Research Coverage dimension | `S###_research.json` → completeness score |
| **Anu Build** | Orchestrator — Research is Stage 1 | Stage gate checked before Stage 2 |

### Pipeline Context

- **Pipeline Stage**: 1 (RESEARCH)
- **Upstream**: KB exists (HDARP extractions, data imports)
- **Downstream**: Stage 2 Adequacy, Stage 3 Ingestion, Stage 4 Extension, Anu Extenbook
- **Key Handoff**: `S###_research.json` consumed by Adequacy (assessment), Ingestion (decompositions, DPRs), Extension (EPRs), Extenbook (Research sheet)

### Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

## Data Repository Integration

Anu Framework treats **the data repository** (`<data-repository>/`) as the workspace's canonical economic data repository. When mining quotes/references/footnotes for a series, cite the data repository sources by their canonical IDs (matches `<data-repository>/` keys: e.g., `FRED`, `BEA`, `WorldBank`, `FAILING_BANKS`, `ALFRED`, `HMDA`, `PHILADELPHIA_FED`, etc.).

In research JSONs, when a source is a the data repository source, include:

```json
{
  "source_type": "data_repository",
  "repository_source_id": "BEA",
  "repository_canonical_path": "<data-repository>/",
  "repository_version_at_research_time": "3.3"
}
```

This makes downstream `anu-adequacy` scoring and `anu-ingestion` loader generation deterministic. See `docs/DATA_REPOSITORY_INTEGRATION_SPECIFICATION.md` for the full cross-workspace contract.

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Approximate what can be extracted directly from HDARP tables | Produces inaccurate data; downstream scripts inherit the error |
| 2 | Read only narrative summaries when annual data tables exist in KB chunks | Misses extractable data; agents later generate synthetic data from summaries |
| 3 | Defer data extraction to a later stage when it is available now | Creates hidden dependency; ingestion assumes research captured all available data |
| 4 | Skip checking HDARP extractions for actual annual data tables | Common failure mode: a complete 28-year annual table exists but is overlooked |
| 5 | Generate synthetic data from summary statistics (mean, range) | Violates data authenticity; `np.random` in construction scripts is always wrong |
| 6 | Proceed with research when adequacy is BLOCKED | Wastes effort on series that cannot be constructed |
| 7 | Omit `methodology_summary` or leave it generic | Every downstream consumer (Chopped, Extenbook, Replicator) depends on it |
| 8 | Use `inference` confidence when `exact_quote` is available | Degrades provenance quality; prefer verbatim text |
| 9 | Skip cross-reference discovery | Hides shared-source relationships between series |
| 10 | Port predecessor research without logging the decision | Breaks audit trail; `MIGRATION/PORTING_LOG.md` must account for every file |
| 11 | Put a paraphrase in `quote`, or set `verbatim_check: true` without `verifier`/`locator`/`checked_utc` | Paraphrase later printed inside quotation marks; unverifiable "verified" quotes (RQ1/RQ2) |
| 12 | Quote from an agent-written KB digest (`FULL_TEXT*`, summaries) | Digest wording presented as the author's; RQ3 and DOC12 FAIL |
| 13 | Key a workbook anchor by column position or best value fit, or match headers case-insensitively | A misread or swapped column validates the pipeline against itself |

## Version History

- **v1.0** (March 2026) — Initial release
- **v1.1** (March 2026) — Added compact entry format as valid alternative; updated quality checklist for both formats; updated template to use compact format
- **v1.2** (March 2026) — Generalized: replaced project-specific methodology text with generic terms; labeled the reference project examples
- **v1.3** (March 2026) — Added adequacy_refs field for traceability to adequacy-verified sources
- **v2.0** (April 2026) — research.json v2.0 schema: added entry_id, subseries_affected, confidence as required fields in full format; added source_refs (links to SourceReference system in series_registry.json) and kb_reference fields; v2.0 entry fields table
- **v2.1** (May 2026) — Documented the port procedure (agent-executed): given a predecessor project's research JSONs and a crosswalk CSV, the agent copies each to its new SID, find-and-replaces old SID references, adds ported_from/ported_at metadata, and logs in PORTING_LOG.md. Used by `anu-build` mode=rebuild, Wave W.1.
- **v3.0** (May 2026) — Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 1 — RESEARCH), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. Renumbered pipeline stage references to v12.0 scheme. All substantive content preserved.
- **v3.1** (2026-09-23, Anu Framework v12.4) — Quote contract. `quote` is now **verbatim only**; paraphrase and inference move to a new `paraphrase` field. `verbatim_check: true` requires `verifier`, `locator` and `checked_utc`. An agent-written KB digest is never a quote source (`quote_source`). New `scripts/validate_research_quotes.py` enforces RQ1–RQ4. Adds a Workbook Anchors section with a generic `scripts/workbook_anchor.py`: `workbook!sheet!column!year` keys by header name, case-sensitive, governing year column by row alignment, ambiguity refused, a two-legs-one-column guard, and pipeline-produced anchors marked tautological. Anti-patterns 11–13. The same rules run in anu-doctor project mode as **P59**.

---

*Part of the Anu Framework v12.4 — Comprehensive Data Construction Framework*
