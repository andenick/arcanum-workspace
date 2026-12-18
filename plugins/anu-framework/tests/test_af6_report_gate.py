#!/usr/bin/env python3
"""Anu v12.4 — anu-docs/scripts/report_gate.py.

Expected-red: a numbers-pack macro edited AFTER the PDF was rendered FAILs the rendered-text
check (the PDF on disk was not built from the pack); the unedited project PASSes. Also:
letter-only macro names, tamper fires on a scratch copy only, and --verify-identity FAILs when
a generator ran after the gate. Console gate lines and the JSON report are both asserted.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
IMPL = WS / "skills" / "anu-docs" / "scripts" / "report_gate.py"
FIX = HERE / "fixtures" / "v12_4" / "af6" / "af6_fixtures.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


G = _load("af6_report_gate", IMPL)
F = _load("af6_fixtures", FIX)


def _argv(p: dict, out: Path, *extra: str) -> list[str]:
    return ["--parts", str(p["parts"]), "--report-tex", str(p["report"]), "--facts",
            str(p["facts"]), "--pdf", str(p["pdf"]), "--out", str(out), *extra]


def test_clean_project_passes(tmp_path: Path, capsys):
    p = F.numbers_project(tmp_path)
    out = tmp_path / "GATE_REPORT.json"
    assert G.main(_argv(p, out)) == 0
    line = capsys.readouterr().out
    assert "overall=PASS" in line and "rendered_text=2/2" in line and "macro_names=2/2" in line
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["rendered_text"]["status"] == "PASS" and rep["tamper"]["status"] == "fired"
    assert rep["tamper"]["original_unchanged"] is True
    assert rep["artifact_identity"]["pdf"] == hashlib.sha256(p["pdf"].read_bytes()).hexdigest()


def test_macro_edited_after_render_fails_rendered_text(tmp_path: Path, capsys):
    """EXPECTED-the reference rebuild: pack and facts agree (tracer PASS) but the PDF shows the old value."""
    p = F.numbers_project(tmp_path)
    p["parts"].write_text(p["parts"].read_text(encoding="utf-8").replace("{3.2}", "{3.4}"),
                          encoding="utf-8")
    p["facts"].write_text(p["facts"].read_text(encoding="utf-8").replace("3.2", "3.4"),
                          encoding="utf-8")
    out = tmp_path / "GATE_REPORT.json"
    assert G.main(_argv(p, out)) == 1
    line = capsys.readouterr().out
    assert "overall=FAIL" in line and "rendered_text=1/2" in line and "tracer=2/2" in line
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["rendered_text"]["missing"] == [{"macro": "GrowthRate", "rendered_value": "3.4"}]
    # repaired: re-render from the edited pack -> PASS
    F.make_pdf(p["pdf"], ["Output grew 3.4 per cent a year; the labour share (wages over net "
                          "output) was 61.75 per cent."])
    assert G.main(_argv(p, out)) == 0


def test_digit_macro_name_fails(tmp_path: Path, capsys):
    p = F.numbers_project(tmp_path)
    p["parts"].write_text("\\newcommand{\\Growth2}{3.2}\n\\newcommand{\\ShareLabour}{61.75}\n"
                          "\\newcommand{\\ShareLabour}{61.75}\n", encoding="utf-8")
    r = G.macro_names(p["parts"].read_text(encoding="utf-8"))
    assert r["status"] == "FAIL" and r["not_letter_only"] == ["Growth2"]
    assert r["duplicates"] == ["ShareLabour"] and r["gate_line"] == "macro_names=1/3"


def test_generator_after_gate_fails_identity(tmp_path: Path, capsys):
    p = F.numbers_project(tmp_path)
    first = tmp_path / "GATE_1.json"
    assert G.main(_argv(p, first)) == 0
    second = tmp_path / "GATE_2.json"
    assert G.main(_argv(p, second, "--verify-identity", str(first))) == 0
    assert "identity=4/4" in capsys.readouterr().out
    # a generator re-emits the report body after the gate (same numbers, new bytes)
    p["report"].write_text(p["report"].read_text(encoding="utf-8") + "% regenerated\n",
                           encoding="utf-8")
    assert G.main(_argv(p, second, "--verify-identity", str(first))) == 1
    rep = json.loads(second.read_text(encoding="utf-8"))
    assert rep["identity_check"]["changed"] == ["report_tex:report.tex"]
