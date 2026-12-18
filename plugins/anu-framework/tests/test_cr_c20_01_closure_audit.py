#!/usr/bin/env python3
"""closure-audit rule (anu-replicator 4.3 patch 4.3.1) — declared-closure audit classification.

Found by the reference rebuild's <family-A> C20 clean-room run
(<project>/Technical/COMPARATIVE/SERIES_REBUILD/<family-A>/verification/final/
REPRODUCTION_REPORT.md; receipt REPLAY_RECEIPT_UNMODIFIED_TOOL.json in
<project>/Technical/_snapshots/<family-A>_cleanroom_20260923_085404_9f9975/): the
unmodified audit reported 24 "undeclared" reads that were not inputs —
  (a) 18 files an earlier stage wrote through `<target>.tmp` + os.replace (the P47 safe-writer
      pattern): the audit tracked produced files by open-mode path only, so the real target
      was never "produced";
  (b) 6 `__pycache__/*.pyc` import-cache lookups that never exist.

Acceptance:
  1. a stage writing via temp + os.replace, read by a later stage -> not undeclared
     (both when the target is new and when an identical copy already sat in the mirror);
  2. a __pycache__ probe (and a never-existing path probe) -> ignored, listed separately;
  3. EXPECTED-the reference rebuild: a genuinely undeclared pre-existing input read by a stage is still flagged
     (FAIL) — including when that same stage then rewrites it via temp + os.replace;
  4. check_receipt() still validates a real receipt, and still rejects a non-PASS audit.

The implementation under test can be redirected with ANU_CR_IMPL=<path to cleanroom_replay.py>
(used once to show these tests are red against the pre-fix snapshot).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
IMPL = Path(os.environ.get("ANU_CR_IMPL") or
            WS / "skills" / "anu-replicator"
            / "cleanroom_replay.py")
FIXTURE = HERE / "fixtures" / "v12_4" / "af5" / "replay_project"


def _load():
    spec = importlib.util.spec_from_file_location("cr_c20_01_cleanroom_replay", IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CR = _load()

# Producer code written into the per-test project (synthetic; no project data).
HELPER = '''"""Shared helper: the P47 safe writer (temp file + os.replace)."""
import os
from pathlib import Path


def safe_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp_write")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    os.replace(tmp, path)
'''

STAGE_A = '''"""Stage A: declared source -> work/intermediate.csv via temp + os.replace."""
import csv
import sys
from pathlib import Path

from cr_helper import safe_write  # import -> __pycache__ lookup that never exists

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:  # a never-existing optional file: a probe, not an input
        (ROOT / "spec" / "OPTIONAL_OVERRIDE_NEVER_PRESENT.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        pass
    with (ROOT / "sources" / "input.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    body = "year,value\\n" + "".join(f"{r['year']},{float(r['value']) * 2:.6f}\\n" for r in rows)
    safe_write(ROOT / "work" / "intermediate.csv", body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

STAGE_B = '''"""Stage B: work/intermediate.csv (produced by stage A) -> out/result.csv."""
import sys
from pathlib import Path

from cr_helper import safe_write

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    text = (ROOT / "work" / "intermediate.csv").read_text(encoding="utf-8")
    if "--extra" in sys.argv:  # an undeclared, pre-existing project file
        (ROOT / sys.argv[sys.argv.index("--extra") + 1]).read_text(encoding="utf-8")
    safe_write(ROOT / "out" / "result.csv", text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

STAGE_READ_THEN_REPLACE = '''"""Reads an undeclared pre-existing file, then rewrites it via temp + os.replace."""
from pathlib import Path

from cr_helper import safe_write

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    notes = (ROOT / "spec" / "NOTES_UNDECLARED.txt").read_text(encoding="utf-8")
    safe_write(ROOT / "spec" / "NOTES_UNDECLARED.txt", notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

EXPECTED = "year,value\n2001,3.000000\n2002,4.500000\n2003,6.000000\n"


def _project(tmp_path: Path, *, seed_intermediate: bool = False) -> Path:
    proj = tmp_path / "proj"
    shutil.copytree(FIXTURE, proj)
    req_path = proj / "spec" / "SOURCE_REQUESTS.json"
    req = json.loads(req_path.read_text(encoding="utf-8"))
    req["sources"][0]["sha256"] = hashlib.sha256(
        (proj / "sources" / "input.csv").read_bytes()).hexdigest()
    req_path.write_text(json.dumps(req, indent=2), encoding="utf-8")
    for name, text in (("cr_helper.py", HELPER), ("stage_a.py", STAGE_A),
                       ("stage_b.py", STAGE_B),
                       ("stage_read_then_replace.py", STAGE_READ_THEN_REPLACE)):
        (proj / "code" / name).write_text(text, encoding="utf-8", newline="\n")
    (proj / "out" / "result.csv").write_text(EXPECTED, encoding="utf-8", newline="")
    if seed_intermediate:
        # An identical copy of the intermediate already in the tree: the rewrite leaves the
        # bytes unchanged, so only the write itself (os.replace) marks it produced.
        (proj / "work").mkdir()
        (proj / "work" / "intermediate.csv").write_text(EXPECTED, encoding="utf-8", newline="")
    return proj


def _spec(proj: Path, name: str, stages: list[dict], scope: list[str] | None = None) -> Path:
    spec = json.loads((proj / "spec" / "REPLAY_SPEC.json").read_text(encoding="utf-8"))
    spec["code"] = ["code/cr_helper.py", "code/stage_a.py", "code/stage_b.py",
                    "code/stage_read_then_replace.py"]
    spec["stages"] = stages
    spec["outputs"] = ["out/result.csv"]
    spec["closure_audit_scope"] = scope or ["code", "spec", "sources", "work"]
    path = proj / "spec" / name
    path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    return path


TWO_STAGES = [{"name": "a", "argv": ["code/stage_a.py"]},
              {"name": "b", "argv": ["code/stage_b.py"]}]


def _audit(spec_path: Path, work: Path) -> dict:
    closure = CR.load_spec(spec_path)
    work.mkdir(parents=True, exist_ok=True)
    return CR.audit_closure(closure, work.resolve())


def _undeclared_paths(report: dict) -> list[str]:
    return [u["path"] for u in report["undeclared"]]


# ------------------------------------------------------------------------------ (1)

def test_temp_replace_output_read_by_later_stage_is_not_undeclared(tmp_path: Path):
    proj = _project(tmp_path)
    report = _audit(_spec(proj, "REPLAY_SPEC_TWO.json", TWO_STAGES), tmp_path / "work")
    assert all(s["status"] == "PASS" for s in report["stages"]), report["stages"]
    assert "work/intermediate.csv" not in _undeclared_paths(report), report["undeclared"]
    assert report["verdict"] == "PASS", report["undeclared"]


def test_temp_replace_rewrite_of_identical_existing_file_is_produced(tmp_path: Path):
    """The intermediate already sits in the tree with identical bytes; stage A rewrites it."""
    proj = _project(tmp_path, seed_intermediate=True)
    report = _audit(_spec(proj, "REPLAY_SPEC_SEEDED.json", TWO_STAGES), tmp_path / "work")
    assert "work/intermediate.csv" not in _undeclared_paths(report), report["undeclared"]
    assert report["verdict"] == "PASS", report["undeclared"]


# ------------------------------------------------------------------------------ (2)

def test_pycache_and_missing_path_probes_are_ignored(tmp_path: Path):
    proj = _project(tmp_path)
    report = _audit(_spec(proj, "REPLAY_SPEC_PROBES.json", TWO_STAGES), tmp_path / "work")
    flagged = _undeclared_paths(report)
    assert not any("__pycache__" in p or p.endswith(".pyc") for p in flagged), flagged
    assert "spec/OPTIONAL_OVERRIDE_NEVER_PRESENT.json" not in flagged, flagged
    probes = [p["path"] for p in report.get("probes_not_counted", [])]
    assert "spec/OPTIONAL_OVERRIDE_NEVER_PRESENT.json" in probes
    assert report["verdict"] == "PASS", flagged


# ------------------------------------------------------------------------------ (3)

def test_genuine_undeclared_input_still_fails_expected_red(tmp_path: Path):
    """the reference rebuild: a pre-existing, undeclared, unproduced file read by a stage is still UNDECLARED."""
    proj = _project(tmp_path)
    stages = [{"name": "a", "argv": ["code/stage_a.py"]},
              {"name": "b", "argv": ["code/stage_b.py", "--extra", "spec/NOTES_UNDECLARED.txt"]}]
    spec_path = _spec(proj, "REPLAY_SPEC_EXTRA.json", stages)
    report = _audit(spec_path, tmp_path / "work")
    assert report["verdict"] == "FAIL"
    assert _undeclared_paths(report) == ["spec/NOTES_UNDECLARED.txt"], report["undeclared"]
    # The full replay refuses to certify on the same ground.
    r = CR.replay(spec_path, tmp_path / "work_full")
    assert r["status"] == "FAIL" and "declared-closure audit FAIL" in r["error"]
    assert CR.check_receipt(r)


def test_read_then_rewrite_of_undeclared_input_still_fails_expected_red(tmp_path: Path):
    """the reference rebuild: rewriting an undeclared input in the same stage never launders the read."""
    proj = _project(tmp_path)
    stages = [{"name": "launder", "argv": ["code/stage_read_then_replace.py"]}] + TWO_STAGES
    report = _audit(_spec(proj, "REPLAY_SPEC_LAUNDER.json", stages), tmp_path / "work")
    assert report["verdict"] == "FAIL"
    hits = [u for u in report["undeclared"] if u["path"] == "spec/NOTES_UNDECLARED.txt"]
    assert hits and hits[0]["stage"] == "launder", report["undeclared"]


# ------------------------------------------------------------------------------ (4)

def test_receipt_still_validates(tmp_path: Path):
    proj = _project(tmp_path)
    spec_path = _spec(proj, "REPLAY_SPEC_TWO.json", TWO_STAGES)
    receipt_path = tmp_path / "receipt.json"
    r = CR.replay(spec_path, tmp_path / "work", receipt_path)
    assert r["status"] == "PASS_REPLAY", r.get("error")
    assert r["closure_audit"]["verdict"] == "PASS"
    assert r["negative_controls_raised"] == 6
    assert r["values_equal"] and r["bytes_equal_two_runs"]
    assert r["byte_equal_to_accepted"] == ["out/result.csv"]
    assert CR.check_receipt(r) == []
    on_disk = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert CR.check_receipt(on_disk) == []
    # check_receipt still refuses a receipt whose audit did not pass.
    bad = json.loads(json.dumps(on_disk))
    bad["closure_audit"]["verdict"] = "FAIL"
    assert "declared-closure audit is not PASS" in CR.check_receipt(bad)
