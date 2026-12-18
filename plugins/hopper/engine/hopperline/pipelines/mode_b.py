"""Hopper Line — pipeline MODE B: Region Router (the assembly-line proper).

Instead of routing whole PAGES (MODE A), MODE B routes individual REGIONS to the
machine best at each job, then reassembles every block in reading order:

  * **born-digital prose regions** -> the PDF text layer (no GPU) via the embedded-text
    extractor — born-digital text bypasses the GPU entirely;
  * **scanned prose regions** -> the prose-scan champion (cropped region -> OCR model);
  * **table regions** -> the table champion (default ``dots.ocr``) on the cropped region;
  * **equation regions** -> the equation champion (default ``Chandra-OCR-2``);
  * **figure / chart / image regions** -> the describer (reuse
    :func:`hopperline.describe.describe_page`'s machinery), NOT an OCR model.

Per-type champion models come from :data:`hopperline.pipelines._common.CHAMPION_MODELS`
(module-level, overridable via ``cfg["champion_models"]``). Cyrillic pages route their
prose/table regions to the Cyrillic champion instead.

Regions are cropped with PIL via :func:`hopperline.pipelines._common.crop_region` (a
generalization of ``describe.crop_regions``), the cropped image is sent to the routed
champion's ``server.infer``, and the returned HTML is decomposed with the engine's
``decompose`` (reused, not re-implemented). Blocks are emitted in ``reading_order`` so
the page reads correctly even though different machines produced different pieces.

To minimise GPU swaps the orchestrator's provider is route-sorted (it loads a champion
once and keeps it resident while every region of that type, corpus-wide, is processed);
this function just asks the provider for the model each region needs.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from hopperline.schema import ContentBlock, PageAssessment, Region
from hopperline import dispatch as _dispatch
from hopperline import extract as _extract
from hopperline import describe as _describe

from ._common import (
    ServerProvider,
    DESCRIBER_SENTINEL,
    champion_models,
    region_content_type,
    get_server,
    crop_region,
    norm_bbox,
)

# Region classes the describer station owns (pictorial) — keep in sync with describe.py.
_FIGURE_CLASSES = _describe.FIGURE_CLASSES
_EMBEDDED_ROUTE = "embedded_text"

# Degenerate-region drop threshold (fraction of total page area). DocLayout-YOLO
# occasionally over-segments sparse pages into pixel-thin / zero-area boxes that carry
# no extractable content; cropping + OCR-ing them only yields a `[PENDING_VLM_EXTRACTION]`
# placeholder that pollutes the output and falsely trips the MODE-C quality gate. We DROP
# (emit no block for) a NON-figure region whose padded crop area is below this fraction of
# the page — the scrounger rule is "extract real regions, DROP noise, never FAKE". The
# floor is deliberately tiny (0.02% of the page, ~600px on a 1368x2190 scan) so only
# provably-degenerate slivers are dropped; the smallest REAL text regions observed on the
# B5 corpus sit at ~0.1% (3000+ px), an order of magnitude above this. Figures are never
# dropped here (PASS B owns them, and their crops are large by construction).
_MIN_REGION_AREA_FRAC = 0.0002


def _is_degenerate_region(region: Region, pa: PageAssessment) -> bool:
    """True if ``region`` is layout noise: zero/inverted or sub-threshold area.

    Compares the region's pixel area to :data:`_MIN_REGION_AREA_FRAC` of the page image
    area. Robust to inverted boxes (``x1<x0``) and to a missing/zero page size (in which
    case only zero/negative-area boxes are flagged, never a real one on an unknown-size page).
    """
    try:
        x0, y0, x1, y1 = region.bbox
    except (ValueError, TypeError):
        return True  # malformed bbox -> noise
    w = abs(x1 - x0)
    h = abs(y1 - y0)
    area = w * h
    if area <= 0:
        return True
    page_area = (pa.width or 0) * (pa.height or 0)
    if page_area <= 0:
        return False  # unknown page size: only zero-area boxes (handled above) are noise
    return (area / page_area) < _MIN_REGION_AREA_FRAC


def _is_cyrillic(assessment: PageAssessment, cfg: dict) -> bool:
    """True if the page's top language (or doc-level hint) is a Cyrillic-script language."""
    langs = assessment.languages or []
    top = None
    if langs and isinstance(langs[0], dict):
        top = langs[0].get("lang")
    if not top and cfg:
        top = cfg.get("doc_language") or cfg.get("language")
    if not top:
        return False
    return str(top).lower().split("-")[0] in _dispatch.CYRILLIC_LANGS


def _champion_for(region: Region, content_type: str, champions: dict[str, str],
                  is_cyrillic: bool) -> str:
    """Pick the champion model name for a region given its content type + script."""
    if content_type == "table":
        # a Cyrillic table goes to the Cyrillic champion (which owns Cyrillic grids)
        return champions["cyrillic"] if is_cyrillic else champions["table"]
    if content_type == "equation":
        return champions["equation"]
    # prose: Cyrillic prose -> Cyrillic champion, else the scanned-prose default
    return champions["cyrillic"] if is_cyrillic else champions["prose_scan"]


def _blocks_from_region_html(
    html: str,
    region: Region,
    assessment: PageAssessment,
    model: str,
    lang: Optional[str],
    content_type: str,
) -> list[ContentBlock]:
    """Decompose a single region's model HTML into ContentBlocks at the region's bbox.

    Reuses ``engine.decompose.decompose``; emits body/table/equation/figure blocks all
    carrying the REGION's normalized bbox (tighter than the whole-page box MODE A uses)
    and the producing ``model``. Falls back to a single typed block when decompose yields
    nothing (so a region is never silently dropped).
    """
    from engine import decompose as _edecompose

    bbox = norm_bbox(region.bbox, assessment.width, assessment.height)
    parts = _edecompose.decompose(html or "")
    blocks: list[ContentBlock] = []

    body = (parts.get("body") or "").strip()
    if body:
        # honour the region's own class for a prose region (title/header/etc.)
        btype = region.cls if content_type == "prose" and region.cls in _PROSE_OK else "text"
        blk = ContentBlock(type=btype, page_idx=assessment.page_idx, bbox=bbox,
                            text=body, model=model, lang=lang, score=region.conf)
        if btype == "title":
            blk.text_level = 1
        elif btype == "header":
            blk.text_level = 2
        blocks.append(blk)
    for rows in parts.get("tables", []):
        blocks.append(ContentBlock(type="table", page_idx=assessment.page_idx, bbox=bbox,
                                   cells=rows, html=_edecompose.table_to_csv(rows),
                                   model=model, lang=lang, score=region.conf))
    for tex in parts.get("equations", []):
        blocks.append(ContentBlock(type="equation", page_idx=assessment.page_idx, bbox=bbox,
                                   latex=tex, model=model, score=region.conf))
    for desc in parts.get("figures", []):
        blocks.append(ContentBlock(type="figure", page_idx=assessment.page_idx, bbox=bbox,
                                   description=desc, model=model, score=region.conf))

    if not blocks:
        # decompose produced nothing usable -> emit one typed block so the region survives
        fallback_type = content_type if content_type in ("table", "equation") else "text"
        blocks.append(ContentBlock(type=fallback_type, page_idx=assessment.page_idx,
                                   bbox=bbox, text="", model=model, score=0.0, lang=lang))
    return blocks


# Prose region classes whose own class should be preserved on the emitted block.
_PROSE_OK = frozenset({"title", "header", "footer", "caption", "footnote", "list", "code"})


def _extract_region_via_model(
    region: Region,
    region_idx: int,
    assessment: PageAssessment,
    model: str,
    server: Any,
    lang: Optional[str],
    content_type: str,
    crop_dir: Path,
) -> list[ContentBlock]:
    """Crop one region, run the routed champion on the crop, decompose -> blocks.

    Falls back to a flagged placeholder block (never raises) when the crop fails, no
    server is available (CPU/no-GPU run), or inference errors out.
    """
    bbox = norm_bbox(region.bbox, assessment.width, assessment.height)
    crop_path = crop_region(
        assessment, region_idx, crop_dir,
        name=f"p{assessment.page_idx + 1:04d}_r{region_idx:02d}_{content_type}",
    )
    if not crop_path or server is None:
        # cannot crop, or no model resident -> placeholder so the region is not dropped
        fallback_type = content_type if content_type in ("table", "equation") else "text"
        return [ContentBlock(type=fallback_type, page_idx=assessment.page_idx, bbox=bbox,
                             text="[PENDING_VLM_EXTRACTION]", model=model, score=0.0, lang=lang)]

    # prompt: dedicated-OCR models ignore it; pass the content-type hint for general VLMs.
    prompt = _resolve_prompt(model, content_type)
    try:
        html, _secs = server.infer(Path(crop_path), prompt)
    except Exception as exc:
        return [ContentBlock(type="text", page_idx=assessment.page_idx, bbox=bbox,
                             text=f"[VLM_ERROR: {type(exc).__name__}: {exc}]",
                             model=model, score=0.0, lang=lang)]
    return _blocks_from_region_html(html, region, assessment, model, lang, content_type)


def _resolve_prompt(model: str, content_type: str) -> str:
    """Resolve the prompt id/text for a region's model (reuses engine.config routing).

    Dedicated OCR models are prompt-invariant (engine.config returns the fixed base
    prompt); general VLMs get the content-type-aware routed prompt. Degrades to a plain
    prompt id string if engine.config is unavailable (e.g. a CPU smoke test).
    """
    page_type = "table" if content_type == "table" else None
    try:
        from engine import config as _ecfg
        return _ecfg.pick_prompt(model, page_type, None)
    except Exception:
        return "p00_base"


def run(
    assessments: list[PageAssessment],
    *,
    server_provider: ServerProvider,
    floor: str,
    doc_id: str,
    src_pdf: str,
    cfg: Optional[dict] = None,
) -> dict[int, list[ContentBlock]]:
    """Run MODE B (Region Router) over a document's pages.

    For each page, route every region by its class to the right machine — born-digital
    prose to the PDF text layer, scanned prose/table/equation regions to their cropped
    per-type champion, figures to the describer — and reassemble all resulting blocks in
    ``reading_order``. Never raises on one bad page/region.

    Args:
        assessments: per-page assessor outputs (Station 2), one document's worth.
        server_provider: :data:`ServerProvider` mapping a model name to a started server.
        floor: factory-floor root; figure crops go under ``Outputs/<doc_id>/figures`` and
            region crops under ``Processing/<doc_id>/region_crops``.
        doc_id: stable document id (used to site the crop directories).
        src_pdf: source PDF path (born-digital prose regions read its text layer).
        cfg: optional config — ``champion_models`` override, doc-level language hint,
            etc.

    Returns:
        ``{page_idx: [ContentBlock, ...]}`` with blocks in reading order.
    """
    cfg = cfg or {}
    champions = champion_models(cfg)
    blocks_by_page: dict[int, list[ContentBlock]] = {}

    fig_dir = Path(floor) / "Outputs" / doc_id / "figures"
    region_dir = Path(floor) / "Processing" / doc_id / "region_crops"

    for pa in assessments:
        try:
            blocks_by_page[pa.page_idx] = _run_page(
                pa, server_provider, src_pdf, cfg, champions, fig_dir, region_dir
            )
        except Exception as exc:  # one bad page must never abort the document
            blocks_by_page[pa.page_idx] = [
                ContentBlock(type="text", page_idx=pa.page_idx,
                             bbox=[0.0, 0.0, 1000.0, 1000.0],
                             text=f"[PIPELINE_ERROR mode=B: {type(exc).__name__}: {exc}]",
                             model="", score=0.0)
            ]
    return blocks_by_page


def _run_page(
    pa: PageAssessment,
    server_provider: ServerProvider,
    src_pdf: str,
    cfg: dict,
    champions: dict[str, str],
    fig_dir: Path,
    region_dir: Path,
) -> list[ContentBlock]:
    """Route + extract every region on one page; return blocks in reading order."""
    lang = _top_lang(pa)
    is_cyr = _is_cyrillic(pa, cfg)
    born_digital = (
        pa.has_text_layer and not pa.is_scanned and bool((pa.embedded_text or "").strip())
    )

    regions = pa.regions or []
    order = pa.reading_order or list(range(len(regions)))

    # ---- figures: one describer pass over the page produces all figure blocks,
    # keyed back to their region index so we can splice them into reading order. ----
    fig_blocks_by_region = _describe_figures(pa, server_provider, champions, fig_dir)

    # If the page has NO regions at all, fall back to a whole-page extraction so the
    # page is never empty (born-digital -> text layer; scan -> default model).
    if not regions:
        return _whole_page_fallback(pa, server_provider, src_pdf, cfg, lang, born_digital)

    out: list[ContentBlock] = []
    for idx in order:
        if idx < 0 or idx >= len(regions):
            continue
        region = regions[idx]
        ctype = region_content_type(region)

        if ctype == "figure":
            out.extend(fig_blocks_by_region.get(idx, []))
            continue

        # Drop provably-degenerate non-figure regions (layout noise) rather than emitting a
        # placeholder block for them. A real region whose crop later fails for a RECOVERABLE
        # reason still flows through _extract_region_via_model below (which retries / flags).
        if _is_degenerate_region(region, pa):
            continue

        if born_digital and ctype == "prose":
            # born-digital prose region -> PDF text layer (no GPU)
            blk = _embedded_region_block(region, pa, src_pdf, lang)
            if blk is not None:
                out.append(blk)
            continue

        # scanned prose / table / equation region -> routed champion on the crop
        model = _champion_for(region, ctype, champions, is_cyr)
        server = get_server(server_provider, model)
        out.extend(
            _extract_region_via_model(region, idx, pa, model, server, lang, ctype, region_dir)
        )

    return out


def _describe_figures(
    pa: PageAssessment,
    server_provider: ServerProvider,
    champions: dict[str, str],
    fig_dir: Path,
) -> dict[int, list[ContentBlock]]:
    """Emit a thin figure placeholder per figure-class region, keyed by region index.

    DESIGN CHOICE (figure description is deferred to PASS B). The orchestrator runs a
    dedicated describe pass (``describe_document``) with the describer as the SOLE
    resident model; it replaces every figure-type block with a richly-described one
    (idempotent: it drops existing figure blocks and re-emits). MODE B therefore does
    NOT describe figures inline during PASS A. Doing so would force the provider to swap
    the resident extractor out for the describer in the middle of a page and back again
    for the next prose region — tens of seconds per swap and, historically, the exact
    code path whose mid-swap ``KeyError`` corrupted the provider and produced the B5
    placeholder regression. Emitting a thin placeholder here (which PASS B fills) is the
    simplest correct behaviour: figures always survive into reading order, the resident
    extractor is never disturbed, and figures get REAL descriptions in PASS B.

    Reuses :func:`hopperline.pipelines._common.norm_bbox` for the 0-1000 bbox. The
    ``figure`` champion name (sentinel by default) is recorded on the placeholder only as
    provenance; no describer server is requested in this pass.
    """
    fig_region_idxs = [
        i for i, r in enumerate(pa.regions or [])
        if (r.cls or "").lower() in _FIGURE_CLASSES
    ]
    if not fig_region_idxs:
        return {}

    fig_model = champions.get("figure", DESCRIBER_SENTINEL)
    out: dict[int, list[ContentBlock]] = {}
    for idx in fig_region_idxs:
        r = pa.regions[idx]
        out[idx] = [ContentBlock(type="figure", page_idx=pa.page_idx,
                                 bbox=norm_bbox(r.bbox, pa.width, pa.height),
                                 description="", model=str(fig_model), score=r.conf)]
    return out


def _embedded_region_block(
    region: Region,
    pa: PageAssessment,
    src_pdf: str,
    lang: Optional[str],
) -> Optional[ContentBlock]:
    """Pull one born-digital prose region's text from the PDF layer (reuse extract.py).

    Builds a single-region pseudo-assessment and calls ``extract.extract_embedded`` so
    the px->pt clipping + bbox normalization live in ONE place. Returns the produced
    block (or ``None`` if the region clipped to empty text).
    """
    import copy

    single = copy.copy(pa)
    single.regions = [region]
    single.reading_order = [0]
    wo = _dispatch.make_work_order(pa)  # route is embedded_text for a born-digital page
    blocks = _extract.extract_embedded(wo, single, src_pdf)
    return blocks[0] if blocks else None


def _whole_page_fallback(
    pa: PageAssessment,
    server_provider: ServerProvider,
    src_pdf: str,
    cfg: dict,
    lang: Optional[str],
    born_digital: bool,
) -> list[ContentBlock]:
    """No-region pages: extract the whole page (embedded text or one routed VLM pass)."""
    wo = _dispatch.make_work_order(pa, cfg=cfg)
    if wo.route == _EMBEDDED_ROUTE:
        return _extract.extract_embedded(wo, pa, src_pdf)
    server = get_server(server_provider, wo.model)
    return _extract.extract_vlm(wo, pa, server=server)


def _top_lang(pa: PageAssessment) -> Optional[str]:
    langs = pa.languages or []
    if langs and isinstance(langs[0], dict):
        return langs[0].get("lang")
    return None


# --------------------------------------------------------------------------- #
# Smoke test — CPU-only, MOCK provider. Run with the venv python:
#   set PYTHONUTF8=1
#   python -m hopperline.pipelines.mode_b
# (run from the engine folder)
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from hopperline.pipelines._smoke import main as _main

    _main("B")
