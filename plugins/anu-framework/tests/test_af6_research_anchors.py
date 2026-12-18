#!/usr/bin/env python3
"""Anu v12.4 — anu-research workbook anchors + research quote contract.

Expected-red: a case-mismatched workbook header is REFUSED (exact, case-sensitive keys); the
exact header resolves. Also: governing year column by row alignment, ambiguity refused,
two-legs-one-column guard, and validate_research_quotes.py RQ1/RQ2/RQ3. Synthetic only.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
SK = WS / "skills" / "anu-research" / "scripts"
FIX = HERE / "fixtures" / "v12_4" / "af6" / "af6_fixtures.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


WA = _load("af6_workbook_anchor", SK / "workbook_anchor.py")
VR = _load("af6_validate_research", SK / "validate_research_quotes.py")
F = _load("af6_fixtures", FIX)


def _book(tmp: Path) -> Path:
    rows = [["Synthetic widget tables"], ["Year", "Wage Share", "Profit Rate"]]
    rows += [[y, 60 + (y - 2000) * 0.5, 10 + (y - 2000) * 0.1] for y in range(2000, 2008)]
    return F.make_workbook(tmp / "synthetic_book.xlsx", rows)


def test_case_mismatched_header_is_refused(tmp_path: Path):
    """EXPECTED-the reference rebuild: 'wage share' is not 'Wage Share'; never resolved by value fit."""
    wb = _book(tmp_path)
    with pytest.raises(WA.ResolutionError) as exc:
        WA.resolve(wb, "Data", "wage share")
    assert "case-sensitive" in str(exc.value) and "Wage Share" in exc.value.available
    ok = WA.resolve(wb, "Data", "Wage Share")
    assert ok["anchors"]["synthetic_book.xlsx!Data!Wage Share!2004"] == 62.0
    assert ok["header_cell"] == "B2" and ok["year_column_rule"] == "row_alignment"
    with pytest.raises(WA.ResolutionError):
        WA.resolve(wb, "data", "Wage Share")          # sheet name is case-sensitive too


def test_governing_year_column_by_row_alignment(tmp_path: Path):
    # column A: a short misaligned year run (a note block); column C: the table's own years.
    rows = [["Notes", None, "Year", "Output"]]
    rows += [[1900 + i, None, 2000 + i, 100 + i] for i in range(6)]
    rows += [[None, None, 2006 + i, 106 + i] for i in range(4)]
    rows[1][0] = None  # left column's run misaligned on the first data row
    for i in range(10, 16):
        rows.append([1950 + i, None, None, None])
    wb = F.make_workbook(tmp_path / "two_year_cols.xlsx", rows)
    r = WA.resolve(wb, "Data", "Output")
    assert r["year_column"] == "C"
    assert r["anchors"]["two_year_cols.xlsx!Data!Output!2009"] == 109.0
    with pytest.raises(WA.ResolutionError):
        WA.resolve(wb, "Data", "Output", year_column="B")   # not a year column


def test_ambiguous_header_refused_and_distinct_legs(tmp_path: Path):
    rows = [["Year", "Rate", "Rate"]] + [[2000 + i, i, 2 * i] for i in range(6)]
    wb = F.make_workbook(tmp_path / "dup.xlsx", rows)
    with pytest.raises(WA.ResolutionError, match="ambiguous"):
        WA.resolve(wb, "Data", "Rate")
    assert WA.resolve(wb, "Data", "Rate", header_cell="C1")["anchors"]["dup.xlsx!Data!Rate!2003"] == 6.0
    with pytest.raises(WA.ResolutionError, match="one author column cannot be two legs"):
        WA.assert_distinct_columns({"A": ("dup.xlsx", "Data", "Rate"),
                                    "B": ("dup.xlsx", "Data", "Rate")})


def test_research_quote_contract(tmp_path: Path, capsys):
    bad = {"entries": [
        {"entry_id": "R001", "confidence": "paraphrase", "quote": "roughly what the author said"},
        {"entry_id": "R002", "confidence": "exact_quote", "quote": "verbatim words",
         "verbatim_check": True, "verifier": "reader-2"},
        {"entry_id": "R003", "confidence": "exact_quote", "quote": "verbatim words",
         "quote_source": "Knowledge_Base/book/FULL_TEXT_chunks_001_010.md"},
    ]}
    f = tmp_path / "S001_research.json"
    f.write_text(json.dumps(bad), encoding="utf-8")
    assert VR.main([str(f)]) == 1
    out = capsys.readouterr().out
    assert "RQ1 R001" in out and "RQ2 R002" in out and "RQ3 R003" in out
    good = {"entries": [
        {"entry_id": "R001", "confidence": "paraphrase", "quote": "",
         "paraphrase": "roughly what the author said"},
        {"entry_id": "R002", "confidence": "exact_quote", "quote": "verbatim words",
         "verbatim_check": True, "verifier": "reader-2", "locator": "pdf_page=12",
         "checked_utc": "2026-09-22T10:00:00Z", "quote_source": "sources/book.pdf"},
    ]}
    f.write_text(json.dumps(good), encoding="utf-8")
    assert VR.main([str(tmp_path)]) == 0
    assert "files=1 failures=0" in capsys.readouterr().out
