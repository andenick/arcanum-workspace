#!/usr/bin/env python3
"""
Versatile PDF Splitter Orchestrator for HDARP workflows
===========================================================

Intelligent, density-aware PDF chunking that actually honors size constraints.

Key Features:
- Density assessment (text-heavy vs image-heavy PDFs)
- Adaptive chunking strategy (SIZE-FIRST vs PAGE-FIRST)
- Actual file size verification (not estimates)
- Accepts single pages >1MB with warning
- HDARP v6.0 compatible output structure
- Enhanced manifest with density metrics
- Configurable manifest version and chunk digit padding

Canonical Location: ${CLAUDE_PLUGIN_ROOT}/scripts/pdf_splitter_orchestrator.py

Author: HDARP suite maintainers
Version: 2.0.0
Date: 2026-04-27
License: MIT
"""

import os
import sys
import json
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
from PyPDF2 import PdfReader, PdfWriter


# ==============================================================================
# DATA CLASSES
# ==============================================================================

@dataclass
class PDFDensityReport:
    """PDF density assessment results."""
    total_pages: int
    total_size_mb: float
    avg_density: float  # MB per page
    density_category: str  # "LOW", "MEDIUM", "HIGH"
    recommended_strategy: str  # "PAGE_FIRST", "SIZE_FIRST"
    estimated_chunks: int

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)


@dataclass
class ChunkInfo:
    """Individual chunk metadata."""
    chunk_num: int
    file_path: str
    start_page: int
    end_page: int
    page_count: int
    size_mb: float  # Actual measured size
    density: float  # Actual density of this chunk
    status: str  # "OK", "OVERSIZED_SINGLE_PAGE", "WARNING"

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)


@dataclass
class ChunkingResult:
    """Complete chunking operation results."""
    success: bool
    source_pdf: str
    source_size_mb: float
    density_report: PDFDensityReport
    chunks: List[ChunkInfo]
    manifest_path: Optional[str]
    warnings: List[str]
    error_message: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return {
            'success': self.success,
            'source_pdf': self.source_pdf,
            'source_size_mb': self.source_size_mb,
            'density_report': self.density_report.to_dict(),
            'chunks': [chunk.to_dict() for chunk in self.chunks],
            'manifest_path': self.manifest_path,
            'warnings': self.warnings,
            'error_message': self.error_message
        }


# ==============================================================================
# PDF SPLITTER ORCHESTRATOR CLASS
# ==============================================================================

class PDFSplitterOrchestrator:
    """
    Versatile PDF splitter with density-aware adaptive chunking.

    This orchestrator intelligently chunks PDFs based on actual density,
    measuring real file sizes and adapting strategy as needed.

    Usage:
        orchestrator = PDFSplitterOrchestrator(max_chunk_size_mb=1.0, max_chunk_pages=10)
        result = orchestrator.chunk_pdf_intelligent("input.pdf", "output/")
    """

    # Density thresholds
    LOW_DENSITY_THRESHOLD = 0.05  # MB/page - text-heavy PDFs
    HIGH_DENSITY_THRESHOLD = 0.10  # MB/page - image-heavy PDFs

    def __init__(self,
                 max_chunk_size_mb: float = 1.0,
                 max_chunk_pages: int = 10,
                 create_manifest: bool = True,
                 verbose: bool = True,
                 manifest_version: str = "6.0",
                 chunk_digits: int = 3):
        """
        Initialize PDF Splitter Orchestrator.

        Args:
            max_chunk_size_mb: Maximum chunk size in MB (default: 1.0)
            max_chunk_pages: Maximum pages per chunk (default: 10)
            create_manifest: Whether to create manifest.json (default: True)
            verbose: Print progress messages (default: True)
            manifest_version: HDARP version string written to manifest (default: "6.0")
            chunk_digits: Zero-pad width for chunk numbering (default: 3, e.g. chunk_001.pdf)
        """
        self.max_chunk_size_mb = max_chunk_size_mb
        self.max_chunk_pages = max_chunk_pages
        self.create_manifest = create_manifest
        self.verbose = verbose
        self.manifest_version = manifest_version
        self.chunk_digits = chunk_digits

    def _log(self, message: str):
        """Print message if verbose mode enabled."""
        if self.verbose:
            print(message)

    def _get_file_size_mb(self, filepath: str) -> float:
        """Get file size in MB."""
        size_bytes = os.path.getsize(filepath)
        return size_bytes / (1024 * 1024)

    def assess_pdf_density(self, pdf_path: str) -> PDFDensityReport:
        """
        Phase 1: Assess PDF density and recommend chunking strategy.

        Args:
            pdf_path: Path to PDF file

        Returns:
            PDFDensityReport with density metrics and strategy recommendation
        """
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        # Get PDF metrics
        reader = PdfReader(pdf_path)
        total_pages = len(reader.pages)
        total_size_mb = self._get_file_size_mb(pdf_path)

        # Calculate density
        avg_density = total_size_mb / total_pages if total_pages > 0 else 0

        # Categorize density
        if avg_density < self.LOW_DENSITY_THRESHOLD:
            density_category = "LOW"
            recommended_strategy = "PAGE_FIRST"
        elif avg_density < self.HIGH_DENSITY_THRESHOLD:
            density_category = "MEDIUM"
            recommended_strategy = "SIZE_FIRST"
        else:
            density_category = "HIGH"
            recommended_strategy = "SIZE_FIRST"

        # Estimate chunks needed
        if recommended_strategy == "PAGE_FIRST":
            estimated_chunks = (total_pages + self.max_chunk_pages - 1) // self.max_chunk_pages
        else:
            # Estimate based on density
            pages_per_chunk = min(
                self.max_chunk_pages,
                max(1, int(self.max_chunk_size_mb / avg_density * 0.9))  # 90% safety margin, at least 1
            )
            estimated_chunks = (total_pages + pages_per_chunk - 1) // pages_per_chunk

        return PDFDensityReport(
            total_pages=total_pages,
            total_size_mb=total_size_mb,
            avg_density=avg_density,
            density_category=density_category,
            recommended_strategy=recommended_strategy,
            estimated_chunks=estimated_chunks
        )

    def _create_chunk(self,
                      reader: PdfReader,
                      start_page: int,
                      num_pages: int,
                      output_path: str) -> Tuple[float, int]:
        """
        Create a single PDF chunk and return its size.

        Args:
            reader: PdfReader object
            start_page: Starting page index (0-based)
            num_pages: Number of pages to include
            output_path: Path to write chunk

        Returns:
            Tuple of (size_mb, actual_pages_written)
        """
        writer = PdfWriter()
        total_pages = len(reader.pages)
        actual_pages = min(num_pages, total_pages - start_page)

        for i in range(actual_pages):
            page_idx = start_page + i
            if page_idx < total_pages:
                writer.add_page(reader.pages[page_idx])

        # Write to file
        with open(output_path, 'wb') as f:
            writer.write(f)

        # Measure actual size
        size_mb = self._get_file_size_mb(output_path)

        return size_mb, actual_pages

    def _chunk_with_retry(self,
                          reader: PdfReader,
                          start_page: int,
                          target_pages: int,
                          output_dir: str,
                          base_name: str,
                          chunk_num: int) -> Optional[ChunkInfo]:
        """
        Try to create a chunk, retrying with fewer pages if size exceeds limit.

        Retry sequence: target_pages → target/2 → 3 → 2 → 1 (single page)

        Args:
            reader: PdfReader object
            start_page: Starting page index
            target_pages: Initial pages to try
            output_dir: Output directory
            base_name: Base filename
            chunk_num: Chunk number

        Returns:
            ChunkInfo if successful, None if failed
        """
        total_pages = len(reader.pages)
        remaining_pages = total_pages - start_page

        # Don't try more pages than available
        target_pages = min(target_pages, remaining_pages)

        # Retry sequence
        page_attempts = [target_pages]
        if target_pages > 5:
            page_attempts.append(target_pages // 2)
        if target_pages > 3:
            page_attempts.append(3)
        if target_pages > 2:
            page_attempts.append(2)
        page_attempts.append(1)  # Always try single page last

        for attempt_pages in page_attempts:
            if attempt_pages > remaining_pages:
                continue

            # Create chunk
            chunk_path = os.path.join(output_dir, f"{base_name}_chunk_{chunk_num:0{self.chunk_digits}d}.pdf")
            size_mb, actual_pages = self._create_chunk(reader, start_page, attempt_pages, chunk_path)

            # Check if acceptable
            status = "OK"
            if size_mb <= self.max_chunk_size_mb:
                # Success!
                density = size_mb / actual_pages if actual_pages > 0 else 0
                self._log(f"  Created chunk {chunk_num}: {size_mb:.2f} MB, {actual_pages} pages (density: {density:.3f} MB/page)")

                return ChunkInfo(
                    chunk_num=chunk_num,
                    file_path=chunk_path,
                    start_page=start_page + 1,  # 1-based for display
                    end_page=start_page + actual_pages,  # 1-based
                    page_count=actual_pages,
                    size_mb=round(size_mb, 3),
                    density=round(density, 3),
                    status=status
                )
            elif actual_pages == 1:
                # Single page exceeds limit - accept with warning
                density = size_mb
                status = "OVERSIZED_SINGLE_PAGE"
                self._log(f"  ⚠️  Created chunk {chunk_num}: {size_mb:.2f} MB, 1 page (OVERSIZED - single page accepted)")

                return ChunkInfo(
                    chunk_num=chunk_num,
                    file_path=chunk_path,
                    start_page=start_page + 1,
                    end_page=start_page + 1,
                    page_count=1,
                    size_mb=round(size_mb, 3),
                    density=round(density, 3),
                    status=status
                )
            else:
                # Too large, delete and try fewer pages
                os.remove(chunk_path)
                continue

        # Failed to create acceptable chunk
        return None

    def chunk_pdf_intelligent(self,
                             pdf_path: str,
                             output_dir: str,
                             document_name: Optional[str] = None) -> ChunkingResult:
        """
        Phase 2: Execute adaptive chunking with intelligent strategy selection.

        Args:
            pdf_path: Path to input PDF
            output_dir: Directory to save chunks
            document_name: Optional document name for manifest

        Returns:
            ChunkingResult with all chunks and metadata
        """
        warnings = []

        try:
            # Create output directory
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            chunks_dir = os.path.join(output_dir, "chunks")
            Path(chunks_dir).mkdir(parents=True, exist_ok=True)

            # Get base name
            base_name = document_name or Path(pdf_path).stem

            # Phase 1: Density assessment
            self._log(f"\n{'='*70}")
            self._log(f"PDF SPLITTER ORCHESTRATOR - Intelligent Chunking")
            self._log(f"{'='*70}\n")
            self._log(f"Input PDF: {pdf_path}")

            density_report = self.assess_pdf_density(pdf_path)

            self._log(f"\nDensity Assessment:")
            self._log(f"  Total pages: {density_report.total_pages}")
            self._log(f"  Total size: {density_report.total_size_mb:.2f} MB")
            self._log(f"  Avg density: {density_report.avg_density:.4f} MB/page")
            self._log(f"  Category: {density_report.density_category}")
            self._log(f"  Strategy: {density_report.recommended_strategy}")
            self._log(f"  Estimated chunks: {density_report.estimated_chunks}\n")

            # Phase 2: Adaptive chunking
            reader = PdfReader(pdf_path)
            total_pages = density_report.total_pages
            chunks: List[ChunkInfo] = []
            current_page = 0
            chunk_num = 1

            self._log(f"Starting adaptive chunking...")
            self._log(f"Max chunk size: {self.max_chunk_size_mb} MB")
            self._log(f"Max chunk pages: {self.max_chunk_pages}\n")

            while current_page < total_pages:
                remaining_pages = total_pages - current_page

                # Determine target pages for this chunk
                if density_report.recommended_strategy == "PAGE_FIRST":
                    target_pages = min(self.max_chunk_pages, remaining_pages)
                else:
                    # SIZE-FIRST: estimate safe page count from density
                    safe_pages = int(self.max_chunk_size_mb / density_report.avg_density * 0.9)
                    target_pages = min(safe_pages, self.max_chunk_pages, remaining_pages)
                    target_pages = max(1, target_pages)  # At least 1 page

                # Create chunk with retry logic
                chunk_info = self._chunk_with_retry(
                    reader, current_page, target_pages,
                    chunks_dir, base_name, chunk_num
                )

                if chunk_info is None:
                    # Shouldn't happen with retry logic, but handle it
                    error_msg = f"Failed to create chunk {chunk_num} starting at page {current_page + 1}"
                    self._log(f"  ERROR: {error_msg}")
                    warnings.append(error_msg)
                    break

                # Add warning if oversized single page
                if chunk_info.status == "OVERSIZED_SINGLE_PAGE":
                    warning = f"Page {chunk_info.start_page}: {chunk_info.size_mb:.2f}MB (single page exceeds {self.max_chunk_size_mb}MB limit - accepted for processing)"
                    warnings.append(warning)

                chunks.append(chunk_info)
                current_page += chunk_info.page_count
                chunk_num += 1

            # Phase 3: Generate manifest
            manifest_path = None
            if self.create_manifest and chunks:
                manifest_path = self.generate_manifest(
                    pdf_path=pdf_path,
                    output_dir=output_dir,
                    base_name=base_name,
                    density_report=density_report,
                    chunks=chunks,
                    warnings=warnings
                )

            # Summary
            self._log(f"\n{'='*70}")
            self._log(f"Chunking Complete!")
            self._log(f"{'='*70}")
            self._log(f"  Total chunks created: {len(chunks)}")
            self._log(f"  Output directory: {chunks_dir}")
            if warnings:
                self._log(f"  Warnings: {len(warnings)}")
                for warning in warnings:
                    self._log(f"    - {warning}")
            if manifest_path:
                self._log(f"  Manifest: {manifest_path}")
            self._log(f"{'='*70}\n")

            return ChunkingResult(
                success=True,
                source_pdf=pdf_path,
                source_size_mb=density_report.total_size_mb,
                density_report=density_report,
                chunks=chunks,
                manifest_path=manifest_path,
                warnings=warnings
            )

        except Exception as e:
            error_msg = f"Chunking failed: {str(e)}"
            self._log(f"\nERROR: {error_msg}\n")
            return ChunkingResult(
                success=False,
                source_pdf=pdf_path,
                source_size_mb=0,
                density_report=PDFDensityReport(0, 0, 0, "ERROR", "NONE", 0),
                chunks=[],
                manifest_path=None,
                warnings=[],
                error_message=error_msg
            )

    def generate_manifest(self,
                         pdf_path: str,
                         output_dir: str,
                         base_name: str,
                         density_report: PDFDensityReport,
                         chunks: List[ChunkInfo],
                         warnings: List[str]) -> str:
        """
        Generate HDARP manifest with density metrics.

        Args:
            pdf_path: Source PDF path
            output_dir: Output directory
            base_name: Document base name
            density_report: Density assessment results
            chunks: List of created chunks
            warnings: List of warnings

        Returns:
            Path to generated manifest.json
        """
        manifest = {
            "document_name": base_name,
            "source_pdf": pdf_path,
            "source_size_mb": round(density_report.total_size_mb, 2),
            "total_pages": density_report.total_pages,
            "preparation_date": datetime.now().isoformat(),
            "chunks_created": len(chunks),
            "max_chunk_size_mb": self.max_chunk_size_mb,
            "max_chunk_pages": self.max_chunk_pages,
            "hdarp_version": self.manifest_version,
            "chunk_numbering": f"{self.chunk_digits}-digit",
            "processing_status": "READY",
            "ready_for_processing": True,

            # NEW: Density metrics
            "avg_density_mb_per_page": round(density_report.avg_density, 4),
            "density_category": density_report.density_category,
            "strategy_used": density_report.recommended_strategy,
            "estimated_chunks": density_report.estimated_chunks,

            # Chunks
            "chunks": [chunk.to_dict() for chunk in chunks],

            # Warnings
            "warnings": warnings
        }

        # Write manifest
        manifest_path = os.path.join(output_dir, "manifest.json")
        with open(manifest_path, 'w') as f:
            json.dump(manifest, f, indent=2)

        return manifest_path


# ==============================================================================
# HDARP v6.0 Recovery Primitive: bisect_chunk
# ==============================================================================

def bisect_chunk(chunk_pdf_path: str, *, reason: str = "content_filter") -> List[str]:
    """Split one chunk PDF into two halves at the midpoint page.

    HDARP v6.0 L1 recovery primitive for content_filter and timeout failures.
    The new chunks are written next to the original (e.g. chunk_005.pdf →
    chunk_005_a.pdf + chunk_005_b.pdf). The doc's manifest.json gets a
    bisection_history entry.

    Recursive: bisecting chunk_005_a.pdf produces chunk_005_aa.pdf and
    chunk_005_ab.pdf, supporting repeated bisection on the same content region.

    Args:
        chunk_pdf_path: absolute path to the chunk PDF (e.g.
            '<project>/Technical/HDARP_Processing/<doc_id>/chunks/chunk_005.pdf')
        reason: free-form reason string (recorded in manifest history)

    Returns:
        List of absolute paths to the two new chunk PDFs.

    Raises:
        FileNotFoundError: chunk_pdf_path doesn't exist
        ValueError: chunk has fewer than 2 pages (cannot bisect)
    """
    chunk_path = Path(chunk_pdf_path)
    if not chunk_path.exists():
        raise FileNotFoundError(f"Chunk not found: {chunk_pdf_path}")

    reader = PdfReader(str(chunk_path))
    n_pages = len(reader.pages)
    if n_pages < 2:
        raise ValueError(f"Cannot bisect a {n_pages}-page chunk (need >= 2)")

    midpoint = n_pages // 2  # left = pages [0, midpoint), right = pages [midpoint, n_pages)

    # Derive child names: chunk_005.pdf -> chunk_005_a.pdf / chunk_005_b.pdf
    # chunk_005_a.pdf -> chunk_005_aa.pdf / chunk_005_ab.pdf
    stem = chunk_path.stem
    suffix = chunk_path.suffix  # ".pdf"
    parent = chunk_path.parent

    # If stem already ends with _<letters>, append a letter; otherwise add _a / _b
    import re as _re
    m = _re.match(r"^(.*?)(_([a-z]+))?$", stem)
    base = m.group(1)
    existing_letters = m.group(3) or ""
    a_path = parent / f"{base}_{existing_letters}a{suffix}"
    b_path = parent / f"{base}_{existing_letters}b{suffix}"

    # Write left half
    w_a = PdfWriter()
    for i in range(midpoint):
        w_a.add_page(reader.pages[i])
    with open(a_path, "wb") as f:
        w_a.write(f)

    # Write right half
    w_b = PdfWriter()
    for i in range(midpoint, n_pages):
        w_b.add_page(reader.pages[i])
    with open(b_path, "wb") as f:
        w_b.write(f)

    # Update manifest's bisection_history
    # Manifest is at <doc_dir>/manifest.json; chunks are at <doc_dir>/chunks/*.pdf
    doc_dir = parent.parent if parent.name == "chunks" else parent
    manifest_path = doc_dir / "manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            history_entry = {
                "original_chunk": chunk_path.name,
                "child_chunks": [a_path.name, b_path.name],
                "original_pages": n_pages,
                "split_at_page": midpoint,
                "reason": reason,
                "bisected_at": datetime.utcnow().isoformat() + "Z",
            }
            manifest.setdefault("bisection_history", []).append(history_entry)
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            # Don't fail the bisection if manifest is unreadable; the children exist
            pass

    return [str(a_path), str(b_path)]


# ==============================================================================
# CLI INTERFACE
# ==============================================================================

def main():
    """Command-line interface for PDF Splitter Orchestrator."""
    if len(sys.argv) < 3:
        print("Versatile PDF Splitter Orchestrator")
        print("=" * 70)
        print("\nUsage: python pdf_splitter_orchestrator.py INPUT_PDF OUTPUT_DIR [OPTIONS]")
        print("\nOptions:")
        print("  --max-size-mb MB     Maximum chunk size in MB (default: 1.0)")
        print("  --max-pages N        Maximum pages per chunk (default: 10)")
        print("  --no-manifest        Don't create manifest.json")
        print("  --quiet              Suppress progress messages")
        print("  --manifest-version V HDARP version for manifest (default: 6.0)")
        print("  --chunk-digits N     Zero-pad width for chunk numbers (default: 3)")
        print("\nExamples:")
        print('  python pdf_splitter_orchestrator.py "input.pdf" "output/"')
        print('  python pdf_splitter_orchestrator.py "input.pdf" "output/" --max-size-mb 0.8')
        print('  python pdf_splitter_orchestrator.py "input.pdf" "output/" --max-pages 15')
        sys.exit(1)

    # Parse arguments
    input_pdf = sys.argv[1]
    output_dir = sys.argv[2]

    # Parse options
    max_size_mb = 1.0
    max_pages = 10
    create_manifest = True
    verbose = True
    manifest_version = "6.0"
    chunk_digits = 3

    i = 3
    while i < len(sys.argv):
        if sys.argv[i] == '--max-size-mb' and i + 1 < len(sys.argv):
            max_size_mb = float(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] == '--max-pages' and i + 1 < len(sys.argv):
            max_pages = int(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] == '--manifest-version' and i + 1 < len(sys.argv):
            manifest_version = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == '--chunk-digits' and i + 1 < len(sys.argv):
            chunk_digits = int(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] == '--no-manifest':
            create_manifest = False
            i += 1
        elif sys.argv[i] == '--quiet':
            verbose = False
            i += 1
        else:
            print(f"Unknown option: {sys.argv[i]}")
            sys.exit(1)

    # Check input file
    if not os.path.exists(input_pdf):
        print(f"ERROR: Input file not found: {input_pdf}")
        sys.exit(1)

    # Run orchestrator
    orchestrator = PDFSplitterOrchestrator(
        max_chunk_size_mb=max_size_mb,
        max_chunk_pages=max_pages,
        create_manifest=create_manifest,
        verbose=verbose,
        manifest_version=manifest_version,
        chunk_digits=chunk_digits
    )

    result = orchestrator.chunk_pdf_intelligent(input_pdf, output_dir)

    # Exit with appropriate code
    sys.exit(0 if result.success else 1)


if __name__ == "__main__":
    main()
