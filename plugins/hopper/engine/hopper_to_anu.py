"""Hopper -> Anu Knowledge Base adapter (A4 / Stage 6 integration).

Wraps a Hopper output root (one folder per document, each already containing the 4 HDARP
artifacts) into the KB structure that the Anu Framework's anu-research (Stage 1) ingests:
  - ID-prefixed document folders (001_, 002_, ...) with FULL_TEXT/CSV_Tables/equations/figures
  - _catalogs/  (DOCUMENT_AUDIT, TABLE_CATALOG, EQUATION_CATALOG, FIGURE_CATALOG,
                 ENTITY_CATALOG, CLASSIFICATION_MASTER, CROSS_REFERENCE_INDEX.json)
  - MANIFEST.json + README.md

Catalogs are built by scanning the real artifacts (no fabricated content). ENTITY/
CLASSIFICATION are lightweight but real (frequency-based proper-noun extraction, path-derived
source type); CROSS_REFERENCE groups by version_group. Mark these as v0.1 heuristics.

Usage:  ..\\.venv-gpu\\Scripts\\python hopper_to_anu.py <hopper_out_root> --kb <anu_kb_dir> [--no-copy]
"""
from __future__ import annotations
import argparse
import csv
import json
import re
import shutil
from collections import Counter
from datetime import date
from pathlib import Path

SKIP = {"_logs", "_pages", "_raw", "_catalogs", "_telemetry"}
_PROPER = re.compile(r"\b([A-Z][a-zà-ÿ]+(?:\s+[A-Z][a-zà-ÿ]+){1,3})\b")
_MARKER = re.compile(r"<!--\s*chunk\s+\d+", re.IGNORECASE)


def _doc_dirs(root: Path) -> list[Path]:
    return sorted(d for d in root.iterdir()
                  if d.is_dir() and d.name not in SKIP and list(d.glob("FULL_TEXT_chunks_*.md")))


def _version_group(name: str) -> str:
    return re.sub(r"[_-]?v?\d+$", "", name).strip("_-") or name


def _scan_tables(doc: Path):
    out = []
    csvd = doc / "CSV_Tables"
    if not csvd.exists():
        return out
    for f in sorted(csvd.glob("table_*.csv")):
        rows = list(csv.reader(f.read_text(encoding="utf-8", errors="replace").splitlines()))
        cols = len(rows[0]) if rows else 0
        m = re.search(r"table_(\d+_\d+)_(\d+)_(\d+)", f.stem)
        out.append({"table_id": f.stem, "chunk_range": m.group(1) if m else "",
                    "columns": cols, "rows": max(0, len(rows) - 1), "path": str(f)})
    return out


def _scan_equations(doc: Path):
    out = []
    for f in sorted((doc / "equations").glob("*.tex")) if (doc / "equations").exists() else []:
        body = f.read_text(encoding="utf-8", errors="replace")
        blocks = [b.strip() for b in re.split(r"\n\s*\n", body)
                  if b.strip() and not b.strip().startswith("%") and "No equations" not in b]
        m = re.search(r"chunks_(\d+_\d+)", f.stem)
        for i, b in enumerate(blocks, 1):
            out.append({"equation_id": f"{f.stem}_{i:02d}", "chunk_range": m.group(1) if m else "",
                        "equation_text": b[:200].replace("\n", " "), "path": str(f)})
    return out


def _scan_figures(doc: Path):
    out = []
    for f in sorted((doc / "figures").glob("*.md")) if (doc / "figures").exists() else []:
        for i, line in enumerate((ln for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()
                                  if ln.strip().startswith("- ")), 1):
            m = re.search(r"chunks_(\d+_\d+)", f.stem)
            out.append({"figure_id": f"{f.stem}_{i:02d}", "chunk_range": m.group(1) if m else "",
                        "description": line.strip()[2:][:300], "path": str(f)})
    return out


def _scan_chart_data(doc: Path):
    """Scan F2 chart_data/ -> flagged chart_extracted rows (MODEL-ESTIMATED, never primary)."""
    out = []
    cdd = doc / "chart_data"
    if not cdd.exists():
        return out
    for f in sorted(cdd.glob("figure_*.csv")):
        rows = [r for r in csv.reader(f.read_text(encoding="utf-8", errors="replace").splitlines())
                if any(c.strip() for c in r)]  # drop any blank rows
        n_pts = max(0, len(rows) - 1)  # minus the header row
        method = "chart_estimated"
        side = f.with_suffix(".json")
        if side.exists():
            try:
                method = json.loads(side.read_text(encoding="utf-8")).get("method", method)
            except Exception:
                pass
        out.append({"chart_id": f.stem, "content_type": "chart_extracted",
                    "n_points": n_pts, "method": method, "estimated": "TRUE", "path": str(f)})
    return out


def _scan_entities(doc: Path, min_freq: int = 5):
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace")
                     for p in doc.glob("FULL_TEXT_chunks_*.md"))
    text = re.sub(r"<!--.*?-->", "", text)
    c = Counter(_PROPER.findall(text))
    return [{"entity_name": e, "frequency": n} for e, n in c.most_common() if n >= min_freq]


def _write_csv(path: Path, fieldnames, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def build(hopper_root: Path, kb: Path, copy: bool):
    kb.mkdir(parents=True, exist_ok=True)
    cat = kb / "_catalogs"
    cat.mkdir(exist_ok=True)
    docs = _doc_dirs(hopper_root)

    audit, tables, eqs, figs, ents, classif = [], [], [], [], [], []
    charts: list[dict] = []
    xref: dict[str, list[str]] = {}

    for i, src in enumerate(docs, 1):
        doc_id = f"{i:03d}"
        dst_name = f"{doc_id}_{src.name}"
        dst = kb / dst_name
        if copy:
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("_raw", "_pages", "_logs"))
            doc_path = dst
        else:
            doc_path = src

        ft = sorted(src.glob("FULL_TEXT_chunks_*.md"))
        body_chars = sum(len(p.read_text(encoding="utf-8", errors="replace")) for p in ft)
        has_markers = any(_MARKER.search(p.read_text(encoding="utf-8", errors="replace")) for p in ft)
        t, e, g = _scan_tables(src), _scan_equations(src), _scan_figures(src)
        cd = _scan_chart_data(src)
        ent = _scan_entities(src)

        for r in t:
            r2 = {"document_id": doc_id, **r}; tables.append(r2)
        for r in e:
            eqs.append({"document_id": doc_id, **r})
        for r in g:
            figs.append({"document_id": doc_id, **r})
        for r in cd:
            charts.append({"document_id": doc_id, **r})
        for r in ent:
            ents.append({"document_id": doc_id, **r})
        classif.append({"document_id": doc_id, "document_name": src.name,
                        "source_type": "hopper_extraction",
                        "content_classification": "scholarly_document", "version_number": 1})
        xref.setdefault(_version_group(src.name), []).append(doc_id)

        audit.append({
            "document_id": doc_id, "document_name": src.name, "path": str(doc_path),
            "n_chunks": len(ft), "has_full_text": int(bool(ft)), "full_text_chars": body_chars,
            "chunk_markers": int(has_markers), "csv_count": len(t), "equation_count": len(e),
            "figure_count": len(g), "chart_extracted_count": len(cd), "entity_count": len(ent),
            "status": "complete" if (ft and has_markers) else "incomplete",
            "version_group": _version_group(src.name), "version_number": 1, "is_canonical": "TRUE",
        })

    _write_csv(cat / "DOCUMENT_AUDIT.csv", list(audit[0].keys()) if audit else
               ["document_id"], audit)
    _write_csv(cat / "TABLE_CATALOG.csv",
               ["document_id", "table_id", "chunk_range", "columns", "rows", "path"], tables)
    _write_csv(cat / "EQUATION_CATALOG.csv",
               ["document_id", "equation_id", "chunk_range", "equation_text", "path"], eqs)
    _write_csv(cat / "FIGURE_CATALOG.csv",
               ["document_id", "figure_id", "chunk_range", "description", "path"], figs)
    _write_csv(cat / "CHART_DATA_CATALOG.csv",
               ["document_id", "chart_id", "content_type", "n_points", "method", "estimated", "path"], charts)
    _write_csv(cat / "ENTITY_CATALOG.csv", ["document_id", "entity_name", "frequency"], ents)
    _write_csv(cat / "CLASSIFICATION_MASTER.csv",
               ["document_id", "document_name", "source_type", "content_classification", "version_number"],
               classif)
    (cat / "CROSS_REFERENCE_INDEX.json").write_text(
        json.dumps({"same_source": {k: v for k, v in xref.items() if len(v) > 1}}, indent=2),
        encoding="utf-8")

    manifest = {"generator": "hopper_to_anu v0.1", "date": str(date.today()),
                "source": str(hopper_root), "documents": len(docs),
                "tables": len(tables), "equations": len(eqs), "figures": len(figs),
                "charts_extracted": len(charts), "entities": len(ents),
                "chart_data_note": "chart_extracted rows are MODEL-ESTIMATED chart readings (method=chart_estimated) "
                                   "— flagged, never primary data.",
                "complete": sum(1 for a in audit if a["status"] == "complete"),
                "pipeline_status": "ready_for_anu_research",
                "notes": "ENTITY/CLASSIFICATION/CROSS_REFERENCE are v0.1 heuristics (freq-based proper nouns, "
                         "path-derived source type, version-group grouping) — refine in anu-ingestion."}
    (kb / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (kb / "README.md").write_text(
        f"# Knowledge Base (Hopper-generated, {date.today()})\n\n"
        f"{len(docs)} documents · {len(tables)} tables · {len(eqs)} equations · {len(figs)} figures · "
        f"{len(ents)} entities.\n\nGenerated by `hopper_to_anu.py` from Hopper output `{hopper_root}`.\n"
        f"Structure matches the Anu KB contract (anu-research Stage 1). See `_catalogs/`.\n", encoding="utf-8")
    return manifest


def main():
    ap = argparse.ArgumentParser(description="Adapt Hopper output -> Anu Knowledge Base.")
    ap.add_argument("hopper_root")
    ap.add_argument("--kb", required=True, help="output Anu KB directory")
    ap.add_argument("--no-copy", action="store_true", help="catalog in place (don't copy doc folders)")
    a = ap.parse_args()
    m = build(Path(a.hopper_root), Path(a.kb), copy=not a.no_copy)
    print(json.dumps(m, indent=2))


if __name__ == "__main__":
    main()
