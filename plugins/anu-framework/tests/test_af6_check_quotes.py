#!/usr/bin/env python3
"""Anu v12.4 — DOC12 quote gate, anu-docs/scripts/check_quotes.py.

Expected-red: a paraphrase inside quotation marks FAILs, and passes once the span is made
verbatim. Also: unledgered quotation, agent-written digest as source, locator mismatch,
declared verbatim text file, counted console line and --json output. Synthetic fixtures only.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
IMPL = WS / "skills" / "anu-docs" / "scripts" / "check_quotes.py"
FIX = HERE / "fixtures" / "v12_4" / "af6" / "af6_fixtures.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


CQ = _load("af6_check_quotes", IMPL)
F = _load("af6_fixtures", FIX)


def _run(argv: list[str], capsys) -> tuple[int, str]:
    code = CQ.main(argv)
    return code, capsys.readouterr().out


def test_doc12_implemented_in_py():
    assert "DOC12" in IMPL.read_text(encoding="utf-8")


def test_verbatim_quotes_pass_tex_and_md(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    code, out = _run(["--doc", str(p["tex"]), "--doc", str(p["md"]), "--ledger", str(p["ledger"]),
                      "--used-in", "report", "--root", str(tmp_path)], capsys)
    # brief.md is checked under used_in=report too (Q001 lists report;brief)
    assert code == 0, out
    assert "DOC12 PASS quotes=2/2" in out          # the commented tex quote is ignored
    assert "DOC12 PASS quotes=1/1" in out          # blockquote; attribution + code ignored
    assert "overall=PASS quotes=3/3" in out


def test_paraphrase_inside_quotation_marks_fails_then_passes(tmp_path: Path, capsys):
    """EXPECTED-the reference rebuild: text in quotation marks that is not verbatim is a paraphrase -> FAIL."""
    p = F.quote_project(tmp_path)
    p["tex"].write_text(f"The author says ``{F.PARAPHRASE_1}''.\n", encoding="utf-8")
    code, out = _run(["--doc", str(p["tex"]), "--ledger", str(p["ledger"]),
                      "--root", str(tmp_path), "--json", str(tmp_path / "q.json")], capsys)
    assert code == 1
    assert "paraphrase_in_quotation_marks" in out and "quotes=0/1" in out
    rep = json.loads((tmp_path / "q.json").read_text(encoding="utf-8"))
    assert rep["overall"] == "FAIL" and rep["gate_line"] == "quotes=0/1"
    assert rep["documents"][0]["results"][0]["nearest_quote_id"] == "Q001"
    # repaired: quote verbatim
    p["tex"].write_text(f"The author says ``{F.VERBATIM_1}''.\n", encoding="utf-8")
    code, out = _run(["--doc", str(p["tex"]), "--ledger", str(p["ledger"]),
                      "--root", str(tmp_path)], capsys)
    assert code == 0 and "quotes=1/1" in out


def test_unledgered_quotation_fails(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    p["md"].write_text('As one reviewer put it, "an entirely different sentence about ships".\n',
                       encoding="utf-8")
    code, out = _run(["--doc", str(p["md"]), "--ledger", str(p["ledger"]),
                      "--used-in", "brief", "--root", str(tmp_path)], capsys)
    assert code == 1 and "unledgered_quotation" in out and "quotes=0/1" in out


def test_ledger_row_absent_from_source_fails(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    F.write_ledger(p["ledger"], [F.ledger_row("Q001", F.PARAPHRASE_1, "sources/synthetic_book.pdf",
                                              "pdf_page=1", "report")])
    p["tex"].write_text(f"``{F.PARAPHRASE_1}''\n", encoding="utf-8")
    code, out = _run(["--doc", str(p["tex"]), "--ledger", str(p["ledger"]),
                      "--root", str(tmp_path)], capsys)
    assert code == 1 and "source_mismatch" in out


def test_locator_mismatch_fails(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    F.write_ledger(p["ledger"], [F.ledger_row("Q001", F.VERBATIM_1, "sources/synthetic_book.pdf",
                                              "pdf_page=2", "report")])
    p["tex"].write_text(f"``{F.VERBATIM_1}''\n", encoding="utf-8")
    code, out = _run(["--doc", str(p["tex"]), "--ledger", str(p["ledger"]),
                      "--root", str(tmp_path)], capsys)
    assert code == 1 and "locator_mismatch" in out


def test_agent_digest_is_never_a_quote_source(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    digest = tmp_path / "kb" / "FULL_TEXT_ch01.md"
    digest.parent.mkdir(parents=True)
    digest.write_text(f"Summary: {F.VERBATIM_1}.\n", encoding="utf-8")
    F.write_ledger(p["ledger"], [F.ledger_row("Q001", F.VERBATIM_1, "kb/FULL_TEXT_ch01.md",
                                              "ch01", "report")])
    p["tex"].write_text(f"``{F.VERBATIM_1}''\n", encoding="utf-8")
    code, out = _run(["--doc", str(p["tex"]), "--ledger", str(p["ledger"]),
                      "--root", str(tmp_path)], capsys)
    assert code == 1 and "digest_source" in out


def test_declared_verbatim_text_file_is_accepted(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    page = tmp_path / "pages" / "p001.txt"
    page.parent.mkdir(parents=True)
    page.write_text(F.PAGE_1 + "\n", encoding="utf-8")
    (tmp_path / "VERBATIM.txt").write_text("pages/p001.txt  # text layer of page 1\n",
                                           encoding="utf-8")
    F.write_ledger(p["ledger"], [F.ledger_row("Q001", F.VERBATIM_1, "pages/p001.txt", "p.1",
                                              "report")])
    p["tex"].write_text(f"``{F.VERBATIM_1}''\n", encoding="utf-8")
    base = ["--doc", str(p["tex"]), "--ledger", str(p["ledger"]), "--root", str(tmp_path)]
    code, out = _run(base, capsys)
    assert code == 1 and "digest_source" in out            # undeclared -> refused
    code, out = _run(base + ["--verbatim-list", str(tmp_path / "VERBATIM.txt")], capsys)
    assert code == 0 and "quotes=1/1" in out


def test_no_quotes_is_not_pass(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    p["tex"].write_text("No quotations here.\n", encoding="utf-8")
    code, out = _run(["--doc", str(p["tex"]), "--ledger", str(p["ledger"]),
                      "--root", str(tmp_path)], capsys)
    assert code == 0 and "overall=no-quotes quotes=0/0" in out and "PASS" not in out


def test_ledger_missing_columns_is_usage_error(tmp_path: Path, capsys):
    p = F.quote_project(tmp_path)
    bad = tmp_path / "bad.csv"
    bad.write_text("quote_id,quote_text\nQ1,x\n", encoding="utf-8")
    code, _ = _run(["--doc", str(p["tex"]), "--ledger", str(bad)], capsys)
    assert code == 2
