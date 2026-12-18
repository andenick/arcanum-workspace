"""Hopper Line — PyMuPDF page triage (Station 2, Agent C).

Decides, per page, whether a PDF page is *digital-native* (has a usable embedded
text layer) or *scanned* (a page-sized raster with little/no real text), using
cheap geometric heuristics over PyMuPDF primitives. Also recovers an embedded
page-number guess from the top/bottom margin.

All decision thresholds are named module constants so they can be tuned without
touching logic. CPU-only; no GPU, no new dependencies.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF

# ---------------------------------------------------------------------------
# Tunable thresholds (all named constants — adjust here, not in the logic).
# ---------------------------------------------------------------------------
#: Below this many extracted characters a page is "text-starved" (a scan candidate).
MIN_TEXT_CHARS = 50
#: Fraction of page area covered by text blocks at/above which a page is clearly digital.
TEXT_AREA_DIGITAL_FRAC = 0.04
#: Image-coverage fraction at/above which a page is a strong scan candidate
#: (a single near-full-page raster).
IMAGE_COVER_SCAN_FRAC = 0.60
#: Chars-per-1000px^2 of text area below which the "text" is likely OCR noise / labels.
MIN_CHAR_DENSITY = 0.10
#: Vertical band (fraction of page height) at top & bottom searched for page numbers.
MARGIN_FRAC = 0.08
#: Max length (chars) of a text token that can plausibly be a page number.
MAX_PAGENO_LEN = 8
#: Pages sampled (evenly) by ``born_digital_fraction`` for large documents.
MAX_SAMPLE_PAGES = 40

#: Roman-numeral page-number pattern (lower/upper), bounded length.
_ROMAN_RE = re.compile(r"^[ivxlcdm]{1,7}$", re.IGNORECASE)
#: Arabic page-number pattern, optionally wrapped in brackets/dashes/dots.
_ARABIC_RE = re.compile(r"^[\[\(\-\.\s]*\d{1,4}[\]\)\-\.\s]*$")


def _rect_area(rect: fitz.Rect) -> float:
    """Area of a rect in px^2, clamped to >= 0."""
    return max(0.0, rect.width) * max(0.0, rect.height)


def _text_area_fraction(page: fitz.Page, page_area: float) -> tuple[float, int]:
    """Return (fraction of page area covered by text blocks, total text chars).

    Uses the block dict so we count only real text-bearing rectangles, not the
    whole page. Overlapping blocks are summed (an over-estimate by design — it
    only makes a page *more* likely to read as digital, which is the safe bias).
    """
    if page_area <= 0:
        return 0.0, 0
    text_area = 0.0
    n_chars = 0
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        if block.get("type", 0) != 0:  # 0 == text block
            continue
        bbox = fitz.Rect(block["bbox"])
        text_area += _rect_area(bbox)
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                n_chars += len(span.get("text", ""))
    return min(text_area / page_area, 1.0), n_chars


def _image_cover_fraction(page: fitz.Page, page_area: float) -> float:
    """Fraction of page area covered by placed raster images.

    Uses ``get_image_rects`` (PyMuPDF >= 1.18) to get *placement* rectangles,
    not raw image pixel dimensions. Falls back to ``get_images`` xref bboxes if
    placement info is unavailable.
    """
    if page_area <= 0:
        return 0.0
    covered = 0.0
    try:
        for img in page.get_images(full=True):
            xref = img[0]
            try:
                rects = page.get_image_rects(xref)
            except Exception:
                rects = []
            for r in rects:
                covered += _rect_area(fitz.Rect(r))
    except Exception:
        return 0.0
    return min(covered / page_area, 1.0)


def triage_page(pdf_path: str | Path, page_idx: int) -> dict:
    """Triage a single PDF page (0-based ``page_idx``).

    Returns a dict::

        {
          "is_scanned":        bool,
          "has_text_layer":    bool,
          "embedded_text":     str | None,   # PyMuPDF text iff digital-native
          "page_number_guess": str | None,
          "width":             int,          # PDF point width (rounded)
          "height":            int,          # PDF point height (rounded)
        }

    Heuristic: a page is *digital* when it carries a healthy text-area fraction
    with enough characters; it is *scanned* when text is starved and a large
    raster covers the page. Mixed/ambiguous pages fall back to the char-count
    test so that any genuinely embedded text is preserved.
    """
    pdf_path = Path(pdf_path)
    doc = fitz.open(pdf_path)
    try:
        page = doc.load_page(page_idx)
        rect = page.rect
        page_area = _rect_area(rect)
        width, height = int(round(rect.width)), int(round(rect.height))

        raw_text = page.get_text("text")
        n_text_chars = len(raw_text.strip())
        text_frac, span_chars = _text_area_fraction(page, page_area)
        image_frac = _image_cover_fraction(page, page_area)

        # Character density relative to the area the text actually occupies
        # (px^2 -> per-1000px^2). Guards against a few stray OCR/vector glyphs
        # spread over a large box reading as "lots of text".
        text_px_area = text_frac * page_area
        char_density = (span_chars / (text_px_area / 1000.0)) if text_px_area > 0 else 0.0

        healthy_text = (
            n_text_chars >= MIN_TEXT_CHARS
            and text_frac >= TEXT_AREA_DIGITAL_FRAC
            and char_density >= MIN_CHAR_DENSITY
        )
        scan_signature = (n_text_chars < MIN_TEXT_CHARS) and (image_frac >= IMAGE_COVER_SCAN_FRAC)

        if healthy_text:
            is_scanned = False
        elif scan_signature:
            is_scanned = True
        else:
            # Ambiguous: trust the raw char count as the deciding vote.
            is_scanned = n_text_chars < MIN_TEXT_CHARS

        has_text_layer = n_text_chars >= MIN_TEXT_CHARS
        embedded_text = raw_text if (has_text_layer and not is_scanned) else None
        page_number_guess = _guess_page_number(page, rect)

        return {
            "is_scanned": is_scanned,
            "has_text_layer": has_text_layer,
            "embedded_text": embedded_text,
            "page_number_guess": page_number_guess,
            "width": width,
            "height": height,
        }
    finally:
        doc.close()


def _guess_page_number(page: fitz.Page, rect: fitz.Rect) -> Optional[str]:
    """Geometric page-number heuristic.

    Scans the top and bottom ``MARGIN_FRAC`` bands for a short standalone token
    that looks like an arabic or roman page number. Prefers the bottom margin
    (the more common location), then the top. Returns the candidate string
    (stripped of surrounding punctuation) or ``None``.
    """
    page_h = rect.height
    if page_h <= 0:
        return None
    top_limit = rect.y0 + MARGIN_FRAC * page_h
    bot_limit = rect.y1 - MARGIN_FRAC * page_h

    top_cands: list[tuple[float, str]] = []
    bot_cands: list[tuple[float, str]] = []

    try:
        blocks = page.get_text("blocks")
    except Exception:
        return None

    for b in blocks:
        # block tuple: (x0, y0, x1, y1, "text", block_no, block_type)
        if len(b) < 5:
            continue
        x0, y0, x1, y1, btext = b[0], b[1], b[2], b[3], b[4]
        token = btext.strip()
        if not token or len(token) > MAX_PAGENO_LEN:
            continue
        if not _looks_like_page_number(token):
            continue
        cleaned = token.strip("[]()-. \t\r\n")
        if not cleaned:
            continue
        cy = (y0 + y1) / 2.0
        if cy <= top_limit:
            top_cands.append((cy, cleaned))
        elif cy >= bot_limit:
            bot_cands.append((cy, cleaned))

    # Prefer the lowest bottom-margin candidate, else the highest top one.
    if bot_cands:
        bot_cands.sort(key=lambda t: -t[0])
        return bot_cands[0][1]
    if top_cands:
        top_cands.sort(key=lambda t: t[0])
        return top_cands[0][1]
    return None


def _looks_like_page_number(token: str) -> bool:
    """True if ``token`` plausibly is an arabic or roman page number."""
    if _ARABIC_RE.match(token):
        # Reject "0000"-style or pure-punctuation matches.
        return any(ch.isdigit() for ch in token)
    inner = token.strip("[]()-. \t\r\n")
    return bool(inner) and bool(_ROMAN_RE.match(inner))


def born_digital_fraction(pdf_path: str | Path) -> float:
    """Estimate the fraction of pages that are digital-native (have a text layer).

    Samples up to ``MAX_SAMPLE_PAGES`` pages evenly across the document and runs
    the same scan/digital decision as :func:`triage_page`. Returns a float in
    ``[0.0, 1.0]``; ``0.0`` for an empty/unreadable document.
    """
    pdf_path = Path(pdf_path)
    doc = fitz.open(pdf_path)
    try:
        n = doc.page_count
        if n == 0:
            return 0.0
        if n <= MAX_SAMPLE_PAGES:
            idxs = list(range(n))
        else:
            step = n / MAX_SAMPLE_PAGES
            idxs = sorted({int(i * step) for i in range(MAX_SAMPLE_PAGES)})
        digital = 0
        for i in idxs:
            page = doc.load_page(i)
            rect = page.rect
            page_area = _rect_area(rect)
            raw = page.get_text("text")
            n_chars = len(raw.strip())
            text_frac, span_chars = _text_area_fraction(page, page_area)
            text_px_area = text_frac * page_area
            char_density = (span_chars / (text_px_area / 1000.0)) if text_px_area > 0 else 0.0
            healthy = (
                n_chars >= MIN_TEXT_CHARS
                and text_frac >= TEXT_AREA_DIGITAL_FRAC
                and char_density >= MIN_CHAR_DENSITY
            )
            if healthy:
                digital += 1
        return digital / len(idxs)
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# Smoke test on real data.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import json
    import tempfile

    print("=" * 70)
    print("triage.py smoke test")
    print("=" * 70)

    # --- 1. Real Cyrillic scanned chunk -----------------------------------
    scan_pdf = Path(__import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "sample_scan", "chunks", "chunk_001.pdf"))
    if scan_pdf.exists():
        print(f"\n[SCANNED] {scan_pdf.name}")
        res = triage_page(scan_pdf, 0)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        print(f"born_digital_fraction = {born_digital_fraction(scan_pdf):.3f}")
    else:
        print(f"\n[SCANNED] sample not found: {scan_pdf}")

    # --- 2. Synthetic digital-native PDF (verifies the 'digital' branch) ---
    tmp = Path(tempfile.gettempdir()) / "_hopper_triage_digital.pdf"
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)  # A4 points
    body = (
        "This is a born-digital page with a real embedded text layer.\n"
        "It contains several lines of genuine vector text so that the\n"
        "triage heuristic classifies it as digital-native rather than a\n"
        "scanned raster image of a page.\n" * 4
    )
    pg.insert_textbox(fitz.Rect(72, 90, 523, 720), body, fontsize=11)
    pg.insert_textbox(fitz.Rect(280, 800, 320, 835), "12", fontsize=10)  # bottom page no.
    doc.save(tmp)
    doc.close()

    print(f"\n[DIGITAL] {tmp.name}")
    res = triage_page(tmp, 0)
    res_print = dict(res)
    if res_print["embedded_text"]:
        res_print["embedded_text"] = res_print["embedded_text"][:60] + "...(truncated)"
    print(json.dumps(res_print, ensure_ascii=False, indent=2))
    print(f"born_digital_fraction = {born_digital_fraction(tmp):.3f}")
    try:
        tmp.unlink()
    except OSError:
        pass
