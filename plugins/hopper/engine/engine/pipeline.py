"""Hopper pipeline — process one chunk: extract -> decompose -> emit -> gate, with a
scrounger-style retry ladder and optional content-type prompt routing.

Scrounger ladder per page: L1 re-infer if empty; **L2 re-infer with repeat_penalty if the
output is a repetition loop** (B1 finding: p05/some models loop on dense tables, rep ~0.9).
Routing (A2): GENERAL VLMs with --route do a cheap pass-1 (p00) to classify the page, then
re-infer with the content-type's best prompt. Dedicated OCR models use the fixed default.
Raw per-page HTML is saved keyed by the ORIGINAL image stem (for A/B scoring vs gold).
"""
from __future__ import annotations
import re
from pathlib import Path

from . import config
from .classify import classify_html
from .decompose import decompose
from .emit import emit_chunk
from .gate import gate_chunk, repetition_rate

_FENCE = re.compile(r"^```[a-zA-Z]*\n?|\n?```$", re.MULTILINE)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_REP_THRESHOLD = 0.30
_PROMPT_CACHE: dict[str, str] = {}


def _prompt(pid: str) -> str:
    if pid not in _PROMPT_CACHE:
        _PROMPT_CACHE[pid] = config.prompt_text(pid)
    return _PROMPT_CACHE[pid]


def clean(raw: str) -> str:
    if not raw:
        return ""
    raw = _THINK.sub("", raw)
    raw = _FENCE.sub("", raw)
    return raw.strip()


def process_chunk(server, chunk, kb_dir, prompt_override=None, max_tokens=4096,
                  raw_dir=None, route=False) -> dict:
    is_general = server.model not in config.DEDICATED_OCR
    fixed_pid = config.pick_prompt(server.model, None, prompt_override)
    pages_decomposed = []
    secs_total = 0.0
    route_log, max_rep = {}, 0.0

    for pno, img in chunk.pages:
        if route and is_general and not prompt_override:
            raw0, s0 = server.infer(img, _prompt("p00_base"), max_tokens)   # pass 1: classify
            secs_total += s0
            ptype = classify_html(clean(raw0))
            pid = config.route_prompt(server.model, ptype)
            route_log[pno] = ptype
            if pid == "p00_base":
                pred = clean(raw0)
            else:
                raw, secs = server.infer(img, _prompt(pid), max_tokens)
                secs_total += secs
                pred = clean(raw)
        else:
            pid = fixed_pid
            raw, secs = server.infer(img, _prompt(pid), max_tokens)
            secs_total += secs
            pred = clean(raw)

        if not pred.strip():                                                # L1: re-infer empty
            raw, secs = server.infer(img, _prompt(pid), max_tokens)
            secs_total += secs
            pred = clean(raw)

        rep = repetition_rate(pred)
        if rep > _REP_THRESHOLD:                                            # L2: loop -> repeat_penalty
            raw, secs = server.infer(img, _prompt(pid), max_tokens, extra_samp={"repeat_penalty": 1.3})
            secs_total += secs
            alt = clean(raw)
            if repetition_rate(alt) < rep:
                pred, rep = alt, repetition_rate(alt)
        max_rep = max(max_rep, rep)

        if raw_dir:
            Path(raw_dir).mkdir(parents=True, exist_ok=True)
            (Path(raw_dir) / f"{Path(img).stem}.html").write_text(pred, encoding="utf-8")
        pages_decomposed.append((pno, decompose(pred)))

    emitted = emit_chunk(kb_dir, chunk.chunk_id, chunk.page_lo, chunk.page_hi, pages_decomposed)
    verdict = gate_chunk(emitted, pages_decomposed)
    verdict["max_repetition"] = max_rep
    return {"chunk_id": chunk.chunk_id, "pages": f"{chunk.page_lo}-{chunk.page_hi}",
            "model": server.model, "seconds": round(secs_total, 1), "route": route_log,
            "emitted": emitted, "gate": verdict}
