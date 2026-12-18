"""Synthetic controls for the research quotation structural contract."""
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "research_quotes", Path(__file__).resolve().parents[1]
    / "skills/anu-research/scripts/validate_research_quotes.py")
quotes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(quotes)

@pytest.mark.parametrize("entry,rule", [
    ({"quote": "synthetic", "confidence": "paraphrase"}, "RQ1"),
    ({"quote": "synthetic", "verbatim_check": True}, "RQ2"),
    ({"quote": "synthetic", "quote_source": "notes/summary.md"}, "RQ3"),
    ({"confidence": "exact_quote"}, "RQ4"),
    ({"quote": 7}, "must be a string"),
    ({"confidence": []}, "must be a string"),
])
def test_invalid_entries_fail(entry, rule):
    assert any(rule in error for error in quotes.check_entry(entry))

def test_complete_structural_receipt_passes():
    assert not quotes.check_entry(dict(
        quote="Synthetic source wording", confidence="exact_quote",
        quote_source="source/page-01.txt", verbatim_check=True,
        verifier="independent-reader", locator="page 1, paragraph 2",
        checked_utc="2026-12-16T00:00:00Z"))

def test_empty_batch_cannot_hide_behind_valid_file(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    valid = tmp_path / "valid_research.json"
    valid.write_text(json.dumps({"entries": []}), encoding="utf-8")
    assert quotes.main([str(valid), str(empty)]) == 1

def test_malformed_entries_and_json_fail(tmp_path):
    file = tmp_path / "bad_research.json"
    file.write_text(json.dumps({"entries": [None, 3]}), encoding="utf-8")
    assert len(quotes.check_file(file)) == 2
    file.write_text("{", encoding="utf-8")
    assert quotes.main([str(file)]) == 1

def test_missing_file_and_usage_fail(tmp_path):
    assert quotes.main([str(tmp_path / "missing.json")]) == 1
    assert quotes.main([]) == 2


@pytest.mark.parametrize("change", [
    {"verifier": ["reader"]},
    {"locator": {"page": 2}},
    {"verbatim_check": "true"},
    {"checked_utc": "2026-02-29T12:00:00Z"},
    {"checked_utc": "2026-04-01T25:00:00Z"},
    {"checked_utc": "2026-04-01T12:00:00-03:00"},
])
def test_invalid_receipt_fields(change):
    entry = dict(quote="test", verbatim_check=True, verifier="reader",
                 locator="page 2", checked_utc="2024-02-29T12:00:00+00:00")
    assert quotes.check_entry(entry) == []
    assert any("RQ2" in error for error in quotes.check_entry({**entry, **change}))
