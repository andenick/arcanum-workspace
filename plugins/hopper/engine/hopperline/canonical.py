"""Hopper Line — CANONICAL lossless block-DOM (Phase 1, additive, DEFAULT-OFF).

This module is a **standalone, pure-function** layer that turns a *finished*
``Outputs/<doc_id>/`` directory (the authoritative ``content_list.json`` + its
``manifest.json`` + ``confidence.json``) into a single canonical typed block-DOM
(``base/document.json``) and then *derives* the existing 4-artifact view and a
structural inventory FROM that DOM.

It is the Phase-1 deliverable of the Hopper KB-extraction master plan: the lossless canonical
format from which every other view becomes a *derived* (rather than authored)
artifact.

DESIGN CONTRACT (read before editing):

* **Additive / default-OFF.** Nothing here is wired into the running pipeline's
  default path. ``assemble.py`` still lays down ``content_list.json`` as the
  on-disk truth exactly as before; this module is a *post-hoc, read-only* reader
  of that output, callable later (Phase 7 / the example-project build). It performs **no
  side effects** on the running pipeline — ``build_document`` reads files and
  returns a dict; callers decide whether to persist ``base/document.json``.
* **CPU-only.** No GPU, no models, no network. Pure file IO + traversal.
* **bbox normalization.** Hopper's ``content_list.json`` carries bboxes in the
  MinerU **0–1000** convention (see ``schema.py`` and the real DOC0001 output).
  The canonical DOM stores bboxes **normalized to 0–1** floats. Conversion is
  done defensively: a bbox already in 0–1 (every component ≤ 1.0) is left as-is.
* **Lossless.** Every source block becomes exactly one canonical block; no text
  is dropped. ``derive_views`` regenerates the body markdown in reading order so
  that the union of source text tokens is preserved (the test asserts this).
* **Stable ids.** Block id = ``b{page_idx:04d}_{idx_on_page:03d}``. Reading order
  is the source content-list order (the reading-order station already sorted it),
  captured as a doc-global ``reading_order_index``.

Mirrors the conventions of ``assemble.py`` (the 4-artifact writer) so the derived
views are byte-compatible with what library DB / Anu already consume — same
``_TABLE_TYPES``/``_EQUATION_TYPES``/``_FIGURE_TYPES`` groupings, same markdown
rendering rules, same "none present" markers, same chunk/page-marker tokens.
"""
from __future__ import annotations

import io
import csv
import json
from pathlib import Path
from typing import Any, Optional

# Canonical block-type groupings — kept identical to assemble.py so derived views
# bucket blocks exactly the way the 4-artifact view already does.
_TABLE_TYPES = ("table",)
_EQUATION_TYPES = ("equation",)
_FIGURE_TYPES = ("figure", "chart", "image")
_TITLE_TYPES = ("title",)
_NON_BODY_TYPES = set(_TABLE_TYPES) | set(_EQUATION_TYPES) | set(_FIGURE_TYPES)

_ESTIMATED_BANNER = "[MODEL-ESTIMATED DATA — NOT GROUND TRUTH]"

SCHEMA_VERSION = "1.0"


# ---------------------------------------------------------------------------------- #
# bbox normalization
# ---------------------------------------------------------------------------------- #
def _normalize_bbox(bbox: Any) -> list[float]:
    """Return ``[x0, y0, x1, y1]`` normalized to 0–1 floats.

    Hopper stores bboxes in the MinerU 0–1000 convention. We divide by 1000.0,
    but defensively pass through a bbox that is *already* in 0–1 (every component
    ≤ 1.0) so re-normalizing an already-canonical DOM is idempotent. A missing or
    malformed bbox degrades to the full-page box ``[0, 0, 1, 1]`` rather than
    raising (losslessness over strictness).
    """
    if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
        return [0.0, 0.0, 1.0, 1.0]
    try:
        vals = [float(bbox[i]) for i in range(4)]
    except (TypeError, ValueError):
        return [0.0, 0.0, 1.0, 1.0]
    if all(abs(v) <= 1.0 for v in vals):
        return vals  # already 0–1
    return [v / 1000.0 for v in vals]


# ---------------------------------------------------------------------------------- #
# text_level inference
# ---------------------------------------------------------------------------------- #
def _infer_text_level(block: dict) -> int:
    """Infer a heading level for a source block.

    Priority:
      1. An explicit ``text_level`` already on the block IF it is a positive int
         (the source uses 0 = body, 1+ = heading level).
      2. ``type == "title"`` with no positive level -> level 1.
      3. Everything else -> 0 (body).
    """
    lvl = block.get("text_level", 0)
    try:
        lvl = int(lvl)
    except (TypeError, ValueError):
        lvl = 0
    if lvl > 0:
        return lvl
    if block.get("type") in _TITLE_TYPES:
        return 1
    return 0


# ---------------------------------------------------------------------------------- #
# build_document — the canonical typed block-DOM
# ---------------------------------------------------------------------------------- #
def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_document(doc_dir: str | Path) -> dict:
    """Read a finished ``Outputs/<doc>/`` and return the canonical block-DOM dict.

    Reads ``content_list.json`` (authoritative), and, when present, ``manifest.json``
    (doc provenance) and ``confidence.json`` (per-page confidence). Produces a
    top-level object::

        {
          "schema_version": "1.0",
          "doc_id": "<doc_id>",
          "source": { ... provenance stub ... },
          "blocks": [ { id, type, page_idx, reading_order_index, text_level,
                        bbox(0-1), text|text_as_html|latex, confidence, prov,
                        parent?, children? }, ... ]
        }

    Per-block field rules:
      * ``text_as_html`` is populated for tables (from the source ``html``, falling
        back to a ``<table>`` synthesized from ``cells``); table ``text`` is kept too.
      * ``latex`` is populated for equations (from source ``latex`` or ``text``).
      * ``bbox`` is normalized to 0–1 (see :func:`_normalize_bbox`).
      * ``confidence`` is joined from ``confidence.json`` by **page** (the source
        confidence is page-keyed, not block-keyed) when no per-block score exists;
        a block's own ``score`` takes precedence if present.
      * ``prov`` records the source ref (file + page + on-page index + model).
      * ``parent``/``children`` express a shallow heading→content tree: each block
        is parented to the most recent heading (``text_level > 0``) seen earlier in
        reading order on the document; that heading lists the block in ``children``.

    Pure / read-only — does not write ``base/document.json`` (the caller decides).
    """
    doc_dir = Path(doc_dir)
    content_path = doc_dir / "content_list.json"
    if not content_path.is_file():
        raise FileNotFoundError(f"content_list.json not found under {doc_dir}")

    source_blocks = _load_json(content_path)
    if not isinstance(source_blocks, list):
        raise ValueError(f"{content_path} is not a list of blocks")

    manifest: dict = {}
    manifest_path = doc_dir / "manifest.json"
    if manifest_path.is_file():
        m = _load_json(manifest_path)
        if isinstance(m, dict):
            manifest = m

    confidence: dict = {}
    conf_path = doc_dir / "confidence.json"
    if conf_path.is_file():
        c = _load_json(conf_path)
        if isinstance(c, dict):
            confidence = c

    doc_id = manifest.get("doc_id") or doc_dir.name

    # Per-page running index so ids are stable and unique within a page.
    page_counter: dict[int, int] = {}
    blocks: list[dict] = []

    # Tree state: most recent heading block id, tracked per nesting via a stack.
    # We keep a simple stack of (text_level, block_id) so a deeper heading nests
    # under a shallower one and content parents to the nearest open heading.
    heading_stack: list[tuple[int, str]] = []
    children_of: dict[str, list[str]] = {}

    for ro_idx, sb in enumerate(source_blocks):
        if not isinstance(sb, dict):
            continue
        page_idx = int(sb.get("page_idx", 0))
        on_page = page_counter.get(page_idx, 0)
        page_counter[page_idx] = on_page + 1
        block_id = f"b{page_idx:04d}_{on_page:03d}"

        btype = sb.get("type", "text")
        text_level = _infer_text_level(sb)

        block: dict[str, Any] = {
            "id": block_id,
            "type": btype,
            "page_idx": page_idx,
            "reading_order_index": ro_idx,
            "text_level": text_level,
            "bbox": _normalize_bbox(sb.get("bbox")),
        }

        # Type-specific primary content fields (lossless: keep text alongside).
        if btype in _TABLE_TYPES:
            html = sb.get("html")
            if not html and sb.get("cells"):
                html = _cells_to_html(sb.get("cells"))
            if html:
                block["text_as_html"] = html
            if sb.get("text") is not None:
                block["text"] = sb.get("text")
            if sb.get("cells") is not None:
                block["cells"] = sb.get("cells")
        elif btype in _EQUATION_TYPES:
            block["latex"] = sb.get("latex") or sb.get("text") or ""
            if sb.get("text") is not None:
                block["text"] = sb.get("text")
        elif btype in _FIGURE_TYPES:
            if sb.get("description") is not None:
                block["description"] = sb.get("description")
            if sb.get("image_path") is not None:
                block["image_path"] = sb.get("image_path")
            if sb.get("data") is not None:
                block["data"] = sb.get("data")
            if sb.get("text") is not None:
                block["text"] = sb.get("text")
        else:
            block["text"] = sb.get("text") or ""

        # confidence: prefer the block's own score, else join by page.
        block["confidence"] = _join_confidence(sb, page_idx, confidence)

        # provenance stub for this block.
        block["prov"] = {
            "source": "content_list.json",
            "page_idx": page_idx,
            "on_page_index": on_page,
            "model": sb.get("model", ""),
            "estimated": bool(sb.get("estimated", False)),
        }

        # shallow heading tree.
        if text_level > 0:
            # pop headings at this level or deeper, then attach under any shallower open heading.
            while heading_stack and heading_stack[-1][0] >= text_level:
                heading_stack.pop()
            if heading_stack:
                parent_id = heading_stack[-1][1]
                block["parent"] = parent_id
                children_of.setdefault(parent_id, []).append(block_id)
            heading_stack.append((text_level, block_id))
        else:
            if heading_stack:
                parent_id = heading_stack[-1][1]
                block["parent"] = parent_id
                children_of.setdefault(parent_id, []).append(block_id)

        blocks.append(block)

    # second pass: attach children lists.
    by_id = {b["id"]: b for b in blocks}
    for parent_id, kids in children_of.items():
        if parent_id in by_id:
            by_id[parent_id]["children"] = kids

    source_stub = {
        "engine": "hopperline",
        "content_list": str(content_path),
        "manifest": str(manifest_path) if manifest_path.is_file() else None,
        "confidence": str(conf_path) if conf_path.is_file() else None,
        "source_name": manifest.get("source_name"),
        "md5": manifest.get("md5"),
        "page_count": manifest.get("page_count"),
        "pipeline": manifest.get("pipeline"),
        "models_used": manifest.get("models_used", {}),
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "doc_id": doc_id,
        "source": source_stub,
        "blocks": blocks,
    }


def _join_confidence(sb: dict, page_idx: int, confidence: dict) -> Optional[float]:
    """Resolve a block's confidence: own ``score`` first, else page-level join."""
    score = sb.get("score")
    if isinstance(score, (int, float)):
        return float(score)
    # confidence.json is page-keyed with string keys; ignore the "_route_notes" entry.
    val = confidence.get(str(page_idx))
    if isinstance(val, (int, float)):
        return float(val)
    return None


def _cells_to_html(cells: Any) -> str:
    """Synthesize a minimal ``<table>`` from a ``cells`` payload (rows or cell-dicts).

    Mirrors assemble.py's ``_cells_to_rows`` tolerance: list-of-rows or list of
    cell dicts with row/col indices. Used only to populate ``text_as_html`` when the
    source table block carries ``cells`` but no ``html``.
    """
    rows = _cells_to_rows(cells)
    if not rows:
        return ""
    out = ["<table>"]
    for r in rows:
        out.append("<tr>" + "".join(f"<td>{_esc_html(c)}</td>" for c in r) + "</tr>")
    out.append("</table>")
    return "".join(out)


def _esc_html(s: Any) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _cells_to_rows(cells: Any) -> list[list[str]]:
    """Coerce a ``cells`` payload into rectangular rows (mirrors assemble.py)."""
    if not cells:
        return []
    if all(isinstance(r, (list, tuple)) for r in cells):
        return [[("" if c is None else str(c)) for c in row] for row in cells]
    if all(isinstance(c, dict) for c in cells):
        max_r = max((int(c.get("row", 0)) for c in cells), default=-1)
        max_c = max((int(c.get("col", 0)) for c in cells), default=-1)
        grid = [["" for _ in range(max_c + 1)] for _ in range(max_r + 1)]
        for c in cells:
            r, col = int(c.get("row", 0)), int(c.get("col", 0))
            val = c.get("text", c.get("value", ""))
            grid[r][col] = "" if val is None else str(val)
        return grid
    return [["" if c is None else str(c)] for c in cells]


def _html_table_to_rows(html: str) -> list[list[str]]:
    """Best-effort parse of an HTML ``<table>`` into rows (bs4 if available)."""
    try:  # pragma: no cover - depends on optional bs4
        from bs4 import BeautifulSoup  # type: ignore
    except Exception:  # noqa: BLE001
        return []
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table") or soup
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _table_rows(block: dict) -> list[list[str]]:
    """Rows for a canonical table block: cells > html > text (mirrors assemble.py)."""
    if block.get("cells"):
        rows = _cells_to_rows(block["cells"])
        if rows:
            return rows
    if block.get("text_as_html"):
        rows = _html_table_to_rows(block["text_as_html"])
        if rows:
            return rows
    text = block.get("text")
    if text:
        return [[line] for line in text.splitlines() if line.strip()] or [[text]]
    return []


def _rows_to_csv_text(rows: list[list[str]]) -> str:
    """Render rectangular rows to CSV text (ragged rows padded)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    width = max((len(r) for r in rows), default=0)
    for r in rows:
        writer.writerow(list(r) + [""] * (width - len(r)))
    return buf.getvalue()


def _md_table(rows: list[list[str]]) -> str:
    """Render rows as a GitHub-flavoured markdown table (mirrors assemble.py)."""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [list(r) + [""] * (width - len(r)) for r in rows]

    def esc(cell: str) -> str:
        return str(cell).replace("|", "\\|").replace("\n", " ")

    header = rows[0]
    out = ["| " + " | ".join(esc(c) for c in header) + " |"]
    out.append("| " + " | ".join("---" for _ in header) + " |")
    for r in rows[1:]:
        out.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(out)


# ---------------------------------------------------------------------------------- #
# derive_views — regenerate the 4-artifact view FROM the canonical DOM
# ---------------------------------------------------------------------------------- #
def _render_block_md(block: dict) -> str:
    """Render one canonical block to a markdown fragment (mirrors assemble.py)."""
    btype = block.get("type", "text")

    if btype in _TITLE_TYPES:
        level = block.get("text_level") or 1
        level = max(1, min(int(level), 6))
        return f"{'#' * level} {(block.get('text') or '').strip()}"

    if btype in _TABLE_TYPES:
        rows = _table_rows(block)
        rendered = _md_table(rows)
        return rendered or (block.get("text") or "").strip()

    if btype in _EQUATION_TYPES:
        body = (block.get("latex") or block.get("text") or "").strip()
        return f"$$\n{body}\n$$"

    if btype in _FIGURE_TYPES:
        parts: list[str] = []
        if block.get("prov", {}).get("estimated"):
            parts.append(f"> {_ESTIMATED_BANNER}")
        alt = (block.get("description") or "figure").strip().replace("\n", " ")
        img = block.get("image_path") or ""
        parts.append(f"![{alt}]({img})")
        if block.get("description"):
            for line in block["description"].strip().splitlines():
                parts.append(f"> {line}")
        return "\n".join(parts)

    text = (block.get("text") or "").strip()
    if btype == "code":
        return f"```\n{text}\n```"
    return text


def derive_views(document: dict) -> dict:
    """Regenerate the 4-artifact view FROM the canonical DOM.

    Returns::

        {
          "body_md":   str,            # full reading-ordered body markdown
          "tables":    [ {id, page_idx, rows, csv, md}, ... ],
          "equations": [ {id, page_idx, latex}, ... ],
          "figures":   [ {id, page_idx, description, image_path, estimated}, ... ],
        }

    ``body_md`` carries per-page ``<!-- page N -->`` markers (assemble.py style)
    and renders blocks in ``reading_order_index`` order — so it is reading-order
    correct and loss-free (the union of source text tokens is preserved). Tables,
    equations and figures are returned as structured records (each table also
    carries derived CSV + markdown). Empty buckets are returned as empty lists,
    and ``body_md`` always ends with a trailing newline.
    """
    blocks = sorted(document.get("blocks", []), key=lambda b: b.get("reading_order_index", 0))

    # ---- body markdown (all reading-ordered blocks, with page markers) ----
    lines: list[str] = [f"# {document.get('doc_id', 'document')}", ""]
    current_page: Optional[int] = None
    for block in blocks:
        page = block.get("page_idx")
        if page != current_page:
            current_page = page
            lines.append("")
            lines.append(f"<!-- page {current_page} -->")
            lines.append("")
        fragment = _render_block_md(block)
        if fragment:
            lines.append(fragment)
            lines.append("")
    body_md = "\n".join(lines).rstrip() + "\n"

    # ---- tables ----
    tables: list[dict] = []
    for b in blocks:
        if b.get("type") not in _TABLE_TYPES:
            continue
        rows = _table_rows(b)
        tables.append({
            "id": b["id"],
            "page_idx": b.get("page_idx"),
            "rows": rows,
            "csv": _rows_to_csv_text(rows),
            "md": _md_table(rows),
        })

    # ---- equations ----
    equations: list[dict] = []
    for b in blocks:
        if b.get("type") not in _EQUATION_TYPES:
            continue
        equations.append({
            "id": b["id"],
            "page_idx": b.get("page_idx"),
            "latex": (b.get("latex") or b.get("text") or "").strip(),
        })

    # ---- figures ----
    figures: list[dict] = []
    for b in blocks:
        if b.get("type") not in _FIGURE_TYPES:
            continue
        figures.append({
            "id": b["id"],
            "page_idx": b.get("page_idx"),
            "description": (b.get("description") or b.get("text") or "").strip(),
            "image_path": b.get("image_path") or "",
            "estimated": bool(b.get("prov", {}).get("estimated", False)),
        })

    return {
        "body_md": body_md,
        "tables": tables,
        "equations": equations,
        "figures": figures,
    }


# ---------------------------------------------------------------------------------- #
# derive_inventory — structural summary by tree/list traversal
# ---------------------------------------------------------------------------------- #
def derive_inventory(document: dict) -> dict:
    """Summarize the document's structure by pure traversal of the canonical DOM.

    No separate detector — counts, the heading outline, and the structure summary
    are all derived by walking the block list / heading tree. Returns::

        {
          "doc_id": str,
          "n_blocks": int,
          "n_sections": int,        # = n_headings (distinct heading blocks)
          "n_tables": int, "n_figures": int, "n_equations": int, "n_headings": int,
          "per_type": { "<type>": int, ... },        # every type that appears
          "outline": [ {id, text_level, text, page_idx, children:[...]}, ... ],
          "structure": { "n_pages": int, "max_heading_level": int,
                         "has_tables": bool, "has_figures": bool,
                         "has_equations": bool, "body_block_count": int },
        }

    ``n_blocks == len(blocks)`` and the ``per_type`` counts sum to ``n_blocks`` —
    the internal-consistency invariants the test asserts.
    """
    blocks = document.get("blocks", [])

    per_type: dict[str, int] = {}
    for b in blocks:
        t = b.get("type", "text")
        per_type[t] = per_type.get(t, 0) + 1

    n_tables = sum(per_type.get(t, 0) for t in _TABLE_TYPES)
    n_figures = sum(per_type.get(t, 0) for t in _FIGURE_TYPES)
    n_equations = sum(per_type.get(t, 0) for t in _EQUATION_TYPES)
    n_headings = sum(1 for b in blocks if int(b.get("text_level", 0) or 0) > 0)
    body_block_count = sum(1 for b in blocks if b.get("type") not in _NON_BODY_TYPES)

    pages = {b.get("page_idx") for b in blocks}
    max_level = max((int(b.get("text_level", 0) or 0) for b in blocks), default=0)

    outline = _build_outline(blocks)

    return {
        "doc_id": document.get("doc_id"),
        "n_blocks": len(blocks),
        "n_sections": n_headings,
        "n_tables": n_tables,
        "n_figures": n_figures,
        "n_equations": n_equations,
        "n_headings": n_headings,
        "per_type": per_type,
        "outline": outline,
        "structure": {
            "n_pages": len(pages),
            "max_heading_level": max_level,
            "has_tables": n_tables > 0,
            "has_figures": n_figures > 0,
            "has_equations": n_equations > 0,
            "body_block_count": body_block_count,
        },
    }


def _build_outline(blocks: list[dict]) -> list[dict]:
    """Build a nested heading outline (text_level tree) by reading-order traversal."""
    ordered = sorted(blocks, key=lambda b: b.get("reading_order_index", 0))
    roots: list[dict] = []
    stack: list[tuple[int, dict]] = []  # (level, node)
    for b in ordered:
        level = int(b.get("text_level", 0) or 0)
        if level <= 0:
            continue
        node = {
            "id": b["id"],
            "text_level": level,
            "text": _first_line(b.get("text")),
            "page_idx": b.get("page_idx"),
            "children": [],
        }
        while stack and stack[-1][0] >= level:
            stack.pop()
        if stack:
            stack[-1][1]["children"].append(node)
        else:
            roots.append(node)
        stack.append((level, node))
    return roots


def _first_line(text: Optional[str]) -> str:
    """First non-empty line of a heading's text (trimmed), for the outline label."""
    if not text:
        return ""
    for line in text.splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            return s
    return text.strip()


# ---------------------------------------------------------------------------------- #
# Smoke test (CPU-only, runs on the real DOC0001 output)
# ---------------------------------------------------------------------------------- #
if __name__ == "__main__":
    import sys

    doc_dir = sys.argv[1] if len(sys.argv) > 1 else __import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "Outputs", "sample_doc")
    print(f"[canonical] smoke: build_document({doc_dir})")

    document = build_document(doc_dir)
    print(f"  schema_version = {document['schema_version']}")
    print(f"  doc_id         = {document['doc_id']}")
    print(f"  n blocks       = {len(document['blocks'])}")
    print(f"  block[0].id    = {document['blocks'][0]['id']}  "
          f"bbox(0-1)={document['blocks'][0]['bbox']}")

    views = derive_views(document)
    print(f"\n  body_md length = {len(views['body_md'])} chars; "
          f"tables={len(views['tables'])} equations={len(views['equations'])} "
          f"figures={len(views['figures'])}")
    print("  --- body_md (first 12 lines) ---")
    for line in views["body_md"].splitlines()[:12]:
        print(f"    {line}")

    inv = derive_inventory(document)
    print("\n  --- inventory ---")
    print(json.dumps(inv, ensure_ascii=False, indent=2))

    # internal consistency
    assert inv["n_blocks"] == len(document["blocks"])
    assert sum(inv["per_type"].values()) == inv["n_blocks"]
    print("\n[canonical] OK")
