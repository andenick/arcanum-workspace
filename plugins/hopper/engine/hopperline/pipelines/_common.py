"""Hopper Line — pipeline shared primitives.

Everything the three selectable pipeline MODES (A/B/C) need in common lives here so
that ``mode_a``/``mode_b``/``mode_c`` stay thin and never re-implement engine logic:

* :data:`ServerProvider` — the GPU-lifecycle decoupling contract. A pipeline never
  starts or stops a model server; it merely *asks* a provider for the model it needs
  and gets back a started, ModelServer-like object. The orchestrator implements the
  provider with route-sorted load-once + swap (one GPU server resident at a time);
  CPU tests implement it with a mock. See :func:`get_server` for the duck type.

* :data:`CHAMPION_MODELS` — the per-content-type champion routing map used by
  MODE B (region router) and MODE C (gate-escalate). Module-level + overridable via
  ``cfg["champion_models"]`` exactly like :data:`hopperline.dispatch.ROUTING_TABLE`.

* :func:`gate_blocks` — the runtime quality gate for MODE C. Reuses
  ``engine.gate.repetition_rate`` and mirrors ``engine.gate.gate_chunk``'s
  empty/completeness checks, applied to a page's ``list[ContentBlock]`` rather than
  to an emitted-chunk dict (the pipelines work in blocks, not emitted artifacts).

* :func:`crop_region` — a generalization of ``describe.crop_regions`` (which only
  crops *figure-class* regions) to ANY region index, for MODE B's per-region routing.
  It reuses ``describe._clamp_box`` so the padding/clamping math is shared, not copied.

Design contract (do NOT widen casually): a pipeline MODE is a function

    run(assessments: list[PageAssessment], *, server_provider: ServerProvider,
        floor: str, doc_id: str, src_pdf: str, cfg: Optional[dict] = None)
        -> dict[int, list[ContentBlock]]

It returns ``{page_idx: [ContentBlock, ...]}`` (blocks already in reading order) and
NEVER raises on one bad page — a failing page yields a flagged placeholder block.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from hopperline.schema import ContentBlock, PageAssessment, Region

# Reuse the existing crop math from the describe station (do NOT re-implement).
from hopperline.describe import _clamp_box, _norm_bbox

# --------------------------------------------------------------------------- #
# ServerProvider — the GPU-lifecycle decoupling contract.
# --------------------------------------------------------------------------- #
# Given a model name, returns a STARTED ModelServer-like object exposing:
#   .infer(image, prompt, max_tokens=?, extra_samp=?) -> (text: str, secs: float)
#   .model -> str
# The pipeline asks for the model it needs; WHO loads/swaps/stops it is the
# orchestrator's concern (route-sorted load-once + swap, one GPU server at a time).
# This keeps the pipelines GPU-agnostic and CPU-testable with a mock provider.
ServerProvider = Callable[[str], Any]


# --------------------------------------------------------------------------- #
# Per-content-type champion routing map (MODE B + MODE C).
# --------------------------------------------------------------------------- #
# Module-level + documented so the model choices are tunable without touching the
# pipeline logic, exactly like dispatch.ROUTING_TABLE. Keys are routing CONTENT
# TYPES (not region classes); callers map a region class / page type to one of these.
# Champions from benchmark v3 (B4) + a routing review.
#   table       -> dots.ocr        (best TEDS table fidelity)
#   equation    -> Chandra-OCR-2   (dedicated math OCR; see note below)
#   prose_scan  -> dots.ocr        (reliable scanned-prose default)
#   cyrillic    -> dots.ocr        (B4 flip from Qianfan-OCR, 2026-05-23)
#   figure      -> __describer__   (sentinel: route to describe.describe_page, NOT an OCR model)
#
# Routing-flip review (B4 flips applied):
#   * cyrillic Qianfan-OCR -> dots.ocr — APPLIED. dots.ocr is the prompt-invariant default,
#     handles Cyrillic cleanly, and the throughput run showed it/olmOCR carry scanned-RU
#     pages; Qianfan was never gold-verified. (Whether olmOCR-2-7B should be the default for
#     scanned-Cyrillic is still gold-gated.)
#   * equation Chandra-OCR-2 -> Qwen3.6-VL-REAP — **NOT APPLIED (contraindicated)**. B4
#     proposed it (Qwen best on the n=1 equation gold page) BEFORE the Mode-C escalation test
#     proved Qwen-REAP leaks chain-of-thought / emits summaries instead of verbatim output in
#     this engine path. Routing equations to it would yield prose, not LaTeX. Kept the
#     dedicated math OCR Chandra-OCR-2 (no thinking leak). Revisit only with equation gold.
DESCRIBER_SENTINEL = "__describer__"

CHAMPION_MODELS: dict[str, str] = {
    "table": "dots.ocr",
    "equation": "Chandra-OCR-2",
    "prose_scan": "dots.ocr",
    "cyrillic": "dots.ocr",
    "figure": DESCRIBER_SENTINEL,
}

# MODE C escalation model — the reliable dedicated-OCR recovery model for a flagged page
# when no more specific per-content-type champion applies. Was Qwen3.6-VL-REAP (gold-CER
# #1) but Qwen is a general VLM that leaks chain-of-thought / produces English summaries
# instead of verbatim OCR even with thinking disabled (2026-05-23 Mode-C escalation bug).
# olmOCR-2-7B is a dedicated OCR model (RELIABLE 6/6, prompt-invariant), verified clean on
# the scanned RU 1882 test pages. Keep in sync with engine.config.ESCALATE_MODEL.
ESCALATE_MODEL = "olmOCR-2-7B"

# Region classes that are pictorial (route to the describer in MODE B).
_FIGURE_CLASSES = frozenset({"figure", "chart", "image", "diagram"})
# Region classes that are tabular / mathematical (route to a specialist OCR model).
_TABLE_CLASSES = frozenset({"table"})
_EQUATION_CLASSES = frozenset({"equation", "formula"})
# Region classes whose text is plain prose (born-digital -> embedded text; scan -> default).
_PROSE_CLASSES = frozenset(
    {"text", "title", "list", "caption", "header", "footer",
     "page_number", "footnote", "code"}
)


def champion_models(cfg: Optional[dict]) -> dict[str, str]:
    """Return the per-content-type champion map, overlaying any ``cfg`` override.

    ``cfg["champion_models"]`` (if present) is merged ON TOP of :data:`CHAMPION_MODELS`,
    so a caller can override just the table champion (say) without restating the rest.
    """
    merged = dict(CHAMPION_MODELS)
    if cfg:
        override = cfg.get("champion_models")
        if isinstance(override, dict):
            merged.update({str(k): str(v) for k, v in override.items()})
    return merged


def escalate_model(cfg: Optional[dict]) -> str:
    """Return the MODE C escalation model (``cfg['escalate_model']`` overrides default)."""
    if cfg:
        m = cfg.get("escalate_model")
        if m:
            return str(m)
    return ESCALATE_MODEL


def region_content_type(region: Region) -> str:
    """Map a layout :class:`Region`'s class to a champion-map content-type key.

    Returns one of ``"figure" | "table" | "equation" | "prose"`` ("prose" covers any
    plain-text region class). Unknown classes default to ``"prose"``.
    """
    cls = (region.cls or "").lower()
    if cls in _FIGURE_CLASSES:
        return "figure"
    if cls in _TABLE_CLASSES:
        return "table"
    if cls in _EQUATION_CLASSES:
        return "equation"
    return "prose"


# --------------------------------------------------------------------------- #
# Provider helper.
# --------------------------------------------------------------------------- #
def get_server(server_provider: ServerProvider, model: str) -> Any:
    """Ask the provider for ``model`` and return the started server (or ``None``).

    A provider may return ``None`` (e.g. a CPU/no-GPU run with no mock for that model),
    in which case the extractor falls back to its placeholder path rather than crashing.
    """
    if server_provider is None:
        return None
    try:
        return server_provider(model)
    except Exception:
        # A provider that cannot supply this model must not crash the line; the
        # extractor's None-server path emits a flagged placeholder instead.
        return None


# --------------------------------------------------------------------------- #
# MODE B helper — crop ANY region (generalizes describe.crop_regions).
# --------------------------------------------------------------------------- #
def crop_region(
    assessment: PageAssessment,
    region_idx: int,
    out_dir: str | Path,
    name: str,
    pad: int = 6,
) -> Optional[str]:
    """Crop one region (by index) from the page image and save it; return the path.

    Generalizes ``describe.crop_regions`` (which only crops figure-class regions) to
    ANY region, reusing ``describe._clamp_box`` for the padding/clamping math. Returns
    ``None`` (never raises) if the page has no image, the image cannot be opened, the
    region is degenerate, or PIL is unavailable — the caller then degrades gracefully.

    Args:
        assessment: assessor output for the page (provides ``image_path``/``regions``/size).
        region_idx: index into ``assessment.regions`` of the region to crop.
        out_dir: directory the crop is written to (created if missing).
        name: filename stem for the crop (``.png`` appended).
        pad: pixels of padding around the region before cropping.

    Returns:
        The saved crop's path as a string, or ``None`` on any failure.
    """
    if not assessment.image_path:
        return None
    img_path = Path(assessment.image_path)
    if not img_path.exists():
        return None
    regions = assessment.regions or []
    if region_idx < 0 or region_idx >= len(regions):
        return None

    try:
        from PIL import Image
    except Exception:
        return None
    try:
        image = Image.open(img_path)
        image.load()
    except Exception:
        return None

    width = assessment.width or image.width
    height = assessment.height or image.height
    box = _clamp_box(regions[region_idx].bbox, width, height, pad)
    if box is None:
        return None

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    crop_path = out / f"{name}.png"
    try:
        image.crop(box).save(crop_path)
    except Exception:
        return None
    return str(crop_path)


def norm_bbox(bbox: list[float], width: int, height: int) -> list[float]:
    """Normalize an image-pixel bbox to the 0-1000 MinerU range (reuses describe._norm_bbox)."""
    return _norm_bbox(bbox, width, height)


# --------------------------------------------------------------------------- #
# MODE C runtime gate — block-level adaptation of engine.gate.
# --------------------------------------------------------------------------- #
def _block_has_content(b: ContentBlock) -> bool:
    """True if a block actually carries extracted content (not just a typed shell).

    2026-05-23 gate fix: dots.ocr classifies a dense list/TOC page as a *table* and
    returns an EMPTY table block (no cells/html/text). The old gate counted the mere
    presence of a table/equation/figure block as content, so such a page passed the
    gate and was NEVER escalated — whole dense pages were silently lost (REVIEW p5).
    A structural block now counts ONLY when it holds real content.
    """
    t = b.type
    if t == "table":
        cells = b.cells or []
        if any(str(c).strip() for row in cells for c in (row or [])):
            return True
        return bool((b.html or "").strip()) or bool((b.text or "").strip())
    if t == "equation":
        return bool((b.latex or "").strip()) or bool((b.text or "").strip())
    if t in ("figure", "chart", "image"):
        # a figure counts as content only if it was actually described or cropped
        return bool((b.description or "").strip()) or bool(b.image_path)
    return bool((b.text or "").strip())


def gate_blocks(
    blocks: list[ContentBlock],
    *,
    min_body_chars: int = 20,
    max_repetition: float = 0.5,
    pending_marker: str = "[PENDING_VLM_EXTRACTION]",
) -> dict:
    """Quality gate for one page's blocks — the MODE C escalation trigger.

    Reuses ``engine.gate.repetition_rate`` (the loop detector) and mirrors
    ``engine.gate.gate_chunk``'s empty / completeness logic, adapted to operate on a
    page's ``list[ContentBlock]`` (pipelines carry blocks, not emitted-chunk dicts).

    A page FAILS the gate (``ok=False``) when ANY of:
      * **EMPTY** — no usable body text AND no CONTENT-BEARING table/equation/figure
        block (an empty table/equation shell does NOT count — see :func:`_block_has_content`);
      * **PENDING** — the page still carries an extractor placeholder
        (``[PENDING_VLM_EXTRACTION]``) or a ``[VLM_ERROR: ...]`` marker;
      * **REPETITION** — concatenated body text repeats n-grams above ``max_repetition``
        (a degenerate model loop).

    Returns:
        ``{"ok": bool, "issues": [str, ...], "repetition": float, "body_chars": int,
           "has_tables": bool, "has_equations": bool, "has_figures": bool}`` — the
        ``has_*`` flags reflect CONTENT-BEARING blocks only.
    """
    from engine.gate import repetition_rate  # reuse the engine loop detector

    issues: list[str] = []
    body_parts: list[str] = []
    has_tables = has_equations = has_figures = False
    has_pending = False

    for b in blocks:
        btype = b.type
        has_content = _block_has_content(b)
        if btype == "table":
            has_tables = has_tables or has_content
        elif btype == "equation":
            has_equations = has_equations or has_content
        elif btype in ("figure", "chart", "image"):
            has_figures = has_figures or has_content
        else:
            txt = (b.text or "").strip()
            if txt:
                body_parts.append(txt)
            # placeholder / error markers come back as text blocks
            if txt.startswith(pending_marker) or txt.startswith("[VLM_ERROR:"):
                has_pending = True

    body = "\n".join(body_parts)
    body_chars = len(body)
    rep = repetition_rate(body)

    if has_pending:
        issues.append("PENDING_OR_ERROR")
    # EMPTY mirrors gate_chunk: no body AND no CONTENT-BEARING table/eq/fig.
    if body_chars < min_body_chars and not (has_tables or has_equations or has_figures):
        issues.append("EMPTY")
    if rep >= max_repetition:
        issues.append(f"REPETITION:{rep}")

    return {
        "ok": not issues,
        "issues": issues,
        "repetition": rep,
        "body_chars": body_chars,
        "has_tables": has_tables,
        "has_equations": has_equations,
        "has_figures": has_figures,
    }
