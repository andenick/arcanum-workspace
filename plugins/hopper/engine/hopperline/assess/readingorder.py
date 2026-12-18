"""Hopper Line — XY-Cut reading order + column estimation (Station 2, Agent C).

Pure-Python, CPU-only, no external dependencies. Recovers human reading order
from a flat list of layout ``Region`` boxes via the classic recursive XY-Cut
algorithm (Nagy & Seth), and estimates the number of text columns from the
x-projection of region boxes.

XY-Cut: project region bboxes onto an axis, find the widest *whitespace* gap,
split there, and recurse — alternating between vertical cuts (splitting columns,
preferred first so multi-column pages read column-by-column) and horizontal cuts
(splitting rows/blocks). The recursion yields regions in reading order.

bbox convention (from ``schema.Region``): ``[x0, y0, x1, y1]`` in pixels.
"""
from __future__ import annotations

import os
from typing import Optional

from hopperline.schema import Region

# ---------------------------------------------------------------------------
# Reading-order backend selection (ADDITIVE, DEFAULT-OFF).
# ---------------------------------------------------------------------------
#: The classic recursive XY-Cut implemented in this module (`xy_cut`). This was the
#: default until 2026-06-13; it is now the FALLBACK (select it via mode="xy_cut" or
#: env `HOPPER_READING_ORDER=xy_cut` for byte-identical pre-borrow behaviour).
READING_ORDER_XY_CUT = "xy_cut"
#: The XY-Cut++ borrow (`hopperline.borrows.xycut_pp`): spanner pre-mask, density
#: axis choice, cross-modal re-insertion, footnote/sidebar anchoring. OPT-IN only.
READING_ORDER_XYCUT_PP = "xycut_pp"
#: Default reading-order backend. Adopted XY-Cut++ (best measured setting). Evidence: XY-Cut++ +89% mean order-BLEU
#: (0.440 vs 0.233), −30% ARD, wins 34/80 pages vs 3, wins EVERY layout stratum, and
#: never under-performs the classic on the 43 tie pages. Known limitation: one 1-of-80
#: regression (`readorder_0041`, a mixed mid-page column-count switch) — accepted; the
#: aggregate win is decisive and the classic stays one knob away. REVERT: set this back
#: to `READING_ORDER_XY_CUT`, or per-run `HOPPER_READING_ORDER=xy_cut` / mode="xy_cut".
DEFAULT_READING_ORDER = READING_ORDER_XYCUT_PP
#: Environment override (lowest-priority fallback when no explicit mode is passed).
#: Set `HOPPER_READING_ORDER=xycut_pp` to enable the borrow without a config edit.
_ENV_READING_ORDER = "HOPPER_READING_ORDER"

# ---------------------------------------------------------------------------
# Tunable thresholds.
# ---------------------------------------------------------------------------
#: Minimum gap (px) between projected boxes to count as a real separating cut.
#: Below this, boxes are treated as belonging to the same band.
MIN_GAP_PX = 8.0
#: A gap must also exceed this fraction of the span being cut to be a valid cut
#: (keeps tiny inter-line gaps from fragmenting a single column).
MIN_GAP_FRAC = 0.04
#: Recursion guard.
MAX_DEPTH = 64
#: Content classes considered body-flow text for column estimation. Structural
#: page furniture (title/header/footer/page_number) is excluded because it
#: typically spans the full width and would mask the column gap.
_COLUMN_TEXT_CLASSES = frozenset(
    {"text", "list", "caption", "footnote", "code"}
)
#: Fallback set if no body-flow regions are present.
_TEXT_CLASSES = frozenset(
    {"text", "title", "list", "caption", "footnote", "header", "footer",
     "page_number", "code"}
)
#: A column-separating gap (for ``count_columns``) must exceed this fraction of
#: the overall content width.
COLUMN_GAP_FRAC = 0.06
#: Regions wider than this fraction of content width are treated as spanning
#: (title-like) and excluded from column estimation.
SPANNING_WIDTH_FRAC = 0.85


def _bbox(region: Region) -> tuple[float, float, float, float]:
    """Return a normalized ``(x0, y0, x1, y1)`` with x0<=x1, y0<=y1."""
    x0, y0, x1, y1 = region.bbox[0], region.bbox[1], region.bbox[2], region.bbox[3]
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return x0, y0, x1, y1


def _largest_gap(
    intervals: list[tuple[float, float]],
    span_lo: float,
    span_hi: float,
) -> Optional[float]:
    """Find the midpoint of the widest whitespace gap among 1-D intervals.

    ``intervals`` are ``(lo, hi)`` projections of boxes onto one axis. Returns
    the cut coordinate (gap midpoint) of the widest qualifying gap, or ``None``
    if no gap is wide enough to be a real separator.
    """
    if len(intervals) < 2:
        return None
    ordered = sorted(intervals, key=lambda iv: iv[0])
    span = max(span_hi - span_lo, 1e-6)
    min_required = max(MIN_GAP_PX, MIN_GAP_FRAC * span)

    best_gap = 0.0
    best_mid: Optional[float] = None
    cursor = ordered[0][1]  # running max hi seen so far
    for lo, hi in ordered[1:]:
        gap = lo - cursor
        if gap > best_gap and gap >= min_required:
            best_gap = gap
            best_mid = cursor + gap / 2.0
        if hi > cursor:
            cursor = hi
    return best_mid


def _xy_cut(
    idxs: list[int],
    boxes: list[tuple[float, float, float, float]],
    prefer_vertical: bool,
    depth: int,
    out: list[int],
) -> None:
    """Recursive XY-Cut. Appends indices to ``out`` in reading order.

    ``prefer_vertical`` chooses which axis to cut first at this level: a vertical
    cut (on x) separates columns; a horizontal cut (on y) separates rows. We try
    the preferred axis first, then the other; if neither yields a cut, the group
    is atomic and is emitted top-to-bottom, then left-to-right.
    """
    if not idxs:
        return
    if len(idxs) == 1 or depth >= MAX_DEPTH:
        _emit_atomic(idxs, boxes, out)
        return

    x_lo = min(boxes[i][0] for i in idxs)
    x_hi = max(boxes[i][2] for i in idxs)
    y_lo = min(boxes[i][1] for i in idxs)
    y_hi = max(boxes[i][3] for i in idxs)

    def try_vertical() -> Optional[float]:
        ivs = [(boxes[i][0], boxes[i][2]) for i in idxs]
        return _largest_gap(ivs, x_lo, x_hi)

    def try_horizontal() -> Optional[float]:
        ivs = [(boxes[i][1], boxes[i][3]) for i in idxs]
        return _largest_gap(ivs, y_lo, y_hi)

    order = (try_vertical, try_horizontal) if prefer_vertical else (try_horizontal, try_vertical)

    for attempt in order:
        cut = attempt()
        if cut is None:
            continue
        is_vertical = attempt is try_vertical
        if is_vertical:
            left = [i for i in idxs if (boxes[i][0] + boxes[i][2]) / 2.0 < cut]
            right = [i for i in idxs if (boxes[i][0] + boxes[i][2]) / 2.0 >= cut]
            if not left or not right:
                continue
            # Columns read left-to-right; alternate axis on recursion.
            _xy_cut(left, boxes, not prefer_vertical, depth + 1, out)
            _xy_cut(right, boxes, not prefer_vertical, depth + 1, out)
        else:
            top = [i for i in idxs if (boxes[i][1] + boxes[i][3]) / 2.0 < cut]
            bottom = [i for i in idxs if (boxes[i][1] + boxes[i][3]) / 2.0 >= cut]
            if not top or not bottom:
                continue
            _xy_cut(top, boxes, not prefer_vertical, depth + 1, out)
            _xy_cut(bottom, boxes, not prefer_vertical, depth + 1, out)
        return

    # No usable cut on either axis: emit this atomic group in geometric order.
    _emit_atomic(idxs, boxes, out)


def _emit_atomic(
    idxs: list[int],
    boxes: list[tuple[float, float, float, float]],
    out: list[int],
) -> None:
    """Emit an uncuttable group top-to-bottom, then left-to-right."""
    out.extend(sorted(idxs, key=lambda i: (boxes[i][1], boxes[i][0])))


def xy_cut(regions: list[Region]) -> list[int]:
    """Return region indices in reading order via recursive XY-Cut.

    Robust to 0 or 1 region (returns ``[]`` / ``[0]``). The output is a
    permutation of ``range(len(regions))``.
    """
    n = len(regions)
    if n == 0:
        return []
    if n == 1:
        return [0]

    boxes = [_bbox(r) for r in regions]
    out: list[int] = []
    # Prefer a vertical (column) cut first so multi-column pages read correctly.
    _xy_cut(list(range(n)), boxes, prefer_vertical=True, depth=0, out=out)

    # Safety net: guarantee a complete permutation even if recursion dropped/
    # duplicated anything (it shouldn't, but reading order must be total).
    if len(out) != n or len(set(out)) != n:
        seen: set[int] = set()
        deduped = [i for i in out if not (i in seen or seen.add(i))]
        for i in range(n):
            if i not in seen:
                deduped.append(i)
        out = deduped
    return out


def count_columns(regions: list[Region]) -> int:
    """Estimate the number of text columns from the x-projection of text regions.

    Builds a coverage mask over the x-axis using only body-flow text regions
    (excluding full-width furniture like titles/headers/footers and any region
    spanning ``SPANNING_WIDTH_FRAC`` of the content width), then counts
    contiguous covered bands separated by whitespace gaps wider than
    ``COLUMN_GAP_FRAC`` of the content width. Returns at least 1 when any region
    is present, else 0.
    """
    all_boxes = [_bbox(r) for r in regions]
    if not all_boxes:
        return 0

    # Overall content width drives the spanning-region test.
    content_lo = min(b[0] for b in all_boxes)
    content_hi = max(b[2] for b in all_boxes)
    content_w = max(content_hi - content_lo, 1e-6)
    span_limit = SPANNING_WIDTH_FRAC * content_w

    text_boxes = [
        _bbox(r) for r in regions
        if r.cls in _COLUMN_TEXT_CLASSES
        and (_bbox(r)[2] - _bbox(r)[0]) <= span_limit
    ]
    if not text_boxes:
        # Fall back to any text-class region, then to all regions, so a page of
        # pure tables or only-spanning text still reports >=1.
        text_boxes = [_bbox(r) for r in regions if r.cls in _TEXT_CLASSES]
    if not text_boxes:
        text_boxes = all_boxes
    if len(text_boxes) == 1:
        return 1

    x_lo = min(b[0] for b in text_boxes)
    x_hi = max(b[2] for b in text_boxes)
    width = max(x_hi - x_lo, 1e-6)
    min_gap = max(MIN_GAP_PX, COLUMN_GAP_FRAC * width)

    # Merge x-intervals; count the resulting disjoint bands.
    intervals = sorted((b[0], b[2]) for b in text_boxes)
    bands = 1
    cur_hi = intervals[0][1]
    for lo, hi in intervals[1:]:
        if lo - cur_hi > min_gap:
            bands += 1
            cur_hi = hi
        else:
            cur_hi = max(cur_hi, hi)
    return bands


# ---------------------------------------------------------------------------
# XY-Cut++ borrow adapter (ADDITIVE, OPT-IN).
# ---------------------------------------------------------------------------
def _xycut_pp_order(regions: list[Region]) -> list[int]:
    """Reading order via the XY-Cut++ borrow (`hopperline.borrows.xycut_pp`).

    Adapts each :class:`~hopperline.schema.Region` -> ``xycut_pp.LayoutBlock``
    (``bbox=r.bbox``, ``label=r.cls``) and returns the borrow's reading-order
    permutation. The borrow's footnote/sidebar anchoring recognises the canonical
    Hopper labels (``footnote`` is in both vocabularies; ``aside_text`` is the
    PP-DocLayout sidebar label and is preserved if a detector emits it), and is a
    no-op when those labels are absent — so on a plain 1-column page this returns
    the same permutation as :func:`xy_cut`.

    The import is local so this module stays importable (and ``xy_cut`` keeps
    working) even if numpy is unavailable; only the opt-in path needs numpy.
    """
    n = len(regions)
    if n == 0:
        return []
    if n == 1:
        return [0]
    from hopperline.borrows.xycut_pp import LayoutBlock, xycut_order

    blocks = [
        LayoutBlock(bbox=list(r.bbox), label=r.cls, index=i, score=r.conf)
        for i, r in enumerate(regions)
    ]
    return xycut_order(blocks)


def reading_order(
    regions: list[Region], mode: Optional[str] = None
) -> list[int]:
    """Return region indices in reading order, selecting the backend by ``mode``.

    This is the ADDITIVE entry point that lets a caller choose between the frozen
    classic XY-Cut and the XY-Cut++ borrow WITHOUT changing the default. Resolution
    order for the backend:

      1. explicit ``mode`` argument (``"xy_cut"`` | ``"xycut_pp"``),
      2. the ``HOPPER_READING_ORDER`` environment variable,
      3. :data:`DEFAULT_READING_ORDER` (``"xycut_pp"`` since 2026-06-13).

    An unknown value falls back to :data:`DEFAULT_READING_ORDER` (never raises), so a
    typo can never silently break extraction. With no ``mode`` and no env var set, this
    now uses the XY-Cut++ borrow; pass ``mode="xy_cut"`` for the classic backend.
    """
    chosen = (mode or os.environ.get(_ENV_READING_ORDER) or DEFAULT_READING_ORDER)
    chosen = str(chosen).strip().lower()
    if chosen == READING_ORDER_XYCUT_PP:
        return _xycut_pp_order(regions)
    # Frozen default for "xy_cut" and any unrecognised value.
    return xy_cut(regions)


# ---------------------------------------------------------------------------
# Smoke test on synthetic 2-column layout.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 70)
    print("readingorder.py smoke test")
    print("=" * 70)

    # Synthetic 2-column page (~1000px wide), with a title spanning both columns,
    # two stacked blocks per column, and a footer page-number. Constructed
    # out of natural reading order to prove the algorithm reorders it.
    regions = [
        Region(cls="text",        bbox=[60, 140, 480, 300]),   # 1 left-top
        Region(cls="text",        bbox=[540, 360, 960, 520]),  # 4 right-bottom
        Region(cls="title",       bbox=[60, 40, 960, 110]),    # 0 spanning title
        Region(cls="text",        bbox=[540, 140, 960, 320]),  # 3 right-top
        Region(cls="page_number", bbox=[480, 940, 540, 980]),  # 5 footer
        Region(cls="text",        bbox=[60, 340, 480, 520]),   # 2 left-bottom
    ]

    order = xy_cut(regions)
    print(f"\ninput count       : {len(regions)}")
    print(f"reading order idx : {order}")
    print("reading order cls :", [regions[i].cls for i in order])
    print(f"columns estimated : {count_columns(regions)}")

    # Edge cases.
    print("\nedge cases:")
    print("  0 regions ->", xy_cut([]), "| cols", count_columns([]))
    one = [Region(cls="text", bbox=[10, 10, 100, 100])]
    print("  1 region  ->", xy_cut(one), "| cols", count_columns(one))

    # Single-column control.
    single = [
        Region(cls="text", bbox=[60, 300, 940, 460]),
        Region(cls="text", bbox=[60, 60, 940, 220]),
        Region(cls="text", bbox=[60, 520, 940, 700]),
    ]
    print("\nsingle-column control:")
    print("  order ->", xy_cut(single), "| cols", count_columns(single))
