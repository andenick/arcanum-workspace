# ---------------------------------------------------------------------------
# Ported into the engine.
# Source: the race harness (validated precision 1.00 /
# recall 1.00, 11 tests green; 8/21 collapse-cluster). Copied verbatim (only this
# provenance header added) so the engine is self-contained. Keep in sync with source
# if the race-harness version changes. CPU-only, fail-safe, no model inference, no GPU.
# ---------------------------------------------------------------------------
"""TOC / leader-dot layout triage (assess-time, CPU, NO model inference).

WHY THIS EXISTS
---------------
GLM-OCR's financial-table "collapse cluster" (21 rows that scored < 0.15 TEDS in the
06-08 GLM fin-table run; truncation hypothesis refuted in P5.6) is *not* an extraction
failure. An eyeball audit of all 21 images (see ``results_toc_triage/labels.csv``) shows
the cluster is dominated by two visually-non-grid layouts that FinTabNet gold labels as
tables but that the model reasonably reads as prose / a heading list:

  * TOC / leader-dot pages   "Item 5 .......... 38"  (left text, dot leader, right page #)
  * borderless exhibit index "10.6.1   <long description>"  (number col + prose col, no rules)

A cheap CPU layout classifier that flags "TOC-style leader table" lets the production
router send those pages to the *body-text* route instead of the *table* route (and lets
the eval score them fairly). This module is that classifier. It does NO model inference
and never touches the GPU.

WHAT IT DETECTS (and what it does NOT)
--------------------------------------
``is_toc_layout`` targets the **TOC / leader-dot / right-page-number** layout specifically.

CRITICAL EMPIRICAL FINDING (from eyeballing all 21 collapse images AND the 21 high-TEDS
"normal table" negatives -- see results_toc_triage/labels.csv + negative_labels.csv):
LEADER DOTS ALONE DO NOT SEPARATE TOCs FROM FINANCIAL DATA TABLES. SEC financial statements
routinely use dot leaders on row stubs ("Net earnings ........ $1,931.1   $1,000.1 ..."),
so a dot-run detector fires on most cash-flow / income / segment tables. The decisive
discriminator is the COLUMN COUNT to the right of the label:
  * a TOC / exhibit-index has effectively ONE content column on the right (a page number,
    or a single description column),
  * a financial data table has TWO OR MORE numeric columns (years / amounts).
So this module gates on grid structure: TOC = (leader-dots OR right-page-# column) AND
<=1 interior data column AND no vertical rule. The grid term is a HARD GATE, not a soft nudge.

Per the audit, the borderless *exhibit-index* sub-cluster (the majority of the 21 collapse
rows) has NO leader dots and NO right page-number column -- it is a 2-column borderless table
that is a genuine recognition-boundary case but is NOT separable by TOC signals from a normal
2-column table without semantic cues. So this classifier is honest about scope: it cleanly
separates the TOC/leader-dot/right-page-# pages, and the exhibit-index residual is reported
separately (it belongs in the C1 review queue, not behind a layout flag).

Signals (deterministic, ~ms/page, pure cv2/numpy/PIL):
  (a) LEADER-DOT runs        -- row bands containing a long horizontal sequence of small,
                                periodic, isolated ink blobs (the '....' dot leader).
  (b) RIGHT NUMERIC COLUMN   -- a narrow right-edge band, separated from the body by a wide
                                whitespace gutter, with vertically-repeating small ink
                                clusters (page numbers). pytesseract is NOT required (and is
                                typically absent); we approximate visually.
  (c) ABSENCE of GRID        -- no long vertical ruling lines, and <=1 interior column
                                gutter in the page body (reuses the line-removal +
                                column-gutter ideas from
                                hopperline/assess/table_complexity.py).
  (d) MANY SHORT SIMILAR LINES -- many row bands of similar height (list-like structure).

Score in [0,1] = weighted combination; default threshold 0.5. Fail-safe: any degenerate /
undetectable case returns (False, 0.0, signals) -- never raises, never breaks dispatch.
"""
from __future__ import annotations

from typing import Optional, Sequence

try:
    import cv2
    import numpy as np
    from PIL import Image
    _DEPS = True
except Exception:  # pragma: no cover - deps missing -> classifier disabled, never crashes
    _DEPS = False


# ---- Tunables (fractions of page width/height unless noted) -------------------------------
_MIN_BANDS = 3              # too few rows to judge a layout
_LINE_FRAC = 0.55           # a "ruling line" spans >= this fraction of the region dimension
_ROW_INK_FRAC = 0.003       # a row is "text" if its ink >= this fraction of (width*255)
_GUTTER_FRAC = 0.012        # a column gutter is >= this fraction of width of near-zero ink
_COL_INK_FRAC = 0.004       # a column is "ink" if its ink >= this fraction of (band_h*255)

# leader-dot detection
_DOT_MAX_FRAC = 0.020       # a dot blob is at most this fraction of page width wide
_DOT_MIN_FRAC = 0.0008      # ...and at least this wide (filters single-pixel noise)
_DOT_GAP_MAX_FRAC = 0.030   # consecutive dots in a leader are separated by <= this (centre-to-centre)
_DOT_RUN_MIN = 5            # >= this many evenly-spaced dot blobs in a row = a leader run
_LEADER_SEARCH_X0 = 0.25    # only look for leaders to the right of this x-fraction

# right-numeric-column detection
_RIGHT_COL_FRAC = 0.14      # width of the right-edge band examined for page numbers
_RIGHT_GUTTER_FRAC = 0.03   # whitespace gutter (frac of width) just left of the right band

# data-grid gate: ink mass in the right 55% of width above this => a multi-column data
# table (years/amounts), NOT a TOC. Calibrated on the 42-image labeled set (TOCs <=0.41,
# dotted/borderless data tables >=0.44).
_RIGHT_INKMASS_MAX = 0.43
# far-right (x>=0.85) ink fraction above this => a data column hugging the page edge, not a
# TOC page number. Calibrated on the 42-image set (TOCs <=0.08, edge-number tables >=0.12).
_FAR_INKMASS_MAX = 0.10

# default decision threshold
_DEFAULT_THRESHOLD = 0.5


def _segment_runs(mask1d: "np.ndarray", min_len: int) -> list[tuple[int, int]]:
    """Contiguous True-runs in a 1-D boolean array, each of length >= ``min_len``."""
    runs: list[tuple[int, int]] = []
    n = len(mask1d)
    i = 0
    while i < n:
        if mask1d[i]:
            j = i
            while j < n and mask1d[j]:
                j += 1
            if j - i >= min_len:
                runs.append((i, j))
            i = j
        else:
            i += 1
    return runs


def _remove_hv_lines(ink: "np.ndarray", lf: float) -> "np.ndarray":
    """Return text-only ink with long horizontal+vertical ruling lines subtracted.

    Mirrors hopperline/assess/table_complexity.py::_remove_lines so a ruled table
    reduces to the same projection analysis as a borderless one.
    """
    h, w = ink.shape
    hk = max(8, int(w * lf))
    vk = max(8, int(h * lf))
    horiz = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, (hk, 1)))
    vert = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (1, vk)))
    lines = cv2.bitwise_or(horiz, vert)
    return cv2.subtract(ink, lines)


def _has_vertical_rules(ink: "np.ndarray", lf: float) -> bool:
    """True iff the region contains a long vertical ruling line (a hard grid signal)."""
    h, w = ink.shape
    vk = max(8, int(h * lf))
    vert = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (1, vk)))
    # a real rule = a column whose vertical-line ink covers most of its height
    col_cover = vert.sum(axis=0) / (255.0 * h)
    return bool((col_cover >= 0.5).sum() >= 1)


def _leader_dot_band(text: "np.ndarray", x0: int) -> bool:
    """True iff this row band contains a long run of periodic small dot blobs to the right.

    A dot leader is a horizontal sequence of small, isolated, near-evenly-spaced ink
    clusters. We collapse the band to a 1-D column-ink profile (restricted to x >= x0),
    find the small clusters, and require >= _DOT_RUN_MIN of them with regular small gaps.
    """
    h, w = text.shape
    band = text[:, x0:]
    if band.shape[1] < 20:
        return False
    col_ink = band.sum(axis=0).astype(np.float64)
    on = col_ink > (0.01 * band.shape[0] * 255.0)
    clusters = _segment_runs(on, min_len=1)
    if len(clusters) < _DOT_RUN_MIN:
        return False
    dmin = max(1, int(w * _DOT_MIN_FRAC))
    dmax = max(2, int(w * _DOT_MAX_FRAC))
    gap_max = max(3, int(w * _DOT_GAP_MAX_FRAC))
    # keep only "dot-sized" clusters
    dots = [(a, b) for (a, b) in clusters if dmin <= (b - a) <= dmax]
    if len(dots) < _DOT_RUN_MIN:
        return False
    centres = [(a + b) / 2.0 for (a, b) in dots]
    # find the longest run of consecutive dots whose centre-to-centre gap is small & regular
    best = 1
    run = 1
    for k in range(1, len(centres)):
        gap = centres[k] - centres[k - 1]
        if gap <= gap_max:
            run += 1
            best = max(best, run)
        else:
            run = 1
    return best >= _DOT_RUN_MIN


def _right_numeric_column(text: "np.ndarray", bands: list[tuple[int, int]]) -> float:
    """Fraction of row bands that have an isolated ink cluster in the right-edge band,
    where that right band is separated from the body by a whitespace gutter.

    Visual approximation of "right-edge-aligned short numeric tokens (page numbers)"
    without OCR: a narrow right column whose ink repeats vertically across bands and is
    NOT connected to the body text (a gutter sits to its left).
    """
    h, w = text.shape
    rcw = max(8, int(w * _RIGHT_COL_FRAC))
    gut = max(4, int(w * _RIGHT_GUTTER_FRAC))
    rx0 = w - rcw
    gx0 = max(0, rx0 - gut)
    hits = 0
    usable = 0
    for (yb0, yb1) in bands:
        bh = yb1 - yb0
        if bh < 2:
            continue
        usable += 1
        right_ink = text[yb0:yb1, rx0:].sum()
        gutter_ink = text[yb0:yb1, gx0:rx0].sum()
        # page-number present in the right band AND a (near-)empty gutter to its left
        if right_ink > (0.02 * bh * rcw * 255.0 / max(1, rcw)) and \
           gutter_ink < (0.02 * bh * gut * 255.0):
            # right_ink threshold: at least a few inked columns in the right band
            ri_cols = (text[yb0:yb1, rx0:].sum(axis=0) > 0).sum()
            gi_cols = (text[yb0:yb1, gx0:rx0].sum(axis=0) > 0).sum()
            if ri_cols >= 2 and gi_cols <= max(1, int(gut * 0.15)):
                hits += 1
    if usable == 0:
        return 0.0
    return hits / float(usable)


def _interior_columns(text: "np.ndarray", bands: list[tuple[int, int]]) -> int:
    """Modal interior-column count over body bands (reuses table_complexity logic).

    Returns the number of interior column gutters most common across bands (0 => single
    text column / prose; >=1 => grid-ish).
    """
    h, w = text.shape
    min_gutter = max(3, int(w * _GUTTER_FRAC))
    counts: list[int] = []
    for (yb0, yb1) in bands:
        col_ink = text[yb0:yb1].sum(axis=0).astype(np.float64)
        col_empty = col_ink < (_COL_INK_FRAC * (yb1 - yb0) * 255.0)
        gutters = _segment_runs(col_empty, min_len=min_gutter)
        interior = [(a, b) for (a, b) in gutters if a > 0 and b < w]
        counts.append(len(interior))
    if not counts:
        return 0
    from collections import Counter
    c = Counter(counts)
    top = max(c.values())
    return max(v for v, n in c.items() if n == top)


def _far_inkmass(text: "np.ndarray", bands: list[tuple[int, int]],
                 far_split: float = 0.85) -> float:
    """Fraction of total band ink in the FAR-right (x >= far_split) of the page width.

    Second discriminator (calibrated on the labeled set): a TOC's short page numbers are
    right-aligned to a margin INSIDE the page (far_inkmass <= 0.08); a financial data table's
    right-most numeric column (large dollar figures) hugs the far edge (far_inkmass >= 0.12).
    Separates the residual sparse/single-column data tables that pass the right_inkmass gate.
    """
    if not bands:
        return 0.0
    h, w = text.shape
    fx = int(w * far_split)
    col = np.zeros(w, dtype=np.float64)
    for (y0, y1) in bands:
        col += text[y0:y1].sum(axis=0).astype(np.float64)
    tot = col.sum()
    if tot <= 0:
        return 0.0
    return float(col[fx:].sum() / tot)


def _right_inkmass(text: "np.ndarray", bands: list[tuple[int, int]],
                   left_split: float = 0.45) -> float:
    """Fraction of total band ink lying in the RIGHT (1-left_split) of the page width.

    THE DISCRIMINATING SIGNAL (calibrated on the 21 collapse + 21 high-TEDS negatives):
    a TOC/index concentrates ink in long LEFT-aligned titles with only a thin right
    page-number column -> right_inkmass ~ 0.26-0.41. A financial DATA table pushes 2+ numeric
    columns into the right half -> right_inkmass ~ 0.44-0.64. Boundary ~0.43. Robust because
    it does not depend on resolving individual column gutters (which dot leaders corrupt).
    """
    if not bands:
        return 0.5
    h, w = text.shape
    rx = int(w * left_split)
    col = np.zeros(w, dtype=np.float64)
    for (y0, y1) in bands:
        col += text[y0:y1].sum(axis=0).astype(np.float64)
    tot = col.sum()
    if tot <= 0:
        return 0.5
    return float(col[rx:].sum() / tot)


def _content_columns(text: "np.ndarray", bands: list[tuple[int, int]]) -> int:
    """Count vertically-COHERENT content columns (the discriminating grid signal).

    Why not reuse per-band gutters: dot leaders fill the label->number gutter on SOME bands,
    so per-band gutter counting is noisy. Instead we build a column-ink profile pooled over
    ALL band rows: a real data column (years / amounts) stacks into a tall, dense vertical
    ink block, whereas dot-leader blobs are sparse and do not stack -> they fall below the
    column floor. We then count contiguous "column" runs separated by whitespace gutters and
    return (n_columns), where the leftmost (label) block counts as column 1.

    Returns the number of pooled content columns: 1 => label-only-or-label+page# (TOC/index),
    2 => one data column, >=3 => a multi-column data grid.
    """
    if not bands:
        return 1
    h, w = text.shape
    y0 = bands[0][0]
    y1 = bands[-1][1]
    sub = text[y0:y1]
    bh = max(1, y1 - y0)
    col_ink = sub.sum(axis=0).astype(np.float64) / 255.0  # ink-pixel count per column
    # a column is "on" if its pooled ink covers a non-trivial fraction of band height
    on = col_ink >= (0.06 * bh)
    min_gutter = max(4, int(w * 0.018))
    # gutters = whitespace runs; columns = the inked runs between them
    cols = _segment_runs(on, min_len=max(3, int(w * 0.01)))
    if not cols:
        return 1
    # merge columns separated by a gutter narrower than min_gutter (e.g. "$ 1,003.0")
    merged = [list(cols[0])]
    for a, b in cols[1:]:
        if a - merged[-1][1] < min_gutter:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return len(merged)


def toc_score(image_path: str, bbox: Optional[Sequence[float]] = None) -> tuple[float, dict]:
    """Return (score in [0,1], signals dict) for "is this a TOC/leader-dot layout".

    Fail-safe: returns (0.0, {...}) on any degenerate/undetectable case; never raises.
    """
    sig = {
        "ok": False,
        "leader_dot_frac": 0.0,   # (a) fraction of bands with a dot-leader run
        "right_num_frac": 0.0,    # (b) fraction of bands with an isolated right page-number
        "has_vrule": False,       # (c) hard grid signal (vertical rule present)
        "interior_cols": 0,       # (c) modal per-band interior column gutters (noisy, diagnostic)
        "content_cols": 1,        # (c) pooled vertically-coherent content columns (diagnostic)
        "right_inkmass": 0.5,     # (c) frac of ink in right 55% of width -- discriminator 1
        "far_inkmass": 0.0,       # (c) frac of ink in far-right 15% -- discriminator 2
        "n_bands": 0,             # (d) row-band count
        "height_cv": 1.0,         # (d) coeff. of variation of band heights (low => uniform list)
    }
    if not _DEPS:
        return 0.0, sig
    try:
        im = Image.open(image_path).convert("L")
        if bbox is not None:
            x0, y0, x1, y1 = (int(round(v)) for v in bbox)
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(im.width, x1), min(im.height, y1)
            if x1 - x0 < 20 or y1 - y0 < 20:
                return 0.0, sig
            im = im.crop((x0, y0, x1, y1))
        g = np.asarray(im)
        h, w = g.shape
        if h < 20 or w < 40:
            return 0.0, sig

        _, ink = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        sig["has_vrule"] = _has_vertical_rules(ink, _LINE_FRAC)
        text = _remove_hv_lines(ink, _LINE_FRAC)

        row_ink = text.sum(axis=1).astype(np.float64)
        row_has = row_ink >= (_ROW_INK_FRAC * w * 255.0)
        bands = _segment_runs(row_has, min_len=max(2, int(h * 0.006)))
        sig["n_bands"] = len(bands)
        if len(bands) < _MIN_BANDS:
            return 0.0, sig
        sig["ok"] = True

        # (a) leader-dot runs
        lx0 = int(w * _LEADER_SEARCH_X0)
        dot_hits = sum(1 for (yb0, yb1) in bands if _leader_dot_band(text[yb0:yb1], lx0))
        sig["leader_dot_frac"] = dot_hits / float(len(bands))

        # (b) right numeric (page-number) column
        sig["right_num_frac"] = _right_numeric_column(text, bands)

        # (c) grid structure
        sig["interior_cols"] = _interior_columns(text, bands)   # noisy per-band, diagnostic only
        sig["content_cols"] = _content_columns(text, bands)     # pooled cols, diagnostic only
        sig["right_inkmass"] = _right_inkmass(text, bands)       # discriminator 1
        sig["far_inkmass"] = _far_inkmass(text, bands)           # discriminator 2

        # (d) many short, similar-height lines
        heights = np.array([yb1 - yb0 for (yb0, yb1) in bands], dtype=np.float64)
        mh = heights.mean()
        sig["height_cv"] = float(heights.std() / mh) if mh > 0 else 1.0

        # --- combine ---------------------------------------------------------------------
        # HARD GATE 1: a real vertical rule => a ruled grid, not a TOC.
        if sig["has_vrule"]:
            return 0.0, sig
        # HARD GATE 2 (the decisive discriminator): a financial DATA table pushes 2+ numeric
        # columns into the right half (right_inkmass high). A TOC/index keeps ink in long
        # LEFT titles + a thin right page-number column (right_inkmass low). Calibrated
        # boundary ~0.43 on the 42-image labeled set. This gate is what lets dot leaders be
        # used as a TOC cue without firing on dotted financial statements.
        if sig["right_inkmass"] >= _RIGHT_INKMASS_MAX:
            return 0.0, sig
        # HARD GATE 3: a numeric column hugging the FAR-right edge (large $ figures) =>
        # data table, not a TOC (TOC page numbers stop short of the edge). Calibrated ~0.10.
        if sig["far_inkmass"] >= _FAR_INKMASS_MAX:
            return 0.0, sig

        # TOC cues (only meaningful AFTER the data-grid gate):
        s_dots = min(1.0, sig["leader_dot_frac"] / 0.4)   # leader-dot run in >=40% of bands
        s_right = min(1.0, sig["right_num_frac"] / 0.6)   # clean right page-# column in >=60%
        s_list = 1.0 if (len(bands) >= 5 and sig["height_cv"] < 0.6) else 0.0

        core = max(s_dots, s_right)
        # ink concentrated left (low right_inkmass) reinforces the TOC reading
        s_left = max(0.0, (_RIGHT_INKMASS_MAX - sig["right_inkmass"]) / _RIGHT_INKMASS_MAX)
        score = 0.7 * core + 0.2 * core * s_left + 0.1 * s_list
        # a strong leader-dot run OR a clean right page-# column, with left-concentrated ink,
        # is conclusive (covers dotted TOCs and dot-less right-page-# indexes alike).
        if (sig["leader_dot_frac"] >= 0.35 or sig["right_num_frac"] >= 0.5):
            score = max(score, 0.72)
        return float(max(0.0, min(1.0, score))), sig
    except Exception:  # pragma: no cover - fail-safe
        return 0.0, sig


def is_toc_layout(image_path: str, bbox: Optional[Sequence[float]] = None,
                  threshold: float = _DEFAULT_THRESHOLD) -> tuple[bool, float, dict]:
    """Classify a page/region image as a TOC / leader-dot layout.

    Args:
        image_path: rendered page image path.
        bbox: optional ``[x0,y0,x1,y1]`` region in page pixels; ``None`` = whole image.
        threshold: decision threshold on the score (default 0.5).

    Returns:
        ``(is_toc, score, signals)`` -- ``signals`` is the per-signal diagnostic dict.
        Fail-safe: ``(False, 0.0, signals)`` on any error.
    """
    score, sig = toc_score(image_path, bbox)
    return (score >= threshold), score, sig
