"""Anu v12.4: anu-build rebuild-family mode (family_cycle/), proven by expected-red
on a synthetic fixture (fixtures/v12_4/af4/af4_fixtures.py, copied into tmp_path per test).

Each guard fires on its planted defect and passes on the clean fixture.
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True  # never leave __pycache__ inside the skill tree

HERE = Path(__file__).resolve().parent
FC = HERE.parents[0] / "skills" / "anu-build" / "family_cycle"
sys.path.insert(0, str(HERE / "fixtures" / "v12_4" / "af4"))
import af4_fixtures as FX  # noqa: E402

PY = Path(sys.executable).as_posix()


def run(script: str, *args, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", "-X", "utf8", str(FC / script), *map(str, args)],
                          cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", timeout=300)


@pytest.fixture()
def proj(tmp_path: Path) -> dict:
    return FX.make_project(tmp_path / "proj", PY)


def _scaffold(p: dict) -> Path:
    r = run("scaffold_family.py", "--root", p["root"], "--family-json", p["family_src"], cwd=p["root"])
    assert r.returncode == 0, r.stderr
    return p["family_dir"] / "spec" / "FAMILY.json"


# ------------------------------------------------------------------ scaffold + cycle state
def test_scaffold_creates_contract_and_is_idempotent(proj):
    fam = _scaffold(proj)
    d = proj["family_dir"]
    assert sorted(x.name for x in d.iterdir() if x.is_dir()) == sorted(
        ["evidence", "research", "spec", "sources", "code", "data", "verification", "staging"])
    state = json.loads((d / "spec" / "CYCLE_STATE.json").read_text(encoding="utf-8"))
    assert [s["stage_id"] for s in state["stages"]] == [f"C{i}" for i in range(1, 22)]
    assert state["plan"] == "Technical/docs/PLAN.md" and state["state_row"] == "ROW-1"
    assert run("scaffold_family.py", "--root", proj["root"], "--family-json", proj["family_src"],
               cwd=proj["root"]).returncode == 0
    changed = json.loads(proj["family_src"].read_text(encoding="utf-8"))
    changed["display_name"] = "changed"
    proj["family_src"].write_text(json.dumps(changed), encoding="utf-8")
    r = run("scaffold_family.py", "--root", proj["root"], "--family-json", proj["family_src"], cwd=proj["root"])
    assert r.returncode == 3 and fam.is_file()


def test_cycle_state_gate_discipline_expected_red(proj):
    fam = _scaffold(proj)
    root = proj["root"]
    cs = lambda *a: run("cycle_state.py", "--root", root, "--family", fam, *a, cwd=root)
    absent = "Technical/REBUILD/SYNFAM/evidence/NOPE.json"
    assert cs("--stage", "C1", "--status", "done", "--evidence", absent).returncode == 4
    assert cs("--stage", "C2", "--status", "deferred-with-evidence").returncode == 4
    assert cs("--stage", "C21", "--status", "done").returncode == 4
    # repaired: evidence exists / absence explicitly accepted
    ok = cs("--stage", "C1", "--status", "done", "--evidence", "Technical/MODX/chopped/S101.csv",
            "--gate-result", "census rows=3/3")
    assert ok.returncode == 0, ok.stderr
    assert cs("--stage", "C3", "--status", "done", "--evidence", absent,
              "--allow-missing-evidence", "probe proved the page absent").returncode == 0
    state = json.loads((fam.parent / "CYCLE_STATE.json").read_text(encoding="utf-8"))
    assert state["stages"][2]["artifact_hashes"][absent] == "MISSING"
    assert "absent evidence accepted" in state["stages"][2]["gate_result"]


def test_cycle_state_foreign_write_content_and_formatting(proj):
    fam = _scaffold(proj)
    root = proj["root"]
    path = fam.parent / "CYCLE_STATE.json"
    good = path.read_bytes()
    path.write_bytes(good.replace(b'"writer": "orchestrator"', b'"writer": "someone-else"'))
    assert run("cycle_state.py", "--root", root, "--family", fam, "--stage", "C2", "--status", "in_progress",
               cwd=root).returncode == 3
    path.write_bytes(good.replace(b'"writer": "orchestrator"', b'"writer":   "orchestrator"'))
    assert run("cycle_state.py", "--root", root, "--family", fam, "--stage", "C2", "--status", "in_progress",
               cwd=root).returncode == 3
    path.write_bytes(good)
    assert run("cycle_state.py", "--root", root, "--family", fam, "--stage", "C2", "--status", "in_progress",
               cwd=root).returncode == 0


def test_directory_evidence_excludes_state_file_and_restamp(proj):
    fam = _scaffold(proj)
    root = proj["root"]
    spec_rel = "Technical/REBUILD/SYNFAM/spec"
    assert run("cycle_state.py", "--root", root, "--family", fam, "--stage", "C6", "--status", "done",
               "--evidence", spec_rel, cwd=root).returncode == 0
    assert run("cycle_state.py", "--root", root, "--family", fam, "--stage", "C7", "--status", "in_progress",
               cwd=root).returncode == 0
    sys.path.insert(0, str(FC))
    import cycle_state as CS  # noqa: E402
    state = json.loads((fam.parent / "CYCLE_STATE.json").read_text(encoding="utf-8"))
    recorded = state["stages"][5]["artifact_hashes"][spec_rel]
    assert recorded.startswith("dir:") and recorded == CS.evidence_hash(root / spec_rel)
    # plant a legacy MISSING entry for a directory; restamp repairs only that
    loaded, refusal = CS.check_and_load(fam.parent / "CYCLE_STATE.json", False)
    assert refusal is None
    loaded["stages"][5]["artifact_hashes"][spec_rel] = "MISSING"
    CS.commit(fam.parent / "CYCLE_STATE.json", loaded)
    r = run("restamp_dir_hashes.py", "--root", root, "--family", fam, cwd=root)
    assert r.returncode == 0 and json.loads(r.stdout)["restamped"] == [f"C6:{spec_rel}"]
    after = json.loads((fam.parent / "CYCLE_STATE.json").read_text(encoding="utf-8"))
    assert after["stages"][5]["artifact_hashes"][spec_rel] == recorded and after["stages"][5]["status"] == "done"


def test_iterlog_append_allocates_ids_single_writer(proj):
    fam = _scaffold(proj)
    root = proj["root"]
    log = fam.parent / "ITERATION_LOG.jsonl"
    log.write_text(json.dumps({"iteration_id": "IT-0001"}) + "\n", encoding="utf-8")
    staged = fam.parent / "ITERATION_STAGED" / "laneB.jsonl"
    staged.parent.mkdir()
    staged.write_text(json.dumps({"iteration_id": "IT-0001", "d": "a"}) + "\n" + json.dumps({"d": "b"}) + "\n",
                      encoding="utf-8")
    r = run("cycle_state.py", "--root", root, "--family", fam, "--iterlog-append", staged, cwd=root)
    assert r.returncode == 0 and json.loads(r.stdout)["appended"] == ["IT-0002", "IT-0003"]
    (log.with_name("ITERATION_LOG.jsonl.lock")).write_text("held", encoding="utf-8")
    sys.path.insert(0, str(FC))
    import cycle_state as CS  # noqa: E402
    import time
    t0 = time.monotonic()
    with pytest.raises(CS.ForeignWrite):
        with CS._Lock(log, timeout=0.2):
            pass
    assert time.monotonic() - t0 < 5


# ------------------------------------------------------------------ census / trace / guard
def test_trace_and_guard(proj):
    root = proj["root"]
    reg = "Technical/MODX/series_registry.json"
    r = run("trace_dependencies.py", "--root", root, "--registries", reg, "--series", "S101", "S102", "S103",
            "--code-roots", "Technical/MODX/code", "--out", "edges.csv", cwd=root)
    assert r.returncode == 0, r.stderr
    rows = list(csv.DictReader((root / "edges.csv").open(encoding="utf-8")))
    kinds = {x["dependency_kind"] for x in rows}
    assert {"registry_reference_requires_code_confirmation", "import", "declared_io"} <= kinds
    assert all(not x["evidence_locus"].startswith(root.as_posix()) for x in rows)
    g = lambda *a: run("wire_component_arms.py", "--root", root, "--registry", reg, "--series", "S101", *a, cwd=root)
    assert g("--check", "Technical/MODX/chopped/S101.csv").returncode == 0
    assert g("--check", "Technical/MODX/chopped_planted/S101_noext.csv").returncode == 6
    assert g("--check", "Technical/MODX/chopped_planted/S101_dup.csv").returncode == 4
    assert g("--expected-arms", "S101-A", "S101-EXT", "--expected-years", "S101-A=2001-2004",
             "--check", "Technical/MODX/chopped/S101.csv").returncode == 6


# ------------------------------------------------------------------ freeze (C6)
def test_freeze_generic_family_spec_flags_and_spine_rule(proj):
    fam = _scaffold(proj)
    root = proj["root"]
    st = run("freeze_build_spec.py", "--root", root, "--family", fam, "--self-test", cwd=root)
    assert st.returncode == 0 and json.loads(st.stdout)["family_validation"]["valid"], st.stdout
    for fault in ("duplicate-id", "missing-dimension", "unsorted-years", "matrix-rule"):
        f = run("freeze_build_spec.py", "--root", root, "--family", fam, "--fault", fault, cwd=root)
        assert f.returncode == 0 and json.loads(f.stdout)["actual"] == "fail", (fault, f.stdout)
    fr = run("freeze_build_spec.py", "--root", root, "--family", fam, "--freeze", cwd=root)
    assert fr.returncode == 0, fr.stdout + fr.stderr
    rep = json.loads(fr.stdout)
    assert rep["stage_command_check"]["verdict"] == "PASS"
    cfg = json.loads((fam.parent / "BUILD_CONFIG.json").read_text(encoding="utf-8"))
    flags = {k: [a for a in v["argv"] if a.startswith("--")] for k, v in cfg["stage_commands"].items()}
    assert flags == {"loaders": ["--spec", "--output"], "components": ["--output"], "leaky": ["--output"]}
    matrix = list(csv.DictReader((fam.parent / "ARM_MATRIX.csv").open(encoding="utf-8")))
    assert {r["role"] for r in matrix} == {"primary"} and all(r["unit"] == "ratio" for r in matrix)
    again = run("freeze_build_spec.py", "--root", root, "--family", fam, "--freeze", cwd=root)
    assert again.returncode == 1 and "Existing freeze" in again.stdout


def test_freeze_refuses_flag_a_producer_rejects(proj):
    fam = _scaffold(proj)
    data = json.loads(fam.read_text(encoding="utf-8"))
    data["harness"]["stages"][1]["spec_flag"] = "--spec"      # build.py has no --spec
    fam.write_text(json.dumps(data, indent=2), encoding="utf-8")
    r = run("freeze_build_spec.py", "--root", proj["root"], "--family", fam, "--freeze", cwd=proj["root"])
    assert r.returncode == 1 and "do not accept" in r.stdout


def test_freeze_refuses_manifest_as_declared_source(proj):
    fam = _scaffold(proj)
    prop = proj["family_dir"] / "spec" / "SOURCE_REQUESTS_PROPOSED.json"
    req = json.loads(prop.read_text(encoding="utf-8"))
    manifest = proj["family_dir"] / "sources" / "SOURCE_MANIFEST.json"
    manifest.write_text("{}", encoding="utf-8")
    req["sources"].append({"source_id": "SELF", "path": "sources/SOURCE_MANIFEST.json",
                           "sha256": FX._sha(manifest), "adapter": "file_only", "rights": "x", "vintage": "v"})
    prop.write_text(json.dumps(req), encoding="utf-8")
    r = run("freeze_build_spec.py", "--root", proj["root"], "--family", fam, "--freeze", cwd=proj["root"])
    assert r.returncode == 1 and "manifest cannot be a declared source" in r.stdout


# ------------------------------------------------------------------ loaders (C7)
def _frozen(proj) -> Path:
    fam = _scaffold(proj)
    assert run("freeze_build_spec.py", "--root", proj["root"], "--family", fam, "--freeze",
               cwd=proj["root"]).returncode == 0
    return fam.parent / "BUILD_CONFIG.json"


def test_load_sources_fetch_offline_restamp_and_faults(proj, tmp_path):
    cfg = _frozen(proj)
    out = proj["family_dir"] / "sources"
    f = run("load_sources.py", "--spec", cfg, "--mode", "fetch", "--output", out, cwd=proj["root"])
    assert f.returncode == 0, f.stdout
    assert json.loads(f.stdout)["normalized_records"] == 5
    o = run("load_sources.py", "--spec", cfg, "--mode", "offline", "--output", out, cwd=proj["root"])
    assert o.returncode == 0 and json.loads(o.stdout)["status"] == "offline_verified"
    rs = run("load_sources.py", "--spec", cfg, "--mode", "restamp", "--output", out, cwd=proj["root"])
    assert rs.returncode == 0 and json.loads(rs.stdout)["status"] == "restamped"
    assert run("load_sources.py", "--spec", cfg, "--mode", "offline", "--output", out,
               cwd=proj["root"]).returncode == 0
    # a changed pinned source: offline and restamp both refuse
    src = proj["family_dir"] / "sources" / "probes" / "series.csv"
    src.write_text(src.read_text(encoding="utf-8").replace("2.5", "2.6"), encoding="utf-8")
    assert run("load_sources.py", "--spec", cfg, "--mode", "offline", "--output", out, cwd=proj["root"]).returncode == 1
    assert run("load_sources.py", "--spec", cfg, "--mode", "restamp", "--output", out, cwd=proj["root"]).returncode == 1
    for fault in ("missing_required_year", "wrong_unit", "changed_source_id"):
        r = run("load_sources.py", "--fault", fault, "--output", tmp_path / f"ls_{fault}", cwd=proj["root"])
        assert r.returncode == 0 and json.loads(r.stdout)["actual"] == "fail"
    assert run("load_sources.py", "--self-test", "--output", tmp_path / "ls_st", cwd=proj["root"]).returncode == 0
    assert run("load_sources.py", "--self-test", cwd=proj["root"]).returncode == 2


def test_fault_catalogue_runner_contract(proj, tmp_path):
    cfg = _frozen(proj)
    contract = cfg.parent / "VALIDATION_CONTRACT.json"
    guard = tmp_path / "guard.py"
    guard.write_text("def fires(name):\n    raise ValueError(name)\n\ndef silent(name):\n    return name\n",
                     encoding="utf-8")
    ok = run("run_fault_catalogue.py", "--contract", contract, "--stage", "loaders", "--runner",
             f"{guard.as_posix()}:fires", "--out", tmp_path / "ft.json", cwd=proj["root"])
    assert ok.returncode == 0 and json.loads((tmp_path / "ft.json").read_text(encoding="utf-8"))["fired"] == 3
    bad = run("run_fault_catalogue.py", "--contract", contract, "--stage", "loaders", "--runner",
              f"{guard.as_posix()}:silent", "--out", tmp_path / "ft2.json", cwd=proj["root"])
    assert bad.returncode == 1 and not json.loads((tmp_path / "ft2.json").read_text(encoding="utf-8"))["all_fired"]


def test_read_closure_and_replay_bridge(proj, tmp_path):
    cfg = _frozen(proj)
    root = proj["root"]
    c = lambda stage: run("audit_read_closure.py", "--spec", cfg, "--stage", stage, "--project-root", root,
                          "--scratch", tmp_path / "cl", "--out", tmp_path / f"cl_{stage}.json", cwd=root)
    assert c("components").returncode == 0
    leaky = c("leaky")
    assert leaky.returncode == 1
    rep = json.loads((tmp_path / "cl_leaky.json").read_text(encoding="utf-8"))
    assert [Path(u).name for u in rep["stages"][0]["undeclared"]] == ["series_registry.json"]
    assert rep["gate_line"].startswith("closure_undeclared=1")
    st = run("audit_read_closure.py", "--self-test", "--scratch", tmp_path / "cst", cwd=root)
    assert st.returncode == 0 and json.loads(st.stdout)["status"] == "PASS"
    fam = cfg.parent / "FAMILY.json"
    m = run("make_replay_spec.py", "--root", root, "--family", fam, cwd=root)
    assert m.returncode == 0, m.stdout
    spec = json.loads((proj["family_dir"] / "verification/final/REPLAY_SPEC.json").read_text(encoding="utf-8"))
    assert spec["outputs"] == ["Technical/REBUILD/SYNFAM/data/OUT.csv"]
    assert spec["stages"][1]["argv"][0] == "Technical/REBUILD/SYNFAM/code/build.py"
    assert not any(":" in a for s in spec["stages"] for a in s["argv"])
    req = json.loads((proj["family_dir"] / "verification/final/REPLAY_SOURCE_REQUESTS.json").read_text(encoding="utf-8"))
    assert "base_dir" not in req and req["sources"][0]["path"] == "Technical/REBUILD/SYNFAM/sources/probes/series.csv"


# ------------------------------------------------------------------ report layer (C16/C18) + preservation
def test_numbers_pack_refuses_digit_macro(tmp_path):
    facts = tmp_path / "F.json"
    facts.write_text(json.dumps({"facts": [{"fact_id": "a", "value": 1.234}]}), encoding="utf-8")
    cat = tmp_path / "cat.csv"
    cat.write_text("macro_name,source_path,source_key,column,unit,display_precision\nValueA,,a,,x,1\n", encoding="utf-8")
    ok = run("gen_numbers_pack.py", "--catalogue", cat, "--facts", facts, "--out-tex", tmp_path / "n.tex",
             "--out-source", tmp_path / "n.json", cwd=tmp_path)
    assert ok.returncode == 0 and "\\newcommand{\\ValueA}{1.2}" in (tmp_path / "n.tex").read_text(encoding="utf-8")
    cat.write_text("macro_name,source_path,source_key,column,unit,display_precision\nValueA1,,a,,x,1\n", encoding="utf-8")
    assert run("gen_numbers_pack.py", "--catalogue", cat, "--facts", facts, "--out-tex", tmp_path / "m.tex",
               "--out-source", tmp_path / "m.json", cwd=tmp_path).returncode == 2


def test_decision_tables_and_tables_bib_gate(tmp_path):
    inv = tmp_path / "inv.csv"
    inv.write_text("decision_id,actor,dimension,differs_how,measured_effect\nD-1,V1,x,SAME,none\n"
                   "D-2,V2,y,-,0.4 points\n", encoding="utf-8")
    tex = tmp_path / "_decision_tables.tex"
    assert run("gen_decision_tables.py", "--inventory", inv, "--out", tex, cwd=tmp_path).returncode == 0
    bad = tmp_path / "bad.csv"
    bad.write_text("decision_id,actor,dimension,differs_how,measured_effect\nD-1,V1,see Technical/x,SAME,none\n",
                   encoding="utf-8")
    assert run("gen_decision_tables.py", "--inventory", bad, "--out", tmp_path / "b.tex", cwd=tmp_path).returncode == 3
    report = tmp_path / "report.tex"
    report.write_text("text \\cite{keyA}\n", encoding="utf-8")
    cites = tmp_path / "CIT.json"
    cites.write_text(json.dumps({"citations": {"keyA": {}}}), encoding="utf-8")
    g = lambda *a: run("gate_tables_bib.py", "--inventory", inv, "--decision-tex", tex, "--report-tex", report,
                       "--citations", cites, "--out", tmp_path / "g.json", *a, cwd=tmp_path)
    ok = g()
    assert ok.returncode == 0 and "decision_rows=2/2" in ok.stdout and "cite_keys_resolved=1/1" in ok.stdout
    report.write_text("text \\cite{keyA,keyB}\n", encoding="utf-8")
    assert g().returncode == 1
    assert g("--allow-cite", "keyB").returncode == 0
    inv.write_text(inv.read_text(encoding="utf-8") + "D-3,V2,z,-,more\n", encoding="utf-8")
    assert g("--allow-cite", "keyB").returncode == 1


def test_preservation_normalises_separators_and_fails_on_change(proj, tmp_path):
    root = proj["root"]
    target = root / "Technical" / "MODX" / "chopped" / "S103.csv"
    manifest = tmp_path / "FILE_MANIFEST.csv"
    manifest.write_text(f"path,sha256\nTechnical\\MODX\\chopped\\S103.csv,{FX._sha(target)}\n", encoding="utf-8")
    ok = run("check_preservation.py", "--root", root, "--manifest", manifest, "--out", tmp_path / "p.json", cwd=root)
    assert ok.returncode == 0 and "preserved=1/1" in ok.stdout
    target.write_text(target.read_text(encoding="utf-8") + "2004,4,S103-A\n", encoding="utf-8")
    assert run("check_preservation.py", "--root", root, "--manifest", manifest, "--out", tmp_path / "p.json",
               cwd=root).returncode == 1
