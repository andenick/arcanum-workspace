#!/usr/bin/env python3
"""anu-doctor v2.13 new checks P52-P58 (Anu Framework v12.4, item workstream 2).

Plan: <project>/Technical/docs/<plan-file>.md
§3 workstream 2; standing rule 7 — each check is proven by expected-red on a synthetic
fixture (fires on the planted defect, passes on the repaired fixture), with the
console AND the `--json` output asserted.

  P52 purge-ledger id reuse                     FAIL
  P53 V03 PASS without its arm/anchor; unbounded waivers   FAIL
  P54 conflicting duplicate (series, arm, year) keys       FAIL
  P55 bundled-copy parity                        WARN
  P56 DIVERGENCE_REGISTER schema + unregistered deviation prose   WARN
  P57 tolerance ceiling / code tolerances looser than the registry   WARN
  P58 gate report of record vs its live JSON     WARN

Fixtures: fixtures/v12_4/fixtures_v12_4.py (synthetic), built in tmp_path.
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
IMPL = Path(os.environ.get("ANU_DOCTOR_IMPL_OVERRIDE") or SKILL_DIR / "check_project.py")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FX = _load(HERE / "fixtures" / "v12_4" / "fixtures_v12_4.py", "fixtures_v12_4_new")

NEW = {"P52": "FAIL", "P53": "FAIL", "P54": "FAIL", "P55": "WARN",
       "P56": "WARN", "P57": "WARN", "P58": "WARN"}


def run_cli(proj: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-B", str(IMPL), "--project", str(proj), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=300)


def both(proj: Path, check: str) -> tuple[str, dict]:
    """(console transcript, the check's --json row) for one check."""
    out = run_cli(proj, "--check", check)
    doc = json.loads(run_cli(proj, "--check", check, "--json").stdout)
    rows = [r for r in doc["checks"] if r["check"] == check]
    assert len(rows) == 1, doc
    return out.stdout + out.stderr, rows[0]


def line(text: str, check: str) -> str:
    for ln in text.splitlines():
        if ln.startswith(f"  {check} "):
            return ln
    raise AssertionError(f"no console line for {check}:\n{text}")


def red_green(tmp_path: Path, check: str, red, green):
    rc, rr = both(red(tmp_path / "red"), check)
    gc, gr = both(green(tmp_path / "green"), check)
    sev = NEW[check]
    assert f"[{sev}]" in line(rc, check), rc
    assert rr["status"] == sev and rr["severity"] == sev and rr["items"], rr
    assert "[PASS]" in line(gc, check), gc
    assert gr["status"] == "PASS" and gr["items"] == [], gr
    return rr["items"]


# ------------------------------------------------------------ registration
def test_new_ids_registered_with_their_severities():
    M = _load(IMPL, "adcp_v12_4_new_reg")
    for cid in NEW:
        assert cid in M.CHECKS, cid
    # the numbering continues P51 with no gap; workstream 7 added P59 (research
    # quote contract, tested in test_af7_change_requests.py) and nothing past it
    ids = [k for k in M.CHECKS if k[1:].isdigit()]
    assert max(int(k[1:]) for k in ids) == 59
    skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for cid, sev in NEW.items():
        assert f"| {cid} |" in skill, cid


# --------------------------------------------------------------------- P52
def test_P52_purged_id_reuse(tmp_path):
    items = red_green(tmp_path, "P52", FX.af2_p52_red, FX.af2_p52_green)
    assert any(i.startswith("S900:") and "live registry id" in i for i in items), items
    assert any("L01_S900.py is a live replicator artifact" in i for i in items), items
    assert not any(i.startswith("S001") for i in items), "module-scoped id leaked"


# --------------------------------------------------------------------- P53
def test_P53_pass_without_arm_or_anchor_and_unbounded_waivers(tmp_path):
    items = red_green(tmp_path, "P53", FX.af2_p53_red, FX.af2_p53_green)
    assert any(i.startswith("S001: VALIDATION_REPORT verdict PASS with n_missing=1")
               for i in items), items
    assert any(i.startswith("S002: PASS but anchor block") and "S002-G" in i
               for i in items), items
    assert any(i.startswith("S003: unbounded waiver") for i in items), items
    assert any(i.startswith("S004: unbounded waiver") and "registry" in i
               for i in items), items
    assert any(i.startswith("S005: PASS but anchored arm S005-B") for i in items), items


# --------------------------------------------------------------------- P54
def test_P54_conflicting_duplicate_keys(tmp_path):
    items = red_green(tmp_path, "P54", FX.af2_p54_red, FX.af2_p54_green)
    assert len(items) == 1 and items[0].startswith("chopped/S001.csv: 1 conflicting")
    assert "S001-A" in items[0] and "1990" in items[0]
    # the panel (country key) and the monthly wide file are not duplicates
    assert not any("S002" in i or "S003" in i for i in items)


# --------------------------------------------------------------------- P55
def test_P55_bundled_copy_parity(tmp_path):
    items = red_green(tmp_path, "P55", FX.af2_p55_red, FX.af2_p55_green)
    reg = [i for i in items if "series_registry.json !=" in i]
    assert reg and "1 entry differ (e.g. S002)" in reg[0] and "S003" in reg[0], items
    assert any("VALIDATION_REPORT.json: bundled copy has no live" in i for i in items)


# --------------------------------------------------------------------- P56
def test_P56_register_schema_and_unregistered_prose(tmp_path):
    items = red_green(tmp_path, "P56", FX.af2_p56_red, FX.af2_p56_green)
    text = "\n".join(items)
    assert "id DIV-X001 is used by 2 entries" in text
    assert "entry #2 has no id" in text
    assert "DIV-X003 status 'RESOLVED__BY_A_LONG_STORY' is not in the enum" in text
    assert "DIV-X004 has no status" in text
    assert "code/P02_S001.py:1: 'registered deviation' prose cites DIV-X999" in text
    assert "code/P02_S002.py:1: 1 'registered deviation' line(s)" in text


# --------------------------------------------------------------------- P57
def test_P57_tolerance_ceiling_and_code_loosening(tmp_path):
    items = red_green(tmp_path, "P57", FX.af2_p57_red, FX.af2_p57_green)
    text = "\n".join(items)
    assert "S001: validation.tolerance_rel=0.25 exceeds the 0.1 ceiling" in text
    assert "S002: VALIDATION_REPORT applied rel_tol=0.05 but the registry declares 0.001" in text
    assert "code/V03_S003_loose.py:1: literal rel_tol=0.05 is looser than S003" in text


# --------------------------------------------------------------------- P58
def test_P58_gate_report_of_record_vs_live_json(tmp_path):
    items = red_green(tmp_path, "P58", FX.af2_p58_red, FX.af2_p58_green)
    assert len(items) == 1, items          # the family line and the fence are not claims
    assert "gates/GATE_REPORT.md:3: claims PASS 117 / FAIL 0" in items[0]
    assert "GATE_REPORT.json states PASS 116 / FAIL 1" in items[0]


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", __file__]))
