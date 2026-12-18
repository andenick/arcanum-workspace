"""Hopper Line — ASSEMBLE station (Station 5, the output layer).

Consumes the per-page ``list[ContentBlock]`` emitted by extract/describe and the
:class:`~hopperline.schema.DocManifest` from intake, and lays down the document's
*authoritative* on-disk output under the factory floor::

    Outputs/<doc_id>/
      content_list.json            # flat, reading-ordered ContentBlock dump (THE truth)
      <doc_id>.md                  # human/agent-readable markdown rendering
      manifest.json                # the updated DocManifest (status=ASSEMBLED)
      tables/
        table_pNNNN_kk.csv         # one CSV per table block (human-readable)
        table_pNNNN_kk.parquet     # also Parquet IF pyarrow is importable
      hdarp/                       # HDARP 4-artifact derived view (keeps hopper_to_anu.py working)
        FULL_TEXT_chunks_001_NNN.md
        CSV_Tables/table_001_NNN_PPPP_KK.csv
        equations/equations_chunks_001_NNN.tex
        figures/figures_chunks_001_NNN.md
    Outputs/_tables.db             # corpus-wide SQLite table index (one row per table block)

Design notes:

* ``content_list.json`` is the single source of truth; every other artifact is a
  *derived view* of it. The markdown and HDARP views never carry information that
  is not in the content list.
* The HDARP derived view deliberately reuses the canonical KB filenames
  (``FULL_TEXT_chunks_*.md``, ``CSV_Tables/table_*.csv``, ``equations_chunks_*.tex``,
  ``figures_chunks_*.md``) and the ``chunks_NNN_NNN`` token so that the existing
  ``hopper_to_anu.py`` adapter can point straight at ``Outputs/<doc_id>/hdarp/`` and
  ingest it without modification.
* The 4-type completeness rule is enforced: every HDARP type file is written even
  when a type is absent, carrying an explicit "none present" marker.
* ``pyarrow`` is optional. If importable, tables are *also* written to Parquet; if
  not, the station degrades gracefully to CSV + SQLite and reports which path ran.
* UTF-8 everywhere (Cyrillic-safe), literal :class:`pathlib.Path` (Windows + ``[ ]``
  bracketed names safe).
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
from pathlib import Path

from hopperline.schema import ContentBlock, DocManifest, dumps

# ---------------------------------------------------------------------------------- #
# Table-layer changes.
# Three flag-guarded, DEFAULT-OFF table-layer changes. Nothing below runs unless the
# environment flag is set (or the module attribute is flipped by a test driver).
#   T1  HOPPER_TABLE_REGRID=1 (+ HOPPER_TABLE_REGRID_PDF_DIRS=<dir;dir>): for a table block that
#       carries only `text` (pymupdf-embedded), re-derive the 2-D grid from the source PDF page
#       with PyMuPDF find_tables clipped to the block bbox; accepted only when the grid reproduces
#       >= 95 % of the block's cell strings and >= 80 % of the grid's cells trace back (>= 2 cols).
#   T2  HOPPER_PAGE_MARKER_ONE_BASED=1: FULL_TEXT page markers become 1-based physical pages and
#       the chunk header carries `page_markers=1-based` so consumers can tell the two bases apart.
#   T3  HOPPER_SKIP_COVER_SHEET_STUB=1: the OTS/Comptroller exam-program cover-sheet field block
#       ("Exam Date / Prepared By / Reviewed By / Docket #") is not emitted as a table; the skip is
#       counted in manifest.stats and logged to <floor>/Outputs/_COVER_SHEET_STUBS.csv.
# Rollback: unset the flags.
# ---------------------------------------------------------------------------------- #
FLAG_TABLE_REGRID = os.environ.get("HOPPER_TABLE_REGRID", "") == "1"
FLAG_REGRID_PDF_DIRS = [p for p in os.environ.get("HOPPER_TABLE_REGRID_PDF_DIRS", "").split(os.pathsep) if p]
# HOPPER_TABLE_WORDGRID=1 — for a text-only pymupdf-embedded table block, rebuild
# the grid from the page's WORD boxes inside the block bbox (rows by baseline clustering, columns by x-overlap
# union of merged cells) with BLANK CELLS PRESERVED, FRASER furniture lines dropped, numeric fragments joined
# without spaces ("9," "326" -> "9,326"). Accepted only at >= 2 columns, >= 3 rows and >= 90 % token coverage of
# the block text; otherwise the text dump is kept exactly as before. Uses the same source-PDF resolution as T1
# (HOPPER_TABLE_REGRID_PDF_DIRS). Default OFF; rollback = unset.
# Motivation: dropped blank cells were the dominant defect in a page-image spot-check of table output.
FLAG_TABLE_WORDGRID = os.environ.get("HOPPER_TABLE_WORDGRID", "") == "1"
# HOPPER_TABLE_HEADER_PROPAGATE=1 — a table block that directly follows another table block on
# the same page with the same column count and starts with a data row receives the previous block's header rows (a printed
# table that the vision route emitted as 2-5 fragments carries its header only in the first). Default OFF; rollback = unset.
FLAG_TABLE_HEADER_PROPAGATE = os.environ.get("HOPPER_TABLE_HEADER_PROPAGATE", "") == "1"


def _cell_is_numeric(c: str) -> bool:
    s = (c or "").strip().replace(",", "").replace("$", "").replace(".", "").replace("(", "").replace(")", "").replace("-", "")
    return bool(s) and sum(ch.isdigit() for ch in s) >= 0.6 * len(s)


def _row_is_data(r: list[str]) -> bool:
    nums = sum(1 for c in r if _cell_is_numeric(c))
    return nums >= 2 or (len(r) >= 2 and not (r[0] or "").strip() and nums >= 1)


def _propagate_table_headers(ordered: list[ContentBlock]) -> int:
    """Prepend the previous table block's header rows to a header-less consecutive fragment. Returns blocks changed."""
    changed = 0
    prev = None  # the previous block when it was a table block with cells, else None
    for b in ordered:
        if b.type not in _TABLE_TYPES:
            prev = None
            continue
        cells = getattr(b, "cells", None) or []
        if not cells:
            prev = None
            continue
        width = max(len(r) for r in cells)
        if prev is not None and prev.page_idx == b.page_idx:
            pcells = prev.cells or []
            pwidth = max(len(r) for r in pcells) if pcells else 0
            if pwidth == width and _row_is_data(cells[0]):
                header: list[list[str]] = []
                for r in pcells[:3]:
                    if _row_is_data(r):
                        break
                    header.append(list(r) + [""] * (width - len(r)))
                if header:
                    b.cells = [list(h) for h in header] + [list(r) + [""] * (width - len(r)) for r in cells]
                    b.model = (b.model or "") + "+hdrprop"
                    changed += 1
        prev = b
    return changed

WORDGRID_COVERAGE_MIN = 0.90
FLAG_PAGE_MARKER_ONE_BASED = os.environ.get("HOPPER_PAGE_MARKER_ONE_BASED", "") == "1"
FLAG_SKIP_COVER_SHEET_STUB = os.environ.get("HOPPER_SKIP_COVER_SHEET_STUB", "") == "1"
REGRID_COVERAGE_MIN = 0.95
REGRID_PRECISION_MIN = 0.80
REGRID_PAD_FRAC = 0.015
_REGRID_CTX: dict = {"pdf": None, "doc": None, "cache": {}, "stats": {}}
_WATERMARK_RE = re.compile(r"(?i)for fraser\b|fraser\.stlouisfed\.org|reserve bank of st\.? louis")
_STUB_LABELS = {"exam date", "prepared by", "reviewed by", "reviewer", "docket", "docket no", "docket number",
                "entity name", "institution", "city, state", "city", "state"}
_STUB_FILLER_RE = re.compile(r"^(page \d+ of \d+|\[click&type\]|\[click & type\])$")


def _norm_cell(s) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _block_cell_strings(block: ContentBlock) -> list[str]:
    if block.cells:
        out = []
        for row in _cells_to_rows(block.cells):
            out += [_norm_cell(c) for c in row if _norm_cell(c)]
        return out
    return [_norm_cell(ln) for ln in (block.text or "").splitlines() if _norm_cell(ln)]


def _is_cover_sheet_stub(block: ContentBlock) -> bool:
    """T3: same signature library's harvest adapter uses (rstrip ':'/'#', fillers ignored)."""
    cells = [c.rstrip(":#").strip() for c in _block_cell_strings(block)]
    cells = [c for c in cells if c and not _STUB_FILLER_RE.match(c)]
    if not cells or len(cells) > 8 or "exam date" not in cells:
        return False
    if not ({"docket", "docket no", "docket number"} & set(cells)):
        return False
    return all(c in _STUB_LABELS for c in cells)


def _regrid_open(manifest: DocManifest) -> None:
    """T1: open the source PDF for this document (resolved from the configured dirs)."""
    _REGRID_CTX.update({"pdf": None, "doc": None, "cache": {}, "stats": {"regridded": 0}})
    if not (FLAG_TABLE_REGRID or FLAG_TABLE_WORDGRID):
        return
    for d in FLAG_REGRID_PDF_DIRS:
        cand = Path(d) / manifest.source_name
        if cand.is_file():
            try:
                import fitz  # PyMuPDF, already a Hopper dependency
                _REGRID_CTX["doc"] = fitz.open(str(cand))
                _REGRID_CTX["pdf"] = str(cand)
                return
            except Exception as exc:  # noqa: BLE001 - never break assembly
                _REGRID_CTX["stats"]["pdf_open_error"] = f"{type(exc).__name__}: {exc}"
                return
    _REGRID_CTX["stats"]["pdf_missing"] = manifest.source_name


def _regrid_close() -> None:
    doc = _REGRID_CTX.get("doc")
    if doc is not None:
        try:
            doc.close()
        except Exception:  # noqa: BLE001
            pass
    _REGRID_CTX["doc"] = None
    _REGRID_CTX["cache"] = {}


def _score_grid(grid: list[list], orig: list[str]) -> tuple[float, float, int, int]:
    cells = [_norm_cell(c) for row in grid for c in row]
    cells = [c for c in cells if c]
    if not cells or not orig:
        return 0.0, 0.0, 0, 0
    cell_set = set(cells)
    joined = [" ".join(_norm_cell(c) for c in row if _norm_cell(c)) for row in grid]
    found = sum(1 for o in orig if o in cell_set or any(o in c for c in cells) or any(o in j for j in joined))
    orig_set = set(orig)
    hits = sum(1 for c in cells if c in orig_set or any(o in c for o in orig_set if len(o) >= 2))
    return found / len(orig), hits / len(cells), len(grid), max(len(r) for r in grid)


def _regrid_postprocess(grid: list[list]) -> list[list[str]]:
    rows = [[re.sub(r"\s+", " ", (c or "")).strip() for c in row] for row in grid]
    rows = [r for r in rows if not _WATERMARK_RE.search(" ".join(r))]
    if rows:
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        # trim a trailing column made only of single characters (rotated margin captions)
        while width >= 3:
            last = [r[width - 1] for r in rows if r[width - 1]]
            if last and all(len(c) == 1 for c in last):
                rows = [r[: width - 1] for r in rows]
                width -= 1
            else:
                break
    return rows


def _regrid_block(block: ContentBlock) -> list[list[str]] | None:
    """T1 core. Returns the accepted grid or None (caller falls through to the text dump)."""
    key = id(block)
    if key in _REGRID_CTX["cache"]:
        return _REGRID_CTX["cache"][key]
    result = None
    stats = _REGRID_CTX["stats"]
    doc = _REGRID_CTX.get("doc")
    reason = None
    if doc is None:
        reason = "no_pdf"
    else:
        orig = _block_cell_strings(block)
        if len(orig) < 2:
            reason = "orig_lt2_cells"
        elif not (0 <= block.page_idx < len(doc)):
            reason = "page_out_of_range"
        else:
            page = doc[block.page_idx]
            W, H = page.rect.width, page.rect.height
            x0, y0, x1, y1 = [float(v) for v in (block.bbox or [0, 0, 1000, 1000])[:4]]
            px, py = W * REGRID_PAD_FRAC, H * REGRID_PAD_FRAC
            try:
                import fitz
                clip = fitz.Rect(max(0, x0 / 1000 * W - px), max(0, y0 / 1000 * H - py),
                                 min(W, x1 / 1000 * W + px), min(H, y1 / 1000 * H + py))
            except Exception:  # noqa: BLE001
                clip = None
            best = None
            for strat in ("lines", "text"):
                try:
                    tabs = page.find_tables(clip=clip, strategy=strat)
                except Exception:  # noqa: BLE001
                    continue
                for t in tabs.tables:
                    try:
                        grid = t.extract()
                    except Exception:  # noqa: BLE001
                        continue
                    if not grid:
                        continue
                    cov, prec, nr, nc = _score_grid(grid, orig)
                    if best is None or (cov, prec) > (best[0], best[1]):
                        best = (cov, prec, nc, strat, grid)
                if best and best[0] >= REGRID_COVERAGE_MIN and best[1] >= REGRID_PRECISION_MIN and best[2] >= 2:
                    break
            if best is None:
                reason = "no_grid"
            elif best[2] < 2:
                reason = "single_col_grid"
            elif best[0] < REGRID_COVERAGE_MIN:
                reason = f"coverage_{int(best[0] * 100)}"
            elif best[1] < REGRID_PRECISION_MIN:
                reason = f"precision_{int(best[1] * 100)}"
            else:
                result = _regrid_postprocess(best[4])
                if not result or max(len(r) for r in result) < 2:
                    result, reason = None, "postprocess_collapsed"
                else:
                    stats["regridded"] = stats.get("regridded", 0) + 1
                    stats["strategy_" + best[3]] = stats.get("strategy_" + best[3], 0) + 1
                    if "+regrid" not in (block.model or ""):
                        block.model = (block.model or "") + "+regrid"
    if reason:
        stats["rejected:" + reason] = stats.get("rejected:" + reason, 0) + 1
    _REGRID_CTX["cache"][key] = result
    return result

# ---- optional Parquet support (graceful degradation; never pip install) -------------
try:  # pragma: no cover - import probe
    import pyarrow as _pa  # type: ignore
    import pyarrow.parquet as _pq  # type: ignore

    HAVE_PYARROW = True
except Exception:  # noqa: BLE001 - any import failure means "no parquet"
    _pa = None  # type: ignore
    _pq = None  # type: ignore
    HAVE_PYARROW = False

# Block-type groupings the assembler reasons about.
_TABLE_TYPES = ("table",)
_EQUATION_TYPES = ("equation",)
_FIGURE_TYPES = ("figure", "chart", "image")
_TITLE_TYPES = ("title",)
# "body text" for HDARP FULL_TEXT purposes: everything textual that is not a
# table/equation/figure/chart/image (titles, captions, footnotes, lists, etc.).
_NON_BODY_TYPES = set(_TABLE_TYPES) | set(_EQUATION_TYPES) | set(_FIGURE_TYPES)

_ESTIMATED_BANNER = "[MODEL-ESTIMATED DATA — NOT GROUND TRUTH]"


# ---------------------------------------------------------------------------------- #
# Ordering
# ---------------------------------------------------------------------------------- #
def _flatten_ordered(
    blocks_by_page: dict[int, list[ContentBlock]],
) -> list[ContentBlock]:
    """Flatten ``{page_idx: [blocks...]}`` into one list in (page, reading-order) order.

    Pages are visited in ascending ``page_idx``; within a page the incoming list
    order *is* the reading order (the reading-order station already sorted it).
    """
    flat: list[ContentBlock] = []
    for page_idx in sorted(blocks_by_page):
        for block in blocks_by_page[page_idx]:
            flat.append(block)
    return flat


# ---------------------------------------------------------------------------------- #
# Table helpers
# ---------------------------------------------------------------------------------- #
def _cells_to_rows(cells: list) -> list[list[str]]:
    """Coerce a ``ContentBlock.cells`` payload into a rectangular list-of-rows.

    Tolerates the two shapes upstream may emit: a list of row-lists
    (``[[c, c], [c, c]]``) or a flat list of cell dicts carrying ``row``/``col``
    indices. Anything unrecognised is stringified into a single cell so nothing
    is silently dropped.
    """
    if not cells:
        return []
    # Shape A: list of rows (each row a list/tuple of cell values).
    if all(isinstance(r, (list, tuple)) for r in cells):
        return [[("" if c is None else str(c)) for c in row] for row in cells]
    # Shape B: list of cell dicts with row/col indices.
    if all(isinstance(c, dict) for c in cells):
        max_r = max((int(c.get("row", 0)) for c in cells), default=-1)
        max_c = max((int(c.get("col", 0)) for c in cells), default=-1)
        grid = [["" for _ in range(max_c + 1)] for _ in range(max_r + 1)]
        for c in cells:
            r, col = int(c.get("row", 0)), int(c.get("col", 0))
            val = c.get("text", c.get("value", ""))
            grid[r][col] = "" if val is None else str(val)
        return grid
    # Unknown shape: keep the data, one cell per element.
    return [["" if c is None else str(c)] for c in cells]


_NUMFRAG_TAIL_RE = re.compile(r"(?:^\$$|[,$]$)")        # a word that ends a numeric fragment ("9," "$" "1,")
_NUMFRAG_HEAD_RE = re.compile(r"^\d")                    # the continuation starts with a digit


def _wordgrid_block(block: ContentBlock) -> list[list[str]] | None:
    """Core: grid from PyMuPDF word boxes inside the block bbox. Returns rows or None (fall through).

    Rows: words sorted by y-centre and cut where the vertical gap exceeds 0.5 x the median word height.
    Cells: within a row, adjacent words merge when the horizontal gap is below 1.2 x the median character width
    (numeric fragments "9," + "326" join WITHOUT a space). Columns: cells across all rows are grouped by
    x-range overlap (union-find), so a blank in a row leaves an EMPTY cell in that column. Furniture lines
    (FRASER watermark / St. Louis Fed) and rotated margin text (tall narrow single words) are dropped.
    """
    key = ("wg", id(block))
    cache = _REGRID_CTX["cache"]
    if key in cache:
        return cache[key]
    stats = _REGRID_CTX["stats"]
    result = None
    reason = None
    doc = _REGRID_CTX.get("doc")
    orig = _block_cell_strings(block)
    if doc is None:
        reason = "no_pdf"
    elif len(orig) < 3:
        reason = "orig_lt3_cells"
    elif not (0 <= block.page_idx < len(doc)):
        reason = "page_out_of_range"
    else:
        try:
            import fitz
            page = doc[block.page_idx]
            W, H = page.rect.width, page.rect.height
            x0, y0, x1, y1 = [float(v) for v in (block.bbox or [0, 0, 1000, 1000])[:4]]
            px, py = W * REGRID_PAD_FRAC, H * REGRID_PAD_FRAC
            clip = fitz.Rect(max(0, x0 / 1000 * W - px), max(0, y0 / 1000 * H - py),
                             min(W, x1 / 1000 * W + px), min(H, y1 / 1000 * H + py))
            words = [w for w in page.get_text("words", clip=clip) if str(w[4]).strip()]
        except Exception as exc:  # noqa: BLE001 - never break assembly
            words, reason = [], f"words_error:{type(exc).__name__}"
        if words and reason is None:
            heights = sorted(w[3] - w[1] for w in words)
            med_h = heights[len(heights) // 2] or 1.0
            widths = sorted((w[2] - w[0]) / max(1, len(str(w[4]))) for w in words)
            med_cw = widths[len(widths) // 2] or 1.0
            # drop rotated margin text (tall narrow word boxes) and furniture lines
            keep = []
            for w in words:
                wh, ww = w[3] - w[1], w[2] - w[0]
                if wh > 2.5 * med_h and ww < 2 * med_cw:
                    continue
                keep.append(w)
            words = keep
            # rows by y-centre
            words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
            # compare a word against the ROW MEAN y, not the last word
            # appended — chaining on the last word let a slightly skewed scan walk 2-11 rows into one (65 of 160
            # tables). Rows are then split wherever two words would land in the same column band, which is only
            # possible when two page rows were merged.
            rows_w: list[list] = []
            row_sum: list[float] = []
            for w in words:
                yc = (w[1] + w[3]) / 2
                if rows_w and abs(yc - row_sum[-1] / len(rows_w[-1])) <= 0.5 * med_h:
                    rows_w[-1].append((w[0], w[1], w[2], w[3], str(w[4]), yc)); row_sum[-1] += yc
                else:
                    rows_w.append([(w[0], w[1], w[2], w[3], str(w[4]), yc)]); row_sum.append(yc)
            # drop furniture rows (FRASER watermark / St. Louis Fed) before the column profile is built
            rows_w = [r for r in rows_w if not _WATERMARK_RE.search(" ".join(t[4] for t in r))]
            # column bands from the vertical projection of word boxes: an x-position that is covered in
            # <= 20 % of the rows is a gap; bands separated by a gap narrower than one character width are
            # the same column (intra-cell word spacing); the label column is whatever band comes first.
            n_rows_w = len(rows_w)
            xmin = min(t[0] for r in rows_w for t in r); xmax = max(t[2] for r in rows_w for t in r)
            nb = max(1, int((xmax - xmin) / 0.5) + 1)  # 0.5-pt bins
            cover = [0] * nb
            for r in rows_w:
                seen = set()
                for t in r:
                    b0 = int((t[0] - xmin) / 0.5); b1 = int((t[2] - xmin) / 0.5)
                    for bb in range(max(0, b0), min(nb - 1, b1) + 1):
                        seen.add(bb)
                for bb in seen:
                    cover[bb] += 1
            gap_max = 0.2 * n_rows_w
            bands: list[list[float]] = []
            in_band = False
            for bb in range(nb):
                x = xmin + bb * 0.5
                if cover[bb] > gap_max:
                    if not in_band:
                        bands.append([x, x]); in_band = True
                    bands[-1][1] = x + 0.5
                else:
                    in_band = False
            merged: list[list[float]] = []
            for b in bands:
                if merged and (b[0] - merged[-1][1]) < 0.7 * med_cw:  # 0.7 (was 1.0) — narrow count columns
                    merged[-1][1] = b[1]
                else:
                    merged.append(list(b))
            bands = merged
            n_cols = len(bands)
            if n_cols >= 2:
                def _band_of(t) -> int:
                    xc = (t[0] + t[2]) / 2
                    cj = next((i for i, b in enumerate(bands) if b[0] <= xc <= b[1]), None)
                    if cj is None:
                        cj = min(range(n_cols), key=lambda i: min(abs(xc - bands[i][0]), abs(xc - bands[i][1])))
                    return cj

                # Row split: two words of one row in the same band whose x-ranges do NOT overlap are
                # fine (a multi-word cell); two words that DO overlap in x can only come from different page
                # rows — split the row at the largest vertical gap and re-check each half.
                def _split_merged(r: list) -> list[list]:
                    by_band: dict[int, list] = {}
                    for t in r:
                        by_band.setdefault(_band_of(t), []).append(t)
                    clash = any(
                        any(a[0] < b_[2] and b_[0] < a[2] and abs(a[5] - b_[5]) > 0.3 * med_h
                            for i, a in enumerate(ts) for b_ in ts[i + 1:])
                        for ts in by_band.values() if len(ts) > 1)
                    if not clash or len(r) < 2:
                        return [r]
                    ys = sorted(r, key=lambda t: t[5])
                    gaps = [(ys[i + 1][5] - ys[i][5], i) for i in range(len(ys) - 1)]
                    g, i = max(gaps)
                    if g <= 0.15 * med_h:
                        return [r]
                    return _split_merged(ys[: i + 1]) + _split_merged(ys[i + 1:])

                rows_w = [part for r in rows_w for part in _split_merged(r)]
                rows_w.sort(key=lambda r: sum(t[5] for t in r) / len(r))
                grid = []
                for r in rows_w:
                    r.sort(key=lambda t: t[0])
                    cells = [""] * n_cols
                    for t in r:
                        cj = _band_of(t)
                        prev = cells[cj]
                        if prev:
                            joiner = "" if (_NUMFRAG_TAIL_RE.search(prev) and _NUMFRAG_HEAD_RE.match(t[4])) else " "
                            cells[cj] = prev + joiner + t[4]
                        else:
                            cells[cj] = t[4]
                    grid.append(cells)
                # a trailing column that is a rotated running head (>= 90 % of its cells <= 2 letters, no digit)
                if grid and n_cols >= 3:
                    last = [row[-1] for row in grid if row[-1]]
                    if last and sum(1 for c in last if len(c) <= 2 and not any(ch.isdigit() for ch in c)) >= 0.9 * len(last):
                        grid = [row[:-1] for row in grid]
                grid = _regrid_postprocess(grid)
            else:
                grid = []
            if grid:
                # Coverage: every original text token (>= 2 chars, whitespace/comma-insensitive) must reappear
                # somewhere in the grid; layout is what we are changing, text must not be lost.
                def _t5norm(s: str) -> str:
                    return re.sub(r"[\s,]+", "", _norm_cell(s))
                blob = "".join(_t5norm(c) for row in grid for c in row if c)
                toks = [_t5norm(o) for o in orig]
                toks = [t for t in toks if len(t) >= 2]
                cov = (sum(1 for t in toks if t in blob) / len(toks)) if toks else 0.0
                nr, nc = len(grid), max(len(r) for r in grid)
                if nc >= 2 and nr >= 3 and cov >= WORDGRID_COVERAGE_MIN:
                    result = grid
                    stats["wordgridded"] = stats.get("wordgridded", 0) + 1
                else:
                    reason = "reject_dims" if not (nc >= 2 and nr >= 3) else ("reject_cov_lt80" if cov < 0.8 else "reject_cov_80_90")
            else:
                reason = "empty_grid"
        elif reason is None:
            reason = "no_words"
    if reason:
        stats.setdefault("wordgrid_fallthrough", {})
        stats["wordgrid_fallthrough"][reason.split(":")[0]] = stats["wordgrid_fallthrough"].get(reason.split(":")[0], 0) + 1
    cache[key] = result
    return result


def _table_block_to_rows(block: ContentBlock) -> list[list[str]]:
    """Best-effort rows for a table block, in priority order: cells > html > text.

    Cell parsing is upstream's *later* job; at this stage many tables carry only
    ``text``. We store whatever is present rather than failing.
    """
    if block.cells:
        rows = _cells_to_rows(block.cells)
        if rows:
            return rows
    if block.html:
        rows = _html_table_to_rows(block.html)
        if rows:
            return rows
    if block.text:
        # T1 (flag-guarded, default OFF): re-derive the grid from the source page.
        # (A cover-sheet stub is never worth a regrid attempt when T3 is on.)
        if FLAG_TABLE_REGRID and not (FLAG_SKIP_COVER_SHEET_STUB and _is_cover_sheet_stub(block)):
            rows = _regrid_block(block)
            if rows:
                return rows
        # (flag-guarded, default OFF): rebuild the grid from the page's word boxes, blanks preserved.
        if FLAG_TABLE_WORDGRID and not (FLAG_SKIP_COVER_SHEET_STUB and _is_cover_sheet_stub(block)):
            rows = _wordgrid_block(block)
            if rows:
                return rows
        # No structure available — keep the raw text as a single-cell row so the
        # table is never lost. (Cell parsing happens upstream in a later pass.)
        return [[line] for line in block.text.splitlines() if line.strip()] or [
            [block.text]
        ]
    return []


def _html_table_to_rows(html: str) -> list[list[str]]:
    """Parse an HTML ``<table>`` into rows, preferring bs4 but degrading to a no-op.

    The assemble station must not hard-depend on bs4; if it is unavailable we
    simply fall through (the caller then uses ``text``).
    """
    try:  # pragma: no cover - depends on optional bs4
        from bs4 import BeautifulSoup  # type: ignore
    except Exception:  # noqa: BLE001
        return []
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table") or soup
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _rows_to_csv_text(rows: list[list[str]]) -> str:
    """Render rectangular rows to CSV text (ragged rows padded to max width)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    width = max((len(r) for r in rows), default=0)
    for r in rows:
        writer.writerow(list(r) + [""] * (width - len(r)))
    return buf.getvalue()


def _write_parquet(path: Path, rows: list[list[str]]) -> None:
    """Write rows to Parquet using the first row as a header (pyarrow only)."""
    if not rows:
        rows = [[]]
    width = max((len(r) for r in rows), default=0)
    header = [str(h) for h in rows[0]] + [
        f"col_{i}" for i in range(len(rows[0]), width)
    ]
    # De-duplicate / blank-fill header names so pyarrow accepts them.
    seen: dict[str, int] = {}
    norm_header: list[str] = []
    for i, h in enumerate(header):
        h = h or f"col_{i}"
        if h in seen:
            seen[h] += 1
            h = f"{h}_{seen[h]}"
        else:
            seen[h] = 0
        norm_header.append(h)
    body = rows[1:] if len(rows) > 1 else []
    columns = {
        norm_header[i]: [
            (r[i] if i < len(r) else "") for r in body
        ]
        for i in range(width)
    }
    table = _pa.table(columns) if columns else _pa.table({"col_0": []})
    _pq.write_table(table, str(path))


# ---------------------------------------------------------------------------------- #
# SQLite corpus table index
# ---------------------------------------------------------------------------------- #
def _ensure_tables_db(db_path: Path) -> sqlite3.Connection:
    """Open/create the corpus-wide tables index DB and ensure its schema."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tables (
            doc_id     TEXT NOT NULL,
            page_idx   INTEGER NOT NULL,
            table_idx  INTEGER NOT NULL,
            csv_path   TEXT NOT NULL,
            n_rows     INTEGER NOT NULL,
            n_cols     INTEGER NOT NULL,
            PRIMARY KEY (doc_id, page_idx, table_idx)
        )
        """
    )
    conn.commit()
    return conn


# ---------------------------------------------------------------------------------- #
# Markdown rendering
# ---------------------------------------------------------------------------------- #
def _md_table(rows: list[list[str]]) -> str:
    """Render rectangular rows as a GitHub-flavoured markdown table."""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [list(r) + [""] * (width - len(r)) for r in rows]

    def esc(cell: str) -> str:
        return str(cell).replace("|", "\\|").replace("\n", " ")

    header = rows[0]
    out = ["| " + " | ".join(esc(c) for c in header) + " |"]
    out.append("| " + " | ".join("---" for _ in header) + " |")
    for r in rows[1:]:
        out.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(out)


def _render_block_md(block: ContentBlock) -> str:
    """Render a single :class:`ContentBlock` to a markdown fragment."""
    btype = block.type

    if btype in _TITLE_TYPES:
        level = block.text_level if block.text_level and block.text_level > 0 else 1
        level = max(1, min(level, 6))
        return f"{'#' * level} {(block.text or '').strip()}"

    if btype in _TABLE_TYPES:
        rows = _table_block_to_rows(block)
        rendered = _md_table(rows)
        return rendered or (block.text or "").strip()

    if btype in _EQUATION_TYPES:
        body = (block.latex or block.text or "").strip()
        return f"$$\n{body}\n$$"

    if btype in _FIGURE_TYPES:
        parts: list[str] = []
        if block.estimated:
            parts.append(f"> {_ESTIMATED_BANNER}")
        alt = (block.description or "figure").strip().replace("\n", " ")
        img = block.image_path or ""
        parts.append(f"![{alt}]({img})")
        if block.description:
            for line in block.description.strip().splitlines():
                parts.append(f"> {line}")
        return "\n".join(parts)

    # Generic textual block (text, list, caption, footnote, header, footer, code, ...).
    text = (block.text or "").strip()
    if btype == "code":
        return f"```\n{text}\n```"
    return text


def _render_markdown(doc_id: str, ordered: list[ContentBlock]) -> str:
    """Render the full document markdown with per-page ``<!-- page N -->`` markers."""
    lines: list[str] = [f"# {doc_id}", ""]
    current_page: int | None = None
    for block in ordered:
        if block.page_idx != current_page:
            current_page = block.page_idx
            lines.append("")
            lines.append(f"<!-- page {current_page} -->")
            lines.append("")
        fragment = _render_block_md(block)
        if fragment:
            lines.append(fragment)
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------------- #
# HDARP 4-artifact derived view
# ---------------------------------------------------------------------------------- #
def _write_hdarp_view(
    hdarp_dir: Path,
    doc_id: str,
    ordered: list[ContentBlock],
    page_count: int,
) -> dict:
    """Write the HDARP 4-artifact view that ``hopper_to_anu.py`` can ingest.

    Filenames intentionally match the canonical KB patterns (the ``hopper_to_anu``
    adapter globs ``FULL_TEXT_chunks_*.md`` and parses a ``chunks_NNN_NNN`` token).
    The whole document is emitted as a single logical "chunk" spanning page 1..N.
    Always writes all four types, with explicit "none present" markers when empty
    (4-type completeness).
    """
    hdarp_dir.mkdir(parents=True, exist_ok=True)
    lo, hi = 1, max(page_count, 1)
    tag = f"{lo:03d}_{hi:03d}"

    # ---- 1. FULL_TEXT (body text, with chunk + page markers) ----
    # T2 (flag-guarded, default OFF): 1-based physical page markers + a header token so a
    # consumer can tell this document's basis from the historical 0-based emission.
    ft_lines = [f"<!-- chunk 001 pages {lo}-{hi} page_markers=1-based -->" if FLAG_PAGE_MARKER_ONE_BASED
                else f"<!-- chunk 001 pages {lo}-{hi} -->"]
    pages_seen: set[int] = set()
    last_page: int | None = None
    body_chars = 0
    for block in ordered:
        if block.type in _NON_BODY_TYPES:
            continue
        if block.page_idx != last_page:
            last_page = block.page_idx
            pages_seen.add(block.page_idx)
            ft_lines.append("")
            marker_page = block.page_idx + 1 if FLAG_PAGE_MARKER_ONE_BASED else block.page_idx
            ft_lines.append(f"<!-- page {marker_page} -->")
        text = (block.text or "").strip()
        if block.type in _TITLE_TYPES and text:
            level = block.text_level if block.text_level and block.text_level > 0 else 1
            level = max(1, min(level, 6))
            text = f"{'#' * level} {text}"
        if text:
            ft_lines.append(text)
            body_chars += len(text)
    full_text = "\n".join(ft_lines) + "\n"
    (hdarp_dir / f"FULL_TEXT_chunks_{tag}.md").write_text(full_text, encoding="utf-8")

    # ---- 2. CSV_Tables (one CSV per table block, or a NO_TABLES marker) ----
    csv_dir = hdarp_dir / "CSV_Tables"
    csv_dir.mkdir(parents=True, exist_ok=True)
    n_tables = 0
    table_counter: dict[int, int] = {}
    for block in ordered:
        if block.type not in _TABLE_TYPES:
            continue
        if FLAG_SKIP_COVER_SHEET_STUB and _is_cover_sheet_stub(block):
            _REGRID_CTX["stats"]["cover_sheet_stubs_skipped"] = \
                _REGRID_CTX["stats"].get("cover_sheet_stubs_skipped", 0) + 1  # T3
            continue
        idx = table_counter.get(block.page_idx, 0) + 1
        table_counter[block.page_idx] = idx
        rows = _table_block_to_rows(block)
        name = f"table_{tag}_{block.page_idx:04d}_{idx:02d}.csv"
        (csv_dir / name).write_text(_rows_to_csv_text(rows), encoding="utf-8")
        n_tables += 1
    if n_tables == 0:
        (csv_dir / f"NO_TABLES_{tag}.txt").write_text(
            "No tables present in this document.\n", encoding="utf-8"
        )

    # ---- 3. equations (.tex, or a none marker) ----
    eq_dir = hdarp_dir / "equations"
    eq_dir.mkdir(parents=True, exist_ok=True)
    equations = [
        (b.latex or b.text or "").strip()
        for b in ordered
        if b.type in _EQUATION_TYPES and (b.latex or b.text)
    ]
    eq_body = (
        "\n\n".join(equations)
        if equations
        else "% No equations present in this document.\n"
    )
    (eq_dir / f"equations_chunks_{tag}.tex").write_text(eq_body + "\n", encoding="utf-8")

    # ---- 4. figures (.md descriptions as a '- ' list, or a none marker) ----
    fig_dir = hdarp_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    fig_lines: list[str] = []
    for b in ordered:
        if b.type not in _FIGURE_TYPES:
            continue
        desc = (b.description or b.text or "").strip().replace("\n", " ")
        if not desc:
            desc = f"[{b.type} on page {b.page_idx}, no description]"
        flag = f" {_ESTIMATED_BANNER}" if b.estimated else ""
        fig_lines.append(f"- {desc}{flag}")
    fig_body = (
        "\n".join(fig_lines)
        if fig_lines
        else "No figures present in this document."
    )
    (fig_dir / f"figures_chunks_{tag}.md").write_text(fig_body + "\n", encoding="utf-8")

    # ---- 5. chart_data (F2: estimated x,y points per chart, FLAGGED — never primary) ----
    n_chart_data = _write_chart_data(hdarp_dir, ordered)

    return {
        "n_tables": n_tables,
        "n_equations": len(equations),
        "n_figures": len(fig_lines),
        "n_chart_data": n_chart_data,
        "body_chars": body_chars,
        "pages_with_body": len(pages_seen),
    }


def _write_chart_data(hdarp_dir: Path, ordered: list[ContentBlock]) -> int:
    """Write one CSV of estimated ``(x, y)`` points per chart block that recovered data.

    For each ``type=="chart"`` block whose ``data`` carries a non-empty ``points`` list
    (the F2 A2-extractor output), writes ``chart_data/figure_PPPP_KK.csv`` (header
    ``x,y``) plus a JSON sidecar carrying ``method="chart_estimated"`` provenance. These
    readings are MODEL-ESTIMATED and are emitted as a distinct, clearly-flagged artifact
    — ``hopper_to_anu`` ingests them as ``chart_extracted``, never as primary data.

    Returns the number of chart_data CSVs written (0 -> the directory is not created).
    """
    cd_dir = hdarp_dir / "chart_data"
    n = 0
    per_page: dict[int, int] = {}
    for b in ordered:
        if not isinstance(b.data, dict):
            continue
        # a figv2 "figure" block whose faithful record carries
        # series[].points is also emitted (still MODEL-ESTIMATED; same sidecar note).
        if b.type != "chart":
            _series = b.data.get("series")
            if not (b.type == "figure" and isinstance(_series, list)
                    and any(isinstance(s, dict) and s.get("points") for s in _series)):
                continue
        # Two estimated-data shapes are supported: the F2 A2-extractor's flat top-level
        # ``points`` ([[x, y], ...]) and the general p06 describer's ``series`` (each a
        # dict with a ``points`` list). Both are MODEL-ESTIMATED and treated identically.
        rows: list[list] = []
        top_pts = b.data.get("points")
        if isinstance(top_pts, list) and top_pts:
            rows = [["x", "y"]]
            for p in top_pts:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    rows.append([p[0], p[1]])
        else:
            series = b.data.get("series")
            if isinstance(series, list) and series:
                rows = [["series", "x", "y"]]
                for s in series:
                    if not isinstance(s, dict):
                        continue
                    name = str(s.get("name", ""))
                    for p in (s.get("points") or []):
                        if isinstance(p, (list, tuple)) and len(p) >= 2:
                            rows.append([name, p[0], p[1]])
        if len(rows) <= 1:
            continue  # data dict present but no usable point pairs
        cd_dir.mkdir(parents=True, exist_ok=True)
        k = per_page.get(b.page_idx, 0) + 1
        per_page[b.page_idx] = k
        stem = f"figure_{b.page_idx:04d}_{k:02d}"
        # write_bytes (not write_text): csv.writer already emits CRLF; text-mode write
        # would translate the LF again -> doubled blank lines on Windows.
        (cd_dir / f"{stem}.csv").write_bytes(_rows_to_csv_text(rows).encode("utf-8"))
        sidecar = {
            "method": b.data.get("method", "chart_estimated"),
            "estimated": True,
            "extractor": b.data.get("extractor"),
            "model": b.model,
            "page_idx": b.page_idx,
            "bbox": b.bbox,
            "n_points": len(rows) - 1,
            "note": "MODEL-ESTIMATED chart readings — NOT ground truth; never use as primary data.",
        }
        (cd_dir / f"{stem}.json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
        n += 1
    return n


# ---------------------------------------------------------------------------------- #
# Tables store (per-doc CSV/Parquet + corpus SQLite)
# ---------------------------------------------------------------------------------- #
def _write_tables_store(
    tables_dir: Path,
    db_path: Path,
    doc_id: str,
    ordered: list[ContentBlock],
) -> tuple[int, bool]:
    """Write per-doc table CSV/Parquet files and index them in the corpus SQLite DB.

    Returns ``(n_tables, parquet_used)``.
    """
    table_blocks = [b for b in ordered if b.type in _TABLE_TYPES]
    if FLAG_SKIP_COVER_SHEET_STUB:  # T3: the mirror must not carry what the 4-view skips
        table_blocks = [b for b in table_blocks if not _is_cover_sheet_stub(b)]
    if not table_blocks:
        return 0, False

    tables_dir.mkdir(parents=True, exist_ok=True)
    conn = _ensure_tables_db(db_path)
    parquet_used = False
    per_page_counter: dict[int, int] = {}
    try:
        # Replace any prior rows for this doc so re-assembly is idempotent.
        conn.execute("DELETE FROM tables WHERE doc_id = ?", (doc_id,))
        for block in table_blocks:
            kk = per_page_counter.get(block.page_idx, 0) + 1
            per_page_counter[block.page_idx] = kk
            rows = _table_block_to_rows(block)
            n_rows = len(rows)
            n_cols = max((len(r) for r in rows), default=0)

            stem = f"table_p{block.page_idx:04d}_{kk:02d}"
            csv_path = tables_dir / f"{stem}.csv"
            csv_path.write_text(_rows_to_csv_text(rows), encoding="utf-8")

            if HAVE_PYARROW:
                try:
                    _write_parquet(tables_dir / f"{stem}.parquet", rows)
                    parquet_used = True
                except Exception as exc:  # noqa: BLE001 - never let parquet abort
                    print(f"  [assemble] parquet write failed for {stem}: {exc}")

            conn.execute(
                "INSERT OR REPLACE INTO tables "
                "(doc_id, page_idx, table_idx, csv_path, n_rows, n_cols) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (doc_id, block.page_idx, kk, str(csv_path), n_rows, n_cols),
            )
        conn.commit()
    finally:
        conn.close()
    return len(table_blocks), parquet_used


# ---------------------------------------------------------------------------------- #
# Public entry point
# ---------------------------------------------------------------------------------- #
def assemble_document(
    manifest: DocManifest,
    blocks_by_page: dict[int, list[ContentBlock]],
    floor_root: str,
    crossfoot_queue: bool = False,
) -> DocManifest:
    """Assemble one document's final output layer and return the updated manifest.

    Lays down, under ``<floor_root>/Outputs/<doc_id>/``:

    * ``content_list.json`` — the authoritative flat, reading-ordered block dump,
    * ``<doc_id>.md`` — a human/agent-readable markdown rendering,
    * ``tables/`` — per-table CSV (and Parquet if ``pyarrow`` is present), indexed
      into the corpus-wide ``Outputs/_tables.db`` SQLite store,
    * ``hdarp/`` — the HDARP 4-artifact derived view (FULL_TEXT/CSV_Tables/
      equations/figures) consumable by ``hopper_to_anu.py``,
    * ``manifest.json`` — this manifest, with ``artifacts``/``stats`` populated and
      ``status="ASSEMBLED"``.

    Args:
        manifest: the document's :class:`DocManifest` (from intake, carried through).
            with HOPPER_TABLE_REGRID=1 the manifest's ``source_name`` is
            resolved against HOPPER_TABLE_REGRID_PDF_DIRS to open the source PDF.
        blocks_by_page: ``{page_idx: [ContentBlock, ...]}``; per-page block lists are
            assumed already in reading order.
        floor_root: the factory-floor root (e.g. ``$HOPPER_HOME``); ``Outputs/`` is
            created beneath it.

    Returns:
        The same ``manifest`` instance, mutated in place and also persisted to disk.
    """
    floor = Path(floor_root)
    outputs = floor / "Outputs"
    doc_dir = outputs / manifest.doc_id
    doc_dir.mkdir(parents=True, exist_ok=True)

    ordered = _flatten_ordered(blocks_by_page)
    if FLAG_TABLE_HEADER_PROPAGATE:  # (default OFF)
        try:
            _n_hdr = _propagate_table_headers(ordered)
            if _n_hdr:
                print(f"  [assemble] header propagation: {_n_hdr} fragment table block(s) gained a header (HOPPER_TABLE_HEADER_PROPAGATE=1)")
        except Exception as exc:  # noqa: BLE001 — never break assembly
            print(f"  [assemble] header propagation skipped ({type(exc).__name__}: {exc})")
    _regrid_open(manifest)  # Regrid context (no-op unless HOPPER_TABLE_REGRID=1)

    # 1. content_list.json — the authoritative output.
    content_list_path = doc_dir / "content_list.json"
    content_list_path.write_text(dumps(ordered), encoding="utf-8")

    # 2. <doc_id>.md — readable markdown rendering.
    md_path = doc_dir / f"{manifest.doc_id}.md"
    md_path.write_text(_render_markdown(manifest.doc_id, ordered), encoding="utf-8")

    # 3. Tables store (per-doc CSV/Parquet + corpus SQLite index).
    tables_dir = doc_dir / "tables"
    db_path = outputs / "_tables.db"
    n_tables_store, parquet_used = _write_tables_store(
        tables_dir, db_path, manifest.doc_id, ordered
    )

    # 3b. C1 cross-foot review queue (SOFT flags, never mutates output).
    # Cross-foot every emitted table CSV and APPEND ranked flags to a corpus-wide
    # Outputs/_REVIEW_QUEUE.csv (ranked by |delta|/|stated_total|). Default-OFF here; the
    # orchestrator passes crossfoot_queue=cfg.crossfoot_queue. Fail-safe (never raises into
    # assembly). ROLLBACK: cfg.crossfoot_queue=False -> no queue file, no output change.
    n_crossfoot_flags = 0
    if crossfoot_queue:
        try:
            from .verify.table_crossfoot import build_review_queue
            n_crossfoot_flags = build_review_queue(
                manifest.doc_id, tables_dir, outputs / "_REVIEW_QUEUE.csv"
            )
        except Exception as exc:  # the review queue must never break assembly
            print(f"  [assemble] crossfoot review-queue skipped ({type(exc).__name__}: {exc})")

    # 4. HDARP 4-artifact derived view.
    # new extractions emit `artifacts/`;
    # the legacy `hdarp/` name is
    # retired for NEW trees. Readers accept both (see artifacts_dir helper).
    artifacts_dir = doc_dir / "artifacts" if not (doc_dir / "hdarp").exists() else doc_dir / "hdarp"
    hdarp_dir = artifacts_dir
    hdarp_stats = _write_hdarp_view(
        hdarp_dir, manifest.doc_id, ordered, manifest.page_count
    )

    # 5. Compute stats and update the manifest.
    n_blocks = len(ordered)
    n_tables = sum(1 for b in ordered if b.type in _TABLE_TYPES)
    n_equations = sum(1 for b in ordered if b.type in _EQUATION_TYPES)
    n_figures = sum(1 for b in ordered if b.type in _FIGURE_TYPES)
    n_titles = sum(1 for b in ordered if b.type in _TITLE_TYPES)
    n_text_blocks = sum(
        1 for b in ordered if b.type not in _NON_BODY_TYPES
    )  # body + titles + captions + ...

    manifest.artifacts.update(
        {
            "content_list": str(content_list_path),
            "markdown": str(md_path),
            "tables_dir": str(tables_dir),
            "tables_db": str(db_path),
            "hdarp_dir": str(hdarp_dir),
            "manifest": str(doc_dir / "manifest.json"),
        }
    )
    manifest.stats.update(
        {
            "n_blocks": n_blocks,
            "n_tables": n_tables,
            "n_equations": n_equations,
            "n_figures": n_figures,
            "n_titles": n_titles,
            "n_text_blocks": n_text_blocks,
            "tables_format": "parquet+csv+sqlite" if parquet_used else "csv+sqlite",
            "hdarp_body_chars": hdarp_stats["body_chars"],
            "n_chart_data": hdarp_stats.get("n_chart_data", 0),
            "n_crossfoot_flags": n_crossfoot_flags,  # (soft review-queue flags)
        }
    )
    if crossfoot_queue:
        manifest.artifacts.setdefault("review_queue", str(outputs / "_REVIEW_QUEUE.csv"))
    # Regrid bookkeeping (empty dict unless a flag was on).
    if FLAG_TABLE_REGRID or FLAG_SKIP_COVER_SHEET_STUB or FLAG_PAGE_MARKER_ONE_BASED or FLAG_TABLE_WORDGRID:
        manifest.stats["cp2_flags"] = {"table_regrid": FLAG_TABLE_REGRID,
                                       "page_marker_one_based": FLAG_PAGE_MARKER_ONE_BASED,
                                       "skip_cover_sheet_stub": FLAG_SKIP_COVER_SHEET_STUB,
                                       "table_wordgrid": FLAG_TABLE_WORDGRID}
        manifest.stats["cp2_table_layer"] = dict(_REGRID_CTX["stats"])
        n_stub = int(_REGRID_CTX["stats"].get("cover_sheet_stubs_skipped", 0))
        if n_stub:
            try:
                with (outputs / "_COVER_SHEET_STUBS.csv").open("a", encoding="utf-8", newline="") as fh:
                    csv.writer(fh).writerow([manifest.doc_id, n_stub, "cover_sheet_stub_skipped"])
            except OSError:
                pass
    _regrid_close()
    # a document whose pages exist but yielded no body text and no
    # tables (figure-only or nothing) is NOT assembled — it is REVIEW_EMPTY and goes to the
    # floor-level page review queue. Observed: 5 native-warm-up skips + 1 zero-block page were
    # marked ASSEMBLED with hdarp_body_chars=0 and passed downstream. Rollback: restore the
    # unconditional assignment.
    _empty_body = (int(hdarp_stats.get("body_chars") or 0) == 0 and n_tables == 0
                   and int(manifest.page_count or 0) > 0)
    if _empty_body:
        manifest.status = "REVIEW_EMPTY"
        manifest.stats["review_empty"] = True
        try:
            qp = outputs.parent / "_REVIEW_QUEUE.csv"
            new = not qp.exists()
            with qp.open("a", encoding="utf-8", newline="") as fh:
                if new:
                    fh.write("doc_id,page_idx,confidence,reason\n")
                fh.write(f"{manifest.doc_id},-1,0.00,empty_body_at_assembly\n")
        except Exception as exc:  # bookkeeping never breaks assembly
            print(f"  [assemble] review-queue append skipped ({type(exc).__name__}: {exc})")
    else:
        manifest.status = "ASSEMBLED"

    manifest_path = doc_dir / "manifest.json"
    manifest_path.write_text(dumps(manifest), encoding="utf-8")

    return manifest


# ---------------------------------------------------------------------------------- #
# Smoke test
# ---------------------------------------------------------------------------------- #
if __name__ == "__main__":
    import tempfile

    print("[assemble] smoke test")
    print(f"  pyarrow available: {HAVE_PYARROW} "
          f"({'Parquet path' if HAVE_PYARROW else 'CSV+SQLite fallback path'})")

    # ---- synthetic DocManifest ----
    manifest = DocManifest(
        doc_id="000123_synthetic",
        source_name="синтетика_тест.pdf",   # Cyrillic source name (UTF-8 safety)
        md5="0" * 32,
        page_count=2,
        date_in="2026-05-23T00:00:00+00:00",
        languages=[{"lang": "ru", "conf": 0.98}, {"lang": "en", "conf": 0.55}],
        classification="yearbook",
        born_digital_fraction=0.5,
        pipeline="A",
        models_used={"extract": "dots.ocr", "describe": "Qwen3-VL-30B-A3B"},
    )

    # ---- synthetic blocks across 2 pages ----
    blocks_by_page: dict[int, list[ContentBlock]] = {
        0: [
            ContentBlock(
                type="title", page_idx=0, bbox=[100, 50, 900, 120],
                text="Народное хозяйство СССР", text_level=1, model="dots.ocr",
                lang="ru",
            ),
            ContentBlock(
                type="text", page_idx=0, bbox=[100, 140, 900, 300],
                text="Это вводный абзац документа. The corpus mixes Cyrillic and Latin.",
                model="dots.ocr", lang="ru",
            ),
            ContentBlock(
                type="text", page_idx=0, bbox=[100, 320, 900, 480],
                text="Second paragraph of body text on the first page.",
                model="dots.ocr", lang="en",
            ),
            ContentBlock(
                type="table", page_idx=0, bbox=[100, 500, 900, 700],
                cells=[["Год", "Объём"], ["1960", "100"], ["1970", "245"]],
                text="Год Объём\n1960 100\n1970 245",
                model="dots.ocr",
            ),
        ],
        1: [
            ContentBlock(
                type="equation", page_idx=1, bbox=[200, 100, 800, 180],
                latex="E = mc^2", model="dots.ocr",
            ),
            ContentBlock(
                type="figure", page_idx=1, bbox=[150, 220, 850, 600],
                description="Line chart of output 1960-1970; steep rise after 1965.",
                image_path="pages/p0002_fig01.png", data={"1960": 100, "1970": 245},
                estimated=True, model="Qwen3-VL-30B-A3B",
            ),
        ],
    }

    floor = Path(tempfile.mkdtemp(prefix="hopper_assemble_"))
    print(f"  floor_root = {floor}")

    out = assemble_document(manifest, blocks_by_page, str(floor))
    doc_dir = floor / "Outputs" / out.doc_id

    # ---- content_list.json (first lines) ----
    cl_path = Path(out.artifacts["content_list"])
    print("\n  --- content_list.json (first 18 lines) ---")
    for line in cl_path.read_text(encoding="utf-8").splitlines()[:18]:
        print(f"    {line}")

    # ---- markdown rendering ----
    md_path = Path(out.artifacts["markdown"])
    print("\n  --- generated markdown ---")
    for line in md_path.read_text(encoding="utf-8").splitlines():
        print(f"    {line}")

    # ---- tables CSV + SQLite row ----
    tables_dir = Path(out.artifacts["tables_dir"])
    csvs = sorted(tables_dir.glob("*.csv"))
    parquets = sorted(tables_dir.glob("*.parquet"))
    print(f"\n  tables CSV files: {[p.name for p in csvs]}")
    print(f"  tables Parquet files: {[p.name for p in parquets]} "
          f"(format={out.stats['tables_format']})")
    assert csvs, "expected at least one table CSV"

    db_path = Path(out.artifacts["tables_db"])
    assert db_path.exists(), "tables DB missing"
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT doc_id, page_idx, table_idx, n_rows, n_cols, csv_path FROM tables"
        ).fetchall()
    finally:
        conn.close()
    print(f"  _tables.db rows: {rows}")
    assert len(rows) == 1, f"expected 1 table row, got {len(rows)}"
    assert rows[0][3] == 3 and rows[0][4] == 2, f"unexpected table dims: {rows[0]}"

    # ---- HDARP 4-artifact files ----
    hdarp = Path(out.artifacts["hdarp_dir"])
    ft = sorted(hdarp.glob("FULL_TEXT_chunks_*.md"))
    csv_tables = sorted((hdarp / "CSV_Tables").glob("*.csv"))
    eqs = sorted((hdarp / "equations").glob("*.tex"))
    figs = sorted((hdarp / "figures").glob("*.md"))
    print("\n  --- HDARP 4-artifact view ---")
    print(f"    FULL_TEXT:  {[p.name for p in ft]}")
    print(f"    CSV_Tables: {[p.name for p in csv_tables]}")
    print(f"    equations:  {[p.name for p in eqs]}")
    print(f"    figures:    {[p.name for p in figs]}")
    assert ft, "HDARP FULL_TEXT missing"
    assert csv_tables, "HDARP CSV_Tables missing"
    assert eqs, "HDARP equations missing"
    assert figs, "HDARP figures missing"

    # Confirm chunk + page markers (hopper_to_anu / scrounger validator requirement).
    ft_text = ft[0].read_text(encoding="utf-8")
    assert "<!-- chunk 001" in ft_text, "missing chunk marker"
    # page 0 has body text -> marker present; page 1 is equation+figure only, so
    # FULL_TEXT (body only) carries no page-1 marker (correct 4-type separation).
    assert "<!-- page 0 -->" in ft_text, "missing page-0 body marker"
    assert "<!-- page 1 -->" not in ft_text, "page-1 has no body text; should not appear in FULL_TEXT"
    fig_text = figs[0].read_text(encoding="utf-8")
    assert _ESTIMATED_BANNER in fig_text, "estimated-data banner missing from figures"

    # Confirm equation TeX and figure list shape.
    assert "E = mc^2" in eqs[0].read_text(encoding="utf-8"), "equation latex missing"

    # ---- manifest ----
    print("\n  --- manifest (status + stats) ---")
    print(f"    status = {out.status}")
    print(f"    stats  = {out.stats}")
    assert out.status == "ASSEMBLED"
    assert out.stats["n_blocks"] == 6
    assert out.stats["n_tables"] == 1
    assert out.stats["n_equations"] == 1
    assert out.stats["n_figures"] == 1
    assert (doc_dir / "manifest.json").exists()

    print("\n[assemble] OK")
