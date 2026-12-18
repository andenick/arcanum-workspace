#!/usr/bin/env python3
"""workstream 7 code half (Anu v12.4): the change requests filed by workstream 1..workstream 6, each proven by an
expected-red case on a synthetic fixture built in tmp_path (no project tree is read or written).

  CR workstream 1 #1   tools/check_project.py wrapper: forwards --full / --export-root /
               --json; --json writes nothing into the project; --json-out is the only write.
  change request 4.1       anu-docs report_gate.py carries the decision-table row count and \\cite
               resolution (gate_tables_bib.py is a thin caller).
  change request 4.2       tools/anu_build.py writes STEP_LOG through cascade.append_step_log;
               doctor D22 covers it (append-mode writer / absolute path literal => FAIL).
  change request 4.5       cleanroom_replay.py honours SOURCE_REQUESTS.base_dir.
  change request 4.6       census_arms.py --root writes source_path project-relative.
  workstream 2 #2      generate_divergence_register.py seeds id + status 'pending' (P56 passes).
  workstream 5 #2      publish / archive manifests + README read the framework version from VERSION.txt.
  workstream 5 #4a     doctor P51(d): publish:false subseries never shipped.
  change request 6.3       doctor P59: anu-research quote contract (RQ1-RQ3 FAIL, RQ4 WARN).
  change request 6.4       doctor P40 / P40b: anchor_class (tautological never independent; none_registered
               honest; unknown => WARN).
"""
from __future__ import annotations

import csv
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
FRAMEWORK_ROOT = HERE.parents[0]
SKILLS = FRAMEWORK_ROOT / "skills"
WRAPPER = FRAMEWORK_ROOT / "tools" / "check_project.py"
ANU_BUILD = FRAMEWORK_ROOT / "tools" / "anu_build.py"
DOCTOR = SKILLS / "anu-doctor" / "check_project.py"
FRAMEWORK = SKILLS / "anu-doctor" / "check_framework.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


M = _load(DOCTOR, "af7_doctor")
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")


def _write(p: Path, obj) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj, indent=2), encoding="utf-8")
    return p


def _registry(proj: Path, series: dict) -> Path:
    return _write(proj / "series_registry.json", {"project": proj.name, "series": series})


def _entry(sid: str, **kw) -> dict:
    e = {"series_id": sid, "name": f"series {sid}", "chapter": 1, "status": "loaded",
         "units": "ratio", "content_type": "time_series", "year_range": [2000, 2001],
         "publish": True, "subseries": {}}
    e.update(kw)
    return e


def _run_one(check: str, proj: Path):
    res = M.Result()
    reg = M.normalize_registry(json.loads((proj / "series_registry.json").read_text(encoding="utf-8")))
    M.CHECKS[check](proj, reg, res)
    return res.checks[check]


def _cli(impl: Path, proj: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(impl), "--project", str(proj), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=ENV, timeout=300)


# ===================================================== CR workstream 1 #1 — the anu/ wrapper
def test_wrapper_json_writes_nothing_and_forwards_flags(tmp_path):
    """EXPECTED-the reference rebuild vs v12.3: the old wrapper wrote Technical/Handoffs/ANU_DOCTOR_RUN_*.json
    into the project on every --json run and dropped --full / --export-root."""
    proj = tmp_path / "proj"
    _registry(proj, {"S001": _entry("S001")})
    before = sorted(p.relative_to(proj).as_posix() for p in proj.rglob("*"))
    r = _cli(WRAPPER, proj, "--check", "P01,P51", "--json", "--export-root", "Outputs/none")
    doc = json.loads(r.stdout)
    assert doc["tool"] == "anu-doctor" and {c["check"] for c in doc["checks"]} == {"P01", "P51"}
    assert doc["export_root"] and doc["export_root"].replace("\\", "/").endswith("Outputs/none")
    after = sorted(p.relative_to(proj).as_posix() for p in proj.rglob("*"))
    assert after == before, "wrapper --json wrote into the project"
    assert not (proj / "Technical" / "Handoffs").exists() and not (proj / "Handoffs").exists()
    # console mode forwards --export-root (printed) and --full
    con = _cli(WRAPPER, proj, "--check", "P51", "--export-root", "Outputs/none", "--full")
    assert "export root:" in con.stdout, con.stdout
    W = _load(WRAPPER, "af7_wrapper")
    args = W.build_parser().parse_args(["--project", "x", "--full", "--json",
                                        "--export-root", "E", "--strict"])
    fwd = W.build_forwarded(args)
    assert fwd[:2] == ["--project", "x"] and "--full" in fwd and "--json" in fwd
    assert fwd[fwd.index("--export-root") + 1] == "E" and "--strict" in fwd


def test_wrapper_json_out_is_the_only_write(tmp_path):
    proj = tmp_path / "proj"
    _registry(proj, {"S001": _entry("S001")})
    out = tmp_path / "runs" / "RUN.json"
    r = _cli(WRAPPER, proj, "--check", "P01", "--json-out", str(out))
    assert out.is_file(), r.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["checks"][0]["check"] == "P01"
    assert json.loads(r.stdout)["tool"] == "anu-doctor"
    assert not (proj / "Technical").exists()


# ===================================================== change request 4.1 — report gate fold
G = _load(SKILLS / "anu-docs" / "scripts" / "report_gate.py", "af7_report_gate")

DEC_TEX = ("\\begin{longtable}{ll}\n\\caption{Decisions}\\\\\n\\hline\n\\endhead\n"
           "D-1 & x \\\\\nD-2 & y \\\\\n\\end{longtable}\n")


def _gate_project(tmp: Path) -> dict:
    p = {"parts": _write(tmp / "_numbers.tex", "\\newcommand{\\Alpha}{1.5}\n"),
         "report": _write(tmp / "report.tex", "Text \\Alpha{} \\cite{keyA,keyB}.\n"),
         "inv": _write(tmp / "DECISION_INVENTORY.csv", "decision_id,actor\nD-1,a\nD-2,b\n"),
         "dec": _write(tmp / "_decision_tables.tex", DEC_TEX),
         "cit": _write(tmp / "CITATION_REGISTRY.json", {"citations": {"keyA": {}}})}
    return p


def _gate_argv(p: dict, out: Path, *extra: str) -> list[str]:
    return ["--parts", str(p["parts"]), "--report-tex", str(p["report"]), "--inventory",
            str(p["inv"]), "--decision-tex", str(p["dec"]), "--citations", str(p["cit"]),
            "--out", str(out), *extra]


def test_report_gate_carries_decision_rows_and_cite_resolution(tmp_path, capsys):
    """EXPECTED-the reference rebuild: an unresolved \\cite key and a missing decision row FAIL the one gate."""
    p = _gate_project(tmp_path)
    out = tmp_path / "GATE_REPORT.json"
    assert G.main(_gate_argv(p, out)) == 1                      # keyB unresolved
    line = capsys.readouterr().out
    assert "overall=FAIL" in line and "cite_keys_resolved=1/2" in line
    assert "decision_rows=2/2" in line
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["bibliography"]["unresolved_keys"] == ["keyB"]
    assert G.main(_gate_argv(p, out, "--allow-cite", "keyB")) == 0   # repaired
    assert "overall=PASS" in capsys.readouterr().out
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert {"inventory", "decision_tex", "citations"} <= set(rep["artifact_identity"])
    p["inv"].write_text("decision_id,actor\nD-1,a\nD-2,b\nD-3,c\n", encoding="utf-8")
    assert G.main(_gate_argv(p, out, "--allow-cite", "keyB")) == 1
    assert "decision_rows=2/3" in capsys.readouterr().out


def test_report_gate_without_the_new_flags_is_unchanged(tmp_path, capsys):
    p = _gate_project(tmp_path)
    out = tmp_path / "G.json"
    assert G.main(["--parts", str(p["parts"]), "--report-tex", str(p["report"]),
                   "--out", str(out)]) == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["decision_tables"]["status"] == "not-checked"
    assert rep["bibliography"]["status"] == "not-checked"
    assert set(rep["artifact_identity"]) == {"parts", "facts", "pdf", "report_tex:report.tex"}


def test_gate_tables_bib_is_a_thin_caller():
    src = (SKILLS / "anu-build" / "family_cycle" / "gate_tables_bib.py").read_text(encoding="utf-8")
    assert "report_gate.py" in src and "def count_rendered_rows" not in src
    assert "def bibliography" not in src and "def decision_tables" not in src


# ===================================================== change request 4.2 — anu_build wrapper + D22
def test_anu_build_step_log_goes_through_the_cascade_writer(tmp_path, capsys):
    """EXPECTED-the reference rebuild vs v12.3: ids were caller-built `build-advance-<UTC>` (two calls in the
    same second collided) and the append was unguarded."""
    B = _load(ANU_BUILD, "af7_anu_build")
    proj = tmp_path / "proj"
    _write(proj / "Technical" / "PIPELINE_STATE.json",
           {"stages": {"stage_0": {"label": "Setup", "status": "not_started"}},
            "current_stage": 0})
    assert B.main(["--project", str(proj), "advance"]) == 0
    assert B.main(["--project", str(proj), "advance"]) == 0
    lines = [json.loads(x) for x in (proj / "Technical" / "Build" / "STEP_LOG.jsonl")
             .read_text(encoding="utf-8").splitlines() if x.strip()]
    assert [x["step_id"] for x in lines] == ["STEP-000001", "STEP-000002"]
    assert all(x["step_ref"].startswith("build-advance-") for x in lines)
    assert not (proj / "Technical" / "Build" / "STEP_LOG.jsonl.lock").exists()
    assert B.ANU_DOCTOR_PATH == SKILLS / "anu-doctor" / "check_project.py"
    assert B.SKILL_IMPL == SKILLS / "anu-build" / "build.py"


F = _load(FRAMEWORK, "af7_framework")


def _fake_fw_root(tmp: Path, anu_build_body: str) -> Path:
    impl = _write(tmp / "skills" / "x" / "impl.py", "pass\n")
    assert impl.is_file()
    head = ('SKILL_IMPL = (\n    Path(__file__).resolve().parent.parent\n'
            '    / "skills" / "x" / "impl.py"\n)\n')
    for name in ("check_project.py", "check_framework.py"):
        _write(tmp / "tools" / name, "from pathlib import Path\n" + head)
    _write(tmp / "tools" / "anu_build.py", "from pathlib import Path\n" + head + anu_build_body)
    return tmp


def _d22(fw_root: Path) -> dict:
    rep = F.Report()
    F.check_d22(rep, fw_root)
    return {r["detail"].split(":")[0].replace("tools/", ""): r for r in rep.results}


def test_D22_covers_anu_build_and_its_step_log_writer(tmp_path):
    red = _d22(_fake_fw_root(tmp_path / "red", 'def w(p):\n    with open(p, "a") as f:' '\n'
                                              '        f.write("x")\n'))
    assert set(red) == {"check_project.py", "check_framework.py", "anu_build.py"}
    assert red["anu_build.py"]["ok"] is False and "append mode" in red["anu_build.py"]["detail"]
    absr = _d22(_fake_fw_root(tmp_path / "abs", 'P = Path("D:' + '/Somewhere/x.py")\n'))
    assert absr["anu_build.py"]["ok"] is False and "drive-letter" in absr["anu_build.py"]["detail"]
    green = _d22(_fake_fw_root(tmp_path / "green", "# open(p, 'a') in a comment is fine\n"))
    assert all(r["ok"] for r in green.values()), green


# ===================================================== change request 4.5 — replay base_dir
R = _load(SKILLS / "anu-replicator" / "cleanroom_replay.py", "af7_replay")
REPLAY_FIX = HERE / "fixtures" / "v12_4" / "af5" / "replay_project"


def test_replay_honours_source_requests_base_dir(tmp_path):
    """EXPECTED-the reference rebuild vs v12.3: family-relative paths failed `declared file missing: input.csv`."""
    proj = tmp_path / "replay_project"
    shutil.copytree(REPLAY_FIX, proj)
    req = proj / "spec" / "SOURCE_REQUESTS.json"
    data = json.loads(req.read_text(encoding="utf-8"))
    data["base_dir"] = "sources"
    data["sources"][0]["path"] = "input.csv"
    req.write_text(json.dumps(data), encoding="utf-8")
    closure = R.load_spec(proj / "spec" / "REPLAY_SPEC.json")
    rels = {d["relative_path"]: d["role"] for d in closure["declared"]}
    assert rels.get("sources/input.csv") == "declared_source"
    data["base_dir"] = "../elsewhere"
    req.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(R.ReplayError):
        R.load_spec(proj / "spec" / "REPLAY_SPEC.json")


# ===================================================== change request 4.6 — census --root
CENSUS = _load(SKILLS / "anu-extension" / "scripts" / "census_arms.py", "af7_census")


def test_census_root_writes_project_relative_source_path(tmp_path):
    proj = tmp_path / "proj"
    reg = _write(proj / "MOD" / "series_registry.json",
                 {"series": {"S001": {"subseries": {"S001-A": {"period": [2000, 2001]}}}}})
    _write(proj / "MOD" / "chopped" / "S001.csv", "Year,S001-A\n2000,1\n2001,2\n")
    for root, want in ((None, None), (proj, "MOD/chopped/S001.csv")):
        out = tmp_path / f"census_{'rel' if root else 'abs'}.csv"
        argv = ["--registries", str(reg), "--all", "--out", str(out)]
        if root:
            argv += ["--root", str(proj)]
        assert CENSUS.main(argv) == 0
        rows = list(csv.DictReader(out.open(encoding="utf-8", newline="")))
        sp = rows[0]["source_path"]
        if want is None:
            assert Path(sp).is_absolute()          # unchanged default
        else:
            assert sp == want                        # EXPECTED-the reference rebuild vs v12.3 (absolute)


# ===================================================== workstream 2 #2 — seeded register vs P56
DIVREG = _load(SKILLS / "anu-extension" / "generate_divergence_register.py", "af7_divreg")


def test_seeded_divergence_register_passes_P56(tmp_path):
    """EXPECTED-the reference rebuild vs v12.3: seeded entries had no id and status PENDING_AGENT_COMPLETION."""
    proj = tmp_path / "proj"
    series = {"S001": _entry("S001", proxy=True, proxy_justification="x",
                             extension={"api": "FRED"})}
    _registry(proj, series)
    reg = json.loads((proj / "series_registry.json").read_text(encoding="utf-8"))
    register = DIVREG.build_register(proj, reg, "proj")
    assert register["divergences"] and all(
        d["id"] == d["adr_id"] and d["status"] == "pending" for d in register["divergences"])
    _write(proj / "DIVERGENCE_REGISTER.json", register)
    rec = _run_one("P56", proj)
    assert rec["ok"], rec
    for d in register["divergences"]:
        d.pop("id"), d.pop("status")
    _write(proj / "DIVERGENCE_REGISTER.json", register)
    assert not _run_one("P56", proj)["ok"]


# ===================================================== workstream 5 #2 — version stamps
PUB = _load(SKILLS / "anu-publish" / "generate_publish_package.py", "af7_publish")
ARC = _load(SKILLS / "anu-archive" / "generate_archive_package.py", "af7_archive")


def _release() -> str:
    for line in (FRAMEWORK_ROOT / "tools" / "VERSION.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("ANU_FRAMEWORK_VERSION="):
            return "Anu Framework " + line.split("=", 1)[1].strip()
    raise AssertionError("no ANU_FRAMEWORK_VERSION")


def test_publish_and_archive_stamp_the_release_of_record(tmp_path):
    """EXPECTED-the reference rebuild vs v12.3: both generators hard-coded 'Anu Framework v12.2'."""
    want = _release()
    exp = tmp_path / "export"
    _write(exp / "data" / "x.csv", "a\n1\n")
    assert PUB.write_manifest(exp, {}, "1.0.0", "web")["framework_version"] == want
    PUB.write_readme(exp, {}, "1.0.0", "data-only", 1)
    assert f"**Framework:** {want}" in (exp / "README.md").read_text(encoding="utf-8")
    arc = tmp_path / "archive"
    _write(arc / "data" / "x.csv", "a\n1\n")
    assert ARC._write_manifest(arc, tmp_path, {}, "1.0")["framework_version"] == want
    ARC._write_readme(arc, {}, "1.0")
    assert f"**Framework:** {want}" in (arc / "README.md").read_text(encoding="utf-8")
    for mod in (PUB, ARC):
        assert mod.framework_version_label(tmp_path / "missing.txt") == "Anu Framework"
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "v12.2" not in src


# ===================================================== workstream 5 #4a — P51(d)
def _export_with_subseries(tmp: Path, ship_hidden: bool) -> Path:
    proj = tmp / "proj"
    subs = {"D001-A": {"name": "a", "period": [1990, 1991], "units": "x"},
            "D001-H": {"name": "h", "period": [1990, 1991], "units": "x", "publish": False}}
    _registry(proj, {"D001": _entry("D001", subseries=subs)})
    exp = proj / "Outputs" / "proj_Web_v1.0.0"
    cols = "year,D001-A" + (",D001-H" if ship_hidden else "")
    vals = "1.0" + (",2.0" if ship_hidden else "")
    _write(exp / "chopped" / "D001.csv", f"{cols}\n1990,{vals}\n1991,{vals}\n")
    dict_rows = "series_id,subseries_id\nD001,\nD001,D001-A\n" + ("D001,D001-H\n" if ship_hidden else "")
    _write(exp / "data_dictionary.csv", dict_rows)
    return proj


def test_P51_subseries_clause_expected_red(tmp_path):
    red = _run_one("P51", _export_with_subseries(tmp_path / "red", True))
    assert red["severity"] == "FAIL" and not red["ok"], red
    joined = " | ".join(red["items"])
    assert "publish:false subseries column(s) ['D001-H']" in joined
    assert "data_dictionary.csv lists publish:false subseries ['D001-H']" in joined
    green = _run_one("P51", _export_with_subseries(tmp_path / "green", False))
    assert not any("subseries" in i for i in green["items"]), green


# ===================================================== change request 6.4 — anchor_class in P40 / P40b
def _anchor_project(tmp: Path, validation: dict) -> Path:
    proj = tmp / "proj"
    _registry(proj, {"S001": _entry("S001", validation=validation)})
    _write(proj / "code" / "L01_loaders" / "L01_S001.py", 'SRC = "inputs/src.csv"\n')
    _write(proj / "code" / "V03_validators" / "V03_S001.py",
           'import sys\nREF = "inputs/src.csv"\nsys.exit(0)\n')
    return proj


def test_P40_tautological_anchor_is_not_independent(tmp_path):
    """EXPECTED-the reference rebuild vs v12.3: any registry anchor block exempted the round-trip."""
    anchors = {"independent_anchors": [{"year": 2000, "value": 1.0}]}
    green = _run_one("P40", _anchor_project(tmp_path / "g", dict(anchors)))
    assert green["ok"], green
    red = _run_one("P40", _anchor_project(tmp_path / "r", dict(anchors, anchor_class="tautological")))
    assert not red["ok"] and "tautological is not independent" in " ".join(red["items"])
    honest = _run_one("P40", _anchor_project(tmp_path / "h", {"anchor_class": "none__no_table"}))
    assert honest["ok"], honest


def test_P40b_anchor_class_alignment(tmp_path):
    base = _run_one("P40b", _anchor_project(tmp_path / "base", {}))
    assert not base["ok"] and base["severity"] == "WARN"          # undeclared -> WARN
    none_ = _run_one("P40b", _anchor_project(tmp_path / "none", {"anchor_class": "none_registered"}))
    assert none_["ok"] and any("(NOTE)" in i and "none_registered" in i for i in none_["items"])
    taut = _run_one("P40b", _anchor_project(tmp_path / "taut", {
        "anchor_class": "tautological",
        "independent_anchor_census": {"status": "no_printed_anchor_available"}}))
    assert not taut["ok"], taut                                     # never a NOTE downgrade
    bogus = _run_one("P40b", _anchor_project(tmp_path / "bogus", {"anchor_class": "bogus"}))
    assert any("anchor_class 'bogus'" in i for i in bogus["items"]), bogus
    hyph = _run_one("P40b", _anchor_project(tmp_path / "hy", {"anchor_class": "printed-independent"}))
    assert not any("anchor_class" in i for i in hyph["items"]), hyph


# ===================================================== change request 6.3 — P59 research quote contract
def _research_project(tmp: Path, entries: list[dict]) -> Path:
    proj = tmp
    _registry(proj, {"S001": _entry("S001")})
    _write(proj / "research" / "S001_research.json", {"series_id": "S001", "entries": entries})
    return proj


def test_P59_research_quote_contract_expected_red(tmp_path):
    red = _research_project(tmp_path / "red", [
        {"entry_id": "E1", "quote": "the rate fell", "confidence": "paraphrase"},
        {"entry_id": "E2", "quote": "", "confidence": "exact_quote"}])
    green = _research_project(tmp_path / "green", [
        {"entry_id": "E1", "paraphrase": "the rate fell", "confidence": "paraphrase"},
        {"entry_id": "E2", "quote": "Profit rates fell.", "confidence": "exact_quote",
         "verbatim_check": True, "verifier": "r2", "locator": "p.12",
         "checked_utc": "2026-09-23T10:00:00Z"}])
    for proj, sev in ((red, "FAIL"), (green, "PASS")):
        con = _cli(DOCTOR, proj, "--check", "P59")
        line = next(ln for ln in con.stdout.splitlines() if ln.startswith("  P59 "))
        assert f"[{sev}]" in line, con.stdout
        row = json.loads(_cli(DOCTOR, proj, "--check", "P59", "--json").stdout)["checks"][0]
        assert row["check"] == "P59" and row["status"] == sev, row
        if sev == "FAIL":
            assert any("RQ1 E1" in i for i in row["items"])
            assert any(i.startswith("(WARN)") and "RQ4 E2" in i for i in row["items"])
        else:
            assert row["items"] == []
    empty = tmp_path / "none"
    _registry(empty, {"S001": _entry("S001")})
    assert "not applicable" in _run_one("P59", empty)["detail"]


# ===================================================== workstream 1 #4 / workstream 2 #4 — V03 template evidence
SCAFFOLD = _load(SKILLS / "anu-scaffold" / "generate.py", "af7_scaffold")


def _scaffolded_v03(tmp: Path, template: str, n_pass: int, n_missing: int) -> Path:
    mod = tmp / "MOD"
    _write(mod / "code" / "utils" / "__init__.py", "")
    _write(mod / "code" / "utils" / "paths.py",
           "from pathlib import Path\nDATA_FINAL = Path(__file__).resolve().parents[2] / 'data'\n")
    _write(mod / "code" / "utils" / "series.py",
           "class BenchmarkValidator:\n    def __init__(self, **kw):\n        pass\n"
           "    def run(self, path):\n"
           f"        return {{'status': 'PASS', 'n_pass': {n_pass}, 'n_fail': 0, 'n_missing': {n_missing}}}\n")
    ctx = {"sid": "S001", "name": "x", "tolerance_class": "tight", "benchmarks_dict": "{}",
           "first_subseries": "S001-A"}
    text = SCAFFOLD.render(SKILLS / "anu-scaffold" / "templates" / template, ctx)
    assert "<MISSING:" not in text
    return _write(mod / "code" / "V03_validators" / "V03_S001.py", text)


@pytest.mark.parametrize("template", ["V03_direct_column.py.j2", "V03_derived.py.j2"])
def test_v03_template_writes_scoped_evidence_and_refuses_empty_pass(tmp_path, template):
    """EXPECTED-the reference rebuild vs v12.3: no per-series evidence file; a PASS with 0 benchmarks exercised
    exited 0 (the P53 finding)."""
    for n_pass, n_missing, rc, verdict in ((2, 0, 0, "PASS"), (0, 0, 1, "FAIL"), (2, 1, 1, "FAIL")):
        case = tmp_path / f"c{n_pass}{n_missing}"
        v03 = _scaffolded_v03(case, template, n_pass, n_missing)
        r = subprocess.run([sys.executable, "-B", str(v03)], capture_output=True, text=True,
                           env=ENV, timeout=120)
        assert r.returncode == rc, r.stdout + r.stderr
        ev = json.loads((case / "MOD" / "validation" / "S001.json").read_text(encoding="utf-8"))
        assert ev["verdict"] == verdict and ev["generated_at"].endswith("Z")


# ===================================================== change request RV2-009 — P07 / P08 tombstone exemption
def _tombstone_project(tmp: Path, publish: bool) -> Path:
    proj = tmp
    _registry(proj, {
        "S001": _entry("S001"),
        "XS1001": _entry("XS1001", status="data_unavailable", publish=publish)})
    _write(proj / "data" / "intermediate" / "validation" / "S001.json", {"verdict": "PASS"})
    _write(proj / "PROVENANCE_INDEX.json",
           {"series": {"S001": {"dpr": "docs/S001_DPR.md", "loader": "L01_S001"}}})
    return proj


def test_P07_P08_exempt_unpublished_data_unavailable(tmp_path):
    """EXPECTED-the reference rebuild vs v12.3: a data_unavailable + publish:false series raised P07/P08 WARN
    (the reference rebuild module-A XS1001, review row RV2-009); a publish:true one must still fire."""
    exempt = _tombstone_project(tmp_path / "exempt", publish=False)
    fires = _tombstone_project(tmp_path / "fires", publish=True)
    for check in ("P07", "P08"):
        e = _run_one(check, exempt)
        assert e["ok"] and "1 data_unavailable/retired publish:false series exempt" in e["detail"], e
        f = _run_one(check, fires)
        assert not f["ok"] and f["severity"] == "WARN" and f["items"] == ["XS1001"], f
    for proj, want in ((exempt, "[PASS]"), (fires, "[WARN]")):
        con = _cli(DOCTOR, proj, "--check", "P07,P08")
        for check in ("P07", "P08"):
            line = next(ln for ln in con.stdout.splitlines() if ln.startswith(f"  {check} "))
            assert want in line, con.stdout
        rows = json.loads(_cli(DOCTOR, proj, "--check", "P07,P08", "--json").stdout)["checks"]
        assert {r["status"] for r in rows} == {want.strip("[]")}, rows


# ===================================================== workstream 2 #5 — chopped conflicting duplicates
CHOPPED = _load(SKILLS / "anu-chopped" / "scripts" / "validate_chopped.py", "af7_chopped")


def test_chopped_validator_fails_conflicting_duplicates_and_accepts_arms(tmp_path):
    """EXPECTED-the reference rebuild vs v12.3: a repeated year with a different value passed (last-wins),
    and a legal multi-arm column (S001-A-CUR) failed V4."""
    head = ",book arm,current arm\nYear,S001-A,S001-A-CUR\n"
    ok = _write(tmp_path / "ok.csv", head + "2000,1,2\n2001,1.5,nan\n2001,1.5,\n")
    bad = _write(tmp_path / "bad.csv", head + "2000,1,2\n2000,1,3\n")
    assert CHOPPED.validate_file(ok)[0] is True, CHOPPED.validate_file(ok)
    passed, results, failures = CHOPPED.validate_file(bad)
    assert not passed and results["V14"] is False and results["V4"] is True
    assert any("S001-A-CUR:2000 (2 vs 3)" in f for f in failures), failures


# ===================================================== change request 4.4 / workstream 5 #3 — smoke list
def test_generator_smoke_list_covers_replay_and_build():
    T = _load(FRAMEWORK_ROOT / "tests" / "test_generators.py", "af7_test_generators")
    assert T.SCRIPTS.get("anu-replicator") == "cleanroom_replay.py"
    assert T.SCRIPTS.get("anu-build") == "build.py"
