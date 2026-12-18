#!/usr/bin/env python3
"""outside-room rule (anu-replicator 4.3 patch 4.3.2) — reads OUTSIDE the room are classified by the audit.

Found by the reference rebuild's <family-B> C20 clean-room run
(<project>/Technical/COMPARATIVE/SERIES_REBUILD/<family-B>/verification/final/
REPRODUCTION_REPORT.md §1; receipt REPLAY_RECEIPT_ATTEMPT1_CANONICAL_CODE.json in
<project>/Technical/_snapshots/<family-B>_cleanroom_20260924_005214_3080f0/): the producer
fixed `the reference rebuild = Path("<project>")` and read two pinned sources from the ORIGINAL tree
by absolute path. The replay's project_root was a closure COPY, so those reads lay outside the
declared project root; the 4.3.1 audit classified only reads under that root and returned PASS.
Only the guarded round refused the read.

Acceptance:
  1. EXPECTED-the reference rebuild: a stage that reads an existing file by absolute path outside the room (and
     outside the declared project root) -> audit FAIL, class UNDECLARED_OUTSIDE_ROOM; the
     full replay refuses on the audit. Passes on 4.3.1? No: 4.3.1 returned audit PASS.
  2. reads of the stdlib and site-packages are not flagged (audit PASS, replay PASS_REPLAY);
  3. the closure-audit rule behaviours are kept (tests/test_cr_c20_01_closure_audit.py, unchanged);
  4. check_receipt() still validates a PASS receipt — including one with a declared
     `external_inputs` pin, whose receipt carries id + sha256 and no absolute path.

The implementation under test can be redirected with ANU_R97_IMPL=<path to cleanroom_replay.py>
(used once to show case 1 is red against the pre-fix 4.3.1 snapshot).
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
IMPL = Path(os.environ.get("ANU_R97_IMPL") or
            WS / "skills" / "anu-replicator"
            / "cleanroom_replay.py")
FIXTURE = HERE / "fixtures" / "v12_4" / "af5" / "replay_project"


def _load():
    spec = importlib.util.spec_from_file_location("r97_cleanroom_replay", IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CR = _load()

# Synthetic producers (no project data). Both reproduce the fixture's accepted out/result.csv.
STAGE_EXTERNAL = '''"""Reads one file by ABSOLUTE path (--extra), then builds out/result.csv."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    Path(sys.argv[sys.argv.index("--extra") + 1]).read_bytes()
    factor = json.loads((ROOT / "spec" / "BUILD.json").read_text(encoding="utf-8"))["factor"]
    with (ROOT / "sources" / "input.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = ROOT / "out" / "result.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\\n")
        w.writerow(["year", "value"])
        for r in rows:
            w.writerow([r["year"], f"{float(r['value']) * factor:.6f}"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

STAGE_RUNTIME = '''"""Reads stdlib and site-packages files by absolute path, then builds out/result.csv."""
import csv
import importlib.util
import json
import os
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    Path(os.__file__).read_bytes()                      # stdlib, by absolute path
    Path(json.__file__).read_bytes()                    # stdlib package file
    spec = importlib.util.find_spec("pytest")           # a site-packages file
    if spec is not None and spec.origin:
        Path(spec.origin).read_bytes()
    purelib = Path(sysconfig.get_paths()["purelib"])
    for entry in sorted(purelib.glob("*.py"))[:1]:      # another site-packages read
        entry.read_bytes()
    factor = json.loads((ROOT / "spec" / "BUILD.json").read_text(encoding="utf-8"))["factor"]
    with (ROOT / "sources" / "input.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = ROOT / "out" / "result.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\\n")
        w.writerow(["year", "value"])
        for r in rows:
            w.writerow([r["year"], f"{float(r['value']) * factor:.6f}"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _project(base: Path, name: str = "proj") -> Path:
    proj = base / name
    shutil.copytree(FIXTURE, proj)
    req_path = proj / "spec" / "SOURCE_REQUESTS.json"
    req = json.loads(req_path.read_text(encoding="utf-8"))
    req["sources"][0]["sha256"] = hashlib.sha256(
        (proj / "sources" / "input.csv").read_bytes()).hexdigest()
    req_path.write_text(json.dumps(req, indent=2), encoding="utf-8")
    for fname, text in (("stage_external.py", STAGE_EXTERNAL),
                        ("stage_runtime.py", STAGE_RUNTIME)):
        (proj / "code" / fname).write_text(text, encoding="utf-8", newline="\n")
    return proj


def _spec(proj: Path, name: str, stage: list[str], **extra) -> Path:
    spec = json.loads((proj / "spec" / "REPLAY_SPEC.json").read_text(encoding="utf-8"))
    spec["code"] = [stage[0]]
    spec["stages"] = [{"name": "s", "argv": stage}]
    spec.update(extra)
    path = proj / "spec" / name
    path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    return path


def _outside_file(tmp_path: Path) -> Path:
    """A real file outside the project root (stands in for the ORIGINAL project tree)."""
    target = tmp_path / "original_tree" / "sources" / "raw" / "fred_cache.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"series": "GDPDEF", "obs": [1, 2, 3]}\n', encoding="utf-8")
    return target.resolve()


# ------------------------------------------------------------------------------ (1)

def test_absolute_read_outside_the_room_fails_expected_red(tmp_path: Path):
    """the reference rebuild on 4.3.1: the audit returned PASS for an absolute read outside the project root."""
    proj = _project(tmp_path)
    target = _outside_file(tmp_path)
    spec_path = _spec(proj, "REPLAY_SPEC_OUTSIDE.json",
                      ["code/stage_external.py", "--extra", str(target)])
    closure = CR.load_spec(spec_path)
    (tmp_path / "work").mkdir()
    report = CR.audit_closure(closure, (tmp_path / "work").resolve())
    assert report["verdict"] == "FAIL", report
    hits = [u for u in report["undeclared"] if u.get("class") == "UNDECLARED_OUTSIDE_ROOM"]
    assert len(hits) == 1, report["undeclared"]
    assert hits[0]["where"] == "outside_project"
    assert hits[0]["path"] == target.as_posix()
    assert report["undeclared_outside_room"] == 1
    # The full replay refuses on the AUDIT (not only on the guarded round).
    r = CR.replay(spec_path, tmp_path / "work_full")
    assert r["status"] == "FAIL"
    assert "declared-closure audit FAIL" in r["error"], r["error"]
    assert CR.check_receipt(r)


def test_closure_copy_reading_the_original_tree_fails_expected_red(tmp_path: Path):
    """The <family-B> shape: project_root is a closure COPY; the producer reads the original."""
    original = _project(tmp_path, "original")
    copy = tmp_path / "snapshot" / "closure_root_canonical_code"
    shutil.copytree(original, copy)
    target = (original / "spec" / "NOTES_UNDECLARED.txt").resolve()
    spec_path = _spec(copy, "REPLAY_SPEC_ATTEMPT1.json",
                      ["code/stage_external.py", "--extra", str(target)])
    closure = CR.load_spec(spec_path)
    work = (tmp_path / "snapshot").resolve()
    report = CR.audit_closure(closure, work)
    assert report["verdict"] == "FAIL", report
    assert [u["class"] for u in report["undeclared"]] == ["UNDECLARED_OUTSIDE_ROOM"]


# ------------------------------------------------------------------------------ (2)

def test_stdlib_and_site_packages_reads_are_not_flagged(tmp_path: Path):
    proj = _project(tmp_path)
    spec_path = _spec(proj, "REPLAY_SPEC_RUNTIME.json", ["code/stage_runtime.py"])
    closure = CR.load_spec(spec_path)
    (tmp_path / "work").mkdir()
    report = CR.audit_closure(closure, (tmp_path / "work").resolve())
    assert all(s["status"] == "PASS" for s in report["stages"]), report["stages"]
    assert report["undeclared"] == [], report["undeclared"]
    assert report.get("undeclared_outside_room", 0) == 0
    assert report["verdict"] == "PASS"
    r = CR.replay(spec_path, tmp_path / "work_full")
    assert r["status"] == "PASS_REPLAY", r.get("error")
    assert CR.check_receipt(r) == []


# ------------------------------------------------------------------------------ (4)

def test_declared_external_pinned_input_passes_and_receipt_validates(tmp_path: Path):
    proj = _project(tmp_path)
    target = _outside_file(tmp_path)
    pin = hashlib.sha256(target.read_bytes()).hexdigest()
    spec_path = _spec(proj, "REPLAY_SPEC_EXTERNAL.json",
                      ["code/stage_external.py", "--extra", str(target)],
                      external_inputs=[{"id": "EXT_FRED_CACHE", "path": str(target),
                                        "sha256": pin, "rights": "public (synthetic test)"}])
    receipt_path = tmp_path / "receipt.json"
    r = CR.replay(spec_path, tmp_path / "work", receipt_path)
    assert r["status"] == "PASS_REPLAY", r.get("error")
    assert r["closure_audit"]["verdict"] == "PASS"
    assert r["closure_audit"]["external_reads"] == [{"stage": "s", "id": "EXT_FRED_CACHE"}]
    assert r["external_inputs"] == [{"id": "EXT_FRED_CACHE", "sha256": pin,
                                     "bytes": target.stat().st_size,
                                     "rights": "public (synthetic test)"}]
    assert r["negative_controls_raised"] == 6
    assert CR.check_receipt(r) == []
    on_disk = receipt_path.read_text(encoding="utf-8")
    assert CR.check_receipt(json.loads(on_disk)) == []
    assert target.as_posix() not in on_disk and str(target) not in on_disk.replace("\\\\", "\\")


def test_unfrozen_external_input_is_refused(tmp_path: Path):
    proj = _project(tmp_path)
    target = _outside_file(tmp_path)
    spec_path = _spec(proj, "REPLAY_SPEC_EXT_BAD.json",
                      ["code/stage_external.py", "--extra", str(target)],
                      external_inputs=[{"id": "EXT", "path": str(target), "sha256": "0" * 64,
                                        "rights": "public"}])
    try:
        CR.load_spec(spec_path)
    except CR.ReplayError as exc:
        assert "unfrozen external input" in str(exc)
    else:
        raise AssertionError("an external input off its pin must be refused")
