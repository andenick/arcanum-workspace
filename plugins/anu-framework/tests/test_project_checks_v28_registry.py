#!/usr/bin/env python3
"""Self-tests for anu-doctor v2.10 registry-truth checks (Anu Framework v12.3, F4).

Expected-the reference rebuild and expected-GREEN fixtures per new check:

  * P06b status-taxonomy-estate — `loaded` on a publish:true series PASSes (it
    is a v5.4 taxonomy row); `validated_partial_maybe` FAILs; an absent status
    on publish:true FAILs; `validated:book_period` WARNs with a migration hint
    naming `book_period_validated`;
  * P29b coverage-all-dialects   — `year_range [1990, 2024]` over a CSV that
    ends in 2015 FAILs; a matching window PASSes; no locatable data WARNs;
  * P44  units-vs-source         — `billions_usd` over ~2e8 values FAILs;
    `percent` over 0-100 PASSes; missing `units` FAILs; `per_1000` over 931203
    FAILs (the reference project E D632 shape);
  * P09b data-authenticity       — a loader calling `np.random.seed(42)` under
    `source: "Federal Reserve DFAST/CCAR Results"` FAILs; the same loader with
    `synthetic_illustration: true` + `publish: false` PASSes; a constant series
    with >= 10 observations WARNs.

Plus registration/tolerance tests: the four ids are in ``CHECKS``, the reserved
numbers P48/P50/P51 stay unregistered, list-form (dialect B) registries are
audited like dict-form ones, and a project with no data files degrades to WARN
items rather than crashing or silently PASSing.

Every fixture is synthetic and lives in pytest's tmp_path — no real project is
read or written by this module.

Run:  python -m pytest -q     (cwd: anu)
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

WS = Path(__file__).resolve().parents[1]
SKILL_IMPL = (WS / "skills" / "anu-doctor"
              / "check_project.py")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load(SKILL_IMPL, "adcp_v28_registry")

NEW_CHECKS = ("P06b", "P29b", "P44", "P09b")
# Doctor v2.11 (item F5) claimed the last reserved numbers as P48 index-claims,
# P50 rights-carried and P51 export-parity, so nothing is reserved any more.
RESERVED: tuple[str, ...] = ()


# ------------------------------------------------------------------ helpers
def _project(tmp_path: Path, name: str, series: dict | list) -> Path:
    """A project root whose registry carries the given `series` block."""
    proj = tmp_path / name
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "series_registry.json").write_text(
        json.dumps({"project": name, "series": series}, indent=2),
        encoding="utf-8")
    return proj


def _run_one(check: str, proj: Path):
    res = M.Result()
    reg = M.normalize_registry(json.loads(
        (proj / "series_registry.json").read_text(encoding="utf-8")))
    M.CHECKS[check](proj, reg, res)
    return res.checks[check]


def _csv(proj: Path, rel: str, header: list[str], rows: list[list]) -> Path:
    p = proj / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header)]
    lines += [",".join(str(c) for c in r) for r in rows]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _status(rec) -> str:
    return "PASS" if rec["ok"] else rec["severity"]


# --------------------------------------------------------------- registration
def test_new_checks_are_registered():
    for key in NEW_CHECKS:
        assert key in M.CHECKS, f"{key} missing from CHECKS"
    # Version floor: F4 shipped these checks at 2.10; later items bump it
    # (F5 -> 2.11).
    assert tuple(int(x) for x in M.DOCTOR_VERSION.split(".")) >= (2, 10)


def test_reserved_check_numbers_are_not_used():
    for key in RESERVED:
        assert key not in M.CHECKS, f"{key} is reserved and must stay unregistered"
    # The last reserved numbers were claimed by item F5 (doctor v2.11).
    for key in ("P48", "P50", "P51"):
        assert key in M.CHECKS, f"{key} must be registered since doctor v2.11"


def test_f4_registered_after_f3():
    """F4 ids run last so a --check default ordering keeps the F3 golden order."""
    keys = list(M.CHECKS)
    assert keys.index("P49") < keys.index("P06b")
    for key in NEW_CHECKS:
        assert keys.index(key) > keys.index("P49")


def test_pre_existing_checks_still_registered():
    """F4 must not remove or rename anything the golden baseline depends on."""
    for key in ("P01", "P06", "P09", "P21", "P29", "P32b", "P45", "P46",
                "P47", "P49"):
        assert key in M.CHECKS


# ------------------------------------------------------ P06b status taxonomy
def test_canonical_status_v54_covers_the_skill_table():
    """The constant mirrors the anu-ingestion v5.4 Status Taxonomy table."""
    for form in ("data_unavailable", "data_available", "loaded",
                 "book_period_validated", "theoretical_validated",
                 "extension_only_validated", "validated_book_and_extension",
                 "validated_book_and_extension_partial", "study_complete",
                 "benchmark_only_matrix_derived",
                 "extension_methodology_documented"):
        assert form in M.CANONICAL_STATUS_V54
        assert M.CANONICAL_STATUS_V54_RE.match(form), form
    for form in ("pending:upstream_S001", "retired", "retired:red_founding",
                 "book_period_partial:1948_1961", "partial:no_source"):
        assert M.CANONICAL_STATUS_V54_RE.match(form), form


def test_P06b_green_loaded_on_publish_true(tmp_path):
    """GREEN: `loaded` is a v5.4 taxonomy row (SKILL.md line 177)."""
    proj = _project(tmp_path, "green06b", {
        "D001": {"status": "loaded", "publish": True, "units": "ratio"}})
    rec = _run_one("P06b", proj)
    assert _status(rec) == "PASS", rec


def test_P06b_red_non_taxonomy_status(tmp_path):
    proj = _project(tmp_path, "red06b", {
        "D001": {"status": "validated_partial_maybe", "publish": True}})
    rec = _run_one("P06b", proj)
    assert _status(rec) == "FAIL"
    assert any("validated_partial_maybe" in i for i in rec["items"])


def test_P06b_red_absent_status_on_publish_true(tmp_path):
    proj = _project(tmp_path, "red06b_absent", {
        "D001": {"publish": True, "units": "ratio"},
        "D002": {"units": "ratio"},                      # publish absent -> FAIL too
    })
    rec = _run_one("P06b", proj)
    assert _status(rec) == "FAIL"
    assert sum("status absent" in i for i in rec["items"]) == 2


def test_P06b_warn_legacy_colon_form_carries_migration_hint(tmp_path):
    """WARN: `validated:<scope>` is accepted by P06 but has no v5.4 table row."""
    proj = _project(tmp_path, "warn06b", {
        "D001": {"status": "validated:book_period", "publish": True}})
    rec = _run_one("P06b", proj)
    assert _status(rec) == "WARN"
    assert any("book_period_validated" in i for i in rec["items"])
    assert M._status_migration_hint("validated:theoretical") == "theoretical_validated"


def test_P06b_prohibited_status_fails(tmp_path):
    proj = _project(tmp_path, "red06b_synth", {
        "D001": {"status": "synthetic", "publish": True}})
    rec = _run_one("P06b", proj)
    assert _status(rec) == "FAIL"
    assert any("prohibited" in i for i in rec["items"])


def test_P06b_runs_on_list_form_registry(tmp_path):
    """Dialect B: the estate's list registries are audited identically."""
    proj = _project(tmp_path, "list06b", [
        {"series_id": "D001", "status": "active", "publish": True}])
    rec = _run_one("P06b", proj)
    assert _status(rec) == "FAIL"
    assert any("D001" in i and "active" in i for i in rec["items"])


# ------------------------------------------------------------- P29b coverage
def test_P29b_red_year_range_overruns_the_data(tmp_path):
    proj = _project(tmp_path, "red29b", {
        "D001": {"status": "loaded", "content_type": "time_series",
                 "units": "ratio", "frequency": "annual",
                 "year_range": [1990, 2024],
                 "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[y, 1.0] for y in range(1990, 2016)])
    rec = _run_one("P29b", proj)
    assert _status(rec) == "FAIL"
    assert any("1990" in i and "2024" in i and "2015" in i for i in rec["items"])


def test_P29b_green_year_range_matches(tmp_path):
    proj = _project(tmp_path, "green29b", {
        "D001": {"status": "loaded", "content_type": "time_series",
                 "units": "ratio", "frequency": "annual",
                 "year_range": [1990, 2015],
                 "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[y, 1.0] for y in range(1990, 2016)])
    rec = _run_one("P29b", proj)
    assert _status(rec) == "PASS", rec


def test_P29b_warn_when_no_data_file(tmp_path):
    proj = _project(tmp_path, "warn29b", {
        "D001": {"status": "loaded", "content_type": "time_series",
                 "units": "ratio", "year_range": [1990, 2015]}})
    rec = _run_one("P29b", proj)
    assert _status(rec) == "WARN"
    assert any("unverifiable" in i for i in rec["items"])


def test_P29b_reads_observation_start_end_and_coverage_block(tmp_path):
    """The dialects P29 never read: observation_start/end and coverage{}."""
    proj = _project(tmp_path, "dial29b", [
        {"series_id": "D001", "status": "loaded", "content_type": "time_series",
         "units": "ratio", "observation_start": 1978, "observation_end": 2022,
         "file_path": "data/d001.csv"},
        {"series_id": "D002", "status": "loaded", "content_type": "time_series",
         "units": "ratio",
         "coverage": {"first_observation": 1990, "last_real_observation": 2030},
         "file_path": "data/d001.csv"},
    ])
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[y, 1.0] for y in range(1990, 2016)])
    rec = _run_one("P29b", proj)
    assert _status(rec) == "FAIL"
    assert any("observation_start/end" in i for i in rec["items"])
    assert any("coverage" in i for i in rec["items"])


def test_P29b_reads_start_year_end_year_and_input_file(tmp_path):
    """The start_year/end_year dialect: start_year/end_year plus a declared `input_file`."""
    proj = _project(tmp_path, "dialect29b", [
        {"sid": "D001", "status": "loaded", "content_type": "time_series",
         "units": "millions_usd", "start_year": 1889, "end_year": 1955,
         "input_file": "data/fred.csv"}])
    _csv(proj, "data/fred.csv", ["year", "value"],
         [[y, 1.0] for y in range(1889, 1941)])
    rec = _run_one("P29b", proj)
    assert _status(rec) == "FAIL"
    assert any("start_year/year" in i and "1955" in i for i in rec["items"])


def test_P29b_exempts_extension_only_book_window(tmp_path):
    """v5.3: an extension_only_validated series declares an empty book window."""
    proj = _project(tmp_path, "extonly29b", {
        "S215": {"status": "extension_only_validated",
                 "content_type": "time_series", "units": "ratio",
                 "year_range": [1988, 2005], "year_range_book": [1960, 1989],
                 "file_path": "data/s215.csv"}})
    _csv(proj, "data/s215.csv", ["year", "value"],
         [[y, 1.0] for y in range(1988, 2006)])
    rec = _run_one("P29b", proj)
    assert _status(rec) == "PASS", rec


def test_P29b_exempts_data_unavailable(tmp_path):
    proj = _project(tmp_path, "exempt29b", {
        "D001": {"status": "data_unavailable", "content_type": "time_series",
                 "units": "ratio", "year_range": [1990, 2024]}})
    rec = _run_one("P29b", proj)
    assert _status(rec) == "PASS", rec


# ---------------------------------------------------------------- P44 units
def test_P44_red_billions_over_raw_dollars(tmp_path):
    """The reference project K S009 shape: billions_usd declared over current-dollar values."""
    proj = _project(tmp_path, "red44", {
        "D001": {"status": "loaded", "units": "billions_usd",
                 "content_type": "time_series", "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[1990 + i, 2.10446927e8 + i] for i in range(12)])
    rec = _run_one("P44", proj)
    assert _status(rec) == "FAIL"
    assert any("billions_usd" in i and "billions_" in i for i in rec["items"])


def test_P44_green_percent_in_range(tmp_path):
    proj = _project(tmp_path, "green44", {
        "D001": {"status": "loaded", "units": "percent",
                 "content_type": "time_series", "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[1990 + i, float(i * 8)] for i in range(12)])
    rec = _run_one("P44", proj)
    assert _status(rec) == "PASS", rec


def test_P44_red_units_missing(tmp_path):
    proj = _project(tmp_path, "red44_units", {
        "D001": {"status": "loaded", "content_type": "time_series"},
        "D002": {"status": "loaded", "units": "   "},
    })
    rec = _run_one("P44", proj)
    assert _status(rec) == "FAIL"
    assert sum("units missing or empty" in i for i in rec["items"]) == 2


def test_P44_red_per_1000_over_absolute_counts(tmp_path):
    """The reference project E D632 shape: per_1000 declared over 931,203 absolute beds."""
    proj = _project(tmp_path, "red44_per1000", {
        "D632": {"status": "loaded", "units": "per_1000",
                 "content_type": "time_series", "file_path": "data/oecd.csv"}})
    _csv(proj, "data/oecd.csv", ["country", "year", "value"],
         [["USA", 2017, 931203.0], ["USA", 2018, 924000.0], ["DEU", 2017, 6.0]])
    rec = _run_one("P44", proj)
    assert _status(rec) == "FAIL"
    assert any("per_1000" in i and "931203" in i for i in rec["items"])


def test_P44_red_mixed_units_string(tmp_path):
    proj = _project(tmp_path, "red44_mixed", {
        "S009": {"status": "loaded", "units": "mixed (percent_gdp, billions_usd)",
                 "content_type": "time_series"}})
    rec = _run_one("P44", proj)
    assert _status(rec) == "FAIL"
    assert any("mixed_* unit strings are banned" in i for i in rec["items"])


def test_P44_red_source_unit_disagrees(tmp_path):
    proj = _project(tmp_path, "red44_src", {
        "D001": {"status": "loaded", "units": "basis_points",
                 "source_units": "percentage points",
                 "content_type": "time_series"}})
    rec = _run_one("P44", proj)
    assert _status(rec) == "FAIL"
    assert any("disagrees with source unit" in i for i in rec["items"])


def test_P44_scale_qualifier_is_not_a_source_disagreement(tmp_path):
    """`billions_usd` vs a source unit of `USD` is a scale qualifier, not a clash."""
    proj = _project(tmp_path, "green44_src", {
        "D001": {"status": "loaded", "units": "billions_usd",
                 "source_units": "US dollars", "content_type": "time_series",
                 "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[1990 + i, 100.0 + i] for i in range(12)])
    rec = _run_one("P44", proj)
    assert _status(rec) == "PASS", rec


def test_P44_prose_unit_is_warned_not_failed(tmp_path):
    """A free-prose unit description is not magnitude-guessable (the reference rebuild/module-A S701)."""
    prose = "ratio (1950/1923 x 100; selling price and unit labour cost)"
    proj = _project(tmp_path, "warn44_prose", {
        "S701": {"status": "loaded", "units": prose,
                 "content_type": "time_series", "file_path": "data/s701.csv"}})
    _csv(proj, "data/s701.csv", ["year", "value"],
         [[1950, 32.0], [1950, 147.0], [1950, 299.0]])
    rec = _run_one("P44", proj)
    assert _status(rec) == "WARN"
    assert any("free prose" in i for i in rec["items"])


def test_P44_word_order_is_not_a_source_disagreement(tmp_path):
    """Token-set comparison: the same unit spelled out is not a clash."""
    assert not M._units_disagree(
        "geary_khamis_1990_per_capita",
        "1990 international Geary-Khamis dollars per capita")
    assert not M._units_disagree("real_dollars_2005", "real dollars (2005 base)")
    assert M._units_disagree("basis_points", "percentage points")


def test_P44_per_100000_is_not_the_per_1000_class(tmp_path):
    """`per_100000` is a different, unguarded class — no bogus per-1,000 FAIL."""
    proj = _project(tmp_path, "green44_per100k", {
        "D200": {"status": "loaded", "units": "per_100000",
                 "content_type": "time_series", "file_path": "data/d200.csv"}})
    _csv(proj, "data/d200.csv", ["year", "value"],
         [[1990 + i, 50000.0] for i in range(3)])
    rec = _run_one("P44", proj)
    assert _status(rec) == "PASS", rec


def test_P44_shared_source_file_is_annotated(tmp_path):
    """A magnitude FAIL over a file many series point at says so in the item."""
    proj = _project(tmp_path, "shared44", {
        "D001": {"status": "loaded", "units": "billions_usd",
                 "content_type": "time_series", "file_path": "data/cache.csv"},
        "D002": {"status": "loaded", "units": "percent",
                 "content_type": "time_series", "file_path": "data/cache.csv"},
    })
    _csv(proj, "data/cache.csv", ["year", "value"],
         [[1990 + i, 15474.0] for i in range(5)])
    rec = _run_one("P44", proj)
    assert _status(rec) == "FAIL"
    assert any("file shared by 2 series" in i for i in rec["items"])


def test_P44_warn_when_magnitude_unverifiable(tmp_path):
    proj = _project(tmp_path, "warn44", {
        "D001": {"status": "loaded", "units": "per_1000",
                 "content_type": "time_series"}})
    rec = _run_one("P44", proj)
    assert _status(rec) == "WARN"
    assert any("magnitude unverifiable" in i for i in rec["items"])


# --------------------------------------------------------- P09b authenticity
_RANDOM_LOADER = """\
import numpy as np
import pandas as pd

SID = "ccar_cet1_depletion"


def build():
    np.random.seed(42)
    unemp_shock = np.random.uniform(3.5, 6.5, 90)
    return 1.5 + 0.1 * unemp_shock + np.random.normal(0, 0.2, 90)
"""


def test_P09b_red_random_producer_under_agency_source(tmp_path):
    proj = _project(tmp_path, "red09b", {
        "ccar_cet1_depletion": {
            "status": "loaded", "units": "basis_points",
            "content_type": "time_series",
            "source": "Federal Reserve DFAST/CCAR Results",
            "publish": True}})
    (proj / "code").mkdir()
    (proj / "code" / "run_panel_regression.py").write_text(
        _RANDOM_LOADER, encoding="utf-8")
    rec = _run_one("P09b", proj)
    assert _status(rec) == "FAIL"
    assert any("draws random values" in i and "Federal Reserve" in i
               for i in rec["items"])


def test_P09b_green_tombstoned_synthetic_illustration(tmp_path):
    """The reference project C remediation shape: synthetic_illustration + publish:false."""
    proj = _project(tmp_path, "green09b", {
        "ccar_cet1_depletion": {
            "status": "data_unavailable", "units": "basis_points",
            "content_type": "time_series",
            "source": "Federal Reserve DFAST/CCAR Results",
            "synthetic_illustration": True, "publish": False}})
    (proj / "code").mkdir()
    (proj / "code" / "run_panel_regression.py").write_text(
        _RANDOM_LOADER, encoding="utf-8")
    rec = _run_one("P09b", proj)
    assert _status(rec) == "PASS", rec


def test_P09b_warn_constant_series(tmp_path):
    proj = _project(tmp_path, "warn09b", {
        "D001": {"status": "loaded", "units": "ratio",
                 "content_type": "time_series", "source": "FRED",
                 "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[1990 + i, 0.0] for i in range(14)])
    rec = _run_one("P09b", proj)
    assert _status(rec) == "WARN"
    assert any("are zero" in i for i in rec["items"])


def test_P09b_warn_identical_nonzero_series(tmp_path):
    proj = _project(tmp_path, "warn09b_ident", {
        "D001": {"status": "loaded", "units": "ratio",
                 "content_type": "time_series", "source": "FRED",
                 "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[1990 + i, 3.25] for i in range(11)])
    rec = _run_one("P09b", proj)
    assert _status(rec) == "WARN"
    assert any("identical value" in i for i in rec["items"])


def test_P09b_red_shipped_max_dwarfs_reference_values(tmp_path):
    proj = _project(tmp_path, "red09b_ref", {
        "D001": {"status": "loaded", "units": "billions_usd",
                 "content_type": "time_series", "source": "BEA NIPA",
                 "file_path": "data/d001.csv",
                 "validation": {"reference_values": {"1990": 100.0,
                                                     "1991": 110.0}}}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[1990 + i, 50000.0 + i] for i in range(12)])
    rec = _run_one("P09b", proj)
    assert _status(rec) == "FAIL"
    assert any(">100x the declared reference max" in i for i in rec["items"])


def test_P09b_skips_reference_test_on_multi_scale_series(tmp_path):
    """`units: per_subseries` mixes scales — a whole-file max is not comparable."""
    proj = _project(tmp_path, "multiscale09b", {
        "S1504": {"status": "loaded", "units": "per_subseries",
                  "content_type": "time_series", "source": "BEA NIPA",
                  "file_path": "data/s1504.csv",
                  "subseries": {"S1504-GDP": {"units": "usd_billions"},
                                "S1504-g": {"units": "rate_decimal"}},
                  "validation": {"reference_values": {"1948": 2.4}}}})
    _csv(proj, "data/s1504.csv", ["year", "value"],
         [[1948 + i, 1.0e13 + i] for i in range(12)])
    rec = _run_one("P09b", proj)
    assert _status(rec) == "PASS", rec


def test_P09b_green_clean_project(tmp_path):
    proj = _project(tmp_path, "green09b_clean", {
        "D001": {"status": "loaded", "units": "billions_usd",
                 "content_type": "time_series", "source": "BEA NIPA",
                 "file_path": "data/d001.csv"}})
    _csv(proj, "data/d001.csv", ["year", "value"],
         [[1990 + i, 100.0 + i * 3] for i in range(12)])
    rec = _run_one("P09b", proj)
    assert _status(rec) == "PASS", rec


# ------------------------------------------------------------------ tolerance
@pytest.mark.parametrize("check", NEW_CHECKS)
def test_empty_project_does_not_crash(check, tmp_path):
    """No data, no code, no fields — every check returns a record, never raises."""
    proj = _project(tmp_path, f"bare_{check}", {"D001": {}})
    res = M.Result()
    reg = M.normalize_registry(json.loads(
        (proj / "series_registry.json").read_text(encoding="utf-8")))
    M.run_check(check, proj, reg, res)
    rec = res.checks[check]
    assert rec["severity"] in ("FAIL", "WARN")
    assert "unsupported registry/artifact shape" not in rec["detail"]


@pytest.mark.parametrize("check", NEW_CHECKS)
def test_list_dialect_does_not_crash(check, tmp_path):
    proj = _project(tmp_path, f"listb_{check}", [
        {"series_id": "D001", "status": "loaded", "units": "ratio",
         "content_type": "time_series", "source": "FRED"}])
    res = M.Result()
    reg = M.normalize_registry(json.loads(
        (proj / "series_registry.json").read_text(encoding="utf-8")))
    M.run_check(check, proj, reg, res)
    assert check in res.checks
    assert "unsupported registry/artifact shape" not in res.checks[check]["detail"]
