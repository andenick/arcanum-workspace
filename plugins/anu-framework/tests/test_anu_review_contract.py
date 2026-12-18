#!/usr/bin/env python3
"""Contract tests for the anu-review certifier scripts (anu-review v5.2).

These tests pin the behaviour that `skills/anu-review/SKILL.md` promises and
that the earlier scripts did not deliver:

  * a structurally-complete-looking but invalid input never reaches COMPLETE or
    EXEMPLARY (token-only layout, synthetic registry, malformed data file,
    NOT CERTIFIED EPR with 0 % faithfulness);
  * missing evidence is the non-band level UNVERIFIED, never a pass;
  * D13 / D14 act as gates; D10 has exactly one formula (0.35 / 0.55 / 0.10);
  * the EPR status is one exact enum value (NOT CERTIFIED is never CERTIFIED),
    and faithfulness is reported separately from document completeness.

Every fixture is built here, in `tmp_path`, from minimal synthetic text.
Nothing outside the pytest temp directory is read or written.

Run:  python -m pytest -q tests/test_anu_review_contract.py   (cwd: repository root)
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "anu-review"
SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True

import generate_report  # noqa: E402
import run_review  # noqa: E402
import validate_epr  # noqa: E402

HIGH = {"COMPLETE", "EXEMPLARY"}

GOOD_CSV = "year,S001-A\n2000,1.0\n2001,2.0\n2002,3.0\n"
MALFORMED_CSV = "year,S001-A\n2000,not-a-number\n2001,###\n2002,\n"

GOOD_DPR = (
    "## Quick Reference\n| Series | S001 |\n|---|---|\n\n"
    '## Context\n> "a synthetic quotation"\n\n'
    "## Subsources\nS001A: synthetic input\n\n"
    "## Transformation\nT001: a transform\n\n"
    "## Validation\nverified against the source; knowledge base extraction linked.\n"
)
EPR_SECTIONS = (
    "## Agent Understanding\nI understand the method.\n\n"
    '## Book Context\n> "a synthetic quotation"\n\n'
    "## Original Methodology\nThe author built the series from X.\n\n"
    "## Current Methodology\nThe extension uses X.\n\n"
    "## Methodology Changes\nNone.\n\n"
    "## Transition\nSplice year 2000, overlap checked.\n\n"
)
GOOD_EPR = EPR_SECTIONS + "| Faithfulness Score | 92% |\n| Certification | CERTIFIED |\n"
ZERO_FAITH_EPR = EPR_SECTIONS + "| Faithfulness Score | 0% |\n| Certification | NOT CERTIFIED |\n"
GOOD_DECOMP = (
    "## Quick Reference\n| Item | Value |\n|---|---|\n\n"
    "## Construction steps\n1. load\n2. process\n\n"
    "```mermaid\nflowchart TD\n A-->B\n```\n\n"
    "## Source methodology\nformula and source documented.\n"
)
LEDGER_FLAGS = ("research", "dpr", "epr", "decomposition", "loader",
                "processor", "validator", "chopped", "extenbook")


def _w(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _xlsx(path: Path) -> None:
    sheets = "".join(f'<sheet name="{n}" sheetId="{i}"/>' for i, n in
                     enumerate(("Data", "Provenance", "Research", "Construction"), 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f"<workbook><sheets>{sheets}</sheets></workbook>")


def build_module(root: Path, *, status: str = "validated", csv: str = GOOD_CSV,
                 epr: str = GOOD_EPR, extra_entry: dict | None = None,
                 processor_extra: str = "") -> Path:
    """A minimal, internally consistent, single-series module (module layout)."""
    entry = {"series_id": "S001", "tier": 1, "chapter": 1, "status": status,
             "content_type": "time_series", "validation_class": "book_verified"}
    entry.update(extra_entry or {})
    _w(root / "series_registry.json", json.dumps({"series": {"S001": entry}}))
    _w(root / "docs" / "series" / "S001_DPR.md", GOOD_DPR)
    _w(root / "docs" / "series" / "S001_EPR.md", epr)
    _w(root / "docs" / "series" / "S001_DECOMPOSITION.md", GOOD_DECOMP)
    _w(root / "research" / "S001_research.json", json.dumps(
        {"entries": [{"k": "v"}], "methodology_summary": "x", "citations": ["c"]}))
    _w(root / "chopped" / "S001_chopped.csv", csv)
    _w(root / "shiny" / "chapter_01.csv", GOOD_CSV)
    _xlsx(root / "extenbooks" / "S001_extenbook.xlsx")
    _w(root / "series_catalog.json", json.dumps({"series": {"S001": {}}}))
    _w(root / "SUBSERIES_METADATA.json", json.dumps({"S001": {"S001-A": {}}}))
    _w(root / "ANU_LEDGER.json", json.dumps(
        {"artifacts": {"S001": {f: True for f in LEDGER_FLAGS}}}))
    _w(root / "code" / "L01_loaders" / "L01_load_S001.py", "def load():\n    return []\n")
    _w(root / "code" / "P02_processors" / "P02_process_S001.py",
       "def process():\n    return {}\n" + processor_extra)
    return root


def build_token_only_layout(root: Path) -> Path:
    """The R Shiny layout with every presence token and no registry.

    Old checks scored this 100 % / EXEMPLARY from file and token existence alone.
    """
    viz, app = root / "Technical" / "ShinyApp", root / "Technical" / "AnuShinyApp"
    _w(viz / "data" / "absorbed" / "chapter_01_data.csv", GOOD_CSV)
    _w(viz / "data" / "absorbed" / "chapter_01_extended.csv", GOOD_CSV)
    _w(viz / "data" / "absorbed" / "catalogs" / "FIGURE_SERIES_CATALOG.json", json.dumps(
        {"Fig1.1": {"chapter": 1, "series_ids": ["S001"], "description": "d"}}))
    _w(viz / "docs" / "series" / "S001_DPR.md", GOOD_DPR)
    _w(viz / "docs" / "series" / "S001_EPR.md", GOOD_EPR)
    _w(app / "R" / "data_loader.R", 'CH1_SERIES_MAPPING <- list(\n  S001 = list(name = "x")\n)\n')
    _w(app / "R" / "chart_builder.R", "is_chapter1_series <- function(x) TRUE\n# build chapter 1\n")
    _w(app / "tests" / "test_chapter_01.R",
       "# CHAPTER_METADATA SERIES_MAPPING data csv file.exists DPR EPR figure catalog FIGURE\n")
    return root


def green_receipt() -> dict:
    """An evidence receipt that supplies every non-mechanical input at 100."""
    return {
        "schema": "anu-review-evidence-v1",
        "source_reading": {"performed": True, "reader": "test", "claims_checked": 3,
                           "values_traced": True},
        "dimension_scores": {"D1": 100, "D2": 100, "D11": 100},
        "d8_execution": {"required": 2, "passed": 2},
        "d10": {"d10b": 100, "d10c": 100},
        "d14": {"score": 100},
    }


def review(root: Path, evidence=None, series=("S001",)):
    return run_review.run_chapter_review(
        chapter_num=1, project_root=root, chapter_title="synthetic",
        series_ids=list(series), evidence=evidence)


# --------------------------------------------------------------------------- positive control
def test_clean_synthetic_module_with_receipt_reaches_a_high_level(tmp_path):
    """Without this, the negative tests below could pass because nothing ever passes."""
    r = review(build_module(tmp_path / "m"), green_receipt())
    assert r.d13["verdict"] == "PASS"
    assert r.certification_level in HIGH, (r.certification_level, r.overall_score, r.reasons, r.gaps)
    assert r.external_distribution == "APPROVED"


def test_clean_synthetic_module_without_receipt_is_unverified(tmp_path):
    r = review(build_module(tmp_path / "m"))
    assert r.certification_level == "UNVERIFIED"
    assert set(r.unverified) >= {"D1", "D2", "D11"}


# --------------------------------------------------------------------------- invalid inputs never certify
def test_token_only_layout_is_not_certified(tmp_path):
    root = build_token_only_layout(tmp_path / "legacy")
    for ev in (None, green_receipt()):
        r = review(root, ev)
        assert r.certification_level not in HIGH, (r.certification_level, r.overall_score)
        assert r.certification_level == "UNVERIFIED"  # D13 cannot be evidenced without a registry
    # the old presence checks survive only as weight-0 diagnostics
    assert r.diagnostics, "legacy presence checks should still be reported"
    assert all(d.weight == 0.0 and d.basis == "diagnostic" for d in r.diagnostics.values())


def test_review_layout_block_in_registry_is_honoured(tmp_path):
    root = build_module(tmp_path / "m")
    reg = json.loads((root / "series_registry.json").read_text(encoding="utf-8"))
    reg["review_layout"] = {"viz_app_root": "viz", "anu_app_root": "app", "absorbed_data_dir": "abs"}
    _w(root / "series_registry.json", json.dumps(reg))
    _w(root / "app" / "R" / "data_loader.R", 'CH1_SERIES_MAPPING <- list(S001 = list(a = 1))\n')
    r = review(root, green_receipt())
    assert "mapping" in r.diagnostics and r.diagnostics["mapping"].score == 1.0
    assert r.certification_level in HIGH  # diagnostics neither raise nor lower the level


@pytest.mark.parametrize("status", ["synthetic", "placeholder", "approximated", "frozen", "estimated"])
def test_synthetic_status_in_registry_is_incomplete(tmp_path, status):
    r = review(build_module(tmp_path / "m", status=status), green_receipt())
    assert r.d13["verdict"] == "FAIL"
    assert r.certification_level == "INCOMPLETE"


def test_estimated_from_benchmarks_marker_fails_d13(tmp_path):
    root = build_module(tmp_path / "m", extra_entry={"data_quality": "estimated_from_benchmarks"})
    r = review(root, green_receipt())
    assert r.d13["verdict"] == "FAIL" and r.certification_level == "INCOMPLETE"


def test_random_generator_in_a_script_fails_d13(tmp_path):
    root = build_module(tmp_path / "m", processor_extra="import numpy as np\nx = np.random.rand(3)\n")
    r = review(root, green_receipt())
    assert r.d13["verdict"] == "FAIL" and r.certification_level == "INCOMPLETE"


def test_validation_class_mislabel_fails_d13(tmp_path):
    root = build_module(tmp_path / "m", status="book_period_validated",
                        extra_entry={"validation_class": "theoretical"})
    r = review(root, green_receipt())
    assert r.d13["verdict"] == "FAIL" and r.certification_level == "INCOMPLETE"


def test_malformed_data_file_is_a_blocker(tmp_path):
    r = review(build_module(tmp_path / "m", csv=MALFORMED_CSV), green_receipt())
    assert r.certification_level == "INCOMPLETE"
    assert any("malformed" in b for b in r.blockers)


def test_not_certified_zero_faithfulness_epr_never_certifies(tmp_path):
    r = review(build_module(tmp_path / "m", epr=ZERO_FAITH_EPR), green_receipt())
    assert r.certification_level not in HIGH
    assert r.d13["verdict"] == "FAIL"  # D13 item 5: faithfulness < 50 % flagged


def test_unreadable_registry_cannot_certify(tmp_path):
    root = build_module(tmp_path / "m")
    _w(root / "series_registry.json", "{ not json")
    assert review(root, green_receipt()).certification_level not in HIGH


def test_empty_scope_is_a_blocker(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    r = run_review.run_chapter_review(chapter_num=1, project_root=root, series_ids=None, evidence=green_receipt())
    assert r.certification_level == "INCOMPLETE" and r.blockers


# --------------------------------------------------------------------------- evidence receipt
def test_receipt_can_only_lower_a_mechanical_score(tmp_path):
    root = build_module(tmp_path / "m")
    ev = green_receipt()
    ev["dimension_scores"]["D11"] = 100
    base = review(root, ev)
    assert base.dimensions["D3"].score == 1.0
    ev["dimension_scores"]["D3"] = 40
    assert review(root, ev).dimensions["D3"].score == pytest.approx(0.4)


@pytest.mark.parametrize("bad_source", [
    {"performed": False, "claims_checked": 3, "values_traced": True},
    {"performed": True, "claims_checked": 0, "values_traced": True},
    {},
])
def test_invalid_source_reading_receipt_is_not_a_pass(tmp_path, bad_source):
    ev = green_receipt()
    ev["source_reading"] = bad_source
    assert review(build_module(tmp_path / "m"), ev).certification_level == "UNVERIFIED"


def test_receipt_denying_value_tracing_fails_d13(tmp_path):
    ev = green_receipt()
    ev["source_reading"]["values_traced"] = False
    r = review(build_module(tmp_path / "m"), ev)
    assert r.d13["verdict"] == "FAIL" and r.certification_level == "INCOMPLETE"


def test_out_of_range_receipt_values_are_ignored(tmp_path):
    ev = green_receipt()
    ev["dimension_scores"]["D1"] = 250
    r = review(build_module(tmp_path / "m"), ev)
    assert r.dimensions["D1"].score is None and r.certification_level == "UNVERIFIED"


# --------------------------------------------------------------------------- gates and weights
def test_weights_sum_to_100_and_match_skill_md():
    assert sum(run_review.WEIGHTS.values()) == pytest.approx(100.0)
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for key, weight in run_review.WEIGHTS.items():
        row = [ln for ln in text.splitlines() if ln.startswith(f"| {key} ")]
        assert row and f"| {weight:g}% |" in row[0], (key, row)


def test_decide_certification_gate_caps():
    d = run_review.decide_certification
    ok = dict(score=97.0, d13_verdict="PASS", d14=98.0, source_receipt=True, all_verified=True, blockers=[])
    assert d(**ok)["level"] == "EXEMPLARY"
    r = d(**{**ok, "d14": None})
    assert r["level"] == "COMPLETE" and r["external_distribution"] != "APPROVED"
    r = d(**{**ok, "d14": 85.0})
    assert r["level"] == "COMPLETE" and r["external_distribution"] == "BLOCKED"
    assert d(**{**ok, "d13_verdict": "FAIL"})["level"] == "INCOMPLETE"
    for v in ("UNVERIFIED", None):
        assert d(**{**ok, "d13_verdict": v})["level"] not in HIGH
    assert d(**{**ok, "source_receipt": False})["level"] not in HIGH
    assert d(**{**ok, "all_verified": False})["level"] not in HIGH
    assert d(**{**ok, "blockers": ["malformed data"]})["level"] == "INCOMPLETE"
    assert d(**{**ok, "score": 86.0})["level"] == "COMPLETE"
    assert d(**{**ok, "score": 84.9})["level"] == "ADEQUATE"
    assert d(**{**ok, "score": 69.9})["level"] == "INCOMPLETE"


def test_d10_single_formula():
    assert run_review.compute_d10(100, 100, 0) == pytest.approx(90.0)
    assert run_review.compute_d10(100, 100, 100) == pytest.approx(100.0)
    assert run_review.compute_d10(62.5, 85.71, 33.33) == pytest.approx(72.35, abs=0.01)


def test_skill_md_states_one_d10_formula():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    live = text.split("## Version History")[0]
    assert "bonus, adds up to 10%" not in live
    assert "40% of D10" not in live and "60% of D10" not in live
    assert "35% of D10" in live and "55% of D10" in live and "10% of D10" in live


def test_report_does_not_call_an_invalid_input_a_reference_implementation(tmp_path):
    r = review(build_module(tmp_path / "m", status="synthetic"))
    text = generate_report.generate_review_report(
        1, "t", ["S001"], r.dimensions, r.overall_score, r.certification_level, r.gaps, r.action_items)
    for phrase in ("reference implementation", "exceeds all standards", "All checks passed"):
        assert phrase not in text


# --------------------------------------------------------------------------- EPR status and faithfulness
@pytest.mark.parametrize("label", ["CERTIFIED", "CERTIFIED WITH NOTES", "NOT CERTIFIED"])
def test_epr_status_exact_enum_round_trip(label):
    f = validate_epr.extract_certification_status
    assert f(f"| Certification | {label} |\n") == label
    assert f(f"**Certification Status**: {label}\n") == label
    assert f(f"{label}\n") == label


def test_epr_not_certified_is_not_parsed_as_certified():
    f = validate_epr.extract_certification_status
    assert f("Faithfulness: 0%\nNOT CERTIFIED\n") == "NOT CERTIFIED"
    assert f("| Certification | NOT CERTIFIED |") == "NOT CERTIFIED"


def test_epr_status_missing_and_prose_mentions_rejected():
    f = validate_epr.extract_certification_status
    assert f("No status field here.\n") is None
    assert f("The earlier extension was CERTIFIED in 2020 but is under review.\n") is None
    assert f("This is not CERTIFIED yet.\n") is None


def test_epr_status_conflicting_fields_rejected():
    f = validate_epr.extract_certification_status
    assert f("| Certification | CERTIFIED |\n| Certification | NOT CERTIFIED |\n") is None
    assert f("| Certification | NOT CERTIFIED |\n| Certification Status | NOT CERTIFIED |\n") == "NOT CERTIFIED"


def _parse(tmp_path: Path, text: str):
    p = tmp_path / "S900_EPR.md"
    p.write_text(text, encoding="utf-8", newline="\n")
    return validate_epr.validate_epr_file(p)


def test_epr_zero_faithfulness_is_flagged_and_not_positive(tmp_path):
    r = _parse(tmp_path, ZERO_FAITH_EPR)
    assert r.certification_status == "NOT CERTIFIED"
    assert r.faithfulness_score == 0.0
    assert r.faithfulness_flag, "faithfulness < 50% must be flagged for data acquisition"


def test_epr_faithfulness_threshold_and_range(tmp_path):
    assert _parse(tmp_path, "| Faithfulness Score | 92.5% (rubric) |\n").faithfulness_score == pytest.approx(0.925)
    assert not _parse(tmp_path, "| Faithfulness Score | 92.5% |\n").faithfulness_flag
    assert not _parse(tmp_path, "| Faithfulness Score | 50% |\n").faithfulness_flag
    assert _parse(tmp_path, "| Faithfulness Score | 49% |\n").faithfulness_flag
    bad = _parse(tmp_path, "| Faithfulness Score | 150% |\n")
    assert bad.faithfulness_score is None and any("range" in i.lower() for i in bad.issues)


def test_epr_completeness_is_separate_from_faithfulness(tmp_path):
    r0 = _parse(tmp_path, ZERO_FAITH_EPR)
    r1 = _parse(tmp_path, GOOD_EPR)
    assert r0.score == pytest.approx(r1.score) == pytest.approx(1.0)  # equally complete documents
    assert r0.faithfulness_flag and not r1.faithfulness_flag
    assert (r0.certification_status, r0.faithfulness_flag) != (r1.certification_status, r1.faithfulness_flag)
    assert r0.issues != r1.issues
