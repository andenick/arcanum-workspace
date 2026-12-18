#!/usr/bin/env python3
"""Self-tests for anu-doctor framework check D20 (Anu v12.3, item F7).

D20 enforces the replication-package contract in
`docs/ANU_PACKAGE_SCHEMA.md` (schema 1.1) over every
`<repo>/anu/series_registry.json` in the estate.  These tests build a synthetic
estate in `tmp_path` — nothing on the real package or project trees is read or
written — and exercise:

  1. a conforming 1.1 package                        -> every predicate PASS
  2. an id the source registry does not publish      -> D20.c FAIL
  3. a README claiming N+1 series                    -> D20.b FAIL
  4. a series with no `units`                        -> D20.e FAIL
  5. `rights.redistribution: "no"`                   -> D20.f FAIL
  6. the same defects on a legacy 1.0 package        -> aggregated WARN, no FAIL
                                                        (FAILs under --d20-strict)
  7. anu-publish/generate_package_registry.py        -> round-trip `--check`
                                                        exits 0, exits 1 after an edit

Run:  pytest tools/tests/test_framework_d20.py
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]          # <workspace>/
SKILL_IMPL = (REPO_ROOT / "skills"
              / "anu-doctor" / "check_framework.py")
GENERATOR = (REPO_ROOT / "skills"
             / "anu-publish" / "generate_package_registry.py")


def _load_mod():
    spec = importlib.util.spec_from_file_location("adcf", SKILL_IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load_mod()

PKG = "fixturepkg"


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _series(sid: str, **over) -> dict:
    e = {
        "series_id": sid,
        "title": f"Fixture series {sid}",
        "description": "synthetic",
        "publish": True,
        "units": "percent",
        "frequency": "annual",
        "source": {"name": "Fixture Agency", "url": "https://example.invalid/",
                   "retrieved": "2026-01-01", "license": "CC BY 4.0"},
        "rights": {"license": "CC BY 4.0", "redistribution": "yes",
                   "attribution_required": True, "notes": None},
        "construction": {"method": "direct", "scripts": ["scripts/L01_load.py"],
                         "transformations": []},
        "coverage": {"start": 2000, "end": 2020},
        "quality": {"status": "verified", "notes": None},
    }
    e.update(over)
    return e


def build_estate(tmp_path: Path, *, schema_version: str = "1.1",
                 series: list[dict] | None = None,
                 readme_count: int | None = None,
                 source_ids: dict[str, bool] | None = None,
                 with_generator: bool = True) -> tuple[Path, Path]:
    """Create <estate>/packages/... package + <estate>/sources/... source registry.

    Returns (estate_root, anu_dir).  `source_ids` maps series id -> publish flag.
    """
    estate = tmp_path / "estate"
    repo = estate / "packages" / PKG
    anu = repo / "anu"
    series = series if series is not None else [_series("D001"), _series("D002")]

    registry = {
        "schema_version": schema_version,
        "project": PKG,
        "generated_at": "2026-09-05T00:00:00Z",
        "generator": "anu/scripts/build_registry.py" if with_generator else None,
        "source_registry": None,
        "series_count": len(series),
        "series": series,
    }
    registry = {k: v for k, v in registry.items() if v is not None}
    _write(anu / "series_registry.json", json.dumps(registry, indent=1))

    n = len(series) if readme_count is None else readme_count
    _write(anu / "README.md", f"# {PKG}\n\nThis package ships {n} series.\n")
    _write(anu / "scripts" / "L01_load.py", "# fixture loader\n")
    if with_generator:
        # A generator that honours `--check` and reports no drift.
        _write(anu / "scripts" / "build_registry.py",
               "import sys\nsys.exit(0)\n")

    if source_ids is None:
        source_ids = {s["series_id"]: True for s in series}
    src = {
        "version": "2.3.0",
        "project": PKG,
        "series": {sid: {"id": sid, "name": f"Fixture {sid}", "units": "percent",
                         "year_range": [2000, 2020], "status": "validated",
                         "publish": pub, "construction": "direct"}
                   for sid, pub in source_ids.items()},
    }
    _write(estate / "source" / PKG / "Technical" / "series_registry.json",
           json.dumps(src, indent=1))
    return estate, anu


def _patch_estate(monkeypatch, estate: Path) -> None:
    monkeypatch.setattr(M, "PACKAGE_ROOTS",
                        [estate / "packages",
                         estate / "source"])
    monkeypatch.setattr(M, "write_d20_report", lambda rows: [])


def _evaluate(monkeypatch, estate: Path, anu: Path) -> dict:
    _patch_estate(monkeypatch, estate)
    return M.evaluate_package(PKG, anu)


# --------------------------------------------------------------------------- 1
def test_conforming_11_package_passes_every_predicate(tmp_path, monkeypatch):
    estate, anu = build_estate(tmp_path)
    row = _evaluate(monkeypatch, estate, anu)
    for k in "abcdef":
        assert row[f"verdict_{k}"].startswith("PASS"), (k, row[f"verdict_{k}"])
    assert row["resolves"].startswith("convention"), row["resolves"]
    assert row["ids_not_in_source"] == 0 and row["source_publish_not_in_pkg"] == 0


# --------------------------------------------------------------------------- 2
def test_extra_package_id_fails_d20c(tmp_path, monkeypatch):
    estate, anu = build_estate(
        tmp_path,
        series=[_series("D001"), _series("D002"), _series("D999")],
        source_ids={"D001": True, "D002": True})
    row = _evaluate(monkeypatch, estate, anu)
    assert row["verdict_c"].startswith("FAIL"), row["verdict_c"]
    assert "D999" in row["verdict_c"]
    assert row["ids_not_in_source"] == 1
    # the other predicates stay clean
    assert row["verdict_a"].startswith("PASS") and row["verdict_e"].startswith("PASS")


def test_unpublished_source_id_missing_from_package_fails_d20c(tmp_path, monkeypatch):
    estate, anu = build_estate(
        tmp_path, series=[_series("D001")],
        source_ids={"D001": True, "D002": True})
    row = _evaluate(monkeypatch, estate, anu)
    assert row["verdict_c"].startswith("FAIL")
    assert row["source_publish_not_in_pkg"] == 1


# --------------------------------------------------------------------------- 3
def test_readme_count_mismatch_fails_d20b(tmp_path, monkeypatch):
    estate, anu = build_estate(tmp_path, readme_count=3)   # len(series) == 2
    row = _evaluate(monkeypatch, estate, anu)
    assert row["verdict_b"].startswith("FAIL"), row["verdict_b"]
    assert "says 3" in row["verdict_b"]
    assert row["readme_count"] == 3


# --------------------------------------------------------------------------- 4
def test_missing_units_fails_d20e(tmp_path, monkeypatch):
    estate, anu = build_estate(
        tmp_path, series=[_series("D001"), _series("D002", units="")])
    row = _evaluate(monkeypatch, estate, anu)
    assert row["verdict_e"].startswith("FAIL"), row["verdict_e"]
    assert row["units_missing"] == 1
    assert row["verdict_f"].startswith("PASS")


def test_unparsable_coverage_and_bad_status_fail_d20e(tmp_path, monkeypatch):
    estate, anu = build_estate(
        tmp_path,
        series=[_series("D001", coverage={}),
                _series("D002", quality={"status": "known_issues", "notes": "x"})])
    row = _evaluate(monkeypatch, estate, anu)
    assert row["coverage_unparsable"] == 1
    assert "vocabulary" in row["verdict_e"]


# --------------------------------------------------------------------------- 5
def test_redistribution_no_fails_d20f(tmp_path, monkeypatch):
    bad = _series("D002")
    bad["rights"] = {"license": "proprietary", "redistribution": "no",
                     "attribution_required": True, "notes": "vendor licence"}
    estate, anu = build_estate(tmp_path, series=[_series("D001"), bad])
    row = _evaluate(monkeypatch, estate, anu)
    assert row["verdict_f"].startswith("FAIL"), row["verdict_f"]
    assert row["redistribution_no"] == 1
    assert "D002" in row["verdict_f"]


def test_missing_rights_fails_d20f_on_11(tmp_path, monkeypatch):
    bare = _series("D002")
    del bare["rights"]
    estate, anu = build_estate(tmp_path, series=[_series("D001"), bare])
    row = _evaluate(monkeypatch, estate, anu)
    assert row["verdict_f"].startswith("FAIL")
    assert row["rights_missing"] == 1


# --------------------------------------------------------------------------- 6
def _defective_series() -> list[dict]:
    bad = _series("D002", units="")
    bad["rights"] = {"license": "proprietary", "redistribution": "no",
                     "attribution_required": True, "notes": "vendor licence"}
    return [_series("D001"), bad, _series("D999")]


def test_legacy_10_defects_aggregate_to_one_warn(tmp_path, monkeypatch):
    estate, anu = build_estate(tmp_path, schema_version="1.0",
                               series=_defective_series(), readme_count=99,
                               source_ids={"D001": True, "D002": True},
                               with_generator=False)
    _patch_estate(monkeypatch, estate)
    rep = M.Report()
    rows = M.check_d20(rep, strict=False)
    assert len(rows) == 1 and rows[0]["_legacy"] is True
    # every predicate is still evaluated and recorded in the report row
    assert rows[0]["verdict_b"].startswith("FAIL")
    assert rows[0]["verdict_c"].startswith("FAIL")
    assert rows[0]["verdict_e"].startswith("FAIL")
    assert rows[0]["verdict_f"].startswith("FAIL")
    # ... but the console sees one aggregated WARN and no FAIL
    assert rep.fails() == [], rep.fails()
    warns = rep.warns()
    assert len(warns) == 1, warns
    assert "legacy (1.0) packages not yet on schema 1.1" in warns[0]["detail"]
    assert "D20_ESTATE_REPORT.csv" in warns[0]["detail"]


def test_legacy_10_defects_fail_under_strict(tmp_path, monkeypatch):
    estate, anu = build_estate(tmp_path, schema_version="1.0",
                               series=_defective_series(), readme_count=99,
                               source_ids={"D001": True, "D002": True},
                               with_generator=False)
    _patch_estate(monkeypatch, estate)
    rep = M.Report()
    M.check_d20(rep, strict=True)
    failed = {r["detail"].split()[1] for r in rep.fails()}     # "pkg: D20.x ..."
    assert {"D20.b", "D20.c", "D20.e", "D20.f"} <= failed, failed
    # the aggregated legacy WARN is a non-strict device only
    assert not any("legacy (1.0) packages" in r["detail"] for r in rep.warns())


def test_legacy_unparseable_registry_still_fails_non_strict(tmp_path, monkeypatch):
    estate, anu = build_estate(tmp_path, schema_version="1.0", with_generator=False)
    (anu / "series_registry.json").write_text("{ not json", encoding="utf-8")
    _patch_estate(monkeypatch, estate)
    rep = M.Report()
    M.check_d20(rep, strict=False)
    assert len(rep.fails()) == 1, rep.results
    assert "D20.a" in rep.fails()[0]["detail"]


def test_legacy_duplicate_ids_fail_non_strict(tmp_path, monkeypatch):
    estate, anu = build_estate(tmp_path, schema_version="1.0", with_generator=False,
                               series=[_series("D001"), _series("D001")],
                               source_ids={"D001": True})
    _patch_estate(monkeypatch, estate)
    rep = M.Report()
    M.check_d20(rep, strict=False)
    assert any("duplicate series_id" in r["detail"] for r in rep.fails()), rep.fails()


# --------------------------------------------------------------------------- 7
def _run_generator(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GENERATOR), *args],
                          capture_output=True, text=True, errors="replace")


def _dialect_a_project(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    reg = {
        "version": "2.3.0",
        "project": "fixtureproj",
        "series": {
            "D001": {"id": "D001", "display_name": "First series", "units": "ratio",
                     "year_range": [1948, 1989], "status": "validated",
                     "construction": "direct", "source": "Fixture Agency",
                     "license": "CC BY 4.0", "publish": True},
            "D002": {"id": "D002", "display_name": "Second series", "units": "percent",
                     "year_range": [1960, 2024], "status": "partial",
                     "construction": "formula", "source": "Fixture Agency",
                     "publish": True},
            "D003": {"id": "D003", "display_name": "Withheld", "units": "percent",
                     "year_range": [1960, 2024], "status": "loaded",
                     "publish": False},
            "D004": {"id": "D004", "display_name": "Gone", "units": "percent",
                     "year_range": [1960, 2024], "status": "data_unavailable",
                     "publish": False},
        },
    }
    _write(proj / "series_registry.json", json.dumps(reg, indent=1))
    return proj


def test_generator_roundtrip_check_exits_zero_then_one(tmp_path):
    proj = _dialect_a_project(tmp_path)
    out = tmp_path / "pkg" / "anu" / "series_registry.json"

    r = _run_generator("--project", str(proj), "--out", str(out))
    assert r.returncode == 0, r.stderr
    reg = json.loads(out.read_text(encoding="utf-8"))
    assert reg["schema_version"] == "1.1"
    assert reg["series_count"] == 3                     # D003 (publish:false) dropped
    ids = [s["series_id"] for s in reg["series"]]
    assert ids == ["D001", "D002", "D004"], ids
    tomb = [s for s in reg["series"] if s["series_id"] == "D004"][0]
    assert tomb["publish"] is False
    assert tomb["quality"]["status"] == "data_unavailable"
    assert reg["series"][0]["quality"]["status"] == "verified"      # validated ->
    assert reg["series"][1]["quality"]["status"] == "provisional"   # partial   ->
    assert reg["series"][0]["coverage"] == {"start": 1948, "end": 1989}
    assert reg["series"][0]["rights"]["license"] == "CC BY 4.0"
    assert reg["series"][1]["rights"]["notes"] == "no licence recorded in source registry"

    r = _run_generator("--project", str(proj), "--out", str(out), "--check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CHECK OK" in r.stdout

    edited = json.loads(out.read_text(encoding="utf-8"))
    edited["series"][0]["units"] = "tampered"
    out.write_text(json.dumps(edited, indent=1, ensure_ascii=False), encoding="utf-8")
    r = _run_generator("--project", str(proj), "--out", str(out), "--check")
    assert r.returncode == 1, r.stdout
    assert "CHECK FAIL" in r.stdout and "D001.units" in r.stdout


def test_generator_reads_dialect_b_arrays(tmp_path):
    proj = tmp_path / "projb"
    reg = {"version": "2.3.0", "project": "fixtureb",
           "series": [
               {"sid": "D001", "display_name": "A", "units": "index",
                "start_year": 1889, "end_year": 1955, "status": "loaded",
                "publish": True, "frequency": "annual"},
               {"sid": "D002", "display_name": "B", "units": "index",
                "start_year": 1900, "end_year": 2000, "status": "loaded",
                "publish": False},
           ]}
    _write(proj / "series_registry.json", json.dumps(reg, indent=1))
    out = tmp_path / "pkgb" / "anu" / "series_registry.json"
    r = _run_generator("--project", str(proj), "--out", str(out),
                       "--source-registry-label", "<project>/series_registry.json")
    assert r.returncode == 0, r.stderr
    got = json.loads(out.read_text(encoding="utf-8"))
    assert got["series_count"] == 1
    assert got["source_registry"] == "<project>/series_registry.json"
    assert got["series"][0]["coverage"] == {"start": 1889, "end": 1955}
    assert got["series"][0]["frequency"] == "annual"


def test_generator_check_is_deterministic_and_never_writes(tmp_path):
    proj = _dialect_a_project(tmp_path)
    out = tmp_path / "pkg" / "anu" / "series_registry.json"
    assert _run_generator("--project", str(proj), "--out", str(out)).returncode == 0
    before = out.read_bytes()
    assert _run_generator("--project", str(proj), "--out", str(out),
                          "--check").returncode == 0
    assert out.read_bytes() == before


if __name__ == "__main__":                                   # pragma: no cover
    raise SystemExit(subprocess.call([sys.executable, "-m", "pytest", "-q", __file__]))
