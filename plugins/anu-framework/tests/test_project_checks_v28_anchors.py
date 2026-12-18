#!/usr/bin/env python3
"""Self-tests for anu-doctor v2.12 P40b (Anu Framework v12.3, item F6).

P40b — anchor independence proved by an expected-red case. The fixtures cover
all four arms of the predicate:

  (a) an IDENTITY validator (`assert df["x"].sum() == df["x"].sum()`) with a
      declared ``expected_red: {perturbation: shuffle}`` => FAIL "vacuous
      validator" (it exits 0 on a shuffled input, so a green run proves nothing);
  (b) a REAL anchor validator (`abs(x[1990] - 42.0) < 1e-6`, and 1990 == 42 in
      the fixture CSV) with a declared ``expected_red: {perturbation: negate}``
      => PASS (the validator exits non-zero on the negated input);
  (c) no declaration at all => WARN "no expected-red case declared", downgraded
      to a NOTE when the series carries the honest
      ``independent_anchor_census.status == "no_printed_anchor_available"``;
  (d) a validator whose input cannot be redirected (a hardcoded path, no env
      var, no ``input_arg``) => WARN "cannot redirect validator input".

Plus the non-destructiveness gate: the fixture CSV must be byte-identical after
a run, and no ``_scratch_p40b/`` (or any other new path) may remain in the
project tree.

Every fixture is synthetic and lives in pytest's tmp_path — no real project is
read or written by this module.

Run:  python -m pytest -q     (cwd: anu)
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

WS = Path(__file__).resolve().parents[1]
DOCTOR_IMPL = (WS / "skills" / "anu-doctor"
               / "check_project.py")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load(DOCTOR_IMPL, "adcp_v28_anchors")


# ------------------------------------------------------------------ helpers
def _run_one(check: str, proj: Path):
    res = M.Result()
    reg = M.normalize_registry(json.loads(
        (proj / "series_registry.json").read_text(encoding="utf-8")))
    M.CHECKS[check](proj, reg, res)
    return res.checks[check]


def _status(rec) -> str:
    return "PASS" if rec["ok"] else rec["severity"]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# The fixture data: 1990 == 42.0 is the anchor the real validator asserts.
DATA_CSV = "year,value\n1989,17.0\n1990,42.0\n1991,55.0\n1992,73.0\n"

# (a) identity validator — tautological by construction. Reads whatever
#     V03_INPUT_CSV points at, then compares a value to itself.
IDENTITY_V03 = '''\
import csv, os, sys
path = os.environ.get("V03_INPUT_CSV", "data/D001.csv")
rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
total = sum(float(r["value"]) for r in rows)
assert total == sum(float(r["value"]) for r in rows), "identity broken"
print("PASS")
sys.exit(0)
'''

# (b) real anchor validator — asserts the printed book value for 1990.
ANCHOR_V03 = '''\
import csv, os, sys
path = os.environ.get("V03_INPUT_CSV", "data/D002.csv")
rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
vals = {int(r["year"]): float(r["value"]) for r in rows}
if abs(vals[1990] - 42.0) > 1e-6:
    print("FAIL: 1990 anchor %r != 42.0" % vals[1990])
    sys.exit(1)
print("PASS")
sys.exit(0)
'''

# (d) unredirectable validator — a hardcoded path and not a single env read.
HARDCODED_V03 = '''\
import csv, sys
rows = list(csv.DictReader(open("data/D004.csv", newline="", encoding="utf-8")))
print("PASS", len(rows))
sys.exit(0)
'''


def _project(tmp_path: Path, name: str, series: dict) -> Path:
    proj = tmp_path / name
    (proj / "code" / "V03_validators").mkdir(parents=True, exist_ok=True)
    (proj / "data").mkdir(parents=True, exist_ok=True)
    (proj / "series_registry.json").write_text(
        json.dumps({"project": name, "series": series}, indent=2),
        encoding="utf-8")
    return proj


def _series(sid: str, expected_red: dict | None = None, **extra) -> dict:
    entry = {"series_id": sid, "status": "loaded", "publish": True,
             "content_type": "time_series",
             "file_path": f"data/{sid}.csv"}
    validation: dict = {}
    if expected_red is not None:
        validation["expected_red"] = expected_red
    validation.update(extra.pop("validation", {}))
    if validation:
        entry["validation"] = validation
    entry.update(extra)
    return entry


def _install(proj: Path, sid: str, source: str, csv_text: str = DATA_CSV) -> Path:
    (proj / "code" / "V03_validators" / f"V03_{sid}.py").write_text(
        source, encoding="utf-8")
    data = proj / "data" / f"{sid}.csv"
    data.write_text(csv_text, encoding="utf-8")
    return data


def _tree(root: Path) -> dict:
    return {str(p.relative_to(root)): _sha(p)
            for p in sorted(root.rglob("*")) if p.is_file()}


# ------------------------------------------------------------- registration
def test_P40b_is_registered_after_P40():
    assert "P40b" in M.CHECKS
    keys = list(M.CHECKS)
    assert keys.index("P40b") == keys.index("P40") + 1
    assert tuple(int(x) for x in M.DOCTOR_VERSION.split(".")) >= (2, 12)


def test_pre_existing_checks_still_registered():
    """F6 must not remove or rename anything the golden baseline depends on."""
    for key in ("P01", "P09", "P23", "P30", "P32", "P32b", "P33", "P40", "P43",
                "P45", "P46", "P47", "P49", "P06b", "P29b", "P44", "P09b",
                "P48", "P50", "P51"):
        assert key in M.CHECKS


# ============================ (a) identity validator =======================
def test_P40b_red_identity_validator_is_vacuous(tmp_path: Path):
    proj = _project(tmp_path, "VacuousRed",
                    {"D001": _series("D001", {"perturbation": "shuffle"})})
    _install(proj, "D001", IDENTITY_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "D001" in joined and "vacuous validator" in joined
    assert "shuffle" in joined
    assert "1 vacuous" in rec["detail"]


def test_P40b_red_identity_validator_under_scale(tmp_path: Path):
    """The same tautology is caught by the scale perturbation with a factor."""
    proj = _project(tmp_path, "VacuousScale",
                    {"D001": _series("D001",
                                     {"perturbation": "scale", "factor": 2})})
    _install(proj, "D001", IDENTITY_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec
    assert "vacuous validator" in " | ".join(rec["items"])


# ============================ (b) real anchor validator ====================
def test_P40b_green_real_anchor_goes_red(tmp_path: Path):
    proj = _project(tmp_path, "AnchorGreen",
                    {"D002": _series("D002", {"perturbation": "negate"})})
    _install(proj, "D002", ANCHOR_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "PASS", rec
    assert "1 executed" in rec["detail"] and "1 red" in rec["detail"]


def test_P40b_green_real_anchor_goes_red_on_shuffle(tmp_path: Path):
    proj = _project(tmp_path, "AnchorGreenShuffle",
                    {"D002": _series("D002", {"perturbation": "shuffle"})})
    _install(proj, "D002", ANCHOR_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "PASS", rec


def test_P40b_mixed_project_reports_both(tmp_path: Path):
    """A real anchor next to a tautology: FAIL, naming only the tautology."""
    proj = _project(tmp_path, "Mixed", {
        "D001": _series("D001", {"perturbation": "shuffle"}),
        "D002": _series("D002", {"perturbation": "negate"}),
    })
    _install(proj, "D001", IDENTITY_V03)
    _install(proj, "D002", ANCHOR_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "D001" in joined
    assert "D002" not in joined
    assert "2 executed" in rec["detail"] and "1 red" in rec["detail"]


# ============================ (c) no declaration ===========================
def test_P40b_warns_when_no_expected_red_declared(tmp_path: Path):
    proj = _project(tmp_path, "Undeclared", {"D002": _series("D002")})
    _install(proj, "D002", ANCHOR_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "WARN", rec
    joined = " | ".join(rec["items"])
    assert "D002: no expected-red case declared" in joined
    assert "0 declared" in rec["detail"]


def test_P40b_census_downgrades_missing_declaration_to_note(tmp_path: Path):
    proj = _project(tmp_path, "Census", {
        "D002": _series("D002", validation={
            "independent_anchor_census": {
                "status": "no_printed_anchor_available",
                "reason": "log-scale figure, no per-year printed value",
            }}),
    })
    _install(proj, "D002", ANCHOR_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "PASS", f"a censused series must not WARN: {rec}"
    joined = " | ".join(rec["items"])
    assert "(NOTE)" in joined and "no_printed_anchor_available" in joined
    assert "census-exempt" in rec["detail"]


def test_P40b_census_does_not_excuse_a_vacuous_declared_case(tmp_path: Path):
    """The census exemption covers a MISSING declaration only."""
    proj = _project(tmp_path, "CensusVacuous", {
        "D001": _series("D001", {"perturbation": "shuffle"}, validation={
            "independent_anchor_census": {
                "status": "no_printed_anchor_available", "reason": "x"}}),
    })
    _install(proj, "D001", IDENTITY_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec
    assert "vacuous validator" in " | ".join(rec["items"])


# ============================ (d) cannot redirect ==========================
def test_P40b_warns_when_input_cannot_be_redirected(tmp_path: Path):
    proj = _project(tmp_path, "NoRedirect",
                    {"D004": _series("D004", {"perturbation": "shuffle"})})
    _install(proj, "D004", HARDCODED_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "WARN", rec
    joined = " | ".join(rec["items"])
    assert "cannot redirect validator input" in joined
    assert "D004" in joined


def test_P40b_warns_on_unknown_perturbation(tmp_path: Path):
    proj = _project(tmp_path, "BadKind",
                    {"D002": _series("D002", {"perturbation": "teleport"})})
    _install(proj, "D002", ANCHOR_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "WARN", rec
    assert "unknown perturbation" in " | ".join(rec["items"])


def test_P40b_declared_input_arg_is_honoured(tmp_path: Path):
    """An explicit input_arg overrides env-var sniffing."""
    argv_v03 = (
        "import csv, sys\n"
        "path = sys.argv[sys.argv.index('--input') + 1]\n"
        "rows = list(csv.DictReader(open(path, newline='', encoding='utf-8')))\n"
        "vals = {int(r['year']): float(r['value']) for r in rows}\n"
        "sys.exit(0 if abs(vals[1990] - 42.0) <= 1e-6 else 1)\n")
    proj = _project(tmp_path, "ArgRedirect",
                    {"D002": _series("D002", {"perturbation": "negate",
                                              "input_arg": "--input"})})
    _install(proj, "D002", argv_v03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "PASS", rec


# ============================ mutation-harness reuse =======================
def test_P40b_reads_a_mutation_check_matrix_as_an_executed_case(tmp_path: Path):
    """A mutation_check.py matrix is a declared AND executed expected-red case."""
    proj = _project(tmp_path, "MutMatrix", {"D002": _series("D002")})
    _install(proj, "D002", ANCHOR_V03)
    (proj / "tools").mkdir(parents=True, exist_ok=True)
    (proj / "tools" / "mutation_matrix.json").write_text(json.dumps({
        "project": "MutMatrix",
        "series": {"D002": {"mutations": {
            "scale_+1pct": {"verdict": "CAUGHT"},
            "shift_year_+1": {"verdict": "CAUGHT"},
            "swap_2_mid": {"verdict": "EXEMPT"}}}},
    }), encoding="utf-8")
    rec = _run_one("P40b", proj)
    assert _status(rec) == "PASS", rec
    assert "1 declared" in rec["detail"] and "1 executed" in rec["detail"]


def test_P40b_blind_mutation_cell_is_a_vacuous_finding(tmp_path: Path):
    proj = _project(tmp_path, "MutBlind", {"D001": _series("D001")})
    _install(proj, "D001", IDENTITY_V03)
    (proj / "tools").mkdir(parents=True, exist_ok=True)
    (proj / "tools" / "mutation_matrix.json").write_text(json.dumps({
        "series": {"D001": {"mutations": {
            "scale_+1pct": {"verdict": "BLIND"},
            "swap_2_mid": {"verdict": "CAUGHT"}}}},
    }), encoding="utf-8")
    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "BLIND" in joined and "scale_+1pct" in joined


def test_P40b_expected_red_case_file_is_recorded_not_executed(tmp_path: Path):
    proj = _project(tmp_path, "CaseFile", {"D002": _series("D002")})
    _install(proj, "D002", ANCHOR_V03)
    (proj / "tests").mkdir(parents=True, exist_ok=True)
    (proj / "tests" / "expected_red_D002.py").write_text(
        "def test_expected_red():\n    assert True\n", encoding="utf-8")
    rec = _run_one("P40b", proj)
    assert _status(rec) == "WARN", rec
    joined = " | ".join(rec["items"])
    assert "expected-red case declared as a file" in joined
    assert "1 declared" in rec["detail"]


# ============================ scope + inapplicability ======================
def test_P40b_skips_publish_false_series(tmp_path: Path):
    entry = _series("D001", {"perturbation": "shuffle"})
    entry["publish"] = False
    proj = _project(tmp_path, "Unpublished", {"D001": entry})
    _install(proj, "D001", IDENTITY_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "PASS", rec
    assert "not applicable" in rec["detail"]


def test_P40b_publish_absent_counts_as_published(tmp_path: Path):
    entry = _series("D001", {"perturbation": "shuffle"})
    entry.pop("publish")
    proj = _project(tmp_path, "PublishAbsent", {"D001": entry})
    _install(proj, "D001", IDENTITY_V03)
    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec


def test_P40b_not_applicable_without_validators(tmp_path: Path):
    proj = _project(tmp_path, "NoValidators", {"D001": _series("D001")})
    (proj / "data" / "D001.csv").write_text(DATA_CSV, encoding="utf-8")
    rec = _run_one("P40b", proj)
    assert _status(rec) == "PASS", rec
    assert "not applicable" in rec["detail"]


def test_P40b_censuses_a_module_wide_validator_dialect(tmp_path: Path):
    """Leontief-style dialect: no per-series V03, one project-wide validator."""
    proj = _project(tmp_path, "ModuleWide", {"D001": _series("D001")})
    (proj / "scripts").mkdir(parents=True, exist_ok=True)
    (proj / "scripts" / "V01_validate.py").write_text(IDENTITY_V03,
                                                      encoding="utf-8")
    (proj / "data" / "D001.csv").write_text(DATA_CSV, encoding="utf-8")
    rec = _run_one("P40b", proj)
    assert _status(rec) == "WARN", rec
    joined = " | ".join(rec["items"])
    assert "V01_validate.py" in joined
    assert "no expected-red case declared" in joined


def test_P40b_module_wide_validator_can_be_proved_vacuous(tmp_path: Path):
    """A top-level registry expected_red drives the module-wide dialect too."""
    proj = tmp_path / "ModuleWideRed"
    (proj / "scripts").mkdir(parents=True, exist_ok=True)
    (proj / "data").mkdir(parents=True, exist_ok=True)
    (proj / "series_registry.json").write_text(json.dumps({
        "project": "ModuleWideRed",
        "validation": {"expected_red": {"perturbation": "shuffle",
                                        "target": "data/D001.csv"}},
        "series": {"D001": _series("D001")},
    }, indent=2), encoding="utf-8")
    (proj / "scripts" / "V01_validate.py").write_text(IDENTITY_V03,
                                                      encoding="utf-8")
    (proj / "data" / "D001.csv").write_text(DATA_CSV, encoding="utf-8")
    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec
    assert "vacuous validator" in " | ".join(rec["items"])


def test_P40b_never_crashes_on_a_broken_registry_entry(tmp_path: Path):
    proj = _project(tmp_path, "Broken",
                    {"D001": _series("D001", {"perturbation": "shuffle"}),
                     "D009": "not-an-object"})
    _install(proj, "D001", IDENTITY_V03)
    rec = _run_one("P40b", proj)          # must not raise
    assert _status(rec) in ("FAIL", "WARN", "PASS")


# ============================ non-destructiveness ==========================
def test_P40b_leaves_the_project_byte_identical(tmp_path: Path):
    proj = _project(tmp_path, "Untouched", {
        "D001": _series("D001", {"perturbation": "shuffle"}),
        "D002": _series("D002", {"perturbation": "negate"}),
        "D004": _series("D004", {"perturbation": "scale", "factor": 2}),
    })
    data1 = _install(proj, "D001", IDENTITY_V03)
    data2 = _install(proj, "D002", ANCHOR_V03)
    _install(proj, "D004", HARDCODED_V03)
    before = _tree(proj)
    before_csv = _sha(data1), _sha(data2)

    rec = _run_one("P40b", proj)
    assert _status(rec) == "FAIL", rec        # D001 is vacuous

    after = _tree(proj)
    assert after == before, {
        "changed": [k for k in after if before.get(k) != after[k]],
        "added": [k for k in after if k not in before],
        "removed": [k for k in before if k not in after],
    }
    assert (_sha(data1), _sha(data2)) == before_csv
    assert not (proj / "_scratch_p40b").exists()
    assert not list(proj.rglob("_scratch_p40b"))
