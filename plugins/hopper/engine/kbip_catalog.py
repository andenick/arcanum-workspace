"""KBIP catalog builder — emit KBIP v1.0 catalogs over an EXISTING KBIP-tagged KB.

Read-only on the KB; reads each doc's manifest.json + READ_METHOD.json + confidence.json and
scans hdarp/ for counts. Writes the KBIP v1.0 catalog set
to an output dir. Method-agnostic via READ_METHOD.json, so it works for Hopper or HDARP folders.
CLI: python kbip_catalog.py <KB_root> <out_dir> [--batch BATCHID]
"""
from __future__ import annotations
import csv, json, sys, argparse, re
from pathlib import Path
from datetime import date

SCHEMA_VERSION = "KBIP-1.0"
_MARKER = re.compile(r"<!--\s*chunk|\[CHUNK_\d+_START\]|<!--\s*page\b")

DOC_AUDIT_COLS = ["document_id", "document_name", "source_md5", "read_method", "read_version",
                  "models_used", "has_full_text", "full_text_chars", "chunk_markers", "csv_count",
                  "equation_count", "figure_count", "chart_extracted_count", "entity_count", "page_count",
                  "born_digital_fraction", "mean_confidence", "quality_score", "status", "batch_id",
                  "processing_date", "schema_version", "notes"]


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _mean_conf(doc: Path):
    """Robust mean of numeric leaves in confidence.json ({page_idx: conf | {...}})."""
    c = _load(doc / "confidence.json")
    if not c:
        return ""
    vals: list[float] = []

    def walk(x):
        if isinstance(x, (int, float)) and not isinstance(x, bool):
            if 0.0 <= float(x) <= 1.0:
                vals.append(float(x))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(c)
    return round(sum(vals) / len(vals), 4) if vals else ""


def _csv_cols_rows(p: Path):
    try:
        with open(p, encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        return (len(rows[0]) if rows else 0), max(0, len(rows) - 1)
    except Exception:
        return 0, 0


def build(kb: Path, out: Path, batch: str):
    out.mkdir(parents=True, exist_ok=True)
    docs = sorted(d for d in kb.iterdir() if d.is_dir() and d.name.startswith("DOC"))
    audit, tables, eqs, figs, charts, classif = [], [], [], [], [], []
    xref: dict[str, list[str]] = {}
    engines: set[str] = set()

    for d in docs:
        man = _load(d / "manifest.json")
        rm = _load(d / "READ_METHOD.json")
        st = man.get("stats", {})
        doc_id = d.name                                   # folder name is canonical (manifest.doc_id is stale)
        read_method = rm.get("read_method") or man.get("read_method") or "unknown"
        read_version = rm.get("read_version") or man.get("read_version") or ""
        engines.add(read_method)
        hd = (d / "artifacts" if (d / "artifacts").exists() else d / "hdarp")
        ft = sorted(hd.glob("FULL_TEXT_chunks_*.md")) if hd.exists() else []
        has_markers = any(_MARKER.search(p.read_text(encoding="utf-8", errors="replace")) for p in ft)
        body_chars = st.get("hdarp_body_chars") or sum(
            len(p.read_text(encoding="utf-8", errors="replace")) for p in ft)
        csvs = sorted((hd / "CSV_Tables").glob("*.csv")) if (hd / "CSV_Tables").exists() else []
        eq_files = sorted((hd / "equations").glob("*")) if (hd / "equations").exists() else []
        fig_files = sorted((hd / "figures").glob("*.md")) if (hd / "figures").exists() else []
        n_charts = st.get("n_chart_data", 0)
        models = rm.get("models_used", {})
        models_s = ";".join(f"{k}={v}" for k, v in models.items()) if isinstance(models, dict) else str(models)
        # per-table catalog rows
        for c in csvs:
            cols, nrows = _csv_cols_rows(c)
            tables.append({"document_id": doc_id, "table_id": c.stem, "columns": cols, "rows": nrows,
                           "read_method": read_method, "path": str(c.relative_to(kb))})
        for e in eq_files:
            # P10b (2026-08-29): doc-anchored composite id — bare stems like
            # 'equations_chunks_001_011' recur in EVERY doc, colliding in the unified
            # indexes after any regeneration. Composite ids are stable + globally unique.
            eqs.append({"document_id": doc_id, "equation_id": f"{doc_id}__{e.stem}", "read_method": read_method,
                        "path": str(e.relative_to(kb))})
        for g in fig_files:
            figs.append({"document_id": doc_id, "figure_id": f"{doc_id}__{g.stem}", "read_method": read_method,
                         "path": str(g.relative_to(kb))})
        # chart_extracted rows (model-estimated — flagged)
        cdir = hd / "chart_data"
        if cdir.exists():
            for cf in sorted(cdir.glob("*")):
                charts.append({"document_id": doc_id, "chart_id": cf.stem, "content_type": "chart",
                               "n_points": "", "method": "chart_estimated", "estimated": "TRUE",
                               "read_method": read_method, "path": str(cf.relative_to(kb))})
        src_type = (man.get("classification") or "").strip() or "scholarly_document"
        classif.append({"document_id": doc_id, "document_name": man.get("source_name", d.name),
                        "source_type": src_type, "content_classification": src_type,
                        "read_method": read_method, "version_number": 1})
        grp = re.sub(r"^DOC\d+_[0-9a-f]+__?", "", man.get("source_name", d.name)).rsplit(".", 1)[0]
        xref.setdefault(grp, []).append(doc_id)

        audit.append({
            "document_id": doc_id, "document_name": man.get("source_name", d.name),
            "source_md5": man.get("md5", ""), "read_method": read_method, "read_version": read_version,
            "models_used": models_s, "has_full_text": int(bool(ft)), "full_text_chars": body_chars,
            "chunk_markers": int(has_markers), "csv_count": len(csvs), "equation_count": len(eq_files),
            "figure_count": len(fig_files), "chart_extracted_count": n_charts, "entity_count": 0,
            "page_count": man.get("page_count", ""), "born_digital_fraction": man.get("born_digital_fraction", ""),
            "mean_confidence": _mean_conf(d), "quality_score": _mean_conf(d),
            "status": "complete" if (ft and has_markers) else "incomplete",
            "batch_id": batch, "processing_date": man.get("date_in", str(date.today())),
            "schema_version": SCHEMA_VERSION, "notes": "quality_score=mean_confidence (KBIP v1.0 default)",
        })

    def wr(name, cols, rows):
        with open(out / name, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)

    wr("DOCUMENT_AUDIT.csv", DOC_AUDIT_COLS, audit)
    wr("TABLE_CATALOG.csv", ["document_id", "table_id", "columns", "rows", "read_method", "path"], tables)
    wr("EQUATION_CATALOG.csv", ["document_id", "equation_id", "read_method", "path"], eqs)
    wr("FIGURE_CATALOG.csv", ["document_id", "figure_id", "read_method", "path"], figs)
    wr("CHART_DATA_CATALOG.csv", ["document_id", "chart_id", "content_type", "n_points", "method",
                                  "estimated", "read_method", "path"], charts)
    wr("CLASSIFICATION_MASTER.csv", ["document_id", "document_name", "source_type",
                                     "content_classification", "read_method", "version_number"], classif)
    (out / "CROSS_REFERENCE_INDEX.json").write_text(json.dumps(
        {"engines_present": sorted(engines), "schema_version": SCHEMA_VERSION,
         "same_source": {k: v for k, v in xref.items() if len(v) > 1}}, indent=2), encoding="utf-8")
    print(f"KBIP catalogs -> {out}")
    print(f"  docs={len(audit)} tables={len(tables)} equations={len(eqs)} figures={len(figs)} "
          f"charts={len(charts)} engines={sorted(engines)}")
    complete = sum(1 for a in audit if a["status"] == "complete")
    print(f"  complete={complete}/{len(audit)}  read_method rows all = {sorted(set(a['read_method'] for a in audit))}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kb_root"); ap.add_argument("out_dir"); ap.add_argument("--batch", default="")
    a = ap.parse_args()
    build(Path(a.kb_root), Path(a.out_dir), a.batch)


if __name__ == "__main__":
    main()
