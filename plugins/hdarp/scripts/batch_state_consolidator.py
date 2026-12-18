#!/usr/bin/env python3
"""
Batch State Consolidator — HDARP v6.0
======================================

Resolves dual BATCH_STATE.json conflicts by comparing two copies,
producing a diff report, and generating a merged canonical output.

Canonical Location: ${CLAUDE_PLUGIN_ROOT}/scripts/batch_state_consolidator.py

Usage:
    python batch_state_consolidator.py FILE_A FILE_B [--output MERGED.json] [--report REPORT.md] [--dry-run]

Author: HDARP suite maintainers
Version: 1.0.0
Date: 2026-04-27
"""

import json
import sys
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Tuple, List

STATUS_RANK = {
    "DEPRECATED": 0,
    "EMPTY": 0,
    "SKIPPED": 1,
    "PENDING": 2,
    "DEFERRED_TO_OCR": 3,
    "PREPARED": 4,
    "BLOCKED": 4,
    "SPECIAL": 4,
    "IN_PROGRESS": 5,
    "PARTIAL_DEFERRED": 5,
    "COMPLETE": 6,
    "VERIFIED": 7,
    "ARCHIVED": 8,
}


def load_state(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def file_info(path: str) -> Dict[str, Any]:
    st = os.stat(path)
    return {
        "path": path,
        "size_mb": round(st.st_size / (1024 * 1024), 2),
        "modified": datetime.fromtimestamp(st.st_mtime).isoformat(),
    }


def compare_states(a: Dict, b: Dict) -> Dict[str, Any]:
    batches_a = set(a.get("batches", {}).keys())
    batches_b = set(b.get("batches", {}).keys())

    only_in_a = sorted(batches_a - batches_b)
    only_in_b = sorted(batches_b - batches_a)
    common = sorted(batches_a & batches_b)

    status_disagreements = []
    for bid in common:
        sa = a["batches"][bid].get("status", "UNKNOWN")
        sb = b["batches"][bid].get("status", "UNKNOWN")
        if sa != sb:
            status_disagreements.append({
                "batch_id": bid,
                "status_a": sa,
                "status_b": sb,
                "winner": "A" if STATUS_RANK.get(sa, -1) >= STATUS_RANK.get(sb, -1) else "B",
            })

    def count_by_status(state: Dict) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for b in state.get("batches", {}).values():
            s = b.get("status", "UNKNOWN")
            counts[s] = counts.get(s, 0) + 1
        return dict(sorted(counts.items()))

    return {
        "total_a": len(batches_a),
        "total_b": len(batches_b),
        "only_in_a": only_in_a,
        "only_in_b": only_in_b,
        "common": len(common),
        "status_disagreements": status_disagreements,
        "counts_a": count_by_status(a),
        "counts_b": count_by_status(b),
    }


def merge_states(a: Dict, b: Dict, comparison: Dict) -> Dict[str, Any]:
    """Merge two BATCH_STATE files, keeping the more advanced state for each batch."""
    merged = {}

    # Use whichever top-level metadata is newer
    ts_a = a.get("last_updated", "")
    ts_b = b.get("last_updated", "")
    base = a if ts_a >= ts_b else b
    other = b if ts_a >= ts_b else a

    for key in base:
        if key != "batches":
            merged[key] = base[key]

    # Merge batches: prefer higher-rank status
    merged_batches = {}
    all_ids = set(a.get("batches", {}).keys()) | set(b.get("batches", {}).keys())
    for bid in sorted(all_ids):
        ba = a.get("batches", {}).get(bid)
        bb = b.get("batches", {}).get(bid)
        if ba and not bb:
            merged_batches[bid] = ba
        elif bb and not ba:
            merged_batches[bid] = bb
        else:
            ra = STATUS_RANK.get(ba.get("status", "UNKNOWN"), -1)
            rb = STATUS_RANK.get(bb.get("status", "UNKNOWN"), -1)
            merged_batches[bid] = ba if ra >= rb else bb

    merged["batches"] = merged_batches
    merged["last_updated"] = datetime.now().isoformat()

    # Merge special arrays (validation_queue, ocr_pending_queue, etc.)
    for queue_key in ("validation_queue", "ocr_pending_queue", "reprocessing_queue", "mega_doc_registry"):
        qa = a.get(queue_key, [])
        qb = b.get(queue_key, [])
        if isinstance(qa, list) and isinstance(qb, list):
            seen = set()
            merged_queue = []
            for item in qa + qb:
                key = json.dumps(item, sort_keys=True) if isinstance(item, dict) else str(item)
                if key not in seen:
                    seen.add(key)
                    merged_queue.append(item)
            merged[queue_key] = merged_queue

    return merged


def recommend_canonical(info_a: Dict, info_b: Dict, comparison: Dict) -> Tuple[str, str]:
    """Return (canonical_path, reason)."""
    verified_a = comparison["counts_a"].get("VERIFIED", 0)
    verified_b = comparison["counts_b"].get("VERIFIED", 0)
    if verified_a > verified_b * 1.1:
        return info_a["path"], f"File A has significantly more VERIFIED batches ({verified_a} vs {verified_b})"
    if verified_b > verified_a * 1.1:
        return info_b["path"], f"File B has significantly more VERIFIED batches ({verified_b} vs {verified_a})"
    if comparison["total_a"] >= comparison["total_b"]:
        return info_a["path"], f"File A has more batches ({comparison['total_a']} vs {comparison['total_b']})"
    return info_b["path"], f"File B has more batches ({comparison['total_b']} vs {comparison['total_a']})"


def generate_report(info_a: Dict, info_b: Dict, comparison: Dict, canonical: str, reason: str) -> str:
    lines = [
        "# BATCH_STATE Consolidation Report",
        f"**Generated**: {datetime.now().isoformat()}",
        "",
        "## File Comparison",
        "",
        f"| Property | File A | File B |",
        f"|----------|--------|--------|",
        f"| Path | `{info_a['path']}` | `{info_b['path']}` |",
        f"| Size | {info_a['size_mb']} MB | {info_b['size_mb']} MB |",
        f"| Modified | {info_a['modified']} | {info_b['modified']} |",
        f"| Batches | {comparison['total_a']} | {comparison['total_b']} |",
        "",
        "## Status Distribution",
        "",
        "| Status | File A | File B |",
        "|--------|--------|--------|",
    ]
    all_statuses = sorted(set(list(comparison["counts_a"].keys()) + list(comparison["counts_b"].keys())))
    for s in all_statuses:
        ca = comparison["counts_a"].get(s, 0)
        cb = comparison["counts_b"].get(s, 0)
        marker = " **" if ca != cb else ""
        lines.append(f"| {s} | {ca}{marker} | {cb}{marker} |")

    lines.extend([
        "",
        "## Differences",
        "",
        f"- Batches only in A: {len(comparison['only_in_a'])}",
        f"- Batches only in B: {len(comparison['only_in_b'])}",
        f"- Status disagreements: {len(comparison['status_disagreements'])}",
    ])

    if comparison["status_disagreements"]:
        lines.extend(["", "### Status Disagreements (first 20)", "", "| Batch | A | B | Winner |", "|-------|---|---|--------|"])
        for d in comparison["status_disagreements"][:20]:
            lines.append(f"| {d['batch_id']} | {d['status_a']} | {d['status_b']} | {d['winner']} |")
        if len(comparison["status_disagreements"]) > 20:
            lines.append(f"| ... | ... | ... | ({len(comparison['status_disagreements']) - 20} more) |")

    lines.extend([
        "",
        "## Recommendation",
        "",
        f"**Canonical**: `{canonical}`",
        f"**Reason**: {reason}",
        "",
        "## Merge Strategy",
        "",
        "For each batch present in both files, the merge keeps whichever copy has the more advanced status",
        "(VERIFIED > COMPLETE > IN_PROGRESS > PREPARED > PENDING > DEPRECATED).",
        "Batches unique to either file are included as-is.",
        "Queue arrays (validation_queue, ocr_pending_queue, etc.) are deduplicated unions.",
    ])

    return "\n".join(lines)


def main():
    if len(sys.argv) < 3:
        print("BATCH_STATE Consolidator — HDARP v6.0")
        print("=" * 50)
        print("\nUsage: python batch_state_consolidator.py FILE_A FILE_B [OPTIONS]")
        print("\nOptions:")
        print("  --output PATH    Write merged BATCH_STATE.json (default: stdout summary only)")
        print("  --report PATH    Write comparison report markdown")
        print("  --dry-run        Compare only, don't write merged output")
        sys.exit(1)

    path_a = sys.argv[1]
    path_b = sys.argv[2]

    output_path = None
    report_path = None
    dry_run = False

    i = 3
    while i < len(sys.argv):
        if sys.argv[i] == "--output" and i + 1 < len(sys.argv):
            output_path = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--report" and i + 1 < len(sys.argv):
            report_path = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--dry-run":
            dry_run = True
            i += 1
        else:
            print(f"Unknown option: {sys.argv[i]}")
            sys.exit(1)

    for p in (path_a, path_b):
        if not os.path.exists(p):
            print(f"ERROR: File not found: {p}")
            sys.exit(1)

    print(f"Loading File A: {path_a}")
    state_a = load_state(path_a)
    info_a = file_info(path_a)

    print(f"Loading File B: {path_b}")
    state_b = load_state(path_b)
    info_b = file_info(path_b)

    print("Comparing...")
    comparison = compare_states(state_a, state_b)
    canonical, reason = recommend_canonical(info_a, info_b, comparison)

    print(f"\nFile A: {comparison['total_a']} batches ({info_a['size_mb']} MB)")
    print(f"File B: {comparison['total_b']} batches ({info_b['size_mb']} MB)")
    print(f"Only in A: {len(comparison['only_in_a'])}")
    print(f"Only in B: {len(comparison['only_in_b'])}")
    print(f"Status disagreements: {len(comparison['status_disagreements'])}")
    print(f"\nRecommended canonical: {canonical}")
    print(f"Reason: {reason}")

    if report_path:
        report = generate_report(info_a, info_b, comparison, canonical, reason)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"\nReport written to: {report_path}")

    if output_path and not dry_run:
        print("\nMerging...")
        merged = merge_states(state_a, state_b, comparison)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2)
        print(f"Merged state written to: {output_path} ({len(merged['batches'])} batches)")

    sys.exit(0)


if __name__ == "__main__":
    main()
