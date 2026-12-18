#!/usr/bin/env python3
"""
validate_epr.py - EPR (Extension Provenance Record) Validation Module

Part of the Anu Review tool suite.
Validates EPR files for completeness and compliance with Anu Extension Standard v1.0.
"""

import os
import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field

# v5.3 repair: the status is ONE labelled enum value, never a
# substring search across prose, and faithfulness is reported on its own axis.
STATUS_ENUM = ("CERTIFIED WITH NOTES", "NOT CERTIFIED", "CERTIFIED")  # longest/negative first
FAITHFULNESS_ACQUISITION_THRESHOLD = 0.50  # D13: EPRs below 50% are flagged for data acquisition

_STATUS_VALUE = r"(CERTIFIED WITH NOTES|NOT CERTIFIED|CERTIFIED)"
# `| Certification | NOT CERTIFIED |`, `| **Certification Status** | **CERTIFIED** |`,
# `Certification Status: CERTIFIED WITH NOTES`
_STATUS_LABELLED = re.compile(
    r"^\|?\s*\**\s*(?i:Certification(?:\s+Status)?)\s*\**\s*[:|]\s*\**\s*" + _STATUS_VALUE +
    r"\**(?:\s*\([^)]*\))?\s*\**\s*\|?\s*$"
)  # label is case-insensitive; the VALUE must be the exact upper-case enum string
# a line that is nothing but the enum value (legacy bare form), e.g. `NOT CERTIFIED`
_STATUS_BARE = re.compile(r"^[\s#>*_`-]*" + _STATUS_VALUE + r"[\s*_`.]*$")
_FAITH_LABELLED = re.compile(
    r"^\|?\s*\**\s*Faithfulness(?:\s+Score)?\s*\**\s*[:|]\s*\**\s*(\d+(?:\.\d+)?)\s*%"
)


@dataclass
class EPRValidationResult:
    """Result of validating a single EPR file.

    ``score`` is DOCUMENT COMPLETENESS only (sections and fields present).  The
    declared faithfulness is a separate axis: see ``faithfulness_score`` and
    ``faithfulness_flag``.  A 0% faithfulness record is complete as a document and
    flagged as a data-acquisition gap; it is never "the same" as a 100% record.
    """
    series_id: str
    file_exists: bool
    agent_understanding: bool
    book_context: bool
    original_methodology: bool
    current_methodology: bool
    methodology_changes: bool
    transition_analysis: bool
    faithfulness_score: Optional[float]
    certification_status: Optional[str]
    score: float
    issues: List[str]
    faithfulness_flag: Optional[str] = None  # set when faithfulness < 50% (D13 acquisition flag)
    status_error: Optional[str] = None       # set when the status field is conflicting
    faithfulness_error: Optional[str] = None  # set when the value is conflicting / out of range


def parse_faithfulness(content: str) -> Tuple[Optional[float], Optional[str]]:
    """Return (fraction 0..1 or None, error or None).  Only labelled fields count."""
    values = []
    for raw in content.splitlines():
        m = _FAITH_LABELLED.match(raw.strip())
        if m:
            values.append(float(m.group(1)))
    if not values:
        return None, None
    if len(set(values)) > 1:
        return None, f"conflicting faithfulness values {sorted(set(values))}"
    v = values[0]
    if v < 0 or v > 100:
        return None, f"faithfulness {v:g}% is outside the 0-100 range"
    return v / 100.0, None


def extract_faithfulness_score(content: str) -> Optional[float]:
    """Extract the declared faithfulness (fraction 0..1) from a labelled field."""
    return parse_faithfulness(content)[0]


def parse_certification_status(content: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (status or None, error or None).

    Exactly one value of the enum CERTIFIED / CERTIFIED WITH NOTES / NOT CERTIFIED,
    taken from a labelled field (table row or `Label: value`) or a line consisting
    solely of the value.  A prose mention never counts.  Conflicting values are
    rejected, not resolved.
    """
    found = []
    for raw in content.splitlines():
        line = raw.strip()
        m = _STATUS_LABELLED.match(line) or _STATUS_BARE.match(line)
        if m:
            found.append(m.group(1))
    if not found:
        return None, None
    distinct = sorted(set(found))
    if len(distinct) > 1:
        return None, f"conflicting certification status values {distinct}"
    return distinct[0], None


def extract_certification_status(content: str) -> Optional[str]:
    """Extract the certification status as one exact enum value, or None."""
    return parse_certification_status(content)[0]


def validate_epr_file(epr_path: Path) -> EPRValidationResult:
    """
    Validate a single EPR file for completeness.
    
    Args:
        epr_path: Path to the EPR markdown file
        
    Returns:
        EPRValidationResult with scores and issues
    """
    series_id = epr_path.stem.replace("_EPR", "")
    issues = []
    
    # Check file existence
    if not epr_path.exists():
        return EPRValidationResult(
            series_id=series_id,
            file_exists=False,
            agent_understanding=False,
            book_context=False,
            original_methodology=False,
            current_methodology=False,
            methodology_changes=False,
            transition_analysis=False,
            faithfulness_score=None,
            certification_status=None,
            score=0.0,
            issues=["EPR file does not exist"]
        )
    
    # Read file content
    try:
        content = epr_path.read_text(encoding='utf-8')
    except Exception as e:
        return EPRValidationResult(
            series_id=series_id,
            file_exists=True,
            agent_understanding=False,
            book_context=False,
            original_methodology=False,
            current_methodology=False,
            methodology_changes=False,
            transition_analysis=False,
            faithfulness_score=None,
            certification_status=None,
            score=0.0,
            issues=[f"Error reading file: {e}"]
        )
    
    # Check for required sections
    agent_understanding = bool(re.search(
        r"##\s*(Agent Understanding|Understanding Statement)|I understand",
        content, re.IGNORECASE
    ))
    if not agent_understanding:
        issues.append("Missing agent understanding statement")
    
    book_context = bool(re.search(
        r"##\s*Book Context|>\s*[\"'].+[\"']|Author.*quote",
        content, re.IGNORECASE
    ))
    if not book_context:
        issues.append("Missing book context with quotes")
    
    original_methodology = bool(re.search(
        r"##\s*Original Methodology|original.*method|Author.*construct",
        content, re.IGNORECASE
    ))
    if not original_methodology:
        issues.append("Missing original methodology documentation")
    
    current_methodology = bool(re.search(
        r"##\s*Current Methodology|current.*method|extension.*method",
        content, re.IGNORECASE
    ))
    if not current_methodology:
        issues.append("Missing current methodology documentation")
    
    methodology_changes = bool(re.search(
        r"##\s*(Methodology Changes|Changes Assessment)|change.*methodology",
        content, re.IGNORECASE
    ))
    if not methodology_changes:
        issues.append("Missing methodology changes assessment")
    
    transition_analysis = bool(re.search(
        r"##\s*Transition|splice|connection.*ratio|overlap",
        content, re.IGNORECASE
    ))
    if not transition_analysis:
        issues.append("Missing transition analysis")
    
    # Extract scores
    faithfulness_score, faithfulness_error = parse_faithfulness(content)
    certification_status, status_error = parse_certification_status(content)

    if faithfulness_error:
        issues.append(f"Invalid faithfulness field: {faithfulness_error}")
    elif faithfulness_score is None:
        issues.append("No faithfulness score found")
    if status_error:
        issues.append(f"Invalid certification status: {status_error}")
    elif certification_status is None:
        issues.append("No certification status found")

    # D13: faithfulness below 50% is flagged for data acquisition, independently of
    # how complete the document is.
    faithfulness_flag = None
    if faithfulness_score is not None and faithfulness_score < FAITHFULNESS_ACQUISITION_THRESHOLD:
        faithfulness_flag = (
            f"faithfulness {faithfulness_score:.0%} < 50%: flag for data acquisition (D13)"
        )
        issues.append(f"FLAG: {faithfulness_flag}")

    # Calculate score (weighted)
    score_items = [
        (agent_understanding, 0.15),
        (book_context, 0.15),
        (original_methodology, 0.15),
        (current_methodology, 0.15),
        (methodology_changes, 0.10),
        (transition_analysis, 0.15),
        (faithfulness_score is not None, 0.10),
        (certification_status is not None, 0.05),
    ]
    score = sum(weight for present, weight in score_items if present)
    
    return EPRValidationResult(
        series_id=series_id,
        file_exists=True,
        agent_understanding=agent_understanding,
        book_context=book_context,
        original_methodology=original_methodology,
        current_methodology=current_methodology,
        methodology_changes=methodology_changes,
        transition_analysis=transition_analysis,
        faithfulness_score=faithfulness_score,
        certification_status=certification_status,
        score=score,
        issues=issues,
        faithfulness_flag=faithfulness_flag,
        status_error=status_error,
        faithfulness_error=faithfulness_error,
    )


def validate_chapter_eprs(
    docs_dir: Path,
    series_ids: List[str],
    extended_series: Optional[List[str]] = None
) -> Tuple[float, List[EPRValidationResult]]:
    """
    Validate all EPR files for a chapter.
    
    Args:
        docs_dir: Path to docs/series directory
        series_ids: List of all series IDs in chapter
        extended_series: List of series that should have EPRs (if None, checks all)
        
    Returns:
        Tuple of (overall_score, list of individual results)
    """
    # If extended_series not specified, check all
    check_series = extended_series if extended_series else series_ids
    
    results = []
    for series_id in check_series:
        epr_path = docs_dir / f"{series_id}_EPR.md"
        result = validate_epr_file(epr_path)
        results.append(result)
    
    # Calculate overall score
    if not results:
        return 1.0, results  # No EPRs needed = 100%
    
    # Only count existing files for score
    existing_results = [r for r in results if r.file_exists]
    if not existing_results:
        # Count existence rate
        return len([r for r in results if r.file_exists]) / len(results), results
    
    total_score = sum(r.score for r in existing_results) / len(existing_results)
    existence_rate = len(existing_results) / len(results)
    
    # Weight: 60% completeness of existing, 40% existence rate
    return (total_score * 0.6) + (existence_rate * 0.4), results


def format_epr_report(results: List[EPRValidationResult]) -> str:
    """Format EPR validation results as a report section."""
    lines = ["## EPR Completeness Analysis\n"]
    
    # Summary table
    lines.append("| Series | Exists | Agent | Context | Orig Method | Curr Method | Changes | Transition | Faith. | Status |")
    lines.append("|--------|--------|-------|---------|-------------|-------------|---------|------------|--------|--------|")
    
    for r in results:
        check = lambda x: "✓" if x else "✗"
        faith = f"{r.faithfulness_score:.0%}" if r.faithfulness_score is not None else "N/A"
        if r.faithfulness_flag:
            faith += " (FLAG)"
        status = r.certification_status if r.certification_status else "N/A"
        lines.append(
            f"| {r.series_id} | {check(r.file_exists)} | {check(r.agent_understanding)} | "
            f"{check(r.book_context)} | {check(r.original_methodology)} | "
            f"{check(r.current_methodology)} | {check(r.methodology_changes)} | "
            f"{check(r.transition_analysis)} | {faith} | {status} |"
        )
    
    # Issues section
    all_issues = [(r.series_id, issue) for r in results for issue in r.issues if r.file_exists]
    if all_issues:
        lines.append("\n### Issues Found\n")
        for series_id, issue in all_issues:
            lines.append(f"- **{series_id}**: {issue}")
    
    # Missing EPRs
    missing = [r.series_id for r in results if not r.file_exists]
    if missing:
        lines.append(f"\n### Missing EPR Files\n")
        lines.append(f"The following series do not have EPR files: {', '.join(missing)}")
    
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 3:
        print("Usage: validate_epr.py <docs_dir> <series_id1> [series_id2] ...")
        sys.exit(1)
    
    docs_dir = Path(sys.argv[1])
    series_ids = sys.argv[2:]
    
    score, results = validate_chapter_eprs(docs_dir, series_ids)
    print(f"\nOverall EPR Score: {score:.0%}")
    print(format_epr_report(results))
