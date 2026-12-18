"""Hopper self-validator (A3 / Stage 6) — offline KB completeness + anti-degradation checks.

Walks a Hopper KB (a doc folder, or a root of doc folders) and verifies, per chunk:
- FULL_TEXT_chunks_*.md exists with a `<!-- chunk NNN -->` marker,
- body text is non-trivial (not empty / not a bare dump),
- all 4 artifact types present (CSV_Tables real-or-NO_TABLES, equations .tex, figures .md).
No API; mirrors the HDARP validator's gates. Usage:
  ..\\.venv-gpu\\Scripts\\python engine\\validate.py <kb_dir> [<kb_dir> ...]
"""
from __future__ import annotations
import re
import sys
from pathlib import Path

CHUNK_RE = re.compile(r"FULL_TEXT_chunks_(\d+)_(\d+)\.md")
MARKER = re.compile(r"<!--\s*chunk\s+\d+", re.IGNORECASE)


def validate_doc(doc: Path) -> dict:
    fts = sorted(doc.glob("FULL_TEXT_chunks_*.md"))
    if not fts:
        return {"doc": doc.name, "ok": False, "issues": ["NO_FULL_TEXT"], "chunks": 0}
    issues: list[str] = []
    for ft in fts:
        m = CHUNK_RE.search(ft.name)
        tag = f"{m.group(1)}_{m.group(2)}" if m else None
        body = ft.read_text(encoding="utf-8", errors="replace")
        c = []
        if not MARKER.search(body):
            c.append("NO_CHUNK_MARKER")
        if len(re.sub(r"<!--.*?-->", "", body).strip()) < 20:
            c.append("EMPTY_BODY")
        if tag:
            if not (doc / "equations" / f"equations_chunks_{tag}.tex").exists():
                c.append("NO_EQUATIONS_ARTIFACT")
            if not (doc / "figures" / f"figures_chunks_{tag}.md").exists():
                c.append("NO_FIGURES_ARTIFACT")
            csvd = doc / "CSV_Tables"
            has_csv = csvd.exists() and (list(csvd.glob(f"table_{tag}_*.csv"))
                                         or list(csvd.glob(f"NO_TABLES_{tag}.txt")))
            if not has_csv:
                c.append("NO_TABLES_ARTIFACT")
        issues += [f"{tag}:{i}" for i in c]
    # when the doc root is the nested artifacts/hdarp dir, report the parent (the doc id)
    doc_name = doc.parent.name if doc.name in ("artifacts", "hdarp") else doc.name
    return {"doc": doc_name, "ok": not issues, "issues": issues, "chunks": len(fts)}


def _docs_under(root: Path) -> list[Path]:
    """Doc roots under ``root``. a Hopper Line v2 floor nests the four-artifact
    view one level down (``<doc>/artifacts/`` on new trees, ``<doc>/hdarp/`` on legacy ones), so a
    doc dir is also recognised when its ``artifacts``/``hdarp`` child holds the chunk files.
    Before this, ``validate.py Outputs`` reported ``0/0 docs clean`` on every nested floor."""
    if list(root.glob("FULL_TEXT_chunks_*.md")):
        return [root]
    out: list[Path] = []
    for d in root.iterdir():
        if not d.is_dir() or d.name.startswith("_"):
            continue
        if list(d.glob("FULL_TEXT_chunks_*.md")):
            out.append(d)
            continue
        for sub in ("artifacts", "hdarp"):
            if (d / sub).is_dir() and list((d / sub).glob("FULL_TEXT_chunks_*.md")):
                out.append(d / sub)
                break
    return out


def main():
    roots = [Path(p) for p in sys.argv[1:]] or [Path(".")]
    total = ok = 0
    for r in roots:
        for d in _docs_under(r):
            res = validate_doc(d)
            total += 1
            ok += int(res["ok"])
            tag = "PASS" if res["ok"] else "FAIL"
            print(f"{tag}  {res['doc']:32s} chunks={res['chunks']:>3}  {'; '.join(res['issues'][:6])}")
    print(f"\n{ok}/{total} docs clean")


if __name__ == "__main__":
    main()
