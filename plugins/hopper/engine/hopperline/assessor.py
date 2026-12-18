"""Hopper Line — assessor composer (Station 2).

Runs the four assessor sub-modules over each page of a document and produces a
:class:`~hopperline.schema.PageAssessment` per page (the work-order seed):

    triage (PyMuPDF scanned/digital + embedded text + page-number)
      + layout (swappable detector -> regions/bboxes/classes)
      + reading-order (XY-cut -> columns + order)
      + language (fast-langdetect + lingua, from embedded text)

Per-page assessments are written to ``Processing/<doc_id>/assess/pNNNN.json`` and
a doc-level language verdict is folded back into the manifest + catalog.

The heavy layout backend is loaded ONCE (pass it in) and reused across pages.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from PIL import Image

from .schema import PageAssessment, DocManifest, dumps
from .assess import triage as _triage
from .assess import language as _language
from .assess import readingorder as _ro
from .assess.layout import get_backend, LayoutBackend

# region-class -> page-flag buckets
_TABLE_CLS = {"table"}
_EQ_CLS = {"equation"}
_FIG_CLS = {"figure", "chart", "image"}

_PNUM_RE = re.compile(r"p(\d+)\.png$", re.IGNORECASE)


def _img_to_fitz_idx(image_path: str) -> int:
    """engine.ingest names page images 1-based (p0001.png); fitz is 0-based."""
    m = _PNUM_RE.search(Path(image_path).name)
    n = int(m.group(1)) if m else 1
    return max(0, n - 1)


def assess_page(
    pdf_path: Optional[str],
    fitz_idx: int,
    image_path: str,
    dpi: int,
    backend: LayoutBackend,
    reading_order_mode: Optional[str] = None,
) -> PageAssessment:
    """Assess a single page -> PageAssessment. `pdf_path` may be None (image-only).

    ``reading_order_mode`` (ADDITIVE, default ``None``) selects the reading-order
    backend: ``None`` -> the frozen classic XY-Cut (or the ``HOPPER_READING_ORDER``
    env override); ``"xycut_pp"`` -> the XY-Cut++ borrow. ``None`` is byte-identical
    to the pre-borrow behaviour.
    """
    tri = (
        _triage.triage_page(pdf_path, fitz_idx)
        if pdf_path
        else {"is_scanned": True, "has_text_layer": False, "embedded_text": None,
              "page_number_guess": None, "width": 0, "height": 0}
    )
    regions = backend.detect(str(image_path))
    try:
        with Image.open(image_path) as im:
            width, height = im.size
    except Exception:
        width = int(tri.get("width") or 0)
        height = int(tri.get("height") or 0)

    order = _ro.reading_order(regions, mode=reading_order_mode)
    columns = _ro.count_columns(regions)
    classes = {r.cls for r in regions}
    embedded = tri.get("embedded_text")
    languages = _language.detect_languages(embedded) if embedded else []

    return PageAssessment(
        page_idx=fitz_idx,
        width=width,
        height=height,
        dpi=dpi,
        is_scanned=bool(tri.get("is_scanned")),
        has_text_layer=bool(tri.get("has_text_layer")),
        embedded_text=embedded,
        languages=languages,
        columns=columns,
        reading_order=order,
        regions=regions,
        has_tables=bool(classes & _TABLE_CLS),
        has_equations=bool(classes & _EQ_CLS),
        has_figures=bool(classes & _FIG_CLS),
        page_number_guess=tri.get("page_number_guess"),
        image_path=str(image_path),
        assessor_versions={
            "layout": getattr(backend, "version", getattr(backend, "name", "?")),
            "lang": "fast-langdetect+lingua",
        },
    )


def assess_document(
    manifest: DocManifest,
    floor_root: str,
    backend: Optional[LayoutBackend] = None,
    limit_pages: Optional[int] = None,
    state_db: Optional[str] = None,
    reading_order_mode: Optional[str] = None,
) -> tuple[DocManifest, list[PageAssessment]]:
    """Assess every page of an intaken document. Writes per-page assess JSON,
    folds a doc-level language verdict into the manifest + catalog, returns
    (updated_manifest, assessments).

    ``reading_order_mode`` (ADDITIVE, default ``None``) is forwarded to
    :func:`assess_page`; ``None`` keeps the frozen reading-order behaviour.
    """
    backend = backend or get_backend("doclayout_yolo")
    proc = Path(floor_root)
    stats = manifest.stats or {}
    pdf_path = stats.get("source_path")
    dpi = int(stats.get("dpi", 200))

    doc_dir = proc / "Processing" / manifest.doc_id
    assess_dir = doc_dir / "assess"
    assess_dir.mkdir(parents=True, exist_ok=True)

    images = sorted(manifest.page_images)
    if limit_pages:
        images = images[:limit_pages]

    assessments: list[PageAssessment] = []
    texts: list[str] = []
    for image_path in images:
        fidx = _img_to_fitz_idx(image_path)
        pa = assess_page(pdf_path, fidx, image_path, dpi, backend,
                         reading_order_mode=reading_order_mode)
        (assess_dir / f"p{fidx + 1:04d}.json").write_text(dumps(pa), encoding="utf-8")
        assessments.append(pa)
        if pa.embedded_text:
            texts.append(pa.embedded_text)
        if state_db is not None:
            try:
                from . import state as _state
                _state.upsert_page(state_db, manifest.doc_id, fidx, "ASSESSED")
            except Exception:
                pass

    manifest.languages = _language.detect_doc_languages(texts) if texts else []
    manifest.status = "ASSESSED"
    (doc_dir / "manifest.json").write_text(dumps(manifest), encoding="utf-8")
    try:
        from . import catalog as _catalog
        _catalog.add_document(floor_root, manifest)   # idempotent update (langs)
        _catalog.set_status(floor_root, manifest.doc_id, "ASSESSED")
    except Exception:
        pass

    return manifest, assessments
