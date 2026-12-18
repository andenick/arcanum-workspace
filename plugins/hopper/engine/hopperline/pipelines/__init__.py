r"""Hopper Line — selectable pipeline MODES (A / B / C).

This package factors the line's assess->extract core into three interchangeable MODES,
each a function with the SAME signature, so the orchestrator can pick one by config and
race all three in the Assembly-Line Battery:

    A  mode_a.run  — Smart Single-Pass : one routed model per page (today's behaviour).
    B  mode_b.run  — Region Router      : route each REGION to its per-type champion.
    C  mode_c.run  — Cheap-Default+Gate : cheap default everywhere; escalate only the
                                          gate-flagged pages (a RETRY, never a vote).

Every mode is:

    run(assessments: list[PageAssessment], *, server_provider: ServerProvider,
        floor: str, doc_id: str, src_pdf: str, cfg: Optional[dict] = None)
        -> dict[int, list[ContentBlock]]

and NEVER raises on one bad page.

================================================================================
THE SERVER PROVIDER — how GPU lifecycle is decoupled from pipeline logic
================================================================================
``ServerProvider = Callable[[str], Any]`` — given a model NAME it returns a STARTED,
``engine.server.ModelServer``-like object exposing::

    .infer(image, prompt, max_tokens=?, extra_samp=?) -> (text: str, secs: float)
    .model -> str

A pipeline never starts/stops/swaps a server; it only ASKS the provider for the model a
page/region needs. This keeps the pipelines GPU-agnostic and CPU-testable (a mock
provider returns a mock server). WHO loads, swaps, and stops the single resident GPU
server is the ORCHESTRATOR's job (below), so a 32 GB card never holds two big VLMs.

================================================================================
ORCHESTRATOR INTEGRATION — exact wiring for process_folder PASS A
================================================================================
``orchestrator.process_folder`` currently runs PASS A by starting ONE extractor server,
looping docs through ``extract_document`` (which calls ``extract.extract_page`` per
page), then PASS B (describe) and PASS C (assemble). To adopt selectable pipelines,
PASS A should instead build a **route-sorted, load-once + swap** ``server_provider`` and
delegate the per-page/region work to ``run_pipeline``. The hook is small and additive —
``orchestrator.py`` itself need not be rewritten; PASS A's inner loop is replaced as
follows (documented here so the change is unambiguous when it lands):

    from hopperline.pipelines import run_pipeline
    from engine.server import ModelServer

    # 1) Plan the model set. Across all docs, build each page's WorkOrder once and
    #    collect the distinct models needed, in a SWAP-MINIMISING order (route-sorted:
    #    all 'default'/dots.ocr pages first, then table/equation/cyrillic specialists,
    #    then — for MODE B — the describer). Born-digital pages need NO model.
    #
    #        from hopperline import dispatch
    #        wanted: list[str] = []  # ordered, de-duplicated model names
    #        for pa in all_assessments:
    #            wo = dispatch.make_work_order(pa, cfg=cfg)
    #            if wo.route != "embedded_text" and wo.model not in wanted:
    #                wanted.append(wo.model)
    #        # (MODE B/C also pull champion_models()/escalate_model() into `wanted`.)

    # 2) A load-once + swap provider: keep ONE ModelServer resident; swap only when a
    #    different model is asked for. Because step 1 sorts pages by model, each model is
    #    loaded once and serves all its pages before the next swap (minimal swaps; the
    #    GPU is never idle holding the wrong model). restart-every-N-pages for VRAM-leak
    #    bounding (engine.server already supports start()/stop()) layers on top.
    #
    #        class _SwapProvider:
    #            def __init__(self, logs_dir): self._cur=None; self._srv=None; self._logs=logs_dir
    #            def __call__(self, model):
    #                if model in (None, "", "pymupdf"):      # embedded route: no GPU model
    #                    return None
    #                if model != self._cur:
    #                    if self._srv is not None: self._srv.stop()
    #                    self._srv = ModelServer(model, self._logs / f"server_{model}.log").start()
    #                    self._cur = model
    #                return self._srv
    #            def close(self):
    #                if self._srv is not None: self._srv.stop()
    #
    #        provider = _SwapProvider(logs)

    # 3) Run the configured mode per doc, then persist blocks exactly as today.
    #
    #        try:
    #            for pdf, manifest, assessments in docs:
    #                blocks_by_page = run_pipeline(
    #                    cfg.pipeline_mode,             # "A" | "B" | "C" (config-driven)
    #                    assessments,
    #                    server_provider=provider,
    #                    floor=str(floor), doc_id=manifest.doc_id, src_pdf=src_pdf,
    #                    cfg={"doc_language": doc_lang, **mode_overrides},
    #                )
    #                _persist_blocks(floor, manifest.doc_id, blocks_by_page)
    #        finally:
    #            provider.close()

Notes for the integrator:
  * MODE A subsumes today's per-page ``extract.extract_page`` loop (born-digital ->
    ``extract_embedded``; else routed ``extract_vlm``), so adopting it is behaviour-
    preserving — it just routes through the provider.
  * MODE B handles figure description ITSELF (via ``describe.describe_page``), so when
    ``pipeline_mode == "B"`` the orchestrator's separate PASS B describe loop is
    redundant for region figures; keep PASS B only for modes A/C (or have the provider
    serve the describer champion to MODE B and skip PASS B).
  * ``cfg.pipeline_mode`` is the single new config field; add it to
    ``hopperline.config.PipelineConfig`` (default ``"A"``) when this lands.
  * The provider returning ``None`` for the embedded/`pymupdf` route is intentional:
    born-digital pages never touch the GPU.
"""
from __future__ import annotations

from typing import Optional

from hopperline.schema import ContentBlock, PageAssessment

from ._common import (
    ServerProvider,
    CHAMPION_MODELS,
    ESCALATE_MODEL,
    DESCRIBER_SENTINEL,
    champion_models,
    gate_blocks,
)
from . import mode_a, mode_b, mode_c

__all__ = [
    "get_pipeline",
    "run_pipeline",
    "ServerProvider",
    "CHAMPION_MODELS",
    "ESCALATE_MODEL",
    "DESCRIBER_SENTINEL",
    "champion_models",
    "gate_blocks",
]

# Mode id -> run function. Accepts upper/lower case at the boundary (see _normalize).
_PIPELINES = {
    "A": mode_a.run,
    "B": mode_b.run,
    "C": mode_c.run,
}


def _normalize(mode: str) -> str:
    """Normalize a mode string to ``"A" | "B" | "C"``; raise ``ValueError`` otherwise."""
    key = (mode or "").strip().upper()
    if key not in _PIPELINES:
        raise ValueError(
            f"unknown pipeline mode {mode!r}; expected one of {sorted(_PIPELINES)}"
        )
    return key


def get_pipeline(mode: str):
    """Return the ``run`` function for pipeline ``mode`` (``"A"`` | ``"B"`` | ``"C"``).

    Args:
        mode: the pipeline mode id (case-insensitive).

    Returns:
        The mode's ``run(assessments, *, server_provider, floor, doc_id, src_pdf, cfg)``
        callable.

    Raises:
        ValueError: if ``mode`` is not one of A/B/C.
    """
    return _PIPELINES[_normalize(mode)]


def run_pipeline(
    mode: str,
    assessments: list[PageAssessment],
    *,
    server_provider: ServerProvider,
    floor: str,
    doc_id: str,
    src_pdf: str,
    cfg: Optional[dict] = None,
    resume: Optional[dict] = None,
) -> dict[int, list[ContentBlock]]:
    """Dispatch to the selected pipeline mode and return its per-page blocks.

    Thin façade the orchestrator calls: ``run_pipeline(cfg.pipeline_mode, assessments,
    server_provider=provider, floor=..., doc_id=..., src_pdf=..., cfg=...)``.

    Args:
        mode: ``"A"`` | ``"B"`` | ``"C"`` (case-insensitive).
        assessments: one document's per-page assessor outputs.
        server_provider: model-name -> started server (see module docstring).
        floor: factory-floor root.
        doc_id: stable document id.
        src_pdf: source PDF path.
        cfg: optional per-mode config (champion overrides, gate thresholds, lang hint).

    Returns:
        ``{page_idx: [ContentBlock, ...]}`` in reading order.
    """
    run = get_pipeline(mode)
    kwargs = dict(
        server_provider=server_provider,
        floor=floor,
        doc_id=doc_id,
        src_pdf=src_pdf,
        cfg=cfg,
    )
    # Page-level resume is implemented in mode C (the frozen production pipeline);
    # forward it only there so modes A/B keep their exact current signatures.
    if resume is not None and _normalize(mode) == "C":
        kwargs["resume"] = resume
    return run(assessments, **kwargs)
