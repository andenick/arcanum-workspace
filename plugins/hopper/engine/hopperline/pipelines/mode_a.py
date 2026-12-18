"""Hopper Line — pipeline MODE A: Smart Single-Pass.

The lowest-complexity mode and the one that mirrors today's orchestrator PASS A: per
page, the dispatcher stamps a :class:`~hopperline.schema.WorkOrder`, then EXACTLY ONE
extraction happens for that page —

  * ``route == "embedded_text"`` (born-digital) -> :func:`hopperline.extract.extract_embedded`
    (no GPU, no model: the PDF text layer is read directly), else
  * any VLM route -> the page's routed model is fetched from the ``server_provider`` and
    :func:`hopperline.extract.extract_vlm` runs the page through it.

This is "smart" single-pass because the routing is PER PAGE (the dispatcher may send a
Cyrillic-table page to a different model/prompt than an English-prose page) — unlike the
old monolithic engine, which used one fixed extractor for every page. The orchestrator
implements the provider with route-sorted load-once + swap, so all pages sharing a model
run while that model is resident (minimal swaps); this function stays GPU-agnostic.

One model call per page. No region cropping, no escalation, no voting.
"""
from __future__ import annotations

from typing import Optional

from hopperline.schema import ContentBlock, PageAssessment
from hopperline import dispatch as _dispatch
from hopperline import extract as _extract

from ._common import ServerProvider, get_server

# routes that need no model (born-digital fast path) — keep in sync with extract.py
_EMBEDDED_ROUTE = "embedded_text"


def run(
    assessments: list[PageAssessment],
    *,
    server_provider: ServerProvider,
    floor: str,
    doc_id: str,
    src_pdf: str,
    cfg: Optional[dict] = None,
) -> dict[int, list[ContentBlock]]:
    """Run MODE A (Smart Single-Pass) over a document's pages.

    For each page: build a work order, then take the born-digital fast path or fetch the
    routed model from ``server_provider`` and run one VLM pass. Never raises on a single
    bad page — a failure yields a flagged placeholder block so the line keeps moving.

    Args:
        assessments: per-page assessor outputs (Station 2), one document's worth.
        server_provider: :data:`ServerProvider` — maps a model name to a started server.
        floor: factory-floor root (e.g. ``$HOPPER_HOME``); unused by MODE A directly but
            part of the uniform pipeline signature (MODE B/C write crops under it).
        doc_id: stable document id (signature parity; unused by MODE A directly).
        src_pdf: path to the source PDF (required for the embedded-text route).
        cfg: optional orchestrator config; passed through to the dispatcher (doc-level
            language hint, ``cyrillic_table_model`` opt-in, etc.).

    Returns:
        ``{page_idx: [ContentBlock, ...]}`` with blocks in reading order.
    """
    cfg = cfg or {}
    blocks_by_page: dict[int, list[ContentBlock]] = {}

    for pa in assessments:
        try:
            wo = _dispatch.make_work_order(pa, cfg=cfg)
            if wo.route == _EMBEDDED_ROUTE:
                blocks = _extract.extract_embedded(wo, pa, src_pdf)
            else:
                server = get_server(server_provider, wo.model)
                blocks = _extract.extract_vlm(wo, pa, server=server)
        except Exception as exc:  # one bad page must never abort the document
            blocks = [
                ContentBlock(
                    type="text",
                    page_idx=pa.page_idx,
                    bbox=[0.0, 0.0, 1000.0, 1000.0],
                    text=f"[PIPELINE_ERROR mode=A: {type(exc).__name__}: {exc}]",
                    model="",
                    score=0.0,
                )
            ]
        blocks_by_page[pa.page_idx] = blocks

    return blocks_by_page


# --------------------------------------------------------------------------- #
# Smoke test — CPU-only, MOCK provider. Run with the venv python:
#   set PYTHONUTF8=1
#   python -m hopperline.pipelines.mode_a
# (run from the engine folder)
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from hopperline.pipelines._smoke import main as _main

    _main("A")
