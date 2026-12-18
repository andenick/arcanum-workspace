# ---------------------------------------------------------------------------
# Ported into the engine.
# Source: the race harness (C1 numeric cross-foot /
# Benford validators; crossfoot catches errors orthogonal to TEDS; 13.7% gold-FP floor,
# so this is a RANKED REVIEW QUEUE, NEVER a hard gate). Copied verbatim (only this
# provenance header + the build_review_queue() emitter at the bottom added). The
# validators NEVER mutate extraction output. CPU-only, no GPU, no model inference.
# ---------------------------------------------------------------------------
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
table_validate.py — CPU-only deterministic numeric validators for extracted tables.

PURPOSE
-------
VLM table extraction (GLM-OCR, dots.ocr, MinerU, etc.) produces HTML/CSV tables.
Structural metrics like TEDS-S confirm the *grid* is right, but a single misread
digit inside a cell ("$5,459" -> "$5,439") sails through structure checks while
silently corrupting the data. These validators catch those errors *arithmetically*,
with zero GPU and zero model loading — pure pandas/numpy + stdlib. They are meant
to run as a cheap post-extraction gate on financial / statistical tables
(USSR yearbooks, an example corpus, another corpus).

CHECKS
------
  * check_crossfoot   — do row/column components sum to the stated total?
  * check_benford     — does the first-digit distribution look natural (Benford)?
  * check_monotonic_years — do year/index sequences advance smoothly (no OCR jump)?

These are HEURISTICS. They flag *candidates* for human/VLM re-inspection; they do
not prove a cell is wrong. See the per-check precision/recall notes in each
docstring. validate_table() runs them all and returns a single JSON-able report.

DESIGN NOTES
------------
  * Numeric coercion is accounting-aware: it understands "$", thousands commas,
    parenthesized negatives "(918)" == -918, trailing "%", unicode minus, and
    treats em/en-dash ("—"/"–") and bare placeholders as "blank, not a number".
  * Everything is wrapped to never raise on ragged / empty / non-tabular input —
    failures are reported as a "note" in the result, not an exception.

CLI
---
    python table_validate.py <file.html | file.csv>
        -> prints the JSON validation report to stdout.

No GPU, no torch, no network. Foreground, single file.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import sys
from html.parser import HTMLParser
from typing import Any, Optional

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Labels (case-insensitive substrings) that mark a row/column as a stated total.
# Includes Russian for USSR yearbook tables (итого / всего).
TOTAL_LABELS = (
    "total", "totals",
    "sum", "subtotal", "sub-total", "grand total",
    "итого", "всего",  # Russian: "total" / "in all"
)

# Tokens that mean "intentionally blank / zero placeholder", NOT a number.
# (em-dash, en-dash, figure-dash, hyphen-as-placeholder, n/a, etc.)
BLANK_TOKENS = {
    "", "-", "--", "—", "–", "―", "‒", "n/a", "na", "n.a.",
    "nil", "none", ".", "..", "...", "…",
}

# Benford expected first-digit probabilities P(d) = log10(1 + 1/d), d = 1..9.
BENFORD_EXPECTED = {d: math.log10(1.0 + 1.0 / d) for d in range(1, 10)}

# Chi-square critical value, 8 degrees of freedom, alpha = 0.05.
# (digits 1..9 => 9 categories => 8 dof). Used for the `suspicious` flag.
_CHI2_8DOF_P05 = 15.507

# Minimum count of numeric values for Benford to be statistically meaningful.
BENFORD_MIN_N = 50


# ---------------------------------------------------------------------------
# Numeric coercion
# ---------------------------------------------------------------------------

# Strip currency symbols, thousands separators, whitespace, percent.
_CURRENCY_RE = re.compile(r"[\$€£¥₽₹]")
_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d{3}\b)")  # comma only between digit groups


def coerce_number(raw: Any) -> Optional[float]:
    """
    Convert one cell value to a float, accounting-aware, or return None if the
    cell is non-numeric / an intentional blank.

    Handles:
        "$18"        -> 18.0
        "(918)"      -> -918.0      (parenthesized negative)
        "$(1,209)"   -> -1209.0
        "1,242"      -> 1242.0      (thousands comma)
        "12.5%"      -> 12.5
        "−5"         -> -5.0        (unicode minus U+2212)
        "—" / "" / "n/a" -> None    (blank placeholder, not zero)
        "3,5"        -> None (ambiguous EU decimal — left non-numeric on purpose)

    Returns None rather than raising on anything it cannot confidently parse.
    """
    if raw is None:
        return None
    if isinstance(raw, (int, float, np.integer, np.floating)):
        # Already numeric (e.g. from a DataFrame). Guard NaN.
        val = float(raw)
        return None if math.isnan(val) else val

    s = str(raw).strip()
    if s.lower() in BLANK_TOKENS:
        return None

    # Normalize unicode minus and various dashes used as a literal minus sign.
    s = s.replace("−", "-")  # minus sign -> hyphen

    # Parenthesized negative: (918) or $(1,209) -> negative.
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1].strip()

    # Strip currency symbols and surrounding whitespace.
    s = _CURRENCY_RE.sub("", s).strip()

    # Strip a single trailing percent sign (keep the numeric magnitude).
    had_percent = s.endswith("%")
    if had_percent:
        s = s[:-1].strip()

    # Remove thousands separators (comma between 3-digit groups only).
    s = _THOUSANDS_RE.sub("", s)

    # A leading "+" is fine.
    if s.startswith("+"):
        s = s[1:]

    # After cleaning, it must be a plain number (optional leading '-', decimals,
    # scientific notation). Anything else (e.g. "3,5" EU-decimal, "12-15"
    # ranges, footnote-laden "18a") is treated as non-numeric -> None.
    if not re.fullmatch(r"-?\d*\.?\d+(?:[eE][+-]?\d+)?", s):
        return None

    try:
        val = float(s)
    except ValueError:
        return None
    if negative:
        val = -val
    return None if math.isnan(val) else val


# ---------------------------------------------------------------------------
# Parsing: HTML <table> or CSV  ->  grid
# ---------------------------------------------------------------------------

class _TableHTMLParser(HTMLParser):
    """Minimal, dependency-free <table> -> list-of-rows parser.

    Collects the first <table>'s rows as lists of cell *strings*. Honors colspan
    by repeating the cell value, so column alignment is preserved for crossfoot.
    Ignores nested formatting tags; concatenates their text into the cell.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._in_table = False
        self._table_done = False
        self._cur_row: Optional[list[str]] = None
        self._cur_cell: Optional[list[str]] = None
        self._cur_colspan = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if self._table_done:
            return
        if tag == "table":
            self._in_table = True
        elif tag == "tr" and self._in_table:
            self._cur_row = []
        elif tag in ("td", "th") and self._cur_row is not None:
            self._cur_cell = []
            self._cur_colspan = 1
            for k, v in attrs:
                if k == "colspan" and v is not None:
                    try:
                        self._cur_colspan = max(1, int(v))
                    except ValueError:
                        self._cur_colspan = 1

    def handle_endtag(self, tag: str) -> None:
        if self._table_done:
            return
        if tag in ("td", "th") and self._cur_cell is not None and self._cur_row is not None:
            text = " ".join("".join(self._cur_cell).split())
            # Repeat for colspan so columns line up.
            self._cur_row.extend([text] * self._cur_colspan)
            self._cur_cell = None
        elif tag == "tr" and self._cur_row is not None:
            self.rows.append(self._cur_row)
            self._cur_row = None
        elif tag == "table" and self._in_table:
            # Only capture the first table.
            self._in_table = False
            self._table_done = True

    def handle_data(self, data: str) -> None:
        if self._cur_cell is not None:
            self._cur_cell.append(data)


def _looks_like_html(s: str) -> bool:
    return "<table" in s.lower() or "<tr" in s.lower() or "<td" in s.lower()


def _normalize_ragged(rows: list[list[str]]) -> list[list[str]]:
    """Pad short rows with '' so the grid is rectangular (never crash on ragged)."""
    if not rows:
        return rows
    width = max(len(r) for r in rows)
    return [r + [""] * (width - len(r)) for r in rows]


def parse_table(html_or_csv: str) -> list[list[str]]:
    """
    Parse an HTML <table> string OR a CSV string into a rectangular 2D list of
    cell *strings* (row/column headers preserved as-is). Numeric awareness is
    layered on later by the checks via coerce_number().

    Robust: returns [] (never raises) on empty / unparseable input. Ragged rows
    are right-padded so downstream indexing is safe.

    NOTE: returns raw string cells. Use coerce_number() per cell to get numbers,
    or build_numeric_grid() to get a parallel float/None grid.
    """
    if html_or_csv is None:
        return []
    text = str(html_or_csv)
    if not text.strip():
        return []

    try:
        if _looks_like_html(text):
            parser = _TableHTMLParser()
            parser.feed(text)
            parser.close()
            return _normalize_ragged(parser.rows)
        # CSV path. Sniff the delimiter; fall back to comma.
        sample = text[:4096]
        delimiter = ","
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ","
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows = [[c.strip() for c in row] for row in reader if row]
        return _normalize_ragged(rows)
    except Exception:
        # Absolute last-resort guard: never propagate a parse exception.
        return []


def build_numeric_grid(grid: list[list[str]]) -> tuple[list[list[Optional[float]]], int]:
    """
    Given a string grid, return a parallel grid of floats/None (None = non-numeric)
    and the total count of numeric cells.
    """
    num_grid: list[list[Optional[float]]] = []
    n_numeric = 0
    for row in grid:
        out_row: list[Optional[float]] = []
        for cell in row:
            v = coerce_number(cell)
            if v is not None:
                n_numeric += 1
            out_row.append(v)
        num_grid.append(out_row)
    return num_grid, n_numeric


def _as_grid(table: Any) -> list[list[str]]:
    """Accept an HTML/CSV string, a 2D list, or a DataFrame; return a string grid."""
    if isinstance(table, str):
        return parse_table(table)
    if isinstance(table, pd.DataFrame):
        header = [str(c) for c in table.columns]
        body = [[("" if pd.isna(v) else str(v)) for v in row] for row in table.to_numpy()]
        return _normalize_ragged([header] + body)
    if isinstance(table, (list, tuple)):
        return _normalize_ragged([[("" if c is None else str(c)) for c in row] for row in table])
    return []


# ---------------------------------------------------------------------------
# Check 1: crossfoot (row / column totals add up)
# ---------------------------------------------------------------------------

def _is_total_label(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return False
    return any(lbl in t for lbl in TOTAL_LABELS)


def _within_tol(expected: float, stated: float, tol: float) -> bool:
    """True if stated == expected within relative-or-absolute tolerance `tol`."""
    delta = abs(expected - stated)
    if delta <= tol:                      # absolute tolerance
        return True
    denom = max(abs(stated), abs(expected), 1.0)
    return (delta / denom) <= tol         # relative tolerance


def check_crossfoot(table: Any, tol: float = 0.01) -> list[dict]:
    """
    Flag rows/columns whose numeric components do NOT sum to their stated total.

    Strategy (per orientation, rows and columns):
      1. If a row/column is *labeled* a total (header cell contains total/sum/
         итого/всего), treat that line as the stated total and check the
         remaining numeric lines sum to it.
      2. Otherwise, treat the LAST numeric cell of each line as a candidate
         stated total: if (sum of preceding numerics) == last numeric within
         tolerance, the line "crossfoots"; if it's close-but-off, flag it.
         To avoid noise, an unlabeled line is only flagged when it has >= 3
         numeric components AND the partial sum is within 5% of the stated
         total (i.e. it *looks* like a total that was slightly misread), not
         when the numbers are simply unrelated.

    `tol` is a combined relative/absolute tolerance (default 1e-2).

    Returns a list of violation dicts:
        {orientation, location, label, expected_sum, stated_total, delta, kind}

    Precision/recall note: labeled-total checks are high-precision (a flagged
    labeled total almost always indicates a real misread or a genuine source
    inconsistency). The unlabeled "implicit total" heuristic trades recall for
    precision via the >=3-components and within-5% gates; it will MISS misreads
    in tables with no total line, and can occasionally false-positive on a row
    that coincidentally has a near-sum last column. Treat unlabeled hits as
    weaker signals.
    """
    violations: list[dict] = []
    try:
        grid = _as_grid(table)
        if len(grid) < 2:
            return violations
        num_grid, _ = build_numeric_grid(grid)
        n_rows = len(num_grid)
        n_cols = max((len(r) for r in num_grid), default=0)

        def line_label(orientation: str, idx: int) -> str:
            """First non-empty text cell of the row/col = its label."""
            if orientation == "row":
                for c in grid[idx]:
                    if c and c.strip():
                        return c.strip()
                return ""
            # column: scan down for first non-empty header-ish cell
            for r in range(n_rows):
                if idx < len(grid[r]) and grid[r][idx].strip():
                    return grid[r][idx].strip()
            return ""

        def get_line(orientation: str, idx: int) -> list[Optional[float]]:
            if orientation == "row":
                return num_grid[idx]
            return [num_grid[r][idx] if idx < len(num_grid[r]) else None
                    for r in range(n_rows)]

        # Identify "header" lines (axis labels, not data) so their stray numbers
        # — most commonly a row/column of YEARS like "2014  2013" — are NOT
        # summed as components of a total. A line is treated as a header iff its
        # numeric cells exist and are *all* year-like (1500..2200). This is the
        # canonical financial-table header (a year banner) and is the dominant
        # source of crossfoot false positives.
        def is_header_line(orientation: str, idx: int) -> bool:
            line = get_line(orientation, idx)
            nums = [v for v in line if v is not None]
            if not nums:
                return False
            return all(_looks_like_year(v) for v in nums)

        header_rows = {i for i in range(n_rows) if is_header_line("row", i)}
        header_cols = {i for i in range(n_cols) if is_header_line("col", i)}

        def is_header(orientation: str, idx: int) -> bool:
            return idx in (header_rows if orientation == "row" else header_cols)

        # A "blank" line has no numeric cells (a section separator / sub-header).
        def is_blank_line(orientation: str, idx: int) -> bool:
            return all(v is None for v in get_line(orientation, idx))

        # Percent / per-share / ratio POSITIONS are NON-ADDITIVE: a "Total" row's
        # value in a "% change" or "per share" column is not the sum of the
        # components, so crossfooting it produces false positives. Detect such
        # positions (columns when checking rows, rows when checking cols) by
        # scanning the raw strings for a '%' or per-share/ratio cues in that
        # position's cells or label.
        # Cues for NON-ADDITIVE positions: percentages, per-share/ratio/rate
        # columns, AND running/ending-balance columns ("value that may yet be
        # purchased", "ending balance", "as of ...") whose Total cell is the
        # closing value, not a column sum.
        _PERCENT_CUE = re.compile(
            r"%|per\s+share|per\s+common|ratio|margin|\brate\b|average|"
            r"yet\s+be|ending\s+balance|end\s+of\s+(?:period|year)|outstanding\s+at|"
            r"\bas\s+of\b|remaining",
            re.IGNORECASE,
        )

        def position_is_nonadditive(orientation: str, pos: int) -> bool:
            # orientation 'row' -> pos is a COLUMN index; gather that column's strings
            cells: list[str] = []
            if orientation == "row":
                for r in range(n_rows):
                    if pos < len(grid[r]):
                        cells.append(grid[r][pos])
            else:
                if pos < len(grid):
                    cells = list(grid[pos])
            return any(_PERCENT_CUE.search(c or "") for c in cells)

        # ----- Pass A: explicitly labeled total rows / columns -----
        # Conservative, HIGH-PRECISION crossfoot: for every labeled total line,
        # sum only the *contiguous block of component lines immediately preceding
        # it* (stop at a previous total, a header, or a blank separator). This
        # matches how real multi-section financial statements work (a "Total
        # assets" sums just the asset rows above it, not every numeric row in the
        # table). Non-additive positions (%, per-share) are skipped.
        def check_labeled(orientation: str, count: int) -> bool:
            checked_any = False
            for t in range(count):
                if is_header(orientation, t) or is_blank_line(orientation, t):
                    continue
                if not _is_total_label(line_label(orientation, t)):
                    continue
                total_line = get_line(orientation, t)

                # Walk backwards to assemble the contiguous LEAF component block
                # (stop at a header/blank/previous-total). Also remember the
                # immediately-preceding subtotal lines we crossed, because a
                # GRAND total is typically (those subtotals) + (the leaf rows
                # after the last subtotal). We test both interpretations and only
                # flag when BOTH fail — this absorbs nested subtotal-then-total
                # structures without chasing every nesting pattern.
                leaf_idxs: list[int] = []          # contiguous leaf rows above t
                subtotal_idxs: list[int] = []      # subtotals between section start and t
                section_leaf_idxs: list[int] = []  # ALL leaves back to last header,
                                                   # crossing blank sub-headers
                j = t - 1
                hit_subtotal = False
                hit_blank_or_total = False
                while j >= 0:
                    if is_header(orientation, j):
                        break  # hard section boundary (year banner etc.)
                    blank = is_blank_line(orientation, j)
                    total = (not blank) and _is_total_label(line_label(orientation, j))
                    if total:
                        subtotal_idxs.append(j)
                        hit_subtotal = True
                        hit_blank_or_total = True
                        # a previous total bounds the broad section sum too
                        break_section = True
                    else:
                        break_section = False
                    if blank:
                        hit_blank_or_total = True
                    elif not total:
                        # leaf row
                        if not hit_subtotal and not hit_blank_or_total:
                            leaf_idxs.append(j)  # tight contiguous block
                        section_leaf_idxs.append(j)  # broad block (crosses blanks)
                    if total:
                        break  # stop broad walk at previous total
                    j -= 1
                if len(leaf_idxs) + len(subtotal_idxs) + len(section_leaf_idxs) < 2:
                    continue  # need >=2 components to be a meaningful total

                positions = len(total_line)
                for pos in range(positions):
                    stated = total_line[pos]
                    if stated is None:
                        continue
                    if position_is_nonadditive(orientation, pos):
                        continue

                    def sum_at(idxs: list[int]) -> tuple[float, int]:
                        vals = []
                        for i in idxs:
                            line = get_line(orientation, i)
                            if pos < len(line) and line[pos] is not None:
                                vals.append(line[pos])
                        return float(sum(vals)), len(vals)

                    leaf_sum, n_leaf = sum_at(leaf_idxs)
                    sub_sum, n_sub = sum_at(subtotal_idxs)
                    sect_sum, n_sect = sum_at(section_leaf_idxs)

                    # Multiple valid interpretations of "what this Total totals":
                    #   1. flat:    contiguous leaves immediately above
                    #   2. grand:   preceding subtotals + trailing leaves
                    #   3. section: all leaves back to the last header, crossing
                    #               blank sub-headers (multi-section grand total)
                    # We only flag when the stated total matches NONE of them.
                    candidates = []
                    if n_leaf >= 2:
                        candidates.append(leaf_sum)
                    if n_sub >= 1 and (n_sub + n_leaf) >= 2:
                        candidates.append(sub_sum + leaf_sum)
                    if n_sect >= 2:
                        candidates.append(sect_sum)
                    if not candidates:
                        continue

                    checked_any = True
                    if any(_within_tol(exp, stated, tol) for exp in candidates):
                        continue  # matches at least one valid interpretation
                    # Report the closest interpretation for the most useful delta.
                    expected = min(candidates, key=lambda e: abs(e - stated))
                    violations.append({
                        "orientation": orientation,
                        "location": (f"row={t}" if orientation == "row" else f"col={t}")
                                    + (f",col={pos}" if orientation == "row" else f",row={pos}"),
                        "label": line_label(orientation, t),
                        "expected_sum": round(expected, 6),
                        "stated_total": round(float(stated), 6),
                        "delta": round(float(stated) - expected, 6),
                        "kind": "labeled_total",
                    })
            return checked_any

        labeled_rows = check_labeled("row", n_rows)
        labeled_cols = check_labeled("col", n_cols)

        # ----- Pass B: implicit "last numeric is the total" (only if no label) -----
        def check_implicit(orientation: str, count: int, skip: bool) -> None:
            if skip:
                return
            for i in range(count):
                if is_header(orientation, i):  # skip year banners etc.
                    continue
                line = get_line(orientation, i)
                # exclude header-position cells (e.g. a year-banner column) from
                # the implicit component/total picture
                nums = [(p, v) for p, v in enumerate(line)
                        if v is not None and not is_header(
                            "col" if orientation == "row" else "row", p)]
                if len(nums) < 5:  # need >=4 components + 1 total (conservative)
                    continue
                *components, last = nums
                stated = last[1]
                expected = float(sum(v for _, v in components))
                if stated == 0 and expected == 0:
                    continue
                if _within_tol(expected, stated, tol):
                    continue  # crossfoots fine
                denom = max(abs(stated), abs(expected), 1.0)
                rel = abs(expected - stated) / denom
                # Flag only a NARROW near-miss band [0.2%, 3%): wide enough to
                # catch a single-digit OCR slip in a genuine total, tight enough
                # to reject coincidental near-sums (e.g. a running-balance column
                # whose last cell happens to land within a few % of the partial
                # sum). The lower bound drops sub-rounding noise. This is the
                # lowest-confidence path — see docstring precision/recall note.
                if 0.002 <= rel < 0.03:
                    violations.append({
                        "orientation": orientation,
                        "location": (f"row={i}" if orientation == "row" else f"col={i}")
                                    + (f",col={last[0]}" if orientation == "row" else f",row={last[0]}"),
                        "label": line_label(orientation, i),
                        "expected_sum": round(expected, 6),
                        "stated_total": round(float(stated), 6),
                        "delta": round(float(stated) - expected, 6),
                        "kind": "implicit_total",
                    })

        check_implicit("row", n_rows, skip=labeled_rows)
        check_implicit("col", n_cols, skip=labeled_cols)

    except Exception as exc:  # never crash the validator
        return [{"note": f"check_crossfoot error: {exc!r}"}]
    return violations


# ---------------------------------------------------------------------------
# Check 2: Benford's law (first-digit distribution)
# ---------------------------------------------------------------------------

def _first_digit(value: float) -> Optional[int]:
    """Leading significant digit (1..9) of |value|, ignoring sign/scale/zeros."""
    v = abs(value)
    if v == 0 or math.isnan(v) or math.isinf(v):
        return None
    # Scale into [1, 10).
    while v < 1:
        v *= 10
    while v >= 10:
        v /= 10
    d = int(v)
    return d if 1 <= d <= 9 else None


def check_benford(table: Any) -> dict:
    """
    First-digit (Benford's law) test over ALL numeric cells in the table.

    Returns:
        {
          n: <count of values contributing a first digit>,
          observed_counts: {1..9: int},
          observed_freq:   {1..9: float},
          expected_freq:   {1..9: float},   # Benford
          chi_square:      float,           # Pearson X^2 vs Benford
          dof: 8,
          critical_value_p05: 15.507,
          suspicious: bool,                 # chi_square > critical AND n>=50
          meaningful: bool,                 # n >= 50
          note: str,
        }

    Precision/recall note: Benford is a WEAK, distributional signal. It is only
    meaningful with >= ~50 values that span multiple orders of magnitude (natural
    financial/statistical data). It flags *fabricated* or *heavily/systematically
    misread* numeric columns — NOT a single wrong digit (one bad cell barely
    moves the histogram). Expect low recall for isolated OCR errors and possible
    false positives on small, bounded, or single-magnitude tables (years, %,
    counts 1-50). `suspicious=True` means "inspect the distribution", not "wrong".
    """
    result: dict[str, Any] = {
        "n": 0,
        "observed_counts": {str(d): 0 for d in range(1, 10)},
        "observed_freq": {str(d): 0.0 for d in range(1, 10)},
        "expected_freq": {str(d): round(BENFORD_EXPECTED[d], 6) for d in range(1, 10)},
        "chi_square": 0.0,
        "dof": 8,
        "critical_value_p05": _CHI2_8DOF_P05,
        "suspicious": False,
        "meaningful": False,
        "note": "",
    }
    try:
        grid = _as_grid(table)
        num_grid, _ = build_numeric_grid(grid)
        counts = {d: 0 for d in range(1, 10)}
        n = 0
        for row in num_grid:
            for v in row:
                if v is None:
                    continue
                d = _first_digit(v)
                if d is not None:
                    counts[d] += 1
                    n += 1
        result["n"] = n
        result["observed_counts"] = {str(d): counts[d] for d in range(1, 10)}
        if n == 0:
            result["note"] = "no numeric values; Benford not applicable"
            return result
        result["observed_freq"] = {str(d): round(counts[d] / n, 6) for d in range(1, 10)}

        # Pearson chi-square vs Benford expected counts.
        chi2 = 0.0
        for d in range(1, 10):
            exp = BENFORD_EXPECTED[d] * n
            if exp > 0:
                chi2 += (counts[d] - exp) ** 2 / exp
        result["chi_square"] = round(chi2, 6)

        meaningful = n >= BENFORD_MIN_N
        result["meaningful"] = meaningful
        result["suspicious"] = bool(meaningful and chi2 > _CHI2_8DOF_P05)
        if not meaningful:
            result["note"] = (
                f"n={n} < {BENFORD_MIN_N}: chi-square reported but NOT reliable; "
                "suspicious flag suppressed"
            )
        elif result["suspicious"]:
            result["note"] = (
                f"chi-square {chi2:.2f} > {_CHI2_8DOF_P05} at p=.05 (dof=8): "
                "first-digit distribution deviates from Benford — inspect."
            )
        else:
            result["note"] = "first-digit distribution consistent with Benford"
    except Exception as exc:
        result["note"] = f"check_benford error: {exc!r}"
    return result


# ---------------------------------------------------------------------------
# Check 3: monotonic year / index sequences
# ---------------------------------------------------------------------------

def _looks_like_year(v: float) -> bool:
    return v == int(v) and 1500 <= v <= 2200


def check_monotonic_years(table: Any) -> list[dict]:
    """
    Detect year-sequence or running-index rows/columns and flag non-monotonic
    jumps that suggest a digit OCR error (e.g. a "1987 1988 1898 1990" run where
    "1898" is a transposed "1989").

    Heuristic:
      * A candidate line is one whose numeric cells are >= 4 in count and either
        (a) all look like years (1500..2200), or
        (b) form an otherwise strictly increasing integer index with exactly one
            local violation.
      * For year lines, we expect a (mostly) monotonic run with small steps
        (median absolute step). A cell that breaks monotonicity OR jumps by more
        than 5x the typical step is flagged.

    Returns a list of:
        {orientation, location, sequence, offending_index, offending_value,
         expected_range, reason}

    Precision/recall note: high precision when a genuine year/index axis exists
    (these axes are very regular, so a break is almost always a real misread).
    Recall is limited to lines we can confidently identify as sequences; ad-hoc
    numeric rows are intentionally ignored to avoid false positives.
    """
    flags: list[dict] = []
    try:
        grid = _as_grid(table)
        if len(grid) < 1:
            return flags
        num_grid, _ = build_numeric_grid(grid)
        n_rows = len(num_grid)
        n_cols = max((len(r) for r in num_grid), default=0)

        def scan(orientation: str, idx: int, line: list[Optional[float]]) -> None:
            seq = [(p, v) for p, v in enumerate(line) if v is not None]
            if len(seq) < 4:
                return
            values = [v for _, v in seq]
            positions = [p for p, _ in seq]

            all_years = all(_looks_like_year(v) for v in values)
            all_int = all(v == int(v) for v in values)
            # A YEAR sequence: every value is a plausible year. An INDEX sequence:
            # all integers AND the values are otherwise increasing with a small,
            # regular step (we do NOT treat arbitrary integer financial columns as
            # index axes — that produced false positives on data columns whose
            # first cell happened to be a year header).
            if not all_years:
                if not all_int:
                    return
                # gate the index path: require near-strict monotonic increase
                steps0 = [values[i + 1] - values[i] for i in range(len(values) - 1)]
                n_up = sum(1 for s in steps0 if s > 0)
                # at most ONE non-increasing step (the suspected OCR error)
                if n_up < len(steps0) - 1:
                    return
                pos0 = [s for s in steps0 if s > 0]
                med0 = float(np.median(pos0)) if pos0 else 0.0
                # an index axis has a small, regular step relative to its values;
                # reject "columns of big varied numbers" (median value >> step span)
                if med0 <= 0 or med0 > 0.25 * (abs(np.median(values)) + 1):
                    return

            # Steps between consecutive numeric cells.
            steps = [values[i + 1] - values[i] for i in range(len(values) - 1)]
            if not steps:
                return
            pos_steps = [s for s in steps if s > 0]
            if not pos_steps:
                return
            typical = float(np.median(pos_steps))
            if typical <= 0:
                typical = 1.0

            # Only treat as a sequence if MOST steps are positive & regular.
            n_increasing = sum(1 for s in steps if s > 0)
            if n_increasing < len(steps) - 1:
                # too irregular to be a monotone index/year axis
                return

            for i, s in enumerate(steps):
                bad = False
                reason = ""
                if s <= 0:
                    bad = True
                    reason = "non-monotonic (value did not increase)"
                elif s > 5 * typical:
                    bad = True
                    reason = f"jump {s:g} >> typical step {typical:g}"
                if bad:
                    # The offending cell is the one that breaks the run (i+1).
                    off_p = positions[i + 1]
                    flags.append({
                        "orientation": orientation,
                        "location": (f"row={idx},col={off_p}" if orientation == "row"
                                     else f"col={idx},row={off_p}"),
                        "sequence": [v if v != int(v) else int(v) for v in values],
                        "offending_index": i + 1,
                        "offending_value": values[i + 1] if values[i + 1] != int(values[i + 1])
                                           else int(values[i + 1]),
                        "expected_range": [
                            (int(values[i] + typical * 0.5)),
                            (int(values[i] + typical * 1.5)),
                        ],
                        "reason": reason,
                        "kind": "year_sequence" if all_years else "index_sequence",
                    })

        for r in range(n_rows):
            scan("row", r, num_grid[r])
        for c in range(n_cols):
            col = [num_grid[r][c] if c < len(num_grid[r]) else None for r in range(n_rows)]
            scan("col", c, col)
    except Exception as exc:
        return [{"note": f"check_monotonic_years error: {exc!r}"}]
    return flags


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def validate_table(html_or_csv: Any, tol: float = 0.01) -> dict:
    """
    Run all CPU validators on a table (HTML string, CSV string, 2D list, or
    DataFrame) and return a single JSON-able report:

        {
          ok: bool,                    # parsed at least a 1-cell grid
          n_rows, n_cols, n_numeric_cells: int,
          crossfoot_violations: [...],
          benford: {...},
          year_flags: [...],
          flags: int,                  # crossfoot + year + (1 if benford suspicious)
          summary: str,
          notes: [...],                # any non-fatal parse/check notes
        }

    Never raises: all errors are captured into `notes`.
    """
    report: dict[str, Any] = {
        "ok": False,
        "n_rows": 0,
        "n_cols": 0,
        "n_numeric_cells": 0,
        "crossfoot_violations": [],
        "benford": {},
        "year_flags": [],
        "flags": 0,
        "summary": "",
        "notes": [],
    }
    try:
        grid = _as_grid(html_or_csv)
        report["n_rows"] = len(grid)
        report["n_cols"] = max((len(r) for r in grid), default=0)
        if not grid:
            report["summary"] = "no table parsed (empty or unrecognized input)"
            report["notes"].append("parse produced an empty grid")
            return report

        _, n_numeric = build_numeric_grid(grid)
        report["n_numeric_cells"] = n_numeric
        report["ok"] = True

        cf = check_crossfoot(grid, tol=tol)
        bf = check_benford(grid)
        yr = check_monotonic_years(grid)

        # Separate genuine results from captured-error notes.
        cf_viol = [v for v in cf if "note" not in v]
        for v in cf:
            if "note" in v:
                report["notes"].append(v["note"])
        yr_flags = [v for v in yr if "note" not in v]
        for v in yr:
            if "note" in v:
                report["notes"].append(v["note"])

        report["crossfoot_violations"] = cf_viol
        report["benford"] = bf
        report["year_flags"] = yr_flags

        benford_flag = 1 if bf.get("suspicious") else 0
        total_flags = len(cf_viol) + len(yr_flags) + benford_flag
        report["flags"] = total_flags

        parts = [
            f"{len(cf_viol)} crossfoot violation(s)",
            f"{len(yr_flags)} year/index flag(s)",
            ("benford SUSPICIOUS" if benford_flag else "benford ok/insufficient"),
        ]
        report["summary"] = (
            f"{total_flags} total flag(s) over {n_numeric} numeric cells "
            f"({report['n_rows']}x{report['n_cols']} grid): " + "; ".join(parts)
        )
    except Exception as exc:
        report["notes"].append(f"validate_table error: {exc!r}")
        report["summary"] = "validator error (see notes)"
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write(
            "usage: python table_validate.py <file.html|file.csv>\n"
            "  prints a JSON table-validation report to stdout.\n"
        )
        return 2
    path = argv[1]
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            content = fh.read()
    except OSError as exc:
        sys.stderr.write(f"error: cannot read {path!r}: {exc}\n")
        return 1
    report = validate_table(content)
    report["_source"] = path
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------
# ranked REVIEW QUEUE emitter (Hopper engine integration).
# ---------------------------------------------------------------------------
# Runs the validators above over a doc's emitted table CSVs and APPENDS rows to a
# per-run ``_REVIEW_QUEUE.csv``, ranked by |delta|/|stated_total| (largest relative
# crossfoot miss first). A flag means "send to human/VLM re-read" — it is a SOFT flag
# only and NEVER mutates extraction output (it only reads the assembled CSVs and writes
# a sibling queue file). 13.7% gold-FP floor: ~1 in 7 flags is a clean table, acceptable
# for a review queue, NOT a hard gate. ROLLBACK: the caller stops calling this (cfg
# crossfoot_queue=False) -> no _REVIEW_QUEUE.csv, no output change whatsoever.

import csv as _csv
from pathlib import Path as _Path

_REVIEW_QUEUE_COLUMNS = [
    "doc_id", "table_csv", "orientation", "location", "label",
    "expected_sum", "stated_total", "delta", "rel_delta", "kind", "summary",
]


def _rank_key(v: dict) -> float:
    """|delta| / |stated_total| for a crossfoot violation row (the review-queue rank)."""
    try:
        stated = abs(float(v.get("stated_total") or 0.0))
        delta = abs(float(v.get("delta") or 0.0))
        return delta / stated if stated > 0 else delta
    except Exception:
        return 0.0


def review_rows_for_table(doc_id: str, table_csv: str, content: str) -> list[dict]:
    """Validate one table's CSV ``content`` and return ranked review-queue rows.

    Each crossfoot violation becomes one row carrying the rank key (``rel_delta``). Returns
    ``[]`` when the table crossfoots clean or cannot be parsed. NEVER raises.
    """
    try:
        report = validate_table(content)
    except Exception:
        return []
    rows: list[dict] = []
    for v in report.get("crossfoot_violations", []):
        if "note" in v:
            continue
        rows.append({
            "doc_id": doc_id,
            "table_csv": table_csv,
            "orientation": v.get("orientation", ""),
            "location": v.get("location", ""),
            "label": v.get("label", ""),
            "expected_sum": v.get("expected_sum", ""),
            "stated_total": v.get("stated_total", ""),
            "delta": v.get("delta", ""),
            "rel_delta": round(_rank_key(v), 6),
            "kind": v.get("kind", ""),
            "summary": report.get("summary", ""),
        })
    return rows


def build_review_queue(doc_id: str, tables_dir: str | _Path,
                       queue_path: str | _Path) -> int:
    """Cross-foot every ``*.csv`` under ``tables_dir`` and APPEND ranked flags to ``queue_path``.

    Reads the assembled per-table CSVs (the extraction output), runs the crossfoot/Benford
    validators, and appends one row per crossfoot violation to ``queue_path`` (created with a
    header if absent), ranked by |delta|/|stated_total| descending WITHIN this doc. SOFT flags
    only — extraction output is never touched. Returns the number of rows appended.

    Fail-safe: any unreadable CSV / validator error is skipped (never raises into assembly).
    """
    tables_dir = _Path(tables_dir)
    queue_path = _Path(queue_path)
    if not tables_dir.is_dir():
        return 0
    all_rows: list[dict] = []
    for csv_file in sorted(tables_dir.glob("*.csv")):
        try:
            content = csv_file.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        all_rows.extend(review_rows_for_table(doc_id, csv_file.name, content))
    if not all_rows:
        return 0
    # rank within this doc: largest relative crossfoot miss first.
    all_rows.sort(key=lambda r: r.get("rel_delta", 0.0), reverse=True)
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not queue_path.exists()
    try:
        with open(queue_path, "a", encoding="utf-8", newline="") as fh:
            w = _csv.DictWriter(fh, fieldnames=_REVIEW_QUEUE_COLUMNS)
            if write_header:
                w.writeheader()
            for r in all_rows:
                w.writerow(r)
    except Exception:
        return 0
    return len(all_rows)


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
