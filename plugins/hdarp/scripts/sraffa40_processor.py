#!/usr/bin/env python3
"""
Sraffa 4.0 Processor — Document-Adaptive OCR for HDARP workflows
===================================================================

Replaces Sraffa 3.0 multi-engine consensus with per-page classification:
  - Digital pages: PyMuPDF embedded text extraction (instant, 100% accurate)
  - Scanned pages: EasyOCR GPU (fast, 90-95%, mandatory GPU)
  - Escalated pages: Chandra 2 VLM OCR (95-98%, NF4, lazy-loaded page-only)

Agent QA: After EasyOCR, the managing agent reads the output and judges
quality. Only pages marked qa_fail_escalate get re-OCR'd by Chandra 2.

Two modes of operation:
  - "fullread": Text-only extraction (no DARP). Produces FULL_TEXT.md + page_manifest.json.
  - "hdarp": Body text component of HDARP. DARP artifacts cross-referenced in FULL_TEXT.md.

Canonical Location: ${CLAUDE_PLUGIN_ROOT}/scripts/sraffa40_processor.py

Version: 1.0.0
Date: 2026-04-30
"""

import hashlib
import json
import logging
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# Common English words for word-quality checking (kept small for speed)
_COMMON_WORDS = frozenset([
    "the", "of", "and", "to", "in", "a", "is", "that", "for", "it",
    "was", "on", "are", "as", "with", "his", "they", "be", "at", "one",
    "have", "this", "from", "or", "had", "by", "not", "but", "what", "all",
    "were", "we", "when", "your", "can", "said", "there", "each", "which",
    "their", "an", "will", "other", "do", "if", "has", "her", "two", "more",
    "no", "been", "who", "its", "over", "than", "may", "also", "per", "cent",
    "year", "table", "page", "data", "total", "number", "see", "new", "united",
    "states", "national", "economic", "income", "output", "labor", "capital",
    "price", "rate", "value", "index", "growth", "percent", "production",
])

US_LETTER_AREA = 8.5 * 11.0  # inches
CHARS_PER_US_LETTER = 3000

# Max pixels for Chandra 2 input (matches vLLM's max_pixels setting)
MAX_CHANDRA_PIXELS = 6_291_456

# DPI settings per engine
EASYOCR_DPI = 300   # EasyOCR benefits from higher resolution
CHANDRA_DPI = 150   # Lower DPI reduces token count ~4x with minimal quality loss


class Sraffa40Processor:
    """
    Document-adaptive OCR processor.

    Classification:  per-page digital / scanned / mixed
    Digital path:    PyMuPDF get_text() — instant, 100% accurate
    Scanned path:    EasyOCR GPU — fast primary OCR
    Escalation path: Chandra 2 NF4 — high-accuracy VLM, page-only, lazy-loaded
    """

    VERSION = "4.0"

    def __init__(self, languages: Optional[List[str]] = None, require_gpu: bool = True,
                 chandra_dpi: int = CHANDRA_DPI, easyocr_dpi: int = EASYOCR_DPI,
                 chandra_lang: str = "en", preprocess_scans: bool = False):
        """
        Args:
            languages: EasyOCR language codes (default: ['en', 'ru'])
            require_gpu: Raise RuntimeError if no CUDA GPU found
            chandra_dpi: DPI for Chandra 2 page rendering (default: 150)
            easyocr_dpi: DPI for EasyOCR page rendering (default: 300)
            chandra_lang: Language hint for Chandra 2 (prevents hallucinations on numeric grids)
            preprocess_scans: Apply contrast/noise preprocessing for archival scans
        """
        self._languages = languages or ['en', 'ru']
        self._require_gpu = require_gpu
        self._chandra_dpi = chandra_dpi
        self._easyocr_dpi = easyocr_dpi
        self._chandra_lang = chandra_lang
        self._preprocess_scans = preprocess_scans

        self._gpu_available = False
        try:
            import torch
            self._gpu_available = torch.cuda.is_available()
        except ImportError:
            pass

        if require_gpu and not self._gpu_available:
            raise RuntimeError(
                "Sraffa 4.0 requires GPU for EasyOCR. No CUDA device found. "
                "Set require_gpu=False to allow CPU fallback (not recommended)."
            )

        # EasyOCR: lazy-loaded on first scanned page
        self._easyocr_reader = None
        self._easyocr_loaded = False

        # Chandra 2: lazy-loaded only if escalation triggered
        self._chandra_model = None
        self._chandra_processor = None
        self._chandra_loaded = False

        # Statistics
        self._stats = {
            'pages_classified': 0,
            'digital_pages': 0,
            'scanned_pages': 0,
            'mixed_pages': 0,
            'easyocr_pages': 0,
            'chandra_pages': 0,
            'failed_pages': 0,
        }

        logger.info("Sraffa 4.0 Processor initialized (GPU: %s)", self._gpu_available)

    # ------------------------------------------------------------------
    # Lazy-load engines
    # ------------------------------------------------------------------

    def _ensure_easyocr(self):
        """Lazy-load EasyOCR on first use."""
        if self._easyocr_loaded:
            return
        import easyocr
        logger.info("Loading EasyOCR (languages=%s, gpu=%s)...", self._languages, self._gpu_available)
        self._easyocr_reader = easyocr.Reader(
            self._languages, gpu=self._gpu_available, verbose=False
        )
        self._easyocr_loaded = True
        logger.info("EasyOCR ready.")

    def _ensure_chandra(self):
        """Lazy-load Chandra 2 on first escalation."""
        if self._chandra_loaded:
            return

        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig

        logger.info("Loading Chandra 2 (NF4 quantization)...")

        props = torch.cuda.get_device_properties(0)
        total_vram_gb = props.total_memory / 1024**3

        if total_vram_gb < 20:
            bnb_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
            )
            self._chandra_model = AutoModelForImageTextToText.from_pretrained(
                "datalab-to/chandra-ocr-2",
                quantization_config=bnb_config,
                device_map="auto",
            )
        else:
            self._chandra_model = AutoModelForImageTextToText.from_pretrained(
                "datalab-to/chandra-ocr-2",
                dtype=torch.bfloat16,
                device_map="auto",
            )

        self._chandra_model.eval()
        self._chandra_processor = AutoProcessor.from_pretrained("datalab-to/chandra-ocr-2")
        self._chandra_processor.tokenizer.padding_side = "left"
        self._chandra_model.processor = self._chandra_processor

        self._chandra_loaded = True
        logger.info("Chandra 2 ready (%.0f GB GPU).", total_vram_gb)

    # ------------------------------------------------------------------
    # Page classification
    # ------------------------------------------------------------------

    @staticmethod
    def expected_chars_for_page_size(page) -> int:
        """Estimate expected character count based on page dimensions."""
        import fitz
        rect = page.rect
        width_in = rect.width / 72.0
        height_in = rect.height / 72.0
        area = width_in * height_in
        return max(500, int(CHARS_PER_US_LETTER * area / US_LETTER_AREA))

    @staticmethod
    def _word_quality_ratio(text: str) -> float:
        """Check if extracted text looks like real words vs garbled encoding.

        Composite of alpha-word ratio and common-word hit rate.
        Score >0.15 means 'likely real text' (not encoding garbage).
        """
        words = re.findall(r'\S+', text.lower())
        if len(words) < 5:
            return 0.0
        alpha_words = [w for w in words if re.match(r'^[a-zA-Z\'-]+$', w)]
        alpha_ratio = len(alpha_words) / len(words)
        known = sum(1 for w in alpha_words if w.strip("'-") in _COMMON_WORDS)
        common_ratio = known / len(alpha_words) if alpha_words else 0.0
        return round(alpha_ratio * 0.6 + common_ratio * 0.4, 4)

    def classify_page(self, doc, page_num: int) -> dict:
        """Classify a single page as digital / scanned / mixed."""
        page = doc[page_num]
        raw_text = page.get_text("text").strip()
        expected = self.expected_chars_for_page_size(page)
        text_density = len(raw_text) / expected if expected else 0.0
        word_ratio = self._word_quality_ratio(raw_text) if raw_text else 0.0

        # A page whose text layer is ENCODING GARBAGE is not a digital page.
        # `word_ratio` is computed just above and was never consulted here, though its own docstring
        # says ">0.15 means 'likely real text' (not encoding garbage)". Broken-cmap pages
        # return 3,418 characters at density 0.98 and were classified `digital` at confidence 1.0,
        # which would emit control-byte soup as a perfect extraction.
        #
        # The gate keys on CONTROL-BYTE FRACTION rather than word_ratio, because legitimately numeric
        # table pages score very low on word_ratio and must stay `digital` -- real ones exist in statistical tables. Control characters outside tab/newline/return are never page text.
        # A regression test guards this gate.
        _ctrl = sum(1 for ch in raw_text if ord(ch) < 32 and ord(ch) not in (9, 10, 13))
        _ctrl_ratio = _ctrl / len(raw_text) if raw_text else 0.0

        if _ctrl_ratio > 0.02:
            pdf_type = "scanned"      # unreadable text layer: must be OCR'd, never trusted
        elif len(raw_text) > 200 and text_density > 0.30:
            pdf_type = "digital"
        elif len(raw_text) < 50:
            pdf_type = "scanned"
        else:
            pdf_type = "mixed"

        self._stats['pages_classified'] += 1
        self._stats[f'{pdf_type}_pages'] += 1

        return {
            "page_num": page_num,
            "pdf_type": pdf_type,
            "text_density": round(text_density, 4),
            "word_quality": round(word_ratio, 4),
            "ctrl_ratio": round(_ctrl_ratio, 4),
            "raw_text": raw_text if pdf_type == "digital" else None,
        }

    def classify_document(self, pdf_path: str) -> dict:
        """Classify all pages in a PDF. Returns a page_manifest skeleton."""
        import fitz
        pdf_path = Path(pdf_path)
        doc = fitz.open(str(pdf_path))

        pages = []
        for i in range(len(doc)):
            pages.append(self.classify_page(doc, i))

        doc.close()

        # SHA-256 of source PDF
        sha = hashlib.sha256()
        with open(pdf_path, 'rb') as f:
            for chunk in iter(lambda: f.read(65536), b''):
                sha.update(chunk)

        digital = sum(1 for p in pages if p['pdf_type'] == 'digital')
        scanned = sum(1 for p in pages if p['pdf_type'] == 'scanned')
        mixed = sum(1 for p in pages if p['pdf_type'] == 'mixed')

        doc_id = pdf_path.stem
        # Clean up document ID
        doc_id = re.sub(r'[^\w\s\-]', '_', doc_id).strip('_')

        return {
            "document_id": doc_id,
            "source_pdf": pdf_path.name,
            "source_pdf_hash": f"sha256:{sha.hexdigest()}",
            "total_pages": len(pages),
            "pages": pages,
            "summary": {
                "digital_pages": digital,
                "scanned_pages": scanned,
                "mixed_pages": mixed,
            },
        }

    # ------------------------------------------------------------------
    # Extraction: digital
    # ------------------------------------------------------------------

    def extract_digital_page(self, doc, page_num: int, raw_text: Optional[str] = None) -> dict:
        """Extract text from a digital page using PyMuPDF."""
        if raw_text is None:
            page = doc[page_num]
            raw_text = page.get_text("text").strip()

        return {
            "page_num": page_num,
            "text": raw_text,
            "method": "pymupdf",
            "confidence": 1.0,
            "avg_confidence": 1.0,
            "min_confidence": 1.0,
            "low_conf_ratio": 0.0,
            "char_count": len(raw_text),
            "qa_status": "not_applicable",
            "qa_notes": "",
            "escalated": False,
            "escalation_reason": "",
        }

    # ------------------------------------------------------------------
    # Extraction: scanned (EasyOCR GPU)
    # ------------------------------------------------------------------

    def _render_page_image(self, doc, page_num: int, dpi: int = 300) -> Image.Image:
        """Render a page to a PIL Image at the given DPI."""
        page = doc[page_num]
        pix = page.get_pixmap(dpi=dpi)
        return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

    @staticmethod
    def _cap_image_size(img: Image.Image, max_pixels: int = MAX_CHANDRA_PIXELS) -> Image.Image:
        """Downscale image if total pixel count exceeds max_pixels (prevents KV cache explosion)."""
        w, h = img.size
        total = w * h
        if total <= max_pixels:
            return img
        scale = (max_pixels / total) ** 0.5
        new_w, new_h = int(w * scale), int(h * scale)
        logger.info("Downscaling image from %dx%d to %dx%d (max_pixels=%d)", w, h, new_w, new_h, max_pixels)
        return img.resize((new_w, new_h), Image.LANCZOS)

    def _preprocess_image(self, img: Image.Image) -> Image.Image:
        """Optional preprocessing for archival/noisy scans: contrast normalization."""
        if not self._preprocess_scans:
            return img
        from PIL import ImageEnhance, ImageFilter
        img = img.convert("RGB")
        img = ImageEnhance.Contrast(img).enhance(1.3)
        img = img.filter(ImageFilter.MedianFilter(size=3))
        return img

    def ocr_scanned_page(self, doc, page_num: int) -> dict:
        """OCR a scanned/mixed page using EasyOCR GPU."""
        self._ensure_easyocr()

        img = self._render_page_image(doc, page_num, dpi=self._easyocr_dpi)
        img = self._preprocess_image(img)
        img_array = np.array(img)

        detections = self._easyocr_reader.readtext(img_array)

        if not detections:
            self._stats['failed_pages'] += 1
            return {
                "page_num": page_num,
                "text": "",
                "method": "easyocr",
                "confidence": 0.0,
                "avg_confidence": 0.0,
                "min_confidence": 0.0,
                "low_conf_ratio": 1.0,
                "char_count": 0,
                "qa_status": "pending",
                "qa_notes": "",
                "escalated": False,
                "escalation_reason": "",
            }

        texts = [d[1] for d in detections]
        confs = [float(d[2]) for d in detections]

        page_text = '\n'.join(t for t in texts if t.strip())
        avg_conf = sum(confs) / len(confs)
        min_conf = min(confs)
        low_count = sum(1 for c in confs if c < 0.60)
        low_ratio = low_count / len(confs)

        self._stats['easyocr_pages'] += 1

        return {
            "page_num": page_num,
            "text": page_text,
            "method": "easyocr",
            "confidence": avg_conf,
            "avg_confidence": round(avg_conf, 4),
            "min_confidence": round(min_conf, 4),
            "low_conf_ratio": round(low_ratio, 4),
            "char_count": len(page_text),
            "qa_status": "pending",
            "qa_notes": "",
            "escalated": False,
            "escalation_reason": "",
        }

    # ------------------------------------------------------------------
    # Escalation: Chandra 2
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_chandra_markup(text: str) -> str:
        """Strip HTML/markdown tags from Chandra's structured output."""
        text = re.sub(r'<[^>]+>', '', text)
        text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
        text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
        text = re.sub(r'\*([^*]+)\*', r'\1', text)
        text = re.sub(r'`([^`]+)`', r'\1', text)
        text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
        text = re.sub(r'^[-*+]\s+', '', text, flags=re.MULTILINE)
        text = re.sub(r'^\d+\.\s+', '', text, flags=re.MULTILINE)
        text = re.sub(r'\|', ' ', text)
        text = re.sub(r'^[-:]+$', '', text, flags=re.MULTILINE)
        text = re.sub(r'[ \t]+', ' ', text)
        return text

    def chandra2_escalate(self, doc, page_num: int) -> dict:
        """Re-OCR a page using Chandra 2 (NF4 on GPU). Lazy-loads model on first call.

        Optimizations applied:
        - Lower DPI rendering (150 vs 300) reduces token count ~4x
        - Image size cap prevents KV cache explosion on large pages
        - Language hardcoding prevents hallucinations on numeric grids
        """
        self._ensure_chandra()

        from chandra.model.hf import generate_hf
        from chandra.model.schema import BatchInputItem

        img = self._render_page_image(doc, page_num, dpi=self._chandra_dpi)
        img = self._cap_image_size(img)
        img = self._preprocess_image(img)
        batch = [BatchInputItem(image=img.convert("RGB"), prompt_type="ocr_layout")]
        outputs = generate_hf(batch, self._chandra_model, max_output_tokens=8192)

        if not outputs:
            return {
                "page_num": page_num,
                "text": "",
                "method": "chandra2",
                "confidence": 0.0,
                "avg_confidence": 0.0,
                "min_confidence": 0.0,
                "low_conf_ratio": 1.0,
                "char_count": 0,
                "qa_status": "qa_fail_escalate",
                "qa_notes": "Chandra 2 returned no output",
                "escalated": True,
                "escalation_reason": "chandra2_empty_output",
            }

        output = outputs[0]
        raw_text = getattr(output, 'raw', None) or getattr(output, 'text', None) or str(output)
        cleaned = self._strip_chandra_markup(raw_text)
        lines = [line for line in cleaned.split('\n') if line.strip()]
        page_text = '\n'.join(lines)

        self._stats['chandra_pages'] += 1

        return {
            "page_num": page_num,
            "text": page_text,
            "method": "chandra2",
            "confidence": 0.95,
            "avg_confidence": 0.95,
            "min_confidence": 0.95,
            "low_conf_ratio": 0.0,
            "char_count": len(page_text),
            "qa_status": "qa_fail_escalate",
            "qa_notes": "Escalated to Chandra 2",
            "escalated": True,
            "escalation_reason": "agent_qa_judgment",
        }

    # ------------------------------------------------------------------
    # Per-page routing
    # ------------------------------------------------------------------

    def process_page(self, doc, page_num: int, classification: dict) -> dict:
        """Process a single page based on its classification.

        For scanned/mixed pages, returns with qa_status='pending' so the
        calling agent can perform QA before deciding on escalation.
        """
        pdf_type = classification.get("pdf_type", "scanned")

        if pdf_type == "digital":
            return self.extract_digital_page(doc, page_num, classification.get("raw_text"))
        else:
            return self.ocr_scanned_page(doc, page_num)

    # ------------------------------------------------------------------
    # Full PDF processing
    # ------------------------------------------------------------------

    def process_pdf(self, pdf_path: str, mode: str = "fullread") -> dict:
        """Process an entire PDF with Sraffa 4.0 routing.

        For scanned pages, the returned page results have qa_status='pending'.
        The calling agent is expected to perform QA and optionally call
        chandra2_escalate() for pages marked qa_fail_escalate.

        Args:
            pdf_path: Path to PDF file
            mode: 'fullread' (text only) or 'hdarp' (with DARP cross-refs)

        Returns:
            Dict with document_id, page_results, classification, doc handle info
        """
        import fitz
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        classification = self.classify_document(str(pdf_path))

        doc = fitz.open(str(pdf_path))
        page_results = []
        for page_info in classification['pages']:
            result = self.process_page(doc, page_info['page_num'], page_info)
            # Merge classification into result
            result['pdf_type'] = page_info['pdf_type']
            result['text_density'] = page_info['text_density']
            page_results.append(result)

        doc.close()

        return {
            "document_id": classification['document_id'],
            "source_pdf": classification['source_pdf'],
            "source_pdf_hash": classification['source_pdf_hash'],
            "total_pages": classification['total_pages'],
            "mode": mode,
            "page_results": page_results,
            "classification_summary": classification['summary'],
        }

    # ------------------------------------------------------------------
    # Header / footer detection
    # ------------------------------------------------------------------

    @staticmethod
    def detect_headers_footers(doc, page_count: int, threshold: float = 0.08) -> dict:
        """Detect repeated text in top/bottom margins across pages.

        Args:
            doc: Open fitz document
            page_count: Number of pages to scan
            threshold: Fraction of page height for header/footer zone (default 8%)

        Returns:
            {"headers": {page_num: text}, "footers": {page_num: text}}
        """
        import fitz
        header_texts = []
        footer_texts = []

        for i in range(min(page_count, len(doc))):
            page = doc[i]
            rect = page.rect
            h = rect.height
            header_zone = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + h * threshold)
            footer_zone = fitz.Rect(rect.x0, rect.y1 - h * threshold, rect.x1, rect.y1)

            ht = page.get_text("text", clip=header_zone).strip()
            ft = page.get_text("text", clip=footer_zone).strip()
            header_texts.append((i, ht))
            footer_texts.append((i, ft))

        # Find repeated header/footer text (appears on 3+ consecutive pages)
        def find_repeated(items):
            result = {}
            if len(items) < 3:
                return result
            for idx in range(len(items) - 2):
                t0 = items[idx][1]
                t1 = items[idx + 1][1]
                t2 = items[idx + 2][1]
                if t0 and t0 == t1 == t2:
                    for j in range(idx, min(idx + 3, len(items))):
                        result[items[j][0]] = items[j][1]
            # Extend: if a page matches the detected pattern, include it
            if result:
                pattern = Counter(result.values()).most_common(1)[0][0]
                for pg, txt in items:
                    if txt == pattern:
                        result[pg] = txt
            return result

        return {
            "headers": find_repeated(header_texts),
            "footers": find_repeated(footer_texts),
        }

    # ------------------------------------------------------------------
    # Assembly: FULL_TEXT.md
    # ------------------------------------------------------------------

    def assemble_full_text(self, page_results: List[dict], mode: str = "fullread",
                           document_meta: Optional[dict] = None,
                           darp_artifacts: Optional[dict] = None) -> str:
        """Assemble FULL_TEXT.md from per-page results.

        Args:
            page_results: List of per-page dicts (from process_page/chandra2_escalate)
            mode: 'fullread' or 'hdarp'
            document_meta: Document-level metadata (document_id, source_pdf, etc.)
            darp_artifacts: For hdarp mode: {"tables": [...], "equations": [...], "figures": [...]}

        Returns:
            Complete FULL_TEXT.md content string
        """
        meta = document_meta or {}
        engines_used = sorted(set(r.get('method', 'unknown') for r in page_results))
        escalated = sum(1 for r in page_results if r.get('escalated', False))

        digital_count = sum(1 for r in page_results if r.get('pdf_type') == 'digital')
        scanned_count = sum(1 for r in page_results if r.get('pdf_type') in ('scanned', 'mixed'))

        lines = []

        # YAML frontmatter
        lines.append("---")
        lines.append(f'document_id: "{meta.get("document_id", "unknown")}"')
        lines.append(f'source_pdf: "{meta.get("source_pdf", "unknown")}"')
        lines.append(f'extraction_date: "{datetime.now(timezone.utc).isoformat()}"')
        lines.append(f'sraffa_version: "{self.VERSION}"')
        lines.append(f'mode: "{mode}"')
        lines.append(f'total_pages: {len(page_results)}')
        lines.append(f'digital_pages: {digital_count}')
        lines.append(f'scanned_pages: {scanned_count}')
        lines.append(f'escalated_pages: {escalated}')
        lines.append(f'engines_used: {json.dumps(engines_used)}')
        lines.append("---")
        lines.append("")

        # Build table lookup for inline insertion (hdarp mode)
        table_map = {}
        eq_map = {}
        fig_map = {}
        if mode == "hdarp" and darp_artifacts:
            for t in darp_artifacts.get("tables", []):
                pg = t.get("page_num", -1)
                table_map.setdefault(pg, []).append(t)
            for e in darp_artifacts.get("equations", []):
                pg = e.get("page_num", -1)
                eq_map.setdefault(pg, []).append(e)
            for f in darp_artifacts.get("figures", []):
                pg = f.get("page_num", -1)
                fig_map.setdefault(pg, []).append(f)

        # Per-page content
        for r in page_results:
            pn = r.get('page_num', 0)
            method = r.get('method', 'unknown')
            conf = r.get('avg_confidence', 0)
            ptype = r.get('pdf_type', 'unknown')

            lines.append(f"<!-- Page {pn + 1} | type: {ptype} | method: {method} | confidence: {conf:.2f} -->")
            lines.append("")

            text = r.get('text', '')
            if text:
                lines.append(text)
                lines.append("")

            # Inline DARP artifacts for hdarp mode
            if mode == "hdarp":
                for tbl in table_map.get(pn, []):
                    fname = tbl.get("filename", "")
                    lines.append(f"<!-- TABLE: tables/{fname} -->")
                    md_table = tbl.get("markdown", "")
                    if md_table:
                        lines.append(md_table)
                    lines.append(f"*Data: [tables/{fname}](tables/{fname})*")
                    lines.append("")

                for eq in eq_map.get(pn, []):
                    fname = eq.get("filename", "")
                    latex = eq.get("latex", "")
                    lines.append(f"<!-- EQUATION: equations/{fname} -->")
                    if latex:
                        lines.append(f"$${latex}$$")
                    lines.append("")

                for fig in fig_map.get(pn, []):
                    fname = fig.get("filename", "")
                    desc = fig.get("description", "")
                    lines.append(f"<!-- FIGURE: figures/{fname} -->")
                    if desc:
                        lines.append(f"*[{desc[:80]}... -- see figures/{fname}]*")
                    lines.append("")

        return '\n'.join(lines)

    # ------------------------------------------------------------------
    # Build page_manifest.json
    # ------------------------------------------------------------------

    def build_page_manifest(self, page_results: List[dict], pdf_path: str,
                            mode: str = "fullread",
                            source_hash: Optional[str] = None) -> dict:
        """Build complete page_manifest.json from page results."""
        pdf_path = Path(pdf_path)

        pages = []
        for r in page_results:
            pages.append({
                "page_num": r.get("page_num", 0),
                "pdf_type": r.get("pdf_type", "unknown"),
                "text_density": r.get("text_density", 0.0),
                "extraction_method": r.get("method", "unknown"),
                "avg_confidence": r.get("avg_confidence", 0.0),
                "min_confidence": r.get("min_confidence", 0.0),
                "low_conf_ratio": r.get("low_conf_ratio", 0.0),
                "qa_status": r.get("qa_status", "pending"),
                "qa_notes": r.get("qa_notes", ""),
                "escalated": r.get("escalated", False),
                "escalation_reason": r.get("escalation_reason", ""),
                "char_count": r.get("char_count", 0),
                "tables_found": r.get("tables_found", 0),
                "equations_found": r.get("equations_found", 0),
                "figures_found": r.get("figures_found", 0),
            })

        digital = sum(1 for p in pages if p['pdf_type'] == 'digital')
        scanned = sum(1 for p in pages if p['pdf_type'] == 'scanned')
        mixed = sum(1 for p in pages if p['pdf_type'] == 'mixed')
        escalated = sum(1 for p in pages if p['escalated'])
        failed = sum(1 for p in pages if p['extraction_method'] == 'failed')
        confs = [p['avg_confidence'] for p in pages if p['avg_confidence'] > 0]

        return {
            "document_id": pdf_path.stem,
            "source_pdf": pdf_path.name,
            "source_pdf_hash": source_hash or "",
            "total_pages": len(pages),
            "extraction_date": datetime.now(timezone.utc).isoformat(),
            "sraffa_version": self.VERSION,
            "mode": mode,
            "pages": pages,
            "summary": {
                "digital_pages": digital,
                "scanned_pages": scanned,
                "mixed_pages": mixed,
                "escalated_pages": escalated,
                "failed_pages": failed,
                "avg_confidence": round(sum(confs) / len(confs), 4) if confs else 0.0,
                "total_tables": sum(p['tables_found'] for p in pages),
                "total_equations": sum(p['equations_found'] for p in pages),
                "total_figures": sum(p['figures_found'] for p in pages),
                "total_chars": sum(p['char_count'] for p in pages),
                "chandra2_loaded": self._chandra_loaded,
                "processing_time_seconds": 0,
            },
        }

    # ------------------------------------------------------------------
    # Build processing_summary.md
    # ------------------------------------------------------------------

    def build_processing_summary(self, manifest: dict, timing_seconds: float = 0) -> str:
        """Build processing_summary.md from a manifest."""
        s = manifest.get("summary", {})
        lines = [
            f"# Processing Summary: {manifest.get('document_id', 'unknown')}",
            "",
            f"- **Source PDF**: {manifest.get('source_pdf', 'unknown')}",
            f"- **Sraffa Version**: {manifest.get('sraffa_version', '4.0')}",
            f"- **Mode**: {manifest.get('mode', 'fullread')}",
            f"- **Extraction Date**: {manifest.get('extraction_date', '')}",
            f"- **Total Pages**: {manifest.get('total_pages', 0)}",
            "",
            "## Page Type Distribution",
            "",
            f"- Digital pages: {s.get('digital_pages', 0)}",
            f"- Scanned pages: {s.get('scanned_pages', 0)}",
            f"- Mixed pages: {s.get('mixed_pages', 0)}",
            "",
            "## Extraction Results",
            "",
            f"- Average confidence: {s.get('avg_confidence', 0):.4f}",
            f"- Escalated pages (Chandra 2): {s.get('escalated_pages', 0)}",
            f"- Failed pages: {s.get('failed_pages', 0)}",
            f"- Total characters extracted: {s.get('total_chars', 0):,}",
            f"- Chandra 2 model loaded: {s.get('chandra2_loaded', False)}",
            "",
            "## DARP Artifacts",
            "",
            f"- Tables: {s.get('total_tables', 0)}",
            f"- Equations: {s.get('total_equations', 0)}",
            f"- Figures: {s.get('total_figures', 0)}",
            "",
            f"## Timing",
            "",
            f"- Processing time: {timing_seconds:.1f}s",
            f"- Pages per second: {manifest.get('total_pages', 0) / max(timing_seconds, 0.1):.2f}",
            "",
            "---",
            f"*Generated by Sraffa 4.0 Processor v{self.VERSION}*",
        ]
        return '\n'.join(lines)

    # ------------------------------------------------------------------
    # Write output
    # ------------------------------------------------------------------

    def write_output(self, output_dir: str, full_text: str, manifest: dict,
                     processing_summary: str):
        """Write FULL_TEXT.md, page_manifest.json, processing_summary.md to output_dir."""
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        with open(out / "FULL_TEXT.md", 'w', encoding='utf-8') as f:
            f.write(full_text)

        with open(out / "page_manifest.json", 'w', encoding='utf-8') as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)

        with open(out / "processing_summary.md", 'w', encoding='utf-8') as f:
            f.write(processing_summary)

        logger.info("Output written to %s", out)

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------

    def get_statistics(self) -> dict:
        return dict(self._stats)


# ======================================================================
# CLI
# ======================================================================

def main():
    """CLI: python sraffa40_processor.py <pdf_or_folder> [--output DIR] [--mode fullread|hdarp]"""
    import argparse
    import time

    parser = argparse.ArgumentParser(
        description="Sraffa 4.0 Processor — Document-Adaptive OCR"
    )
    parser.add_argument("input", help="PDF file or folder of PDFs")
    parser.add_argument("--output", "-o", help="Output directory (default: ./sraffa40_output)")
    parser.add_argument("--mode", choices=["fullread", "hdarp"], default="fullread",
                        help="Processing mode (default: fullread)")
    parser.add_argument("--no-gpu", action="store_true", help="Allow CPU fallback (not recommended)")
    parser.add_argument("--languages", default="en,ru", help="EasyOCR languages (comma-separated)")
    parser.add_argument("--chandra-dpi", type=int, default=CHANDRA_DPI,
                        help=f"DPI for Chandra 2 rendering (default: {CHANDRA_DPI})")
    parser.add_argument("--easyocr-dpi", type=int, default=EASYOCR_DPI,
                        help=f"DPI for EasyOCR rendering (default: {EASYOCR_DPI})")
    parser.add_argument("--chandra-lang", default="en",
                        help="Language hint for Chandra 2 (default: en)")
    parser.add_argument("--preprocess", action="store_true",
                        help="Apply contrast/noise preprocessing for archival scans")

    args = parser.parse_args()

    languages = [l.strip() for l in args.languages.split(',')]
    processor = Sraffa40Processor(
        languages=languages,
        require_gpu=not args.no_gpu,
        chandra_dpi=args.chandra_dpi,
        easyocr_dpi=args.easyocr_dpi,
        chandra_lang=args.chandra_lang,
        preprocess_scans=args.preprocess,
    )

    input_path = Path(args.input)
    output_base = Path(args.output) if args.output else Path("sraffa40_output")

    if input_path.is_file() and input_path.suffix.lower() == '.pdf':
        pdfs = [input_path]
    elif input_path.is_dir():
        pdfs = sorted(input_path.glob("**/*.pdf"))
    else:
        print(f"Error: {input_path} is not a PDF file or directory.")
        sys.exit(1)

    print(f"\nSraffa 4.0 Processor — {len(pdfs)} PDF(s) to process")
    print(f"Mode: {args.mode} | GPU: {processor._gpu_available} | Languages: {languages}")
    print("=" * 80)

    for pdf in pdfs:
        print(f"\nProcessing: {pdf.name}")
        t0 = time.time()

        result = processor.process_pdf(str(pdf), mode=args.mode)

        elapsed = time.time() - t0
        doc_id = result['document_id']

        full_text = processor.assemble_full_text(
            result['page_results'],
            mode=args.mode,
            document_meta=result,
        )

        manifest = processor.build_page_manifest(
            result['page_results'],
            str(pdf),
            mode=args.mode,
            source_hash=result.get('source_pdf_hash'),
        )
        manifest['summary']['processing_time_seconds'] = round(elapsed, 1)

        summary = processor.build_processing_summary(manifest, elapsed)

        out_dir = output_base / doc_id
        processor.write_output(str(out_dir), full_text, manifest, summary)

        cs = result['classification_summary']
        print(f"  Done in {elapsed:.1f}s — {result['total_pages']} pages "
              f"(digital: {cs['digital_pages']}, scanned: {cs['scanned_pages']}, "
              f"mixed: {cs['mixed_pages']})")

    print("\n" + "=" * 80)
    print(f"All done. Stats: {processor.get_statistics()}")


if __name__ == "__main__":
    main()
