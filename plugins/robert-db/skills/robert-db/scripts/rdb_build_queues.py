"""
rdb_build_queues.py — build doc-grouped enrichment work queues for robert-db-enrich.

Emits one manifest JSON per work unit into enrichment/queue/<RUN_ID>/. A work unit
is one document, or one slice of a table-dense document (split so a single subagent
patch stays well under the output-token cap). Subagents read a manifest, enrich its
tables from KB context, and write a JSONL patch to enrichment/patches/<RUN_ID>/.

Usage:
  python rdb_build_queues.py --config CFG --run-id ENR_X --tier A [--max-tables 40]
                             [--limit-units N] [--exclude-enriched]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rdb_lib import Config, open_db, assert_project, atomic_write_text  # noqa: E402

SCRIPT_VERSION = "1.0.0"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    ap.add_argument("--run-id", required=True, help="enrichment campaign run id, e.g. ENR_20260612_A")
    ap.add_argument("--tier", default="A", choices=["A", "B", "C"])
    ap.add_argument("--max-tables", type=int, default=40,
                    help="max tables per work unit (output-token cap discipline)")
    ap.add_argument("--limit-units", type=int, default=None)
    ap.add_argument("--exclude-enriched", action="store_true", default=True)
    args = ap.parse_args()

    cfg = Config(args.config)
    con = open_db(cfg)
    assert_project(con, cfg)

    qdir = cfg.enrich_dir / "queue" / args.run_id
    pdir = cfg.enrich_dir / "patches" / args.run_id
    qdir.mkdir(parents=True, exist_ok=True)
    pdir.mkdir(parents=True, exist_ok=True)

    docs = con.execute(
        "SELECT d.doc_id, d.kb_path, d.language_profile, d.category_raw, d.title,"
        "       COUNT(x.table_uid) AS n"
        " FROM documents d JOIN xtables x ON x.doc_id = d.doc_id"
        " WHERE x.enrichment_tier = ? AND x.is_marker_file = 0"
        "   AND x.parse_status IN ('ok','ragged')"
        "   AND (? = 0 OR x.enrichment_status IN ('pending','mechanical_only'))"
        " GROUP BY d.doc_id ORDER BY n DESC",
        (args.tier, 1 if args.exclude_enriched else 0)).fetchall()

    units = 0
    total_tables = 0
    for d in docs:
        rows = con.execute(
            "SELECT table_uid, source_relpath, parse_status, title_raw, page"
            " FROM xtables WHERE doc_id = ? AND enrichment_tier = ?"
            "   AND is_marker_file = 0 AND parse_status IN ('ok','ragged')"
            "   AND (? = 0 OR enrichment_status IN ('pending','mechanical_only'))"
            " ORDER BY source_relpath",
            (d["doc_id"], args.tier, 1 if args.exclude_enriched else 0)).fetchall()
        if not rows:
            continue
        slices = [rows[i:i + args.max_tables] for i in range(0, len(rows), args.max_tables)]
        for si, sl in enumerate(slices, start=1):
            if args.limit_units is not None and units >= args.limit_units:
                break
            unit_name = d["doc_id"] if len(slices) == 1 else f"{d['doc_id']}__part{si:02d}"
            manifest = {
                "run_id": args.run_id,
                "doc_id": d["doc_id"],
                "unit": unit_name,
                "kb_path": d["kb_path"],
                "language_profile": d["language_profile"],
                "category": d["category_raw"],
                "doc_title": d["title"],
                "patch_out": str(pdir / f"{unit_name}.jsonl"),
                "tables": [dict(r) for r in sl],
            }
            atomic_write_text(qdir / f"{unit_name}.json",
                              json.dumps(manifest, indent=1, ensure_ascii=False))
            units += 1
            total_tables += len(sl)
        if args.limit_units is not None and units >= args.limit_units:
            break

    print(f"rdb_build_queues: run_id={args.run_id} tier={args.tier}")
    print(f"  work units : {units}  (docs: {len(docs)})")
    print(f"  tables     : {total_tables}")
    print(f"  queue dir  : {qdir}")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
