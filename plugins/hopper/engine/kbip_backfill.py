"""KBIP backfill — tag an existing Hopper KB with all read-method self-declaration surfaces.

For each KB doc folder this writes/refreshes (idempotently, non-destructively, additive-only):
  - RDB_METADATA.jsonl        (via hopper_to_rdb.emit_for_doc — the native-enrichment sidecar)
  - READ_METHOD.json          (v1.0 per-doc read-method tag)
  - manifest.json.read_method + .read_version  (top-level field)
  - a `<!-- read_method: Hopper Line v2 v1.0 -->` header line in each FULL_TEXT_chunks_*.md

Used for the example-project proof (back-fill the already-extracted KB) and as the per-doc step the
/hopper-integrate on-ramp will call. CLI: python kbip_backfill.py <KB_root> [--limit N] [--only DOCID,...]
"""
from __future__ import annotations
import csv, json, sys, argparse
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).parent))
import hopper_to_rdb  # the W1 emitter

KBIP_VERSION = "1.0"
READ_ENGINE = "Hopper Line v2"
READ_VERSION = "v1.0"
HEADER = "<!-- read_method: Hopper Line v2 v1.0 -->"
# Hopper's champion routing (the engine's per-content-type models; per-doc models_used is usually unrecorded).
DEFAULT_MODELS = {"text": "dots.ocr", "escalate_text": "dots.mocr-gguf", "tables": "GLM-OCR",
                  "tables_spanning": "Nemotron-Parse", "equations": "Chandra-OCR-2",
                  "charts": "Qwen3.6-VL-REAP", "describe": "Qwen3-VL-8B-Instruct", "escalate": "olmOCR-2-7B"}

def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)

def resolve_project_root(kb_root: Path) -> Path:
    """Anchor that RDB_METADATA source_relpath is resolved against — MUST match how
    the robert-db harvest interprets robertdb_config.json's project_root (rdb_harvest
    mints source_relpath as ``csv_path.relative_to(cfg.project_root)`` and matches the
    sidecar's source_relpath against the same anchor). Layout-tolerant:
      - example-project  (<proj>/Knowledge_Base)            -> kb_root.parent == <proj>          (unchanged)
      - an example corpus  (<proj>/Technical/Knowledge_Base)  -> strip trailing "Technical" == <proj>
    The old code used doc_dir.parent.parent, which for the Technical-nested layout
    anchored at <proj>/Technical, so the sidecar relpath ("Knowledge_Base/...") never
    matched the harvest's minted key ("Technical/Knowledge_Base/...") -> native
    enrichment silently unmatched and transcription_status defaulted to L.
    Override with --project-root (the reference semantics of the earlier manual workaround)."""
    base = kb_root.resolve().parent
    if base.name == "Technical":
        base = base.parent
    return base

def backfill_doc(doc_dir: Path, project_root: Path) -> dict:
    doc_id = doc_dir.name
    man_p = doc_dir / "manifest.json"
    man = json.loads(man_p.read_text(encoding="utf-8")) if man_p.exists() else {}
    out = {"doc_id": doc_id, "rdb_lines": 0, "read_method_json": False, "manifest_tagged": False, "headers": 0,
           "errors": []}
    # 1. RDB_METADATA.jsonl  (emit_for_doc(doc_dir, project_root) -> dict)
    try:
        res = hopper_to_rdb.emit_for_doc(doc_dir, project_root)
        lc = res.get("lines")
        out["rdb_lines"] = lc if isinstance(lc, int) else (len(lc) if lc else res.get("n_tables", 0))
    except Exception as e:
        out["errors"].append(f"rdb:{e}")
    # 2. READ_METHOD.json
    models = man.get("models_used") or {}
    if not models:
        models = DEFAULT_MODELS
    rm = {"schema_version": "1.0", "read_method": "Hopper", "read_engine": READ_ENGINE, "read_version": READ_VERSION,
          "extraction_method": "verbatim", "models_used": models, "native_enrichment": (doc_dir / "RDB_METADATA.jsonl").exists(),
          "confidence_sidecar": "confidence.json", "source_md5": man.get("md5", ""),
          "read_date": datetime.now(timezone.utc).date().isoformat(), "validation": "VALIDATION.json",
          "kbip_version": KBIP_VERSION, "notes": ""}
    _write_atomic(doc_dir / "READ_METHOD.json", json.dumps(rm, ensure_ascii=False, indent=2))
    out["read_method_json"] = True
    # 3. manifest.read_method (additive)
    if man and man.get("read_method") != "Hopper":
        man["read_method"] = "Hopper"; man["read_version"] = f"{READ_ENGINE} {READ_VERSION}"
        _write_atomic(man_p, json.dumps(man, ensure_ascii=False, indent=2))
        out["manifest_tagged"] = True
    elif man:
        out["manifest_tagged"] = True
    # 4. FULL_TEXT header (idempotent)
    hd = (doc_dir / "artifacts" if (doc_dir / "artifacts").exists() else doc_dir / "hdarp")
    for ft in (hd.glob("FULL_TEXT_chunks_*.md") if hd.exists() else []):
        body = ft.read_text(encoding="utf-8", errors="replace")
        if HEADER not in body[:200]:                    # idempotent: only add once
            _write_atomic(ft, HEADER + "\n" + body)
            out["headers"] += 1
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kb_root")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--only", default=None)
    ap.add_argument("--project-root", default=None,
                    help="anchor for RDB_METADATA source_relpath; must equal robertdb_config.json's "
                         "project_root. Default: derived from the KB root (strips a trailing 'Technical' "
                         "segment so Technical-nested KBs anchor at the project root, not <proj>/Technical).")
    a = ap.parse_args()
    kb = Path(a.kb_root)
    project_root = Path(a.project_root).resolve() if a.project_root else resolve_project_root(kb)
    docs = sorted(d for d in kb.iterdir() if d.is_dir() and d.name.startswith("DOC"))
    if a.only:
        keep = set(a.only.split(",")); docs = [d for d in docs if d.name in keep]
    if a.limit:
        docs = docs[: a.limit]
    print(f"project_root (source_relpath anchor): {project_root}")
    rows = [backfill_doc(d, project_root) for d in docs]
    ok = sum(1 for r in rows if r["read_method_json"] and not r["errors"])
    tot_lines = sum(r["rdb_lines"] for r in rows)
    errs = [r for r in rows if r["errors"]]
    print(f"backfilled {ok}/{len(rows)} docs; RDB_METADATA lines: {tot_lines}; headers added: {sum(r['headers'] for r in rows)}")
    if errs:
        print(f"  {len(errs)} docs with errors:")
        for r in errs[:10]:
            print(f"    {r['doc_id']}: {r['errors']}")

if __name__ == "__main__":
    main()
