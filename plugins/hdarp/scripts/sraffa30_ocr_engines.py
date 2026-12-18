#!/usr/bin/env python3
"""
Sraffa 3.0 OCR Engines - Multi-Engine Wrappers for HDARP workflows
=====================================================================

Modular OCR engine wrappers with unified interface and graceful degradation.

Engines Implemented:
1. PaddleOCR v3.3.2 (Primary) - Best accuracy, priority 3
2. EasyOCR v1.7.2 (Secondary) - Good fallback, priority 2
3. Tesseract v5+ (Tertiary) - Fast baseline, priority 1
4. PyMuPDF (Pre-check) - Embedded text extraction, instant

Architecture:
- Abstract base class for consistent interface
- Lazy initialization (on-demand engine loading)
- Graceful degradation (work with available engines)
- Consistent return format: (texts, confidences)

Canonical Location: ${CLAUDE_PLUGIN_ROOT}/scripts/sraffa30_ocr_engines.py

Author: HDARP suite maintainers
Version: 1.0.0
Date: 2025-12-22
License: MIT
"""

import logging
from abc import ABC, abstractmethod
from typing import List, Tuple, Optional
import numpy as np
from PIL import Image

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ==============================================================================
# ABSTRACT BASE CLASS
# ==============================================================================

class BaseOCREngine(ABC):
    """
    Abstract base class for OCR engines.

    All engines must implement:
    - initialize(): Load the engine (lazy initialization)
    - ocr_image(): Process an image and return (texts, confidences)
    - is_available(): Check if engine can be initialized
    """

    def __init__(self, priority: int, name: str):
        """
        Initialize base OCR engine.

        Args:
            priority: Engine priority (1=lowest, 3=highest)
            name: Engine name (e.g., "PaddleOCR")
        """
        self.priority = priority
        self.name = name
        self._engine = None
        self._initialized = False
        self._available = None  # None=unknown, True=available, False=unavailable

    @abstractmethod
    def initialize(self) -> bool:
        """
        Initialize the OCR engine (lazy loading).

        Returns:
            True if successful, False if engine unavailable
        """
        pass

    @abstractmethod
    def ocr_image(self, image: Image.Image) -> Tuple[List[str], List[float]]:
        """
        Perform OCR on an image.

        Args:
            image: PIL Image object

        Returns:
            Tuple of (texts, confidences)
            - texts: List of text strings (one per line/detection)
            - confidences: List of confidence scores (0.0-1.0)
        """
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """
        Check if this engine is available on the system.

        Returns:
            True if engine can be initialized
        """
        pass

    def __repr__(self) -> str:
        status = "initialized" if self._initialized else "not initialized"
        avail = "available" if self._available else "unavailable" if self._available is False else "unknown"
        return f"<{self.name} (priority={self.priority}, {status}, {avail})>"


# ==============================================================================
# PADDLEOCR ENGINE (PRIORITY 3 - PRIMARY)
# ==============================================================================

class PaddleOCREngine(BaseOCREngine):
    """
    PaddleOCR v3.3.2 wrapper - Primary OCR engine.

    Best overall accuracy (95-98% on clean documents).
    Handles multi-language, supports angles, and has excellent line detection.
    """

    def __init__(self):
        super().__init__(priority=3, name="PaddleOCR")

    def is_available(self) -> bool:
        """Check if PaddleOCR is installed."""
        if self._available is not None:
            return self._available

        try:
            import paddleocr
            self._available = True
            return True
        except ImportError:
            logger.warning(f"{self.name}: Not installed (pip install paddleocr)")
            self._available = False
            return False

    def initialize(self) -> bool:
        """
        Initialize PaddleOCR engine with optimal settings.

        Returns:
            True if successful, False if failed
        """
        if self._initialized:
            return True

        if not self.is_available():
            return False

        try:
            from paddleocr import PaddleOCR

            logger.info(f"[1/3] Initializing {self.name} v3.3.2...")

            # Disable MKLDNN to avoid PIR ArrayAttribute crash on CPU
            # (PaddlePaddle 3.x regression in oneDNN path)
            try:
                self._engine = PaddleOCR(lang='ru', enable_mkldnn=False)
            except Exception:
                try:
                    self._engine = PaddleOCR(lang='en', enable_mkldnn=False)
                except Exception:
                    self._engine = PaddleOCR(lang='en')

            self._initialized = True
            logger.info(f"  ✓ {self.name} ready")
            return True

        except Exception as e:
            logger.error(f"  ✗ {self.name} initialization failed: {e}")
            self._available = False
            return False

    def ocr_image(self, image: Image.Image) -> Tuple[List[str], List[float]]:
        """
        Perform OCR using PaddleOCR.

        Args:
            image: PIL Image object

        Returns:
            (texts, confidences) where texts are detected lines
        """
        if not self._initialized:
            if not self.initialize():
                return ([], [])

        try:
            # Convert PIL to numpy array
            img_array = np.array(image)

            # Run PaddleOCR — v3.x API uses predict(); v2.x used ocr(cls=True)
            texts = []
            confidences = []
            try:
                # PaddleOCR v3.x: predict() returns list of OCRResult dict-like objects
                results = self._engine.predict(img_array)
                for res in results:
                    # v3.x OCRResult: dict-like with 'rec_texts' and 'rec_scores' keys
                    if isinstance(res, dict) or hasattr(res, '__getitem__'):
                        try:
                            rec_texts = res['rec_texts']
                            rec_scores = res['rec_scores']
                            for text, score in zip(rec_texts, rec_scores):
                                if text:
                                    texts.append(text)
                                    confidences.append(float(score))
                            continue
                        except (KeyError, TypeError):
                            pass
                    # Attribute-style access fallback
                    if hasattr(res, 'rec_texts') and hasattr(res, 'rec_scores'):
                        for text, score in zip(res.rec_texts, res.rec_scores):
                            if text:
                                texts.append(text)
                                confidences.append(float(score))
            except TypeError:
                # PaddleOCR v2.x fallback: ocr() without cls keyword
                result = self._engine.ocr(img_array)
                if result and result[0]:
                    for line in result[0]:
                        text = line[1][0]
                        conf = line[1][1]
                        texts.append(text)
                        confidences.append(float(conf))

            if not texts:
                return ([], [])

            return (texts, confidences)

        except Exception as e:
            logger.error(f"{self.name} OCR failed: {e}")
            return ([], [])


# ==============================================================================
# EASYOCR ENGINE (PRIORITY 2 - SECONDARY)
# ==============================================================================

class EasyOCREngine(BaseOCREngine):
    """
    EasyOCR v1.7.2 wrapper - Secondary OCR engine.

    Good fallback with decent accuracy (90-95%).
    Faster than PaddleOCR in some cases, supports many languages.
    """

    def __init__(self):
        super().__init__(priority=2, name="EasyOCR")

    def is_available(self) -> bool:
        """Check if EasyOCR is installed."""
        if self._available is not None:
            return self._available

        try:
            import easyocr
            self._available = True
            return True
        except ImportError:
            logger.warning(f"{self.name}: Not installed (pip install easyocr)")
            self._available = False
            return False

    def initialize(self) -> bool:
        """
        Initialize EasyOCR engine.

        Returns:
            True if successful, False if failed
        """
        if self._initialized:
            return True

        if not self.is_available():
            return False

        try:
            import easyocr

            logger.info(f"[2/3] Initializing {self.name} v1.7.2...")

            use_gpu = False
            try:
                import torch
                use_gpu = torch.cuda.is_available()
            except ImportError:
                pass

            self._engine = easyocr.Reader(
                ['en', 'ru'],
                gpu=use_gpu,
                verbose=False
            )

            self._initialized = True
            logger.info(f"  ✓ {self.name} ready")
            return True

        except Exception as e:
            logger.error(f"  ✗ {self.name} initialization failed: {e}")
            self._available = False
            return False

    def ocr_image(self, image: Image.Image) -> Tuple[List[str], List[float]]:
        """
        Perform OCR using EasyOCR.

        Args:
            image: PIL Image object

        Returns:
            (texts, confidences) where texts are detected lines
        """
        if not self._initialized:
            if not self.initialize():
                return ([], [])

        try:
            # Convert PIL to numpy array
            img_array = np.array(image)

            # Run EasyOCR
            result = self._engine.readtext(img_array)

            if not result:
                return ([], [])

            # Extract texts and confidences
            texts = []
            confidences = []

            for detection in result:
                # detection is: (bbox, text, confidence)
                text = detection[1]
                conf = detection[2]
                texts.append(text)
                confidences.append(float(conf))

            return (texts, confidences)

        except Exception as e:
            logger.error(f"{self.name} OCR failed: {e}")
            return ([], [])


# ==============================================================================
# TESSERACT ENGINE (PRIORITY 1 - TERTIARY)
# ==============================================================================

class TesseractEngine(BaseOCREngine):
    """
    Tesseract v5+ wrapper - Tertiary OCR engine.

    Fast baseline with moderate accuracy (85-90%).
    Widely available, lightweight, good for simple text.
    """

    def __init__(self):
        super().__init__(priority=1, name="Tesseract")

    def is_available(self) -> bool:
        """Check if Tesseract is installed."""
        if self._available is not None:
            return self._available

        try:
            import pytesseract
            import os
            
            # Windows: Set Tesseract path if not in PATH
            if os.name == 'nt':
                tesseract_paths = [
                    os.path.join(os.environ.get('ProgramFiles', ''), 'Tesseract-OCR', 'tesseract.exe'),
                    os.path.join(os.environ.get('ProgramFiles(x86)', ''), 'Tesseract-OCR', 'tesseract.exe'),
                ]
                for path in tesseract_paths:
                    if os.path.exists(path):
                        pytesseract.pytesseract.tesseract_cmd = path
                        break
            
            # Try to get version (will fail if tesseract not installed)
            pytesseract.get_tesseract_version()
            self._available = True
            return True
        except Exception:
            logger.warning(f"{self.name}: Not installed or not in PATH")
            self._available = False
            return False

    def initialize(self) -> bool:
        """
        Initialize Tesseract engine.

        Returns:
            True if successful, False if failed
        """
        if self._initialized:
            return True

        if not self.is_available():
            return False

        try:
            import pytesseract

            logger.info(f"[3/3] Initializing {self.name} v5+...")

            # Tesseract doesn't need initialization like the others
            # We just store the module reference
            self._engine = pytesseract

            self._initialized = True
            logger.info(f"  ✓ {self.name} ready")
            return True

        except Exception as e:
            logger.error(f"  ✗ {self.name} initialization failed: {e}")
            self._available = False
            return False

    def ocr_image(self, image: Image.Image) -> Tuple[List[str], List[float]]:
        """
        Perform OCR using Tesseract.

        Args:
            image: PIL Image object

        Returns:
            (texts, confidences) where texts are detected lines
        """
        if not self._initialized:
            if not self.initialize():
                return ([], [])

        try:
            # Get detailed data (includes confidences)
            data = self._engine.image_to_data(
                image,
                output_type=self._engine.Output.DICT
            )

            # Extract line-level text and confidences
            texts = []
            confidences = []

            current_line_text = []
            current_line_confs = []
            last_line_num = -1

            for i, word_text in enumerate(data['text']):
                line_num = data['line_num'][i]
                conf = float(data['conf'][i])

                if word_text.strip():  # Skip empty words
                    if line_num != last_line_num and current_line_text:
                        # New line started, save previous line
                        combined_text = ' '.join(current_line_text)
                        avg_conf = sum(current_line_confs) / len(current_line_confs) / 100.0  # Normalize to 0-1
                        texts.append(combined_text)
                        confidences.append(avg_conf)
                        current_line_text = []
                        current_line_confs = []

                    current_line_text.append(word_text)
                    current_line_confs.append(conf)
                    last_line_num = line_num

            # Don't forget the last line
            if current_line_text:
                combined_text = ' '.join(current_line_text)
                avg_conf = sum(current_line_confs) / len(current_line_confs) / 100.0
                texts.append(combined_text)
                confidences.append(avg_conf)

            return (texts, confidences)

        except Exception as e:
            logger.error(f"{self.name} OCR failed: {e}")
            return ([], [])


# ==============================================================================
# CHANDRA OCR 2 ENGINE (PRIORITY 4 - HIGHEST ACCURACY)
# ==============================================================================

class ChandraOCREngine(BaseOCREngine):
    """
    DEPRECATED: Use chandra_engine.ChandraEngine instead.

    This class is maintained for backward compatibility with Sraffa 3.0 workflows.
    New code should import from chandra_engine.py which provides the consolidated,
    optimized Chandra 2 engine with DPI-aware rendering, image size caps, and
    language hardcoding.

    See: ${CLAUDE_PLUGIN_ROOT}/scripts/chandra_engine.py
    """

    def __init__(self):
        super().__init__(priority=4, name="Chandra")
        self._processor = None
        self._torch = None

    def is_available(self) -> bool:
        if self._available is not None:
            return self._available

        try:
            import torch
            if not torch.cuda.is_available():
                logger.warning(f"{self.name}: CUDA not available (GPU required)")
                self._available = False
                return False

            from chandra.model.hf import generate_hf
            from chandra.model.schema import BatchInputItem
            self._available = True
            return True
        except ImportError:
            logger.warning(f"{self.name}: Not installed (pip install chandra-ocr[hf] bitsandbytes)")
            self._available = False
            return False

    def initialize(self) -> bool:
        if self._initialized:
            return True

        if not self.is_available():
            return False

        try:
            import torch
            from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig

            self._torch = torch
            logger.info(f"[0/3] Initializing {self.name} OCR 2 (5B VLM)...")

            props = torch.cuda.get_device_properties(0)
            total_vram = getattr(props, 'total_memory', getattr(props, 'total_mem', 0))
            total_vram_gb = total_vram / 1024**3

            # NF4 for <=16GB (avoids CPU offloading); BF16 only for 24GB+ cards
            if total_vram_gb < 20:
                bnb_config = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_compute_dtype=torch.float16,
                    bnb_4bit_use_double_quant=True,
                )
                self._engine = AutoModelForImageTextToText.from_pretrained(
                    "datalab-to/chandra-ocr-2",
                    quantization_config=bnb_config,
                    device_map="auto",
                )
                logger.info(f"  Loaded with NF4 quantization (~3GB VRAM)")
            else:
                self._engine = AutoModelForImageTextToText.from_pretrained(
                    "datalab-to/chandra-ocr-2",
                    dtype=torch.bfloat16,
                    device_map="auto",
                )
                logger.info(f"  Loaded with BF16 precision (~10GB VRAM)")

            self._engine.eval()
            self._processor = AutoProcessor.from_pretrained("datalab-to/chandra-ocr-2")
            self._processor.tokenizer.padding_side = "left"
            self._engine.processor = self._processor

            self._initialized = True
            logger.info(f"  ✓ {self.name} ready ({total_vram_gb:.0f}GB GPU)")
            return True

        except Exception as e:
            logger.error(f"  ✗ {self.name} initialization failed: {e}")
            self._available = False
            return False

    @staticmethod
    def _strip_markup(text: str) -> str:
        """Strip HTML/markdown tags from Chandra's structured output."""
        import re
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

    def ocr_image(self, image: Image.Image) -> Tuple[List[str], List[float]]:
        if not self._initialized:
            if not self.initialize():
                return ([], [])

        try:
            from chandra.model.hf import generate_hf
            from chandra.model.schema import BatchInputItem

            img = image.convert("RGB")
            batch = [BatchInputItem(image=img, prompt_type="ocr_layout")]
            outputs = generate_hf(batch, self._engine, max_output_tokens=8192)

            if not outputs:
                return ([], [])

            output = outputs[0]
            raw_text = ""
            if hasattr(output, 'raw'):
                raw_text = output.raw
            elif hasattr(output, 'text'):
                raw_text = output.text
            else:
                raw_text = str(output)

            cleaned = self._strip_markup(raw_text)
            lines = [line for line in cleaned.split('\n') if line.strip()]
            confidences = [0.95] * len(lines)

            return (lines, confidences)

        except Exception as e:
            logger.error(f"{self.name} OCR failed: {e}")
            return ([], [])


# ==============================================================================
# PYMUPDF EXTRACTOR (PRE-CHECK - NOT OCR)
# ==============================================================================

class PyMuPDFExtractor:
    """
    PyMuPDF embedded text extractor - Pre-check before OCR.

    NOT an OCR engine! Extracts embedded text from PDFs instantly.
    100% accurate for PDFs with embedded text (most modern PDFs).
    Should always be checked first before running OCR.
    """

    def __init__(self):
        self.name = "PyMuPDF"
        self._available = None

    def is_available(self) -> bool:
        """Check if PyMuPDF (fitz) is installed."""
        if self._available is not None:
            return self._available

        try:
            import fitz
            self._available = True
            return True
        except ImportError:
            logger.warning(f"{self.name}: Not installed (pip install PyMuPDF)")
            self._available = False
            return False

    def extract_text(self, pdf_path: str) -> Optional[str]:
        """
        Extract embedded text from PDF using PyMuPDF.

        Args:
            pdf_path: Path to PDF file

        Returns:
            Extracted text if PDF has embedded text, None otherwise
        """
        if not self.is_available():
            return None

        try:
            import fitz

            doc = fitz.open(pdf_path)
            full_text = []

            for page in doc:
                text = page.get_text()
                if text and len(text.strip()) > 50:  # Meaningful text threshold
                    full_text.append(text)

            doc.close()

            if full_text:
                combined = '\n\n'.join(full_text)
                if len(combined.strip()) > 100:  # Minimum text threshold
                    return combined

            return None

        except Exception as e:
            logger.error(f"{self.name} extraction failed: {e}")
            return None

    def __repr__(self) -> str:
        avail = "available" if self._available else "unavailable" if self._available is False else "unknown"
        return f"<{self.name} ({avail})>"


# ==============================================================================
# ENGINE FACTORY
# ==============================================================================

def get_available_engines() -> Tuple[List[BaseOCREngine], PyMuPDFExtractor]:
    """
    Get all available OCR engines and PyMuPDF extractor.

    Returns:
        Tuple of (ocr_engines, pymupdf_extractor)
        OCR engines are sorted by priority (highest first)
    """
    logger.info("="*80)
    logger.info("SRAFFA 3.0 - CHECKING AVAILABLE ENGINES")
    logger.info("="*80)

    # Check PyMuPDF first (pre-check)
    pymupdf = PyMuPDFExtractor()
    if pymupdf.is_available():
        logger.info(f"✓ {pymupdf.name} available (embedded text extraction)")
    else:
        logger.warning(f"✗ {pymupdf.name} not available (embedded text extraction will be skipped)")

    # Check OCR engines (Chandra highest priority, then PaddleOCR, EasyOCR, Tesseract)
    engines = [
        ChandraOCREngine(),
        PaddleOCREngine(),
        EasyOCREngine(),
        TesseractEngine()
    ]

    available = []
    for engine in engines:
        if engine.is_available():
            available.append(engine)
            logger.info(f"✓ {engine.name} available (priority {engine.priority})")
        else:
            logger.warning(f"✗ {engine.name} not available")

    if not available:
        logger.error("ERROR: No OCR engines available! Install at least PaddleOCR.")
        logger.error("  pip install paddleocr")
    else:
        # Sort by priority (highest first)
        available.sort(key=lambda e: e.priority, reverse=True)
        logger.info(f"\n{len(available)} OCR engine(s) available")

    logger.info("="*80)

    return (available, pymupdf)


# ==============================================================================
# TESTING AND VALIDATION
# ==============================================================================

if __name__ == "__main__":
    """Test engine initialization."""
    print("\nSraffa 3.0 OCR Engines - Initialization Test")
    print("="*80)

    # Get available engines
    ocr_engines, pymupdf = get_available_engines()

    print(f"\nResults:")
    print(f"  PyMuPDF Extractor: {pymupdf}")
    print(f"  Available OCR Engines: {len(ocr_engines)}")

    for engine in ocr_engines:
        print(f"    - {engine}")

    # Try to initialize all
    print(f"\nInitializing engines...")
    for engine in ocr_engines:
        success = engine.initialize()
        status = "✓" if success else "✗"
        print(f"  {status} {engine.name}: {'Initialized' if success else 'Failed'}")

    print("\n" + "="*80)
    print("Test complete. All available engines are ready for consensus processing.")
