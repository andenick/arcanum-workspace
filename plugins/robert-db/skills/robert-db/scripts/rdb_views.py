"""
rdb_views.py — Robert Database Framework v1.0 view exporter.

Regenerates ALL human- and agent-facing view artifacts in <rdb_dir>/views/ from
robertdb.sqlite. Every export is a pure function of the DB: deterministic
ORDER BY everywhere, so the same DB always yields byte-identical files. Views are
never hand-edited; this script is the single writer. Each file is written
atomically; a run-ledger entry and BUILD_STATE stage are recorded.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, FRAMEWORK_VERSION, SCHEMA_VERSION, RunLedger,
    atomic_write_csv, atomic_write_text, content_digest, get_meta, load_build_state,
    open_db, save_build_state, sha256_file, utcnow,
)

SCRIPT_NAME = "rdb_views.py"
SCRIPT_VERSION = "1.0.0"

GRADE_THRESHOLDS = "A>=85, B>=70, C>=50, else D"


# ---------------------------------------------------------------------------
# Schema-field documentation (authored from schema comments). Stable order.
# ---------------------------------------------------------------------------

FIELD_DOCS: dict[str, list[tuple[str, str, str]]] = {
    "documents": [
        ("doc_id", "TEXT PK", "Knowledge_Base folder name, verbatim — the natural key for a document."),
        ("project_code", "TEXT", "3-letter project code; ties the row to one project (anti-bleed)."),
        ("pdf_md5", "TEXT", "MD5 of the source PDF; 'NOT_CAPTURED' when unresolvable (never silent NULL)."),
        ("pdf_id", "TEXT", "_ledgers PDF_REGISTRY pdf_id when the source PDF is resolved."),
        ("source_pdf_path", "TEXT", "Path to the source PDF as recorded."),
        ("kb_path", "TEXT", "Document folder path relative to project root."),
        ("title", "TEXT", "Document title."),
        ("author", "TEXT", "Document author."),
        ("year", "INTEGER", "Publication year."),
        ("pages", "INTEGER", "Page count."),
        ("campaign", "TEXT", "Provenance campaign / wave (First|Second|Third|Fourth / Wave_NN)."),
        ("category_raw", "TEXT", "Category exactly as recorded in the source catalog."),
        ("doc_quality_score", "REAL", "HDARP document quality score (0-27 scale, as recorded)."),
        ("body_kind", "TEXT", "Body-text shape from DOCUMENT_AUDIT (consolidated|range|chunked|none)."),
        ("n_tables_reported", "INTEGER", "Table count per the source catalog."),
        ("n_tables_found", "INTEGER", "Table count per harvest; a discrepancy raises a quality flag."),
        ("four_type_ok", "INTEGER", "Whether all four HDARP content types are present (0/1/NULL)."),
        ("language_profile", "TEXT", "Language profile (en|ru|ru_fr|ru_en|mixed|unknown)."),
        ("hdarp_status", "TEXT", "HDARP lifecycle status (VERIFIED|COMPLETE|...)."),
        ("extraction_method", "TEXT", "Doc-level method (verbatim|analytical_digest|unknown)."),
        ("process_type", "TEXT", "Engine that produced the KB (HDARP|SPHDARP|Hopper|...)."),
        ("ingested_at", "TEXT", "ISO-8601 UTC ingestion timestamp."),
    ],
    "xtables": [
        ("table_uid", "TEXT PK", "Immutable table id '<PJ>-T-NNNNNN'; assigned once, never renumbered."),
        ("doc_id", "TEXT FK", "Owning document (documents.doc_id)."),
        ("source_relpath", "TEXT", "Source CSV path relative to project root; natural key with doc_id."),
        ("content_sha256", "TEXT", "SHA-256 of the source CSV bytes (re-harvest matches on this)."),
        ("campaign", "TEXT", "Provenance campaign, inherited from the document."),
        ("convention_code", "TEXT", "Adapter that parsed the CSV (see adapters.py)."),
        ("n_rows", "INTEGER", "Data rows, excluding metadata/header rows."),
        ("n_cols", "INTEGER", "Column count."),
        ("parse_status", "TEXT", "ok|ragged|empty|marker_no_tables|unparseable."),
        ("is_marker_file", "INTEGER", "1 if the CSV is a 'NO TABLES' marker file."),
        ("title_raw", "TEXT", "Table title verbatim, original language/orthography preserved."),
        ("title_translit", "TEXT", "Transliterated title."),
        ("title_en", "TEXT", "English title."),
        ("page", "TEXT", "Page reference as captured (e.g. 'XI', '142', 'pp. 42-43')."),
        ("page_basis", "TEXT", "How the page was derived (exact|approx|chunk_derived|not_captured)."),
        ("units", "TEXT", "Table-level units of measure."),
        ("footnotes", "TEXT", "Verbatim footnote / source-note text."),
        ("table_notes", "TEXT", "Our notes about the table."),
        ("period_coverage", "TEXT", "Time span covered (e.g. '1959-1965')."),
        ("geography", "TEXT", "Geographic scope (e.g. 'Examplia total', 'Massachusetts')."),
        ("obs_status", "TEXT", "SDMX CL_OBS_STATUS dominant code (source-DATA quality axis)."),
        ("transcription_status", "TEXT", "Agent-read fidelity axis: V|H|L|R|X."),
        ("quality_grade", "TEXT", "Letter grade A|B|C|D from confidence_score."),
        ("confidence_score", "REAL", "Deterministic 0-100 quality score (rdb_quality.py)."),
        ("extraction_method", "TEXT", "verbatim|analytical_digest|unknown."),
        ("verification_status", "TEXT", "unverified|spot_checked_ok|spot_checked_issue|human_verified."),
        ("enrichment_tier", "TEXT", "Enrichment priority tier A|B|C."),
        ("enrichment_status", "TEXT", "pending|mechanical_only|enriched|skipped."),
        ("created_at", "TEXT", "ISO-8601 UTC creation timestamp."),
        ("updated_at", "TEXT", "ISO-8601 UTC last-update timestamp."),
    ],
    "field_provenance": [
        ("table_uid", "TEXT FK", "Table the recorded field belongs to."),
        ("field_name", "TEXT", "Metadata field name (e.g. title_raw, page, units, footnotes)."),
        ("basis", "TEXT", "How the value is known: mechanical|from_source|agent_inferred|not_captured|unknown."),
        ("run_id", "TEXT", "Run that recorded this basis."),
        ("detail", "TEXT", "Evidence note (e.g. 'metadata row 1 of CSV', 'FULL_TEXT chunk 04')."),
        ("recorded_at", "TEXT", "ISO-8601 UTC timestamp."),
    ],
    "columns": [
        ("table_uid", "TEXT FK", "Table the column belongs to."),
        ("col_index", "INTEGER", "Zero-based column position."),
        ("header_raw", "TEXT", "Column header verbatim."),
        ("header_translit", "TEXT", "Transliterated header."),
        ("header_en", "TEXT", "English header."),
        ("role", "TEXT", "dimension|measure|metadata_embedded|unknown."),
        ("units", "TEXT", "Column units of measure."),
        ("dtype_inferred", "TEXT", "integer|number|string|year|date|mixed|empty."),
        ("basis", "TEXT", "How the column metadata was determined."),
    ],
    "taxonomy_terms": [
        ("term_id", "TEXT PK", "Term id '<PJ>-X-NNNN'."),
        ("project_code", "TEXT", "Owning project code."),
        ("parent_term_id", "TEXT", "Parent term id for hierarchy; NULL at the root."),
        ("label", "TEXT", "Term label."),
        ("definition", "TEXT", "Term definition."),
        ("source", "TEXT", "seed_catalog|agent_proposed|curated."),
        ("ratified", "INTEGER", "1 once the user ratifies the term."),
    ],
    "table_taxonomy": [
        ("table_uid", "TEXT FK", "Table assigned the term."),
        ("term_id", "TEXT FK", "Assigned taxonomy term."),
        ("basis", "TEXT", "rule|catalog_inherited|agent."),
        ("confidence", "REAL", "Assignment confidence."),
    ],
    "concordances": [
        ("cluster_id", "TEXT PK", "Concordance cluster id '<PJ>-K-NNNN'."),
        ("label", "TEXT", "Cluster label."),
        ("description", "TEXT", "Cluster description."),
        ("kind", "TEXT", "year_series_family|panel_family|scenario_family|topical_group."),
        ("method", "TEXT", "rule|agent|hybrid|curated."),
        ("curated_by", "TEXT", "Who curated the cluster."),
        ("created_at", "TEXT", "ISO-8601 UTC timestamp."),
    ],
    "concordance_members": [
        ("cluster_id", "TEXT FK", "Owning cluster."),
        ("table_uid", "TEXT FK", "Member table."),
        ("ordering_key", "TEXT", "Ordering within the cluster (year, DFAST cycle, volume...)."),
        ("member_note", "TEXT", "Note about the membership."),
    ],
    "quality_flags": [
        ("flag_id", "INTEGER PK", "Autoincrement flag id."),
        ("table_uid", "TEXT FK", "Flagged table (or NULL for a document-level flag)."),
        ("doc_id", "TEXT FK", "Flagged document (or NULL for a table-level flag)."),
        ("flag_code", "TEXT", "Flag code, constrained to config flag_vocabulary."),
        ("severity", "TEXT", "info|warn|error."),
        ("detail", "TEXT", "Free-text detail."),
        ("run_id", "TEXT", "Run that raised the flag."),
        ("recorded_at", "TEXT", "ISO-8601 UTC timestamp."),
    ],
    "entities": [
        ("entity_id", "TEXT PK", "Entity id from ENTITY_CATALOG.csv."),
        ("entity_type", "TEXT", "PERSON|ORGANIZATION|REGULATION|..."),
        ("entity_name", "TEXT", "Entity name."),
        ("frequency", "INTEGER", "Occurrence frequency."),
        ("document_count", "INTEGER", "Number of documents the entity appears in."),
    ],
    "doc_entities": [
        ("doc_id", "TEXT FK", "Document."),
        ("entity_id", "TEXT FK", "Entity linked to the document."),
    ],
    "runs": [
        ("run_id", "TEXT PK", "Run id, e.g. 'HARVEST_20260611_143000'."),
        ("stage", "TEXT", "init|harvest|enrich_merge|organize|quality|audit|publish."),
        ("mode", "TEXT", "Optional run mode."),
        ("script_name", "TEXT", "Script that recorded the run."),
        ("script_version", "TEXT", "Script version."),
        ("config_hash", "TEXT", "SHA-256 of robertdb_config.json at run time."),
        ("started_at", "TEXT", "ISO-8601 UTC start."),
        ("ended_at", "TEXT", "ISO-8601 UTC end."),
        ("n_processed", "INTEGER", "Items processed."),
        ("n_errors", "INTEGER", "Errors encountered."),
        ("notes", "TEXT", "Run notes."),
    ],
}

SCHEMA_TABLE_ORDER = [
    "meta", "documents", "xtables", "field_provenance", "columns",
    "taxonomy_terms", "table_taxonomy", "concordances", "concordance_members",
    "quality_flags", "entities", "doc_entities", "runs",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _table_columns(con, table: str) -> list[str]:
    return [r["name"] for r in con.execute(f"PRAGMA table_info({table})").fetchall()]


def _cell(v) -> str:
    return "" if v is None else str(v)


def _dump_table_csv(con, cfg, table: str, filename: str, order_by: str) -> tuple[str, int]:
    cols = _table_columns(con, table)
    rows = con.execute(f"SELECT {', '.join(cols)} FROM {table} ORDER BY {order_by}").fetchall()
    out = [[_cell(r[c]) for c in cols] for r in rows]
    path = cfg.views_dir / filename
    atomic_write_csv(path, cols, out)
    return filename, len(out)


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------

def export_simple_csvs(con, cfg) -> dict[str, int]:
    counts = {}
    name, n = _dump_table_csv(con, cfg, "documents", "DB_DOCUMENTS.csv", "doc_id")
    counts[name] = n
    name, n = _dump_table_csv(con, cfg, "xtables", "DB_TABLES.csv", "table_uid")
    counts[name] = n
    name, n = _dump_table_csv(con, cfg, "columns", "DB_COLUMNS.csv", "table_uid, col_index")
    counts[name] = n
    name, n = _dump_table_csv(con, cfg, "quality_flags", "DB_QUALITY_FLAGS.csv", "flag_id")
    counts[name] = n
    return counts


def export_taxonomy_csv(con, cfg) -> int:
    rows = con.execute("""
        SELECT t.term_id, t.project_code, t.parent_term_id,
               p.label AS parent_label, t.label, t.definition, t.source, t.ratified,
               (SELECT COUNT(*) FROM table_taxonomy tt WHERE tt.term_id = t.term_id) AS n_assignments
        FROM taxonomy_terms t
        LEFT JOIN taxonomy_terms p ON p.term_id = t.parent_term_id
        ORDER BY t.term_id
    """).fetchall()
    header = ["term_id", "project_code", "parent_term_id", "parent_label", "label",
              "definition", "source", "ratified", "n_assignments"]
    out = [[_cell(r[c]) for c in header] for r in rows]
    atomic_write_csv(cfg.views_dir / "DB_TAXONOMY.csv", header, out)
    return len(out)


def export_concordances_csv(con, cfg) -> int:
    rows = con.execute("""
        SELECT c.cluster_id, c.label, c.description, c.kind, c.method, c.curated_by, c.created_at,
               (SELECT COUNT(*) FROM concordance_members m WHERE m.cluster_id = c.cluster_id) AS n_members,
               (SELECT GROUP_CONCAT(m.table_uid, '|') FROM
                  (SELECT table_uid FROM concordance_members
                   WHERE cluster_id = c.cluster_id ORDER BY table_uid) m) AS members
        FROM concordances c
        ORDER BY c.cluster_id
    """).fetchall()
    header = ["cluster_id", "label", "description", "kind", "method", "curated_by",
              "created_at", "n_members", "members"]
    out = [[_cell(r[c]) for c in header] for r in rows]
    atomic_write_csv(cfg.views_dir / "DB_CONCORDANCES.csv", header, out)
    return len(out)


def export_tables_jsonl(con, cfg) -> int:
    """One enriched JSON object per xtable. Stable key order, ensure_ascii=False."""
    xcols = _table_columns(con, "xtables")
    xrows = con.execute(f"SELECT {', '.join(xcols)} FROM xtables ORDER BY table_uid").fetchall()

    lines = []
    for x in xrows:
        uid = x["table_uid"]
        obj = {c: x[c] for c in xcols}

        cols = con.execute(
            "SELECT col_index, header_raw, header_translit, header_en, role, units, "
            "dtype_inferred, basis FROM columns WHERE table_uid=? ORDER BY col_index",
            (uid,)).fetchall()
        obj["columns"] = [dict(c) for c in cols]

        prov = con.execute(
            "SELECT field_name, basis, detail FROM field_provenance "
            "WHERE table_uid=? ORDER BY field_name", (uid,)).fetchall()
        obj["field_provenance"] = {
            p["field_name"]: {"basis": p["basis"], "detail": p["detail"]} for p in prov}

        terms = con.execute(
            "SELECT t.term_id, t.label FROM table_taxonomy tt "
            "JOIN taxonomy_terms t ON t.term_id = tt.term_id "
            "WHERE tt.table_uid=? ORDER BY t.term_id", (uid,)).fetchall()
        obj["taxonomy"] = [{"term_id": t["term_id"], "label": t["label"]} for t in terms]

        clusters = con.execute(
            "SELECT cluster_id FROM concordance_members WHERE table_uid=? ORDER BY cluster_id",
            (uid,)).fetchall()
        obj["concordance_cluster_ids"] = [c["cluster_id"] for c in clusters]

        flags = con.execute(
            "SELECT flag_code, severity, detail FROM quality_flags "
            "WHERE table_uid=? ORDER BY flag_id", (uid,)).fetchall()
        obj["quality_flags"] = [
            {"flag_code": f["flag_code"], "severity": f["severity"], "detail": f["detail"]}
            for f in flags]

        lines.append(json.dumps(obj, ensure_ascii=False, sort_keys=False))

    atomic_write_text(cfg.views_dir / "DB_TABLES.jsonl",
                      ("\n".join(lines) + "\n") if lines else "")
    return len(lines)


def _count_by(con, table: str, col: str) -> dict[str, int]:
    rows = con.execute(
        f"SELECT COALESCE({col}, '(null)') AS k, COUNT(*) AS n "
        f"FROM {table} GROUP BY k ORDER BY k").fetchall()
    return {r["k"]: r["n"] for r in rows}


def _flags_by_code(con) -> dict[str, int]:
    rows = con.execute(
        "SELECT flag_code, COUNT(*) AS n FROM quality_flags "
        "GROUP BY flag_code ORDER BY flag_code").fetchall()
    return {r["flag_code"]: r["n"] for r in rows}


def _not_captured_by_field(con) -> dict[str, dict]:
    """For each metadata field, % of tables whose provenance basis is not_captured."""
    n_tables = con.execute("SELECT COUNT(*) AS n FROM xtables").fetchone()["n"]
    rows = con.execute(
        "SELECT field_name, COUNT(*) AS n FROM field_provenance "
        "WHERE basis='not_captured' GROUP BY field_name ORDER BY field_name").fetchall()
    out = {}
    for r in rows:
        pct = (r["n"] / n_tables * 100.0) if n_tables else 0.0
        out[r["field_name"]] = {"not_captured": r["n"], "pct": round(pct, 1)}
    return out


def export_data_dictionary(con, cfg) -> None:
    n_docs = con.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
    n_tables = con.execute("SELECT COUNT(*) AS n FROM xtables").fetchone()["n"]
    by_parse = _count_by(con, "xtables", "parse_status")
    by_grade = _count_by(con, "xtables", "quality_grade")
    by_tier = _count_by(con, "xtables", "enrichment_tier")
    by_enrich = _count_by(con, "xtables", "enrichment_status")
    n_terms = con.execute("SELECT COUNT(*) AS n FROM taxonomy_terms").fetchone()["n"]
    n_clusters = con.execute("SELECT COUNT(*) AS n FROM concordances").fetchone()["n"]
    not_captured = _not_captured_by_field(con)

    L = []
    a = L.append
    a(f"# Data Dictionary — {cfg.project} ({cfg.project_code})")
    a("")
    a(f"- **Framework:** {FRAMEWORK_VERSION}")
    a(f"- **Schema version:** {SCHEMA_VERSION}")
    a("")
    a("This file is machine-generated by `rdb_views.py` from `robertdb.sqlite` "
      "(deterministic: identical DB state yields byte-identical output). "
      "Do not hand-edit; re-run the exporter instead. "
      "Generation timestamp is recorded in `DB_MANIFEST.json`.")
    a("")

    a("## 1. Basis vocabulary (the honesty layer)")
    a("")
    a("Every metadata field on every table records HOW its value is known, in "
      "`field_provenance.basis`:")
    a("")
    a("| basis | meaning |")
    a("|---|---|")
    a("| `from_source` | Visible verbatim in the CSV / Tables markdown / FULL_TEXT. Highest rank; never overwritten by a weaker basis. |")
    a("| `mechanical` | Produced deterministically by the harvester (e.g. row/col counts, hashes). |")
    a("| `agent_inferred` | Recovered by an enrichment agent reading surrounding context. |")
    a("| `not_captured` | Assessed and found NOT recoverable — a first-class honest negative, never a silent NULL. |")
    a("| `unknown` | Not yet assessed. Upgradeable by anything. |")
    a("")

    a("## 2. Two-axis quality model")
    a("")
    a("Quality is tracked on two independent axes so source-data quality is never "
      "conflated with transcription fidelity:")
    a("")
    a("- **`obs_status`** — SDMX `CL_OBS_STATUS` dominant code for the table "
      "(A normal, B break, D definition differs, E estimated, P provisional, "
      "U low reliability, I imputed, O missing, M missing, L missing; NULL = not assessed). "
      "This is the **source-data** quality axis.")
    a("- **`transcription_status`** — agent-read fidelity vs. the source: "
      "`V` verified against source, `H` high-confidence agent read, `L` low-confidence, "
      "`R` reconstructed, `X` illegible. This is the **transcription** axis.")
    a("")
    a("### Grade thresholds")
    a("")
    a(f"`confidence_score` (0-100, deterministic) maps to `quality_grade`: **{GRADE_THRESHOLDS}**.")
    a("")

    a("## 3. Schema reference")
    a("")
    for table in SCHEMA_TABLE_ORDER:
        if table == "meta":
            a(f"### `{table}`")
            a("")
            a("Single-row framework/identity stamp (key/value): `schema_version`, "
              "`framework_version`, `project`, `project_code`, `created_at`.")
            a("")
            continue
        docs = FIELD_DOCS.get(table)
        if not docs:
            continue
        a(f"### `{table}`")
        a("")
        a("| field | type | meaning |")
        a("|---|---|---|")
        for name, typ, meaning in docs:
            a(f"| `{name}` | {typ} | {meaning} |")
        a("")

    a("## 4. Corpus statistics")
    a("")
    a(f"- **Documents:** {n_docs}")
    a(f"- **Tables (xtables):** {n_tables}")
    a(f"- **Taxonomy terms:** {n_terms}")
    a(f"- **Concordance clusters:** {n_clusters}")
    a("")
    a("### Tables by parse_status")
    a("")
    _md_count_table(a, by_parse, "parse_status")
    a("### Tables by quality_grade")
    a("")
    _md_count_table(a, by_grade, "quality_grade")
    a("### Tables by enrichment_tier")
    a("")
    _md_count_table(a, by_tier, "enrichment_tier")
    a("### Tables by enrichment_status")
    a("")
    _md_count_table(a, by_enrich, "enrichment_status")

    a("### Fields not_captured (% of tables)")
    a("")
    if not_captured:
        a("| field | not_captured | % of tables |")
        a("|---|---|---|")
        for field, d in not_captured.items():
            a(f"| `{field}` | {d['not_captured']} | {d['pct']}% |")
    else:
        a("_No `not_captured` provenance rows recorded._")
    a("")

    atomic_write_text(cfg.views_dir / "DATA_DICTIONARY.md", "\n".join(L) + "\n")


def _md_count_table(a, counts: dict, label: str) -> None:
    if not counts:
        a(f"_No rows._")
        a("")
        return
    a(f"| {label} | count |")
    a("|---|---|")
    for k, v in counts.items():
        a(f"| {k} | {v} |")
    a("")


def export_manifest(con, cfg, generated_db_sha: str, view_files: list[str]) -> None:
    counts = {
        "documents": con.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"],
        "xtables": con.execute("SELECT COUNT(*) AS n FROM xtables").fetchone()["n"],
        "by_parse_status": _count_by(con, "xtables", "parse_status"),
        "by_grade": _count_by(con, "xtables", "quality_grade"),
        "by_tier": _count_by(con, "xtables", "enrichment_tier"),
        "by_enrichment_status": _count_by(con, "xtables", "enrichment_status"),
        "taxonomy_terms": con.execute("SELECT COUNT(*) AS n FROM taxonomy_terms").fetchone()["n"],
        "concordances": con.execute("SELECT COUNT(*) AS n FROM concordances").fetchone()["n"],
        "flags_by_code": _flags_by_code(con),
    }
    stage_status = load_build_state(cfg).get("stages", {})

    views = []
    for fn in sorted(view_files):
        p = cfg.views_dir / fn
        views.append({"file": fn, "sha256": sha256_file(p)})

    manifest = {
        "framework_version": FRAMEWORK_VERSION,
        "schema_version": SCHEMA_VERSION,
        "project": get_meta(con, "project") or cfg.project,
        "project_code": get_meta(con, "project_code") or cfg.project_code,
        "generated_at": utcnow(),
        "generated_from_db_sha256": generated_db_sha,
        # Stable, WAL-invariant content fingerprint (rdb_lib.content_digest). Unlike
        # generated_from_db_sha256 (raw bytes; changes on every checkpoint), this is a
        # meaningful equality signal for A10 view-freshness.
        "content_digest": content_digest(con),
        "counts": counts,
        "stage_status": stage_status,
        "views": views,
    }
    atomic_write_text(cfg.views_dir / "DB_MANIFEST.json",
                      json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Regenerate Robert Database Framework view exports.")
    ap.add_argument("--config", required=True, help="Path to robertdb_config.json")
    args = ap.parse_args()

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

    try:
        cfg.views_dir.mkdir(parents=True, exist_ok=True)

        counts = export_simple_csvs(con, cfg)
        counts["DB_TAXONOMY.csv"] = export_taxonomy_csv(con, cfg)
        counts["DB_CONCORDANCES.csv"] = export_concordances_csv(con, cfg)
        counts["DB_TABLES.jsonl"] = export_tables_jsonl(con, cfg)
        export_data_dictionary(con, cfg)

        # Hash the DB only after a checkpoint so the .sqlite file is canonical.
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.commit()
        db_sha = sha256_file(cfg.db_path)

        # Files that exist before the manifest is hashed into itself.
        view_files = [
            "DB_DOCUMENTS.csv", "DB_TABLES.csv", "DB_TABLES.jsonl", "DB_COLUMNS.csv",
            "DB_TAXONOMY.csv", "DB_CONCORDANCES.csv", "DB_QUALITY_FLAGS.csv",
            "DATA_DICTIONARY.md",
        ]
        export_manifest(con, cfg, db_sha, view_files)

        ledger = RunLedger(con, cfg, stage="views",
                           script_name=SCRIPT_NAME, script_version=SCRIPT_VERSION)
        ledger.n_processed = sum(counts.values())
        ledger.finish(notes=f"regenerated {len(view_files) + 1} view files")

        state = load_build_state(cfg)
        state.setdefault("stages", {})["views"] = {"status": "done", "run_id": ledger.run_id}
        save_build_state(cfg, state)
    except Exception as e:
        print(f"ERROR: view regeneration failed: {e}", file=sys.stderr)
        con.close()
        return 1
    finally:
        try:
            con.close()
        except Exception:
            pass

    print("=" * 64)
    print(f"  Robert Database Framework v1.0 — views regenerated")
    print("=" * 64)
    print(f"  project   : {cfg.project} ({cfg.project_code})")
    print(f"  views_dir : {cfg.views_dir}")
    print(f"  db sha256 : {db_sha}")
    print(f"  run_id    : {ledger.run_id}")
    print("  files / row counts:")
    for fn in sorted(set(list(counts) + view_files + ["DB_MANIFEST.json"])):
        rc = counts.get(fn)
        print(f"      {fn:<24} {('rows=' + str(rc)) if rc is not None else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
