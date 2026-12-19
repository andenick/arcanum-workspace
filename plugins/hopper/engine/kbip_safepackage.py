"""KBIP W6 — dated safe-package: backup -> integrity check -> combine (archive-don't-delete).

Produces, for a KBIP-tagged project KB:
  - INTEGRATION_CHECK_{YYYYMMDD}.json  — the gate: per-doc 4-artifact + chunk markers + RDB_METADATA
      schema-valid + READ_METHOD present + manifest provenance complete + PENDING accounted + ledger row.
  - BACKUP_MANIFEST.json               — per-doc inventory (md5, artifacts, sizes, rdb lines, read_method).
  - KB_HOPPER_{project}_{YYYYMMDD}.zip  — physical backup (only with --zip; routed to --dest, default <HOPPER_LEDGER_ROOT>/_kbip_packages).
COMBINE (mark package canonical) happens ONLY if the gate PASSES. Existing packages are archived, never
deleted. CLI: python kbip_safepackage.py <KB_root> --project example-project [--zip] [--dest DIR]
"""
from __future__ import annotations
import csv, json, sys, argparse, zipfile, hashlib
from pathlib import Path
from datetime import date

ROBERT = Path(__import__("os").environ.get("HOPPER_LEDGER_ROOT", "ledgers"))
PROCESSING_LOG = ROBERT / "Knowledge_Base/_ledgers/PROCESSING_LOG.csv"
TODAY = date.today().strftime("%Y%m%d")
REQUIRED_RDB_KEYS = {"source_relpath", "field_basis", "transcription_status"}


def _ledger_md5s() -> set:
    if not PROCESSING_LOG.exists():
        return set()
    return {r["source_md5"] for r in csv.DictReader(open(PROCESSING_LOG, encoding="utf-8", errors="replace"))
            if r.get("process_type") == "Hopper"}


def _check_doc(d: Path, ledger_md5s: set) -> dict:
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8")) if (d / "manifest.json").exists() else {}
    hd = (d / "artifacts" if (d / "artifacts").exists() else d / "hdarp")
    ft = sorted(hd.glob("FULL_TEXT_chunks_*.md")) if hd.exists() else []
    checks, fails = {}, []
    # 1. 4 artifacts (body required; tables/equations/figures dirs present-or-noted)
    checks["body"] = bool(ft)
    checks["tables_dir"] = (hd / "CSV_Tables").exists()
    checks["equations_dir"] = (hd / "equations").exists()
    checks["figures_dir"] = (hd / "figures").exists()
    # 2. chunk markers
    body = "".join(p.read_text(encoding="utf-8", errors="replace") for p in ft)
    checks["chunk_markers"] = ("<!-- chunk" in body) or ("[CHUNK_" in body) or ("<!-- page" in body)
    # 3. RDB_METADATA schema-valid (every line json + required keys); body-only docs (no CSVs) need no lines
    n_csvs = len(list((hd / "CSV_Tables").glob("*.csv"))) if (hd / "CSV_Tables").exists() else 0
    rp = d / "RDB_METADATA.jsonl"
    rdb_lines, rdb_ok = 0, True
    if rp.exists():
        for ln in rp.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            rdb_lines += 1
            try:
                obj = json.loads(ln)
                if not REQUIRED_RDB_KEYS.issubset(obj):
                    rdb_ok = False
            except Exception:
                rdb_ok = False
        if n_csvs > 0 and rdb_lines == 0:      # has tables but emitted no metadata -> incomplete
            rdb_ok = False
    else:
        rdb_ok = (n_csvs == 0)                  # no sidecar is fine only when there are no tables
    checks["rdb_metadata_valid"] = rdb_ok
    # 4. READ_METHOD present
    rm = json.loads((d / "READ_METHOD.json").read_text(encoding="utf-8")) if (d / "READ_METHOD.json").exists() else {}
    checks["read_method_present"] = bool(rm.get("read_method"))
    # 5. manifest provenance complete (32-char md5 + page_count>0)
    md5 = man.get("md5", "")
    checks["manifest_provenance"] = (len(md5) == 32 and (man.get("page_count") or 0) > 0)
    # 6. PENDING accounted (count, informational — not a fail)
    pending = body.count("[PENDING_VLM_EXTRACTION]")
    # 7. ledger row present
    checks["ledger_row"] = md5 in ledger_md5s
    hard = ["body", "chunk_markers", "rdb_metadata_valid", "read_method_present", "manifest_provenance", "ledger_row"]
    for k in hard:
        if not checks[k]:
            fails.append(k)
    return {"doc_id": d.name, "md5": md5, "read_method": rm.get("read_method", ""), "rdb_lines": rdb_lines,
            "pending_pages": pending, "checks": checks, "fails": fails, "pass": not fails}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kb_root"); ap.add_argument("--project", required=True)
    ap.add_argument("--zip", action="store_true"); ap.add_argument("--dest", default=str(ROBERT / "_kbip_packages"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    kb = Path(a.kb_root)
    # Out-dir is layout-tolerant. For a KB nested under <proj>/Technical/Knowledge_Base,
    # kb.parent is ALREADY <proj>/Technical — re-appending "Technical" produced the
    # doubled-Technical dir (<proj>/Technical/Technical/KBIP_Integration). example-project-layout
    # (<proj>/Knowledge_Base) keeps its byte-identical <proj>/Technical/KBIP_Integration.
    if a.out:
        out = Path(a.out)
    elif kb.parent.name == "Technical":
        out = kb.parent / "KBIP_Integration"
    else:
        out = kb.parent / "Technical" / "KBIP_Integration"
    out.mkdir(parents=True, exist_ok=True)
    docs = sorted(d for d in kb.iterdir() if d.is_dir() and d.name.startswith("DOC"))
    ledger = _ledger_md5s()

    results = [_check_doc(d, ledger) for d in docs]
    passed = [r for r in results if r["pass"]]
    failed = [r for r in results if not r["pass"]]
    gate = {"project": a.project, "date": TODAY, "kbip_version": "1.0", "n_docs": len(results),
            "n_pass": len(passed), "n_fail": len(failed), "gate": "PASS" if not failed else "FAIL",
            "total_rdb_lines": sum(r["rdb_lines"] for r in results),
            "total_pending_pages": sum(r["pending_pages"] for r in results),
            "failures": [{"doc_id": r["doc_id"], "fails": r["fails"]} for r in failed],
            "per_doc": results}
    check_p = out / f"INTEGRATION_CHECK_{TODAY}.json"
    check_p.write_text(json.dumps(gate, indent=2), encoding="utf-8")

    backup_manifest = {"project": a.project, "date": TODAY, "kbip_version": "1.0", "n_docs": len(docs),
                       "docs": [{"doc_id": r["doc_id"], "md5": r["md5"], "read_method": r["read_method"],
                                 "rdb_lines": r["rdb_lines"], "pending_pages": r["pending_pages"]} for r in results]}
    (out / "BACKUP_MANIFEST.json").write_text(json.dumps(backup_manifest, indent=2), encoding="utf-8")

    print(f"INTEGRATION_CHECK {TODAY}: {gate['gate']}  ({len(passed)}/{len(results)} pass; "
          f"{gate['total_rdb_lines']} rdb lines; {gate['total_pending_pages']} PENDING pages accounted)")
    if failed:
        print(f"  GATE FAIL -> COMBINE BLOCKED. {len(failed)} doc(s):")
        for r in failed[:10]:
            print(f"    {r['doc_id']}: missing {r['fails']}")
        print(f"  check: {check_p}")
        return 1

    # COMBINE only on pass (mark canonical); archive-don't-delete prior marker
    combined = out / "COMBINED.json"
    if combined.exists():
        combined.replace(out / f"COMBINED_archived_{TODAY}.json")
    combined.write_text(json.dumps({"project": a.project, "combined_date": TODAY, "gate": "PASS",
                                    "n_docs": len(passed), "check": check_p.name}, indent=2), encoding="utf-8")
    print(f"  COMBINE OK -> {combined.name}")

    if a.zip:
        dest = Path(a.dest); dest.mkdir(parents=True, exist_ok=True)
        zp = dest / f"KB_HOPPER_{a.project}_{TODAY}.zip"
        print(f"  zipping {len(docs)} docs -> {zp} (this is the full {a.project} KB, may take minutes) ...")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for d in docs:
                for f in d.rglob("*"):
                    if f.is_file():
                        z.write(f, f.relative_to(kb))
            z.writestr("INTEGRATION_CHECK.json", check_p.read_text(encoding="utf-8"))
            z.writestr("BACKUP_MANIFEST.json", (out / "BACKUP_MANIFEST.json").read_text(encoding="utf-8"))
        sha = hashlib.sha256(zp.read_bytes()).hexdigest() if zp.stat().st_size < 2**31 else "(too-large-skipped)"
        print(f"  zip {round(zp.stat().st_size/2**20,1)} MB  sha256={sha[:16]}..")
    return 0


if __name__ == "__main__":
    sys.exit(main())
