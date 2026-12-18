#!/usr/bin/env python
"""hopper_to_rdb.py — Hopper Line v2 -> robert-db native-enrichment sidecar.

KB Integration Pipeline (KBIP) v1.0, engine stage S10. See
`the integration-pipeline documentation` §3.1.

Given a finished Hopper KB document folder, emit
``Knowledge_Base/<doc>/RDB_METADATA.jsonl`` — one JSON line per table CSV in
``hdarp/CSV_Tables/`` — schema-conformant to
``skills/robert-db/docs/NATIVE_ENRICHMENT_CONTRACT.md`` and the
vocabularies owned by ``skills/robert-db/scripts/rdb_lib.py``.

The emitter maps each table CSV back to its provenance block in
``content_list.json`` (by page index + per-page ordinal, both of which the
Hopper CSV filename encodes), derives the read-fidelity axis
``transcription_status`` mechanically from that block's Hopper provenance
(model / score / escalation / review-queue membership), and records honest
per-field provenance in ``field_basis``. It NEVER fabricates metadata: any
title / units / footnote / geography that is not visibly present in a
caption / footnote block on the table's page is emitted as ``null`` with basis
``not_captured`` (a first-class value).

The output is deterministic and idempotent: re-running on an unchanged doc
folder produces a byte-identical ``RDB_METADATA.jsonl``.

Stdlib only (csv / json / pathlib / re). Run with ``PYTHONUTF8=1``.

CLI:
    python hopper_to_rdb.py --doc <KB_DOC_FOLDER> [--project-root <ROOT>]
        [--review-queue <PATH> ...] [--out <PATH>] [--stdout] [--quiet]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

EMITTER = "hopper_to_rdb v1.0"

# --- vocabularies (authoritative copy from rdb_lib.py; kept inline so the
# --- emitter has zero import dependency on the robert-db skill tree) ---------
BASIS_VOCAB = {"mechanical", "from_source", "agent_inferred", "not_captured", "unknown"}
PAGE_BASIS_VOCAB = {"exact", "approx", "chunk_derived", "not_captured"}
TRANSCRIPTION_VOCAB = {"V", "H", "L", "R", "X"}
OBS_STATUS_VOCAB = {"A", "B", "D", "E", "P", "U", "I", "O", "M", "L"}

# Born-digital marker: PyMuPDF lifted the table directly off an embedded text
# layer -> the read is exact by construction (no OCR), so always H.
BORN_DIGITAL_MODELS = {"pymupdf-embedded"}

# Hopper escalation / fallback models (a page that needed a heavier model than
# the default lane). Per §3.1 the confidence map sends an escalated read to L
# even at high score. The spec names olmOCR/dots.mocr; Chandra-OCR-2 is the
# Hopper Line escalation fallback for pages the structural/Cyrillic models
# could not resolve, so it is treated as an escalation too.
ESCALATION_MODELS = {
    "olmocr", "olmocr-2-7b", "dots.mocr", "dotsmocr",
    "chandra-ocr-2", "chandra-2", "chandra2",
}

# Confidence-map thresholds (§3.1, frozen).
SCORE_HIGH = 0.85
SCORE_LOW = 0.70

# CSV filename grammar: table_<chunkLo>_<chunkHi>_<pageIdx>_<ord>.csv
# pageIdx is the 0-based content_list page_idx; ord is the 1-based ordinal of
# this table among tables on that page.
CSV_NAME_RE = re.compile(r"^table_(\d+)_(\d+)_(\d+)_(\d+)\.csv$")

# content_list block types that can supply a verbatim table title.
TITLE_BLOCK_TYPES = ("caption", "title")
# block types that can supply verbatim units / footnotes / coverage / geography.
NOTE_BLOCK_TYPES = ("caption", "footnote")


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _clean(text: Any) -> str:
    """Normalize a block's text for a verbatim metadata value."""
    if not isinstance(text, str):
        return ""
    return " ".join(text.split()).strip()


def _is_escalated(model: Any) -> bool:
    if not isinstance(model, str):
        return False
    return model.strip().lower() in ESCALATION_MODELS


def _is_born_digital(model: Any) -> bool:
    if not isinstance(model, str):
        return False
    return model.strip().lower() in BORN_DIGITAL_MODELS


def infer_dtype(values: list[str]) -> str:
    """Mechanically infer a column dtype from its sampled cell strings.

    Returns one of: ``empty`` | ``integer`` | ``year`` | ``number`` |
    ``string`` | ``mixed``. Purely lexical — no semantic claim.
    """
    cells = [v.strip() for v in values if v is not None and str(v).strip() != ""]
    if not cells:
        return "empty"

    def norm_num(s: str) -> str:
        # strip thousands separators / surrounding currency-ish noise that
        # Hopper leaves in numeric cells; keep sign, digits, one dot.
        return s.replace(",", "").replace(" ", "").strip()

    n_int = n_year = n_float = n_str = 0
    for c in cells:
        nc = norm_num(c)
        if re.fullmatch(r"[+-]?\d+", nc):
            n_int += 1
            if len(nc.lstrip("+-")) == 4 and 1000 <= abs(int(nc)) <= 2999:
                n_year += 1
        elif re.fullmatch(r"[+-]?\d*\.\d+", nc) or re.fullmatch(r"[+-]?\d+\.\d*", nc):
            n_float += 1
        else:
            n_str += 1

    total = len(cells)
    if n_str == 0 and n_float == 0 and n_int == total:
        return "year" if n_year == total else "integer"
    if n_str == 0 and (n_int + n_float) == total:
        return "number"
    if (n_int + n_float) == 0:
        return "string"
    return "mixed"


def read_csv_header_and_columns(csv_path: Path,
                                sample_rows: int = 50) -> list[dict[str, Any]]:
    """Read the header row + a column-wise sample, returning mechanical column
    descriptors: ``{col_index, header_raw, basis:"mechanical", dtype_inferred}``.
    Returns ``[]`` for an empty / unreadable CSV (caller marks the line X)."""
    try:
        with open(csv_path, encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            rows = []
            for i, row in enumerate(reader):
                rows.append(row)
                if i >= sample_rows:
                    break
    except (OSError, csv.Error, UnicodeError):
        return []
    if not rows:
        return []

    header = rows[0]
    n_cols = max((len(r) for r in rows), default=len(header))
    cols: list[dict[str, Any]] = []
    for ci in range(n_cols):
        header_raw = header[ci].strip() if ci < len(header) else ""
        sample = [r[ci] for r in rows[1:] if ci < len(r)]
        cols.append({
            "col_index": ci,
            "header_raw": header_raw,
            "basis": "mechanical",
            "dtype_inferred": infer_dtype(sample),
        })
    return cols


def csv_is_parseable(csv_path: Path) -> bool:
    """Whether the CSV has at least one readable, non-empty row."""
    try:
        with open(csv_path, encoding="utf-8-sig", newline="") as fh:
            for row in csv.reader(fh):
                if any((c or "").strip() for c in row):
                    return True
    except (OSError, csv.Error, UnicodeError):
        return False
    return False


# ---------------------------------------------------------------------------
# review queues
# ---------------------------------------------------------------------------

def load_page_review_queue(paths: list[Path]) -> dict[str, set[int]]:
    """Floor-level per-page low-confidence queue (``doc_id, page_idx,
    confidence, reason``). Returns ``{doc_id: {page_idx, ...}}``."""
    out: dict[str, set[int]] = {}
    for p in paths:
        if not p or not p.is_file():
            continue
        try:
            with open(p, encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                if reader.fieldnames is None or "page_idx" not in reader.fieldnames:
                    continue
                for row in reader:
                    doc = (row.get("doc_id") or "").strip()
                    pi = (row.get("page_idx") or "").strip()
                    if not doc or not pi.isdigit():
                        continue
                    out.setdefault(doc, set()).add(int(pi))
        except (OSError, csv.Error, UnicodeError):
            continue
    return out


def load_crossfoot_queue(paths: list[Path]) -> dict[tuple[str, str], list[dict[str, str]]]:
    """Cross-foot flag queue (``doc_id, table_csv, ..., kind, summary``).
    Returns ``{(doc_id, table_csv_basename): [row, ...]}``. The Hopper floor
    names CSVs ``table_p<page>_<ord>.csv``; the KB names them
    ``table_<lo>_<hi>_<page>_<ord>.csv`` — so this queue is matched by
    (page, ordinal) reconstructed from the floor name, not by literal name."""
    out: dict[tuple[str, str], list[dict[str, str]]] = {}
    for p in paths:
        if not p or not p.is_file():
            continue
        try:
            with open(p, encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                if reader.fieldnames is None or "table_csv" not in reader.fieldnames:
                    continue
                for row in reader:
                    doc = (row.get("doc_id") or "").strip()
                    tcsv = (row.get("table_csv") or "").strip()
                    if not doc or not tcsv:
                        continue
                    out.setdefault((doc, tcsv), []).append(dict(row))
        except (OSError, csv.Error, UnicodeError):
            continue
    return out


_FLOOR_NAME_RE = re.compile(r"^table_p(\d+)_(\d+)\.csv$", re.IGNORECASE)


def floor_name_page_ord(table_csv: str) -> tuple[int, int] | None:
    """Parse a floor cross-foot ``table_p0508_01.csv`` -> (page_idx, ord)."""
    m = _FLOOR_NAME_RE.match(table_csv.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


# ---------------------------------------------------------------------------
# content_list indexing
# ---------------------------------------------------------------------------

def index_content_list(blocks: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    """Group content_list blocks by ``page_idx``, preserving document order
    and the original whole-document index (stored under ``_seq``)."""
    by_page: dict[int, list[dict[str, Any]]] = {}
    for seq, b in enumerate(blocks):
        if not isinstance(b, dict):
            continue
        pi = b.get("page_idx")
        if not isinstance(pi, int):
            continue
        b = dict(b)
        b["_seq"] = seq
        by_page.setdefault(pi, []).append(b)
    return by_page


def table_block_for(by_page: dict[int, list[dict[str, Any]]],
                    page_idx: int, ordinal: int) -> dict[str, Any] | None:
    """Return the ``ordinal``-th (1-based) table block on ``page_idx``."""
    page_blocks = by_page.get(page_idx, [])
    tables = [b for b in page_blocks if b.get("type") == "table"]
    if 1 <= ordinal <= len(tables):
        return tables[ordinal - 1]
    return None


def nearest_preceding_title(by_page: dict[int, list[dict[str, Any]]],
                            page_idx: int, table_seq: int) -> str | None:
    """Verbatim title from the nearest ``caption``/``title`` block that
    precedes the table block on the same page. Returns ``None`` if none."""
    candidates = [
        b for b in by_page.get(page_idx, [])
        if b.get("type") in TITLE_BLOCK_TYPES and b.get("_seq", -1) < table_seq
    ]
    if not candidates:
        return None
    best = max(candidates, key=lambda b: b.get("_seq", -1))
    text = _clean(best.get("text"))
    return text or None


# ---------------------------------------------------------------------------
# transcription_status (the frozen confidence map, §3.1)
# ---------------------------------------------------------------------------

def derive_transcription_status(
    block: dict[str, Any] | None,
    csv_path: Path,
    page_idx: int,
    page_review_pages: set[int],
    page_confidence: float | None,
) -> tuple[str, list[str]]:
    """Mechanically derive (transcription_status, quality_observations[]) for
    one table per the frozen confidence map. Notes are real + sourced."""
    notes: list[str] = []

    # X — illegible / parse-failed: the CSV has no readable content.
    if not csv_is_parseable(csv_path):
        notes.append("table CSV is empty or unparseable")
        return "X", notes

    if block is None:
        # No provenance block resolved. Fall back to the page F1 if present;
        # never claim H without evidence.
        if page_confidence is not None and page_confidence >= SCORE_HIGH:
            return "H", notes
        if page_confidence is not None and page_confidence >= SCORE_LOW:
            return "L", notes
        if page_idx in page_review_pages:
            notes.append("page flagged in review queue (low cross-model agreement)")
            return "R", notes
        return "L", notes

    model = block.get("model")
    estimated = bool(block.get("estimated"))
    score = block.get("score")
    if not isinstance(score, (int, float)):
        score = page_confidence  # fall back to page F1

    # chart -> data estimation is never a verbatim read.
    if estimated:
        notes.append("chart-to-data estimation (estimated:true): values are reconstructed, not read")
        return "L", notes

    # born-digital embedded text: exact by construction.
    if _is_born_digital(model):
        return "H", notes

    escalated = _is_escalated(model)
    if escalated:
        notes.append(f"page escalated to fallback model ({model})")

    if isinstance(score, (int, float)):
        if score < SCORE_LOW:
            if page_idx in page_review_pages:
                notes.append("page flagged in review queue (low cross-model agreement)")
                return "R", notes
            return "L", notes
        if score < SCORE_HIGH or escalated:
            return "L", notes
        # score >= 0.85 and not escalated
        return "H", notes

    # no score at all: be conservative.
    if page_idx in page_review_pages:
        notes.append("page flagged in review queue (low cross-model agreement)")
        return "R", notes
    return "L", notes


# ---------------------------------------------------------------------------
# per-table line construction
# ---------------------------------------------------------------------------

def build_line(
    *,
    doc_id: str,
    source_relpath: str,
    csv_path: Path,
    page_idx: int,
    ordinal: int,
    by_page: dict[int, list[dict[str, Any]]],
    page_review_pages: set[int],
    page_confidence: float | None,
    crossfoot: dict[tuple[str, str], list[dict[str, str]]],
) -> dict[str, Any]:
    """Construct one RDB_METADATA line for a single table CSV."""
    block = table_block_for(by_page, page_idx, ordinal)
    table_seq = block.get("_seq", 1 << 30) if block else 1 << 30

    line: dict[str, Any] = {
        "source_relpath": source_relpath,
        "doc_id": doc_id,
    }
    field_basis: dict[str, str] = {}

    # --- page (exact): emitted as the human page number (idx+1) ---------------
    # Hopper records the page_idx on every block; the CSV filename encodes the
    # same index. The page is therefore source-derived (visible in the doc's own
    # provenance), so field_basis.page = from_source. page_basis is a qualifier
    # that rides on `page`.
    line["page"] = str(page_idx + 1)
    line["page_basis"] = "exact"
    field_basis["page"] = "from_source"

    # --- title_raw: nearest preceding caption/title on the same page ----------
    title = nearest_preceding_title(by_page, page_idx, table_seq)
    if title:
        line["title_raw"] = title
        field_basis["title_raw"] = "from_source"
    else:
        line["title_raw"] = None
        field_basis["title_raw"] = "not_captured"

    # --- units / footnotes / period_coverage / geography ----------------------
    # Honesty contract: never fabricate. Hopper does not segment these into
    # distinct typed fields, so they are not separately recoverable from a
    # block here -> first-class not_captured. (Caption/footnote text is folded
    # into title_raw / left for enrich; we do not guess units from prose.)
    for f in ("units", "footnotes", "period_coverage", "geography"):
        line[f] = None
        field_basis[f] = "not_captured"

    # --- columns (mechanical from the CSV header) -----------------------------
    line["columns"] = read_csv_header_and_columns(csv_path)

    # --- transcription_status + quality_observations --------------------------
    ts, notes = derive_transcription_status(
        block, csv_path, page_idx, page_review_pages, page_confidence)
    line["transcription_status"] = ts

    # cross-foot flags for this exact table (matched by page + ordinal) --------
    for (qdoc, qcsv), rows in crossfoot.items():
        if qdoc != doc_id:
            continue
        po = floor_name_page_ord(qcsv)
        if po is None:
            continue
        q_page, q_ord = po
        if q_page == page_idx and q_ord == ordinal:
            for r in rows:
                summary = (r.get("summary") or "").strip()
                kind = (r.get("kind") or "").strip()
                lbl = (r.get("label") or "").strip()
                msg = f"cross-foot flag ({kind}) at {lbl!r}: {summary}" if summary \
                    else f"cross-foot flag ({kind}) at {lbl!r}"
                notes.append(msg)
    if notes:
        line["quality_observations"] = notes

    # --- obs_status: null (D4) ------------------------------------------------
    line["obs_status"] = None

    line["field_basis"] = field_basis
    line["emitter"] = EMITTER
    return line


def serialize_line(line: dict[str, Any]) -> str:
    """Deterministic JSON serialization (stable key order, no trailing space)."""
    key_order = [
        "source_relpath", "doc_id",
        "page", "page_basis",
        "title_raw", "units", "footnotes", "period_coverage", "geography",
        "columns",
        "transcription_status", "obs_status",
        "quality_observations",
        "field_basis",
        "emitter",
    ]
    ordered = {k: line[k] for k in key_order if k in line}
    # include any unexpected extra keys deterministically (defensive)
    for k in sorted(line):
        if k not in ordered:
            ordered[k] = line[k]
    return json.dumps(ordered, ensure_ascii=False, sort_keys=False)


# ---------------------------------------------------------------------------
# document driver
# ---------------------------------------------------------------------------

def emit_for_doc(
    doc_folder: Path,
    project_root: Path,
    *,
    review_queue_paths: list[Path] | None = None,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Emit ``RDB_METADATA.jsonl`` for one finished Hopper KB doc folder.

    Returns a result dict: ``{doc_id, out_path, n_tables, lines, status_dist,
    not_captured_rate, columns_total}``.
    """
    doc_folder = doc_folder.resolve()
    project_root = project_root.resolve()
    doc_id = doc_folder.name

    content_list_path = doc_folder / "content_list.json"
    confidence_path = doc_folder / "confidence.json"
    # Back-compat: new extractions emit artifacts/, legacy trees hdarp/.
    csv_dir = doc_folder / "artifacts" / "CSV_Tables"
    if not csv_dir.is_dir():
        csv_dir = doc_folder / "hdarp" / "CSV_Tables"

    blocks: list[dict[str, Any]] = []
    if content_list_path.is_file():
        try:
            blocks = json.load(open(content_list_path, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            blocks = []
    by_page = index_content_list(blocks if isinstance(blocks, list) else [])

    page_conf: dict[int, float] = {}
    if confidence_path.is_file():
        try:
            raw = json.load(open(confidence_path, encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if str(k).lstrip("-").isdigit() and isinstance(v, (int, float)):
                        page_conf[int(k)] = float(v)
        except (OSError, json.JSONDecodeError):
            pass

    # review queues — default to the Hopper floor locations if not supplied.
    if review_queue_paths is None:
        review_queue_paths = [
            doc_folder / "_REVIEW_QUEUE.csv",
        ]
    rq = [p for p in review_queue_paths if p and p.is_file()]
    page_review = load_page_review_queue(rq).get(doc_id, set())
    crossfoot = load_crossfoot_queue(rq)

    if not csv_dir.is_dir():
        csv_files: list[Path] = []
    else:
        csv_files = sorted(csv_dir.glob("*.csv"), key=lambda p: p.name)

    lines: list[str] = []
    status_dist: dict[str, int] = {k: 0 for k in TRANSCRIPTION_VOCAB}
    nc_fields = 0
    present_fields = 0
    columns_total = 0
    unmatched_blocks = 0

    for csv_path in csv_files:
        m = CSV_NAME_RE.match(csv_path.name)
        if not m:
            # filename outside the Hopper grammar — still emit a mechanical
            # line keyed by path, page not recoverable.
            page_idx = -1
            ordinal = 1
        else:
            page_idx = int(m.group(3))
            ordinal = int(m.group(4))

        source_relpath = csv_path.resolve().relative_to(project_root).as_posix()
        page_confidence = page_conf.get(page_idx)

        line = build_line(
            doc_id=doc_id,
            source_relpath=source_relpath,
            csv_path=csv_path,
            page_idx=page_idx,
            ordinal=ordinal,
            by_page=by_page,
            page_review_pages=page_review,
            page_confidence=page_confidence,
            crossfoot=crossfoot,
        )
        if table_block_for(by_page, page_idx, ordinal) is None:
            unmatched_blocks += 1

        status_dist[line["transcription_status"]] += 1
        columns_total += len(line.get("columns") or [])
        for f, b in line["field_basis"].items():
            present_fields += 1
            if b == "not_captured":
                nc_fields += 1

        lines.append(serialize_line(line))

    out = out_path or (doc_folder / "RDB_METADATA.jsonl")
    text = ("\n".join(lines) + "\n") if lines else ""
    # atomic-ish write (write tmp then replace) — keeps re-runs byte-identical.
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(out)

    return {
        "doc_id": doc_id,
        "out_path": str(out),
        "n_tables": len(csv_files),
        "lines": len(lines),
        "status_dist": status_dist,
        "not_captured_fields": nc_fields,
        "present_fields": present_fields,
        "not_captured_rate": round(nc_fields / present_fields, 4) if present_fields else 0.0,
        "columns_total": columns_total,
        "unmatched_blocks": unmatched_blocks,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _default_project_root(doc_folder: Path) -> Path:
    """Project root = the ancestor that contains ``Knowledge_Base``.
    ``Knowledge_Base/<doc>`` -> project root is the grandparent."""
    p = doc_folder.resolve()
    for anc in p.parents:
        if anc.name == "Knowledge_Base":
            return anc.parent
    return p.parent.parent


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Emit robert-db native-enrichment sidecar from a Hopper KB doc folder")
    ap.add_argument("--doc", required=True, help="KB doc folder (Knowledge_Base/<doc>)")
    ap.add_argument("--project-root", help="project root for source_relpath (default: ancestor of Knowledge_Base)")
    ap.add_argument("--review-queue", action="append", default=None,
                    help="path to a _REVIEW_QUEUE.csv (repeatable); default = Hopper floor locations")
    ap.add_argument("--out", help="output path (default: <doc>/RDB_METADATA.jsonl)")
    ap.add_argument("--stdout", action="store_true", help="also echo the JSONL to stdout")
    ap.add_argument("--quiet", action="store_true", help="suppress the summary line")
    args = ap.parse_args(argv)

    doc_folder = Path(args.doc)
    if not doc_folder.is_dir():
        print(f"ERROR: doc folder not found: {doc_folder}", file=sys.stderr)
        return 2
    project_root = Path(args.project_root) if args.project_root else _default_project_root(doc_folder)
    rq = [Path(p) for p in args.review_queue] if args.review_queue else None
    out_path = Path(args.out) if args.out else None

    result = emit_for_doc(doc_folder, project_root,
                          review_queue_paths=rq, out_path=out_path)

    if args.stdout:
        sys.stdout.write(Path(result["out_path"]).read_text(encoding="utf-8"))
    if not args.quiet:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
