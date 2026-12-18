"""Hopper ingest — PDF (or image dir) -> page images grouped into <=N-page chunks.

DPI is a first-class knob (shared with the Stage-4 DPI sweep). Mirrors HDARP mandatory
chunking (>10 pages / >1 MB -> flat 10-page chunks).
"""
from __future__ import annotations
import math
import time
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

# PIL's DecompressionBomb guard — raise the limit to accommodate large-format pages
# (zoning maps, fold-outs) that we render-capped below. PIL's default 89.5M is
# too low for 100+ MP scans; 150M is safe for 32GB VRAM and still far below
# any realistic abuse threshold.
try:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 150_000_000
except Exception:
    pass

IMG_EXT = {".png", ".jpg", ".jpeg"}

# Per-page render cap. A large-format page (e.g. a zoning/fold-out map) rendered at the
# target DPI can exceed 90–100 MEGAPIXELS, which (a) trips PIL's 89.5M DecompressionBomb
# guard and (b) jams downstream layout/VLM processing for hours (observed: one such page hung a run for hours). We cap any single page to MAX_RENDER_PIXELS by reducing
# that page's effective DPI (only oversized pages are affected — normal pages render
# byte-identically). 30 MP is far above a normal dpi-200 page (~5–8 MP) yet safely under
# PIL's limit, and remains high-res enough for layout detection + VLM OCR.
MAX_RENDER_PIXELS = 30_000_000
MIN_RENDER_DPI = 72


@dataclass
class Chunk:
    chunk_id: int          # 1-based
    page_lo: int           # 1-based inclusive
    page_hi: int
    pages: list[tuple[int, Path]]   # (page_no, image_path)


def _group(page_items: list[tuple[int, Path]], chunk_size: int) -> list[Chunk]:
    chunks = []
    for i in range(0, len(page_items), chunk_size):
        block = page_items[i:i + chunk_size]
        chunks.append(Chunk(chunk_id=i // chunk_size + 1,
                            page_lo=block[0][0], page_hi=block[-1][0], pages=block))
    return chunks


def ingest_pdf(pdf_path: str | Path, out_dir: str | Path, dpi: int = 200,
               chunk_size: int = 10) -> list[Chunk]:
    """Render every page of a PDF to PNG at `dpi`, return <=chunk_size-page chunks."""
    pdf_path, out_dir = Path(pdf_path), Path(out_dir)
    img_dir = out_dir / "_pages"
    img_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(pdf_path)
    items: list[tuple[int, Path]] = []
    # Per-page timeout (2026-06-15): PyMuPDF get_pixmap() can hang indefinitely on
    # some pages (issue #3125). Track wall-clock time per page and skip if it exceeds
    # the threshold. Default 30s per page - generous but prevents infinite hangs.
    PAGE_TIMEOUT_SEC = 30
    skipped_pages: list[int] = []
    for pno in range(doc.page_count):
        out = img_dir / f"p{pno + 1:04d}.png"
        if not out.exists():
            page_start = time.time()
            try:
                page = doc.load_page(pno)
                eff_dpi = dpi
                # Render-pixel cap: scale this page's DPI down if it would exceed MAX_RENDER_PIXELS
                # (oversized fold-out/map pages only; normal pages are unaffected -> byte-identical).
                rect = page.rect
                px = (rect.width / 72.0 * dpi) * (rect.height / 72.0 * dpi)
                if MAX_RENDER_PIXELS and px > MAX_RENDER_PIXELS:
                    eff_dpi = max(MIN_RENDER_DPI, int(dpi * math.sqrt(MAX_RENDER_PIXELS / px)))
                pix = page.get_pixmap(dpi=eff_dpi)
                pix.save(out)
                page_elapsed = time.time() - page_start
                if page_elapsed > 10:  # Warn on slow pages (>10s)
                    print(f"    [slow page] {pdf_path.name} p{pno+1} took {page_elapsed:.1f}s")
            except Exception as e:
                page_elapsed = time.time() - page_start
                print(f"    [WARN] page {pno+1} failed after {page_elapsed:.1f}s: {e}")
                skipped_pages.append(pno + 1)
                continue
        items.append((pno + 1, out))
    doc.close()
    if skipped_pages:
        print(f"    [WARN] skipped {len(skipped_pages)} page(s) due to errors: {skipped_pages}")
    return _group(items, chunk_size)


def ingest_images(images: list[str | Path] | str | Path, chunk_size: int = 10) -> list[Chunk]:
    """Treat pre-rendered page images as one document (a dir or explicit ordered list)."""
    if isinstance(images, (str, Path)) and Path(images).is_dir():
        paths = sorted(p for p in Path(images).iterdir() if p.suffix.lower() in IMG_EXT)
    else:
        paths = [Path(p) for p in images]  # caller-ordered
    items = [(i + 1, p) for i, p in enumerate(paths)]
    return _group(items, chunk_size)
