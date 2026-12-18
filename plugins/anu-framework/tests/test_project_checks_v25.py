#!/usr/bin/env python3
"""Self-tests for anu-doctor v2.5 project-mode checks (reference project B v1.6 remediation, Track T-D).

Each new/fixed check is exercised against a *violating* synthetic fixture (must not-OK
at the right severity) and a *clean* one (must PASS). Fixtures are built in a temp dir
so nothing is committed to disk. Covers:

  P24  ledger freshness (defect 01: generated_at key + registry/chopped comparison, FAIL)
  P32b reference_values key-space shape
  P40  round-trip validator census
  P41  status <-> validator-verdict consistency (new)
  P42  predecessor_ids <-> crosswalk bijection (new)
  P43  VALIDATION_REPORT freshness (new)

Run:  python check_project_tests.py   (exits non-zero if any assertion fails)
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import tempfile
from pathlib import Path

SKILL_IMPL = (
    Path(__file__).resolve().parents[1]
    / "skills" / "anu-doctor" / "check_project.py"
)


def _load_mod():
    spec = importlib.util.spec_from_file_location("adcp", SKILL_IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load_mod()


def _iso(days_ago: float) -> str:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_ago)) \
        .replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run(check_fn, project: Path, reg: dict):
    res = M.Result()
    check_fn(project, reg, res)
    key = next(iter(res.checks))
    return res.checks[key]


def _write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- P24
def test_P24():
    # violating: ledger predates the registry rewrite
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _write(proj / "ANU_LEDGER.json", json.dumps({"generated_at": _iso(40)}))
        reg = {"series": {}, "last_updated": _iso(1)}
        r = _run(M.check_P24_ledger_freshness, proj, reg)
        assert not r["ok"] and r["severity"] == "FAIL", ("P24 violating", r)
    # clean: ledger newer than everything
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _write(proj / "ANU_LEDGER.json", json.dumps({"generated_at": _iso(0)}))
        reg = {"series": {}, "last_updated": _iso(5)}
        r = _run(M.check_P24_ledger_freshness, proj, reg)
        assert r["ok"], ("P24 clean", r)
    # unparseable ledger ts => FAIL (an unreadable time must not read as fresh)
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _write(proj / "ANU_LEDGER.json", json.dumps({"generated_at": "not-a-date"}))
        r = _run(M.check_P24_ledger_freshness, proj, {"series": {}})
        assert not r["ok"] and r["severity"] == "FAIL", ("P24 unparseable", r)


# -------------------------------------------------------------------------- P32b
def test_P32b():
    # FAIL: a time_series with a non-year (point-index) refval key
    reg = {"series": {"S1": {"content_type": "time_series",
                             "validation": {"reference_values": {"0": 1.0, "1": 2.0}}}}}
    r = _run(M.check_P32b_refval_key_shape, Path("."), reg)
    assert not r["ok"] and r["severity"] == "FAIL", ("P32b timeseries-nonyear", r)
    # WARN: theoretical point-index, unacknowledged
    reg = {"series": {"S2": {"content_type": "theoretical",
                             "validation": {"reference_values": {"0": 1.0, "60": 2.0}}}}}
    r = _run(M.check_P32b_refval_key_shape, Path("."), reg)
    assert not r["ok"] and r["severity"] == "WARN", ("P32b theoretical-unack", r)
    # PASS: theoretical point-index, acknowledged via year_column_is_index
    reg = {"series": {"S3": {"content_type": "theoretical",
                             "year_column_is_index": "abscissa is income, not year",
                             "validation": {"reference_values": {"0": 1.0, "60": 2.0}}}}}
    r = _run(M.check_P32b_refval_key_shape, Path("."), reg)
    assert r["ok"], ("P32b theoretical-ack", r)
    # PASS: time_series with proper year keys
    reg = {"series": {"S4": {"content_type": "time_series",
                             "validation": {"reference_values": {"1970": 1.0, "1980": 2.0}}}}}
    r = _run(M.check_P32b_refval_key_shape, Path("."), reg)
    assert r["ok"], ("P32b timeseries-year", r)


# --------------------------------------------------------------------------- P40
def _mk_code(proj: Path, sid: str, l01_files, v03_files, v03_extra=""):
    ld = proj / "code" / "L01_loaders"
    vd = proj / "code" / "V03_validators"
    ld.mkdir(parents=True, exist_ok=True)
    vd.mkdir(parents=True, exist_ok=True)
    _write(ld / f"L01_{sid}.py", "\n".join(f'src = "{f}"' for f in l01_files))
    _write(vd / f"V03_{sid}.py", v03_extra + "\n" + "\n".join(f'bench = "{f}"' for f in v03_files))


def test_P40():
    # violating: V03 and L01 share a source file, no anchor -> WARN flagged
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_code(proj, "S1", ["book.xlsx"], ["book.xlsx"])
        reg = {"series": {"S1": {"publish": True}}}
        r = _run(M.check_P40_round_trip_validator, proj, reg)
        assert not r["ok"] and r["severity"] == "WARN", ("P40 violating", r)
    # clean: V03 and L01 read different files
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_code(proj, "S1", ["source.csv"], ["independent_bench.xlsx"])
        reg = {"series": {"S1": {"publish": True}}}
        r = _run(M.check_P40_round_trip_validator, proj, reg)
        assert r["ok"], ("P40 clean-different-file", r)
    # exempt: shared file but inline V03 ANCHORS block (kills XS2301-class false positive)
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_code(proj, "S1", ["book.xlsx"], ["book.xlsx"], v03_extra="ANCHORS = {1970: 3.14}")
        reg = {"series": {"S1": {"publish": True}}}
        r = _run(M.check_P40_round_trip_validator, proj, reg)
        assert r["ok"], ("P40 inline-anchor-exempt", r)
    # exempt: shared file but honest no-printed-anchor census (RESOLVED-HONEST)
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_code(proj, "S1", ["book.xlsx"], ["book.xlsx"])
        reg = {"series": {"S1": {"publish": True, "validation": {
            "independent_anchor_census": {"status": "no_printed_anchor_available",
                                          "reason": "log-scale plot, no per-year value"}}}}}
        r = _run(M.check_P40_round_trip_validator, proj, reg)
        assert r["ok"], ("P40 census-exempt", r)
    # exempt: shared file but a validation.anchors re-measured-from-book block (key variant)
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_code(proj, "S1", ["book.xlsx"], ["book.xlsx"])
        reg = {"series": {"S1": {"publish": True, "validation": {
            "anchors": {"doctrine": "re-measured from Fig 8.1 print, not the reconstruction"}}}}}
        r = _run(M.check_P40_round_trip_validator, proj, reg)
        assert r["ok"], ("P40 anchors-key-exempt", r)
    # still flagged: shared file, an *unrelated* census status is NOT an exemption
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_code(proj, "S1", ["book.xlsx"], ["book.xlsx"])
        reg = {"series": {"S1": {"publish": True, "validation": {
            "independent_anchor_census": {"status": "anchor_pending"}}}}}
        r = _run(M.check_P40_round_trip_validator, proj, reg)
        assert not r["ok"] and r["severity"] == "WARN", ("P40 non-honest-census-still-flagged", r)


# --------------------------------------------------------------------------- P28
def _mk_decision(proj: Path, name: str, status: str = "proposed"):
    p = proj / "docs" / "decisions" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\nstatus: {status}\n---\n# decision\n", encoding="utf-8")


def _mk_convention(proj: Path):
    p = proj / "docs" / "decisions" / "DECISION_NAMESPACE.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("---\nschema: decision-namespace-v1\nprefix: PRJ-\n---\n", encoding="utf-8")


def test_P28():
    # clean: old-style bare-integer id still accepted
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_decision(proj, "0001_external_study_scope.md")
        r = _run(M.check_P28_decision_log_convention, proj, {})
        assert r["ok"], ("P28 old-style-accepted", r)
    # clean: TD.5 namespaced ids (PRJ-/FW-) + the DECISION_NAMESPACE.md convention file
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_decision(proj, "0001_external_study_scope.md")
        _mk_decision(proj, "PRJ-0002_v16_remediation.md")  # namespaced; integer 0002 is canonical (contiguous)
        _mk_convention(proj)
        r = _run(M.check_P28_decision_log_convention, proj, {})
        assert r["ok"], ("P28 namespaced+convention-accepted", r)
    # violating: genuine garbage filename is still rejected (WARN)
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_decision(proj, "0001_external_study_scope.md")
        _mk_decision(proj, "notes_scratch.md")  # no NNNN prefix at all
        r = _run(M.check_P28_decision_log_convention, proj, {})
        assert not r["ok"] and r["severity"] == "WARN", ("P28 garbage-rejected", r)


# --------------------------------------------------------------------------- P41
def test_P41():
    def mk(proj, reg_status, vr_status, bp=None):
        _write(proj / "VALIDATION_REPORT.json", json.dumps({
            "series": {"S1": {"status": vr_status, **({"book_period_status": bp} if bp else {})}}}))
        return {"series": {"S1": {"status": reg_status}}}
    # violating: registry claims validated, validator says data unavailable
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        reg = mk(proj, "book_period_validated", "PASS_DATA_UNAVAILABLE", bp="data_unavailable")
        r = _run(M.check_P41_status_validator_consistency, proj, reg)
        assert not r["ok"] and r["severity"] == "FAIL", ("P41 violating", r)
    # clean: registry validated, validator PASS
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        reg = mk(proj, "book_period_validated", "PASS")
        r = _run(M.check_P41_status_validator_consistency, proj, reg)
        assert r["ok"], ("P41 clean", r)
    # clean-consistent: both say unavailable
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        reg = mk(proj, "data_unavailable", "PASS_CROSS_SECTIONAL_UNAVAILABLE")
        r = _run(M.check_P41_status_validator_consistency, proj, reg)
        assert r["ok"], ("P41 clean-both-unavailable", r)


# --------------------------------------------------------------------------- P42
def _mk_crosswalk(proj: Path, rows):
    mig = proj / "MIGRATION"
    mig.mkdir(parents=True, exist_ok=True)
    lines = ["cd_id,cd_name,figure_count,source_id,status"]
    for src, tgt, st in rows:
        lines.append(f"{src},name,1,{tgt},{st}")
    _write(mig / "CD_to_NEW_crosswalk.csv", "\n".join(lines) + "\n")


def test_P42():
    # violating: predecessor cd_id=S038 but crosswalk maps S038 -> S707 (swap)
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_crosswalk(proj, [("S038", "S707", "mapped")])
        reg = {"series": {"S707": {"predecessor_ids": {"cd_id": None}},
                          "S711": {"predecessor_ids": {"cd_id": "S038"}}}}
        r = _run(M.check_P42_predecessor_crosswalk_bijection, proj, reg)
        assert not r["ok"] and r["severity"] == "FAIL", ("P42 swap", r)
    # clean: predecessor maps to the same series
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_crosswalk(proj, [("S038", "S711", "mapped")])
        reg = {"series": {"S711": {"predecessor_ids": {"cd_id": "S038"}}}}
        r = _run(M.check_P42_predecessor_crosswalk_bijection, proj, reg)
        assert r["ok"], ("P42 clean", r)
    # reverse violation: crosswalk source_id not in registry
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_crosswalk(proj, [("S038", "S999", "mapped")])
        reg = {"series": {"S711": {"predecessor_ids": {"cd_id": None}}}}
        r = _run(M.check_P42_predecessor_crosswalk_bijection, proj, reg)
        assert not r["ok"] and r["severity"] == "FAIL", ("P42 reverse", r)


# --------------------------------------------------------------------------- P43
def _mk_report(proj: Path, gen_days_ago: float):
    _write(proj / "VALIDATION_REPORT.json",
           json.dumps({"series": {}, "generated_at": _iso(gen_days_ago)}))


def _mk_chopped(proj: Path, name: str, mtime_days_ago: float):
    ch = proj / "chopped"
    ch.mkdir(parents=True, exist_ok=True)
    f = ch / name
    f.write_text("year,value\n1970,1\n", encoding="utf-8")
    ts = (dt.datetime.now() - dt.timedelta(days=mtime_days_ago)).timestamp()
    import os
    os.utime(f, (ts, ts))


def test_P43():
    # FAIL: report >30d old AND a chopped CSV is newer
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_report(proj, gen_days_ago=45)
        _mk_chopped(proj, "S1.csv", mtime_days_ago=1)
        r = _run(M.check_P43_report_freshness, proj, {"series": {}})
        assert not r["ok"] and r["severity"] == "FAIL", ("P43 fail-30d", r)
    # WARN: report older than a chopped CSV but <30d
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_report(proj, gen_days_ago=5)
        _mk_chopped(proj, "S1.csv", mtime_days_ago=1)
        r = _run(M.check_P43_report_freshness, proj, {"series": {}})
        assert not r["ok"] and r["severity"] == "WARN", ("P43 warn", r)
    # PASS: report newer than all chopped
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_report(proj, gen_days_ago=0)
        _mk_chopped(proj, "S1.csv", mtime_days_ago=5)
        r = _run(M.check_P43_report_freshness, proj, {"series": {}})
        assert r["ok"], ("P43 clean", r)


# --------------------------------------------------------------------------- P36
# TD.3 field-based extension binary invariant + external-study exemption.
def _complete_ext(out_sub="S1-EXT", comb_sub="S1-COMBINED"):
    return {"api": "FRED", "splice_year": 2011, "splice_method": "level",
            "provenance": "documented", "output_subseries": out_sub,
            "combined_subseries": comb_sub}


def _p36(reg):
    return _run(M.check_P36_extension_binary_invariant, Path("."), reg)


def test_P36_field_based():
    # T1: extended-by-field (year_range_extension) but null block / non-ext status -> FAIL
    reg = {"series": {"S1006": {
        "extension": None, "year_range_extension": [2011, 2030],
        "status": "book_period_validated",
        "subseries": {"S1006-A-ext": {}, "S1006-B-ext": {}, "S1006-C-ext": {}}}}}
    r = _p36(reg)
    assert not r["ok"] and r["severity"] == "FAIL", ("T1", r)

    # T2: the 14 live-FRED escapes, all extension:null + populated year_range_extension -> all FAIL
    fourteen = ["S201", "S203", "S207", "S209", "S212", "S502", "S1002", "S1003",
                "S1005", "S1006", "S1402", "S1403", "S1406", "S1501"]
    reg = {"series": {s: {"extension": None, "year_range_extension": [2011, 2030],
                          "status": "book_period_validated", "subseries": {}}
                      for s in fourteen}}
    r = _p36(reg)
    assert not r["ok"] and r["severity"] == "FAIL", ("T2 all-fail", r)
    assert len(r["items"]) >= 12 or "14" in r["detail"], ("T2 count", r)

    # T3: correctly-declared this-project extension -> PASS
    reg = {"series": {"S1401": {
        "extension": _complete_ext("S1401-EXT", "S1401-COMBINED"),
        "status": "validated_book_and_extension",
        "subseries": {"S1401-EXT": {}, "S1401-COMBINED": {}}}}}
    r = _p36(reg)
    assert r["ok"], ("T3", r)

    # T4: external_study source-study provenance block -> PASS (exempt)
    reg = {"series": {sid: {
        "xs_class": "external_study",
        "extension": {"performed_by": "source_study", "provenance": "src"},
        "status": "study_complete", "subseries": {}}
        for sid in ("XS2001", "XS2101", "XS2201", "XS2301", "XS2302", "XS2303")}}
    r = _p36(reg)
    assert r["ok"], ("T4 exempt", r)

    # T5: external_study non-null extension, no performed_by -> PASS + WARN
    reg = {"series": {"XS2304": {
        "xs_class": "external_study", "extension": {"provenance": "src"},
        "status": "study_complete", "subseries": {}}}}
    r = _p36(reg)
    assert r["ok"] and "warn" in r["detail"].lower(), ("T5 pass+warn", r)

    # T6: external_study performed_by this_project on study_complete -> FAIL
    reg = {"series": {"XS2305": {
        "xs_class": "external_study",
        "extension": {**_complete_ext("XS2305-EXT", "XS2305-COMBINED"),
                      "performed_by": "this_project"},
        "status": "study_complete",
        "subseries": {"XS2305-EXT": {}, "XS2305-COMBINED": {}}}}}
    r = _p36(reg)
    assert not r["ok"] and r["severity"] == "FAIL", ("T6 this_project", r)

    # T7: pure book series, genuinely not extended -> PASS
    reg = {"series": {"S302": {"extension": None, "status": "book_period_validated",
                               "subseries": {"S302-A": {"role": "book"}}}}}
    r = _p36(reg)
    assert r["ok"], ("T7 pure-book", r)

    # T8: extension:null but a subseries carries role extension_reindexed -> FAIL
    reg = {"series": {"S500": {
        "extension": None, "status": "book_period_validated",
        "subseries": {"S500-A": {"role": "extension_reindexed"}}}}}
    r = _p36(reg)
    assert not r["ok"] and r["severity"] == "FAIL", ("T8 role-signal", r)

    # T9: legacy correctly-declared (suffix naming still valid, no longer the trigger) -> PASS
    reg = {"series": {"S1401": {
        "extension": _complete_ext("S1401-EXT", "S1401-COMBINED"),
        "status": "validated_book_and_extension_partial",
        "subseries": {"S1401-EXT": {}, "S1401-COMBINED": {}}}}}
    r = _p36(reg)
    assert r["ok"], ("T9 legacy-suffix", r)


# ---------------------------------------------------------- new statuses (TD.4)
def _mk_artifacts(proj: Path, sid: str, dpr=True, v03=True, epr=False):
    if dpr:
        _write(proj / "docs" / "series" / f"{sid}_DPR.md", "Status: x\n")
    if epr:
        _write(proj / "docs" / "series" / f"{sid}_EPR.md", "epr\n")
    if v03:
        _write(proj / "code" / "V03_validators" / f"V03_{sid}.py", "pass\n")


def test_status_theoretical_validated():
    # P06 accepts the bare token
    reg = {"series": {"S301": {"status": "theoretical_validated"}}}
    r = _run(M.check_P06_status_taxonomy, Path("."), reg)
    assert r["ok"], ("P06 theoretical_validated", r)
    # P13 clean: V03 present, no EPR required
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_artifacts(proj, "S301", v03=True, epr=False)
        reg = {"series": {"S301": {"status": "theoretical_validated"}}}
        r = _run(M.check_P13_status_vs_artifacts, proj, reg)
        assert r["ok"], ("P13 theoretical clean", r)
    # P13 violating: V03 missing
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_artifacts(proj, "S301", v03=False, epr=False)
        reg = {"series": {"S301": {"status": "theoretical_validated"}}}
        r = _run(M.check_P13_status_vs_artifacts, proj, reg)
        assert not r["ok"] and r["severity"] == "FAIL", ("P13 theoretical missing-V03", r)


def test_status_extension_only_validated():
    # P06 accepts the bare token
    reg = {"series": {"S214": {"status": "extension_only_validated"}}}
    r = _run(M.check_P06_status_taxonomy, Path("."), reg)
    assert r["ok"], ("P06 extension_only_validated", r)
    # P13 clean: V03 + EPR present
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_artifacts(proj, "S214", v03=True, epr=True)
        reg = {"series": {"S214": {"status": "extension_only_validated"}}}
        r = _run(M.check_P13_status_vs_artifacts, proj, reg)
        assert r["ok"], ("P13 extension_only clean", r)
    # P13 violating: V03 present but EPR missing
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d)
        _mk_artifacts(proj, "S214", v03=True, epr=False)
        reg = {"series": {"S214": {"status": "extension_only_validated"}}}
        r = _run(M.check_P13_status_vs_artifacts, proj, reg)
        assert not r["ok"] and r["severity"] == "FAIL", ("P13 extension_only missing-EPR", r)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS  {t.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"  FAIL  {t.__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} test groups passed")
    raise SystemExit(1 if failed else 0)
