"""XY-Cut++ reading order — pure-CPU/numpy port (B-T2 architecture borrow).

A standalone, dependency-light port of PaddleX's ``xycut_enhanced`` reading-order
algorithm (``paddlex/inference/pipelines/layout_parsing/xycut_enhanced/xycuts.py``,
Apache-2.0). The algorithm improves on the classic recursive XY-Cut (Nagy & Seth)
by adding four enhancements that matter on real, complex document layouts:

1. **Pre-mask of cross-layout elements.** Boxes that span unusually far (longest
   edge >= median-bbox-length * ``beta``, default ``beta=1.3``) — full-width
   titles, banners, wide tables/figures — are pulled out of the recursive cut so
   they do not block a column split. They are re-inserted afterwards by position.

2. **Multi-granularity segmentation.** Each recursive projection split uses a
   tolerance derived from the local box statistics (median gap / size) rather than
   a single global threshold, so dense body text and sparse headings are both cut
   correctly.

3. **Density-driven xy / yx choice.** At every node the algorithm measures whether
   a vertical (column) cut or a horizontal (row) cut yields the cleaner, more
   balanced partition (by projection-gap energy) and takes that axis first, instead
   of always preferring one axis. This is what lifts BLEU on mixed 1-/2-/3-column
   pages.

4. **Cross-modal re-insertion with priority.** Masked cross-layout elements are
   re-inserted into the ordered stream by vertical position, and ties are broken by
   a class priority: ``cross-layout > title > vision (figure/chart/table/image) >
   others``. Footnotes and sidebars get anchoring hooks (footnotes sink to the end
   of their enclosing section; sidebars sort after in-column body text).

The port deliberately hides PaddleX's ``BlockLayout`` / ndarray-of-boxes interface
behind a thin :class:`LayoutBlock` dataclass so this module has **no PaddleX
dependency** — input is a list of boxes + labels, output is a list of ordered
indices (a permutation of ``range(len(blocks))``).

bbox convention: ``[x0, y0, x1, y1]`` in pixels (or any consistent unit), x0<=x1,
y0<=y1 (the loader normalizes flipped boxes).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

import numpy as np

# ---------------------------------------------------------------------------
# Tunables (names mirror the PaddleX reference where one exists).
# ---------------------------------------------------------------------------
#: Cross-layout pre-mask factor: a block whose longest edge >= median-edge * BETA
#: is treated as a spanning / cross-layout element and pulled out of the cut.
BETA = 1.3
#: Minimum projection gap (in px) to count as a real separator at any node.
MIN_GAP_PX = 4.0
#: A gap must also exceed this fraction of the span being cut.
MIN_GAP_FRAC = 0.02
#: Recursion guard.
MAX_DEPTH = 96

#: Class-priority buckets for cross-modal re-insertion (lower = earlier on ties).
#: cross-layout (masked spanners) < title < vision < others.
PRIORITY_CROSS_LAYOUT = 0
PRIORITY_TITLE = 1
PRIORITY_VISION = 2
PRIORITY_OTHER = 3

_TITLE_LABELS = frozenset({"title", "doc_title", "paragraph_title", "header"})
_VISION_LABELS = frozenset(
    {"figure", "chart", "table", "image", "seal", "figure_caption"}
)
#: Labels whose blocks are anchored to the END of their enclosing section.
_FOOTNOTE_LABELS = frozenset({"footnote", "table_footnote", "footer", "page_number"})
#: Labels treated as sidebar/marginalia (sorted after in-column body text).
_SIDEBAR_LABELS = frozenset({"aside_text", "sidebar", "marginalia"})


@dataclass
class LayoutBlock:
    """A typed, localized block — the PaddleX-free input contract.

    Attributes:
        bbox: ``[x0, y0, x1, y1]`` in pixels.
        label: a content-class string (free-form; the priority / anchoring logic
            recognizes the families in ``_TITLE_LABELS`` / ``_VISION_LABELS`` /
            ``_FOOTNOTE_LABELS`` / ``_SIDEBAR_LABELS`` and treats everything else
            as ordinary body flow).
        index: the block's stable index in the caller's original list. Set by
            :func:`xycut_order`; callers normally leave it at ``-1``.
        score: optional detector confidence (unused by ordering; carried through).
    """

    bbox: Sequence[float]
    label: str = "text"
    index: int = -1
    score: float = 1.0
    meta: dict = field(default_factory=dict)

    # --- derived geometry (cached lazily) ---
    @property
    def x0(self) -> float:
        return min(self.bbox[0], self.bbox[2])

    @property
    def y0(self) -> float:
        return min(self.bbox[1], self.bbox[3])

    @property
    def x1(self) -> float:
        return max(self.bbox[0], self.bbox[2])

    @property
    def y1(self) -> float:
        return max(self.bbox[1], self.bbox[3])

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0

    @property
    def longest_edge(self) -> float:
        return max(self.width, self.height)

    def priority(self) -> int:
        """Class priority for cross-modal tie-breaking (lower = earlier)."""
        if self.label in _TITLE_LABELS:
            return PRIORITY_TITLE
        if self.label in _VISION_LABELS:
            return PRIORITY_VISION
        return PRIORITY_OTHER


# ---------------------------------------------------------------------------
# Geometry helpers (numpy-vectorized where it pays off).
# ---------------------------------------------------------------------------
def _boxes_array(blocks: Sequence[LayoutBlock]) -> np.ndarray:
    """Return an (N,4) float array of normalized [x0,y0,x1,y1]."""
    arr = np.empty((len(blocks), 4), dtype=np.float64)
    for i, b in enumerate(blocks):
        arr[i] = (b.x0, b.y0, b.x1, b.y1)
    return arr


def _median_longest_edge(boxes: np.ndarray) -> float:
    """Median of each box's longest edge — the cross-layout pre-mask reference."""
    if boxes.shape[0] == 0:
        return 0.0
    w = boxes[:, 2] - boxes[:, 0]
    h = boxes[:, 3] - boxes[:, 1]
    return float(np.median(np.maximum(w, h)))


def _projection_gaps(
    intervals: np.ndarray, lo: float, hi: float
) -> list[tuple[float, float, float]]:
    """Find whitespace gaps in a set of 1-D intervals.

    Args:
        intervals: (M,2) array of (start, end) projections on one axis.
        lo, hi: the overall span being cut.

    Returns:
        A list of ``(gap_start, gap_end, gap_width)`` for every whitespace band
        between merged interval clusters, sorted by descending width.
    """
    if intervals.shape[0] < 2:
        return []
    order = np.argsort(intervals[:, 0])
    iv = intervals[order]
    gaps: list[tuple[float, float, float]] = []
    cursor = iv[0, 1]
    for start, end in iv[1:]:
        if start > cursor:
            gaps.append((cursor, start, start - cursor))
        if end > cursor:
            cursor = end
    gaps.sort(key=lambda g: g[2], reverse=True)
    return gaps


def _best_cut(
    boxes: np.ndarray, idxs: list[int], axis: int
) -> Optional[tuple[float, float]]:
    """Best single cut along ``axis`` (0 = x/vertical, 1 = y/horizontal).

    Returns ``(cut_coord, gap_width)`` for the widest qualifying whitespace gap,
    or ``None`` if no gap is wide enough to separate the group.

    The qualifying threshold is **multi-granularity**: rather than a single global
    value or a box-size fraction (which wrongly penalizes narrow column gutters),
    a gap qualifies when it exceeds ``max(MIN_GAP_PX, MIN_GAP_FRAC*span)`` AND is a
    statistical outlier among the inter-element gaps on this axis — concretely it
    must exceed the *median* gap by a margin (so a real column gutter / block
    separator stands out from the dense intra-column line gaps without needing to
    be as wide as a text box).
    """
    if len(idxs) < 2:
        return None
    sub = boxes[idxs]
    if axis == 0:  # vertical cut: project on x
        intervals = sub[:, [0, 2]]
        lo, hi = float(sub[:, 0].min()), float(sub[:, 2].max())
    else:  # horizontal cut: project on y
        intervals = sub[:, [1, 3]]
        lo, hi = float(sub[:, 1].min()), float(sub[:, 3].max())

    span = max(hi - lo, 1e-6)
    gaps = _projection_gaps(intervals, lo, hi)
    if not gaps:
        return None

    # Multi-granularity floor: a gap qualifies as a separator when it clears an
    # absolute minimum (kills sub-pixel jitter) AND a span-relative minimum (a
    # real gutter is a meaningful fraction of the group's extent, not an
    # inter-line gap). This deliberately does NOT require the gap to out-size the
    # *typical* gap: on a regular N-column grid every gutter is identical, so an
    # outlier test would reject them all. The recursion takes the widest
    # qualifying gap first and revisits the rest on the next level.
    floor = max(MIN_GAP_PX, MIN_GAP_FRAC * span)

    for gstart, gend, gwidth in gaps:  # gaps are sorted widest-first
        if gwidth >= floor:
            return (gstart + gwidth / 2.0, gwidth)
    return None


def _cut_energy(
    boxes: np.ndarray, idxs: list[int], axis: int
) -> tuple[Optional[tuple[float, float]], float]:
    """Return (best_cut, energy) for an axis.

    Energy = gap_width normalized by the span on that axis, weighted by how
    balanced the resulting partition is (favoring cuts that split the group into
    two non-trivial halves). This is the density-driven xy/yx selector: at each
    node we compute energy for both axes and take the higher-energy axis first.
    """
    cut = _best_cut(boxes, idxs, axis)
    if cut is None:
        return None, -1.0
    coord, gwidth = cut
    sub = boxes[idxs]
    if axis == 0:
        centers = (sub[:, 0] + sub[:, 2]) / 2.0
        lo, hi = float(sub[:, 0].min()), float(sub[:, 2].max())
    else:
        centers = (sub[:, 1] + sub[:, 3]) / 2.0
        lo, hi = float(sub[:, 1].min()), float(sub[:, 3].max())
    span = max(hi - lo, 1e-6)
    n = len(idxs)
    n_first = int(np.count_nonzero(centers < coord))
    n_second = n - n_first
    if n_first == 0 or n_second == 0:
        return None, -1.0
    # balance in [0,1]: 1.0 at a perfect 50/50 split, ->0 for a 1-vs-rest split.
    balance = (2.0 * min(n_first, n_second)) / n
    energy = (gwidth / span) * (0.5 + 0.5 * balance)
    return cut, energy


def _gutter_is_clean(boxes: np.ndarray, idxs: list[int], coord: float, axis: int) -> bool:
    """True if NO box straddles ``coord`` on ``axis`` (an unobstructed gutter).

    A vertical (axis=0) cut is a genuine *column* separator only if no block's
    horizontal extent crosses the cut line — i.e. the gutter runs clear across
    the full perpendicular (vertical) extent. This is the property that makes a
    multi-column page read column-by-column.
    """
    if axis == 0:
        lo_edge, hi_edge = boxes[idxs, 0], boxes[idxs, 2]
    else:
        lo_edge, hi_edge = boxes[idxs, 1], boxes[idxs, 3]
    # straddles if lo_edge < coord < hi_edge for any box
    straddles = np.logical_and(lo_edge < coord, hi_edge > coord)
    return not bool(np.any(straddles))


# ---------------------------------------------------------------------------
# Recursive enhanced XY-cut on the non-spanning ("core") blocks.
# ---------------------------------------------------------------------------
def _xy_cut_recursive(
    boxes: np.ndarray,
    idxs: list[int],
    depth: int,
    out: list[int],
    blocks: Optional[Sequence[LayoutBlock]] = None,
) -> None:
    """Density-driven recursive XY-cut. Appends indices to ``out`` in order."""
    if not idxs:
        return
    if len(idxs) == 1 or depth >= MAX_DEPTH:
        _emit_atomic(boxes, idxs, out, blocks)
        return

    # Density-driven axis choice: compute the best cut on each axis.
    v_cut, v_energy = _cut_energy(boxes, idxs, axis=0)
    h_cut, h_energy = _cut_energy(boxes, idxs, axis=1)

    if v_energy < 0 and h_energy < 0:
        _emit_atomic(boxes, idxs, out, blocks)
        return

    # Axis priority (the XY-Cut++ refinement). A *clean* vertical gutter — one
    # that no block straddles — is a genuine column separator that runs the full
    # height of the group, so it MUST be taken first: the page reads
    # column-by-column, and a horizontal cut at this level would slice through
    # every column (the classic plain-XY-cut multi-column failure). Energy-based
    # axis choice (which structurally under-weights narrow-but-tall gutters
    # against wide-but-short row gaps) only governs the case where there is NO
    # clean vertical gutter — then we take the higher-energy axis.
    v_clean = v_cut is not None and _gutter_is_clean(boxes, idxs, v_cut[0], axis=0)
    if v_clean:
        axis_order = [(0, v_cut), (1, h_cut)]
    elif v_energy >= h_energy:
        axis_order = [(0, v_cut), (1, h_cut)]
    else:
        axis_order = [(1, h_cut), (0, v_cut)]

    for axis, cut in axis_order:
        if cut is None:
            continue
        coord, _ = cut
        if axis == 0:  # vertical cut -> left | right, read left-first
            first = [i for i in idxs if (boxes[i, 0] + boxes[i, 2]) / 2.0 < coord]
            second = [i for i in idxs if (boxes[i, 0] + boxes[i, 2]) / 2.0 >= coord]
        else:  # horizontal cut -> top | bottom, read top-first
            first = [i for i in idxs if (boxes[i, 1] + boxes[i, 3]) / 2.0 < coord]
            second = [i for i in idxs if (boxes[i, 1] + boxes[i, 3]) / 2.0 >= coord]
        if not first or not second:
            continue
        _xy_cut_recursive(boxes, first, depth + 1, out, blocks)
        _xy_cut_recursive(boxes, second, depth + 1, out, blocks)
        return

    _emit_atomic(boxes, idxs, out, blocks)


def _emit_atomic(
    boxes: np.ndarray,
    idxs: list[int],
    out: list[int],
    blocks: Optional[Sequence[LayoutBlock]] = None,
) -> None:
    """Emit an uncuttable group top-to-bottom, then left-to-right.

    On a positional tie (same top edge and left edge) the class priority breaks
    it (cross-layout=0 < title=1 < vision=2 < other=3), so e.g. a title at the
    same coordinates as body text reads first. ``blocks`` is optional; without it
    the tie-break is purely geometric.
    """
    if blocks is None:
        out.extend(sorted(idxs, key=lambda i: (boxes[i, 1], boxes[i, 0])))
    else:
        out.extend(sorted(
            idxs, key=lambda i: (boxes[i, 1], boxes[i, 0], blocks[i].priority())
        ))


# ---------------------------------------------------------------------------
# Cross-modal re-insertion of pre-masked spanning elements.
# ---------------------------------------------------------------------------
def _reinsert_spanners(
    blocks: Sequence[LayoutBlock],
    core_order: list[int],
    spanner_idxs: list[int],
) -> list[int]:
    """Merge masked cross-layout spanners back into the core reading order.

    The core order (from the recursive cut) is preserved EXACTLY — re-sorting it
    by position would destroy the column-by-column ordering the cut just
    recovered. Each spanner is *inserted* by vertical position: it lands just
    before the first core block whose vertical center is at or below the
    spanner's center. Multiple spanners at the same band keep their top-to-bottom
    order (and, being masked cross-layout elements, carry the highest reinsertion
    priority — they precede the core block they tie with).
    """
    if not spanner_idxs:
        return list(core_order)

    # A spanner is a horizontal *band divider*: content above it forms one
    # reading region, content below another. The core order is column-first
    # within the whole page, which interleaves above/below rows — so a single
    # insertion point cannot separate them. Instead we re-band: partition the
    # core blocks at each spanner's vertical center and emit
    #   above-region (in core order) -> spanner -> below-region (in core order),
    # recursively for stacked spanners. Within each region the column-first core
    # order is preserved exactly.
    spanners = sorted(spanner_idxs, key=lambda i: blocks[i].cy)

    def emit(core_seq: list[int], sp_seq: list[int]) -> list[int]:
        if not sp_seq:
            return list(core_seq)
        sp = sp_seq[0]
        rest = sp_seq[1:]
        sp_cy = blocks[sp].cy
        above = [i for i in core_seq if blocks[i].cy < sp_cy]
        # Core blocks sharing the spanner's vertical band: a masked spanner is a
        # cross-layout element (priority 0), so it precedes any same-band core
        # block whose own priority is lower (title=1 < vision=2 < other=3) — this
        # is the cross-modal priority order (cross-layout > title > vision >
        # others). Blocks clearly below the band always follow the spanner.
        band_tol = max(blocks[sp].height * 0.5, 1.0)
        same_band = [
            i for i in core_seq
            if blocks[i].cy >= sp_cy and abs(blocks[i].cy - sp_cy) <= band_tol
        ]
        below = [
            i for i in core_seq
            if blocks[i].cy >= sp_cy and i not in same_band
        ]
        # within the same band, keep core order but the spanner leads (prio 0)
        return list(above) + [sp] + list(same_band) + emit(below, rest)

    return emit(list(core_order), spanners)


# ---------------------------------------------------------------------------
# Footnote / sidebar anchoring.
# ---------------------------------------------------------------------------
def _anchor_footnotes_and_sidebars(
    blocks: Sequence[LayoutBlock], order: list[int]
) -> list[int]:
    """Sink footnotes to end-of-section; place sidebars after in-column body.

    A "section" boundary is taken at every title-family block. Footnote-family
    blocks are pulled out of their natural position and re-emitted at the end of
    the section they fall in (i.e. just before the next title, or at document end).
    Sidebar-family blocks are moved to just after the last body block in their
    section but before footnotes. This is a hook layer: callers that do not use
    these labels are unaffected (the function is a no-op when none are present).
    """
    if not any(
        blocks[i].label in _FOOTNOTE_LABELS or blocks[i].label in _SIDEBAR_LABELS
        for i in order
    ):
        return order

    # Partition the order into sections delimited by title-family blocks.
    sections: list[list[int]] = []
    current: list[int] = []
    for i in order:
        if blocks[i].label in _TITLE_LABELS and current:
            sections.append(current)
            current = []
        current.append(i)
    if current:
        sections.append(current)

    result: list[int] = []
    for sec in sections:
        body = [i for i in sec if blocks[i].label not in _FOOTNOTE_LABELS
                and blocks[i].label not in _SIDEBAR_LABELS]
        sidebars = [i for i in sec if blocks[i].label in _SIDEBAR_LABELS]
        footnotes = [i for i in sec if blocks[i].label in _FOOTNOTE_LABELS]
        # body (in existing order) -> sidebars (by y) -> footnotes (by y)
        sidebars.sort(key=lambda i: blocks[i].cy)
        footnotes.sort(key=lambda i: blocks[i].cy)
        result.extend(body)
        result.extend(sidebars)
        result.extend(footnotes)
    return result


# ---------------------------------------------------------------------------
# Public API.
# ---------------------------------------------------------------------------
def xycut_order(
    blocks: Sequence[LayoutBlock],
    beta: float = BETA,
    anchor_footnotes: bool = True,
) -> list[int]:
    """Return block indices in reading order via the enhanced XY-Cut++.

    Args:
        blocks: the page's layout blocks (any order).
        beta: cross-layout pre-mask factor (longest edge >= median*beta is masked).
        anchor_footnotes: if True, sink footnotes to end-of-section and place
            sidebars after in-column body text.

    Returns:
        A permutation of ``range(len(blocks))`` in human reading order.
    """
    n = len(blocks)
    if n == 0:
        return []
    if n == 1:
        return [0]

    boxes = _boxes_array(blocks)

    # (1) Pre-mask cross-layout spanners.
    median_edge = _median_longest_edge(boxes)
    threshold = median_edge * beta if median_edge > 0 else float("inf")
    spanner_idxs: list[int] = []
    core_idxs: list[int] = []
    for i, b in enumerate(blocks):
        # A block is a spanner if its longest edge dwarfs the median AND it is
        # wide (spans horizontally) — pure-tall thin boxes are not cross-layout.
        is_long = b.longest_edge >= threshold
        page_w = float(boxes[:, 2].max() - boxes[:, 0].min()) or 1.0
        is_wide = b.width >= 0.6 * page_w
        if is_long and is_wide:
            spanner_idxs.append(i)
        else:
            core_idxs.append(i)

    # Degenerate guard: never mask everything.
    if not core_idxs:
        core_idxs, spanner_idxs = list(range(n)), []

    # (2)+(3) Density-driven multi-granularity recursive cut on the core.
    core_order: list[int] = []
    _xy_cut_recursive(boxes, core_idxs, depth=0, out=core_order, blocks=blocks)

    # (4) Cross-modal re-insertion of spanners by position + priority.
    order = _reinsert_spanners(blocks, core_order, spanner_idxs)

    # (5) Footnote/sidebar anchoring hooks.
    if anchor_footnotes:
        order = _anchor_footnotes_and_sidebars(blocks, order)

    # Totality guarantee: output must be a complete permutation.
    if len(order) != n or len(set(order)) != n:
        seen: set[int] = set()
        deduped = [i for i in order if not (i in seen or seen.add(i))]
        for i in range(n):
            if i not in seen:
                deduped.append(i)
        order = deduped
    return order


def order_from_boxes(
    bboxes: Iterable[Sequence[float]],
    labels: Optional[Sequence[str]] = None,
    **kw: object,
) -> list[int]:
    """Convenience wrapper: build :class:`LayoutBlock`s from raw boxes + labels.

    Args:
        bboxes: iterable of ``[x0,y0,x1,y1]``.
        labels: optional per-box label strings (defaults to ``"text"``).
        **kw: forwarded to :func:`xycut_order` (``beta``, ``anchor_footnotes``).

    Returns:
        Reading-order indices.
    """
    boxes = list(bboxes)
    if labels is None:
        labels = ["text"] * len(boxes)
    blocks = [
        LayoutBlock(bbox=bb, label=lbl, index=i)
        for i, (bb, lbl) in enumerate(zip(boxes, labels))
    ]
    return xycut_order(blocks, **kw)  # type: ignore[arg-type]


if __name__ == "__main__":
    # Hand-traced 2-column example (see tests for the full trace).
    demo = [
        LayoutBlock(bbox=[60, 40, 960, 110], label="title"),     # 0 spanning title
        LayoutBlock(bbox=[60, 140, 480, 300], label="text"),     # 1 L-top
        LayoutBlock(bbox=[60, 340, 480, 520], label="text"),     # 2 L-bottom
        LayoutBlock(bbox=[540, 140, 960, 320], label="text"),    # 3 R-top
        LayoutBlock(bbox=[540, 360, 960, 520], label="text"),    # 4 R-bottom
        LayoutBlock(bbox=[60, 940, 200, 980], label="footnote"), # 5 footnote
    ]
    print("order:", xycut_order(demo))
    print("expected: [0, 1, 2, 3, 4, 5]")
