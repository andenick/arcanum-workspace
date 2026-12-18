"""KBIP W5 — wire a Hopper project's docs into the unified library ledgers, keyed by source_md5.

Idempotent + non-destructive: backs up each ledger (dated), APPENDS only rows whose (md5,project)
key is not already present (never rewrites existing rows -> no truncation risk), then validates the
row count grew by exactly the number appended. Reads the KBIP DOCUMENT_AUDIT.csv (per §3.4) produced
by kbip_catalog.py. CLI: python kbip_ledgers.py <audit_csv> --project example-project --batch BATCH_EXAMPLE [--apply]
Default is DRY-RUN (reports what it would add); --apply writes.
"""
from __future__ import annotations
import csv, sys, argparse, shutil
from pathlib import Path
from datetime import date

ROBERT = Path(__import__("os").environ.get("HOPPER_LEDGER_ROOT", "ledgers"))
PROCESSING_LOG = ROBERT / "Knowledge_Base/_ledgers/PROCESSING_LOG.csv"
KB_CATALOG = ROBERT / "Knowledge_Base/_ledgers/KB_CATALOG.csv"
PROVENANCE = ROBERT / "PROVENANCE_LEDGER.csv"

PROC_VERSION = "Hopper Line v2 v1.0"
PROC_AGENT = "HL2 (dots.ocr/GLM-OCR/Chandra-2/REAP/olmOCR)"
VALIDATOR = "HL2 S8 validate.py"
CONTENT_TYPES = "body;tables;equations;figures;chart_extracted"
TODAY = str(date.today())


def _read(p: Path):
    with open(p, encoding="utf-8", errors="replace", newline="") as fh:
        r = csv.reader(fh)
        header = next(r, [])
        rows = list(csv.DictReader(open(p, encoding="utf-8", errors="replace", newline=""), fieldnames=header))
    return header, rows[1:]  # drop the header row that DictReader re-read


def _existing_keys(header, rows, md5_col, proj_col, run_col=None):
    """PROCESSING_LOG is per-PDF-x-RUN —
    the dedupe key is (md5, project, run_id) when a run/batch column exists, so a NEW
    re-read run (different run_id/batch) is ledger-visible instead of silently skipped.
    KB_CATALOG keeps one-row-per-doc semantics ((md5, project))."""
    if run_col and run_col in header:
        return {(r.get(md5_col, ""), r.get(proj_col, ""), r.get(run_col, "")) for r in rows}
    return {(r.get(md5_col, ""), r.get(proj_col, "")) for r in rows}


def _append(p: Path, header, new_rows, backup_dir: Path):
    """Backup, append new_rows (DictWriter restval=''), validate count grew by len(new_rows)."""
    before = sum(1 for _ in open(p, encoding="utf-8", errors="replace")) - 1
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, backup_dir / p.name)
    with open(p, "a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header, restval="", extrasaction="ignore")
        w.writerows(new_rows)
    after = sum(1 for _ in open(p, encoding="utf-8", errors="replace")) - 1
    assert after == before + len(new_rows), f"{p.name}: expected {before+len(new_rows)} got {after}"
    return before, after


def build_rows(audit_rows, project, batch, kb_rel="Knowledge_Base"):
    proc, kbc, prov = [], [], []
    for a in audit_rows:
        md5 = a["source_md5"]; doc = a["document_id"]; name = a["document_name"]
        # kb_rel = KB path relative to Projects/<project> (default "Knowledge_Base" for the
        # example-project layout; "Technical/Knowledge_Base" for Technical-nested projects like an example corpus).
        # Cosmetic only — every ledger join keys on source_md5, not on this path.
        kb_path = f"Projects/{project}/{kb_rel}/{doc}"
        run_id = f"HL2_{project}_{md5[:8]}"
        q = a.get("quality_score", "") or a.get("mean_confidence", "")
        pages = a.get("page_count", "")
        proc.append({"run_id": run_id, "source_md5": md5, "project": project, "document_id": doc,
                     "process_type": "Hopper", "process_version": PROC_VERSION, "batch_id": batch,
                     "chunks_split": pages, "chunks_processed": pages, "chunks_complete": pages,
                     "status": "complete", "quality_score": q, "content_types": CONTENT_TYPES,
                     "preparation_date": a.get("processing_date", TODAY), "processing_date": a.get("processing_date", TODAY),
                     "completion_date": a.get("processing_date", TODAY), "processing_agent": PROC_AGENT,
                     "validator": VALIDATOR, "output_location": kb_path,
                     "notes": "KBIP v1.0; pages = Hopper processing unit"})
        kbc.append({"kb_doc_id": doc, "source_pdf_id": "", "source_md5": md5, "project": project,
                    "run_id": run_id, "kb_path": kb_path, "tables_count": a.get("csv_count", ""),
                    "equations_count": a.get("equation_count", ""), "figures_count": a.get("figure_count", ""),
                    "full_text_bytes": a.get("full_text_chars", ""), "full_text_chunks": a.get("has_full_text", ""),
                    "handwriting_count": 0, "in_unified_indexes": "FALSE", "quality_score": q,
                    "status": a.get("status", "complete")})
        prov.append({"artifact_id": f"{project.upper()}_HL2_{md5[:12]}", "artifact_type": "kb_read",
                     "source_project": project, "md5": md5, "sha256": "", "original_path": "",
                     "original_filename": name, "robert_path": kb_path, "file_size_bytes": "",
                     "page_count": pages, "pdf_title": "", "pdf_author": "", "pdf_producer": "",
                     "pdf_creation_date": "", "acquired_date": "", "source_url": "", "campaign_id": batch,
                     "batch_id": batch, "hdarp_status": "", "kb_read_id": doc, "kb_path": kb_path,
                     "content_types_present": "body;tables;equations;figures",
                     "content_type_counts": f"tables={a.get('csv_count','')};equations={a.get('equation_count','')};figures={a.get('figure_count','')}",
                     "chunk_count": pages, "chunk_marker_verified": a.get("chunk_markers", ""),
                     "quality_score": q, "processing_protocol": PROC_VERSION, "legacy_catalog_ref": "",
                     "meta_sidecar_path": f"{kb_path}/confidence.json", "duplicate_of": "", "ul_id": "",
                     "ul_classification": "", "safecopy_snapshot_path": "", "migration_timestamp": TODAY,
                     "status": "active", "last_verified": TODAY, "notes": "KBIP v1.0 Hopper ledger row"})
    return proc, kbc, prov


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audit_csv"); ap.add_argument("--project", required=True); ap.add_argument("--batch", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--kb-rel", default="Knowledge_Base",
                    help="KB path relative to Projects/<project> for the recorded kb_path/output_location "
                         "(default Knowledge_Base; e.g. Technical/Knowledge_Base for Technical-nested "
                         "layouts). Cosmetic — md5 is the join key.")
    a = ap.parse_args()
    audit = list(csv.DictReader(open(a.audit_csv, encoding="utf-8")))
    proc, kbc, prov = build_rows(audit, a.project, a.batch, a.kb_rel.strip("/"))
    backup = ROBERT / "_kbip_ledger_backups" / TODAY

    specs = [(PROCESSING_LOG, proc, "source_md5", "project", "run_id"),
             (KB_CATALOG, kbc, "source_md5", "project", None),
             (PROVENANCE, prov, "md5", "source_project", None)]
    for path, rows, md5c, projc, runc in specs:
        header, existing = _read(path)
        have = _existing_keys(header, existing, md5c, projc, run_col=runc)
        def _key(r):
            return ((r.get(md5c, ""), r.get(projc, ""), r.get(runc, "")) if runc
                    else (r.get(md5c, ""), r.get(projc, "")))
        fresh = [r for r in rows if _key(r) not in have]
        print(f"{path.name}: {len(existing)} existing, {len(fresh)} new (of {len(rows)}), {len(rows)-len(fresh)} already present")
        if a.apply and fresh:
            b, af = _append(path, header, fresh, backup)
            print(f"  -> appended; rows {b} -> {af}; backup {backup / path.name}")
        elif not a.apply:
            print("  (dry-run; pass --apply to write)")
    if a.apply:
        print(f"\nbackups at {backup}")


if __name__ == "__main__":
    main()
