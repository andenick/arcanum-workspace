#!/usr/bin/env python3
"""Synthetic expected-red / repaired fixtures for anu-doctor v2.13 (Anu v12.4).

Every fixture is a minimal synthetic Anu project (series_registry.json plus the
data files the checks read). Nothing here is copied from any real project: the
series ids, values, periods and paths are invented. Each builder takes a target
directory and returns the project root it wrote, so tests can build into
pytest's tmp_path (the repository copy is never mutated by a test).

`python fixtures_v12_4.py` materializes every fixture beside this file (under
`built/`) for human inspection; the tests do not read that copy.

workstream 1 (scope repairs):  p09b_*, p22_*, p29b_*, p43_*, p5x_export_*, out_many_*
workstream 2 (new checks):     see `af2_*` builders.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path


# --------------------------------------------------------------- primitives
def write_json(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def chopped_wide(path: Path, columns: list[str], rows: list[list]) -> Path:
    """Anu Chopped wide form: row 1 metadata strings, row 2 ids, data from row 3."""
    meta = ",".join(f'"{c} (synthetic fixture)"' for c in columns)
    lines = [meta, ",".join(["Year"] + columns)]
    for r in rows:
        lines.append(",".join("" if v is None else str(v) for v in r))
    return write_text(path, "\n".join(lines) + "\n")


def registry(root: Path, series: dict, **top) -> Path:
    obj = {"project": root.name, "prefix_scheme": {"primary": "S"}, **top,
           "series": series}
    return write_json(root / "series_registry.json", obj)


def sub(name: str, period: list[int], units: str = "index", **kw) -> dict:
    return {"name": name, "period": period, "units": units, **kw}


# ------------------------------------------------------------------- P09b
def p09b_red(root: Path) -> Path:
    """S001-B is mis-scaled x1000 (40000-49000) against its OWN reference max
    50 while the entry-level reference max is 60000, so a whole-file test is
    blind to it; S002 is mixed-unit (percent / billions) and its percent arm
    S002-A is mis-scaled x1000 (8000-8900) against its own group's reference
    max 10 — v2.12 skipped the series entirely."""
    registry(root, {
        "S001": {
            "name": "Fixture two-arm index", "units": "index", "status": "loaded",
            "content_type": "time_series", "year_range": [1990, 1999],
            "subseries": {"S001-A": sub("arm A", [1990, 1999]),
                          "S001-B": sub("arm B", [1990, 1999])},
            "validation": {
                "reference_values": {"1990": 60000.0},
                "reference_values_by_subseries": {
                    "S001-A": {"1990": 100.0}, "S001-B": {"1990": 50.0}}},
        },
        "S002": {
            "name": "Fixture mixed-unit", "units": "per_subseries", "status": "loaded",
            "content_type": "time_series", "year_range": [1990, 1999],
            "subseries": {"S002-A": sub("share", [1990, 1999], "percent"),
                          "S002-B": sub("level", [1990, 1999], "billions_usd")},
            "validation": {"reference_values": {"1990": 10.0},
                           "reference_subseries": "S002-A"},
        },
    })
    chopped_wide(root / "chopped" / "S001.csv", ["S001-A", "S001-B"],
                 [[y, 90 + i, (40 + i) * 1000] for i, y in enumerate(range(1990, 2000))])
    chopped_wide(root / "chopped" / "S002.csv", ["S002-A", "S002-B"],
                 [[y, round((8 + i * 0.1) * 1000, 3), 900 + i]
                  for i, y in enumerate(range(1990, 2000))])
    return root


def p09b_outlier(root: Path) -> Path:
    """A cross-section whose reference is ONE sample cell (0.06): the arm's max
    (12.8, an outlier episode) is >100x the cell but its median is not — a
    WARN asking for a source_table_max, not an authenticity FAIL."""
    registry(root, {
        "S004": {
            "name": "Fixture cross-section", "units": "per_subseries", "status": "loaded",
            "content_type": "cross_sectional", "year_range": [2000, 2019],
            "subseries": {"S004-x": sub("x", [2000, 2019], "rate_decimal"),
                          "S004-y": sub("y", [2000, 2019], "rate_decimal")},
            "validation": {"reference_values": {"2011": 0.06},
                           "reference_subseries": "S004-x"},
        },
    })
    chopped_wide(root / "chopped" / "S004.csv", ["S004-x", "S004-y"],
                 [[y, 12.8 if y == 2005 else 0.05 + i * 0.01, 0.1]
                  for i, y in enumerate(range(2000, 2020))])
    return root


def p09b_green(root: Path) -> Path:
    """The repaired fixture: every arm inside 100x its own reference."""
    p09b_red(root)
    chopped_wide(root / "chopped" / "S001.csv", ["S001-A", "S001-B"],
                 [[y, 90 + i, 40 + i] for i, y in enumerate(range(1990, 2000))])
    chopped_wide(root / "chopped" / "S002.csv", ["S002-A", "S002-B"],
                 [[y, 8 + i * 0.1, 900 + i] for i, y in enumerate(range(1990, 2000))])
    return root


def p09b_scope(root: Path) -> Path:
    """A single book-arm reference cell (-8.1) cannot scope an extension arm:
    the extension arm's 2000 is reported as a reference-SCOPE WARN, never as an
    authenticity FAIL (v2.12 FAILed the whole file)."""
    registry(root, {
        "S003": {
            "name": "Fixture signed level", "units": "billions_usd", "status": "loaded",
            "content_type": "time_series", "year_range": [1960, 2009],
            "subseries": {"S003-A": sub("book", [1960, 1989], "billions_usd"),
                          "S003-EXT": sub("extension", [1990, 2009], "billions_usd")},
            "validation": {"reference_values": {"1964": -8.1}},
        },
    })
    rows = []
    for y in range(1960, 2010):
        a = round(-10 + (y - 1960) * 0.5, 3) if y <= 1989 else None
        e = 1500 + (y - 1990) * 30 if y >= 1990 else None
        rows.append([y, a, e])
    chopped_wide(root / "chopped" / "S003.csv", ["S003-A", "S003-EXT"], rows)
    return root


# -------------------------------------------------------------------- P22
def _p22_series(sid: str, arms: list[str], **kw) -> dict:
    return {"name": f"Fixture {sid}", "units": "index", "status": "loaded",
            "content_type": "time_series", "year_range": [1990, 1999],
            "subseries": {a: sub(f"arm {a}", [1990, 1999]) for a in arms}, **kw}


def p22_red(root: Path, n: int = 12) -> Path:
    """n series, each with one subseries id outside the v12.4 grammar (a '/'
    inside the id); series S100 additionally carries a role_class outside the
    v12.4 enum. (Every series also has a book -B beside -EXT, which is NOT a
    finding since v2.13.)"""
    series = {}
    for i in range(n):
        sid = f"S{100 + i}"
        series[sid] = _p22_series(sid, [f"{sid}-A", f"{sid}-B", f"{sid}-EXT",
                                        f"{sid}-A/r_{sid}"])
    series["S100"]["subseries"]["S100-A"]["role_class"] = "book_period_primary"
    registry(root, series)
    return root


def p22_green(root: Path, n: int = 12) -> Path:
    """The repair: the '/' ids renamed into the grammar; role_class from the enum."""
    series = {}
    for i in range(n):
        sid = f"S{100 + i}"
        series[sid] = _p22_series(sid, [f"{sid}-A", f"{sid}-B", f"{sid}-EXT",
                                        f"{sid}-A-r_{sid}"])
    series["S100"]["subseries"]["S100-A"]["role_class"] = "book"
    series["S100"]["subseries"]["S100-B"]["role"] = "book_period_primary (free text)"
    registry(root, series)
    return root


def p22_roles(root: Path) -> Path:
    """Well-formed v12.4 ids in the forms the estate actually ships — none WARN
    (v2.12 WARNed on the -B beside -EXT / -RECON-EXT pairs)."""
    sid = "S200"
    registry(root, {sid: _p22_series(sid, [
        f"{sid}-A", f"{sid}-B", f"{sid}-EXT", f"{sid}-A-CUR", f"{sid}-B-RECON",
        f"{sid}-A-COMBINED", f"{sid}-RECON-EXT-MARX", f"{sid}-pi-prime-RECON",
        f"{sid}-VAR-FROZEN77", f"{sid}-PRINTED-A", f"{sid}-SIC", f"{sid}-GROSS-A",
        f"{sid}-LEGACY-2012", f"{sid}-RECON-A"])})
    obj = json.loads((root / "series_registry.json").read_text(encoding="utf-8"))
    for arm, rc in ((f"{sid}-A-CUR", "current"), (f"{sid}-B-RECON", "recon"),
                    (f"{sid}-VAR-FROZEN77", "variant"), (f"{sid}-PRINTED-A", "book_printed")):
        obj["series"][sid]["subseries"][arm]["role_class"] = rc
    write_json(root / "series_registry.json", obj)
    return root


# ------------------------------------------------------------- P29 / P29b
def p29b_red(root: Path, n_tail: int = 12) -> Path:
    """Both directions planted:
      S001 — arm S001-A declares period 1947-2011 but ships 1947-2024 (the
             undeclared tail; year_range was widened so a whole-file test passes);
      S002 — declares 1980-2000, ships 1990-2000 (declared years without data);
      S010.. — n_tail series declaring 1990-2000 that ship finite 1990-2005.
    Trailing blank rows 2001-2003 on S003 are NOT data (P29 finite-years)."""
    series = {
        "S001": {"name": "Fixture tail", "units": "index", "status": "loaded",
                 "content_type": "time_series", "year_range": [1947, 2024],
                 "subseries": {"S001-A": sub("primary", [1947, 2011])}},
        "S002": {"name": "Fixture short", "units": "index", "status": "loaded",
                 "content_type": "time_series", "year_range": [1980, 2000]},
        "S003": {"name": "Fixture blank tail", "units": "index", "status": "loaded",
                 "content_type": "time_series", "year_range": [1990, 2000]},
    }
    for i in range(n_tail):
        series[f"S{10 + i:03d}"] = {
            "name": f"Fixture undeclared {i}", "units": "index", "status": "loaded",
            "content_type": "time_series", "year_range": [1990, 2000]}
    registry(root, series)
    chopped_wide(root / "chopped" / "S001.csv", ["S001-A"],
                 [[y, 100 + (y - 1947)] for y in range(1947, 2025)])
    chopped_wide(root / "chopped" / "S002.csv", ["S002-A"],
                 [[y, 50 + (y - 1990)] for y in range(1990, 2001)])
    chopped_wide(root / "chopped" / "S003.csv", ["S003-A"],
                 [[y, 7 + (y - 1990) if y <= 2000 else None] for y in range(1990, 2004)])
    for i in range(n_tail):
        chopped_wide(root / "chopped" / f"S{10 + i:03d}.csv", [f"S{10 + i:03d}-A"],
                     [[y, 1 + i + (y - 1990)] for y in range(1990, 2006)])
    return root


def p29b_green(root: Path, n_tail: int = 12) -> Path:
    """The repair: every declared window equals the shipped finite span."""
    p29b_red(root, n_tail)
    obj = json.loads((root / "series_registry.json").read_text(encoding="utf-8"))
    obj["series"]["S001"]["subseries"]["S001-A"]["period"] = [1947, 2024]
    obj["series"]["S002"]["year_range"] = [1990, 2000]
    for i in range(n_tail):
        obj["series"][f"S{10 + i:03d}"]["year_range"] = [1990, 2005]
    write_json(root / "series_registry.json", obj)
    return root


def p29b_cross(root: Path, label_year: int = 2011) -> Path:
    """A cross-section (one episode-year label inside a 1988-2011 study window):
    no "declared years without data" finding; a label OUTSIDE the window is an
    undeclared shipped year (red when label_year=2015)."""
    registry(root, {"S050": {
        "name": "Fixture cross-section", "units": "rate_decimal", "status": "loaded",
        "content_type": "cross_sectional", "year_range": [1988, 2011],
        "subseries": {"S050-x": sub("x", [1988, 2011], "rate_decimal")}}})
    write_text(root / "chopped" / "S050.csv",
               "year,value,subseries_id,country_key\n"
               f"{label_year},0.1,S050-x,AAA\n{label_year},0.2,S050-x,BBB\n")
    return root


# -------------------------------------------------------------------- P43
def _set_mtime(path: Path, when: dt.datetime) -> None:
    ts = when.replace(tzinfo=dt.timezone.utc).timestamp()
    os.utime(path, (ts, ts))


def p43_red(root: Path) -> Path:
    """A 40-day-old whole-module VALIDATION_REPORT under a chopped CSV
    regenerated today; the scoped V03 rerun's evidence file exists but FAILed."""
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
    old = now - dt.timedelta(days=40)
    registry(root, {"S001": {"name": "Fixture", "units": "index", "status": "loaded",
                             "content_type": "time_series", "year_range": [1990, 1991]}})
    vr = write_json(root / "VALIDATION_REPORT.json",
                    {"generated_at": old.isoformat() + "Z", "series": {}})
    _set_mtime(vr, old)
    csv_p = chopped_wide(root / "chopped" / "S001.csv", ["S001-A"],
                         [[1990, 1.0], [1991, 2.0]])
    _set_mtime(csv_p, now - dt.timedelta(hours=2))
    write_json(root / "validation" / "S001.json",
               {"series_id": "S001", "verdict": "FAIL",
                "generated_at": (now - dt.timedelta(hours=1)).isoformat() + "Z"})
    return root


def p43_green(root: Path) -> Path:
    """The repair: the scoped V03 rerun PASSed after the CSV was regenerated."""
    p43_red(root)
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
    write_json(root / "validation" / "S001.json",
               {"series_id": "S001", "verdict": "PASS",
                "generated_at": (now - dt.timedelta(hours=1)).isoformat() + "Z"})
    return root


# --------------------------------------------------------------- P50 / P51
def p5x_exports(root: Path) -> Path:
    """Two exports: the released v1.0.0 (full parity) and a newer staging
    v2.0.0-staging tree missing S002. Default selection scores the staging tree
    (FAIL); `--export-root Outputs/fx_Web_v1.0.0` scores the release (PASS)."""
    registry(root, {
        "S001": {"name": "Fixture one", "units": "index", "status": "loaded",
                 "content_type": "time_series", "publish": True},
        "S002": {"name": "Fixture two", "units": "index", "status": "loaded",
                 "content_type": "time_series", "publish": True},
    })
    rel = root / "Outputs" / "fx_Web_v1.0.0" / "chopped"
    for sid in ("S001", "S002"):
        chopped_wide(rel / f"{sid}.csv", [f"{sid}-A"], [[2000, 1.0], [2001, 2.0]])
    stg = root / "Outputs" / "fx_Web_v2.0.0-staging" / "chopped"
    chopped_wide(stg / "S001.csv", ["S001-A"], [[2000, 1.0], [2001, 2.0]])
    return root


# ======================================================= workstream 2 (P52-P58)
def _ts(delta_days: float = 0) -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=delta_days)) \
        .replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _simple(name: str, **kw) -> dict:
    return {"name": name, "units": "index", "status": "loaded",
            "content_type": "time_series", **kw}


def af2_p52_red(root: Path) -> Path:
    """S900 was purged from module `mod` by the ledger yet is a live registry id
    and still has a live replicator loader; S001 is purged in ANOTHER module
    (`other`), so its reuse here is not a finding."""
    root = root / "mod"
    registry(root, {"S001": _simple("kept"), "S900": _simple("reused purged id")})
    write_text(root / "audit" / "PURGED_SERIES_LEDGER.csv",
               "purged_id,module,verdict,purged_date\n"
               "S900,mod,PURGE-FIXTURE,2026-01-01\n"
               "S001,other,PURGE-FIXTURE,2026-01-01\n")
    write_text(root / "replicator" / "lib" / "L01_S900.py", "# fixture loader\n")
    return root


def af2_p52_green(root: Path) -> Path:
    root = af2_p52_red(root)
    obj = json.loads((root / "series_registry.json").read_text(encoding="utf-8"))
    obj["series"]["S900"]["status"] = "retired:purged"
    write_json(root / "series_registry.json", obj)
    (root / "replicator" / "lib" / "L01_S900.py").unlink()
    return root


def af2_p53_red(root: Path) -> Path:
    """PASS records that did not exercise what they claim, plus unbounded waivers."""
    registry(root, {
        "S001": _simple("missing benchmark"),
        "S002": _simple("missing gross arm", subseries={
            "S002-A": sub("net", [1990, 1999]), "S002-G": sub("gross", [1990, 1999])}),
        "S003": _simple("waived years"),
        "S004": _simple("registry waiver", validation={"waived_years": [1995]}),
        "S005": _simple("anchored arms", subseries={
            "S005-A": sub("a", [1990, 1999]), "S005-B": sub("b", [1990, 1999])},
            validation={"reference_values_by_subseries": {
                "S005-A": {"1990": 1.0}, "S005-B": {"1990": 2.0}}}),
    })
    write_json(root / "VALIDATION_REPORT.json", {"generated_at": _ts(), "results": {
        "S001": {"series_id": "S001", "status": "PASS", "n_pass": 2, "n_fail": 0,
                 "n_missing": 1, "benchmarks": {"checks": [
                     {"year": 1990, "status": "PASS"}, {"year": 1991, "status": "PASS"},
                     {"year": 1992, "status": "MISSING"}]}},
        "S002": {"series_id": "S002", "status": "PASS", "n_pass": 1,
                 "benchmarks": {"checks": [{"year": 1990, "status": "PASS"}]},
                 "variant_anchor": {"subseries": "S002-G", "n_pass": 0, "n_fail": 0,
                                    "checks": []}},
        "S003": {"series_id": "S003", "status": "PASS", "n_pass": 3,
                 "checks": {"known_divergence_years": [1995, 1996]},
                 "benchmarks": {"checks": [{"year": 1990, "status": "PASS"}]}},
        "S005": {"series_id": "S005", "status": "PASS", "n_pass": 1,
                 "benchmarks": {"checks": [{"year": 1990, "subseries": "S005-A",
                                            "status": "PASS"}]}},
    }})
    return root


def af2_p53_green(root: Path) -> Path:
    af2_p53_red(root)
    obj = json.loads((root / "series_registry.json").read_text(encoding="utf-8"))
    obj["series"]["S004"]["validation"] = {"waived_years": [1995],
                                           "waiver_max_abs": 0.01}
    write_json(root / "series_registry.json", obj)
    write_json(root / "VALIDATION_REPORT.json", {"generated_at": _ts(), "results": {
        "S001": {"series_id": "S001", "status": "PASS", "n_pass": 3, "n_fail": 0,
                 "n_missing": 0, "benchmarks": {"checks": [
                     {"year": 1990, "status": "PASS"}, {"year": 1991, "status": "PASS"},
                     {"year": 1992, "status": "PASS"}]}},
        "S002": {"series_id": "S002", "status": "PASS", "n_pass": 2,
                 "benchmarks": {"checks": [{"year": 1990, "status": "PASS"}]},
                 "variant_anchor": {"subseries": "S002-G", "n_pass": 1, "n_fail": 0,
                                    "checks": [{"year": 1990, "status": "PASS"}]}},
        "S003": {"series_id": "S003", "status": "PASS", "n_pass": 3,
                 "checks": {"known_divergence_years": [1995, 1996],
                            "divergence_bound": "abs 1e-9 vs the declared operand identity"},
                 "benchmarks": {"checks": [{"year": 1990, "status": "PASS"}]}},
        "S005": {"series_id": "S005", "status": "PASS", "n_pass": 2,
                 "benchmarks": {"checks": [
                     {"year": 1990, "subseries": "S005-A", "status": "PASS"},
                     {"year": 1990, "subseries": "S005-B", "status": "PASS"}]}},
    }})
    return root


def af2_p54_red(root: Path) -> Path:
    """S001 long form ships (S001-A, 1990) twice with different values; S002 is a
    country panel and S003 a monthly wide file — neither is a duplicate."""
    registry(root, {"S001": _simple("dup"), "S002": _simple("panel"),
                    "S003": _simple("monthly")})
    write_text(root / "chopped" / "S001.csv",
               "year,value,subseries_id,units\n1990,1.0,S001-A,index\n"
               "1990,2.0,S001-A,index\n1991,3.0,S001-A,index\n1991,3.0,S001-A,index\n")
    write_text(root / "chopped" / "S002.csv",
               "year,value,subseries_id,country_key\n1990,1.0,S002-A,AAA\n"
               "1990,5.0,S002-A,BBB\n")
    write_text(root / "chopped" / "S003.csv",
               "country_code,date,S003-A\nXX,1990-01-31,1.0\nXX,1990-02-28,1.5\n")
    return root


def af2_p54_green(root: Path) -> Path:
    af2_p54_red(root)
    write_text(root / "chopped" / "S001.csv",
               "year,value,subseries_id,units\n1990,1.0,S001-A,index\n"
               "1991,3.0,S001-A,index\n")
    return root


def af2_p55_red(root: Path) -> Path:
    """The replicator's bundled registry is stale: S002 differs, S003 is missing;
    a bundled VALIDATION_REPORT has no live counterpart."""
    series = {"S001": _simple("one"), "S002": _simple("two"), "S003": _simple("three")}
    registry(root, series)
    stale = {"S001": _simple("one"), "S002": _simple("two (old name)")}
    write_json(root / "replicator" / "inputs_bundled" / "series_registry.json",
               {"project": root.name, "prefix_scheme": {"primary": "S"}, "series": stale})
    write_json(root / "replicator" / "inputs_bundled" / "VALIDATION_REPORT.json",
               {"results": {}})
    return root


def af2_p55_green(root: Path) -> Path:
    af2_p55_red(root)
    b = root / "replicator" / "inputs_bundled"
    (b / "series_registry.json").write_bytes((root / "series_registry.json").read_bytes())
    write_json(root / "VALIDATION_REPORT.json", {"results": {}})
    (b / "VALIDATION_REPORT.json").write_bytes((root / "VALIDATION_REPORT.json").read_bytes())
    return root


def af2_p56_red(root: Path) -> Path:
    registry(root, {"S001": _simple("one"), "S002": _simple("two")})
    write_json(root / "DIVERGENCE_REGISTER.json", {"divergences": [
        {"divergence_id": "DIV-X001", "status": "registered"},
        {"divergence_id": "DIV-X001", "status": "resolved"},
        {"series_id": "S002", "status": "open"},
        {"divergence_id": "DIV-X003", "status": "RESOLVED__BY_A_LONG_STORY"},
        {"divergence_id": "DIV-X004"},
    ]})
    write_text(root / "code" / "P02_S001.py",
               "# this residual is a registered divergence (DIV-X999)\nX = 1\n")
    write_text(root / "code" / "P02_S002.py",
               "# the gap is a registered deviation\nY = 2\n")
    return root


def af2_p56_green(root: Path) -> Path:
    af2_p56_red(root)
    write_json(root / "DIVERGENCE_REGISTER.json", {"divergences": [
        {"divergence_id": "DIV-X001", "status": "registered"},
        {"divergence_id": "DIV-X002", "status": "resolved", "series_id": "S002"},
        {"divergence_id": "DIV-X003", "status": "resolved",
         "detail": "RESOLVED__BY_A_LONG_STORY"},
        {"divergence_id": "DIV-X004", "status": "open"},
    ]})
    write_text(root / "code" / "P02_S001.py",
               "# this residual is a registered divergence (DIV-X001)\nX = 1\n")
    write_text(root / "code" / "P02_S002.py",
               "# the gap is a registered deviation, see DIV-X002\nY = 2\n")
    return root


def af2_p57_red(root: Path) -> Path:
    registry(root, {
        "S001": _simple("wide", validation={"tolerance_rel": 0.25}),
        "S002": _simple("laundered", validation={"tolerance_rel": 0.001}),
        "S003": _simple("loose code", validation={"tolerance_rel": 0.001}),
    })
    write_json(root / "VALIDATION_REPORT.json", {"results": {
        "S002": {"series_id": "S002", "status": "PASS", "rel_tol": 0.05,
                 "benchmarks": {"checks": [{"year": 1990, "status": "PASS"}]}}}})
    write_text(root / "code" / "V03_S003_loose.py", "rel_tol = 0.05\nabs_tol = 1.0\n")
    return root


def af2_p57_green(root: Path) -> Path:
    af2_p57_red(root)
    obj = json.loads((root / "series_registry.json").read_text(encoding="utf-8"))
    obj["series"]["S001"]["validation"]["tolerance_justification"] = \
        "printed to one significant figure; 25% is the rounding band"
    write_json(root / "series_registry.json", obj)
    write_json(root / "VALIDATION_REPORT.json", {"results": {
        "S002": {"series_id": "S002", "status": "PASS", "rel_tol": 0.001,
                 "benchmarks": {"checks": [{"year": 1990, "status": "PASS"}]}}}})
    write_text(root / "code" / "V03_S003_loose.py", "rel_tol = 0.001\nabs_tol = 1.0\n")
    return root


def af2_p58_red(root: Path) -> Path:
    """GATE_REPORT.md quotes PASS 117 / FAIL 0; the live GATE_REPORT.json says
    116 / 1. A scoped family line and a fenced transcript are not claims."""
    registry(root, {"S001": _simple("one")})
    write_json(root / "gates" / "GATE_REPORT.json",
               {"totals": {"n_checks": 120, "tally": {"PASS": 116, "FAIL": 1, "SKIP": 3}}})
    write_text(root / "gates" / "GATE_REPORT.md",
               "# Gate report of record\n\n**TOTAL 120 | PASS 117 | FAIL 0 | SKIP 3**\n\n"
               "Family verdict: 3 PASS / 1 FAIL.\n\n```\nbaseline: PASS 90 FAIL 9\n```\n")
    return root


def af2_p58_green(root: Path) -> Path:
    af2_p58_red(root)
    write_text(root / "gates" / "GATE_REPORT.md",
               "# Gate report of record\n\n**TOTAL 120 | PASS 116 | FAIL 1 | SKIP 3**\n\n"
               "Family verdict: 3 PASS / 1 FAIL.\n\n```\nbaseline: PASS 90 FAIL 9\n```\n")
    return root


# --------------------------------------------------------- materialization
BUILDERS = {
    "af2_p52_red": af2_p52_red, "af2_p52_green": af2_p52_green,
    "af2_p53_red": af2_p53_red, "af2_p53_green": af2_p53_green,
    "af2_p54_red": af2_p54_red, "af2_p54_green": af2_p54_green,
    "af2_p55_red": af2_p55_red, "af2_p55_green": af2_p55_green,
    "af2_p56_red": af2_p56_red, "af2_p56_green": af2_p56_green,
    "af2_p57_red": af2_p57_red, "af2_p57_green": af2_p57_green,
    "af2_p58_red": af2_p58_red, "af2_p58_green": af2_p58_green,
    "p09b_red": p09b_red, "p09b_green": p09b_green, "p09b_scope": p09b_scope,
    "p09b_outlier": p09b_outlier,
    "p22_red": p22_red, "p22_green": p22_green, "p22_roles": p22_roles,
    "p29b_red": p29b_red, "p29b_green": p29b_green, "p29b_cross": p29b_cross,
    "p43_red": p43_red, "p43_green": p43_green,
    "p5x_exports": p5x_exports,
}


def build_all(dest: Path) -> list[Path]:
    out = []
    for name, fn in BUILDERS.items():
        out.append(fn(dest / name))
    return out


if __name__ == "__main__":
    here = Path(__file__).resolve().parent / "built"
    for p in build_all(here):
        print(p)
