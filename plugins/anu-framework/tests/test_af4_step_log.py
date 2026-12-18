"""Anu v12.4: STEP_LOG single writer in anu-build/lib/cascade.py.

append_step_log allocates STEP-NNNNNN ids (a caller-supplied id becomes `step_ref`), refuses a
write whose pre-hash does not match (StepLogConflict, nothing written), refuses while another
writer holds the lock, and build.py uses the allocated ids.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True  # never leave __pycache__ inside the skill tree
SKILL = Path(__file__).resolve().parents[1] / "skills" / "anu-build"
sys.path.insert(0, str(SKILL / "lib"))
import cascade  # noqa: E402


def _lines(project: Path) -> list[dict]:
    p = project / "Technical" / "Build" / "STEP_LOG.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def _project(tmp_path: Path) -> Path:
    (tmp_path / "Technical").mkdir(parents=True)
    return tmp_path


def test_ids_are_allocated_not_caller_supplied(tmp_path: Path):
    proj = _project(tmp_path)
    a = cascade.append_step_log(proj, {"step_id": "lane-A-7", "action": "x", "outcome": "pass"})
    b = cascade.append_step_log(proj, {"step_id": "lane-A-7", "action": "y", "outcome": "pass"})
    c = cascade.append_step_log(proj, {"action": "z", "outcome": "pass"})
    assert (a, b, c) == ("STEP-000001", "STEP-000002", "STEP-000003")
    rows = _lines(proj)
    assert [r["step_id"] for r in rows] == [a, b, c]
    assert rows[0]["step_ref"] == "lane-A-7" and rows[1]["step_ref"] == "lane-A-7"
    assert "step_ref" not in rows[2]
    assert all(r["ts"] for r in rows)


def test_allocation_continues_after_legacy_rows(tmp_path: Path):
    proj = _project(tmp_path)
    log = proj / "Technical" / "Build" / "STEP_LOG.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({"step_id": "CASCADE_INIT"}) + "\n" + json.dumps({"step_id": "STEP-000041"}) + "\n"
                   + json.dumps({"step_id": "init-0001"}) + "\n", encoding="utf-8")
    assert cascade.append_step_log(proj, {"action": "x"}) == "STEP-000042"
    assert len(_lines(proj)) == 4


def test_pre_hash_mismatch_refuses_and_writes_nothing(tmp_path: Path):
    proj = _project(tmp_path)
    cascade.append_step_log(proj, {"action": "first"})
    seen = cascade.step_log_hash(proj)
    # a second writer appends after we read
    cascade.append_step_log(proj, {"action": "foreign"})
    before = (proj / "Technical" / "Build" / "STEP_LOG.jsonl").read_bytes()
    with pytest.raises(cascade.StepLogConflict):
        cascade.append_step_log(proj, {"action": "mine"}, expected_pre_hash=seen)
    assert (proj / "Technical" / "Build" / "STEP_LOG.jsonl").read_bytes() == before
    # re-read, merge, retry succeeds
    sid = cascade.append_step_log(proj, {"action": "mine"}, expected_pre_hash=cascade.step_log_hash(proj))
    assert sid == "STEP-000003"


def test_expected_hash_of_absent_log_is_empty_string(tmp_path: Path):
    proj = _project(tmp_path)
    assert cascade.step_log_hash(proj) == ""
    assert cascade.append_step_log(proj, {"action": "x"}, expected_pre_hash="") == "STEP-000001"
    with pytest.raises(cascade.StepLogConflict):
        cascade.append_step_log(proj, {"action": "y"}, expected_pre_hash="")


def test_lock_held_by_another_writer_refuses(tmp_path: Path, monkeypatch):
    proj = _project(tmp_path)
    cascade.append_step_log(proj, {"action": "x"})
    lock = proj / "Technical" / "Build" / "STEP_LOG.jsonl.lock"
    lock.write_text("held", encoding="utf-8")
    monkeypatch.setattr(cascade, "STEP_LOG_LOCK_TIMEOUT", 0.2)
    with pytest.raises(cascade.StepLogConflict):
        cascade.append_step_log(proj, {"action": "y"})
    lock.unlink()
    assert len(_lines(proj)) == 1


def test_build_py_init_and_handoff_use_allocated_ids(tmp_path: Path):
    tech = tmp_path / "Technical"
    tech.mkdir()
    (tech / "series_registry.json").write_text(json.dumps({"project": "SYN", "series": {
        "S101": {"subseries": {"S101-A": {}}, "construction": [{"op": "load", "output": "S101-A"}]}}}),
        encoding="utf-8")
    build = SKILL / "build.py"
    for cmd in (["init", "--mode", "fresh"], ["handoff"]):
        p = subprocess.run([sys.executable, "-B", str(build), "--project", str(tmp_path), *cmd],
                           capture_output=True, text=True, timeout=120)
        assert p.returncode == 0, p.stderr
    rows = _lines(tmp_path)
    allocated = [r for r in rows if str(r["step_id"]).startswith("STEP-")]
    assert [r["step_id"] for r in allocated] == ["STEP-000001", "STEP-000002"]
    assert allocated[0]["step_ref"] == "init" and allocated[1]["step_ref"].startswith("handoff-")
    narrative = (tech / "Build" / "BUILD_NARRATIVE.md").read_text(encoding="utf-8")
    assert "[STEP-000001]" in narrative and "[STEP-000002]" in narrative


def test_run_to_completion_is_refused_not_a_crash(tmp_path: Path):
    tech = tmp_path / "Technical"
    tech.mkdir()
    (tech / "series_registry.json").write_text('{"series": {}}', encoding="utf-8")
    p = subprocess.run([sys.executable, "-B", str(SKILL / "build.py"), "--project", str(tmp_path),
                        "run-to-completion"], capture_output=True, text=True, timeout=60)
    assert p.returncode == 2 and "reserved" in p.stderr and "Traceback" not in p.stderr
