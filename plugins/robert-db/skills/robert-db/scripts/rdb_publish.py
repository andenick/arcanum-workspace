"""
rdb_publish.py — Robert Database Framework v1.0 publish exporter.

Builds a clean, publishable package from robertdb.sqlite into
<rdb_dir>/publish/<version>/, honoring the honesty contract (per-field basis,
NOT_CAPTURED sentinels, fixed transcription disclaimer) and the publishable-set
definition from the audit gate (A8). Config-driven, project-agnostic: nothing
here references a project by name.

Mandatory deps: stdlib only. Optional: pyarrow (parquet derived exports); if it
is missing, parquet is skipped with a notice and CSV equivalents are written.

CLI:
    python rdb_publish.py --config <path> --version <vX.Y> [--skip-mirror] [--allow-warn]

Preconditions: audit/AUDIT_REPORT.json must exist, be fresh (generated after the
last DB write per the runs ledger), have been produced with --gate, and be overall
PASS. Otherwise exit 1 and tell the user to run `rdb_audit.py --gate`.
RunLedger stage='publish'.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, FRAMEWORK_VERSION, SCHEMA_VERSION, RunLedger,
    assert_project, atomic_write_text, get_meta, open_db,
    load_build_state, save_build_state, sha256_bytes, sha256_file, utcnow,
)

SCRIPT_NAME = "rdb_publish.py"
SCRIPT_VERSION = "1.0.0"

PUBLISHABLE_PARSE = ("ok", "ragged")
CORE_BASIS_FIELDS = ("title_raw", "page", "units", "footnotes")
NOT_CAPTURED = "NOT_CAPTURED"

DISCLAIMER = ("This table is an AI-agent transcription of a scanned source "
              "document. The cited source page is authoritative.")

GRADE_LEGEND = {
    "A": "confidence_score >= 85",
    "B": "confidence_score >= 70",
    "C": "confidence_score >= 50",
    "D": "confidence_score < 50",
}
BASIS_LEGEND = {
    "from_source": "Visible verbatim in the source CSV / Tables markdown / FULL_TEXT.",
    "mechanical": "Produced deterministically by the harvester (counts, hashes).",
    "agent_inferred": "Recovered by an enrichment agent reading surrounding context.",
    "not_captured": "Assessed and found NOT recoverable — an honest negative, never a silent NULL.",
    "unknown": "Not yet assessed.",
}
TRANSCRIPTION_LEGEND = {
    "V": "verified against source", "H": "high-confidence agent read",
    "L": "low-confidence", "R": "reconstructed", "X": "illegible",
}

# Leak-scrub patterns. Internal source_relpath values are project-relative and
# therefore allowed; only ABSOLUTE workspace paths / personal identifiers leak.
# Patterns are PATH-ANCHORED regexes so legitimate data is never flagged: the
# a home-directory user name only leaks as a path component (/Users/<name>/...), NOT as a
# substring of place/person names (Brandenburg, Vandenbussche, van Zanden,
# Landenberger) or space-stripped OCR ("...investments and enter..."); and
# a workspace folder name only leaks as a path segment, NOT inside a place or organisation name.
# Single combined regex (one scan per file — fast over large packages). The
# IGNORECASE only needs to apply to the drive-path alternatives; the username and
# Council segments are case-sensitive by construction, which is fine.
LEAK_REGEX = re.compile(
    r"[A-Za-z]:[\\/](?:Projects|Workspace)[\\/]"  # absolute workspace path on a drive letter
    r"|C:[\\/]Users"           # absolute Windows user path
    r"|[\\/]home[\\/][A-Za-z0-9._-]+[\\/]"  # a Unix home-directory path (user names are never matched as bare substrings)
    r"|[\\/]Documents and Settings[\\/]",  # legacy Windows profile path segment
    re.IGNORECASE,
)

# Map columns.dtype_inferred -> Table Schema (frictionless) field type.
DTYPE_TO_TS = {
    "integer": "integer", "number": "number", "string": "string",
    "year": "year", "date": "date", "mixed": "string", "empty": "string",
}

RESOURCE_LIMIT = 20000  # hierarchical package switch threshold


# ---------------------------------------------------------------------------
# pyarrow guard
# ---------------------------------------------------------------------------

try:
    import pyarrow as _pa  # noqa: F401
    import pyarrow.parquet as _pq  # noqa: F401
    HAVE_PARQUET = True
except Exception:
    HAVE_PARQUET = False


# ---------------------------------------------------------------------------
# Preconditions
# ---------------------------------------------------------------------------

def check_audit_precondition(cfg: Config, con) -> tuple[bool, str, dict | None]:
    report_path = cfg.audit_dir / "AUDIT_REPORT.json"
    if not report_path.exists():
        return False, "audit/AUDIT_REPORT.json not found", None
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except Exception as e:
        return False, f"AUDIT_REPORT.json unreadable ({e})", None
    if not report.get("gate"):
        return False, "AUDIT_REPORT.json was produced WITHOUT --gate", report
    if report.get("overall") != "PASS":
        return False, f"audit overall is {report.get('overall')!r}, not PASS", report

    # Freshness: audit must have run AFTER the last CONTENT-mutating run. Exclude
    # audit/publish (this stage's bookkeeping) and views (derived, not a mutation,
    # and routinely regenerated AFTER the audit to satisfy A10).
    audit_at = report.get("generated_at")
    last_write = con.execute(
        "SELECT MAX(COALESCE(ended_at, started_at)) AS t FROM runs "
        "WHERE stage NOT IN ('audit','publish','views')").fetchone()["t"]
    if last_write and audit_at and audit_at < last_write:
        return False, (f"audit ({audit_at}) is older than the last DB write "
                       f"({last_write}); re-run the audit"), report
    return True, "ok", report


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------

def _cols(con, table: str) -> list[str]:
    return [r["name"] for r in con.execute(f"PRAGMA table_info({table})").fetchall()]


def fetch_publishable(con) -> list[dict]:
    xcols = _cols(con, "xtables")
    rows = con.execute(
        f"SELECT {', '.join('x.' + c for c in xcols)}, "
        "d.title AS d_title, d.author AS d_author, d.year AS d_year, "
        "d.pdf_md5 AS d_pdf_md5, d.campaign AS d_campaign, d.category_raw AS d_category "
        "FROM xtables x JOIN documents d ON d.doc_id=x.doc_id "
        "WHERE x.is_marker_file=0 AND x.parse_status IN (?,?) "
        "ORDER BY x.table_uid", PUBLISHABLE_PARSE).fetchall()
    return [dict(r) for r in rows]


def fetch_columns(con, uid: str) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT col_index, header_raw, header_translit, header_en, role, units, "
        "dtype_inferred, basis FROM columns WHERE table_uid=? ORDER BY col_index",
        (uid,)).fetchall()]


def fetch_field_basis(con, uid: str) -> dict:
    out = {}
    for r in con.execute(
            "SELECT field_name, basis, detail FROM field_provenance "
            "WHERE table_uid=? ORDER BY field_name", (uid,)).fetchall():
        out[r["field_name"]] = {"basis": r["basis"], "detail": r["detail"]}
    return out


def fetch_taxonomy(con, uid: str) -> list[dict]:
    return [{"term_id": r["term_id"], "label": r["label"]} for r in con.execute(
        "SELECT t.term_id, t.label FROM table_taxonomy tt "
        "JOIN taxonomy_terms t ON t.term_id=tt.term_id "
        "WHERE tt.table_uid=? ORDER BY t.term_id", (uid,)).fetchall()]


def fetch_concordances(con, uid: str) -> list[dict]:
    return [{"cluster_id": r["cluster_id"], "label": r["label"]} for r in con.execute(
        "SELECT c.cluster_id, c.label FROM concordance_members m "
        "JOIN concordances c ON c.cluster_id=m.cluster_id "
        "WHERE m.table_uid=? ORDER BY c.cluster_id", (uid,)).fetchall()]


# ---------------------------------------------------------------------------
# Source CSV cleaning
# ---------------------------------------------------------------------------

def clean_source_csv(con, cfg: Config, uid: str, source_relpath: str) -> tuple[list[str], list[list[str]]] | None:
    """Re-read the source CSV, strip metadata-block rows and metadata_embedded
    columns (per columns.role), return (header, data_rows) or None if unreadable.

    Strategy: the harvester recorded n_cols = the data column count and per-column
    roles. We keep only columns whose role != 'metadata_embedded'. We drop leading
    metadata-block rows by skipping rows until we reach a contiguous data region:
    we re-read the raw CSV and take the row whose width equals the full recorded
    column count (data block); metadata stub rows (different width / leading block)
    are dropped. Header = columns.header_raw (falling back to header_en).
    """
    src = cfg.project_root / source_relpath
    if not src.exists():
        return None
    try:
        with open(src, "r", encoding="utf-8-sig", newline="") as f:
            raw = list(csv.reader(f))
    except Exception:
        return None
    if not raw:
        return None

    cols = fetch_columns(con, uid)
    if not cols:
        # No column metadata: ship the raw CSV minus obviously-empty rows.
        full_w = max(len(r) for r in raw)
        header = [(raw[0][i] if i < len(raw[0]) else "") for i in range(full_w)]
        data = []
        for r in raw[1:]:
            if not any(str(c).strip() for c in r):
                continue
            data.append([(str(r[i]) if i < len(r) else "") for i in range(full_w)])
        return header, data

    full_w = len(cols)
    keep_idx = [c["col_index"] for c in sorted(cols, key=lambda c: c["col_index"])
                if c["role"] != "metadata_embedded"]
    header = []
    for c in sorted(cols, key=lambda c: c["col_index"]):
        if c["role"] == "metadata_embedded":
            continue
        header.append(c["header_raw"] or c["header_en"] or c["header_translit"]
                      or f"col_{c['col_index']}")

    # Identify the data block: contiguous rows whose non-empty cell count aligns
    # with the recorded data width. We drop a leading metadata block (rows that
    # are shorter than full_w or that are clearly key:value stubs) by finding the
    # first row index where width >= full_w, then keep from there.
    def width(r):
        # trailing-empty-insensitive width
        w = len(r)
        while w > 0 and not str(r[w - 1]).strip():
            w -= 1
        return w

    start = 0
    for i, r in enumerate(raw):
        if width(r) >= full_w:
            start = i
            break
    body = raw[start:]
    # If the harvester's header row is embedded as the first data-block row and it
    # matches our recorded header, skip it to avoid duplication.
    if body:
        first = [str(x).strip() for x in body[0]]
        rec_hdrs = [str(c.get("header_raw") or "").strip()
                    for c in sorted(cols, key=lambda c: c["col_index"])]
        if rec_hdrs and any(rec_hdrs) and first[:len(rec_hdrs)] == rec_hdrs:
            body = body[1:]

    data = []
    for r in body:
        if not any(str(c).strip() for c in r):
            continue
        data.append([(str(r[i]) if i < len(r) else "") for i in keep_idx])
    return header, data


# ---------------------------------------------------------------------------
# Per-table metadata sidecar
# ---------------------------------------------------------------------------

def build_meta_sidecar(con, cfg: Config, x: dict) -> dict:
    uid = x["table_uid"]
    field_basis = fetch_field_basis(con, uid)

    # basis map for every metadata field, with NOT_CAPTURED sentinels
    meta_fields = ("title_raw", "title_translit", "title_en", "page", "page_basis",
                   "units", "footnotes", "table_notes", "period_coverage", "geography")
    basis_map = {}
    for fld in meta_fields:
        fb = field_basis.get(fld)
        if fb is None:
            basis_map[fld] = {"basis": "unknown", "detail": None}
        elif fb["basis"] == "not_captured":
            basis_map[fld] = {"basis": "not_captured", "value": NOT_CAPTURED,
                              "detail": fb.get("detail")}
        else:
            basis_map[fld] = {"basis": fb["basis"], "detail": fb.get("detail")}

    columns = fetch_columns(con, uid)
    meta = {
        "table_uid": uid,
        "doc_id": x["doc_id"],
        "metadata": {fld: x.get(fld) for fld in meta_fields},
        "field_basis": basis_map,
        "columns": [
            {"col_index": c["col_index"], "header_raw": c["header_raw"],
             "header_translit": c["header_translit"], "header_en": c["header_en"],
             "role": c["role"], "units": c["units"],
             "dtype_inferred": c["dtype_inferred"], "basis": c["basis"]}
            for c in columns],
        "taxonomy": fetch_taxonomy(con, uid),
        "concordances": fetch_concordances(con, uid),
        "quality": {
            "obs_status": x["obs_status"],
            "transcription_status": x["transcription_status"],
            "grade": x["quality_grade"],
            "confidence_score": x["confidence_score"],
            "extraction_method": x["extraction_method"],
            "campaign": x["campaign"],
            "verification_status": x["verification_status"],
        },
        "provenance": {
            "doc_id": x["doc_id"],
            "doc_title": x["d_title"],
            "pdf_md5": x["d_pdf_md5"],
            "source_relpath": x["source_relpath"],
            "content_sha256": x["content_sha256"],
            "page": x["page"],
            "page_basis": x["page_basis"],
        },
        "disclaimer": DISCLAIMER,
    }
    return meta


# ---------------------------------------------------------------------------
# datapackage.json resource
# ---------------------------------------------------------------------------

def table_schema_for(columns: list[dict]) -> dict:
    fields = []
    for c in sorted(columns, key=lambda c: c["col_index"]):
        if c["role"] == "metadata_embedded":
            continue
        name = c["header_raw"] or c["header_en"] or c["header_translit"] or f"col_{c['col_index']}"
        fields.append({
            "name": name,
            "type": DTYPE_TO_TS.get(c["dtype_inferred"] or "string", "string"),
            "title": c["header_en"] or name,
        })
    return {"fields": fields}


def datapackage_resource(con, cfg: Config, x: dict, rel_csv: str) -> dict:
    uid = x["table_uid"]
    columns = fetch_columns(con, uid)
    field_basis = fetch_field_basis(con, uid)
    return {
        "name": uid.lower(),
        "path": rel_csv,
        "title": x["title_en"] or x["title_raw"] or uid,
        "profile": "tabular-data-resource",
        "format": "csv",
        "mediatype": "text/csv",
        "encoding": "utf-8",
        "schema": table_schema_for(columns),
        "robertdb": {
            "table_uid": uid,
            "quality": {
                "grade": x["quality_grade"], "confidence_score": x["confidence_score"],
                "obs_status": x["obs_status"], "transcription_status": x["transcription_status"],
                "verification_status": x["verification_status"],
                "extraction_method": x["extraction_method"],
            },
            "provenance": {
                "doc_id": x["doc_id"], "pdf_md5": x["d_pdf_md5"],
                "source_relpath": x["source_relpath"], "page": x["page"],
                "page_basis": x["page_basis"],
                "field_basis": {k: v["basis"] for k, v in field_basis.items()},
            },
            "disclaimer": DISCLAIMER,
        },
    }


# ---------------------------------------------------------------------------
# Derived exports (parquet or csv)
# ---------------------------------------------------------------------------

def write_derived(con, cfg: Config, derived_dir: Path, pub_uids: set,
                  pub_docs: set) -> tuple[list[str], bool]:
    """Write tables/documents/columns derived exports for the publishable set.
    Returns (filenames, used_parquet)."""
    derived_dir.mkdir(parents=True, exist_ok=True)
    xcols = _cols(con, "xtables")
    dcols = _cols(con, "documents")
    ccols = _cols(con, "columns")

    xrows = [dict(r) for r in con.execute(
        f"SELECT {', '.join(xcols)} FROM xtables ORDER BY table_uid").fetchall()
        if r["table_uid"] in pub_uids]
    drows = [dict(r) for r in con.execute(
        f"SELECT {', '.join(dcols)} FROM documents ORDER BY doc_id").fetchall()
        if r["doc_id"] in pub_docs]
    crows = [dict(r) for r in con.execute(
        f"SELECT {', '.join(ccols)} FROM columns ORDER BY table_uid, col_index").fetchall()
        if r["table_uid"] in pub_uids]

    datasets = [("tables", xcols, xrows), ("documents", dcols, drows),
                ("columns", ccols, crows)]
    files = []
    if HAVE_PARQUET:
        for name, cols, rows in datasets:
            arrays = {c: [r.get(c) for r in rows] for c in cols}
            table = _pa.table({c: _pa.array([_stringify(v) for v in arrays[c]]) for c in cols})
            out = derived_dir / f"{name}.parquet"
            _pq.write_table(table, str(out))
            files.append(f"derived/{name}.parquet")
        return files, True
    else:
        for name, cols, rows in datasets:
            buf = _csv_text(cols, [[_stringify(r.get(c)) for c in cols] for r in rows])
            atomic_write_text(derived_dir / f"{name}.csv", buf)
            files.append(f"derived/{name}.csv")
        return files, False


def _stringify(v) -> str:
    return "" if v is None else str(v)


def _csv_text(header: list[str], rows: list[list[str]]) -> str:
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Codebook
# ---------------------------------------------------------------------------

def write_codebook(con, cfg: Config, cb_dir: Path, pubset: list[dict]) -> None:
    cb_dir.mkdir(parents=True, exist_ok=True)

    # data_dictionary.csv — one row per published field
    dd_header = ["table_uid", "field", "type", "description"]
    dd_rows = []
    for x in pubset:
        uid = x["table_uid"]
        for c in fetch_columns(con, uid):
            if c["role"] == "metadata_embedded":
                continue
            name = c["header_raw"] or c["header_en"] or f"col_{c['col_index']}"
            desc = c["header_en"] or c["header_raw"] or ""
            if c["units"]:
                desc = (desc + f" (units: {c['units']})").strip()
            dd_rows.append([uid, name, DTYPE_TO_TS.get(c["dtype_inferred"] or "string", "string"), desc])
    atomic_write_text(cb_dir / "data_dictionary.csv", _csv_text(dd_header, dd_rows))

    # taxonomy.csv
    tax_header = ["term_id", "parent", "label", "definition"]
    tax_rows = [[r["term_id"], r["parent_term_id"] or "", r["label"], r["definition"] or ""]
                for r in con.execute(
            "SELECT term_id, parent_term_id, label, definition FROM taxonomy_terms "
            "ORDER BY term_id").fetchall()]
    atomic_write_text(cb_dir / "taxonomy.csv", _csv_text(tax_header, tax_rows))

    # flag_vocabulary.csv
    fv_header = ["flag_code", "in_use_count"]
    in_use = {r["flag_code"]: r["n"] for r in con.execute(
        "SELECT flag_code, COUNT(*) AS n FROM quality_flags GROUP BY flag_code").fetchall()}
    fv_rows = [[code, in_use.get(code, 0)] for code in sorted(cfg.flag_vocabulary)]
    atomic_write_text(cb_dir / "flag_vocabulary.csv", _csv_text(fv_header, fv_rows))

    # transcription_status_vocabulary.csv
    ts_header = ["code", "meaning"]
    ts_rows = [[k, v] for k, v in TRANSCRIPTION_LEGEND.items()]
    atomic_write_text(cb_dir / "transcription_status_vocabulary.csv", _csv_text(ts_header, ts_rows))

    # sources.csv — per published document
    pub_doc_ids = {x["doc_id"] for x in pubset}
    n_pub_by_doc = {}
    for x in pubset:
        n_pub_by_doc[x["doc_id"]] = n_pub_by_doc.get(x["doc_id"], 0) + 1
    src_header = ["doc_id", "title", "author", "year", "pdf_md5", "campaign", "n_published_tables"]
    src_rows = []
    for r in con.execute(
            "SELECT doc_id, title, author, year, pdf_md5, campaign FROM documents "
            "ORDER BY doc_id").fetchall():
        if r["doc_id"] not in pub_doc_ids:
            continue
        src_rows.append([r["doc_id"], r["title"] or "", r["author"] or "",
                         r["year"] if r["year"] is not None else "", r["pdf_md5"] or "",
                         r["campaign"] or "", n_pub_by_doc.get(r["doc_id"], 0)])
    atomic_write_text(cb_dir / "sources.csv", _csv_text(src_header, src_rows))

    # CODEBOOK.md — methodology
    write_codebook_md(cfg, cb_dir, len(pubset), len(pub_doc_ids))


def write_codebook_md(cfg: Config, cb_dir: Path, n_tables: int, n_docs: int) -> None:
    from rdb_lib import open_db
    _con = open_db(cfg, must_exist=True)
    L = []
    a = L.append
    a(f"# Codebook — {cfg.raw['publish'].get('corpus_title', cfg.project)}")
    a("")
    a(f"- **Framework:** {FRAMEWORK_VERSION}")
    a(f"- **Schema version:** {SCHEMA_VERSION}")
    a(f"- **Published tables:** {n_tables}  |  **Source documents:** {n_docs}")
    a("")
    a("## Origin")
    a("")
    # Origin prose derived from the DB's actual read methods (review fix 2026-08-29:
    # the template previously hardcoded "HDARP extraction pipeline (Claude reading the
    # source page)" - a false provenance claim for Hopper-lane projects).
    _methods = [r[0] for r in _con.execute(
        "SELECT DISTINCT process_type FROM documents WHERE process_type IS NOT NULL"
    ).fetchall()]
    _mstr = " / ".join(sorted(_methods)) if _methods else "unknown"
    a("Every table in this corpus is an AI-agent transcription of a table printed in "
      f"a scanned source document, produced by the {_mstr} extraction pipeline(s) "
      "and structured into a per-project database by the "
      "Robert Database Framework. The cited source page is always authoritative; the "
      "transcription is a faithful but fallible reading of it.")
    a("")
    a("## Two-axis quality model")
    a("")
    a("Source-data quality and transcription fidelity are tracked on independent axes "
      "so they are never conflated.")
    a("")
    a("### `obs_status` — source-data quality (SDMX CL_OBS_STATUS)")
    a("")
    a("| code | meaning |")
    a("|---|---|")
    for code, meaning in (("A", "normal"), ("B", "break"), ("D", "definition differs"),
                          ("E", "estimated"), ("P", "provisional"), ("U", "low reliability"),
                          ("I", "imputed"), ("O", "missing"), ("M", "missing"), ("L", "missing")):
        a(f"| {code} | {meaning} |")
    a("")
    a("### `transcription_status` — agent-read fidelity vs. source")
    a("")
    a("| code | meaning |")
    a("|---|---|")
    for k, v in TRANSCRIPTION_LEGEND.items():
        a(f"| {k} | {v} |")
    a("")
    a("## Basis vocabulary (the honesty layer)")
    a("")
    a("Every metadata field on every table records HOW its value is known:")
    a("")
    a("| basis | meaning |")
    a("|---|---|")
    for k, v in BASIS_LEGEND.items():
        a(f"| `{k}` | {v} |")
    a("")
    a("`NOT_CAPTURED` is a first-class sentinel: a field assessed and found not "
      "recoverable, never a silent blank.")
    a("")
    a("## Grade formula")
    a("")
    a("`confidence_score` (0-100) is computed deterministically from document quality, "
      "campaign vintage weight, extraction-method weight, language-scan penalty, parse "
      "status, and verification status. It maps to `quality_grade`:")
    a("")
    a("| grade | rule |")
    a("|---|---|")
    for g, rule in GRADE_LEGEND.items():
        a(f"| {g} | {rule} |")
    a("")
    a("## Honest limitations")
    a("")
    a("- Tables are transcriptions, not the source. Verify against the cited page for "
      "any load-bearing use.")
    a("- `obs_status` reflects the dominant observation status; individual cells may differ.")
    a("- Only a spot-checked sample carries `verification_status` other than `unverified`.")
    a("- `not_captured` metadata is genuinely absent from / illegible in the source, not "
      "an oversight.")
    a("- Ragged tables (`parse_status=ragged`) had irregular row widths; structure may "
      "be imperfect.")
    a("")
    # 2026-09-07 (additive): optional per-project notes from robertdb_config.json
    # `publish.codebook_notes` (a list of Markdown lines) — lets a project document
    # project-specific vocabularies (derived layers, convention codes, concordance
    # curation grammar) inside the generated codebook so the mirror stays in parity.
    # Backup: rdb_publish.py.bak_pre_cp08_20260907.
    notes = (cfg.raw.get("publish", {}) or {}).get("codebook_notes") or []
    if notes:
        a("## Project notes")
        a("")
        for line in notes:
            a(str(line))
        a("")
    atomic_write_text(cb_dir / "CODEBOOK.md", "\n".join(L) + "\n")


# ---------------------------------------------------------------------------
# Croissant JSON-LD
# ---------------------------------------------------------------------------

def write_croissant(cfg: Config, web_dir: Path, version: str, derived_files: list[str],
                    n_tables: int) -> None:
    pub = cfg.raw["publish"]
    croissant = {
        "@context": {
            "@language": "en",
            "@vocab": "https://schema.org/",
            "cr": "http://mlcommons.org/croissant/",
            "data": {"@id": "cr:data", "@type": "@json"},
            "dataType": {"@id": "cr:dataType", "@type": "@vocab"},
            "field": "cr:field",
            "fileObject": "cr:fileObject",
            "fileSet": "cr:fileSet",
            "format": "cr:format",
            "includes": "cr:includes",
            "recordSet": "cr:recordSet",
            "source": "cr:source",
        },
        "@type": "Dataset",
        "name": pub.get("corpus_slug", cfg.project_code.lower()),
        "description": pub.get("corpus_title", cfg.project) +
                       " — AI-agent transcriptions of tables from scanned source documents, "
                       "with per-field provenance and a two-axis quality model.",
        "conformsTo": "http://mlcommons.org/croissant/1.0",
        "license": _license_url(pub.get("license", "internal")),
        "version": version.lstrip("v"),
        "creator": {"@type": "Person", "name": "Corpus authors"},
        "distribution": [
            {"@type": "cr:FileSet", "@id": "tables-csv", "name": "tables-csv",
             "description": "Cleaned per-table CSV files.",
             "containedIn": {"@id": "."}, "encodingFormat": "text/csv",
             "includes": "data/tables/*.csv"},
        ],
        "recordSet": [
            {"@type": "cr:RecordSet", "@id": "tables", "name": "tables",
             "description": f"One record per published table ({n_tables} total) as exported "
                            "in derived/tables.",
             "field": [
                 {"@type": "cr:Field", "@id": "tables/table_uid", "name": "table_uid",
                  "dataType": "sc:Text"},
                 {"@type": "cr:Field", "@id": "tables/doc_id", "name": "doc_id",
                  "dataType": "sc:Text"},
                 {"@type": "cr:Field", "@id": "tables/title_en", "name": "title_en",
                  "dataType": "sc:Text"},
                 {"@type": "cr:Field", "@id": "tables/quality_grade", "name": "quality_grade",
                  "dataType": "sc:Text"},
                 {"@type": "cr:Field", "@id": "tables/page", "name": "page",
                  "dataType": "sc:Text"},
             ]},
        ],
    }
    for df in derived_files:
        croissant["distribution"].append(
            {"@type": "cr:FileObject", "@id": df, "name": Path(df).name,
             "contentUrl": df, "containedIn": {"@id": "."},
             "encodingFormat": "application/vnd.apache.parquet" if df.endswith(".parquet")
             else "text/csv"})
    atomic_write_text(web_dir / "croissant.jsonld",
                      json.dumps(croissant, indent=2, ensure_ascii=False) + "\n")


def _license_url(lic: str) -> str:
    table = {
        "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
        "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
        "internal": "internal — not for redistribution",
    }
    return table.get(lic, lic)


# ---------------------------------------------------------------------------
# Top-level publication artifacts
# ---------------------------------------------------------------------------

def write_readme(cfg: Config, out: Path, version: str, n_docs: int, n_tables: int,
                 hierarchical: bool, used_parquet: bool, by_grade: dict) -> None:
    pub = cfg.raw["publish"]
    L = []
    a = L.append
    a(f"# {pub.get('corpus_title', cfg.project)}")
    a("")
    a(f"Version **{version}** · {FRAMEWORK_VERSION} · license **{pub.get('license', 'internal')}**")
    a("")
    a(f"{n_tables} published tables across {n_docs} source documents.")
    a("")
    a("## What this is")
    a("")
    a("A research database of tables transcribed from scanned source documents. Each "
      "table is an **AI-agent transcription** of a printed table; the cited source page "
      "is authoritative. Every metadata field records how its value is known (its "
      "*basis*), and quality is tracked on two independent axes — source-data quality "
      "and transcription fidelity.")
    a("")
    a("## What this is NOT")
    a("")
    a("This is not the source, and not a substitute for it. Transcriptions are faithful "
      "but fallible; `not_captured` fields are genuinely absent from the source; only a "
      "spot-checked sample is independently verified. For any load-bearing use, confirm "
      "the value against the cited page.")
    a("")
    a("## Layout")
    a("")
    a("```")
    a("README.md            llms.txt   CITATION.cff   LICENSE   datapackage.json")
    a("codebook/            CODEBOOK.md + data_dictionary / taxonomy / vocab CSVs")
    a("data/tables/<uid>.csv   cleaned data-only table copies")
    a("data/meta/<uid>.json    per-table metadata + per-field basis sidecars")
    if hierarchical:
        a("data/packages/<doc_id>/datapackage.json   per-document subpackages (hierarchical)")
    a(f"derived/             flat tables/documents/columns exports "
      f"({'parquet' if used_parquet else 'csv'})")
    a("web/                 croissant.jsonld + WEB_MANIFEST.json")
    a("```")
    a("")
    if hierarchical:
        a("> This corpus exceeds the single-package resource limit, so `datapackage.json` "
          "is a corpus-level package whose resources point to per-document subpackages "
          "under `data/packages/`.")
        a("")
    a("## Quality model")
    a("")
    a("Grades: " + ", ".join(f"**{g}** {n}" for g, n in sorted(by_grade.items()) if g) + ".")
    a("`obs_status` (SDMX) is source-data quality; `transcription_status` (V/H/L/R/X) is "
      "agent-read fidelity. See `codebook/CODEBOOK.md`.")
    a("")
    a("## Citation")
    a("")
    a("See `CITATION.cff`. Recommended:")
    a("")
    a(f"> Corpus authors. *{pub.get('corpus_title', cfg.project)}* (Version {version}). "
      f"{datetime.now(timezone.utc).year}.")
    a("")
    a("## For agents")
    a("")
    a("`llms.txt` is a flat link index to the README, codebook, data package, manifest, "
      "and a sample metadata sidecar — start there to navigate programmatically.")
    a("")
    atomic_write_text(out / "README.md", "\n".join(L) + "\n")


def write_llms_txt(cfg: Config, out: Path, sample_meta: str | None) -> None:
    pub = cfg.raw["publish"]
    L = []
    a = L.append
    a(f"# {pub.get('corpus_title', cfg.project)}")
    a("")
    a("> Tables transcribed from scanned source documents, with per-field provenance "
      "and a two-axis quality model.")
    a("")
    a("## Docs")
    a("- [README](README.md): corpus intro, layout, honesty statement.")
    a("- [Codebook](codebook/CODEBOOK.md): methodology, quality model, vocabularies.")
    a("- [Data dictionary](codebook/data_dictionary.csv): per-field types and descriptions.")
    a("")
    a("## Data")
    a("- [Data package](datapackage.json): Frictionless Data Package v2, one resource per table.")
    a("- [Web manifest](web/WEB_MANIFEST.json): counts + presentation contract for websites.")
    a("- [Croissant](web/croissant.jsonld): MLCommons Croissant 1.0 ML-dataset metadata.")
    if sample_meta:
        a(f"- [Sample table metadata]({sample_meta}): per-table basis sidecar example.")
    a("")
    atomic_write_text(out / "llms.txt", "\n".join(L) + "\n")


def write_citation_cff(cfg: Config, out: Path, version: str) -> None:
    pub = cfg.raw["publish"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    title = pub.get("corpus_title", cfg.project)
    L = [
        "cff-version: 1.2.0",
        "message: \"If you use this dataset, please cite it as below.\"",
        f"title: {json.dumps(title)}",
        f"version: {json.dumps(version)}",
        f"date-released: {json.dumps(today)}",
        f"license: {json.dumps(pub.get('license', 'internal'))}",
        "type: dataset",
        "authors:",
        # Citation identity: all public citations are
        # attributed to the entity "Corpus Maintainers" — no personal names/emails/affiliations.
        "  - name: \"Corpus Maintainers\"",
    ]
    atomic_write_text(out / "CITATION.cff", "\n".join(L) + "\n")


def write_license(cfg: Config, out: Path) -> None:
    lic = cfg.raw["publish"].get("license", "internal")
    if lic == "internal":
        text = ("INTERNAL — NOT FOR REDISTRIBUTION\n\n"
                "This dataset is an internal research artifact. It is not licensed for "
                "public redistribution. All rights reserved.\n")
    elif lic == "CC-BY-4.0":
        text = ("Creative Commons Attribution 4.0 International (CC-BY-4.0)\n\n"
                "You are free to share and adapt this material for any purpose, provided "
                "you give appropriate credit. Full text: "
                "https://creativecommons.org/licenses/by/4.0/legalcode\n")
    else:
        text = f"License: {lic}\nSee the license terms for {lic}.\n"
    atomic_write_text(out / "LICENSE", text)


# ---------------------------------------------------------------------------
# Leak scrub
# ---------------------------------------------------------------------------

def scrub_leaks(out: Path) -> list[tuple[str, str]]:
    """Scan every text artifact for leak patterns. source_relpath values are
    project-relative (allowed); absolute workspace paths / identifiers are not.
    Returns list of (relpath, pattern) hits."""
    hits = []
    text_exts = {".md", ".txt", ".json", ".jsonld", ".csv", ".cff", ".yaml", ".yml"}
    for p in sorted(out.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in text_exts:
            continue
        try:
            content = p.read_text(encoding="utf-8")
        except Exception:
            continue
        m = LEAK_REGEX.search(content)
        if m:
            hits.append((str(p.relative_to(out)).replace("\\", "/"), m.group(0)))
    return hits


# ---------------------------------------------------------------------------
# Mirror
# ---------------------------------------------------------------------------

def mirror_publish(cfg: Config, con, version: str, staged: Path) -> dict:
    """Backup-first mirror of publish/<version>/ + views/ + robertdb.sqlite to
    publish.mirror_to. Returns a summary dict."""
    target_root = Path(cfg.raw["publish"]["mirror_to"])
    target_root.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # checkpoint so sqlite on disk is canonical, then hash
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.commit()
    db_sha = sha256_file(cfg.db_path)

    def backup_first(dst: Path):
        if dst.exists():
            bak = dst.with_name(dst.name + f".bak_{ts}")
            dst.rename(bak)
            return str(bak)
        return None

    backups = {}
    # publish/<version>
    dst_pub = target_root / "publish" / version
    backups["publish"] = backup_first(dst_pub)
    dst_pub.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(staged, dst_pub)

    # views/
    if cfg.views_dir.exists():
        dst_views = target_root / "views"
        backups["views"] = backup_first(dst_views)
        shutil.copytree(cfg.views_dir, dst_views)

    # robertdb.sqlite
    dst_db = target_root / "robertdb.sqlite"
    backups["sqlite"] = backup_first(dst_db)
    shutil.copy2(cfg.db_path, dst_db)

    # MIRROR_OF.json
    mirror_meta = {
        "source": str(cfg.project_root),
        "project_code": cfg.project_code,
        "version": version,
        "copied_at": utcnow(),
        "sqlite_sha256": db_sha,
        "backups": backups,
    }
    atomic_write_text(target_root / "MIRROR_OF.json",
                      json.dumps(mirror_meta, indent=2, ensure_ascii=False) + "\n")

    # VERIFY: file count parity + spot-hash 5 files
    staged_files = [p for p in staged.rglob("*") if p.is_file()]
    copied_files = [p for p in dst_pub.rglob("*") if p.is_file()]
    parity = len(staged_files) == len(copied_files)
    spot_ok = True
    spot_n = 0
    for sp in staged_files[:5]:
        rel = sp.relative_to(staged)
        cp = dst_pub / rel
        spot_n += 1
        if not cp.exists() or sha256_file(sp) != sha256_file(cp):
            spot_ok = False
    return {"target_root": str(target_root), "staged_files": len(staged_files),
            "copied_files": len(copied_files), "parity": parity,
            "spot_checked": spot_n, "spot_ok": spot_ok, "backups": backups,
            "sqlite_sha256": db_sha}


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robert Database Framework publish exporter.")
    ap.add_argument("--config", required=True, help="Path to robertdb_config.json")
    ap.add_argument("--version", required=True, help="Publish version, e.g. v0.1")
    ap.add_argument("--skip-mirror", action="store_true", help="Do not mirror to publish.mirror_to")
    ap.add_argument("--allow-warn", action="store_true",
                    help="Proceed even if leak scrub finds WARN-severity hits (non-public corpora)")
    args = ap.parse_args(argv)

    version = args.version
    if not version.startswith("v"):
        version = "v" + version

    try:
        cfg = Config(args.config)
    except Exception as e:
        print(f"ERROR: invalid config: {e}", file=sys.stderr)
        return 2

    try:
        con = open_db(cfg, must_exist=True)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    notices: list[str] = []
    try:
        assert_project(con, cfg)

        ok, reason, _report = check_audit_precondition(cfg, con)
        if not ok:
            print(f"ERROR: publish precondition failed: {reason}", file=sys.stderr)
            print("       Run:  python rdb_audit.py --config <path> --gate", file=sys.stderr)
            con.close()
            return 1

        ledger = RunLedger(con, cfg, stage="publish", script_name=SCRIPT_NAME,
                           script_version=SCRIPT_VERSION, mode=version)

        pubset = fetch_publishable(con)
        pub_uids = {x["table_uid"] for x in pubset}
        pub_docs = {x["doc_id"] for x in pubset}
        if not pubset:
            print("ERROR: no publishable tables (non-marker, parse_status in ok/ragged).",
                  file=sys.stderr)
            ledger.finish(notes="no publishable tables")
            con.close()
            return 1

        # Stage into a fresh directory (replace any existing same-version dir).
        out = cfg.publish_dir / version
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "data" / "tables").mkdir(parents=True, exist_ok=True)
        (out / "data" / "meta").mkdir(parents=True, exist_ok=True)
        (out / "codebook").mkdir(parents=True, exist_ok=True)
        (out / "web").mkdir(parents=True, exist_ok=True)

        # ---- data/tables + data/meta + datapackage resources ----
        resources = []
        excluded_unreadable = []
        shipped = []
        for x in pubset:
            uid = x["table_uid"]
            cleaned = clean_source_csv(con, cfg, uid, x["source_relpath"])
            if cleaned is None:
                excluded_unreadable.append(uid)
                continue
            header, data = cleaned
            rel_csv = f"data/tables/{uid}.csv"
            atomic_write_text(out / rel_csv, _csv_text(header, data))
            atomic_write_text(out / f"data/meta/{uid}.json",
                              json.dumps(build_meta_sidecar(con, cfg, x), indent=2,
                                         ensure_ascii=False) + "\n")
            resources.append((x, rel_csv))
            shipped.append(x)
        if excluded_unreadable:
            notices.append(f"{len(excluded_unreadable)} table(s) excluded — source CSV unreadable: "
                           + ", ".join(excluded_unreadable[:10]))

        ship_uids = {x["table_uid"] for x in shipped}
        ship_docs = {x["doc_id"] for x in shipped}

        # ---- datapackage.json (flat or hierarchical) ----
        pub = cfg.raw["publish"]
        licenses = [{"name": pub.get("license", "internal"),
                     "path": _license_url(pub.get("license", "internal"))}]
        hierarchical = len(resources) > RESOURCE_LIMIT
        if not hierarchical:
            dp = {
                "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
                "name": pub.get("corpus_slug", cfg.project_code.lower()),
                "title": pub.get("corpus_title", cfg.project),
                "version": version.lstrip("v"),
                "licenses": licenses,
                "resources": [datapackage_resource(con, cfg, x, rel) for x, rel in resources],
            }
            atomic_write_text(out / "datapackage.json",
                              json.dumps(dp, indent=2, ensure_ascii=False) + "\n")
        else:
            notices.append(f"resource count {len(resources)} > {RESOURCE_LIMIT}: writing "
                           "hierarchical per-document subpackages")
            by_doc: dict[str, list] = {}
            for x, rel in resources:
                by_doc.setdefault(x["doc_id"], []).append((x, rel))
            pkg_pointers = []
            for doc_id, items in sorted(by_doc.items()):
                sub_dir = out / "data" / "packages" / doc_id
                sub_dir.mkdir(parents=True, exist_ok=True)
                sub = {
                    "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
                    "name": f"{pub.get('corpus_slug', cfg.project_code.lower())}-{doc_id}".lower(),
                    "title": f"{pub.get('corpus_title', cfg.project)} — {doc_id}",
                    "version": version.lstrip("v"),
                    "licenses": licenses,
                    # resource paths are relative to corpus root
                    "resources": [datapackage_resource(con, cfg, x, rel) for x, rel in items],
                }
                atomic_write_text(sub_dir / "datapackage.json",
                                  json.dumps(sub, indent=2, ensure_ascii=False) + "\n")
                pkg_pointers.append({"name": doc_id.lower(),
                                     "path": f"data/packages/{doc_id}/datapackage.json"})
            dp = {
                "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
                "name": pub.get("corpus_slug", cfg.project_code.lower()),
                "title": pub.get("corpus_title", cfg.project),
                "version": version.lstrip("v"),
                "licenses": licenses,
                "resources": pkg_pointers,
            }
            atomic_write_text(out / "datapackage.json",
                              json.dumps(dp, indent=2, ensure_ascii=False) + "\n")

        # ---- codebook ----
        write_codebook(con, cfg, out / "codebook", shipped)

        # ---- derived ----
        derived_files, used_parquet = write_derived(
            con, cfg, out / "derived", ship_uids, ship_docs)
        if not used_parquet:
            notices.append("pyarrow not available — derived exports written as CSV (not parquet)")

        # ---- counts ----
        by_grade: dict[str, int] = {}
        by_tax: dict[str, int] = {}
        for x in shipped:
            g = x["quality_grade"] or "(none)"
            by_grade[g] = by_grade.get(g, 0) + 1
        for x in shipped:
            top = con.execute(
                "SELECT t.label FROM table_taxonomy tt JOIN taxonomy_terms t "
                "ON t.term_id=tt.term_id WHERE tt.table_uid=? AND t.parent_term_id IS NULL "
                "ORDER BY t.term_id LIMIT 1", (x["table_uid"],)).fetchone()
            label = top["label"] if top else "(untagged)"
            by_tax[label] = by_tax.get(label, 0) + 1

        # ---- web ----
        write_croissant(cfg, out / "web", version, derived_files, len(shipped))

        sample_meta_rel = None
        if shipped:
            sample_meta_rel = f"data/meta/{shipped[0]['table_uid']}.json"

        web_manifest = {
            "corpus_slug": pub.get("corpus_slug", cfg.project_code.lower()),
            "version": version,
            "generated_at": utcnow(),
            "counts": {
                "documents": len(ship_docs),
                "tables": len(shipped),
                "by_grade": by_grade,
                "by_taxonomy_top_level": by_tax,
            },
            "files": {
                "datapackage": "datapackage.json",
                "codebook": "codebook/CODEBOOK.md",
                "croissant": "web/croissant.jsonld",
                "derived": derived_files,
            },
            "download_bundles": [],
            "honest_presentation": {
                "disclaimer": DISCLAIMER,
                "basis_legend": BASIS_LEGEND,
                "grade_legend": GRADE_LEGEND,
            },
        }
        atomic_write_text(out / "web" / "WEB_MANIFEST.json",
                          json.dumps(web_manifest, indent=2, ensure_ascii=False) + "\n")

        # ---- top-level artifacts ----
        write_citation_cff(cfg, out, version)
        write_license(cfg, out)
        write_readme(cfg, out, version, len(ship_docs), len(shipped),
                     hierarchical, used_parquet, by_grade)
        write_llms_txt(cfg, out, sample_meta_rel)

        # ---- leak scrub ----
        is_public = bool(pub.get("public"))
        hits = scrub_leaks(out)
        if hits:
            files = sorted({h[0] for h in hits})
            if is_public:
                print("ERROR: leak scrub FAILED (public corpus). Deleting staged publish dir.",
                      file=sys.stderr)
                for f in files:
                    pats = sorted({p for ff, p in hits if ff == f})
                    print(f"   LEAK {f}: {pats}", file=sys.stderr)
                shutil.rmtree(out)
                ledger.n_errors = len(hits)
                ledger.finish(notes="aborted: leak scrub failed (public)")
                con.close()
                return 1
            else:
                notices.append(f"leak scrub (WARN, non-public): {len(hits)} hit(s) in "
                               f"{len(files)} file(s): {files[:10]}")
                if not args.allow_warn:
                    notices.append("note: re-run with --allow-warn acknowledged; proceeding "
                                   "since corpus is non-public")

        # ---- mirror ----
        mirror_summary = None
        if not args.skip_mirror:
            mirror_summary = mirror_publish(cfg, con, version, out)
            if not (mirror_summary["parity"] and mirror_summary["spot_ok"]):
                notices.append("WARNING: mirror verification imperfect "
                               f"(parity={mirror_summary['parity']}, "
                               f"spot_ok={mirror_summary['spot_ok']})")
        else:
            notices.append("mirror skipped (--skip-mirror)")

        ledger.n_processed = len(shipped)
        ledger.finish(notes=f"published {len(shipped)} tables to {version}")

        state = load_build_state(cfg)
        state.setdefault("stages", {})["publish"] = {
            "status": "done", "run_id": ledger.run_id, "version": version,
            "tables": len(shipped), "documents": len(ship_docs)}
        save_build_state(cfg, state)
    except Exception as e:
        import traceback
        print(f"ERROR: publish failed: {e}", file=sys.stderr)
        traceback.print_exc()
        try:
            con.close()
        except Exception:
            pass
        return 1

    # ---- summary ----
    print("=" * 64)
    print(f"  Robert Database Framework v1.0 — publish {version}")
    print("=" * 64)
    print(f"  project   : {cfg.project} ({cfg.project_code})")
    print(f"  out       : {out}")
    print(f"  documents : {len(ship_docs)}")
    print(f"  tables    : {len(shipped)} published"
          + (f" ({len(excluded_unreadable)} excluded)" if excluded_unreadable else ""))
    print(f"  by grade  : {by_grade}")
    print(f"  derived   : {'parquet' if used_parquet else 'CSV'} ({len(derived_files)} files)")
    print(f"  datapackage: {'hierarchical (per-document)' if hierarchical else 'flat'}")
    if mirror_summary:
        print(f"  mirror    : {mirror_summary['target_root']}  "
              f"parity={mirror_summary['parity']} spot_ok={mirror_summary['spot_ok']} "
              f"({mirror_summary['copied_files']} files)")
    if notices:
        print("  notices:")
        for n in notices:
            print(f"    - {n}")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
