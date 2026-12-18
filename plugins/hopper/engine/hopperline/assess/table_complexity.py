"""Auto spanning/merged-table detector (assess-time, CPU, no model).

G2's region-heuristic proxy (>=2 table regions OR >=50% page area) fired **0 times**
on the real-corpus benchmark — it routes on table
SIZE, not table STRUCTURE. This module replaces it with a real structure signal: does a
table region actually contain horizontally-**spanning / merged** cells (the case where the
native Nemotron-Parse champion beats GLM-OCR)?

Method (borderless- AND ruled-friendly, deterministic, ~ms/table):
  1. Crop the table region from the rendered page image.
  2. Otsu-binarize -> ink mask (text = foreground).
  3. Remove long horizontal + vertical RULING lines (morphology) -> text-only mask, so a
     ruled table reduces to the same projection analysis as a borderless one (the rules
     don't masquerade as column content).
  4. Segment ROW BANDS via horizontal whitespace gaps; per band count COLUMNS = (interior
     vertical-whitespace gutters) + 1.
  5. ``body_mode`` = the modal column count over the body bands (the regular grid width).
  6. **Header/body column contrast** (the discriminating signal, calibrated on real gold —
     POS mean 0.48 vs NEG 0.23): a colspan/merged HEADER cell merges body columns, so the
     header band shows FEWER columns than ``body_mode``.
       sigA = max(0, body_mode - header_cols) / body_mode      # colspan-header signal
       sigB = fraction of bands with fewer columns than body_mode   # merged-row signal
       ``spanning_score`` = max(sigA, 0.6 * sigB)
  7. ``is_spanning`` = ``spanning_score >= threshold`` (threshold calibrated on real gold;
     see `validate_spanning_detector.py`).

Targets COLSPAN (horizontal spanning) — the dominant, detectable "complex" case (multi-column
headers, merged section rows). Pure ``cv2``/``numpy``/``PIL``. An earlier "boundary-crossing"
variant did NOT separate the classes (POS 0.36 ~= NEG 0.33); the header/body contrast does.
"""
from __future__ import annotations

from typing import Optional, Sequence

try:
    import cv2
    import numpy as np
    from PIL import Image
    _DEPS = True
except Exception:  # pragma: no cover - deps missing -> detector disabled, never crashes
    _DEPS = False


# Tunables (fractions of table width/height unless noted). Calibrated on real gold.
_MIN_BANDS = 3            # too few rows to judge a grid
_MIN_BOUNDARIES = 1       # need >=1 interior column boundary (>=2 columns)
_LINE_FRAC = 0.6          # a "ruling line" spans >= this fraction of the region dimension
_ROW_INK_FRAC = 0.004     # a row is "text" if its ink >= this fraction of (width*255)
_GUTTER_FRAC = 0.012      # a column gutter is >= this fraction of width of near-zero ink
_COL_INK_FRAC = 0.004     # a column is "ink" if its ink >= this fraction of (band_h*255)
_BOUNDARY_TOL_FRAC = 0.015  # cluster gutter centers within this fraction of width
_MODAL_PRESENT_FRAC = 0.55  # a boundary is "modal" if present in >= this fraction of bands


def _mode(vals: Sequence[int]) -> int:
    """Most common value (ties -> the larger, i.e. the fuller grid width)."""
    from collections import Counter
    if not vals:
        raise ValueError("empty")
    counts = Counter(vals)
    top = max(counts.values())
    return max(v for v, c in counts.items() if c == top)


def _segment_runs(mask1d: np.ndarray, min_len: int) -> list[tuple[int, int]]:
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


def _remove_lines(ink: np.ndarray, lf: float) -> np.ndarray:
    """Return text-only ink with long horizontal+vertical ruling lines subtracted."""
    h, w = ink.shape
    hk = max(8, int(w * lf))
    vk = max(8, int(h * lf))
    horiz = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, (hk, 1)))
    vert = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (1, vk)))
    lines = cv2.bitwise_or(horiz, vert)
    return cv2.subtract(ink, lines)


def spanning_score(image_path: str, bbox: Optional[Sequence[float]] = None) -> float:
    """Probability-ish [0,1] that the table region has colspan/merged cells.

    Args:
        image_path: rendered page image (``PageAssessment.image_path``).
        bbox: ``[x0,y0,x1,y1]`` table region in page pixels; ``None`` = whole image.

    Returns:
        Fraction of row bands whose text crosses a modal column boundary (0.0 on any
        degenerate/undetectable case — fail-safe, never raises).
    """
    if not _DEPS:
        return 0.0
    try:
        im = Image.open(image_path).convert("L")
        if bbox is not None:
            x0, y0, x1, y1 = (int(round(v)) for v in bbox)
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(im.width, x1), min(im.height, y1)
            if x1 - x0 < 20 or y1 - y0 < 20:
                return 0.0
            im = im.crop((x0, y0, x1, y1))
        g = np.asarray(im)
        h, w = g.shape
        if h < 20 or w < 20:
            return 0.0

        # 1. binarize (Otsu, text -> 255) and strip ruling lines -> text-only
        _, ink = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        text = _remove_lines(ink, _LINE_FRAC)

        # 2. row bands: rows whose text-ink clears a small floor
        row_ink = text.sum(axis=1).astype(np.float64)
        row_has = row_ink >= (_ROW_INK_FRAC * w * 255.0)
        bands = _segment_runs(row_has, min_len=max(3, int(h * 0.008)))
        if len(bands) < _MIN_BANDS:
            return 0.0

        # 3. per-band COLUMN COUNT = (interior vertical-whitespace gutters) + 1
        min_gutter = max(3, int(w * _GUTTER_FRAC))

        def _ncols(yb0: int, yb1: int) -> int:
            col_ink = text[yb0:yb1].sum(axis=0).astype(np.float64)
            col_empty = col_ink < (_COL_INK_FRAC * (yb1 - yb0) * 255.0)
            gutters = _segment_runs(col_empty, min_len=min_gutter)
            interior = [(a, b) for (a, b) in gutters if a > 0 and b < w]
            return len(interior) + 1

        ncols = [_ncols(yb0, yb1) for (yb0, yb1) in bands]

        # 4. body modal column count (the regular grid width), from the body bands
        body = ncols[1:] if len(ncols) > 1 else ncols
        try:
            body_mode = int(_mode(body))
        except Exception:
            return 0.0
        if body_mode < _MIN_BOUNDARIES + 1:   # < 2 columns -> not a grid table
            return 0.0

        # 5. header/body column CONTRAST (the calibrated signal):
        #    sigA = colspan-header (top band has fewer columns than the body grid)
        #    sigB = merged-row fraction (bands with fewer columns than the body grid)
        header_cols = min(ncols[0], ncols[1]) if len(ncols) > 1 else ncols[0]
        sig_a = max(0, body_mode - header_cols) / float(body_mode)
        sig_b = sum(1 for c in ncols if c < body_mode) / float(len(ncols))
        return max(sig_a, 0.6 * sig_b)
    except Exception:  # pragma: no cover - fail-safe: never break dispatch
        return 0.0


def is_spanning(image_path: str, bbox: Optional[Sequence[float]] = None,
                threshold: float = 0.18) -> bool:
    """True iff the table region looks like it has colspan/merged cells.

    ``threshold`` default 0.18 calibrated on `nemotron_table_gold` (see
    `validate_spanning_detector.py`); override via cfg ``complex_table_span_threshold``.
    """
    return spanning_score(image_path, bbox) >= threshold
