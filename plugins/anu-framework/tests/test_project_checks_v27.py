#!/usr/bin/env python3
"""Self-tests for anu-doctor v2.8 robustness (Anu Framework v12.3, item F2).

Covers the four F2 deliverables plus the new framework-mode check:

  1. registry-shape gate — a dialect-B registry (``series`` is a JSON array)
     runs to completion instead of raising ``AttributeError: 'list' object has
     no attribute 'keys'``;
  2. UNSUPPORTED-LAYOUT — an unnormalizable ``series`` block exits 3 with a
     single explanatory line and no traceback;
  3. matrix write is OPT-IN — ``SERIES_CORRESPONDENCE_MATRIX.json`` is only
     written under ``--write-matrix``;
  4. certification stamp is OPT-IN — ``--stamp`` merges an
     ``anu_doctor_certification`` block into PIPELINE_STATE.json (or writes
     ANU_DOCTOR_CERTIFICATION.json when there is none);
  5. D22 — the ``tools/`` wrappers still delegate to the skill
     implementation and define no check logic of their own.

Every fixture is synthetic and lives in pytest's tmp_path — no real project is
read or written by this module.

Run:  python -m pytest -q     (cwd: anu)
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

WS = Path(__file__).resolve().parents[1]
SKILL_DIR = WS / "skills" / "anu-doctor"
SKILL_IMPL = SKILL_DIR / "check_project.py"
FRAMEWORK_IMPL = SKILL_DIR / "check_framework.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load(SKILL_IMPL, "adcp_v27")
F = _load(FRAMEWORK_IMPL, "adcf_v27")

ALL_CHECKS = list(M.CHECKS.keys())


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")


def _entry(sid: str) -> dict:
    return {
        "series_id": sid,
        "name": f"series {sid}",
        "chapter": 1,
        "status": "loaded",
        "units": "ratio",
        "content_type": "time_series",
        "year_range": [1900, 2000],
        "subseries": {},
    }


def _list_registry(proj: Path, n: int = 3) -> None:
    """Dialect B: `series` is a JSON array of entries carrying their own ids."""
    _write(proj / "series_registry.json",
           {"series": [_entry(f"D00{i}") for i in range(1, n + 1)]})


def _dict_registry(proj: Path, n: int = 2) -> None:
    """Dialect A: the canonical `series`-is-an-object shape."""
    _write(proj / "series_registry.json",
           {"series": {f"D00{i}": _entry(f"D00{i}") for i in range(1, n + 1)}})


# ---------------------------------------------------------------- 1. list form
def test_list_form_registry_runs_to_completion(tmp_path, capsys):
    """A list-shaped registry completes and returns 0/1 — it must never raise."""
    _list_registry(tmp_path)
    rc = M.run(tmp_path, ALL_CHECKS, strict=False)
    assert rc in (0, 1), f"unexpected exit code {rc}"
    out = capsys.readouterr().out
    assert "Summary:" in out, "no Summary line printed for a list-shaped registry"
    assert "series layout: array" in out


def test_normalize_registry_list_layout_annotations():
    reg = M.normalize_registry({"series": [_entry("D001"), _entry("D002")]})
    assert reg["_series_layout"] == "list"
    assert sorted(reg["series"].keys()) == ["D001", "D002"]
    assert isinstance(reg["_series_list"], list) and len(reg["_series_list"]) == 2
    assert reg["series"]["D001"]["name"] == "series D001"


def test_normalize_registry_dict_layout_is_untouched():
    src = {"series": {"D001": _entry("D001")}}
    reg = M.normalize_registry(src)
    assert reg["_series_layout"] == "dict"
    assert "_series_list" not in reg
    assert list(reg["series"]) == ["D001"]


def test_normalize_registry_id_key_fallbacks():
    """series_id / id / sid / name are all accepted, in that order."""
    for key in ("series_id", "id", "sid", "name"):
        reg = M.normalize_registry({"series": [{key: "D009", "status": "loaded"}]})
        assert list(reg["series"]) == ["D009"], key


def test_normalize_registry_coerces_nested_non_dict_blocks():
    """A list/scalar `validation` block is coerced, not crashed on."""
    reg = M.normalize_registry({"series": [{
        "series_id": "D001",
        "validation": ["not", "an", "object"],
        "subseries": [{"subseries_id": "D001-A", "name": "a"}],
    }]})
    e = reg["series"]["D001"]
    assert e["validation"] == {}
    assert e["_validation_raw"] == ["not", "an", "object"]
    assert list(e["subseries"]) == ["D001-A"]
    assert any("validation" in n for n in reg["_shape_notes"])


# ------------------------------------------------------- 2. UNSUPPORTED-LAYOUT
def test_garbage_series_block_exits_3(tmp_path, capsys):
    _write(tmp_path / "series_registry.json", {"series": 42})
    rc = M.run(tmp_path, ALL_CHECKS, strict=False)
    assert rc == 3
    out = capsys.readouterr().out
    assert out.startswith("UNSUPPORTED-LAYOUT:"), out
    assert "int" in out


def test_missing_series_block_exits_3(tmp_path):
    _write(tmp_path / "series_registry.json", {"project": "x"})
    assert M.run(tmp_path, ALL_CHECKS, strict=False) == 3


def test_unkeyable_list_entry_exits_3(tmp_path):
    _write(tmp_path / "series_registry.json",
           {"series": [{"units": "ratio", "status": "loaded"}]})
    assert M.run(tmp_path, ALL_CHECKS, strict=False) == 3


def test_normalize_registry_raises_typed_exception():
    with pytest.raises(M.UnsupportedRegistryLayout):
        M.normalize_registry({"series": 42})


# ------------------------------------------------------------ 3. matrix opt-in
MATRIX = "SERIES_CORRESPONDENCE_MATRIX.json"


def test_matrix_not_written_without_flag(tmp_path):
    _dict_registry(tmp_path)
    M.run(tmp_path, ALL_CHECKS, strict=False)
    assert not (tmp_path / MATRIX).exists(), \
        "the doctor wrote SERIES_CORRESPONDENCE_MATRIX.json without --write-matrix"


def test_matrix_written_with_flag(tmp_path):
    _dict_registry(tmp_path)
    M.run(tmp_path, ALL_CHECKS, strict=False, write_matrix=True)
    out = tmp_path / MATRIX
    assert out.exists()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert set(payload) == {"series", "summary_completeness"}
    assert set(payload["series"]) == {"D001", "D002"}


def test_matrix_flag_does_not_leak_into_the_next_run(tmp_path):
    """WRITE_MATRIX is per-run state, not sticky module state."""
    a, b = tmp_path / "a", tmp_path / "b"
    _dict_registry(a)
    _dict_registry(b)
    M.run(a, ALL_CHECKS, strict=False, write_matrix=True)
    M.run(b, ALL_CHECKS, strict=False)
    assert (a / MATRIX).exists()
    assert not (b / MATRIX).exists()


# ------------------------------------------------------------- 4. stamp opt-in
CERT_KEY = "anu_doctor_certification"
CERT_FILE = "ANU_DOCTOR_CERTIFICATION.json"


def test_no_stamp_written_without_flag(tmp_path):
    _dict_registry(tmp_path)
    _write(tmp_path / "PIPELINE_STATE.json", {"schema_version": "v12.0", "stages": {}})
    before = (tmp_path / "PIPELINE_STATE.json").read_bytes()
    M.run(tmp_path, ALL_CHECKS, strict=False)
    assert (tmp_path / "PIPELINE_STATE.json").read_bytes() == before
    assert not (tmp_path / CERT_FILE).exists()


def test_stamp_merges_into_pipeline_state(tmp_path):
    _dict_registry(tmp_path)
    _write(tmp_path / "PIPELINE_STATE.json",
           {"schema_version": "v12.0", "stages": {"stage_0": {"status": "complete"}}})
    M.run(tmp_path, ALL_CHECKS, strict=False, stamp=True)
    assert not (tmp_path / CERT_FILE).exists()
    ps = json.loads((tmp_path / "PIPELINE_STATE.json").read_text(encoding="utf-8"))
    # pre-existing keys preserved
    assert ps["schema_version"] == "v12.0"
    assert ps["stages"]["stage_0"]["status"] == "complete"
    block = ps[CERT_KEY]
    assert set(block) == {"doctor_version", "checks", "failures", "warnings", "at"}
    assert block["doctor_version"] == M.DOCTOR_VERSION
    assert block["checks"] == ALL_CHECKS
    assert isinstance(block["failures"], int) and isinstance(block["warnings"], int)
    assert block["at"].endswith("Z") and block["at"][4] == "-"


def test_stamp_falls_back_to_standalone_file(tmp_path):
    _dict_registry(tmp_path)
    assert not (tmp_path / "PIPELINE_STATE.json").exists()
    M.run(tmp_path, ALL_CHECKS, strict=False, stamp=True)
    payload = json.loads((tmp_path / CERT_FILE).read_text(encoding="utf-8"))
    block = payload[CERT_KEY]
    assert block["doctor_version"] == M.DOCTOR_VERSION
    assert block["checks"] == ALL_CHECKS


def test_stamp_records_the_subset_of_checks_actually_run(tmp_path):
    _dict_registry(tmp_path)
    M.run(tmp_path, ["P01", "P21"], strict=False, stamp=True)
    block = json.loads((tmp_path / CERT_FILE).read_text(encoding="utf-8"))[CERT_KEY]
    assert block["checks"] == ["P01", "P21"]


# ------------------------------------------------------------------- 5. D22
def _d22_results():
    return [r for r in F.run_checks().results if r["check"] == "D22"]


def test_D22_registered_and_passing_on_the_real_wrappers():
    results = _d22_results()
    # v12.4: anu_build.py joined the two anu-doctor wrappers.
    assert len(results) == 3, f"expected one D22 result per wrapper, got {results}"
    assert all(r["severity"] == "FAIL" for r in results)
    failing = [r for r in results if not r["ok"]]
    assert not failing, f"D22 failing on the real wrappers: {failing}"
    assert {"check_project.py", "check_framework.py", "anu_build.py"} == {
        r["detail"].split(":")[0].replace("tools/", "") for r in results}


def test_D22_wrappers_delegate_and_define_no_checks():
    """The invariant D22 encodes, asserted directly against the wrapper files."""
    import re
    for wname in ("check_project.py", "check_framework.py"):
        w = WS / "tools" / wname
        text = w.read_text(encoding="utf-8")
        assert re.search(r"^SKILL_IMPL\s*=", text, re.MULTILINE), wname
        assert not re.findall(r"^def\s+check_", text, re.MULTILINE), wname
        assert (SKILL_DIR / wname).exists(), wname
    text = (WS / "tools" / "anu_build.py").read_text(encoding="utf-8")
    assert re.search(r"^SKILL_IMPL\s*=", text, re.MULTILINE)
    assert (SKILL_DIR.parent / "anu-build" / "build.py").exists()


# ------------------------------------------------- residual crash safety net
def test_run_check_converts_an_unexpected_crash_into_a_warn_skip():
    res = M.Result()
    boom_key = "P01"
    original = M.CHECKS[boom_key]

    def boom(project, reg, r):
        raise TypeError("simulated unsupported shape")

    M.CHECKS[boom_key] = boom
    try:
        M.run_check(boom_key, Path("."), {"series": {}}, res)
    finally:
        M.CHECKS[boom_key] = original
    r = res.checks[boom_key]
    assert not r["ok"] and r["severity"] == "WARN"
    assert "TypeError" in r["detail"] and "check skipped" in r["detail"]
