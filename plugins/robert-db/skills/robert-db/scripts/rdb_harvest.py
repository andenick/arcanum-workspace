"""
rdb_harvest.py — Robert Database Framework v1.0 harvest stage.

Mechanically walks a project's Knowledge_Base, joins whatever catalogs exist
(lenient), upserts a `documents` row per KB doc folder, parses every table CSV via
adapters.parse_table_csv, and writes xtables / columns / field_provenance /
quality_flags. Idempotent + resumable: per-doc progress in BUILD_STATE.json
(stages.harvest.completed_docs); each document is committed in its own transaction so
an interruption loses at most one document.

CLI:
    python rdb_harvest.py --config <path> [--category X] [--doc-glob G]
                          [--limit N] [--rebuild-doc DOC_ID]

After harvest, chains rdb_quality.py and rdb_views.py as subprocesses if present.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, RunLedger, add_flag, assert_project, load_build_state, next_table_uid,
    open_db, record_basis, save_build_state, sha256_file, utcnow,
)
import adapters  # noqa: E402

SCRIPT_NAME = "rdb_harvest.py"
SCRIPT_VERSION = "1.0.0"

# Standard table-level metadata fields that MUST always get a provenance row,
# even when the adapter captured nothing (then basis='not_captured' — the honesty layer).
STANDARD_META_FIELDS = ("title_raw", "title_en", "page", "units", "footnotes")

# Doc-folder marker artifacts (any one present => it's a doc folder).
DOC_MARKERS = ("CSV_Tables", "Text", "Tables")


# ---------------------------------------------------------------------------
# normalization for the spaces<->underscores SPHDARP bug
# ---------------------------------------------------------------------------

def norm_name(s: str) -> str:
    """Casefold + treat spaces and underscores as equivalent. Used for all catalog
    name joins (the known SPHDARP underscore-normalization bug means a doc can be
    recorded under either the space or underscore variant)."""
    return s.strip().casefold().replace(" ", "_").replace("__", "_")


# ---------------------------------------------------------------------------
# Native enrichment sidecar (HDARP v6.3) — see docs/NATIVE_ENRICHMENT_CONTRACT.md
# HDARP extraction emits RDB_METADATA[.jsonl|_chunks_NNN_NNN.jsonl] per doc, keyed
# by source_relpath. Harvest resolves source_relpath -> minted table_uid and feeds
# the lines through the UNCHANGED rdb_merge_patches.py (zero new merge logic).
# ---------------------------------------------------------------------------

def _norm_relpath(s: str) -> str:
    """Casefold + posix-slash a source path for sidecar<->CSV matching. Unlike
    norm_name, spaces/underscores are NOT collapsed (real relpaths are consistent).
    Tolerates workspace-root-relative sidecar paths (`Projects/<P>/Knowledge_Base/...`,
    observed in some v6.3 sidecars; `Shared/<P>/Knowledge_Base/...`,
    observed in the macro-economics v6.3 sidecars) by stripping the leading
    `Projects/<P>/` or `Shared/<P>/` so they match the project-root-relative minted
    relpaths."""
    p = str(s).replace("\\", "/").strip().casefold()
    for root in ("projects/", "shared/"):
        if p.startswith(root):
            parts = p.split("/", 2)
            if len(parts) == 3:
                p = parts[2]
            break
    return p


def read_method_process_type(doc: Path) -> str | None:
    """Read the per-doc READ_METHOD.json self-declaration (KBIP v1.0, §3.3) and
    return its read_method to use as documents.process_type. Returns None when the
    tag is absent or unreadable, so the caller falls back to catalog/'HDARP'. This
    is read-only and presence-gated: HDARP projects with no READ_METHOD.json are
    completely unaffected."""
    rm = doc / "READ_METHOD.json"
    if not rm.is_file():
        return None
    try:
        data = json.loads(rm.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    val = data.get("read_method") if isinstance(data, dict) else None
    return str(val).strip() if val else None


def load_native_sidecar(doc: Path, cfg: Config) -> tuple[dict[str, dict], int]:
    """Index native-enrichment sidecar lines by normalized source_relpath.
    Returns ({norm_relpath: line_dict}, n_parse_errors). Empty when disabled/absent.
    Last shard wins on duplicate source_relpath (the consolidation dedup rule)."""
    mode = (cfg.raw.get("kb", {}) or {}).get("native_enrichment", "auto")
    if mode == "off":
        return {}, 0
    idx: dict[str, dict] = {}
    errs = 0
    # Minted src_rel keys are project-root-relative (e.g. knowledge_base/<doc>/csv_tables/x.csv).
    # Sidecars have been observed in three forms: workspace-root-relative (handled by
    # _norm_relpath), project-root-relative, and doc-relative ("CSV_Tables/x.csv" —
    # written by some processors). Anchor doc-relative keys here.
    try:
        doc_prefix = _norm_relpath(doc.relative_to(cfg.project_root).as_posix()) + "/"
    except ValueError:
        doc_prefix = None
    files = sorted(doc.glob("RDB_METADATA.jsonl")) + sorted(doc.glob("RDB_METADATA_chunks_*.jsonl"))
    for fp in files:
        try:
            text = fp.read_text(encoding="utf-8")
        except OSError:
            continue
        for raw in text.splitlines():
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                errs += 1
                continue
            sr = rec.get("source_relpath") if isinstance(rec, dict) else None
            if sr:
                key = _norm_relpath(sr)
                if doc_prefix and not key.startswith(doc_prefix):
                    key = doc_prefix + key
                idx[key] = rec
    return idx, errs


def _collect_native_line(stats: dict, native_idx: dict[str, dict],
                         table_uid: str, doc_id: str, src_rel: str) -> None:
    """If a sidecar line matches this CSV, stage it as a patch line keyed by the
    minted table_uid (drop source_relpath; the merger ignores unknown keys anyway)."""
    rec = native_idx.get(_norm_relpath(src_rel))
    if rec is None:
        return
    line = {k: v for k, v in rec.items() if k != "source_relpath"}
    line["table_uid"] = table_uid
    line["doc_id"] = doc_id
    stats["native_lines"].append(line)


def write_native_patches(cfg: Config, run_id: str, native_by_doc: dict[str, list]) -> Path | None:
    """Write one <doc_id>.jsonl per doc under enrichment/patches/<run_id>/.
    Returns the patch dir, or None if there is nothing to write."""
    if not native_by_doc:
        return None
    patch_dir = cfg.enrich_dir / "patches" / run_id
    patch_dir.mkdir(parents=True, exist_ok=True)
    for doc_id, lines in native_by_doc.items():
        safe = doc_id.replace("/", "_").replace("\\", "_")
        out = patch_dir / f"{safe}.jsonl"
        out.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines),
                       encoding="utf-8")
    return patch_dir


# ---------------------------------------------------------------------------
# CSV catalog loading (lenient)
# ---------------------------------------------------------------------------

def load_csv_dict(path: Path | None) -> list[dict]:
    if not path or not path.exists():
        return []
    for enc in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                return list(csv.DictReader(f))
        except (UnicodeDecodeError, LookupError):
            continue
    return []


def index_by(rows: list[dict], *key_cols: str) -> dict[str, dict]:
    """Index rows by normalized value of the first present key column."""
    idx: dict[str, dict] = {}
    for r in rows:
        for kc in key_cols:
            v = r.get(kc)
            if v:
                idx[norm_name(v)] = r
                break
    return idx


def _to_int(v) -> int | None:
    try:
        if v is None or str(v).strip() == "":
            return None
        return int(float(str(v).strip()))
    except (ValueError, TypeError):
        return None


def _to_real(v) -> float | None:
    try:
        if v is None or str(v).strip() == "":
            return None
        return float(str(v).strip())
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Document discovery
# ---------------------------------------------------------------------------

def is_doc_folder(p: Path) -> bool:
    if not p.is_dir() or p.name.startswith("_") or p.name.startswith("."):
        return False
    # Layout tolerance: an HDARP-lane KB puts its markers at the
    # doc root; a Hopper Line v2 KB nests them one level down under `hdarp/`. Probe both.
    # STRICTLY ADDITIVE: this can only make a folder that was previously skipped qualify;
    # it can never disqualify a folder that already qualified, so no existing project's
    # harvest result changes. Before this, a Hopper doc with ZERO table CSVs was invisible
    # to discover_docs() (which otherwise falls back to `any(p.rglob("*.csv"))`), so it
    # silently got no `documents` row at all — many landed HL2 docs.
    # the local extraction floor emits the 4-artifact view under `artifacts/`
    # (not `hdarp/`) — probe it too. Same strictly-additive contract as the change above.
    roots = [p, p / "hdarp", p / "artifacts"]
    for root in roots:
        if not root.is_dir():
            continue
        for m in DOC_MARKERS:
            if (root / m).is_dir():
                return True
        # consolidated / range / chunked full-text body files also mark a doc folder
        for pat in ("FULL_TEXT*.md", "FULL_TEXT*.txt"):
            if any(root.glob(pat)):
                return True
    return False


def _excluded_dir(name: str) -> bool:
    """Quarantine/admin dirs are never doc folders and never table sources."""
    return name.startswith("_") or "quarantine" in name.lower()


def discover_docs(cfg: Config) -> list[Path]:
    if not cfg.kb_root.is_dir():
        return []
    out = []
    for p in cfg.kb_root.iterdir():
        if not p.is_dir() or _excluded_dir(p.name):
            continue
        if is_doc_folder(p) or any(p.rglob("*.csv")):
            out.append(p)
    return sorted(out, key=lambda p: p.name)


def _mirror_redundant_native_tables(doc: Path) -> bool:
    """Hopper-KB de-duplication rule (KBIP v1.0 canonical-table contract).

    A Hopper Line v2 KB emits its tables TWICE per doc with byte-identical content:
      - <doc>/hdarp/CSV_Tables/table_<lo>_<hi>_NNNN_NN.csv  (HDARP-standard chunk-scheme,
        the SINGLE canonical table source — the RDB_METADATA*.jsonl native-enrichment
        sidecar references these chunk-scheme paths)
      - <doc>/tables/table_pNNNN_NN.csv (+ .parquet)         (Hopper-native page-scheme,
        a NON-INGESTED convenience mirror)

    Ingesting both doubles `xtables` and manufactures one cross-scheme duplicate-content
    group per table (rdb_audit A9). When the chunk-scheme dir exists AND the top-level
    `tables/` dir is a content-identical mirror of it, we ingest ONLY the canonical
    chunk-scheme dir and treat `tables/` as the convenience mirror (archive-on-disk,
    not ingested). Returns True iff `tables/` should be skipped for THIS doc.

    Conservative: returns False (ingest both, the old behavior) unless every CSV under
    `tables/` is byte-identical (by sha256) to a CSV under `hdarp/CSV_Tables/`. A
    `tables/` dir carrying any net-new content is NOT skipped."""
    chunk_dir = doc / "hdarp" / "CSV_Tables"
    if not chunk_dir.is_dir() and (doc / "artifacts" / "CSV_Tables").is_dir():
        chunk_dir = doc / "artifacts" / "CSV_Tables"  # the local extraction floor emits the chunk-scheme under artifacts/
    page_dir = doc / "tables"
    if not (chunk_dir.is_dir() and page_dir.is_dir()):
        return False
    chunk_hashes = set()
    # a derived layer may rewrite a canonical CSV in place and
    # keep the original beside it as `<name>.csv.orig_<layer>`; the page-scheme mirror is still redundant when
    # it matches the ORIGINAL, so sibling hashes count too. Backup: rdb_harvest.py.bak_pre_cp05_20260907.
    for f in list(chunk_dir.glob("*.csv")) + list(chunk_dir.glob("*.csv.orig_*")):
        try:
            chunk_hashes.add(sha256_file(f))
        except OSError:
            return False
    if not chunk_hashes:
        return False
    page_csvs = list(page_dir.glob("*.csv"))
    if not page_csvs:
        return False
    for f in page_csvs:
        try:
            if sha256_file(f) not in chunk_hashes:
                return False  # net-new content in tables/ -> do NOT skip
        except OSError:
            return False
    return True


def find_table_csvs(doc: Path) -> list[Path]:
    """Every *.csv under the doc folder, at any depth, excluding quarantine/admin
    subdirs. Real KB layouts scatter table CSVs across CSV_Tables/, Tables/,
    tables/, Text/, chunk_NN/tables/, and the doc root — collect them all.

    Hopper-KB exception: when a doc carries its tables in BOTH the canonical
    chunk-scheme `hdarp/CSV_Tables/` and a content-identical page-scheme mirror
    `tables/`, the redundant `tables/` mirror is skipped (see
    _mirror_redundant_native_tables) so the table is ingested once."""
    skip_page_mirror = _mirror_redundant_native_tables(doc)
    page_dir = (doc / "tables").resolve()
    out: list[Path] = []
    for f in doc.rglob("*.csv"):
        rel_parts = f.relative_to(doc).parts[:-1]
        if any(_excluded_dir(part) for part in rel_parts):
            continue
        # Hopper's `chart_data/` CSVs are MODEL-ESTIMATED chart readings (sidecar note
        # "never use as primary data"); they belong to CHART_DATA_CATALOG, never to xtables. Additive.
        if "chart_data" in rel_parts:
            continue
        if skip_page_mirror and f.resolve().parent == page_dir:
            continue
        out.append(f)
    return sorted(out)


# ---------------------------------------------------------------------------
# Language profile
# ---------------------------------------------------------------------------

def sniff_language(doc: Path, cyrillic_flag: str | None) -> str:
    if cyrillic_flag is not None:
        f = str(cyrillic_flag).strip().lower()
        if f in ("1", "true", "yes", "y"):
            return "ru"
        if f in ("0", "false", "no", "n"):
            return "en"
    # sniff a text/table file
    for sub in ("Text", "CSV_Tables", "Tables"):
        d = doc / sub
        if d.is_dir():
            for fp in list(d.glob("*"))[:3]:
                try:
                    txt = fp.read_text(encoding="utf-8", errors="replace")[:4000]
                except OSError:
                    continue
                if adapters.is_cyrillic_dominant(txt, threshold=0.10):
                    return "ru"
    return "unknown"


# ---------------------------------------------------------------------------
# Tier assignment
# ---------------------------------------------------------------------------

def assign_tier(cfg: Config, category_raw: str | None, campaign: str | None) -> str:
    tiers = cfg.raw.get("tiers", {})
    cat = (category_raw or "").strip()
    camp_key = f"campaign:{(campaign or '').strip()}"
    for tier in ("A", "B"):
        terms = tiers.get(tier, []) or []
        for t in terms:
            if t == cat or t == camp_key:
                return tier
    return tiers.get("default", "C")


# ---------------------------------------------------------------------------
# pdf_md5 resolution from unified KB_CATALOG
# ---------------------------------------------------------------------------

def resolve_md5(kb_rows: list[dict], doc_name: str) -> tuple[str, str | None, str | None]:
    """Match by kb_path containing the (normalized) doc folder name.
    Returns (pdf_md5, pdf_id, source_pdf_path). 'NOT_CAPTURED' when 0 or >1 match."""
    target = norm_name(doc_name)
    matches = []
    for r in kb_rows:
        kbp = r.get("kb_path") or ""
        if target and target in norm_name(kbp):
            matches.append(r)
    if len(matches) == 1:
        r = matches[0]
        return (r.get("source_md5") or "NOT_CAPTURED",
                r.get("source_pdf_id") or None,
                r.get("kb_path") or None)
    return "NOT_CAPTURED", None, None


# ---------------------------------------------------------------------------
# Per-document harvest
# ---------------------------------------------------------------------------

def harvest_document(con, cfg, run_id, doc: Path, catalogs: dict) -> dict:
    """Harvest one document in a single transaction. Returns a per-doc stat dict."""
    doc_id = doc.name
    nkey = norm_name(doc_id)
    rel_kb = doc.relative_to(cfg.project_root).as_posix()

    cat_row = catalogs["hdarp"].get(nkey, {})
    audit_row = catalogs["audit"].get(nkey, {})
    class_row = catalogs["classify"].get(nkey, {})

    # --- catalog dialect handling (Alpha vs Examplia) ---
    # category
    category_raw = (cat_row.get("category") or class_row.get("category")
                    or audit_row.get("category"))
    # campaign: Examplia uses wave/batch; Alpha audit has 'campaign'
    campaign = (audit_row.get("campaign") or cat_row.get("wave")
                or cat_row.get("batch") or cat_row.get("batch_id"))
    # quality score
    qscore = _to_real(cat_row.get("quality_score"))
    # pages
    pages = _to_int(cat_row.get("total_pages") or cat_row.get("pages"))
    # hdarp status
    hstatus = cat_row.get("hdarp_status") or cat_row.get("status")
    # body_kind / four_type / n_tables_reported from audit (or catalog)
    body_kind = audit_row.get("body_kind")
    four_type = audit_row.get("four_type_ok") or cat_row.get("kb_four_type_complete")
    four_type_ok = None
    if four_type is not None and str(four_type).strip() != "":
        four_type_ok = 1 if str(four_type).strip().lower() in ("1", "true", "yes", "y") else 0
    n_tables_reported = _to_int(audit_row.get("n_tables") or cat_row.get("tables_extracted"))
    cyrillic_flag = cat_row.get("cyrillic_content")

    # extraction_method: only if a catalog column exists
    extraction_method = (cat_row.get("extraction_method")
                         or audit_row.get("extraction_method") or "unknown")
    # Read-method awareness (KBIP v1.0): prefer an explicit catalog process_type,
    # then the KBIP superset read_method column (DOCUMENT_AUDIT/classification —
    # e.g. SPHDARP for the macro-economics campaign), then the per-doc
    # READ_METHOD.json tag (Hopper/etc.), else default 'HDARP'.
    process_type = (cat_row.get("process_type")
                    or audit_row.get("read_method") or class_row.get("read_method")
                    or read_method_process_type(doc) or "HDARP")

    language_profile = sniff_language(doc, cyrillic_flag)

    pdf_md5, pdf_id, source_pdf_path = resolve_md5(catalogs["kb_unified"], doc_id)

    native_idx, native_errs = load_native_sidecar(doc, cfg)

    stats = {"doc_id": doc_id, "tables": 0, "by_status": {}, "by_conv": {},
             "flags": {}, "matched_catalog": bool(cat_row or audit_row or class_row),
             "markers": 0, "native_lines": [], "native_seen": len(native_idx),
             "native_errs": native_errs}

    try:
        # --- upsert documents row ---
        con.execute(
            """INSERT INTO documents
               (doc_id, project_code, pdf_md5, pdf_id, source_pdf_path, kb_path,
                pages, campaign, category_raw, doc_quality_score, body_kind,
                n_tables_reported, four_type_ok, language_profile, hdarp_status,
                extraction_method, process_type, ingested_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(doc_id) DO UPDATE SET
                 pdf_md5=excluded.pdf_md5, pdf_id=excluded.pdf_id,
                 source_pdf_path=excluded.source_pdf_path, kb_path=excluded.kb_path,
                 pages=excluded.pages, campaign=excluded.campaign,
                 category_raw=excluded.category_raw,
                 doc_quality_score=excluded.doc_quality_score, body_kind=excluded.body_kind,
                 n_tables_reported=excluded.n_tables_reported, four_type_ok=excluded.four_type_ok,
                 language_profile=excluded.language_profile, hdarp_status=excluded.hdarp_status,
                 extraction_method=excluded.extraction_method, process_type=excluded.process_type""",
            (doc_id, cfg.project_code, pdf_md5, pdf_id, source_pdf_path, rel_kb,
             pages, campaign, category_raw, qscore, body_kind,
             n_tables_reported, four_type_ok, language_profile, hstatus,
             extraction_method, process_type, utcnow()))

        if pdf_md5 == "NOT_CAPTURED":
            add_flag(con, cfg, flag_code="MD5_UNRESOLVED", severity="warn",
                     doc_id=doc_id, run_id=run_id,
                     detail="0 or >1 KB_CATALOG kb_path match for doc folder")

        # --- tier assignment ---
        tier = assign_tier(cfg, category_raw, campaign)
        enrich_status = "mechanical_only" if tier == "C" else "pending"

        # --- table harvest ---
        n_found_nonmarker = 0
        for csv_path in find_table_csvs(doc):
            src_rel = csv_path.relative_to(cfg.project_root).as_posix()
            content_sha = sha256_file(csv_path)
            pt = adapters.parse_table_csv(csv_path, cfg.raw["adapters"]["enabled"])

            # idempotency by natural key (doc_id, source_relpath)
            existing = con.execute(
                "SELECT table_uid, content_sha256, parse_status FROM xtables"
                " WHERE doc_id=? AND source_relpath=?",
                (doc_id, src_rel)).fetchone()
            if (existing and existing["content_sha256"] == content_sha
                    and existing["parse_status"] == pt.parse_status):
                # unchanged content AND same parse verdict -> skip. An adapter
                # upgrade that changes the verdict on unchanged content (e.g. a
                # NO_TABLES file previously parsed as data) falls through to the
                # UPDATE branch, preserving the table_uid.
                # unchanged -> skip, but still count for reconciliation. Re-stage any
                # native sidecar line (the merge is idempotent + no-downgrade).
                _collect_native_line(stats, native_idx, existing["table_uid"], doc_id, src_rel)
                stats["tables"] += 1
                stats["by_status"][pt.parse_status] = stats["by_status"].get(pt.parse_status, 0) + 1
                stats["by_conv"][pt.convention_code] = stats["by_conv"].get(pt.convention_code, 0) + 1
                if not pt.is_marker_file:
                    n_found_nonmarker += 1
                continue

            table_uid = existing["table_uid"] if existing else next_table_uid(con, cfg.project_code)
            _collect_native_line(stats, native_idx, table_uid, doc_id, src_rel)
            now = utcnow()

            # assemble table_notes (title_other appended honestly)
            table_notes = None
            if pt.title_other:
                lang = pt.title_other_lang or "other"
                table_notes = f"title_{lang}: {pt.title_other}"

            row_vals = (
                table_uid, doc_id, src_rel, content_sha, campaign, pt.convention_code,
                pt.n_rows, pt.n_cols, pt.parse_status, 1 if pt.is_marker_file else 0,
                pt.title_raw, pt.title_translit, pt.title_en, pt.page, pt.page_basis,
                pt.units, pt.footnotes, table_notes, extraction_method, tier, enrich_status,
            )
            if existing:
                con.execute(
                    """UPDATE xtables SET content_sha256=?, campaign=?, convention_code=?,
                       n_rows=?, n_cols=?, parse_status=?, is_marker_file=?,
                       title_raw=?, title_translit=?, title_en=?, page=?, page_basis=?,
                       units=?, footnotes=?, table_notes=?, extraction_method=?,
                       enrichment_tier=?, enrichment_status=?, updated_at=?
                       WHERE table_uid=?""",
                    row_vals[3:] + (now, table_uid))
            else:
                con.execute(
                    """INSERT INTO xtables
                       (table_uid, doc_id, source_relpath, content_sha256, campaign,
                        convention_code, n_rows, n_cols, parse_status, is_marker_file,
                        title_raw, title_translit, title_en, page, page_basis,
                        units, footnotes, table_notes, extraction_method,
                        enrichment_tier, enrichment_status, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    row_vals + (now, now))

            # --- columns (replace per table) ---
            con.execute("DELETE FROM columns WHERE table_uid=?", (table_uid,))
            for ci in pt.headers:
                con.execute(
                    """INSERT INTO columns
                       (table_uid, col_index, header_raw, header_translit, header_en,
                        role, units, dtype_inferred, basis)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (table_uid, ci.col_index, ci.header_raw, ci.header_translit,
                     ci.header_en, ci.role, ci.units, ci.dtype_inferred, "mechanical"))

            # --- field_provenance ---
            # 1) every field the adapter actually set
            for field, basis in pt.field_basis.items():
                record_basis(con, table_uid, field, basis, run_id,
                             detail=f"adapter:{pt.convention_code}")
            if pt.title_other:
                record_basis(con, table_uid, f"title_{pt.title_other_lang or 'other'}",
                             "from_source", run_id, detail=f"adapter:{pt.convention_code}")
            if pt.page_basis:
                record_basis(con, table_uid, "page_basis", "mechanical", run_id,
                             detail=pt.page_basis)
            # 2) explicit not_captured for standard fields the adapter did NOT set
            for field in STANDARD_META_FIELDS:
                if field not in pt.field_basis:
                    record_basis(con, table_uid, field, "not_captured", run_id,
                                 detail=f"adapter:{pt.convention_code} did not capture")

            # --- flags (from adapter) ---
            for code, severity, detail in pt.flags:
                if code in cfg.flag_vocabulary:
                    add_flag(con, cfg, flag_code=code, severity=severity,
                             table_uid=table_uid, run_id=run_id, detail=detail)
            # NO_TITLE_CAPTURED on non-marker tables with no title
            if not pt.is_marker_file and not pt.title_raw and not pt.title_en:
                add_flag(con, cfg, flag_code="NO_TITLE_CAPTURED", severity="info",
                         table_uid=table_uid, run_id=run_id,
                         detail=f"{pt.convention_code}: no title in source CSV")
            if extraction_method == "analytical_digest":
                add_flag(con, cfg, flag_code="ANALYTICAL_DIGEST_NOT_VERBATIM", severity="info",
                         table_uid=table_uid, run_id=run_id, detail="doc extraction_method")
            if tier == "C":
                add_flag(con, cfg, flag_code="ENRICHMENT_PENDING", severity="info",
                         table_uid=table_uid, run_id=run_id, detail="tier C: mechanical_only")

            stats["tables"] += 1
            stats["by_status"][pt.parse_status] = stats["by_status"].get(pt.parse_status, 0) + 1
            stats["by_conv"][pt.convention_code] = stats["by_conv"].get(pt.convention_code, 0) + 1
            for code, _, _ in pt.flags:
                stats["flags"][code] = stats["flags"].get(code, 0) + 1
            if pt.is_marker_file:
                stats["markers"] += 1
            else:
                n_found_nonmarker += 1

        # --- reconciliation ---
        con.execute("UPDATE documents SET n_tables_found=? WHERE doc_id=?",
                    (n_found_nonmarker, doc_id))
        if n_tables_reported is not None and n_tables_reported != n_found_nonmarker:
            add_flag(con, cfg, flag_code="COUNT_MISMATCH_VS_AUDIT", severity="warn",
                     doc_id=doc_id, run_id=run_id,
                     detail=f"reported={n_tables_reported} found(non-marker)={n_found_nonmarker}")

        con.commit()
    except Exception:
        con.rollback()
        raise
    return stats


# ---------------------------------------------------------------------------
# Chaining
# ---------------------------------------------------------------------------

def chain_subprocess(script: Path, config_path: str) -> None:
    if not script.exists():
        print(f"  notice: {script.name} not present — run it manually: "
              f"python {script.name} --config {config_path}")
        return
    print(f"  chaining {script.name} ...")
    try:
        subprocess.run([sys.executable, str(script), "--config", config_path], check=False)
    except Exception as e:
        print(f"  notice: {script.name} failed to launch: {e}")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Robert Database Framework harvest stage.")
    ap.add_argument("--config", required=True)
    ap.add_argument("--category", default=None, help="filter to documents.category_raw == X")
    ap.add_argument("--doc-glob", default=None, help="fnmatch over doc folder names")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--rebuild-doc", default=None, help="force reharvest of one doc_id")
    ap.add_argument("--no-chain", action="store_true",
                    help="skip chaining rdb_quality/rdb_views (bulk mode; run them once at the end)")
    args = ap.parse_args()

    try:
        cfg = Config(args.config)
    except Exception as e:
        print(f"ERROR: invalid config: {e}", file=sys.stderr)
        return 2

    con = open_db(cfg, must_exist=True)
    try:
        assert_project(con, cfg)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        con.close()
        return 1

    # load catalogs (all lenient)
    catalogs = {
        "hdarp": index_by(load_csv_dict(cfg.catalog_path("hdarp_master_catalog")),
                          "document_id", "document_name", "doc_id"),
        "audit": index_by(load_csv_dict(cfg.catalog_path("document_audit")),
                          "doc_id", "document_id"),
        "classify": index_by(load_csv_dict(cfg.catalog_path("classification_master")),
                            "doc_id", "document_id"),
        "kb_unified": load_csv_dict(cfg.unified_path("kb_catalog")),
    }

    docs = discover_docs(cfg)

    # category filter requires a catalog join first
    if args.category:
        def _cat(p):
            r = (catalogs["hdarp"].get(norm_name(p.name), {})
                 or catalogs["classify"].get(norm_name(p.name), {}))
            return r.get("category")
        docs = [p for p in docs if _cat(p) == args.category]
    if args.doc_glob:
        docs = [p for p in docs if fnmatch.fnmatch(p.name, args.doc_glob)]

    state = load_build_state(cfg)
    hstage = state.setdefault("stages", {}).setdefault("harvest", {})
    completed = set(hstage.get("completed_docs", []))

    if args.rebuild_doc:
        completed.discard(args.rebuild_doc)
        docs = [p for p in docs if p.name == args.rebuild_doc]
    else:
        docs = [p for p in docs if p.name not in completed]

    if args.limit is not None:
        docs = docs[:args.limit]

    ledger = RunLedger(con, cfg, stage="harvest",
                       script_name=SCRIPT_NAME, script_version=SCRIPT_VERSION)

    agg = {"docs": 0, "tables": 0, "by_status": {}, "by_conv": {}, "flags": {},
           "unmatched": 0, "markers": 0}
    errors = 0
    native_by_doc: dict[str, list] = {}
    native_seen = 0
    native_matched = 0
    native_errs = 0

    for doc in docs:
        try:
            s = harvest_document(con, cfg, ledger.run_id, doc, catalogs)
        except Exception as e:
            errors += 1
            print(f"  ERROR harvesting {doc.name}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        agg["docs"] += 1
        agg["tables"] += s["tables"]
        agg["markers"] += s["markers"]
        if not s["matched_catalog"]:
            agg["unmatched"] += 1
        for k, v in s["by_status"].items():
            agg["by_status"][k] = agg["by_status"].get(k, 0) + v
        for k, v in s["by_conv"].items():
            agg["by_conv"][k] = agg["by_conv"].get(k, 0) + v
        for k, v in s["flags"].items():
            agg["flags"][k] = agg["flags"].get(k, 0) + v
        if s.get("native_lines"):
            native_by_doc[doc.name] = s["native_lines"]
            native_matched += len(s["native_lines"])
        native_seen += s.get("native_seen", 0)
        native_errs += s.get("native_errs", 0)
        completed.add(doc.name)
        # checkpoint build state per doc (cheap, survivable)
        hstage["completed_docs"] = sorted(completed)
        hstage["last_run_id"] = ledger.run_id
        save_build_state(cfg, state)

    # --- native enrichment sidecars: write a NATIVE_* patch dir for the merger ---
    native_run_id = "NATIVE_" + ledger.run_id.split("_", 1)[1]
    native_patch_dir = write_native_patches(cfg, native_run_id, native_by_doc)
    native_unmatched = max(0, native_seen - native_matched)

    ledger.n_processed = agg["docs"]
    ledger.n_errors = errors
    ledger.finish(notes=f"tables={agg['tables']} unmatched_catalog={agg['unmatched']} "
                        f"native_sidecars_ingested={native_matched} "
                        f"native_unmatched={native_unmatched} native_parse_errs={native_errs}")
    con.close()

    # --- summary ---
    print("=" * 64)
    print("  Robert Database Framework v1.0 — harvest complete")
    print("=" * 64)
    print(f"  project           : {cfg.project} ({cfg.project_code})")
    print(f"  run_id            : {ledger.run_id}")
    print(f"  docs processed    : {agg['docs']}  (errors: {errors})")
    print(f"  tables harvested  : {agg['tables']}  (markers: {agg['markers']})")
    print(f"  unmatched catalog : {agg['unmatched']}")
    print(f"  by parse_status   : {dict(sorted(agg['by_status'].items()))}")
    print(f"  by convention     : {dict(sorted(agg['by_conv'].items()))}")
    print(f"  flags by code     : {dict(sorted(agg['flags'].items()))}")
    if native_patch_dir is not None:
        print(f"  native sidecars   : matched={native_matched} unmatched={native_unmatched} "
              f"parse_errs={native_errs} -> patches/{native_run_id}/")

    # --- chain ---
    here = Path(__file__).resolve().parent
    if args.no_chain:
        print("  --no-chain: skipping native-merge/rdb_quality/rdb_views (run them after the bulk loop)")
        if native_patch_dir is not None:
            print(f"  --no-chain: merge native sidecars with: python rdb_merge_patches.py "
                  f"--config {args.config} --run-id {native_run_id}")
    else:
        # Native enrichment MUST merge BEFORE quality (so obs_status/transcription_status
        # land before rdb_quality.py::derive_transcription fills NULLs from the grade).
        if native_patch_dir is not None:
            print(f"  chaining rdb_merge_patches.py (native, run_id={native_run_id}) ...")
            merge_script = here / "rdb_merge_patches.py"
            if merge_script.exists():
                subprocess.run([sys.executable, str(merge_script), "--config", args.config,
                                "--run-id", native_run_id], check=False)
            else:
                print("  notice: rdb_merge_patches.py not present — merge native sidecars manually")
        chain_subprocess(here / "rdb_quality.py", args.config)
        chain_subprocess(here / "rdb_views.py", args.config)

    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
