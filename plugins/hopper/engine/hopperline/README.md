# hopperline — build spec & module map

Layered, folder-directed local-VLM extraction pipeline ("The Hopper Line").

**Primary deliverable:** `python -m hopperline run <folder>` → intake → assess → dispatch → extract → describe → assemble, over every PDF in the folder; resumable; per-PDF structured output.

## Contracts (`schema.py`) — DO NOT change without updating all consumers
- `Region(cls, bbox[px], conf)` · `PageAssessment(...)` (assessor output) · `WorkOrder(...)` (dispatcher output) · `ContentBlock(...)` (authoritative per-page output, MinerU `content_list` shape) · `DocManifest(...)` (per-doc provenance).
- bbox = `[x0,y0,x1,y1]` in PIXELS of the page image at its `dpi`; `ContentBlock.bbox` normalized 0-1000 at assemble.
- content-type vocabulary = `schema.CONTENT_TYPES`.

## Module map
| Module | Stage | Status |
|---|---|---|
| `schema.py` | contracts | ✅ done |
| `intake.py` | PDF→page images (reuse `../engine/ingest.py`), md5/rename, catalog row, born-digital quick-scan → `DocManifest` + page images | TODO (Agent A) |
| `catalog.py` | Inputs/Outputs catalog (CSV + SQLite), doc-id assignment | TODO (Agent A) |
| `assess/triage.py` | PyMuPDF: `is_scanned`/`has_text_layer`/`embedded_text` + `page_number_guess` heuristic | TODO (Agent C) |
| `assess/layout.py` | **swappable** layout adapter: `LayoutBackend` base + `DocLayoutYOLO` + `PPDocLayout` backends → `list[Region]` | TODO (Agent B) |
| `assess/language.py` | `fast-langdetect` + `lingua` tiebreak → ranked `languages` (sample per-doc) | TODO (Agent C) |
| `assess/readingorder.py` | XY-Cut++ over regions → `columns` + `reading_order` (pure-Python, CPU) | TODO (Agent C) |
| `assess.py` | composer: triage + layout + language + readingorder → `PageAssessment` per page | planned (integration) |
| `dispatch.py` | rules: `PageAssessment` → `WorkOrder` (born-digital bypass, content routing) | P2 |
| `extract.py` | call routed model via `../engine/server.py ModelServer` | P3/P5 |
| `describe.py` | figure crops → describer VLM (Qwen3-VL-30B-A3B) → description + estimated chart data | P-figure |
| `assemble.py` | model output → `ContentBlock` list + 4-artifact + Parquet/SQLite tables + manifest | P4 |
| `state.py` | SQLite per-page status (PENDING→ASSESSED→EXTRACTED→ASSEMBLED→VALIDATED), crash-safe resume | TODO (Agent A) |
| `config.py` | per-folder/project pipeline spec loader (YAML/JSON) | P0 |
| `cli.py` | `python -m hopperline run <folder> [--resume]` | P0 |
| `pipelines/{a,b,c}.py` | selectable pipeline modes (Smart-Single-Pass / Region / Escalate) | P6 |

## RULES for implementation subagents
1. Build ONLY against `schema.py`. Import contracts from `hopperline.schema`.
2. **Do NOT `pip install` anything** — deps are installed centrally into `..\..\.venv-gpu`. If an import is missing, code a graceful fallback and REPORT it; do not install.
3. Own only your assigned files (see table). Do not edit `schema.py`, `__init__.py`, or another agent's files.
4. CPU-only for P1 (no GPU). Each module must have a `if __name__ == "__main__":` smoke test that runs on a sample and prints results.
5. Windows + Cyrillic paths: use `pathlib`, UTF-8, and handle `[ ]` in folder names with literal-path APIs.
6. Match the surrounding engine style (type hints, docstrings, no star imports).

## Sample inputs for testing
- Digital-native + scanned mix: any chunked PDFs (Cyrillic scans).
- Page images: `$HOPPER_HOME/sample_images/*.png` (177 stratified pages, EN/RU/SV).
- Python: `python` (set `PYTHONUTF8=1`).
