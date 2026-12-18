#!/usr/bin/env python3
"""anu-doctor v2.13 scope repairs (Anu Framework v12.4, item workstream 1).

Plan: <project>/Technical/docs/<plan-file>.md
§3 workstream 1; standing rule 7 — every changed check is proven by expected-red on a
synthetic fixture (fires on the planted defect, passes on the repaired fixture)
and both the console output and the `--json` output are asserted.

  1. P09b per-arm magnitude (reference_values_by_subseries, subseries
     source_table_max, entry fallback; mixed-unit per unit group; scope WARN)
  2. P22 v12.4 subseries-id grammar (<sid>(-[A-Za-z0-9][A-Za-z0-9_]*)+) and
     the `role_class` enum; the -B beside -EXT false positive is retired
  3. P29 / P29b bidirectional coverage (finite years; per-arm periods)
  4. --json / --full output; framework mode read-only (--write-estate)
  5. P43 per-series (scoped V03) validation evidence
  6. P50 / P51 --export-root

Every fixture is synthetic (fixtures/v12_4/fixtures_v12_4.py) and is built in
pytest's tmp_path; no real project is read or written.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
SKILL_DIR = WS / "skills" / "anu-doctor"
# ANU_DOCTOR_IMPL_OVERRIDE / ANU_DOCTOR_FW_OVERRIDE point the suite at another
# doctor copy (e.g. the pre-change snapshot) to record which tests the old
# doctor fails — the "did not fire before" half of the expected-red evidence.
IMPL = Path(os.environ.get("ANU_DOCTOR_IMPL_OVERRIDE") or SKILL_DIR / "check_project.py")
FW_IMPL = Path(os.environ.get("ANU_DOCTOR_FW_OVERRIDE") or SKILL_DIR / "check_framework.py")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FX = _load(HERE / "fixtures" / "v12_4" / "fixtures_v12_4.py", "fixtures_v12_4")


# ------------------------------------------------------------------ helpers
def run_cli(proj: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-B", str(IMPL), "--project", str(proj), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=300)


def console(proj: Path, check: str, *extra: str) -> str:
    p = run_cli(proj, "--check", check, *extra)
    return p.stdout + p.stderr


def as_json(proj: Path, check: str, *extra: str) -> dict:
    p = run_cli(proj, "--check", check, "--json", *extra)
    doc = json.loads(p.stdout)
    doc["_rc"] = p.returncode
    return doc


def jrow(doc: dict, check: str) -> dict:
    rows = [r for r in doc["checks"] if r["check"] == check]
    assert len(rows) == 1, doc
    return rows[0]


def status_line(text: str, check: str) -> str:
    for ln in text.splitlines():
        if ln.startswith(f"  {check} ") or ln.startswith(f"  {check}  "):
            return ln
    raise AssertionError(f"no console line for {check}:\n{text}")


# =================================================================== 1. P09b
def test_P09b_per_arm_fires_on_planted_arm_defect(tmp_path):
    proj = FX.p09b_red(tmp_path / "red")
    out = console(proj, "P09b")
    assert "[FAIL]" in status_line(out, "P09b"), out
    assert "S001[S001-B]: arm max 49000" in out, out
    assert "S002[S002-A]: arm max 8900" in out, out           # mixed-unit, per group
    doc = as_json(proj, "P09b")
    r = jrow(doc, "P09b")
    assert r["status"] == "FAIL" and doc["_rc"] == 1
    assert any("S001[S001-B]" in i and "reference_values_by_subseries" in i
               for i in r["items"]), r
    assert any("S002[S002-A]" in i for i in r["items"]), r
    # the arm whose values are inside its own reference is not flagged
    assert not any("S001[S001-A]" in i or "S002[S002-B]" in i for i in r["items"]), r


def test_P09b_per_arm_passes_on_repaired_fixture(tmp_path):
    proj = FX.p09b_green(tmp_path / "green")
    out = console(proj, "P09b")
    assert "[PASS]" in status_line(out, "P09b"), out
    r = jrow(as_json(proj, "P09b"), "P09b")
    assert r["status"] == "PASS" and r["items"] == []


def test_P09b_entry_reference_that_does_not_name_the_arm_is_a_scope_warn(tmp_path):
    proj = FX.p09b_scope(tmp_path / "scope")
    out = console(proj, "P09b")
    assert "[WARN]" in status_line(out, "P09b"), out
    r = jrow(as_json(proj, "P09b"), "P09b")
    assert r["status"] == "WARN"
    assert len(r["items"]) == 1 and "S003[S003-EXT]" in r["items"][0]
    assert "does not name this arm" in r["items"][0]


def test_P09b_outlier_over_a_sample_reference_cell_is_a_warn_not_a_fail(tmp_path):
    proj = FX.p09b_outlier(tmp_path / "outlier")
    out = console(proj, "P09b")
    assert "[WARN]" in status_line(out, "P09b"), out
    r = jrow(as_json(proj, "P09b"), "P09b")
    assert r["status"] == "WARN" and len(r["items"]) == 1
    assert "S004[S004-x]" in r["items"][0] and "median" in r["items"][0]
    assert "register a source_table_max" in r["items"][0]
    # registering the declared maximum resolves it
    obj = json.loads((proj / "series_registry.json").read_text(encoding="utf-8"))
    obj["series"]["S004"]["subseries"]["S004-x"]["source_table_max"] = 12.8
    (proj / "series_registry.json").write_text(json.dumps(obj), encoding="utf-8")
    assert jrow(as_json(proj, "P09b"), "P09b")["status"] == "PASS"


# ==================================================================== 2. P22
def test_P22_fires_on_ids_outside_the_v12_4_grammar_and_bad_role_class(tmp_path):
    proj = FX.p22_red(tmp_path / "red", n=2)
    out = console(proj, "P22")
    assert "[WARN]" in status_line(out, "P22"), out
    assert "S100-A/r_S100: outside the v12.4 subseries-id grammar" in out       # (b)
    assert "role_class='book_period_primary' is not in the v12.4 enum" in out  # (c)
    assert "-B and -EXT subseries coexist" not in out                          # (d)
    r = jrow(as_json(proj, "P22"), "P22")
    assert r["status"] == "WARN" and len(r["items"]) == 3, r
    assert sum("outside the v12.4 subseries-id grammar" in i for i in r["items"]) == 2
    assert sum("role_class=" in i for i in r["items"]) == 1


def test_P22_passes_on_repaired_fixture(tmp_path):
    proj = FX.p22_green(tmp_path / "green", n=2)
    out = console(proj, "P22")
    assert "[PASS]" in status_line(out, "P22"), out
    r = jrow(as_json(proj, "P22"), "P22")
    assert r["status"] == "PASS" and r["items"] == []


def test_P22_grammar_forms_and_role_classes_are_accepted_without_warn(tmp_path):
    proj = FX.p22_roles(tmp_path / "roles")                                     # (a)+(d)
    out = console(proj, "P22")
    assert "[PASS]" in status_line(out, "P22"), out
    r = jrow(as_json(proj, "P22"), "P22")
    assert r["status"] == "PASS", r


def test_P22_role_class_enum_is_exact(tmp_path):
    M = _load(IMPL, "adcp_v12_4_p22")
    assert tuple(M.ROLE_CLASS_ENUM_V124) == (
        "book", "book_printed", "current", "extension", "extension_proxy",
        "combined", "recon", "legacy", "variant", "modelled", "derived",
        "component", "overlay", "theoretical")
    proj = FX.p22_green(tmp_path / "rc", n=1)
    obj = json.loads((proj / "series_registry.json").read_text(encoding="utf-8"))
    obj["series"]["S100"]["subseries"]["S100-EXT"]["role_class"] = "Extension"
    (proj / "series_registry.json").write_text(json.dumps(obj), encoding="utf-8")
    r = jrow(as_json(proj, "P22"), "P22")
    assert r["status"] == "WARN" and "role_class='Extension'" in r["items"][0]


# ============================================================= 3. P29 / P29b
def test_P29b_fires_both_directions(tmp_path):
    proj = FX.p29b_red(tmp_path / "red", n_tail=2)
    out = console(proj, "P29b")
    assert "[FAIL]" in status_line(out, "P29b"), out
    r = jrow(as_json(proj, "P29b"), "P29b")
    items = r["items"]
    assert r["status"] == "FAIL"
    # shipped finite years outside the declared arm period (the undeclared tail)
    assert any("arm S001-A ships finite years 2012–2024" in i for i in items), items
    # declared years without data
    assert any(i.startswith("S002: declared 1980–2000") for i in items), items
    # series-level undeclared shipped years
    assert any(i.startswith("S010: ships finite years 2001–2005") for i in items), items
    # blank trailing rows are not data
    assert not any(i.startswith("S003") for i in items), items


def test_P29b_passes_on_repaired_fixture(tmp_path):
    proj = FX.p29b_green(tmp_path / "green", n_tail=2)
    out = console(proj, "P29b")
    assert "[PASS]" in status_line(out, "P29b"), out
    r = jrow(as_json(proj, "P29b"), "P29b")
    assert r["status"] == "PASS" and r["items"] == []


def test_P29b_cross_section_label_year_is_not_declared_without_data(tmp_path):
    ok = FX.p29b_cross(tmp_path / "green", label_year=2011)
    out = console(ok, "P29b")
    assert "[PASS]" in status_line(out, "P29b"), out
    assert jrow(as_json(ok, "P29b"), "P29b")["status"] == "PASS"
    bad = FX.p29b_cross(tmp_path / "red", label_year=2015)
    r = jrow(as_json(bad, "P29b"), "P29b")
    assert r["status"] == "FAIL"
    assert any("S050: ships finite years 2015 outside every declared window" in i
               for i in r["items"]), r["items"]


def test_P29_uses_finite_years_both_directions(tmp_path):
    red = FX.p29b_red(tmp_path / "red", n_tail=1)
    r = jrow(as_json(red, "P29"), "P29")
    assert r["status"] == "WARN"
    assert any(i.startswith("S002: registry year_range=[1980,2000]") for i in r["items"])
    assert any(i.startswith("S010: registry year_range=[1990,2000] vs chopped=[1990,2005]")
               for i in r["items"])
    # a row with a year and only blank cells is not a shipped year (S003)
    assert not any(i.startswith("S003") for i in r["items"]), r["items"]
    green = FX.p29b_green(tmp_path / "green", n_tail=1)
    out = console(green, "P29")
    assert "[PASS]" in status_line(out, "P29"), out


# ====================================================== 4. --json / --full
def test_help_lists_json_full_export_root():
    # -X utf8 + explicit decoding: the help text carries em-dashes, and a parent running in
    # UTF-8 mode must not decode a cp1252 child (Also: failed only under `python -X utf8 -m pytest`).
    p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(IMPL), "--help"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert p.returncode == 0
    for flag in ("--json", "--full", "--export-root"):
        assert flag in p.stdout, flag


def test_console_truncates_by_default_and_full_prints_every_item(tmp_path):
    proj = FX.p22_red(tmp_path / "many", n=12)
    default = console(proj, "P22")
    shown = [ln for ln in default.splitlines() if ln.startswith("          - ")]
    assert len(shown) == 5, default
    assert "...(5 more; --full or --json prints every item)" in default
    full = console(proj, "P22", "--full")
    shown_full = [ln for ln in full.splitlines() if ln.startswith("          - ")]
    assert len(shown_full) == 13, full          # 12 grammar + 1 role_class, uncapped
    assert "more;" not in full


def test_json_is_complete_machine_readable_and_writes_nothing(tmp_path):
    proj = FX.p22_red(tmp_path / "many", n=12)
    before = sorted(str(p) for p in proj.rglob("*"))
    doc = as_json(proj, "P22,P01")
    after = sorted(str(p) for p in proj.rglob("*"))
    assert before == after, "--json must not write into the project"
    assert doc["tool"] == "anu-doctor" and doc["mode"] == "project"
    assert doc["registry_series"] == 12
    assert [r["check"] for r in doc["checks"]] == ["P22", "P01"]
    assert len(jrow(doc, "P22")["items"]) == 13                 # untruncated
    assert doc["summary"]["failures"] == 1 and doc["summary"]["warnings"] == 1
    assert doc["_rc"] == doc["exit_code"] == 1


def test_json_error_paths_are_json(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    p = run_cli(empty, "--json")
    assert p.returncode == 2
    assert "not found" in json.loads(p.stdout)["error"]


def test_framework_mode_is_read_only_by_default(tmp_path, monkeypatch):
    F = _load(FW_IMPL, "adcf_v12_4")
    assert F.WRITE_ESTATE is False
    calls = []
    monkeypatch.setattr(F, "write_d20_report", lambda rows: calls.append(rows) or [])
    monkeypatch.setattr(F, "discover_packages", lambda: [])
    F.check_d20(F.Report(), strict=False)
    assert calls == [], "framework mode wrote D20_ESTATE_REPORT.csv without --write-estate"
    monkeypatch.setattr(F, "WRITE_ESTATE", True)
    F.check_d20(F.Report(), strict=False)
    assert len(calls) == 1


def test_framework_cli_no_flags_writes_no_file():
    targets = [SKILL_DIR / "D20_ESTATE_REPORT.csv", SKILL_DIR / "FRAMEWORK_AUDIT.json"]
    before = {t: (t.stat().st_mtime_ns if t.exists() else None) for t in targets}
    p = subprocess.run([sys.executable, "-B", str(FW_IMPL)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=300,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    after = {t: (t.stat().st_mtime_ns if t.exists() else None) for t in targets}
    assert before == after, (before, after)
    assert "read-only: D20_ESTATE_REPORT.csv not written" in p.stdout
    h = subprocess.run([sys.executable, "-B", str(FW_IMPL), "--help"],
                       capture_output=True, text=True, timeout=120)
    assert "--write-estate" in h.stdout and "--no-write" in h.stdout


# ==================================================================== 5. P43
def test_P43_fires_without_passing_scoped_evidence(tmp_path):
    proj = FX.p43_red(tmp_path / "red")
    out = console(proj, "P43")
    assert "[FAIL]" in status_line(out, "P43"), out
    r = jrow(as_json(proj, "P43"), "P43")
    assert r["status"] == "FAIL" and r["items"] == ["S001.csv"]


def test_P43_accepts_fresh_per_series_validation_evidence(tmp_path):
    proj = FX.p43_green(tmp_path / "green")
    out = console(proj, "P43")
    assert "[PASS]" in status_line(out, "P43"), out
    assert "covered by fresh per-series validation evidence" in out
    r = jrow(as_json(proj, "P43"), "P43")
    assert r["status"] == "PASS"


# ============================================================ 6. P50 / P51
def test_P51_default_scores_newest_export_and_prints_it(tmp_path):
    proj = FX.p5x_exports(tmp_path / "proj")
    out = console(proj, "P51,P50")
    assert "[FAIL]" in status_line(out, "P51"), out
    assert "scored export Outputs/fx_Web_v2.0.0-staging" in out
    r = jrow(as_json(proj, "P51,P50"), "P51")
    assert r["status"] == "FAIL" and "fx_Web_v2.0.0-staging" in r["detail"]
    assert any("S002" in i for i in r["items"]), r


def test_P51_export_root_selects_the_scored_export(tmp_path):
    proj = FX.p5x_exports(tmp_path / "proj")
    out = console(proj, "P51,P50", "--export-root", "Outputs/fx_Web_v1.0.0")
    assert "[PASS]" in status_line(out, "P51"), out
    assert "[PASS]" in status_line(out, "P50"), out
    assert "export root: Outputs/fx_Web_v1.0.0" in out.replace("\\", "/")
    assert "selected by --export-root" in out
    doc = as_json(proj, "P51,P50", "--export-root", "Outputs/fx_Web_v1.0.0")
    assert doc["export_root"].replace("\\", "/") == "Outputs/fx_Web_v1.0.0"
    for c in ("P51", "P50"):
        r = jrow(doc, c)
        assert r["status"] == "PASS", r
        assert "fx_Web_v1.0.0" in r["detail"] and "selected by --export-root" in r["detail"]


def test_P51_export_root_that_does_not_exist_warns(tmp_path):
    proj = FX.p5x_exports(tmp_path / "proj")
    r = jrow(as_json(proj, "P51", "--export-root", "Outputs/nope"), "P51")
    assert r["status"] == "WARN" and "is not a directory" in r["detail"]


def test_module_switches_are_restored_after_run(tmp_path):
    M = _load(IMPL, "adcp_v12_4_restore")
    proj = FX.p5x_exports(tmp_path / "proj")
    M.run(proj, ["P51"], strict=False, full=True, export_root="Outputs/fx_Web_v1.0.0")
    assert M.EXPORT_ROOT is None and M._ITEM_LIMIT == 10 and M.CONSOLE_ITEM_LIMIT == 5


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", __file__]))
