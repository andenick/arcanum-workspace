"""Hopper Line — Station 4: EXTRACT.

Turns a dispatcher `WorkOrder` + assessor `PageAssessment` into the authoritative
per-page `list[ContentBlock]` (MinerU `content_list` shape). Two extraction paths,
selected by `WorkOrder.route`:

  * ``embedded_text`` — DIGITAL pages. NO GPU, NO model. Pulls real structured text
    straight out of the PDF text layer using the layout regions as clip rectangles.
    This is the "big win": born-digital pages never touch the VLM, so they're free.

  * everything else (``default``/``scan``/``table``/``equation``/``cyrillic``/...) —
    VLM routes. STUBBED in this phase (P3): returns a single ``[PENDING_VLM_EXTRACTION]``
    placeholder block. The real model wiring (load-once ``engine.server.ModelServer`` ->
    HTML -> ``engine.decompose`` -> blocks) is documented in `extract_vlm` for P5.

Coordinate convention (see schema.py): layout `Region.bbox` is [x0,y0,x1,y1] in PIXELS
of the rendered page image at `assessment.dpi`. To CLIP the PDF text layer we convert
those pixels back to PDF points (1pt = 1/72 in); to EMIT a `ContentBlock.bbox` we
normalize the pixels to the 0-1000 MinerU range using the page image width/height.
"""
from __future__ import annotations

import os
import re
from typing import Optional

from hopperline.schema import WorkOrder, PageAssessment, ContentBlock, Region

# Sentinel emitted by the VLM stub until P5 wires the real model server.
PENDING_VLM = "[PENDING_VLM_EXTRACTION]"

# routes handled WITHOUT a model (the born-digital fast path)
EMBEDDED_ROUTE = "embedded_text"

# G2 — native (transformers) runtime support. A work order whose ``runtime == "native"``
# (set ONLY by the dispatch complex-table route, default-OFF) is hosted on
# ``engine.native_server.NativeModelServer`` instead of the GGUF ``engine.server.ModelServer``.
# Default (everything) is ``runtime == "llama.cpp"`` -> the existing GGUF path, byte-identical.
NATIVE_RUNTIME = "native"

# Lazily-built, per-model cache of started NativeModelServers, so that a STANDALONE caller
# (a smoke test, or a provider that hands extract a GGUF server for a native work order) does
# not reload native weights every page. In PRODUCTION the orchestrator's ServerProvider should
# supply a started NativeModelServer for native models (see `_native_server_for`'s adoption
# note); this cache is the fallback that keeps extract self-sufficient. Keyed by model name.
_NATIVE_SERVERS: dict = {}


def _native_server_for(model: str, server):
    """Return a started ``NativeModelServer`` for ``model`` (G2 native runtime).

    Resolution order (adoption-friendly):
      1. If the caller already passed a native-runtime ``server`` for this model (duck-typed:
         exposes ``.infer`` and ``.model == model``), use it as-is — this is the PRODUCTION
         path once the orchestrator's ServerProvider is taught to build a ``NativeModelServer``
         for native models. extract does NOT start/stop a provider-owned server.
      2. Otherwise lazily construct + start one and cache it by model name (standalone path).

    Import of ``engine.native_server`` is LOCAL so a CPU/GGUF-only run never imports it.

    Args:
        model: native runner name (a key of ``native_client._RUNNERS``, e.g. "Nemotron-Parse").
        server: whatever the caller passed in ``extract_vlm`` (may already be the right native
            server, may be a GGUF ModelServer for a different runtime, or None).

    Returns:
        A started ``NativeModelServer`` for ``model``.

    Raises:
        Propagates ``NativeModelServer.start()`` failures (e.g. the cross-runtime preflight
        refusing to load native weights while a GGUF llama-server is resident). extract_vlm's
        caller wraps the infer in try/except, so a start failure surfaces as a flagged
        ``[VLM_ERROR: ...]`` block rather than crashing the line.
    """
    # 1) provider already supplied the right native server (production path).
    if server is not None and getattr(server, "model", None) == model and hasattr(server, "infer"):
        # Only adopt it if it is NOT the GGUF ModelServer (which would be the wrong runtime).
        if type(server).__name__ == "NativeModelServer":
            return server

    # 2) standalone fallback: lazily build + start, cached per model.
    cached = _NATIVE_SERVERS.get(model)
    if cached is not None:
        return cached

    from pathlib import Path as _Path
    from engine.native_server import NativeModelServer  # local import: never on the GGUF path

    log_dir = _Path(os.environ.get("HOPPER_NATIVE_LOG_DIR", _Path.cwd()))
    srv = NativeModelServer(model, log_dir / f"native_{model}.log").start()
    _NATIVE_SERVERS[model] = srv
    return srv

# --------------------------------------------------------------------------- #
# MinerU coarse-to-fine crop — ADDITIVE, DEFAULT-OFF opt-in path.             #
# --------------------------------------------------------------------------- #
# Toggle: set ``HOPPER_MINERU_CROP=1`` to enable the coarse-detect-downsample /
# native-res crop helpers below. The DEFAULT call path (`extract_page` ->
# `extract_embedded` / `extract_vlm`) does NOT call these and is byte-unchanged.
# These are exposed so the future per-region VLM path (Option B) can opt in to
# fewer visual tokens per recognition crop without touching today's behaviour.
_ENV_MINERU_CROP = "HOPPER_MINERU_CROP"


def mineru_crop_enabled() -> bool:
    """True iff the MinerU coarse-to-fine crop opt-in is enabled via env.

    Reads ``HOPPER_MINERU_CROP``; any of ``1/true/yes/on`` (case-insensitive)
    enables it. Default (unset / anything else) is OFF -> frozen behaviour.
    """
    return os.environ.get(_ENV_MINERU_CROP, "").strip().lower() in {"1", "true", "yes", "on"}


def coarse_detect_image(image, longest_edge: Optional[int] = None):
    """Downsample a native page image for the coarse layout-detect pass (opt-in).

    Thin wrapper over :func:`hopperline.borrows.mineru_crop.coarse_downsample`.
    Returns ``(small_image, scale)`` where ``native = detect * scale``. A no-op
    (returns the original image, scale 1.0) when the page is already at/below the
    detect target. Import is local so `extract` stays importable without PIL.
    """
    from hopperline.borrows.mineru_crop import coarse_downsample, DETECT_LONGEST_EDGE

    return coarse_downsample(image, longest_edge or DETECT_LONGEST_EDGE)


def native_crop_for_region(image, bbox: list[float], region_index: int = -1):
    """Crop one region from the NATIVE page image with the visual-token clamp (opt-in).

    Thin wrapper over :func:`hopperline.borrows.mineru_crop.crop_region`. The crop
    is taken from the native-resolution image (never the downsample) and downscaled
    only if it exceeds the Qwen-VL patch-area budget, preserving aspect ratio.
    Returns ``(crop_image, CropSpec)``. Import is local (keeps `extract` importable
    without PIL/numpy on the default path).
    """
    from hopperline.borrows.mineru_crop import crop_region

    return crop_region(image, bbox, region_index=region_index)


# --------------------------------------------------------------------------- #
# olmOCR retry-queue — ADDITIVE, DEFAULT-OFF opt-in wrapper + QA helper.      #
# --------------------------------------------------------------------------- #
# Toggle: set ``HOPPER_RETRY_QUEUE=1`` to wrap a recognizer call in the olmOCR
# temperature-escalation retry ladder. The DEFAULT call path does NOT use this
# (it remains the single `server.infer(...)` call in `extract_vlm`), so frozen
# behaviour is unchanged. `detect_repetition` is ALWAYS importable as a standalone
# QA gate regardless of the toggle (it never changes the call path by itself).
_ENV_RETRY_QUEUE = "HOPPER_RETRY_QUEUE"


def retry_queue_enabled() -> bool:
    """True iff the olmOCR retry-queue opt-in is enabled via env.

    Reads ``HOPPER_RETRY_QUEUE``; ``1/true/yes/on`` (case-insensitive) enables it.
    Default (unset / anything else) is OFF -> single-shot recognizer call.
    """
    return os.environ.get(_ENV_RETRY_QUEUE, "").strip().lower() in {"1", "true", "yes", "on"}


def detect_repetition(text: str, **kw):
    """Standalone QA gate: flag degenerate repetition / runaway length in OCR text.

    Re-exported from :func:`hopperline.borrows.retry_queue.detect_repetition` so QA
    code can import it from `extract` without reaching into the borrows package.
    Returns the borrow's result dict (``is_repetitive``, ``repeat_ratio``, ...).
    This is inert by itself — calling it does not alter the extraction call path.
    """
    from hopperline.borrows.retry_queue import detect_repetition as _dr

    return _dr(text, **kw)


def recognize_with_retry(call_fn, **kw):
    """Wrap a recognizer call in the olmOCR retry ladder (OPT-IN).

    ``call_fn`` must accept ``(temperature, attempt)`` and return a result dict
    (e.g. ``{"finish_reason", "text", "token_overflow", "schema_ok"}``); the loop
    retries with escalating temperature while the default predicate flags the
    result. Returns a :class:`hopperline.borrows.retry_queue.RetryOutcome`.

    Callers should only invoke this when :func:`retry_queue_enabled` is True; it is
    NOT called by the default `extract_vlm` path, so it cannot change frozen
    behaviour. Import is local so `extract` stays dependency-light by default.
    """
    from hopperline.borrows.retry_queue import retry_loop

    return retry_loop(call_fn, **kw)


# --------------------------------------------------------------------------- #
# coordinate helpers
# --------------------------------------------------------------------------- #
def _px_to_pt_rect(bbox: list[float], dpi: int):
    """Convert an image-pixel bbox (at `dpi`) to a PDF-point `fitz.Rect` for clipping.

    The page image was rendered at `dpi`, so image-pixels -> PDF-points scales by
    72/dpi (PDF user space is 72 points per inch).
    """
    import fitz  # local import: keep module importable on machines without PyMuPDF

    factor = 72.0 / float(dpi)
    x0, y0, x1, y1 = bbox
    return fitz.Rect(x0 * factor, y0 * factor, x1 * factor, y1 * factor)


def _iou(a: list[float], b: list[float]) -> float:
    """IoU of two pixel bboxes (F3 region-dedup: overlapping layout regions clip the SAME
    text twice via get_text(clip=...), the source of the born-digital 1.59x bloat)."""
    ax0, ay0, ax1, ay1 = a; bx0, by0, bx1, by1 = b
    ix0, iy0, ix1, iy1 = max(ax0, bx0), max(ay0, by0), min(ax1, bx1), min(ay1, by1)
    iw, ih = max(0.0, ix1 - ix0), max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    ua = max(0.0, ax1 - ax0) * max(0.0, ay1 - ay0)
    ub = max(0.0, bx1 - bx0) * max(0.0, by1 - by0)
    return inter / (ua + ub - inter + 1e-9)


def _norm_bbox(bbox: list[float], width: int, height: int) -> list[float]:
    """Normalize an image-pixel bbox to the 0-1000 MinerU range using page image size."""
    if not width or not height:
        return [0.0, 0.0, 1000.0, 1000.0]
    x0, y0, x1, y1 = bbox
    return [
        round(x0 * 1000.0 / width, 2),
        round(y0 * 1000.0 / height, 2),
        round(x1 * 1000.0 / width, 2),
        round(y1 * 1000.0 / height, 2),
    ]


def _top_lang(assessment: PageAssessment) -> Optional[str]:
    """Return the highest-ranked language code for the page, or None if undetected."""
    langs = assessment.languages or []
    if not langs:
        return None
    first = langs[0]
    if isinstance(first, dict):
        return first.get("lang")
    return str(first) if first else None


# --------------------------------------------------------------------------- #
# Station 4 entry point
# --------------------------------------------------------------------------- #
def extract_page(
    work_order: WorkOrder,
    assessment: PageAssessment,
    pdf_path: Optional[str] = None,
    server=None,
) -> list[ContentBlock]:
    """Extract one page into a reading-ordered `list[ContentBlock]`.

    Dispatches on `work_order.route`:
      * ``"embedded_text"`` -> `extract_embedded` (PDF text layer, no GPU).
      * any other route     -> `extract_vlm` (VLM; stubbed until P5).

    Args:
        work_order: dispatcher decision for this page (route, model, prompt, dpi).
        assessment: assessor output for this page (regions, reading order, langs).
        pdf_path:   path to the source PDF (required for the embedded-text route).
        server:     an already-started `engine.server.ModelServer` (P5; ignored for now).

    Returns:
        Blocks in reading order. Never raises on empty/garbled input — emits an empty
        list (or a placeholder) rather than crashing the line.
    """
    if work_order.route == EMBEDDED_ROUTE:
        return extract_embedded(work_order, assessment, pdf_path)
    return extract_vlm(work_order, assessment, server)


# --------------------------------------------------------------------------- #
# Route A — embedded text (digital pages, CPU-only)
# --------------------------------------------------------------------------- #
def extract_embedded(
    work_order: WorkOrder,
    assessment: PageAssessment,
    pdf_path: Optional[str],
) -> list[ContentBlock]:
    """Build structured blocks from the PDF text layer using the layout regions.

    For every region index in `assessment.reading_order` we clip the page text to the
    region's bbox (px -> pt) and emit one `ContentBlock` carrying that region's class,
    the clipped text, the 0-1000 normalized bbox, and the page's top language.

    Fallbacks (graceful, never raises):
      * no `pdf_path` / PyMuPDF unavailable / open fails -> if `embedded_text` is present,
        emit one full-page text block; otherwise emit nothing.
      * regions present but a region clips to empty text -> the region is skipped
        (no empty blocks pollute the content list).
      * NO regions but `embedded_text` present -> one full-page text block.
    """
    if not pdf_path:
        return _full_page_fallback(assessment)

    try:
        import fitz
    except Exception:
        # PyMuPDF missing: cannot clip; fall back to the assessor's full-page text.
        return _full_page_fallback(assessment)

    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return _full_page_fallback(assessment)

    blocks: list[ContentBlock] = []
    lang = _top_lang(assessment)
    try:
        if assessment.page_idx < 0 or assessment.page_idx >= doc.page_count:
            return _full_page_fallback(assessment)
        page = doc[assessment.page_idx]

        regions = assessment.regions or []
        order = assessment.reading_order or list(range(len(regions)))

        if not regions:
            # No layout regions: emit a single full-page block from the text layer.
            text = (page.get_text("text") or "").strip() or (assessment.embedded_text or "").strip()
            if text:
                blocks.append(
                    ContentBlock(
                        type="text",
                        page_idx=assessment.page_idx,
                        bbox=[0.0, 0.0, 1000.0, 1000.0],
                        text=text,
                        model="pymupdf-embedded",
                        lang=lang,
                    )
                )
            return blocks

        # F3 dedup: overlapping layout regions clip the same text twice (1.59x bloat).
        kept_bboxes: list[list[float]] = []
        emitted_norm: list[str] = []
        for idx in order:
            if idx < 0 or idx >= len(regions):
                continue  # defensive: stale/out-of-range reading-order index
            region = regions[idx]
            # skip a region near-identical (IoU>0.6) to one already emitted -> same text.
            if any(_iou(region.bbox, kb) > 0.6 for kb in kept_bboxes):
                continue
            block = _block_from_region(page, region, assessment, lang)
            if block is None:
                continue
            nt = " ".join((block.text or "").lower().split())
            # skip a block whose entire text is already contained in an emitted block.
            if nt and any(nt in et for et in emitted_norm):
                continue
            kept_bboxes.append(region.bbox)
            emitted_norm.append(nt)
            blocks.append(block)
        return blocks
    finally:
        doc.close()


def _block_from_region(
    page,
    region: Region,
    assessment: PageAssessment,
    lang: Optional[str],
) -> Optional[ContentBlock]:
    """Clip the PDF text layer to one region and build a typed `ContentBlock`.

    Returns None when the region clips to empty text (so we don't emit blank blocks).
    Equation regions carry the raw clipped text in `text` and `latex=None` (LaTeX
    reconstruction is a later structure pass). Table regions also carry the raw clipped
    text in `text` (cell parsing is a later structure pass — see TODO below).
    """
    clip = _px_to_pt_rect(region.bbox, assessment.dpi)
    text = (page.get_text("text", clip=clip) or "").strip()
    if not text:
        return None

    bbox = _norm_bbox(region.bbox, assessment.width, assessment.height)
    cls = region.cls if region.cls in _KNOWN_TYPES else "text"

    block = ContentBlock(
        type=cls,
        page_idx=assessment.page_idx,
        bbox=bbox,
        text=text,
        model="pymupdf-embedded",
        lang=lang,
        score=region.conf,
    )

    # Heading levels: titles render as h1 in markdown assembly; headers as h2.
    if cls == "title":
        block.text_level = 1
    elif cls == "header":
        block.text_level = 2

    if cls == "equation":
        # Raw text from the layer carries the equation glyphs; structured LaTeX is a
        # later pass (the VLM/equation route owns proper LaTeX reconstruction).
        block.latex = None
    elif cls == "table":
        # TODO(structure-pass): parse the clipped text into cells/html. For digital
        # tables we can recover ruling/cell geometry from page.find_tables() or
        # page.get_text("dict") spans; for now the raw clipped text rides in `text`
        # so no content is lost. (assemble.py emits the CSV/HTML artifacts.)
        pass

    return block


def _full_page_fallback(assessment: PageAssessment) -> list[ContentBlock]:
    """Emit a single full-page text block from `assessment.embedded_text`, if any."""
    text = (assessment.embedded_text or "").strip()
    if not text:
        return []
    return [
        ContentBlock(
            type="text",
            page_idx=assessment.page_idx,
            bbox=[0.0, 0.0, 1000.0, 1000.0],
            text=text,
            model="pymupdf-embedded",
            lang=_top_lang(assessment),
        )
    ]


# Known content types (lowercased copy of schema.CONTENT_TYPES) for region-class guarding.
_KNOWN_TYPES = frozenset(
    (
        "text", "title", "list", "table", "figure", "chart", "equation",
        "caption", "header", "footer", "page_number", "footnote", "code", "image",
    )
)


# --------------------------------------------------------------------------- #
# Route B — VLM (scan/table/equation/cyrillic/...) — STUB until P5
# --------------------------------------------------------------------------- #
def _header_crop_text_ok(text: str, looks_like_meta) -> bool:
    """Acceptance test for a header-crop read: reject VLM meta-commentary / prompt echo, JSON-shaped
    output (chart descriptions, pixel dumps), and strings that are not mostly letters and digits."""
    t = (text or "").strip()
    if not t or looks_like_meta(t):
        return False
    head = t.lstrip()[:2]
    if head[:1] in "[{":
        return False
    low = t.lower()
    if ("purpose of this image" in low or "provide a one-word" in low or "too blurry" in low
            or "cannot be described" in low or "based on the content of the image" in low):
        return False
    alnum = sum(ch.isalnum() for ch in t)
    return alnum >= 0.6 * max(1, sum(not ch.isspace() for ch in t))


_MD_SEP_RE = re.compile(r"^\|[\s:|-]+\|$")
_MD_SPLIT_RE = re.compile(r"(?<!\\)\|")

def _lift_markdown_tables(body: str) -> tuple[str, list[list[list[str]]]]:
    """Flag-guarded (flag HOPPER_MD_TABLE_LIFT): lift markdown pipe tables out of a page body.

    A run of consecutive lines that start and end with ``|`` is a table when (a) a separator row (cells made of
    ``-``/``:``/spaces only) appears within its first three lines and, separators removed, it has >= 2 rows and >= 2
    columns, or (b) it has no separator but >= 3 rows of one uniform width >= 2 (a continuation block after a caption
    line). Separator rows are dropped, ``\\|`` is unescaped, rows are padded to the widest row. Returns (body without
    the lifted runs, grids). Pure Python; never raises on odd input (a malformed run is left in the body).
    """
    lines = (body or "").splitlines()
    grids: list[list[list[str]]] = []
    keep: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if s.startswith("|") and s.endswith("|"):
            j = i
            while j < n:
                t = lines[j].strip()
                if t.startswith("|") and t.endswith("|"):
                    j += 1
                    continue
                # blank lines inside a table are tolerated when a pipe line follows them
                k = j
                while k < n and not lines[k].strip():
                    k += 1
                if k > j and k < n and lines[k].strip().startswith("|") and lines[k].strip().endswith("|"):
                    j = k
                    continue
                break
            run = [ln.strip() for ln in lines[i:j] if ln.strip()]
            sep_at = next((k for k, ln in enumerate(run[:3]) if _MD_SEP_RE.match(ln)), None)
            rows: list[list[str]] = []
            for k, ln in enumerate(run):
                if _MD_SEP_RE.match(ln):
                    continue
                cells = [c.strip().replace("\\|", "|") for c in _MD_SPLIT_RE.split(ln[1:-1])]
                rows.append(cells)
            width = max((len(r) for r in rows), default=0)
            uniform = bool(rows) and len({len(r) for r in rows}) == 1
            ok = (sep_at is not None and len(rows) >= 2 and width >= 2) or (sep_at is None and uniform and len(rows) >= 3 and width >= 2)
            if ok:
                grid = [r + [""] * (width - len(r)) for r in rows]
                # drop trailing columns that are empty in every row (the models often close rows with "| |")
                while width > 2 and all(not r[-1] for r in grid):
                    grid = [r[:-1] for r in grid]
                    width -= 1
                grids.append(grid)
            else:
                keep.extend(lines[i:j])
            i = j
            continue
        keep.append(lines[i])
        i += 1
    return "\n".join(keep), grids


def extract_vlm(
    work_order: WorkOrder,
    assessment: PageAssessment,
    server=None,
) -> list[ContentBlock]:
    """Extract a page via a routed local VLM.

    STATUS: P3 STUB. Returns a single `[PENDING_VLM_EXTRACTION]` placeholder block so the
    rest of the line (assemble/state) can flow end-to-end before the model is wired. The
    real implementation lands in P5 and will look exactly like the sketch below.

    ----------------------------------------------------------------------------------
    P5 INTEGRATION HOOK — how this WILL call the model server (do NOT enable yet):

        from engine.server import ModelServer   # load-once llama-server wrapper
        from engine import config, decompose

        # 1) The server is started ONCE by the batch orchestrator and passed in here
        #    (start/stop lives upstream so we restart every ~N pages to bound VRAM leak).
        #    `server` is an already-`.start()`-ed ModelServer for `work_order.model`.
        if server is None:
            server = ModelServer(work_order.model, log_path=...).start()

        # 2) Resolve the prompt the dispatcher chose (engine roster / routing tables).
        prompt = config.prompt_text(work_order.prompt_id)   # e.g. "p00_base", "p05_lang_preserve"

        # 3) Run inference on the rendered page image (assessor saved it at work_order.dpi).
        image_path = assessment.image_path                  # PNG/JPEG rendered by intake/assess
        html, secs = server.infer(image_path, prompt)       # -> model HTML + wall-clock

        # 4) Decompose the HTML into the 4 HDARP content types.
        parts = decompose.decompose(html)
        #   parts = {"body": str, "tables": [[cells...]...], "equations": [tex...],
        #            "figures": [alt/desc...]}

        # 5) Map the decomposed parts to ContentBlocks. Whole-page route has no per-region
        #    bbox, so bodies/tables/etc. get the full-page [0,0,1000,1000] until a region
        #    pass (Option B) supplies tighter boxes. Tables carry `cells`/`html`; equations
        #    carry `latex`; figures get `describe_figures` -> Station 5 (describe.py).
        blocks: list[ContentBlock] = []
        if parts["body"]:
            blocks.append(ContentBlock(type="text", page_idx=assessment.page_idx,
                                       bbox=[0,0,1000,1000], text=parts["body"],
                                       model=work_order.model, lang=_top_lang(assessment)))
        for rows in parts["tables"]:
            blocks.append(ContentBlock(type="table", page_idx=assessment.page_idx,
                                       bbox=[0,0,1000,1000], cells=rows,
                                       html=decompose.table_to_csv(rows),  # or HTML serializer
                                       model=work_order.model))
        for tex in parts["equations"]:
            blocks.append(ContentBlock(type="equation", page_idx=assessment.page_idx,
                                       bbox=[0,0,1000,1000], latex=tex, model=work_order.model))
        for desc in parts["figures"]:
            blocks.append(ContentBlock(type="figure", page_idx=assessment.page_idx,
                                       bbox=[0,0,1000,1000], description=desc,
                                       model=work_order.model))
        return blocks
    ----------------------------------------------------------------------------------

    Args:
        work_order: routing decision (model id, prompt id, dpi, engine).
        assessment: assessor output (image_path is the model input for whole-page routes).
        server:     P5 ModelServer integration point. When None (current default) we stub.

    Returns:
        One placeholder block (P3). In P5 this returns real decomposed blocks.
    """
    full = [0.0, 0.0, 1000.0, 1000.0]
    lang = _top_lang(assessment)
    pidx = assessment.page_idx
    model = work_order.model
    is_native = work_order.runtime == NATIVE_RUNTIME

    # No page image -> placeholder so the line still flows end-to-end. For the GGUF
    # (llama.cpp) runtime a missing `server` ALSO means CPU/no-GPU mode -> placeholder.
    # The native runtime self-hosts its server (see `_native_server_for`), so a None
    # `server` is NOT a short-circuit there — only a missing page image is.
    if not assessment.image_path or (not is_native and server is None):
        return [ContentBlock(type="text", page_idx=pidx, bbox=full,
                             text=PENDING_VLM, model=model, score=0.0, lang=lang)]

    # P5: real extraction via the load-once engine.server.ModelServer (GGUF) or, for a G2
    # native-runtime work order, engine.native_server.NativeModelServer (same infer shape).
    from pathlib import Path as _Path
    from engine import config as _ecfg, decompose as _edecompose

    page_type = None
    if work_order.route in ("cyrillic", "cyrillic_table"):
        page_type = "cyrillic"
    elif work_order.route == "table":
        page_type = "table"
    prompt = _ecfg.pick_prompt(model, page_type, None)  # dedicated OCR -> fixed p00_base
    # Flag-guarded (flag HOPPER_GGUF_PROMPT_OVERRIDE=<prompt_id>, default unset): an earlier run measured GLM-OCR as NOT
    # prompt-invariant on scanned English statistical pages (p01_html_strict: 7/9 failing pages gained an HTML table p00 lacked);
    # with the flag set, the GGUF route reads with that prompt file instead of the dispatcher's pick. Native orders untouched.
    _povr = os.environ.get("HOPPER_GGUF_PROMPT_OVERRIDE", "").strip()
    if _povr and not is_native:
        try:
            prompt = _ecfg.prompt_text(_povr)
        except Exception:  # noqa: BLE001 — an unknown prompt id falls back to the route's prompt
            pass

    # G2 native-prompt fix (ADDITIVE; GGUF path untouched): a native-runtime model is NOT a
    # llama.cpp OCR model — it requires its OWN canonical task prompt, not the route's generic
    # `p00`-family prompt. e.g. Nemotron-Parse needs the 4-token
    # `</s><s><predict_bbox><predict_classes><output_markdown><predict_no_text_in_pic>`, and
    # Granite-Vision needs the `<chart2csv>` task tag. Sending `p00` instead makes the native
    # model return nothing -> the page fails the gate -> mode-C silently escalates to GGUF
    # dots.ocr (the diagnosed Nemotron-blank bug). The validated race-lab runners
    # (`native_client._run_nemotron` / `_run_granite` / `_run_unimumer` / `_run_dotsmocr` /
    # `_run_infinity` / `_run_chartmoe`) ALL default to their model's own prompt when called
    # with an EMPTY prompt (`prompt or <MODEL>_PROMPT`), and the native_worker forwards an empty
    # prompt through unchanged. So the cleanest correct + additive fix is: for native work
    # orders, send an EMPTY prompt and let each runner pick its canonical default. The GGUF
    # (`runtime == "llama.cpp"`) branch keeps `prompt = pick_prompt(...)` byte-for-byte.
    if is_native:
        prompt = ""

    # G2: native runtime -> obtain a NativeModelServer (the GGUF `server`, if any, is the
    # wrong runtime for a native model). `infer(image, prompt) -> (text, secs)` is identical.
    if is_native:
        try:
            server = _native_server_for(model, server)
        except Exception as exc:  # native start (e.g. cross-runtime preflight) failed -> flag
            return [ContentBlock(type="text", page_idx=pidx, bbox=full,
                                 text=f"[VLM_ERROR: native start {type(exc).__name__}: {exc}]",
                                 model=model, score=0.0, lang=lang)]

    # region-aware OUTPUT-token cap. The dispatcher set
    # work_order.max_tokens (table/structural -> >=24576, clean text -> 4096) so a large table is
    # no longer silently truncated at the server's hidden 4096 default. When max_tokens is None
    # (legacy / cfg keys absent) we call infer(image, prompt) with NO override -> byte-identical
    # to the prior behaviour (the server's own 4096 default applies). ROLLBACK: dispatch leaves
    # max_tokens=None when cfg["max_tokens_table"] is unset.
    _max_tokens = getattr(work_order, "max_tokens", None)
    try:
        if _max_tokens:
            html, _secs = server.infer(_Path(assessment.image_path), prompt,
                                       max_tokens=int(_max_tokens))
        else:
            html, _secs = server.infer(_Path(assessment.image_path), prompt)
    except Exception as exc:  # transient/inference error -> flag, keep the line moving
        return [ContentBlock(type="text", page_idx=pidx, bbox=full,
                             text=f"[VLM_ERROR: {type(exc).__name__}: {exc}]",
                             model=model, score=0.0, lang=lang)]

    # Strip any leaked reasoning BEFORE decompose: a hybrid-thinking model (e.g.
    # Qwen3.6-VL-REAP) emits <think>...</think> in the content even with
    # reasoning_format=none; if not removed here the chain-of-thought prose lands in the
    # decomposed body text (2026-05-23 Mode-C escalation bug). _strip_think also handles
    # an unclosed <think>. (With enable_thinking:false in ROSTER the block is empty, so
    # this is cheap defense-in-depth that also protects any future thinking model.)
    from hopperline.describe import _strip_think as _strip
    html = _strip(html or "")
    parts = _edecompose.decompose(html)
    blocks: list[ContentBlock] = []
    # Flag-guarded (flag HOPPER_VISION_KEEP_HEADER=1, default OFF): the whole-page GGUF read of a
    # scanned first page drops the caption block at the top of the page (measured: layout regions title@y298-476 and
    # text@y523-828 present in assess/p0001.json, absent from the model's page output on ~18 of 38 first pages —
    # docket / charter / respondent identity lost). With the flag ON, every layout region of class title/header/text
    # whose top edge lies in the upper 35 % of the page is cropped from the native page image and read separately;
    # a region whose text is not already contained in the page body is PREPENDED as its own text block (title -> h1).
    # GGUF route only (native models carry their own bboxes). Rollback: unset the flag.
    # v2: crops of non-text regions on later pages (signature scribbles,
    # blank strips) returned VLM meta-answers / chart-JSON that were prepended as text. v2 restricts the supplement
    # to the FIRST page unless HOPPER_VISION_KEEP_HEADER_PAGES=all, and rejects crop output that is meta-commentary
    # (mode_c._looks_like_meta), JSON-shaped, or under 60 % letters/digits. Proof: 9/10 gains were all on page 0.
    header_blocks: list[ContentBlock] = []
    _hdr_pages = os.environ.get("HOPPER_VISION_KEEP_HEADER_PAGES", "first").strip().lower()
    if (os.environ.get("HOPPER_VISION_KEEP_HEADER", "") == "1" and not is_native
            and (_hdr_pages == "all" or pidx == 0)
            and getattr(assessment, "regions", None) and getattr(assessment, "height", 0)):
        try:
            from PIL import Image as _Image
            import re as _re
            from hopperline.pipelines.mode_c import _looks_like_meta as _hdr_meta
            page_h = float(assessment.height or 0)
            body_norm = _re.sub(r"\s+", " ", (parts.get("body") or "")).casefold()
            top_regions = sorted((r for r in assessment.regions
                                  if getattr(r, "cls", "") in ("title", "header", "text")
                                  and r.bbox and float(r.bbox[1]) < 0.35 * page_h),
                                 key=lambda r: float(r.bbox[1]))
            if top_regions:
                img = _Image.open(assessment.image_path).convert("RGB")
                crop_dir = _Path(assessment.image_path).parent / "_header_crops"
                crop_dir.mkdir(exist_ok=True)
                for ri, r in enumerate(top_regions[:4]):
                    x0, y0, x1, y1 = [float(v) for v in r.bbox[:4]]
                    pad = 0.01 * page_h
                    crop = img.crop((max(0, x0 - pad), max(0, y0 - pad), min(img.width, x1 + pad), min(img.height, y1 + pad)))
                    cpath = crop_dir / f"p{pidx:04d}_hdr{ri}.png"
                    crop.save(cpath)
                    ctext, _cs = server.infer(cpath, prompt)
                    ctext = _strip(ctext or "")
                    cbody = (_edecompose.decompose(ctext).get("body") or "").strip()
                    if not cbody or not _header_crop_text_ok(cbody, _hdr_meta):
                        continue
                    probe = _re.sub(r"\s+", " ", cbody).casefold()[:60]
                    if probe and probe not in body_norm:
                        hb = ContentBlock(type="text", page_idx=pidx, bbox=_norm_bbox(r.bbox[:4], int(img.width), int(img.height)),
                                          text=cbody, model=model, lang=lang)
                        if getattr(r, "cls", "") == "title":
                            hb.text_level = 1
                        header_blocks.append(hb)
        except Exception:  # noqa: BLE001 — the supplement must never break the page
            header_blocks = []
    blocks.extend(header_blocks)
    # Flag-guarded (flag HOPPER_MD_TABLE_LIFT=1, default OFF): the GGUF vision models often answer with a
    # markdown pipe table instead of <table> HTML; decompose lifts only HTML, so the table survived as body text and never
    # became a CSV (measured: 73 of 787 pages of the 1930 OCC volume, 60 of them with a CSV in the text-layer version).
    # With the flag ON, well-formed pipe tables are lifted from the body into table blocks (model tag "+mdlift").
    if os.environ.get("HOPPER_MD_TABLE_LIFT", "") == "1" and not is_native and parts.get("body"):
        try:
            _body2, _grids = _lift_markdown_tables(parts["body"])
            if _grids:
                parts["body"] = _body2
                parts.setdefault("tables", [])
                parts["tables"] = list(parts["tables"]) + _grids
                parts["_mdlift_count"] = len(_grids)
        except Exception:  # noqa: BLE001 — the lift must never break the page
            pass
    # Flag-guarded (flag HOPPER_TABLE_REGION_READ=1, default OFF): a dense scanned page makes the whole-page read drop
    # out of table mode at the first section break. With the flag ON, every layout `table` region (conf >= 0.5, area >= 5 % of the
    # page, max 6) is cropped from the page image (pad 1 % of page height) to <pages>/_table_crops/p####_tbl{i}.png, read separately
    # with the same server + prompt, decomposed (+ the row-m lift when HOPPER_MD_TABLE_LIFT=1); when >= 1 crop yields a grid, the crop
    # grids REPLACE the page-level and lifted grids for the page and the pipe rows are dropped from the body (prose kept verbatim).
    if (os.environ.get("HOPPER_TABLE_REGION_READ", "") == "1" and not is_native
            and getattr(assessment, "regions", None) and getattr(assessment, "height", 0)):
        try:
            from PIL import Image as _Image
            from hopperline.pipelines.mode_c import _looks_like_meta as _crop_meta
            _pw, _ph = float(assessment.width or 0), float(assessment.height or 0)
            _tregs = [r for r in assessment.regions
                      if getattr(r, "cls", "") == "table" and r.bbox and float(getattr(r, "conf", 1.0)) >= 0.5
                      and (float(r.bbox[2]) - float(r.bbox[0])) * (float(r.bbox[3]) - float(r.bbox[1])) >= 0.05 * _pw * _ph]
            _crop_grids: list = []
            # the crop reads may use their own prompt (HOPPER_TABLE_REGION_PROMPT=<prompt_id>) while
            # the whole-page read keeps the route's prompt — the page-level override (floor P) emptied the page prose on 20/23 pages.
            _cprompt = prompt
            _cpo = os.environ.get("HOPPER_TABLE_REGION_PROMPT", "").strip()
            if _cpo:
                try:
                    _cprompt = _ecfg.prompt_text(_cpo)
                except Exception:  # noqa: BLE001
                    pass
            if _tregs:
                _img = _Image.open(assessment.image_path).convert("RGB")
                _cdir = _Path(assessment.image_path).parent / "_table_crops"
                _cdir.mkdir(exist_ok=True)
                for _ri, _r in enumerate(sorted(_tregs, key=lambda r: float(r.bbox[1]))[:6]):
                    _x0, _y0, _x1, _y1 = [float(v) for v in _r.bbox[:4]]
                    _pad = 0.01 * _ph
                    _crop = _img.crop((max(0, _x0 - _pad), max(0, _y0 - _pad), min(_img.width, _x1 + _pad), min(_img.height, _y1 + _pad)))
                    _cp = _cdir / f"p{pidx:04d}_tbl{_ri}.png"
                    _crop.save(_cp)
                    _ct, _cs = server.infer(_cp, _cprompt, max_tokens=int(_max_tokens or 24576))
                    _ct = _strip(_ct or "")
                    _ct = re.sub(r"^\s*```[a-zA-Z]*\s*|\s*```\s*$", "", _ct)  # strip a ```html fence the model may add
                    if not _ct.strip() or _crop_meta(_ct):
                        continue
                    _cparts = _edecompose.decompose(_ct)
                    _cg = list(_cparts.get("tables") or [])
                    if os.environ.get("HOPPER_MD_TABLE_LIFT", "") == "1" and _cparts.get("body"):
                        _b2, _g2 = _lift_markdown_tables(_cparts["body"])
                        _cg += _g2
                    for _g in _cg:
                        if len(_g) >= 2 and max(len(r) for r in _g) >= 2:
                            _crop_grids.append(_g)
            if _crop_grids:
                parts["tables"] = _crop_grids
                parts["_mdlift_count"] = 0
                parts["_regioncrop_n"] = len(_crop_grids)
                parts["body"] = "\n".join(l for l in (parts.get("body") or "").splitlines()
                                          if not (l.strip().startswith("|") and l.strip().endswith("|")))
        except Exception:  # noqa: BLE001 — the region read must never break the page
            pass
    if parts.get("body"):
        blocks.append(ContentBlock(type="text", page_idx=pidx, bbox=full,
                                   text=parts["body"], model=model, lang=lang))
    _n_lift = int(parts.get("_mdlift_count") or 0)
    _tables = list(parts.get("tables", []))
    for _ti, rows in enumerate(_tables):
        _m = model + "+mdlift" if (_n_lift and _ti >= len(_tables) - _n_lift) else model
        if parts.get("_regioncrop_n"):
            _m = model + "+regioncrop"
        blocks.append(ContentBlock(type="table", page_idx=pidx, bbox=full,
                                   cells=rows, html=_edecompose.table_to_csv(rows),
                                   model=_m, lang=lang))
    for tex in parts.get("equations", []):
        blocks.append(ContentBlock(type="equation", page_idx=pidx, bbox=full,
                                   latex=tex, model=model))
    for desc in parts.get("figures", []):
        blocks.append(ContentBlock(type="figure", page_idx=pidx, bbox=full,
                                   description=desc, model=model))
    if not blocks:  # model produced nothing usable -> explicit empty marker (gate flags)
        blocks.append(ContentBlock(type="text", page_idx=pidx, bbox=full,
                                   text="", model=model, score=0.0, lang=lang))
    return blocks


# --------------------------------------------------------------------------- #
# Smoke test — CPU-only, no GPU, no model. Run with the venv python:
#   set PYTHONUTF8=1
#   python -m hopperline.extract
# (run from the engine folder)
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import json
    import tempfile
    from pathlib import Path

    def _snippet(s: Optional[str], n: int = 60) -> str:
        if not s:
            return ""
        s = " ".join(s.split())
        return s if len(s) <= n else s[: n - 1] + "…"

    print("=" * 78)
    print("SMOKE TEST 1 — VLM route (real scanned sample, expect 1 PENDING block)")
    print("=" * 78)

    sample = Path(__import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "Processing", "sample_doc"))
    if sample.exists():
        pa = PageAssessment.from_dict(json.loads(sample.read_text(encoding="utf-8")))
        wo = WorkOrder(page_idx=pa.page_idx, route="default",
                       model="dots.ocr", prompt_id="p00_base", dpi=pa.dpi)
        out = extract_page(wo, pa)
        print(f"sample: {sample}")
        print(f"  is_scanned={pa.is_scanned}  has_text_layer={pa.has_text_layer}  "
              f"regions={len(pa.regions)}  route={wo.route}")
        print(f"  -> {len(out)} block(s)")
        for b in out:
            print(f"     type={b.type!r} model={b.model!r} score={b.score} "
                  f"text={_snippet(b.text)!r}")
        assert len(out) == 1 and out[0].text == PENDING_VLM, "expected one PENDING_VLM block"
        assert out[0].model == "dots.ocr"
        print("  PASS: single PENDING_VLM placeholder produced.")
    else:
        print(f"  SKIP: sample not found at {sample}")

    print()
    print("=" * 78)
    print("SMOKE TEST 2 — embedded_text route (synthetic born-digital PDF, no GPU)")
    print("=" * 78)

    try:
        import fitz
    except Exception as exc:  # pragma: no cover
        print(f"  SKIP: PyMuPDF unavailable ({exc}); cannot synthesize digital PDF.")
        raise SystemExit(0)

    # --- synthesize a born-digital page: heading + 2 paragraphs + a 2x2 table (text) ---
    # Cyrillic note: PyMuPDF's base-14 'helv' has NO Cyrillic glyphs, so we embed a
    # system TTF (Arial) when present to genuinely exercise non-Latin round-tripping.
    DPI = 150
    factor_pt_px = DPI / 72.0  # pt -> px at render DPI
    _cyr_font = None
    for _fp in (__import__("os").path.join(__import__("os").environ.get("WINDIR", ""), "Fonts", "arial.ttf"), __import__("os").path.join(__import__("os").environ.get("WINDIR", ""), "Fonts", "times.ttf")):
        if Path(_fp).exists():
            _cyr_font = _fp
            break
    # use the embedded TTF for everything if available; else fall back to base-14 helv
    _fkw = dict(fontfile=_cyr_font, fontname="F0") if _cyr_font else dict(fontname="helv")

    doc = fitz.open()
    page = doc.new_page(width=612, height=792)  # US Letter in points

    heading = "Annual Report 1882"
    para1 = ("This born-digital page exercises the embedded-text route. The text layer "
             "is read directly with PyMuPDF - no GPU and no VLM are involved.")
    cyr_phrase = "Moscow / Москва 1882." if _cyr_font else "Moscow 1882 (no Cyrillic font)."
    para2 = ("A second paragraph follows so reading order spans multiple regions. "
             "Non-Latin text round-trips cleanly: " + cyr_phrase)
    # table cells laid out as plain text in a 2x2 grid
    t_cells = [("Region", "Value"), ("North", "123")]

    # insert text and record the PDF-point rects we wrote into
    page.insert_text((72, 80), heading, fontsize=22, **_fkw)
    head_rect_pt = (72, 60, 360, 84)

    p1_box = fitz.Rect(72, 110, 540, 175)
    page.insert_textbox(p1_box, para1, fontsize=12, **_fkw)
    p2_box = fitz.Rect(72, 185, 540, 250)
    page.insert_textbox(p2_box, para2, fontsize=12, **_fkw)

    # draw the table as text in 2 columns x 2 rows
    col_x = (90, 320)
    row_y = (300, 330)
    for r, (c0, c1) in enumerate(t_cells):
        page.insert_text((col_x[0], row_y[r]), c0, fontsize=12, **_fkw)
        page.insert_text((col_x[1], row_y[r]), c1, fontsize=12, **_fkw)
    table_rect_pt = (80, 285, 420, 340)

    tmp = Path(tempfile.gettempdir()) / "hopper_extract_smoke.pdf"
    doc.save(str(tmp))
    page_w_pt, page_h_pt = page.rect.width, page.rect.height
    doc.close()

    # page image dimensions at DPI (what intake/assess would have rendered)
    width_px = int(round(page_w_pt * factor_pt_px))
    height_px = int(round(page_h_pt * factor_pt_px))

    def _pt_to_px(rect_pt: tuple) -> list[float]:
        x0, y0, x1, y1 = rect_pt
        return [x0 * factor_pt_px, y0 * factor_pt_px, x1 * factor_pt_px, y1 * factor_pt_px]

    regions = [
        Region(cls="title", bbox=_pt_to_px(head_rect_pt), conf=0.95),
        Region(cls="text", bbox=_pt_to_px((72, 108, 540, 178)), conf=0.92),
        Region(cls="text", bbox=_pt_to_px((72, 183, 540, 252)), conf=0.90),
        Region(cls="table", bbox=_pt_to_px(table_rect_pt), conf=0.88),
    ]
    pa = PageAssessment(
        page_idx=0,
        width=width_px,
        height=height_px,
        dpi=DPI,
        is_scanned=False,
        has_text_layer=True,
        embedded_text=None,
        languages=[{"lang": "en", "conf": 0.99}, {"lang": "ru", "conf": 0.4}],
        columns=1,
        reading_order=[0, 1, 2, 3],
        regions=regions,
        has_tables=True,
        has_equations=False,
        has_figures=False,
        page_number_guess=None,
        image_path=None,
    )
    wo = WorkOrder(page_idx=0, route="embedded_text",
                   model="", prompt_id="", dpi=DPI, engine="cpu")

    print(f"synthetic PDF: {tmp}")
    print(f"  page {page_w_pt:.0f}x{page_h_pt:.0f}pt -> image {width_px}x{height_px}px @ {DPI}dpi")
    print(f"  px->pt clip factor = 72/{DPI} = {72.0 / DPI:.5f}")
    out = extract_page(wo, pa, pdf_path=str(tmp))
    print(f"  -> {len(out)} block(s):")
    for b in out:
        print(f"     type={b.type!r:9} level={b.text_level} bbox={b.bbox} "
              f"lang={b.lang!r} model={b.model!r}")
        print(f"            text={_snippet(b.text, 70)!r}")

    # PyMuPDF inserts non-breaking spaces / soft hyphens; normalize before matching.
    def _norm(s: Optional[str]) -> str:
        return (s or "").replace("\xa0", " ").replace("\xad", "")

    types = [b.type for b in out]
    assert types == ["title", "text", "text", "table"], f"unexpected types: {types}"
    assert all(b.model == "pymupdf-embedded" for b in out)
    assert any("Annual Report 1882" in _norm(b.text) for b in out)
    assert all(0.0 <= c <= 1000.0 for b in out for c in b.bbox), "bbox not normalized 0-1000"
    if _cyr_font:
        assert any("Москва" in _norm(b.text) for b in out), "Cyrillic lost"
        print("  PASS: real text extracted (incl. Cyrillic 'Москва'), region->block "
              "mapping correct, bboxes normalized 0-1000.")
    else:
        print("  PASS: real text extracted, region->block mapping correct, bboxes "
              "normalized 0-1000.  (NOTE: no system Cyrillic font found; Cyrillic "
              "round-trip not exercised — extraction logic is font-agnostic.)")

    # --- bonus: region-free fallback path ---
    pa_nolayout = PageAssessment(
        page_idx=0, width=width_px, height=height_px, dpi=DPI,
        is_scanned=False, has_text_layer=True, embedded_text=None,
        languages=[{"lang": "en", "conf": 0.99}], columns=1,
        reading_order=[], regions=[], has_tables=False, has_equations=False,
        has_figures=False, page_number_guess=None, image_path=None,
    )
    out2 = extract_page(WorkOrder(page_idx=0, route="embedded_text", model="",
                                  prompt_id="", dpi=DPI), pa_nolayout, pdf_path=str(tmp))
    print(f"\n  region-free fallback -> {len(out2)} block(s); "
          f"type={out2[0].type!r} text={_snippet(out2[0].text, 60)!r}")
    assert len(out2) == 1 and out2[0].type == "text"
    assert "Annual Report 1882" in _norm(out2[0].text)
    print("  PASS: region-free full-page text fallback works.")

    print("\nALL SMOKE TESTS PASSED.")
