#!/usr/bin/env python3
"""
generate_report.py - Anu Review Report Generator

Part of the Anu Review tool suite.
Generates formatted markdown reports from review results.
"""

import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Any
from datetime import datetime


def generate_review_report(
    chapter_num: int,
    chapter_title: str,
    series_ids: List[str],
    dimensions: Dict[str, Any],
    overall_score: float,
    certification_level: str,
    gaps: List[str],
    action_items: List[tuple],
    d13: Optional[Dict[str, Any]] = None,
    d14: Optional[Dict[str, Any]] = None,
    blockers: Optional[List[str]] = None,
    unverified: Optional[List[str]] = None,
    external_distribution: Optional[str] = None,
    reasons: Optional[List[str]] = None,
) -> str:
    """
    Generate a complete Anu Review report in markdown format.

    Args:
        chapter_num: Chapter number
        chapter_title: Chapter title
        series_ids: List of series IDs
        dimensions: Dictionary of dimension scores
        overall_score: Overall integration score
        certification_level: Certification level
        gaps: List of identified gaps
        action_items: List of (priority, action) tuples
        d13, d14, blockers, unverified, external_distribution, reasons:
            optional gate results from run_review (v5.3); when given they are reported.

    Returns:
        Formatted markdown report string
    """

    report_lines = []

    # Header
    report_lines.append(f"# Anu Review Report: Chapter {chapter_num}")
    report_lines.append(f"\n**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    report_lines.append(f"\n**Tool:** Anu Review contract v5.3 (report generator)")
    report_lines.append("")
    
    # Quick Reference
    report_lines.append("## Quick Reference\n")
    report_lines.append("| Metric | Value |")
    report_lines.append("|--------|-------|")
    report_lines.append(f"| Chapter | {chapter_num} |")
    report_lines.append(f"| Title | {chapter_title or 'N/A'} |")
    report_lines.append(f"| Series Count | {len(series_ids)} |")
    report_lines.append(f"| Series Range | {series_ids[0] if series_ids else 'N/A'} - {series_ids[-1] if series_ids else 'N/A'} |")
    n_unverified = len(unverified or [d for d in dimensions.values() if getattr(d, "score", 0) is None])
    score_label = f"{overall_score:.0%}" + (" (provisional)" if n_unverified else "")
    report_lines.append(f"| Integration Score | **{score_label}** |")
    report_lines.append(f"| Status | **{certification_level}** |")
    if external_distribution:
        report_lines.append(f"| External distribution | **{external_distribution}** |")
    report_lines.append("")

    # Score interpretation (a level is only a statement about the gates and evidence, never "all passed")
    if certification_level == "EXEMPLARY":
        report_lines.append("> Integration score >= 95% with D13 PASS, D14 >= 90 and a source-reading receipt.")
    elif certification_level == "COMPLETE":
        report_lines.append("> Integration score >= 85% with D13 PASS and a source-reading receipt.")
    elif certification_level == "ADEQUATE":
        report_lines.append("> This chapter is **functional** but has documented gaps that should be addressed.")
    elif certification_level == "UNVERIFIED":
        report_lines.append("> **UNVERIFIED**: required evidence is missing (source-reading receipt, D13 verdict, or one or more of D1-D12). No certification is implied; the score shown is provisional.")
    else:
        report_lines.append("> This chapter is **incomplete** and requires attention before production use.")
    for r in reasons or []:
        report_lines.append(f"> - {r}")
    report_lines.append("")

    if blockers:
        report_lines.append("### Blockers\n")
        for b in blockers:
            report_lines.append(f"- {b}")
        report_lines.append("")

    if d13 or d14:
        report_lines.append("---\n")
        report_lines.append("## Gates\n")
        if d13:
            report_lines.append(f"**D13 Data Authenticity: {d13.get('verdict')}** (score {d13.get('score', 0):.0f})\n")
            for it in d13.get("items", []):
                report_lines.append(f"- {it['id']} {it['status']}: {it['text']} -- {it['detail']}")
            report_lines.append("")
        if d14:
            sc = d14.get("score")
            report_lines.append(f"**D14 Outward-Facing Intelligibility: {d14.get('verdict')}** (score {'n/a' if sc is None else format(sc, 'g')})\n")

    # Dimension Scores
    report_lines.append("---\n")
    report_lines.append("## Dimension Scores\n")
    report_lines.append("| Dimension | Weight | Score | Status |")
    report_lines.append("|-----------|--------|-------|--------|")

    for dim_key, dim in dimensions.items():
        if dim.score is None:
            report_lines.append(f"| {dim.name} | {dim.weight:.0%} | UNVERIFIED | ? |")
            continue
        status = "✓" if dim.score >= 0.85 else ("~" if dim.score >= 0.70 else "✗")
        report_lines.append(f"| {dim.name} | {dim.weight:.0%} | {dim.score:.0%} | {status} |")

    report_lines.append("")

    # Dimension Details
    report_lines.append("---\n")
    report_lines.append("## Dimension Details\n")

    for dim_key, dim in dimensions.items():
        report_lines.append(f"### {dim.name} ({'UNVERIFIED' if dim.score is None else format(dim.score, '.0%')})\n")
        report_lines.append(f"**Weight:** {dim.weight:.0%}")
        report_lines.append(f"\n**Details:** {dim.details}")
        
        if dim.issues:
            report_lines.append("\n**Issues:**")
            for issue in dim.issues[:5]:  # Limit to 5 issues
                report_lines.append(f"- {issue}")
            if len(dim.issues) > 5:
                report_lines.append(f"- ... and {len(dim.issues) - 5} more issues")
        else:
            report_lines.append("\n**Issues:** None")
        
        report_lines.append("")
    
    # Gap Analysis
    report_lines.append("---\n")
    report_lines.append("## Gap Analysis\n")
    
    if gaps:
        # Group gaps by severity
        high_gaps = [g for g in gaps if "not found" in g.lower() or "missing" in g.lower()]
        med_gaps = [g for g in gaps if g not in high_gaps and ("incomplete" in g.lower() or "not" in g.lower())]
        low_gaps = [g for g in gaps if g not in high_gaps and g not in med_gaps]
        
        if high_gaps:
            report_lines.append("### Critical Gaps\n")
            for gap in high_gaps[:10]:
                report_lines.append(f"- {gap}")
            report_lines.append("")
        
        if med_gaps:
            report_lines.append("### Moderate Gaps\n")
            for gap in med_gaps[:10]:
                report_lines.append(f"- {gap}")
            report_lines.append("")
        
        if low_gaps:
            report_lines.append("### Minor Gaps\n")
            for gap in low_gaps[:10]:
                report_lines.append(f"- {gap}")
            report_lines.append("")
    else:
        report_lines.append("No gaps identified by the mechanical checks that ran.\n")
    
    # Action Items
    report_lines.append("---\n")
    report_lines.append("## Action Items\n")
    
    if action_items:
        high_actions = [(p, a) for p, a in action_items if p == "HIGH"]
        med_actions = [(p, a) for p, a in action_items if p == "MED"]
        low_actions = [(p, a) for p, a in action_items if p == "LOW"]
        
        if high_actions:
            report_lines.append("### High Priority\n")
            for _, action in high_actions:
                report_lines.append(f"- [ ] {action}")
            report_lines.append("")
        
        if med_actions:
            report_lines.append("### Medium Priority\n")
            for _, action in med_actions:
                report_lines.append(f"- [ ] {action}")
            report_lines.append("")
        
        if low_actions:
            report_lines.append("### Low Priority\n")
            for _, action in low_actions:
                report_lines.append(f"- [ ] {action}")
            report_lines.append("")
    else:
        report_lines.append("No action items.\n")
    
    # Series Inventory
    report_lines.append("---\n")
    report_lines.append("## Series Inventory\n")
    
    if series_ids:
        report_lines.append("| Series ID | Status |")
        report_lines.append("|-----------|--------|")
        for sid in series_ids:
            report_lines.append(f"| {sid} | Included |")
    else:
        report_lines.append("No series IDs provided for review.\n")
    
    report_lines.append("")
    
    # Footer
    report_lines.append("---\n")
    report_lines.append("## Methodology\n")
    report_lines.append("This review was conducted using the Anu Review tool, which validates compliance with:\n")
    report_lines.append("- **Anu Standard v2.1** - Data provenance and quality")
    report_lines.append("- **Anu Extension Standard v1.0** - Maximum faithfulness data extension")
    report_lines.append("- **Anu Shiny Standard v1.0** - Visualization application integration")
    report_lines.append("")
    report_lines.append("For details on scoring methodology, see `/anu-review` skill documentation.")
    report_lines.append("")
    report_lines.append("---")
    report_lines.append("*Generated by Anu Review contract v5.3 | Part of the Anu Framework*")
    
    return "\n".join(report_lines)


def generate_checklist(
    chapter_num: int,
    dimensions: Dict[str, Any]
) -> str:
    """Generate a pass/fail checklist for a chapter."""
    
    lines = []
    lines.append(f"# Anu Review Checklist: Chapter {chapter_num}\n")
    lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    
    for dim_key, dim in dimensions.items():
        passed = dim.score is not None and dim.score >= 0.70
        icon = "?" if dim.score is None else ("✓" if passed else "✗")
        shown = "UNVERIFIED" if dim.score is None else format(dim.score, ".0%")
        lines.append(f"## {icon} {dim.name} ({shown})\n")

        # Add specific checklist items based on dimension (legacy keys; D-keys fall through)
        if dim_key in ("dpr", "D5"):
            lines.append("- [ ] All series have DPR files")
            lines.append("- [ ] Quick Reference tables complete")
            lines.append("- [ ] Source quotes included")
            lines.append("- [ ] Transformation chains documented")
        elif dim_key in ("epr", "D6"):
            lines.append("- [ ] Extended series have EPR files")
            lines.append("- [ ] Faithfulness scores calculated")
            lines.append("- [ ] Transition analysis complete")
        elif dim_key == "data":
            lines.append("- [ ] Chapter data CSV exists")
            lines.append("- [ ] Extended CSV exists (if applicable)")
            lines.append("- [ ] Column mapping correct")
        elif dim_key == "mapping":
            lines.append("- [ ] CH[X]_SERIES_MAPPING defined")
            lines.append("- [ ] All series included")
            lines.append("- [ ] Author findings documented")
        elif dim_key == "charts":
            lines.append("- [ ] Helper functions defined")
            lines.append("- [ ] Specialized builders exist (if needed)")
        elif dim_key == "tests":
            lines.append("- [ ] test_chapter_XX.R exists")
            lines.append("- [ ] All test sections present")
        elif dim_key == "catalog":
            lines.append("- [ ] Figures in catalog")
            lines.append("- [ ] series_ids correct")
        elif dim_key == "knowledge":
            lines.append("- [ ] Source URLs documented")
            lines.append("- [ ] Quotes extracted")
        
        lines.append("")
    
    return "\n".join(lines)


def generate_gap_analysis(
    chapter_num: int,
    gaps: List[str],
    action_items: List[tuple]
) -> str:
    """Generate a detailed gap analysis document."""
    
    lines = []
    lines.append(f"# Gap Analysis: Chapter {chapter_num}\n")
    lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    
    lines.append("## Summary\n")
    lines.append(f"- **Total Gaps Identified:** {len(gaps)}")
    lines.append(f"- **Action Items:** {len(action_items)}")
    
    high_count = len([a for p, a in action_items if p == "HIGH"])
    med_count = len([a for p, a in action_items if p == "MED"])
    low_count = len([a for p, a in action_items if p == "LOW"])
    
    lines.append(f"- **High Priority:** {high_count}")
    lines.append(f"- **Medium Priority:** {med_count}")
    lines.append(f"- **Low Priority:** {low_count}")
    lines.append("")
    
    lines.append("## All Gaps\n")
    for i, gap in enumerate(gaps, 1):
        lines.append(f"{i}. {gap}")
    
    lines.append("")
    lines.append("## Remediation Plan\n")
    
    for priority, action in action_items:
        lines.append(f"### [{priority}] {action}\n")
        lines.append("**Steps:**")
        lines.append("1. Identify affected files")
        lines.append("2. Apply necessary changes")
        lines.append("3. Validate with `/anu-review`")
        lines.append("")
    
    return "\n".join(lines)


if __name__ == "__main__":
    # Example usage
    print("Use this module via run_review.py or import generate_review_report()")
