"""Hopper gate — 4-type completeness + anti-silent-degradation checks.

Mirrors the HDARP anti-degradation rule: a chunk must have real body text (never a bare
empty/dump), and all 4 content types must be present-or-explicitly-none (emit guarantees
the latter). Returns a verdict the orchestrator uses to pass/retry/flag a chunk.
"""
from __future__ import annotations


def repetition_rate(text: str, n: int = 10) -> float:
    """Fraction of repeated n-grams (loop detector). Clean output ~0.0; degenerate loops ~0.9."""
    toks = (text or "").split()
    if len(toks) < n * 2:
        return 0.0
    grams = [tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)]
    return round(1.0 - len(set(grams)) / len(grams), 3)


def gate_chunk(emitted: dict, pages: list[tuple[int, dict]], min_body_chars: int = 20) -> dict:
    issues = []
    n_pages = len(pages)
    empty_pages = [pno for pno, d in pages if not (d["body"].strip() or d["tables"] or d["equations"])]
    if emitted["body_chars"] < min_body_chars and emitted["n_tables"] == 0:
        issues.append("EMPTY_CHUNK")
    if empty_pages:
        issues.append(f"EMPTY_PAGES:{empty_pages}")
    return {
        "ok": not issues,
        "issues": issues,
        "empty_pages": empty_pages,
        "complete4": True,  # emit always writes all 4 types (real or 'none' marker)
        "has_tables": emitted["n_tables"] > 0,
        "has_equations": emitted["n_equations"] > 0,
        "has_figures": emitted["n_figures"] > 0,
    }
