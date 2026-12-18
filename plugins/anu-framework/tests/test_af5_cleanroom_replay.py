#!/usr/bin/env python3
"""Anu v12.4 — anu-replicator/cleanroom_replay.py.

Expected-red acceptance: an UNDECLARED READ fails the replay (both the hidden try/except
read caught by the declared-closure audit and an absolute read back into the original tree
denied by the room guard). Plus: the clean fixture certifies (six controls raised, two rounds
equal in values and bytes, artifact_identity recorded), a vacuous probe is refused, an
unfrozen source is refused, and a failed attempt is retained in REPLAY_ATTEMPTS.jsonl.

Fixtures are synthetic (fixtures/v12_4/af5/replay_project), copied into tmp_path per test.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
IMPL = WS / "skills" / "anu-replicator" / "cleanroom_replay.py"
FIXTURE = HERE / "fixtures" / "v12_4" / "af5" / "replay_project"


def _load():
    spec = importlib.util.spec_from_file_location("af5_cleanroom_replay", IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CR = _load()


def _project(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    shutil.copytree(FIXTURE, proj)
    # Re-pin at copy time so a checkout's line-ending policy cannot fake an unfrozen source.
    req_path = proj / "spec" / "SOURCE_REQUESTS.json"
    req = json.loads(req_path.read_text(encoding="utf-8"))
    req["sources"][0]["sha256"] = hashlib.sha256(
        (proj / "sources" / "input.csv").read_bytes()).hexdigest()
    req_path.write_text(json.dumps(req, indent=2), encoding="utf-8")
    return proj


def test_clean_fixture_certifies(tmp_path: Path):
    proj = _project(tmp_path)
    receipt_path = tmp_path / "receipt.json"
    r = CR.replay(proj / "spec" / "REPLAY_SPEC.json", tmp_path / "work", receipt_path)
    assert r["status"] == "PASS_REPLAY", r.get("error")
    assert r["negative_controls_raised"] == 6
    assert set(r["negative_controls"]) == set(CR.CONTROL_NAMES)
    assert r["closure_audit"]["verdict"] == "PASS"
    assert r["rounds"] == 2 and r["values_equal"] and r["bytes_equal_two_runs"]
    assert "out/result.csv" in r["artifact_identity"]
    assert CR.check_receipt(r) == []
    on_disk = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert on_disk["status"] == "PASS_REPLAY"
    # The receipt names no absolute interpreter or workspace path.
    text = receipt_path.read_text(encoding="utf-8")
    assert "python.exe" not in text.lower() and str(WS).replace("\\", "/") not in text


def test_hidden_undeclared_read_fails_replay_expected_red(tmp_path: Path):
    """the reference rebuild: a try/except-hidden read of an undeclared project file FAILS the replay."""
    proj = _project(tmp_path)
    r = CR.replay(proj / "spec" / "REPLAY_SPEC_HIDDEN_READ.json", tmp_path / "work")
    assert r["status"] == "FAIL"
    assert r["closure_audit"]["verdict"] == "FAIL"
    paths = [u["path"] for u in r["closure_audit"]["undeclared"]]
    assert "spec/NOTES_UNDECLARED.txt" in paths
    assert CR.check_receipt(r)  # not certifying
    # GREEN after repair: declare the file in closure_allow -> the replay certifies.
    spec_path = proj / "spec" / "REPLAY_SPEC_HIDDEN_READ.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec["closure_allow"] = ["spec/NOTES_UNDECLARED.txt"]
    spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r2 = CR.replay(spec_path, tmp_path / "work")
    assert r2["status"] == "PASS_REPLAY", r2.get("error")


def test_absolute_read_into_original_tree_is_denied_in_the_room(tmp_path: Path):
    """the reference rebuild: an absolute read back into the original tree is an undeclared read."""
    proj = _project(tmp_path)
    target = (proj / "spec" / "NOTES_UNDECLARED.txt").resolve()
    spec_path = proj / "spec" / "REPLAY_SPEC_ABS.json"
    spec = json.loads((proj / "spec" / "REPLAY_SPEC.json").read_text(encoding="utf-8"))
    spec["code"] = ["code/build_absolute.py"]
    spec["stages"] = [{"name": "abs", "argv": ["code/build_absolute.py", "--extra", str(target)]}]
    spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = CR.replay(spec_path, tmp_path / "work")
    assert r["status"] == "FAIL"
    audit = r["closure_audit"]
    assert audit["verdict"] == "FAIL"
    assert any(u["where"] == "original_tree_absolute" for u in audit["undeclared"])


def test_vacuous_probe_is_refused(tmp_path: Path):
    proj = _project(tmp_path)
    (proj / "spec" / "PROBE_NOT_DECLARED.txt").unlink()
    r = CR.replay(proj / "spec" / "REPLAY_SPEC.json", tmp_path / "work")
    assert r["status"] == "FAIL" and "vacuous" in r["error"]


def test_unfrozen_source_is_refused_and_attempt_retained(tmp_path: Path):
    proj = _project(tmp_path)
    (proj / "sources" / "input.csv").write_text("year,value\n2001,9\n", encoding="utf-8")
    work = tmp_path / "work"
    r = CR.replay(proj / "spec" / "REPLAY_SPEC.json", work)
    assert r["status"] == "FAIL" and "unfrozen" in r["error"]
    attempts = (work / "REPLAY_ATTEMPTS.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(attempts[-1])["status"] == "FAIL"


def test_values_vs_bytes_reported_separately(tmp_path: Path):
    """Accepted output with the same values but different bytes: PASS, bytes listed."""
    proj = _project(tmp_path)
    (proj / "out" / "result.csv").write_bytes(
        b"year,value\r\n2003,6.000000\r\n2001,3.000000\r\n2002,4.500000\r\n")
    r = CR.replay(proj / "spec" / "REPLAY_SPEC.json", tmp_path / "work")
    assert r["status"] == "PASS_REPLAY", r.get("error")
    assert r["byte_different_from_accepted"] == ["out/result.csv"]
    assert r["accepted_comparison"]["out/result.csv"]["values_equal"] is True
