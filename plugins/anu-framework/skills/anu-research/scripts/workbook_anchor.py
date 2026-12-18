# -*- coding: utf-8 -*-
"""Name-keyed workbook anchors: ``workbook!sheet!column!year`` (Anu v12.4).

Generic helper for the anu-research "Workbook anchors" rules. It resolves a variable column of
an author workbook **only by the header text the author wrote**, and never by the values:

* **Exact, case-sensitive header match.** Header text is compared after whitespace
  normalisation (runs of whitespace -> one space, NBSP -> space, trimmed) and nothing else. A
  header that differs only in case (``wage share`` vs ``Wage Share``) is a different header and
  is REFUSED — the refusal lists the header texts the sheet actually carries. The sheet name is
  matched the same way.
* **Ambiguity is refused.** A header text that heads two columns is refused unless the caller
  pins the header cell (``header_cell="D3"``), and the pinned cell must still carry the text.
* **The governing year column is chosen by row alignment**, never by "first numeric column" or
  "nearest column": among the columns that carry a run of year-like cells, the one whose year
  rows coincide with the most non-empty numeric rows of the variable column governs; ties go to
  the nearest year column on the left. ``year_column="B"`` pins it (and must itself be a year
  column).
* **Duplicate years that disagree are excluded, never averaged.**

Scope: sheets whose years run down a column (``columns_are_variables``). Row-oriented sheets
(years across a banner row) are out of scope for this helper and are refused explicitly.

Exact-name matching cannot refuse a swap of one real header for another. The caller must also
run the two-legs-one-column guard (``assert_distinct_columns``) and compare each anchor against
the shipped value in a separate checks file — never only the generator's exit code.

Read-only: the workbook is opened with openpyxl(read_only=True, data_only=True).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

MIN_YEAR, MAX_YEAR, MIN_RUN = 1700, 2100, 5


class ResolutionError(Exception):
    """The named line could not be resolved by name. ``available`` = what the sheet carries."""

    def __init__(self, message: str, available: list[str] | None = None):
        super().__init__(message)
        self.available = available or []


def norm(value: Any) -> str:
    """Whitespace normalisation ONLY — case is preserved (case-sensitive keys)."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace(" ", " ")).strip()


def is_year(value: Any) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    try:
        f = float(value)
    except (TypeError, ValueError):
        return False
    return f == int(f) and MIN_YEAR <= int(f) <= MAX_YEAR


def as_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip().replace(",", ""))
    except ValueError:
        return None


def col_letter(idx0: int) -> str:
    n, out = idx0 + 1, ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def col_index(letter: str) -> int:
    n = 0
    for ch in letter.strip().upper():
        if not "A" <= ch <= "Z":
            raise ResolutionError(f"not a column letter: {letter!r}")
        n = n * 26 + ord(ch) - 64
    return n - 1


def load_grid(wb_path: Path, sheet: str) -> list[list[Any]]:
    import openpyxl
    wb = openpyxl.load_workbook(wb_path, read_only=True, data_only=True)
    try:
        names = list(wb.sheetnames)
        match = [s for s in names if norm(s) == norm(sheet)]
        if not match:
            raise ResolutionError(f"sheet {sheet!r} not present (case-sensitive) in {wb_path.name}",
                                  names)
        return [list(r) for r in wb[match[0]].iter_rows(values_only=True)]
    finally:
        wb.close()


def year_columns(grid: list[list[Any]]) -> list[int]:
    width = max((len(r) for r in grid), default=0)
    out = []
    for c in range(width):
        if sum(1 for r in grid if c < len(r) and is_year(r[c])) >= MIN_RUN:
            out.append(c)
    return out


def governing_year_column(grid: list[list[Any]], ycols: list[int], var_col: int,
                          override: str | None = None) -> int:
    """Row alignment: the year column whose year rows overlap the variable's numeric rows most."""
    if override:
        oc = col_index(override)
        if oc not in ycols:
            raise ResolutionError(f"year_column {override!r} is not a year column; year columns: "
                                  + ", ".join(col_letter(c) for c in ycols))
        return oc
    var_rows = {i for i, r in enumerate(grid) if var_col < len(r) and as_number(r[var_col]) is not None}
    scored = []
    for c in ycols:
        rows = {i for i, r in enumerate(grid) if c < len(r) and is_year(r[c])}
        scored.append((-len(rows & var_rows), 0 if c < var_col else 1, abs(var_col - c), c))
    if not scored:
        raise ResolutionError("no year column (a column with 5+ year-like cells) in this sheet")
    return sorted(scored)[0][3]


def resolve(wb_path: Path, sheet: str, column: str, header_cell: str | None = None,
            year_column: str | None = None) -> dict:
    """Resolve ``column`` by exact, case-sensitive header text. Raises ResolutionError otherwise."""
    grid = load_grid(wb_path, sheet)
    ycols = year_columns(grid)
    if not ycols:
        raise ResolutionError(f"{wb_path.name}!{sheet}: no year column; row-oriented sheets are "
                              "out of scope for this helper")
    first_year_row = min(i for i, r in enumerate(grid) if any(c < len(r) and is_year(r[c]) for c in ycols))
    target = norm(column)
    hits, carried = [], []
    for i in range(first_year_row):
        for c, cell in enumerate(grid[i]):
            t = norm(cell)
            if t and c not in ycols:
                carried.append(t)
                if t == target:
                    hits.append((i, c))
    if not hits:
        raise ResolutionError(f"no header cell equals {column!r} (exact, case-sensitive) in "
                              f"{wb_path.name}!{sheet}; refusing to choose by value", carried)
    if header_cell:
        hits = [h for h in hits if f"{col_letter(h[1])}{h[0] + 1}" == header_cell.strip().upper()]
        if not hits:
            raise ResolutionError(f"cell {header_cell} does not carry the header {column!r}", carried)
    if len({c for _, c in hits}) > 1:
        cells = ", ".join(f"{col_letter(c)}{r + 1}" for r, c in hits)
        raise ResolutionError(f"header {column!r} is ambiguous ({cells}); pin header_cell", carried)
    hdr_row, var_col = hits[0]
    yc = governing_year_column(grid, ycols, var_col, year_column)
    by_year: dict[int, list[float]] = {}
    for r in grid[hdr_row + 1:]:
        if yc < len(r) and is_year(r[yc]):
            v = as_number(r[var_col]) if var_col < len(r) else None
            if v is not None:
                by_year.setdefault(int(float(r[yc])), []).append(v)
    values, excluded = {}, []
    for y, vs in sorted(by_year.items()):
        if max(vs) == min(vs):
            values[y] = vs[0]
        else:
            excluded.append({"year": y, "values": vs,
                             "reason": "duplicate_year_with_differing_values"})
    digest = hashlib.sha256(Path(wb_path).read_bytes()).hexdigest()
    key = f"{Path(wb_path).name}!{norm(sheet)}!{target}"
    return {"anchors": {f"{key}!{y}": v for y, v in values.items()},
            "header_cell": f"{col_letter(var_col)}{hdr_row + 1}",
            "year_column": col_letter(yc), "year_column_rule": "pinned" if year_column else "row_alignment",
            "excluded_years": excluded, "workbook_sha256": digest,
            "anchor_class": "author_workbook"}


def assert_distinct_columns(legs: dict[str, tuple[str, str, str]]) -> None:
    """Two legs of one series must not cite the same workbook!sheet!column (swapped-header guard)."""
    seen: dict[tuple[str, str, str], str] = {}
    for leg, (wb, sh, col) in legs.items():
        k = (norm(wb), norm(sh), norm(col))
        if k in seen:
            raise ResolutionError(f"legs {seen[k]!r} and {leg!r} both cite {'!'.join(k)}; "
                                  "one author column cannot be two legs")
        seen[k] = leg
