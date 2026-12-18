#!/usr/bin/env python3
"""
DEPRECATED — Sraffa 3.0 Processor
==================================
This module is DEPRECATED as of 2026-04-30. Use sraffa40_processor.py instead.

Sraffa 4.0 replaces this with document-adaptive routing:
  - Digital pages → PyMuPDF (instant, 100%)
  - Scanned pages → EasyOCR GPU + Agent QA
  - Escalated pages → Chandra 2 (page-only)

Replacement: ${CLAUDE_PLUGIN_ROOT}/scripts/sraffa40_processor.py

--- Original Description ---
Sraffa 3.0 Processor - Canonical OCR Processor for HDARP workflows

Main orchestrator for OCR processing (Chandra-first, EasyOCR fallback).

Canonical Location: ${CLAUDE_PLUGIN_ROOT}/scripts/sraffa30_processor.py

Author: HDARP suite maintainers
Version: 2.0.0 (DEPRECATED)
Date: 2026-04-30
License: MIT
"""

import logging
from pathlib import Path
from typing import Dict, Optional, Tuple, List
from datetime import datetime
import numpy as np
from PIL import Image

from sraffa30_ocr_engines import get_available_engines, PyMuPDFExtractor


# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ==============================================================================
# SRAFFA 3.0 PROCESSOR
# ==============================================================================

class Sraffa30Processor:
    """
    Main Sraffa 3.0 OCR processor — Chandra-first with EasyOCR fallback.

    Features:
    - PyMuPDF embedded text pre-check (instant, 100% accurate)
    - Best-engine selection: Chandra 2 (VLM) > EasyOCR > PaddleOCR > Tesseract
    - No consensus: benchmark proved single best engine beats all consensus approaches
    - Statistics tracking and reporting
    """

    ENGINE_PRIORITY = ['chandra', 'easyocr', 'paddleocr', 'tesseract']

    def __init__(self):
        """Initialize Sraffa 3.0 processor."""
        logger.info("="*80)
        logger.info("SRAFFA 3.0 PROCESSOR - INITIALIZING (v2 — Chandra-first)")
        logger.info("="*80)

        self.ocr_engines, self.pymupdf = get_available_engines()

        if not self.ocr_engines:
            raise RuntimeError("No OCR engines available!")

        logger.info("\nInitializing OCR engines...")
        self._engine_map: Dict[str, object] = {}
        for engine in self.ocr_engines:
            success = engine.initialize()
            if success:
                self._engine_map[engine.name.lower()] = engine
            else:
                logger.warning(f"  Failed to initialize {engine.name}")

        self._primary = None
        for name in self.ENGINE_PRIORITY:
            if name in self._engine_map:
                self._primary = self._engine_map[name]
                break

        if self._primary is None:
            self._primary = self.ocr_engines[0]

        logger.info(f"\n  Primary engine: {self._primary.name}")
        logger.info(f"  Available engines: {list(self._engine_map.keys())}")

        self.stats = {
            'total_pages': 0,
            'pymupdf_success': 0,
            'ocr_fallback': 0,
            'total_lines': 0,
            'avg_confidence': 0.0
        }

        logger.info("\n" + "="*80)
        logger.info(f"Sraffa 3.0 v2 initialized — primary: {self._primary.name}")
        logger.info("="*80)

    def process_pdf(self, pdf_path: str) -> Dict:
        """
        Process a PDF file using Sraffa 3.0 methodology.

        Args:
            pdf_path: Path to PDF file

        Returns:
            Dictionary with text, confidence, and metadata
        """
        pdf_path = Path(pdf_path)

        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        logger.info(f"\nProcessing: {pdf_path.name}")

        # Phase 1: Try PyMuPDF embedded text extraction
        if self.pymupdf.is_available():
            logger.info("  [Phase 1] Attempting PyMuPDF embedded text extraction...")
            embedded_text = self.pymupdf.extract_text(str(pdf_path))

            if embedded_text:
                self.stats['pymupdf_success'] += 1
                logger.info(f"  ✓ Embedded text found ({len(embedded_text)} chars)")
                return {
                    'method': 'pymupdf_embedded',
                    'text': embedded_text,
                    'confidence': 1.0,
                    'pdf_path': str(pdf_path),
                    'timestamp': datetime.now().isoformat(),
                    'statistics': self.get_statistics()
                }

            logger.info("  ✗ No embedded text found, falling back to OCR")

        # Phase 2: Multi-Engine OCR
        self.stats['ocr_fallback'] += 1
        logger.info("  [Phase 2] Running multi-engine OCR...")

        try:
            import fitz  # PyMuPDF for rendering pages to images

            doc = fitz.open(str(pdf_path))
            all_text = []
            total_confidence = []

            for page_num in range(len(doc)):
                self.stats['total_pages'] += 1

                page_text, page_metadata = self.process_page(doc, page_num)
                all_text.append(page_text)

                if page_metadata.get('avg_confidence'):
                    total_confidence.append(page_metadata['avg_confidence'])

                logger.info(f"    Page {page_num + 1}/{len(doc)}: {len(page_text)} chars (conf: {page_metadata.get('avg_confidence', 0):.3f})")

            num_pages = len(doc)
            doc.close()

            # Combine results
            combined_text = '\n\n'.join(all_text)
            avg_conf = sum(total_confidence) / len(total_confidence) if total_confidence else 0.0

            self.stats['avg_confidence'] = avg_conf

            logger.info(f"  ✓ OCR complete: {len(combined_text)} chars, {avg_conf:.3f} avg confidence")

            return {
                'method': 'sraffa30_ocr',
                'text': combined_text,
                'confidence': avg_conf,
                'pdf_path': str(pdf_path),
                'num_pages': num_pages,
                'engine': self._primary.name,
                'timestamp': datetime.now().isoformat(),
                'statistics': self.get_statistics(),
            }

        except Exception as e:
            logger.error(f"  ✗ OCR processing failed: {e}")
            raise

    def process_page(self, doc, page_num: int) -> Tuple[str, Dict]:
        """
        Process a single PDF page using the best available OCR engine.

        Uses the highest-priority available engine (Chandra > EasyOCR > PaddleOCR >
        Tesseract). Falls back to the next engine if the primary returns empty.

        Args:
            doc: PyMuPDF document object
            page_num: Page number (0-indexed)

        Returns:
            Tuple of (page_text, metadata)
        """
        page = doc[page_num]
        pix = page.get_pixmap(dpi=300)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

        # Try engines in priority order until one succeeds
        for name in self.ENGINE_PRIORITY:
            engine = self._engine_map.get(name)
            if engine is None:
                continue

            texts, confidences = engine.ocr_image(img)
            if texts:
                page_text = '\n'.join(t for t in texts if t.strip())
                avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
                self.stats['total_lines'] += len(texts)

                return page_text, {
                    'page_num': page_num,
                    'num_lines': len(texts),
                    'avg_confidence': avg_conf,
                    'engine': engine.name,
                }

        return "", {'page_num': page_num, 'num_lines': 0, 'avg_confidence': 0.0,
                    'engine': 'none'}

    def get_statistics(self) -> Dict:
        """
        Get processing statistics.

        Returns:
            Dictionary with statistics
        """
        return {
            'total_pages': self.stats['total_pages'],
            'pymupdf_success': self.stats['pymupdf_success'],
            'ocr_fallback': self.stats['ocr_fallback'],
            'total_lines': self.stats['total_lines'],
            'avg_confidence': self.stats['avg_confidence'],
            'engines_available': len(self.ocr_engines)
        }

    def reset_statistics(self):
        """Reset processing statistics."""
        for key in self.stats:
            self.stats[key] = 0


# ==============================================================================
# CLI INTERFACE
# ==============================================================================

def main():
    """Command-line interface for Sraffa 3.0 processor."""
    import sys
    import json

    if len(sys.argv) < 2:
        print("Sraffa 3.0 OCR Processor - Canonical OCR for HDARP workflows")
        print("="*80)
        print("\nUsage: python sraffa30_processor.py PDF_FILE [OUTPUT_FILE]")
        print("\nExamples:")
        print('  python sraffa30_processor.py "document.pdf"')
        print('  python sraffa30_processor.py "document.pdf" "output.txt"')
        print('  python sraffa30_processor.py "document.pdf" "output.json"')
        sys.exit(1)

    pdf_path = sys.argv[1]
    output_path = sys.argv[2] if len(sys.argv) > 2 else None

    # Initialize processor
    processor = Sraffa30Processor()

    # Process PDF
    try:
        result = processor.process_pdf(pdf_path)

        # Display summary
        print("\n" + "="*80)
        print("PROCESSING COMPLETE")
        print("="*80)
        print(f"Method: {result['method']}")
        print(f"Confidence: {result['confidence']:.3f}")
        print(f"Text length: {len(result['text'])} characters")

        if result['method'] == 'sraffa30_ocr':
            print(f"Engine: {result.get('engine', 'unknown')}")

        # Save output
        if output_path:
            output_path = Path(output_path)

            if output_path.suffix == '.json':
                # Save as JSON
                with open(output_path, 'w', encoding='utf-8') as f:
                    json.dump(result, f, indent=2, ensure_ascii=False)
                print(f"\n✓ Saved JSON to: {output_path}")
            else:
                # Save as text
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(result['text'])
                print(f"\n✓ Saved text to: {output_path}")
        else:
            # Print text preview
            print(f"\nText Preview (first 500 chars):")
            print("-"*80)
            print(result['text'][:500])
            if len(result['text']) > 500:
                print(f"\n... ({len(result['text']) - 500} more characters)")

        print("\n" + "="*80)

    except Exception as e:
        logger.error(f"Processing failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
