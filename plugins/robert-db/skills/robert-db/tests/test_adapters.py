"""
test_adapters.py — plain-python test runner for adapters.parse_table_csv.

No pytest dependency. Run:  python test_adapters.py
Exit code 0 = all PASS, 1 = at least one FAIL.

Each case asserts the expected convention_code / parse_status and a few
load-bearing extracted fields against a fixture CSV calibrated from REAL
Alpha + Examplia KB conventions.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from adapters import parse_table_csv  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"

# Full CONFIG_SPEC sniff order.
ENABLED = [
    "marker_no_tables", "meta_block_then_data", "meta_cols_embedded",
    "meta_stub_only", "multirow_header", "source_page_col", "plain_data",
]


def _check(name, pt, expect):
    """Return list of failure strings for one case."""
    fails = []
    for key, want in expect.items():
        got = getattr(pt, key, "<<missing>>")
        if callable(want):
            if not want(got):
                fails.append(f"{key}: predicate failed (got {got!r})")
        elif got != want:
            fails.append(f"{key}: expected {want!r}, got {got!r}")
    return fails


def _has_flag(pt, code):
    return any(f[0] == code for f in pt.flags)


CASES = [
    # name, fixture, expectations
    ("marker_no_tables", "marker_no_tables.csv", {
        "convention_code": "marker_no_tables",
        "parse_status": "marker_no_tables",
        "is_marker_file": True,
        "n_rows": 0,
        "title_raw": lambda v: v and "NO TABLES" in v,
    }),
    ("meta_cols_embedded", "meta_cols_embedded.csv", {
        "convention_code": "meta_cols_embedded",
        "parse_status": "ok",
        "n_rows": 4,
        "title_raw": lambda v: v and v.startswith("Depreciation"),
        "page": "17-18",
        "page_basis": "approx",
    }),
    ("meta_stub_only", "meta_stub_only.csv", {
        "convention_code": "meta_stub_only",
        "parse_status": "ok",
        "n_rows": 0,
        "title_raw": lambda v: v and "Summary Statistics" in v,
    }),
    ("meta_block_kv_trilingual", "meta_block_kv_trilingual.csv", {
        "convention_code": "meta_block_then_data",
        "parse_status": "ok",
        "title_raw": lambda v: v and v.startswith("Администрат"),
        "title_translit": lambda v: v and "Administrativno" in v,
        "title_en": lambda v: v and "Administrative-Territorial" in v,
        "units": lambda v: v and "count" in v,
        "page": "1",
        "page_basis": "exact",
        "n_cols": 4,
        "n_rows": 3,   # 3 data rows after the 3-row multilingual header
    }),
    ("meta_block_rowpair_bilingual", "meta_block_rowpair_bilingual.csv", {
        "convention_code": "meta_block_then_data",
        "parse_status": "ok",
        "title_raw": lambda v: v and v.startswith("Вывоз"),
        "title_en": lambda v: v and "Exports from Russia" in v,
        "page": "5",
        "page_basis": "exact",
        "n_rows": 3,
    }),
    ("meta_block_rowpair_rufr", "meta_block_rowpair_rufr.csv", {
        "convention_code": "meta_block_then_data",
        "parse_status": "ok",
        "title_raw": lambda v: v and v.startswith("Исполне"),
        "title_other": lambda v: v and "recettes" in v,
        "title_other_lang": "fr",
        "title_en": None,           # French must NOT be mislabelled as English
        "page": "XI",
        "page_basis": "exact",
        "n_rows": 3,
    }),
    ("multirow_header", "multirow_header.csv", {
        "convention_code": "multirow_header",
        "parse_status": "ok",
        "n_cols": 3,
        "n_rows": 3,
        "headers": lambda h: (h and h[0].header_raw and h[0].header_translit
                              and h[0].header_en),
    }),
    ("source_page_col", "source_page_col.csv", {
        "convention_code": "source_page_col",
        "parse_status": "ok",
        "page": "3",                # constant doc_page lifted
        "page_basis": "exact",
        "n_rows": 4,
        "n_cols": 6,
    }),
    ("plain_data", "plain_data.csv", {
        "convention_code": "plain_data",
        "parse_status": "ok",
        "n_rows": 4,
        "n_cols": 4,
        "title_raw": None,          # plain data captures no title
        "page": None,
    }),
    # FIX 2 (2026-07-15): a comma-free leading title/preamble row must NOT collapse
    # n_cols to 1 for a genuinely multi-column table. The header is detected as the
    # first modal-width row after skipping the 1-column preamble.
    ("preamble_wide_plain", "preamble_wide_plain.csv", {
        "convention_code": "plain_data",
        "parse_status": "ok",
        "n_cols": 4,                # 4, not 1 — the preamble title row is skipped
        "n_rows": 4,
    }),
    ("preamble_source_page", "preamble_source_page.csv", {
        "convention_code": "source_page_col",  # still routes correctly after strip
        "parse_status": "ok",
        "n_cols": 6,                # 6, not 1
        "page": "3",                # constant doc_page still lifted
        "page_basis": "exact",
        "n_rows": 3,
    }),
    # Guard: a genuinely single-column table (modal populated width 1) is left
    # untouched — the strip must not fire and must not eat the sole data column.
    ("single_col_list", "single_col_list.csv", {
        "convention_code": "plain_data",
        "parse_status": "ok",
        "n_cols": 1,
        "n_rows": 4,
    }),
    ("ragged_plain", "ragged_plain.csv", {
        "parse_status": "ragged",
    }),
    ("semicolon_plain", "semicolon_plain.csv", {
        # has page_start attribution col -> source_page_col, semicolon-delimited
        "convention_code": "source_page_col",
        "parse_status": "ok",
        "n_cols": 4,
        "n_rows": lambda v: v >= 3,
    }),
    ("cp1251_plain", "cp1251_plain.csv", {
        "parse_status": lambda v: v in ("ok", "ragged"),
        "convention_code": lambda v: v in ("plain_data", "source_page_col", "multirow_header"),
    }),
    ("empty", "empty.csv", {
        "parse_status": "empty",
    }),
]


def main() -> int:
    results = []
    for name, fname, expect in CASES:
        path = FIX / fname
        if not path.exists():
            results.append((name, ["FIXTURE MISSING: " + str(path)]))
            continue
        try:
            pt = parse_table_csv(path, ENABLED)
        except Exception as e:  # parse_table_csv must never raise
            results.append((name, [f"RAISED: {type(e).__name__}: {e}"]))
            continue
        fails = _check(name, pt, expect)
        results.append((name, fails))

    # special: ragged must also carry RAGGED_ROWS flag
    pt_r = parse_table_csv(FIX / "ragged_plain.csv", ENABLED)
    if not _has_flag(pt_r, "RAGGED_ROWS"):
        results.append(("ragged_flag", ["missing RAGGED_ROWS flag"]))

    # special: marker must NOT emit EMPTY_TABLE
    pt_m = parse_table_csv(FIX / "marker_no_tables.csv", ENABLED)
    if _has_flag(pt_m, "EMPTY_TABLE"):
        results.append(("marker_no_empty_flag", ["marker wrongly flagged EMPTY_TABLE"]))

    # special: cp1251 must record an encoding parse-note flag
    pt_c = parse_table_csv(FIX / "cp1251_plain.csv", ENABLED)
    enc_noted = any("encoding=cp1251" in (f[2] or "") for f in pt_c.flags)
    if not enc_noted:
        results.append(("cp1251_encoding_note", ["missing encoding=cp1251 parse note"]))

    n_pass = sum(1 for _, f in results if not f)
    n_fail = len(results) - n_pass
    print("=" * 64)
    print("  adapters.py fixture tests")
    print("=" * 64)
    for name, fails in results:
        if not fails:
            print(f"  PASS  {name}")
        else:
            print(f"  FAIL  {name}")
            for msg in fails:
                print(f"          - {msg}")
    print("-" * 64)
    print(f"  {n_pass} passed, {n_fail} failed, {len(results)} total")
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
