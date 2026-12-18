"""Hopper Line — pipeline MODE C: Cheap-Default + Gate-Escalate (NO voting).

Two passes, economical by design:

  1. **Cheap default pass.** Every VLM page runs the cheap default extractor (the
     dispatcher's routed model, which for most pages is ``dots.ocr``) exactly once, via
     :func:`hopperline.extract.extract_vlm`. Born-digital pages still bypass the GPU
     through :func:`hopperline.extract.extract_embedded`.

  2. **Gate + escalate.** A quality gate
     (:func:`hopperline.pipelines._common.gate_blocks`, which reuses
     ``engine.gate.repetition_rate`` and mirrors ``engine.gate.gate_chunk``'s
     empty/completeness checks) inspects each page's blocks. ONLY pages that FAIL the
     gate are re-run with a stronger model — the per-content-type champion when the
     failure points at a specific type (table/equation), otherwise the escalation model
     (default ``olmOCR-2-7B`` — a reliable dedicated-OCR recovery model). The escalated
     output replaces the cheap output for that page ONLY when it is genuinely better
     (passes the gate / breaks a loop / recovers real text), never merely longer, and
     never when it reads like meta-commentary or leaked reasoning.

This is a RETRY, not a vote: a page is extracted by exactly one model unless it fails
the gate, in which case it is re-extracted by one stronger model. Consensus/voting is a
benchmark-time concept and is deliberately absent here (battery plan §2C, locked
decision #8/#11). Born-digital pages are never escalated (the text layer is ground truth).
"""
from __future__ import annotations

import os
import os as _os
from typing import Optional

from hopperline.schema import ContentBlock, PageAssessment, WorkOrder
from hopperline import dispatch as _dispatch
from hopperline import extract as _extract
from hopperline.describe import _strip_think

from ._common import (
    ServerProvider,
    champion_models,
    escalate_model,
    get_server,
    gate_blocks,
)

_EMBEDDED_ROUTE = "embedded_text"

# Cheap meta-commentary / refusal heuristic. A hybrid-thinking escalation model
# (e.g. Qwen3.6-VL-REAP) can leak chain-of-thought ("The user has provided an image
# ...") or a refusal instead of OCR text. Such output is often LONGER than the real
# (short) OCR — so a length-only replacement guard would wrongly accept it (2026-05-23
# bug). These prefixes flag output that is talking ABOUT the page rather than
# transcribing it; matched case-insensitively on the lstripped head of the body text.
_META_PREFIXES = (
    "the user has provided", "the user wants", "the user is asking", "the image shows",
    "the image is", "the image depicts", "this image shows", "this image is",
    "this document is", "this document appears", "this is a document", "this is an image",
    "this page is", "this page shows", "this appears to be", "the document is",
    "i need to", "i'll", "i will", "i'm sorry", "i am sorry", "i cannot", "i can't",
    "as an ai", "let me", "first, i", "okay,", "sure,", "here is the", "here's the",
)


def _body_text(blocks: list[ContentBlock]) -> str:
    """Concatenate the non-structural body text of a page's blocks (gate's view)."""
    parts = []
    for b in blocks:
        if b.type in ("table", "equation", "figure", "chart", "image"):
            continue
        txt = (b.text or "").strip()
        if txt:
            parts.append(txt)
    return "\n".join(parts)


def _looks_like_meta(text: str) -> bool:
    """True if ``text`` reads like meta-commentary / a refusal rather than OCR output.

    Checks the lstripped head against :data:`_META_PREFIXES` (case-insensitive). Cheap,
    prefix-only — it does NOT try to understand the page, just to reject the obvious
    "talking about the image" failure mode that fooled the old length-only guard.
    """
    head = (text or "").lstrip().lower()[:60]
    return any(head.startswith(p) for p in _META_PREFIXES)


def _agreement(a: str, b: str) -> float:
    """Normalized text similarity (0..1) between two models' outputs for one page.

    F1 (2026-05-25): mode-C already runs the cheap default AND the escalate model on every
    gate-flagged page, so their agreement is a FREE per-page confidence signal — validated
    to predict CER at Spearman -0.98. Low agreement => the two
    models disagree => the page is genuinely uncertain => flag for review. No extra GPU.
    """
    a = " ".join((a or "").lower().split())
    b = " ".join((b or "").lower().split())
    if not a and not b:
        return 1.0
    try:
        from rapidfuzz.distance import Levenshtein
        return 1.0 - Levenshtein.distance(a, b) / max(len(a), len(b), 1)
    except Exception:
        import difflib
        return difflib.SequenceMatcher(None, a, b).ratio()


def _write_confidence(floor: str, doc_id: str, confidences: dict[int, float],
                      review_threshold: float = 0.6,
                      route_notes: Optional[dict[int, dict]] = None,
                      escalations: Optional[dict[int, dict]] = None) -> None:
    """Write the per-page confidence sidecar + append low-confidence pages to the floor's
    review queue (F1). Pure side-effect; never raises into the pipeline.

    Args:
        floor: factory-floor root (the sidecar lives under ``Outputs/<doc_id>/``).
        doc_id: stable document id.
        confidences: per-page cross-model-agreement confidence (0..1).
        review_threshold: pages below this confidence are appended to ``_REVIEW_QUEUE.csv``.
        route_notes: G2 silent-degradation signal — ``{page_idx: {"routed_model", "final_model",
            "native_route_failed"}}`` for any page whose pass-2 escalation REPLACED a block
            produced by a different pass-1 (work-order) model. Persisted into
            ``confidence.json`` under a ``"_route_notes"`` key, and a ``native_route_failed``
            page is ALWAYS forced into the review queue (reason ``native_route_failed``)
            regardless of its agreement confidence, so a native-route failure is never silent.
        escalations: per-page escalation
            observability: ``{page_idx: {"cheap_model", "esc_model", "replaced", "recovery"}}``
            for EVERY gate-failed page that attempted escalation (whether or not the output
            replaced the cheap read). Persists under ``confidence.json``'s ``"_escalations"``
            key. This closes the P1 blind spot (forced-escalation pages
            were re-read by the SAME champion — equation pages route to the equation
            champion — and nothing on disk recorded that the escalation had fired at all).
    """
    if not confidences and not route_notes and not escalations:
        return
    route_notes = route_notes or {}
    escalations = escalations or {}
    import csv
    import json
    from pathlib import Path
    try:
        out = Path(floor) / "Outputs" / doc_id
        out.mkdir(parents=True, exist_ok=True)
        payload: dict = {str(k): round(v, 4) for k, v in sorted(confidences.items())}
        if escalations:
            payload["_escalations"] = {str(k): escalations[k] for k in sorted(escalations)}
        if route_notes:
            # Surface the routed-vs-final model divergence (esp. a native route that fell back
            # to a GGUF model) so a downstream auditor can see WHY a page was re-modeled.
            payload["_route_notes"] = {
                str(k): route_notes[k] for k in sorted(route_notes)
            }
        (out / "confidence.json").write_text(
            json.dumps(payload, indent=1), encoding="utf-8")
        # Rebuild THIS doc's review rows from the complete confidence map so the queue is
        # idempotent across resumes/re-runs (no duplicate rows): drop any existing rows for
        # this doc_id, then append its current low-confidence pages.
        q = Path(floor) / "_REVIEW_QUEUE.csv"
        header = ["doc_id", "page_idx", "confidence", "reason"]
        kept: list[list[str]] = []
        if q.exists():
            with open(q, newline="", encoding="utf-8") as f:
                allrows = list(csv.reader(f))
            body = allrows[1:] if (allrows and allrows[0] == header) else allrows
            # keep this doc's DOC-LEVEL rows (page_idx == -1: warm-up
            # fallback / extract-skipped markers written by orchestrator._append_review_row);
            # only the per-page rows are rebuilt from the confidence map.
            kept = [r for r in body if r and (r[0] != doc_id or (len(r) > 1 and r[1] == "-1"))]
        # G2: a native-route failure (native pass-1 model replaced by a GGUF fallback) is a
        # silent-degradation hazard -> ALWAYS queue it for review, whatever the agreement score.
        flagged_native: set[int] = {
            p for p, n in route_notes.items() if n.get("native_route_failed")
        }
        for p in sorted(flagged_native):
            c = confidences.get(p, 0.0)
            note = route_notes[p]
            kept.append([doc_id, str(p), f"{round(c, 4)}",
                         f"native_route_failed:{note.get('routed_model', '?')}"
                         f"->{note.get('final_model', '?')}"])
        for p, c in sorted(confidences.items()):
            if c < review_threshold and p not in flagged_native:
                kept.append([doc_id, str(p), f"{round(c, 4)}", "low_cross_model_agreement"])
        with open(q, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(kept)
    except Exception:
        pass


def _clean_blocks(blocks: list[ContentBlock]) -> list[ContentBlock]:
    """Strip any leaked <think> reasoning from the text of each block in place.

    Defense-in-depth on the escalation output (``extract_vlm`` already strips the raw
    HTML before decompose, but a future code path / model marker could slip through —
    an empty description beats leaked reasoning)."""
    for b in blocks:
        if b.text:
            b.text = _strip_think(b.text)
    return blocks


def _escalation_model_for(gate: dict, assessment: PageAssessment,
                          champions: dict[str, str], cfg: Optional[dict]) -> str:
    """Choose the escalation model for a gate-flagged page.

    If the page is known to carry tables/equations, prefer that content-type's champion
    (the failure is likely structural); otherwise fall back to the general escalation
    model (the strongest recovery model). The page-level escalation is still ONE model.

    degraded/historical-EN coverage escalation. For an ENGLISH prose
    page (no tables/equations) whose cheap dots.ocr read abstained / went empty (the degraded-EN
    coverage-failure mode), escalate to ``cfg["escalation_model_en"]`` (default ``dots.mocr`` —
    NEW degraded_en champion CER 0.0118 full-coverage, served via the native dual-runtime tier).
    Only English prose takes this route (the language guard avoids sending a mis-IDed Cyrillic
    scan to a model that is not the Cyrillic champion). ROLLBACK: cfg["escalation_model_en"]=
    "olmOCR-2-7B" (the prior frozen escalation model), or unset it (falls through to escalate_model).
    """
    if assessment.has_equations:
        return champions["equation"]
    if assessment.has_tables:
        return champions["table"]
    # English prose abstention/empty -> degraded-EN coverage-escalation model.
    if cfg and cfg.get("escalation_model_en"):
        langs = assessment.languages or []
        top = (langs[0].get("lang") if langs and isinstance(langs[0], dict) else None)
        doc_lang = cfg.get("doc_language") or cfg.get("language")
        eff_lang = (str(top).lower().split("-")[0] if top
                    else (str(doc_lang).lower().split("-")[0] if doc_lang else None))
        if eff_lang == "en":
            return str(cfg["escalation_model_en"])
    return escalate_model(cfg)


def run(
    assessments: list[PageAssessment],
    *,
    server_provider: ServerProvider,
    floor: str,
    doc_id: str,
    src_pdf: str,
    cfg: Optional[dict] = None,
    resume: Optional[dict] = None,
) -> dict[int, list[ContentBlock]]:
    """Run MODE C (Cheap-Default + Gate-Escalate) over a document's pages.

    Pass 1 runs the cheap default on every VLM page (born-digital pages bypass the GPU);
    pass 2 re-runs ONLY gate-flagged pages with a stronger model. Never raises on a
    single bad page.

    Args:
        assessments: per-page assessor outputs (Station 2), one document's worth.
        server_provider: :data:`ServerProvider` mapping a model name to a started server.
        floor: factory-floor root (signature parity; MODE C does not crop).
        doc_id: stable document id (signature parity).
        src_pdf: source PDF path (born-digital pages read its text layer).
        cfg: optional config — ``champion_models`` / ``escalate_model`` overrides, plus
            gate thresholds ``min_body_chars`` / ``max_repetition``, and the dispatcher's
            doc-level language hint.

    Returns:
        ``{page_idx: [ContentBlock, ...]}`` with blocks in reading order. The flagged/
        escalated set is recorded for observability under ``blocks_by_page[...]`` blocks'
        ``model`` field (escalated pages carry the stronger model's name).
    """
    cfg = cfg or {}
    # ---- page-level resume (set by the orchestrator; empty on a fresh run) ----
    resume = resume or {}
    _done: set = resume.get("done") or set()
    _pre_blocks: dict = resume.get("blocks") or {}
    _pre_conf: dict = resume.get("conf") or {}
    _on_page_done = resume.get("on_page_done")
    champions = champion_models(cfg)
    gate_kwargs = {}
    if "min_body_chars" in cfg:
        gate_kwargs["min_body_chars"] = int(cfg["min_body_chars"])
    if "max_repetition" in cfg:
        gate_kwargs["max_repetition"] = float(cfg["max_repetition"])
    # repetition ceiling used by the replacement guard (gate's default is 0.5).
    max_rep = float(cfg.get("max_repetition", 0.5))

    blocks_by_page: dict[int, list[ContentBlock]] = {}
    # remember each page's work order so escalation knows whether it was born-digital
    work_orders: dict[int, WorkOrder] = {}
    # G2 silent-degradation signal: record any page whose pass-2 escalation REPLACED a block
    # produced by a different pass-1 model — ESPECIALLY a native-routed model that fell back to
    # a GGUF escalation model (the Nemotron-blank -> dots.ocr path). Keyed by page_idx.
    route_notes: dict[int, dict] = {}
    # P14: per-page escalation observability (see _write_confidence docstring).
    escalations: dict[int, dict] = {}

    # ---- Pass 1: cheap default on every page ----
    # Flag-guarded (flag HOPPER_PASS1_GROUP_BY_MODEL=1, default OFF): with the native table tier on,
    # consecutive pages alternate between the GGUF vision model and Nemotron-Parse, and the single-resident provider
    # swaps (stop + start, ~50-60 s) on EVERY switch — measured on the 1930 volume: one page per model load, zero
    # pages finalized in 40 min. With the flag ON the work orders (deterministic, no GPU) are built first and the pages
    # are processed grouped by (route, model) in first-seen order; results are keyed by page_idx so nothing downstream
    # depends on processing order. Rollback: unset the flag.
    _pass1_pages = [pa for pa in assessments if pa.page_idx not in _done]
    for pa in assessments:
        if pa.page_idx in _done:  # resume: a prior run already finalized this page
            blocks_by_page[pa.page_idx] = _pre_blocks.get(pa.page_idx, [])
    _pre_wo: dict[int, WorkOrder] = {}
    if _os.environ.get("HOPPER_PASS1_GROUP_BY_MODEL", "") == "1":
        for pa in _pass1_pages:
            try:
                _pre_wo[pa.page_idx] = _dispatch.make_work_order(pa, cfg=cfg)
            except Exception:  # noqa: BLE001 — the per-page try below reports it
                pass
        _grp_order: dict[str, int] = {}

        def _grp_key(pa: PageAssessment) -> tuple[int, int]:
            wo = _pre_wo.get(pa.page_idx)
            m = "" if (wo is None or wo.route == _EMBEDDED_ROUTE) else str(wo.model)
            return (_grp_order.setdefault(m, len(_grp_order)), pa.page_idx)

        _pass1_pages = sorted(_pass1_pages, key=_grp_key)
        _counts: dict[str, int] = {}
        for pa in _pass1_pages:
            wo = _pre_wo.get(pa.page_idx)
            m = "embedded" if (wo is None or wo.route == _EMBEDDED_ROUTE) else str(wo.model)
            _counts[m] = _counts.get(m, 0) + 1
        print(f"[mode-c] pass-1 grouped by model (HOPPER_PASS1_GROUP_BY_MODEL=1): {_counts}", flush=True)
    # Flag-guarded (flag HOPPER_PASS1_PERSIST=1, default OFF): provisional pass-1 store — pages a prior run
    # already read in pass 1 are taken from resume["p1_blocks"] (the work order is still built; pass 2 runs over them as
    # usual); every freshly produced page is handed to resume["on_page1_done"] the instant it exists.
    _p1_on = os.environ.get("HOPPER_PASS1_PERSIST", "") == "1"
    _p1_done: set = (resume.get("p1_done") or set()) if _p1_on else set()
    _p1_blocks: dict = (resume.get("p1_blocks") or {}) if _p1_on else {}
    _on_page1_done = resume.get("on_page1_done") if _p1_on else None
    _p1_resumed = 0
    for pa in _pass1_pages:
        try:
            wo = _pre_wo.get(pa.page_idx) or _dispatch.make_work_order(pa, cfg=cfg)
            work_orders[pa.page_idx] = wo
            if _p1_on and pa.page_idx in _p1_done:
                blocks = _p1_blocks.get(pa.page_idx, [])
                _p1_resumed += 1
            elif wo.route == _EMBEDDED_ROUTE:
                blocks = _extract.extract_embedded(wo, pa, src_pdf)
            else:
                server = get_server(server_provider, wo.model)
                blocks = _extract.extract_vlm(wo, pa, server=server)
        except Exception as exc:
            blocks = [ContentBlock(type="text", page_idx=pa.page_idx,
                                   bbox=[0.0, 0.0, 1000.0, 1000.0],
                                   text=f"[PIPELINE_ERROR mode=C pass1: {type(exc).__name__}: {exc}]",
                                   model="", score=0.0)]
        blocks_by_page[pa.page_idx] = blocks
        if _on_page1_done is not None and pa.page_idx not in _p1_done:
            try:
                _on_page1_done(pa.page_idx, blocks)
            except Exception:  # noqa: BLE001 — persistence must never break the page
                pass
    if _p1_on:
        print(f"[mode-c] pass-1 resumed {_p1_resumed} page(s) from pages_blocks_p1 (HOPPER_PASS1_PERSIST=1)", flush=True)

    # F1: per-page confidence. born-digital=1.0 (text layer is truth); cheap-gate-pass=0.95;
    # gate-fail default 0.4, overwritten by cross-model agreement once both models have run.
    # Resumed pages are seeded from the per-page store so the final sidecar is complete.
    confidences: dict[int, float] = {idx: _pre_conf.get(idx, 0.95) for idx in _done}

    def _final(idx: int) -> None:
        """Persist a page the instant it is finalized (the resume backbone).

        Called at every terminal point of pass 2 so a kill mid-document never loses a
        completed page. No-op on a fresh run with no resume hook installed.
        """
        if _on_page_done is not None:
            _on_page_done(idx, blocks_by_page.get(idx, []), confidences.get(idx, 0.4))

    # ---- Pass 2: gate + escalate ONLY the flagged pages (a retry, not a vote) ----
    for pa in assessments:
        if pa.page_idx in _done:  # resume: already finalized + persisted by a prior run
            continue
        wo = work_orders.get(pa.page_idx)
        # born-digital pages are never escalated: the PDF text layer is ground truth.
        if wo is not None and wo.route == _EMBEDDED_ROUTE:
            confidences[pa.page_idx] = 1.0
            _final(pa.page_idx)
            continue
        gate = gate_blocks(blocks_by_page.get(pa.page_idx, []), **gate_kwargs)
        if gate["ok"]:
            confidences[pa.page_idx] = 0.95  # passed cheap gate, no second opinion needed
            _final(pa.page_idx)
            continue  # cheap output passed the gate -> keep it, no GPU spent

        confidences[pa.page_idx] = 0.4  # failed cheap gate, uncertain until the 2nd model agrees
        cheap_text = _body_text(blocks_by_page.get(pa.page_idx, []))  # capture BEFORE any replace
        cheap_model = wo.model if wo else ""
        model = _escalation_model_for(gate, pa, champions, cfg)
        escalations[pa.page_idx] = {"cheap_model": cheap_model, "esc_model": model,
                                    "replaced": False, "recovery": None}
        try:
            server = get_server(server_provider, model)
            if server is None:
                _final(pa.page_idx)
                continue  # no stronger model available -> keep the (flagged) cheap output
            esc_wo = WorkOrder(page_idx=pa.page_idx, route=wo.route if wo else "default",
                               model=model, prompt_id=wo.prompt_id if wo else "p00_base",
                               dpi=wo.dpi if wo else pa.dpi,
                               engine=wo.engine if wo else "llama.cpp")
            escalated = _extract.extract_vlm(esc_wo, pa, server=server)
        except Exception:
            _final(pa.page_idx)
            continue  # escalation failed -> keep the cheap output (flagged), keep moving

        if not escalated:
            _final(pa.page_idx)
            continue
        # Strip any leaked <think> reasoning before judging/using the escalation.
        escalated = _clean_blocks(escalated)
        esc_text = _body_text(escalated)
        # F1: both models have now run on this page -> agreement is the confidence signal.
        confidences[pa.page_idx] = round(_agreement(cheap_text, esc_text), 4)

        # Reject meta-commentary / refusals outright: a thinking-leak ("The user has
        # provided an image ...") is often LONGER than the real (short) OCR, so a
        # length-only guard would wrongly ACCEPT it and overwrite good output. Never
        # replace good OCR with the model talking about the page.
        if _looks_like_meta(esc_text):
            _final(pa.page_idx)
            continue

        # Replace ONLY when the escalation is genuinely BETTER. Now that meta-commentary
        # is rejected and <think> is stripped, the remaining improvement signals are:
        #   * it PASSES the gate (clean, complete recovery), OR
        #   * it broke a loop  -> materially lower repetition (the cheap pass was looping), OR
        #   * it recovered real text the cheap pass missed -> MORE body chars, AND it is
        #     itself not a degenerate loop (its own repetition is below the gate ceiling).
        # The bare ``body_chars >`` test alone was the bug (verbose thinking-leak beats
        # real OCR on length); it is now safe only behind the meta + repetition guards.
        esc_gate = gate_blocks(escalated, **gate_kwargs)
        broke_loop = esc_gate["repetition"] < gate["repetition"]
        recovered_text = (
            esc_gate["body_chars"] > gate["body_chars"]
            and esc_gate["repetition"] < max_rep
        )
        if esc_gate["ok"] or broke_loop or recovered_text:
            escalations[pa.page_idx]["replaced"] = True
            escalations[pa.page_idx]["recovery"] = (
                "gate_pass" if esc_gate["ok"] else
                "broke_loop" if broke_loop else "recovered_text")
            # G2: the escalation model's output is REPLACING the pass-1 model's. If the pass-1
            # work order was a different model — especially a native-runtime route falling back
            # to this GGUF escalation model — record it so the substitution is never silent.
            routed_model = wo.model if wo else ""
            routed_native = bool(wo) and getattr(wo, "runtime", "llama.cpp") == "native"
            if routed_model and routed_model != model:
                route_notes[pa.page_idx] = {
                    "routed_model": routed_model,
                    "final_model": model,
                    "native_route_failed": routed_native,
                }
            blocks_by_page[pa.page_idx] = escalated
        # Flag-guarded (flag HOPPER_TEXT_REPETITION_GUARD=1, default OFF): when the cheap read AND the
        # escalation both loop (measured on 8 production pages: dots.ocr looped, olmOCR-2-7B looped too or less — 6 kept
        # the loop, 2 kept a shorter loop), take ONE more read with the page-text vision champion
        # (cfg["repetition_guard_model"], default "GLM-OCR" — the force_scanned route that produced 0 loops on the same
        # pages) and accept it only if it is not meta-commentary and its repetition is below the gate ceiling.
        # Recorded under escalations[page]["repetition_guard"]. Rollback: unset the flag.
        if os.environ.get("HOPPER_TEXT_REPETITION_GUARD", "") == "1":
            cur_gate = gate_blocks(blocks_by_page.get(pa.page_idx, []), **gate_kwargs)
            if cur_gate["repetition"] >= max_rep:
                guard_model = str((cfg or {}).get("repetition_guard_model", "GLM-OCR"))
                rec = {"model": guard_model, "cheap_repetition": cur_gate["repetition"], "replaced": False}
                try:
                    gsrv = get_server(server_provider, guard_model) if guard_model != model else server
                    if gsrv is not None:
                        g_wo = WorkOrder(page_idx=pa.page_idx, route="default", model=guard_model,
                                         prompt_id=wo.prompt_id if wo else "p00_base",
                                         dpi=wo.dpi if wo else pa.dpi, engine="llama.cpp")
                        guarded = _clean_blocks(_extract.extract_vlm(g_wo, pa, server=gsrv) or [])
                        g_text = _body_text(guarded)
                        g_gate = gate_blocks(guarded, **gate_kwargs)
                        rec.update({"guard_repetition": g_gate["repetition"], "guard_body_chars": g_gate["body_chars"]})
                        if guarded and not _looks_like_meta(g_text) and g_gate["repetition"] < max_rep and g_gate["body_chars"] > 0:
                            blocks_by_page[pa.page_idx] = guarded
                            confidences[pa.page_idx] = max(confidences.get(pa.page_idx, 0.4), 0.6)
                            rec["replaced"] = True
                            route_notes[pa.page_idx] = {"routed_model": cheap_model, "final_model": guard_model,
                                                        "native_route_failed": False, "repetition_guard": True}
                except Exception as exc:  # never break the page loop on the guard
                    rec["error"] = f"{type(exc).__name__}: {exc}"
                escalations.setdefault(pa.page_idx, {})["repetition_guard"] = rec
        _final(pa.page_idx)

    # F1: persist the per-page confidence sidecar + low-confidence review queue.
    # G2: route_notes carries any native-route -> GGUF-fallback substitutions for the audit trail.
    # P14: escalations carries the full per-page escalation record (fired? which model? replaced?).
    _write_confidence(floor, doc_id, confidences, route_notes=route_notes,
                      escalations=escalations)
    return blocks_by_page


# --------------------------------------------------------------------------- #
# Smoke test — CPU-only, MOCK provider. Run with the venv python:
#   set PYTHONUTF8=1
#   python -m hopperline.pipelines.mode_c
# (run from the engine folder)
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from hopperline.pipelines._smoke import main as _main

    _main("C")
