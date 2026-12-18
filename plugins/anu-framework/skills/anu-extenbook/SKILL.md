---
name: anu-extenbook
description: "Human-readable Excel workbook format with 4 sheets (Data, Provenance, Research, Construction). Registry-driven with correct year formatting, reindex markers, and color coding. Each workbook is a complete, self-contained visualization of a single series' data construction. Stage 6b of the Anu Framework pipeline; writes STEP_LOG, NARRATIVE, and LEDGER patches on every action."
metadata:
  version: "4.0"
  when-to-use: "User needs to create or audit 4-sheet Excel workbooks with Data, Provenance, Research, and Construction sheets for a data series."
  search-hints: "extenbook excel workbook sheets data provenance research construction series visualization"
  argument-hint: "[action] [series_id]"
  requires: anu-ingestion, anu-research
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

The canonical Anu workbook is an explicit exception to ad-hoc one-sheet-per-file rules: required Data, Provenance, Research and Construction sheets, optionally Validation as a fifth. Review is floating; visualization is Stage 7. Row 0 in writer examples means zero-based indexing, physical Excel row 1. Filename examples are not proof of a producer contract: resolve the actual configured producer basename and downstream links together; the missing canonical writer in this skill leaves cross-project basename standardization unresolved.

# Anu Extenbook v4.0

**Stage 6b — OUTPUT**

Generate **series-level Excel workbooks** that expose every subcomponent, transformation, and provenance detail of a data series. Each workbook is a complete, self-contained visualization of data construction.

### Key Differentiators

| Aspect | Previous Extenbooks | Anu Extenbooks |
|--------|---------------------|----------------|
| Unit | Chapter or Figure | **Series** |
| Data Content | Limited or none | **All subcomponents visible** |
| Transformations | Described in text | **Visible as columns** |
| Splice Points | Documented | **Visible in data rows** |
| Provenance | Separate files | **Integrated Sheet 2** |

## Stage Position

Stage 6b — OUTPUT

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| Series registry | `series_registry.json` | Yes |
| Data Provenance Record | `Technical/docs/series/S###_DPR.md` | Yes |
| Extension Provenance Record | `Technical/docs/series/S###_EPR.md` | If series is extended |
| Research dossier | `S###_research.json` | Yes |
| Subsource data | From P## processing (in-memory or `data/final-data/`) | Yes |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Extenbook workbook | `data/final-data/extenbooks/S###_extenbook.xlsx` | Excel (4 sheets) |

### File Naming Convention

```
S###_extenbook.xlsx
```

Examples: `S001_extenbook.xlsx`, `S013_extenbook.xlsx`, `S047_extenbook.xlsx`

## Commands

| Command | Description |
|---------|-------------|
| `/anu-extenbook generate [series_id]` | Generate Extenbook for a single series |
| `/anu-extenbook generate-all [chapter]` | Generate Extenbooks for all series in a chapter |
| `/anu-extenbook validate [series_id]` | Validate an existing Extenbook against registry and DPR |
| `/anu-extenbook regenerate [series_id]` | Regenerate from `replicate.py --series S###` |

### Workflow

1. **Verify Prerequisites**: Check `S###_DPR.md`, `S###_EPR.md` (if extended), `S###_research.json`, and registry entry exist
2. **Generate Extenbook**: Auto-generated by P## processing scripts via `extenbook_writer.py`, or regenerated via `python replicate.py --series S###`
3. **Review Output**: Open `data/final-data/extenbooks/S###_extenbook.xlsx` and verify all subsources, splice points, and final series
4. **Validate Against Original**: Compare with Chopped CSV source

---

## Workbook Structure

### Sheet 1: Data

**Purpose**: Show all subcomponents and transformations laid out plain.

| Row | Content |
|-----|---------|
| 0 | Metadata (column-specific source citations) |
| 1 | Headers (subsource IDs and descriptions) |
| 2+ | Data (year-indexed values) |

**Columns**:

| Column | Content | Color |
|--------|---------|-------|
| A | Year | White |
| B-N | Subsources (S###A, S###B, etc.) | Light Yellow (original) / Light Blue (extension) |
| O+ | Transformations (Rebased, Spliced) | Light Orange |
| Last | FINAL (extended series) | Light Green |

**Visual Indicators**:
- Splice years: Yellow row background
- Empty cells (NaN): Light gray
- Active ranges: Column-specific coloring

### Sheet 2: Provenance

**Purpose**: Complete DPR/EPR documentation in structured format.

| Rows | Section | Content |
|------|---------|---------|
| 1-3 | Series Overview | ID, Title, Chapter, Figures, Period, Status |
| 5-12 | Theoretical Context | Author quotes, relevance |
| 14-25 | Subsources | Table with ID, Source, Period, API, Quality |
| 27-40 | Transformation Chain | Step, Operation, Formula, Input, Output |
| 42-55 | Extension Details | Sources, Splice Method, Transition Metrics |
| 57-65 | Validation | Range checks, correlations, test results |
| 67-75 | Certification | Faithfulness score, status, notes |
| 77-85 | Divergences | ADR entries affecting this series |
| 87-95 | References | DPR, EPR, data file locations |

### Sheet 3: Research

**Purpose**: One row per research entry from `S###_research.json`.

Columns: entry_id, type, source_location, quote, subseries_affected

### Sheet 4: Construction

**Purpose**: Step-by-step construction from registry.

Columns: step number, operation, inputs, outputs (derived from `series_registry.json` construction array)

---

## Year Formatting

Years MUST be formatted as integers (2013), not as decimals (2,013.00). The Extenbook writer enforces integer formatting on the Year column.

## Column Header Notation

For reindexed subseries, headers display: `S001-B [R:1958]` meaning "reindexed to 1958=100". Non-reindexed headers are plain: `S001-A`.

## Color Coding Standard

| Element | Hex Color | Usage |
|---------|-----------|-------|
| Header Row | #4472C4 | Column headers (Row 1) |
| Metadata Row | #D9E2F3 | Row 0 metadata |
| Subsource Original | #FFF2CC | Author's original subsources |
| Subsource Extension | #E6F2FF | API extension data |
| Transformation | #FCE4D6 | Intermediate calculations |
| Final Series | #E6FFE6 | Final spliced series |
| Splice Row | #FFFF00 | Splice point highlight |
| NaN/Empty | #F2F2F2 | Inactive ranges |

Cell background colors match the `color` field from `series_registry.json` for each subseries for visual consistency between Extenbook and visualization apps.

---

## Registry-Driven Generation

The Extenbook writer (`lib/formats/extenbook_writer.py` in the Replicator) reads `series_registry.json` and `S###_research.json` to auto-generate all four sheets. No manual formatting required.

---

## Templates

Templates location: `skills/anu-extenbook/templates/`

- `EXTENBOOK_DATA_TEMPLATE.md` — Sheet 1 structure guide
- `EXTENBOOK_PROVENANCE_TEMPLATE.md` — Sheet 2 structure guide

---

## Troubleshooting

### Missing Subsource Data

```
Error: Subsource S###A not found in absorbed database
```

**Solution**: Run absorption script for the chapter:
```bash
cd Technical/ANU_REPLICATOR
python scripts/utils/absorb.py --chapter ##
```

### DPR/EPR Not Found

```
Error: DPR file not found for S###
```

**Solution**: Create DPR first using Anu Ingestion skill.

### Splice Point Mismatch

If splice point values don't match between subsources:

1. Check transition analysis in EPR
2. Verify splice year is correct
3. Review rebasing methodology

## Acceptance Gates

- [ ] All subsources visible as separate columns in the Data sheet
- [ ] Splice points clearly marked with yellow highlighting
- [ ] Final series matches known values from DPR/EPR
- [ ] Provenance sheet contains complete DPR/EPR information
- [ ] Research sheet has one row per entry from `S###_research.json`
- [ ] Construction sheet accurately reflects `series_registry.json` construction array
- [ ] Color coding applied correctly per standard
- [ ] Year column formatted as integers (not floats or comma-separated)
- [ ] Column headers use `[R:YYYY]` notation for reindexed subseries
- [ ] Links to source files accurate in references section

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every generate or validate action | `{action, series_id, timestamp, status, sheets_written}` |
| `NARRATIVE.md` | Every generate action | Human-readable summary of which Extenbooks were generated and validation status |
| `ANU_LEDGER.json` | Batch generation completion | Patch: `extenbook_coverage` updated for processed series |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Research** (Stage 1) | Upstream — research.json populates the Research sheet | `S###_research.json` → Sheet 3 rows |
| **Anu Ingestion** (Stage 3) | Upstream — registry provides all metadata for Provenance and Construction sheets | `series_registry.json` → Sheets 2, 4 |
| **Anu Replicator** (Stage 5) | Upstream — P## scripts generate Extenbooks via `extenbook_writer.py` | `data_dict` + registry → Excel workbook |
| **Anu Chopped** (Stage 6a) | Peer — Data sheet mirrors Chopped structure with Excel formatting | Chopped column layout → Sheet 1 |
| **Anu Review** (floating audit) | Downstream — D9 Extenbook Quality dimension scores sheet structure and formatting | Extenbook → review score |
| **Anu Visualize** | Peer — complements interactive visualization with spreadsheet format | Same data, different presentation |

### Pipeline Context

- **Pipeline Stage**: 6b (OUTPUT — generation)
- **Upstream**: Stage 5 Replication, Stage 1 Research (research JSONs), Stage 3 Ingestion (DPRs)
- **Downstream**: Floating Review (D9 Extenbook Quality)
- **Adequacy Relevance**: L1 (Source Text) — Extenbook Research sheet draws from KB sources validated by L1
- **Key Handoff**: Standalone deliverable; reviewed by Anu Review D9

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Hand-format Extenbooks instead of using the registry-driven writer | Manual formatting drifts from registry; inconsistent across series |
| 2 | Use float years (2013.0) or comma-separated years (2,013) | Excel displays years incorrectly; downstream parsing breaks |
| 3 | Omit the Research or Construction sheets | Incomplete workbook; reviewers can't trace data provenance |
| 4 | Generate Extenbook before DPR exists | Provenance sheet will be empty; misleadingly "complete" workbook |
| 5 | Skip splice point highlighting | Reviewers can't verify extension transitions; key QA signal lost |
| 6 | Hardcode color values instead of reading from registry `color` field | Visual inconsistency between Extenbook and visualization apps |
| 7 | Create chapter-level Extenbooks instead of series-level | Violates the "one series per workbook" design; defeats subsource visibility |
| 8 | Omit required sheets or add undeclared sheets | Four required sheets; optional fifth Validation is permitted by the canonical Anu exception |

## Data Repository Integration

In the Extenbook's Provenance sheet, record the data repository source ID and the `repository_version` at extraction time. This lets a reader trace each cell back to a hash-stamped the data repository canonical.

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-01-30 | Initial release (2-sheet structure) |
| 2.0 | 2026-03-07 | 4-sheet structure (Research, Construction), year formatting fix, [R:YYYY] headers, registry-driven generation |
| 2.1 | 2026-03-08 | Removed legacy paths; updated to Replicator output paths; fixed troubleshooting references |
| 3.0 | 2026-03-15 | Generalized: removed project-specific hardcoding; replaced with generic terms |
| 3.2 | 2026-04-07 | Version bump for Anu Framework v6.0 compatibility (format unchanged) |
| 4.0 | 2026-05-16 | Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 6b — OUTPUT), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. Renumbered pipeline stage references to v12.0 scheme. All substantive content preserved. |

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

---

*Part of the Anu Framework v12.4 — Comprehensive Data Construction Framework*
