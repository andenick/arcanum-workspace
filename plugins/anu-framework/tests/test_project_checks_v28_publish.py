#!/usr/bin/env python3
"""Self-tests for anu-doctor v2.11 publish/claim checks (Anu Framework v12.3, F5).

One expected-the reference rebuild and one expected-GREEN fixture per new check, plus the
publish-side gate:

  * P51 export-parity      — an export shipping an unpublished id AND missing a
                             publish:true id FAILs in both directions; the exact
                             publish:true set PASSes; a manifest declaring
                             ``counts.series = 7`` over 3 shipped files FAILs;
                             a shipped registry copy holding a publish:false
                             non-tombstone FAILs;
  * P50 rights-carried     — a series whose citation carries
                             ``licensing_gate: "USER GATE"`` exported with no
                             rights value FAILs (and is flagged `withhold`);
                             a CC-BY series whose rights reach BOTH the manifest
                             and the data dictionary PASSes;
  * P48 index-claims       — "45/45 certified" over a certification block
                             recording 44 failures FAILs; "45 series" over a
                             45-series registry PASSes; "0 FAIL" with no doctor
                             version/date WARNs; a line carrying a
                             REVIEW-CORRECTION annotation WARNs, never FAILs;
                             a History section is ignored;
  * anu-publish P16/P17    — ``validate_export`` on a tmp web export runs both
                             new gate checks (the reference rebuild and GREEN).

Every fixture is synthetic and lives in pytest's tmp_path — no real project or
export is read or written by this module.

Run:  python -m pytest -q     (cwd: anu)
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

WS = Path(__file__).resolve().parents[1]
DOCTOR_IMPL = (WS / "skills" / "anu-doctor"
               / "check_project.py")
PUBLISH_IMPL = (WS / "skills" / "anu-publish"
                / "generate_publish_package.py")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load(DOCTOR_IMPL, "adcp_v28_publish")
G = _load(PUBLISH_IMPL, "agpp_v28_publish")

NEW_CHECKS = ("P48", "P50", "P51")


# ------------------------------------------------------------------ helpers
def _project(tmp_path: Path, name: str, series: dict, **extra) -> Path:
    proj = tmp_path / name
    proj.mkdir(parents=True, exist_ok=True)
    reg = {"project": name, "series": series}
    reg.update(extra)
    (proj / "series_registry.json").write_text(json.dumps(reg, indent=2),
                                               encoding="utf-8")
    return proj


def _run_one(check: str, proj: Path):
    res = M.Result()
    reg = M.normalize_registry(json.loads(
        (proj / "series_registry.json").read_text(encoding="utf-8")))
    M.CHECKS[check](proj, reg, res)
    return res.checks[check]


def _status(rec) -> str:
    return "PASS" if rec["ok"] else rec["severity"]


def _export(proj: Path, version: str = "1.0.0") -> Path:
    d = proj / "Outputs" / f"{proj.name}_Web_v{version}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _series_csv(export: Path, sub: str, sid: str) -> Path:
    d = export / sub
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{sid}.csv"
    p.write_text("year,value\n1990,1.0\n1991,2.0\n", encoding="utf-8")
    return p


def _dictionary(export: Path, rows: list[dict], cols: list[str]) -> Path:
    p = export / "data_dictionary.csv"
    lines = [",".join(cols)]
    for r in rows:
        lines.append(",".join(str(r.get(c, "")) for c in cols))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _write_json(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    return path


# The parity fixture registry: 3 publish:true, 1 publish:false (loaded),
# 1 publish:false data_unavailable tombstone.
PARITY_SERIES = {
    "D001": {"series_id": "D001", "status": "loaded", "publish": True},
    "D002": {"series_id": "D002", "status": "loaded", "publish": True},
    "D003": {"series_id": "D003", "status": "loaded", "publish": True},
    "D004": {"series_id": "D004", "status": "loaded", "publish": False},
    "D005": {"series_id": "D005", "status": "data_unavailable", "publish": False},
}


# --------------------------------------------------------------- registration
def test_new_checks_are_registered():
    for key in NEW_CHECKS:
        assert key in M.CHECKS, f"{key} missing from CHECKS"
    assert tuple(int(x) for x in M.DOCTOR_VERSION.split(".")) >= (2, 11)


def test_pre_existing_checks_still_registered():
    """F5 must not remove or rename anything the golden baseline depends on."""
    for key in ("P01", "P09", "P23", "P30", "P32b", "P33", "P40", "P43",
                "P45", "P46", "P47", "P49", "P06b", "P29b", "P44", "P09b"):
        assert key in M.CHECKS


# ============================== P51 export parity ==========================
def test_P51_red_both_directions(tmp_path: Path):
    """One unpublished id shipped + one publish:true id missing = FAIL both ways."""
    proj = _project(tmp_path, "ParityRed", PARITY_SERIES)
    exp = _export(proj)
    for sid in ("D001", "D002", "D004", "DX99"):
        _series_csv(exp, "chopped", sid)
    rec = _run_one("P51", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "not publish:true" in joined and "D004" in joined and "DX99" in joined
    assert "not in the export" in joined and "D003" in joined


def test_P51_green_exact_set(tmp_path: Path):
    proj = _project(tmp_path, "ParityGreen", PARITY_SERIES)
    exp = _export(proj)
    for sid in ("D001", "D002", "D003"):
        _series_csv(exp, "chopped", sid)
    rec = _run_one("P51", proj)
    assert _status(rec) == "PASS", rec
    assert "Outputs" in rec["detail"] or "ParityGreen_Web_v1.0.0" in rec["detail"]


def test_P51_red_manifest_counts(tmp_path: Path):
    """A manifest declaring 7 series over 3 shipped files FAILs on the count."""
    proj = _project(tmp_path, "CountsRed", PARITY_SERIES)
    exp = _export(proj)
    for sid in ("D001", "D002", "D003"):
        _series_csv(exp, "chopped", sid)
    _write_json(exp / "WEB_MANIFEST.json", {"counts": {"series": 7}})
    rec = _run_one("P51", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "counts.series declared 7" in joined and "recomputed 3" in joined


def test_P51_red_unfiltered_registry_copy(tmp_path: Path):
    """A shipped registry copy holding a publish:false non-tombstone FAILs."""
    proj = _project(tmp_path, "CopyRed", PARITY_SERIES)
    exp = _export(proj)
    for sid in ("D001", "D002", "D003"):
        _series_csv(exp, "chopped", sid)
    _write_json(exp / "series_registry.json",
                {"project": "CopyRed", "series": PARITY_SERIES})
    rec = _run_one("P51", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "publish:false" in joined and "D004" in joined
    assert "D005" not in joined.split("tombstones")[0], \
        "the data_unavailable tombstone must be exempt"


def test_P51_warns_when_no_export(tmp_path: Path):
    proj = _project(tmp_path, "NoExport", PARITY_SERIES)
    rec = _run_one("P51", proj)
    assert _status(rec) == "WARN", rec
    assert rec["items"] == ["no web export found"]


# ============================== P50 rights carried =========================
RIGHTS_RED_SERIES = {
    "D001": {
        "series_id": "D001", "status": "loaded", "publish": True,
        "citation": {"source": "Author, personal file",
                     "licensing_gate": "USER GATE"},
    },
}

RIGHTS_GREEN_SERIES = {
    "D001": {
        "series_id": "D001", "status": "loaded", "publish": True,
        "license": "CC-BY-4.0",
        "citation": {"source": "World Bank WDI", "license": "CC-BY-4.0"},
    },
}


def test_P50_red_rights_dropped(tmp_path: Path):
    proj = _project(tmp_path, "RightsRed", RIGHTS_RED_SERIES)
    exp = _export(proj)
    _series_csv(exp, "chopped", "D001")
    _dictionary(exp, [{"series_id": "D001", "units": "ratio"}],
                ["series_id", "units"])
    rec = _run_one("P50", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "D001" in joined and "rights" in joined
    assert "withhold" in joined, "USER GATE + shipped must be a withhold finding"


def test_P50_green_rights_carried(tmp_path: Path):
    proj = _project(tmp_path, "RightsGreen", RIGHTS_GREEN_SERIES)
    exp = _export(proj)
    _series_csv(exp, "chopped", "D001")
    _dictionary(exp, [{"series_id": "D001", "license": "CC-BY-4.0"}],
                ["series_id", "license"])
    _write_json(exp / "WEB_MANIFEST.json",
                {"series": [{"series_id": "D001", "rights": "CC-BY-4.0"}]})
    rec = _run_one("P50", proj)
    assert _status(rec) == "PASS", rec


def test_P50_warns_rights_unrecorded_at_registry(tmp_path: Path):
    """Rights text only in a citation, none on the entry => registry-level WARN."""
    proj = _project(tmp_path, "RightsWarn", {
        "D001": {"series_id": "D001", "status": "loaded", "publish": True,
                 "notes": "Crown Copyright, non-commercial use only"},
    })
    rec = _run_one("P50", proj)          # no export at all
    assert _status(rec) == "WARN", rec
    joined = " | ".join(rec["items"])
    assert "no web export found" in joined
    assert "rights unrecorded at registry" in joined


# ================================ P48 index claims =========================
def _claims_project(tmp_path: Path, name: str, n_series: int, readme: str,
                    cert: dict | None = None) -> Path:
    series = {f"D{i:03d}": {"series_id": f"D{i:03d}", "status": "loaded",
                            "publish": True} for i in range(1, n_series + 1)}
    proj = _project(tmp_path, name, series)
    (proj / "README.md").write_text(readme, encoding="utf-8")
    if cert is not None:
        _write_json(proj / "PIPELINE_STATE.json",
                    {"anu_doctor_certification": cert})
    return proj


CERT_44 = {"doctor_version": "2.11", "checks": ["P01"], "failures": 44,
           "warnings": 3, "at": "2026-09-05T00:00:00Z"}
CERT_0 = {"doctor_version": "2.11", "checks": ["P01"], "failures": 0,
          "warnings": 0, "at": "2026-09-05T00:00:00Z"}


def test_P48_red_ratio_claim_contradicted_by_certification(tmp_path: Path):
    proj = _claims_project(
        tmp_path, "ClaimsRed", 45,
        "# ClaimsRed\n\n**Status**: 45/45 certified "
        "(anu-doctor v2.11, 2026-09-05).\n",
        cert=CERT_44)
    rec = _run_one("P48", proj)
    assert _status(rec) == "FAIL", rec
    joined = " | ".join(rec["items"])
    assert "45/45 certified" in joined and "44 failure(s)" in joined


def test_P48_green_series_count_matches(tmp_path: Path):
    proj = _claims_project(
        tmp_path, "ClaimsGreen", 45,
        "# ClaimsGreen\n\nThis module registers 45 series.\n")
    rec = _run_one("P48", proj)
    assert _status(rec) == "PASS", rec


def test_P48_red_series_count_wrong(tmp_path: Path):
    proj = _claims_project(
        tmp_path, "ClaimsCountRed", 45,
        "# ClaimsCountRed\n\nThis module registers 62 series.\n")
    rec = _run_one("P48", proj)
    assert _status(rec) == "FAIL", rec
    assert "62 series" in " | ".join(rec["items"])


def test_P48_warns_zero_fail_without_version_or_date(tmp_path: Path):
    proj = _claims_project(
        tmp_path, "ClaimsZero", 45,
        "# ClaimsZero\n\nThe suite runs clean: 0 FAIL.\n")
    rec = _run_one("P48", proj)
    assert _status(rec) == "WARN", rec
    joined = " | ".join(rec["items"])
    assert "lacks doctor version/date" in joined


def test_P48_review_correction_downgrades_to_warn(tmp_path: Path):
    proj = _claims_project(
        tmp_path, "ClaimsAnnotated", 45,
        "# ClaimsAnnotated\n\n**Status**: 45/45 certified (anu-doctor v2.11, "
        "2026-09-05). <!-- REVIEW-CORRECTION (measured 2026-09-04): "
        "45/45 certified -> 44 of 45 FAIL -->\n",
        cert=CERT_44)
    rec = _run_one("P48", proj)
    assert _status(rec) == "WARN", rec
    joined = " | ".join(rec["items"])
    assert "annotated, pending rewrite" in joined


def test_P48_history_section_is_ignored(tmp_path: Path):
    proj = _claims_project(
        tmp_path, "ClaimsHistory", 45,
        "# ClaimsHistory\n\nThis module registers 45 series.\n\n"
        "## History\n\n2026-01-01: the build shipped 999 series.\n")
    rec = _run_one("P48", proj)
    assert _status(rec) == "PASS", rec


def test_P48_code_fence_is_ignored(tmp_path: Path):
    proj = _claims_project(
        tmp_path, "ClaimsFence", 45,
        "# ClaimsFence\n\n```\n$ doctor --check P01   # 999 series\n```\n")
    rec = _run_one("P48", proj)
    assert _status(rec) == "PASS", rec


def test_P48_passes_when_no_docs(tmp_path: Path):
    proj = _project(tmp_path, "NoDocs", PARITY_SERIES)
    rec = _run_one("P48", proj)
    assert _status(rec) == "PASS", rec
    assert "no index claims to verify" in rec["detail"]


# ==================== anu-publish P16/P17 (its own namespace) ==============
SCRUB_CLEAN = {"secrets": [], "abs_paths": [], "arcanum_refs": []}


def _publish_export(tmp_path: Path, name: str) -> Path:
    d = tmp_path / name
    (d / "chopped").mkdir(parents=True, exist_ok=True)
    (d / "parquet").mkdir(parents=True, exist_ok=True)
    (d / "README.md").write_text("# x\n", encoding="utf-8")
    (d / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (d / "CITATION.cff").write_text(
        "cff-version: 1.2.0\ntitle: x\nauthors:\n  - family-names: y\n",
        encoding="utf-8")
    _write_json(d / "MANIFEST.json", {"project": name})
    return d


def _find(report, check_id: str) -> dict:
    hits = [c for c in report.checks if c["id"] == check_id]
    assert hits, f"{check_id} not in the gate report"
    return hits[0]


def test_publish_gate_registers_P16_P17(tmp_path: Path):
    exp = _publish_export(tmp_path, "GateGreen")
    for sid in ("D001", "D002", "D003"):
        (exp / "chopped" / f"{sid}.csv").write_text("year,value\n1990,1\n",
                                                    encoding="utf-8")
        (exp / "parquet" / f"{sid}.parquet").write_bytes(b"PAR1")
    (exp / "data_dictionary.csv").write_text(
        "series_id,license\nD001,CC-BY-4.0\nD002,CC-BY-4.0\nD003,CC-BY-4.0\n",
        encoding="utf-8")
    _write_json(exp / "WEB_MANIFEST.json",
                {"series": [{"series_id": s, "rights": "CC-BY-4.0"}
                            for s in ("D001", "D002", "D003")]})
    registry = {"project": "GateGreen", "series": {
        s: {"series_id": s, "status": "loaded", "publish": True,
            "license": "CC-BY-4.0"} for s in ("D001", "D002", "D003")}}
    report = G.validate_export(exp, "web", SCRUB_CLEAN, registry)
    assert _find(report, "P16_RIGHTS_CARRIED")["status"] == "PASS"
    assert _find(report, "P17_EXPORT_PARITY")["status"] == "PASS"


def test_publish_gate_red_rights_and_parity(tmp_path: Path):
    exp = _publish_export(tmp_path, "GateRed")
    for sid in ("D001", "D002", "DX99"):
        (exp / "chopped" / f"{sid}.csv").write_text("year,value\n1990,1\n",
                                                    encoding="utf-8")
    (exp / "data_dictionary.csv").write_text("series_id,units\nD001,ratio\n",
                                             encoding="utf-8")
    registry = {"project": "GateRed", "series": {
        "D001": {"series_id": "D001", "status": "loaded", "publish": True,
                 "citation": {"licensing_gate": "USER GATE"}},
        "D002": {"series_id": "D002", "status": "loaded", "publish": True},
        "D003": {"series_id": "D003", "status": "loaded", "publish": True},
    }}
    report = G.validate_export(exp, "web", SCRUB_CLEAN, registry)
    p16 = _find(report, "P16_RIGHTS_CARRIED")
    p17 = _find(report, "P17_EXPORT_PARITY")
    assert p16["status"] == "FAIL" and p16["severity"] == "FAIL"
    assert "withhold" in p16["detail"] and "D001" in p16["detail"]
    assert p17["status"] == "FAIL"
    assert "DX99" in p17["detail"] and "D003" in p17["detail"]


def test_publish_gate_P16_is_warn_on_classic_profiles(tmp_path: Path):
    exp = _publish_export(tmp_path, "GateClassic")
    (exp / "data").mkdir(parents=True, exist_ok=True)
    (exp / "data" / "D001.csv").write_text("year,value\n1990,1\n",
                                           encoding="utf-8")
    registry = {"project": "GateClassic", "series": {
        "D001": {"series_id": "D001", "status": "loaded", "publish": True,
                 "notes": "Crown Copyright"}}}
    report = G.validate_export(exp, "data-only", SCRUB_CLEAN, registry)
    p16 = _find(report, "P16_RIGHTS_CARRIED")
    assert p16["severity"] == "WARN" and p16["status"] == "WARN"
