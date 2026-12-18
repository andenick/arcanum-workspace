#!/usr/bin/env python3
"""Anu v12.4 — anu-publish rights, parity, builder, grep, receipt.

Expected-red acceptance:
  * a RESTRICTED source is excluded from the redistributable subset (and an unrostered
    source is internal by default); without a roster the same series ship — that is the
    red state the roster repairs;
  * an ABSOLUTE INTERPRETER PATH in a shipped JSON fails the redistributable grep (P19);
Plus: publish:false subseries columns never ship (P17 subseries parity), a builder outside
the project tree fails P18, a non-certifying replay receipt fails P20, and an end-to-end
generator run records builder + subset in MANIFEST.json with no absolute path.

Fixtures are synthetic (fixtures/v12_4/af5/publish_project), copied into tmp_path.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
IMPL = WS / "skills" / "anu-publish" / "generate_publish_package.py"
FIXTURE = HERE / "fixtures" / "v12_4" / "af5" / "publish_project"
SCRUB_CLEAN = {"secrets": [], "abs_paths": [], "arcanum_refs": []}


def _load():
    spec = importlib.util.spec_from_file_location("af5_publish", IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = _load()


def _project(tmp_path: Path) -> Path:
    proj = tmp_path / "SynPub"
    shutil.copytree(FIXTURE, proj)
    return proj


def _registry(proj: Path) -> dict:
    return json.loads((proj / "Technical" / "series_registry.json").read_text(encoding="utf-8"))


def _find(report, check_id: str) -> dict:
    hits = [c for c in report.checks if c["id"] == check_id]
    assert hits, f"{check_id} not in the gate report"
    return hits[0]


# ------------------------------------------------------- restricted source (expected-red)
def test_restricted_source_excluded_from_redistributable_subset(tmp_path: Path):
    proj = _project(tmp_path)
    reg = _registry(proj)
    roster, origin = G.load_source_roster(proj / "SOURCE_ROSTER.csv", reg)
    assert origin == "file:SOURCE_ROSTER.csv" and set(roster) == {"SRC-PUBLIC", "SRC-AUTHOR"}
    subset = G.redistributable_subset(reg, roster)
    assert subset["admitted"] == ["S001"]
    excluded = {r["series_id"]: r for r in subset["excluded"]}
    assert set(excluded) == {"S002", "S003"}
    assert "restriction marker" in excluded["S002"]["reason"]
    assert "absent from the roster" in excluded["S003"]["reason"]
    filtered = G.rights_filtered_registry(reg, subset)
    assert filtered["series"]["S002"]["publish"] is False
    assert filtered["series"]["S002"]["publish_withheld_reason"].startswith("rights:")
    assert reg["series"]["S002"]["publish"] is True  # the source registry is untouched


def test_rights_verdict_tokens():
    roster = {"A": {"rights": "CC-BY-4.0 attribution"}, "B": {"rights": "CC-BY-NC-4.0"},
              "C": {"rights": "licensed workbook copy, internal only"},
              "D": {"rights": "open government licence"}, "E": {"rights": ""}}
    got = {k: G.rights_verdict(k, roster, G.DEFAULT_PUBLIC_RIGHTS_TOKENS)["public"]
           for k in roster}
    assert got == {"A": True, "B": False, "C": False, "D": True, "E": False}


def _run_generator(proj: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(IMPL), str(proj), "--profile", "data-only",
                           "--version", "0.0.1", "--json", *extra],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=240)


def test_generator_withholds_restricted_series_end_to_end(tmp_path: Path):
    proj = _project(tmp_path)
    # the reference rebuild state: no roster -> the restricted series ship.
    _run_generator(proj)
    export = proj / "Outputs" / "SynPub_Publish_v0.0.1"
    shipped = {p.stem for p in (export / "data").rglob("*.csv")}
    assert {"S001", "S002", "S003"} <= shipped
    manifest = json.loads((export / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["redistributable_subset"]["applied"] is False
    # GREEN: the roster drives the subset.
    proc = _run_generator(proj, "--sources-roster", str(proj / "SOURCE_ROSTER.csv"))
    shipped = {p.stem for p in (export / "data").rglob("*.csv")}
    assert "S002" not in shipped and "S003" not in shipped and "S001" in shipped, proc.stdout
    manifest = json.loads((export / "MANIFEST.json").read_text(encoding="utf-8"))
    sub = manifest["redistributable_subset"]
    assert sub["applied"] is True and sub["admitted"] == ["S001"]
    assert {r["series_id"] for r in sub["excluded"]} == {"S002", "S003"}
    # publish:false subseries column S001-B was stripped from the shipped CSV
    with (export / "data" / "chopped" / "S001.csv").open(encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert "S001-B" not in header and "S001-A" in header
    copy = json.loads((export / "config" / "series_registry.json").read_text(encoding="utf-8"))
    assert "S002" not in copy["series"] and "S001-B" not in copy["series"]["S001"]["subseries"]
    # builder recorded, framework kind, and no absolute path anywhere in the manifest
    assert manifest["builder"]["kind"] == "framework"
    text = (export / "MANIFEST.json").read_text(encoding="utf-8")
    assert str(proj.resolve()).replace("\\", "\\\\") not in text
    assert proj.resolve().as_posix() not in text
    audit = json.loads((export / "PUBLISH_AUDIT.json").read_text(encoding="utf-8"))
    status = {c["id"]: c["status"] for c in audit["validation"]["checks"]}
    assert status["P17_EXPORT_PARITY"] == "PASS", audit["validation"]["checks"]
    assert status["P18_BUILDER_IN_TREE"] == "PASS"
    assert status["P19_REDISTRIBUTABLE_GREP"] == "PASS"
    assert status["P20_REPLAY_RECEIPT"] == "WARN"  # absent receipt


# ------------------------------------------------- interpreter path (expected-red)
def _export(tmp_path: Path) -> Path:
    d = tmp_path / "export"
    d.mkdir()
    (d / "README.md").write_text("# x\n", encoding="utf-8")
    return d


def test_interpreter_path_in_shipped_json_fails_grep(tmp_path: Path):
    exp = _export(tmp_path)
    receipt = {"runtime": {"python_executable": "C" ":/Python313/python.exe"}}
    (exp / "meta.json").write_text(json.dumps(receipt), encoding="utf-8")
    grep = G.redistributable_grep(exp, [], [])
    assert not grep["clean"]
    assert grep["hits"][0]["kind"] == "interpreter_path"
    report = G.validate_export(exp, "data-only", SCRUB_CLEAN, None, grep=grep)
    assert _find(report, "P19_REDISTRIBUTABLE_GREP")["status"] == "FAIL"
    # GREEN after repair: record the version, never the path.
    (exp / "meta.json").write_text(json.dumps({"runtime": {"python_version": "3.13.1"}}),
                                   encoding="utf-8")
    grep = G.redistributable_grep(exp, [], [])
    assert grep["clean"], grep
    report = G.validate_export(exp, "data-only", SCRUB_CLEAN, None, grep=grep)
    assert _find(report, "P19_REDISTRIBUTABLE_GREP")["status"] == "PASS"


def test_interpreter_regex_forms():
    hit = ['"C' + ':/Python313/python.exe"', '"D' + ':\\\\Work\\\\.venv\\\\Scripts\\\\python.exe"',
           '"/usr/bin/python3"', '"/usr/local/bin/python3.12"', '"C' + ':\\\\Tools\\\\pythonw.exe"']
    miss = ['"https://www.python.org/downloads"', '"python 3.13"', '"python_version"',
            '"/usr/bin/pythonista-notes.txt"']
    for s in hit:
        assert G.INTERPRETER_PATH_RE.search(s), s
    for s in miss:
        assert not G.INTERPRETER_PATH_RE.search(s), s


def test_internal_workspace_path_fails_grep(tmp_path: Path):
    proj = _project(tmp_path)
    exp = _export(tmp_path)
    (exp / "notes.md").write_text(f"built at {proj.resolve().as_posix()}/Technical\n",
                                  encoding="utf-8")
    grep = G.redistributable_grep(exp, G.internal_path_markers(proj), ["SECRETBRAND"])
    assert [h["kind"] for h in grep["hits"]] == ["internal_path"]


# ---------------------------------------------------------------- subseries parity
def test_unpublished_subseries_column_fails_P17(tmp_path: Path):
    proj = _project(tmp_path)
    reg = _registry(proj)
    exp = _export(tmp_path)
    (exp / "data").mkdir()
    (exp / "data" / "S001.csv").write_text("year,S001-A,S001-B\n2001,1,2\n", encoding="utf-8")
    items = G._gate_subseries_findings(exp, reg)
    assert items and "S001-B" in items[0]
    G.enforce_redistributable_subset(exp, reg, [])
    assert G._gate_subseries_findings(exp, reg) == []


# ------------------------------------------------------------------------ builder
def test_builder_outside_tree_fails_P18(tmp_path: Path):
    proj = _project(tmp_path)
    scratch = tmp_path / "scratchpad_builder.py"
    shutil.copy2(proj / "tools" / "build_export.py", scratch)
    out = G.resolve_builder(proj, str(scratch))
    assert out["in_tree"] is False and "path" not in out
    items = G.builder_findings(out)
    assert any("outside the project tree" in i for i in items)
    good = G.resolve_builder(proj, "tools/build_export.py")
    assert good["in_tree"] and good["runnable"] and good["path"] == "tools/build_export.py"
    assert G.builder_findings(good) == []
    report = G.validate_export(_export(tmp_path), "data-only", SCRUB_CLEAN, None, builder=out)
    assert _find(report, "P18_BUILDER_IN_TREE")["status"] == "FAIL"
    assert G.builder_findings(None)  # no builder at all FAILs


# -------------------------------------------------------------------- replay receipt
def test_replay_receipt_gate(tmp_path: Path):
    exp = _export(tmp_path)
    bad = {"schema": "ANU_REPLAY_RECEIPT_1", "status": "FAIL", "attempt_id": "x"}
    r = G.validate_export(exp, "data-only", SCRUB_CLEAN, None, replay_receipt=bad,
                          receipt_problems=["status is 'FAIL', not PASS_REPLAY"])
    assert _find(r, "P20_REPLAY_RECEIPT")["status"] == "FAIL"
    r = G.validate_export(exp, "data-only", SCRUB_CLEAN, None, check_builder=True,
                          builder=G.resolve_builder(tmp_path, None))
    assert _find(r, "P20_REPLAY_RECEIPT")["status"] == "WARN"
    good = {"schema": "ANU_REPLAY_RECEIPT_1", "status": "PASS_REPLAY", "rounds": 2,
            "attempt_id": "y",
            "negative_controls": {n: True for n in ("undeclared_read", "out_of_room_write",
                                                    "pinned_source_write", "network_connect",
                                                    "network_dns", "subprocess")},
            "closure_audit": {"verdict": "PASS"}, "artifact_identity": {"out/a.csv": "0" * 64}}
    path = tmp_path / "REPLAY_RECEIPT.json"
    path.write_text(json.dumps(good), encoding="utf-8")
    receipt, problems = G.load_replay_receipt(path)
    assert problems == []
    r = G.validate_export(exp, "data-only", SCRUB_CLEAN, None, replay_receipt=receipt,
                          receipt_problems=problems)
    assert _find(r, "P20_REPLAY_RECEIPT")["status"] == "PASS"
    summary = G.receipt_summary(receipt, path)
    assert summary["file"] == "REPLAY_RECEIPT.json" and len(summary["artifact_identity_sha256"]) == 64
