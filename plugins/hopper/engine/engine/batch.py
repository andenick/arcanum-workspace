"""Hopper batch orchestrator — resumable, crash-safe, huge-batch document extraction.

- Input: a PDF, a directory of PDFs (each -> its own KB folder), or a directory of page
  images (one document).
- Load-once server shared across the whole batch; **restarted every --restart-pages pages**
  (llama-server VRAM-leak mitigation, 2026-05-21 finding).
- BATCH_STATE.json tracks completed chunks -> safe to kill and resume.
- --route: content-type prompt routing for general VLMs (A2). --escalate: re-run gate-failing
  chunks with a stronger model.
"""
from __future__ import annotations
import argparse
import json
import time
from pathlib import Path

from . import config, ingest
from .pipeline import process_chunk
from .server import ModelServer


def iter_documents(input_path: str | Path):
    p = Path(input_path)
    if p.is_file() and p.suffix.lower() == ".pdf":
        yield p.stem, ("pdf", p)
    elif p.is_dir():
        pdfs = sorted(p.glob("*.pdf"))
        if pdfs:
            for pdf in pdfs:
                yield pdf.stem, ("pdf", pdf)
        else:
            yield p.name, ("images", p)
    else:
        raise SystemExit(f"input not found / unsupported: {p}")


def run_batch(input_path, out_root, model, prompt, dpi, chunk_size, restart_pages,
              max_tokens, escalate, save_raw, limit_chunks, route):
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    logs = out_root / "_logs"
    logs.mkdir(exist_ok=True)
    state_f = out_root / "BATCH_STATE.json"
    state = json.loads(state_f.read_text(encoding="utf-8")) if state_f.exists() else {"done": [], "results": []}
    done = set(state["done"])

    server = ModelServer(model, logs / f"server_{model}.log")
    server.start()
    pages_since_restart, processed, failed = 0, 0, []
    t0 = time.time()
    try:
        for docname, (kind, src) in iter_documents(input_path):
            kb = out_root / docname
            chunks = (ingest.ingest_pdf(src, kb, dpi=dpi, chunk_size=chunk_size) if kind == "pdf"
                      else ingest.ingest_images(src, chunk_size=chunk_size))
            for ch in chunks:
                key = f"{docname}#{ch.chunk_id:03d}"
                if key in done:
                    print(f"[skip] {key}", flush=True)
                    continue
                if limit_chunks and processed >= limit_chunks:
                    break
                if pages_since_restart >= restart_pages:
                    print(f"[restart server after {pages_since_restart} pages]", flush=True)
                    server.stop(); server.start(); pages_since_restart = 0
                raw_dir = (kb / "_raw") if save_raw else None
                try:
                    res = process_chunk(server, ch, kb, prompt_override=prompt,
                                        max_tokens=max_tokens, raw_dir=raw_dir, route=route)
                except Exception as e:  # a per-chunk inference error (e.g. server HTTP 500) must NOT kill the batch
                    err = f"{type(e).__name__}: {e}"
                    print(f"  {key:32s}    ERROR  {err[:100]}", flush=True)
                    # mark done so resume skips it; queue it for the escalation pass (retry on the other model)
                    state["done"].append(key); done.add(key)
                    state.setdefault("errors", []).append({"key": key, "error": err[:1000]})
                    state_f.write_text(json.dumps(state, indent=2), encoding="utf-8")
                    pages_since_restart += len(ch.pages)
                    failed.append((docname, kb, ch))
                    continue
                res["doc"] = docname
                pages_since_restart += len(ch.pages)
                processed += 1
                state["results"].append(res); state["done"].append(key); done.add(key)
                state_f.write_text(json.dumps(state, indent=2), encoding="utf-8")
                g, em = res["gate"], res["emitted"]
                flag = "OK" if g["ok"] else "ISSUES:" + ",".join(g["issues"])
                print(f"  {key:32s} {res['seconds']:>6}s  body={em['body_chars']:>5} "
                      f"tbl={em['n_tables']} eq={em['n_equations']} fig={em['n_figures']}  {flag}", flush=True)
                if not g["ok"]:
                    failed.append((docname, kb, ch))

        if escalate and failed and model != config.ESCALATE_MODEL:
            print(f"\n[escalate {len(failed)} chunk(s) -> {config.ESCALATE_MODEL}]", flush=True)
            server.stop()
            esc = ModelServer(config.ESCALATE_MODEL, logs / f"server_{config.ESCALATE_MODEL}.log")
            esc.start()
            try:
                for docname, kb, ch in failed:
                    try:
                        res = process_chunk(esc, ch, kb, prompt_override=prompt, max_tokens=max_tokens, route=route)
                    except Exception as e:  # escalation model also errored -> log to ocr_pending, keep going
                        print(f"  [esc] {docname}#{ch.chunk_id:03d} ERROR {type(e).__name__}: {str(e)[:80]}", flush=True)
                        state.setdefault("ocr_pending", []).append(f"{docname}#{ch.chunk_id:03d}")
                        state_f.write_text(json.dumps(state, indent=2), encoding="utf-8")
                        continue
                    res["doc"] = docname; res["escalated"] = True
                    state["results"].append(res)
                    state_f.write_text(json.dumps(state, indent=2), encoding="utf-8")
                    g = res["gate"]
                    print(f"  [esc] {docname}#{ch.chunk_id:03d} {'OK' if g['ok'] else 'STILL:'+','.join(g['issues'])}",
                          flush=True)
            finally:
                esc.stop()
    finally:
        server.stop()

    results = state["results"]
    (out_root / "HOPPER_SUMMARY.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    ok = sum(1 for r in results if r["gate"]["ok"])
    dt = round(time.time() - t0, 1)
    print(f"\nDONE: {ok}/{len(results)} chunks clean | {dt}s | -> {out_root}", flush=True)


def main():
    ap = argparse.ArgumentParser(description="Hopper — offline document extraction (zero API).")
    ap.add_argument("input", help="PDF file, dir of PDFs, or dir of page images")
    ap.add_argument("--out", required=True, help="output KB root")
    ap.add_argument("--model", default=config.DEFAULT_MODEL, choices=list(config.ROSTER))
    ap.add_argument("--prompt", default=None, help="prompt id override (default: routed/fixed)")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--chunk-size", type=int, default=10)
    ap.add_argument("--restart-pages", type=int, default=1000)
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--route", action="store_true", help="content-type prompt routing (general VLMs)")
    ap.add_argument("--escalate", action="store_true", help="re-run gate-failing chunks with ESCALATE_MODEL")
    ap.add_argument("--save-raw", action="store_true", help="keep per-page raw HTML (stem-keyed)")
    ap.add_argument("--limit-chunks", type=int, default=0, help="cap chunks (smoke test)")
    a = ap.parse_args()
    run_batch(a.input, a.out, a.model, a.prompt, a.dpi, a.chunk_size, a.restart_pages,
              a.max_tokens, a.escalate, a.save_raw, a.limit_chunks, a.route)


if __name__ == "__main__":
    main()
