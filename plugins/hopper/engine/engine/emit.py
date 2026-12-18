"""Hopper emit — write the 4 HDARP artifacts per chunk in the canonical KB layout.

Always writes all four content types (or an explicit "none present" marker) so a chunk is
never silently incomplete. Body text carries chunk + page boundary markers.
"""
from __future__ import annotations
from pathlib import Path

from .decompose import table_to_csv


def emit_chunk(kb_dir: str | Path, chunk_id: int, page_lo: int, page_hi: int,
               pages: list[tuple[int, dict]]) -> dict:
    """pages: list of (page_no, decomposed-dict). Returns artifact counts."""
    kb = Path(kb_dir)
    kb.mkdir(parents=True, exist_ok=True)
    tag = f"{page_lo:03d}_{page_hi:03d}"

    # 1. body text + chunk/page markers
    lines = [f"<!-- chunk {chunk_id:03d} pages {page_lo}-{page_hi} -->"]
    for pno, d in pages:
        lines += [f"\n<!-- page {pno} -->", d["body"] or "[no body text on this page]"]
    (kb / f"FULL_TEXT_chunks_{tag}.md").write_text("\n".join(lines), encoding="utf-8")

    # 2. tables -> CSV (or none marker)
    n_tables = 0
    csv_dir = kb / "CSV_Tables"
    for pno, d in pages:
        for ti, rows in enumerate(d["tables"], 1):
            csv_dir.mkdir(parents=True, exist_ok=True)
            (csv_dir / f"table_{tag}_{pno:03d}_{ti:02d}.csv").write_text(table_to_csv(rows), encoding="utf-8")
            n_tables += 1
    if n_tables == 0:
        csv_dir.mkdir(parents=True, exist_ok=True)
        (csv_dir / f"NO_TABLES_{tag}.txt").write_text("No tables present in this chunk.\n", encoding="utf-8")

    # 3. equations -> .tex (or none marker)
    eqs = [e for _, d in pages for e in d["equations"]]
    eq_dir = kb / "equations"
    eq_dir.mkdir(parents=True, exist_ok=True)
    (eq_dir / f"equations_chunks_{tag}.tex").write_text(
        "\n\n".join(eqs) if eqs else "% No equations present in this chunk.\n", encoding="utf-8")

    # 4. figures -> .md (or none marker)
    figs = [f for _, d in pages for f in d["figures"]]
    fig_dir = kb / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    (fig_dir / f"figures_chunks_{tag}.md").write_text(
        "\n".join(f"- {f}" for f in figs) if figs else "No figures present in this chunk.\n", encoding="utf-8")

    return {"n_tables": n_tables, "n_equations": len(eqs), "n_figures": len(figs),
            "body_chars": sum(len(d["body"]) for _, d in pages)}
