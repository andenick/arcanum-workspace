# -*- coding: utf-8 -*-
"""DOC12 — quote gate: every quoted span in a shipped document is ledgered and verbatim.

Implements anu-docs validation rule **DOC12** (Anu v12.4).

For each named document (``.tex`` or ``.md``) the checker

1. extracts every quoted span:
   * ``.tex``  — ````…''`` (LaTeX double quotes) and ``\\enquote{…}``; ``%`` comments are ignored;
   * ``.md``   — ``"…"`` and ``\u201c…\u201d`` inline quotations, and every ``>`` blockquote
     (attribution lines that start with ``--`` / ``\u2014`` / ``\u2013`` and HTML comments are
     not part of the quotation); fenced code blocks and inline code are ignored;
2. matches each span to a row of a QUOTE_LEDGER-style CSV whose ``used_in`` names the document
   (columns ``quote_id, quote_text, source_cite_key, source_kb_path, locator, used_in,
   verified_date, verified_against_kb``). A span matches a row when, after normalisation
   (whitespace, typographic quotes/dashes, ligatures, soft hyphens), the span — split at any
   ellipsis — occurs in order inside the row's ``quote_text``;
3. re-reads the row's source **at check time** and requires the row's ``quote_text`` to occur
   verbatim in it:
   * a ``.pdf`` source is read from its page TEXT LAYER (PyMuPDF). ``locator`` may name
     ``pdf_page=N`` / ``pdf_page=N-M`` (1-based PDF page index, preferred) or ``p.N`` / ``pp.N-M``
     (read as PDF page index). A quote found in the PDF but not on the located pages FAILs
     ``locator_mismatch``;
   * any other source must be a **declared verbatim text file** (listed in ``--verbatim-list``).
     An agent-written KB digest (``FULL_TEXT*.md``, ``*digest*``, ``*summary*``, or any
     undeclared text file) is never a quote source and FAILs ``digest_source``.

Verdicts per span: ``ok`` | ``paraphrase_in_quotation_marks`` (the span resembles a ledgered
quote but is not verbatim) | ``unledgered_quotation`` | ``source_mismatch`` (ledger row not
found verbatim in its source) | ``locator_mismatch`` | ``digest_source`` | ``source_unreadable``
| ``ledger_row_incomplete``. Anything but ``ok`` FAILs the document.

The console line is counted — ``DOC12 quotes=<ok>/<n> …`` — never an adjective. A document with
no quoted span reports ``quotes=0/0`` with status ``no-quotes`` (not PASS-by-absence).

Run:
  python check_quotes.py --doc report.tex [--doc brief.md ...] --ledger QUOTE_LEDGER.csv
      [--used-in NAME] [--root DIR] [--verbatim-list FILE] [--min-words N] [--json OUT]

Exit codes: 0 PASS or no-quotes · 1 FAIL · 2 usage/input error.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

LEDGER_COLUMNS = ("quote_id", "quote_text", "source_cite_key", "source_kb_path", "locator",
                  "used_in", "verified_date", "verified_against_kb")
REQUIRED_VALUES = ("quote_id", "quote_text", "source_kb_path", "locator", "verified_date")
DIGEST_NAME_RE = re.compile(r"(^FULL_TEXT|digest|summary|synthesis)", re.I)
ELLIPSIS_RE = re.compile(r"\s*(?:\.\s?\.\s?\.|\u2026|\\ldots\{?\}?|\\dots\{?\}?|\[\s*\.\.\.\s*\])\s*")
PARAPHRASE_SIMILARITY = 0.6

# ------------------------------------------------------------------ normalisation
_TRANSLATE = {
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"',
    "\u2018": "'", "\u2019": "'", "\u201a": "'",
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2010": "-", "\u2011": "-",
    "\u00a0": " ", "\u2009": " ", "\u202f": " ",
    "\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi", "\ufb04": "ffl",
    "\u00ad": "",
}


def normalise(text: str) -> str:
    """Comparison form: typographic marks folded, LaTeX spacing/escapes removed, whitespace squashed."""
    t = text
    for a, b in _TRANSLATE.items():
        t = t.replace(a, b)
    t = t.replace("``", '"').replace("''", '"').replace("---", "-").replace("--", "-")
    t = re.sub(r"\\([%&#$_{}])", r"\1", t)
    t = re.sub(r"\\[,;:! ]", " ", t)
    t = t.replace("~", " ")
    return re.sub(r"\s+", " ", t).strip()


def dehyphenate(text: str) -> str:
    """Join words split across PDF lines ("con-\\nstruction" -> "construction")."""
    return re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)


# ------------------------------------------------------------------ span extraction
@dataclass
class Span:
    text: str
    line: int
    kind: str


def _strip_tex_comments(text: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in text.splitlines())


def extract_tex(text: str) -> list[Span]:
    body = _strip_tex_comments(text)
    spans = []
    for m in re.finditer(r"``(.+?)''", body, re.S):
        spans.append(Span(m.group(1), body.count("\n", 0, m.start()) + 1, "tex-``''"))
    for m in re.finditer(r"\\enquote\{([^{}]*)\}", body):
        spans.append(Span(m.group(1), body.count("\n", 0, m.start()) + 1, "tex-enquote"))
    return spans


def _blank_code(text: str) -> str:
    """Replace fenced code blocks and inline code with spaces (line numbers preserved)."""
    def blank(m: re.Match) -> str:
        return re.sub(r"[^\n]", " ", m.group(0))
    text = re.sub(r"^(```|~~~).*?^\1[^\n]*$", blank, text, flags=re.S | re.M)
    text = re.sub(r"`[^`\n]+`", blank, text)
    return re.sub(r"<!--.*?-->", blank, text, flags=re.S)


def extract_md(text: str) -> list[Span]:
    body = _blank_code(text)
    spans: list[Span] = []
    lines = body.splitlines()
    block: list[str] = []
    start = 0
    non_quote_lines: list[str] = []

    def flush() -> None:
        joined = " ".join(x for x in block if x.strip())
        if joined.strip():
            spans.append(Span(joined, start + 1, "md-blockquote"))
        block.clear()

    for i, ln in enumerate(lines):
        m = re.match(r"^\s*>\s?(.*)$", ln)
        if m:
            content = m.group(1).strip()
            if not block:
                start = i
            if not content:            # "> " paragraph break inside one blockquote
                continue
            if re.match(r"^(--|\u2014|\u2013|-\s)", content):   # attribution line
                continue
            block.append(content)
            non_quote_lines.append("")
        else:
            if block:
                flush()
            non_quote_lines.append(ln)
    if block:
        flush()
    prose = "\n".join(non_quote_lines)
    for m in re.finditer(r"\u201c([^\u201d]+)\u201d|\"([^\"\n]+)\"", prose):
        spans.append(Span(m.group(1) or m.group(2), prose.count("\n", 0, m.start()) + 1,
                          "md-inline"))
    return spans


def extract_spans(path: Path) -> list[Span]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".tex":
        return extract_tex(text)
    if path.suffix.lower() in (".md", ".markdown", ".txt"):
        return extract_md(text)
    raise ValueError(f"unsupported document type: {path.suffix} ({path.as_posix()})")


# ------------------------------------------------------------------ sources
def parse_pages(locator: str) -> list[int] | None:
    loc = locator or ""
    m = re.search(r"pdf_page\s*=\s*(\d+)(?:\s*-\s*(\d+))?", loc, re.I) or \
        re.search(r"\bpp?\.\s*(\d+)(?:\s*[-\u2013]\s*(\d+))?", loc, re.I)
    if not m:
        return None
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    return list(range(min(a, b), max(a, b) + 1))


@dataclass
class SourceReader:
    root: Path
    verbatim: set[str] = field(default_factory=set)
    _pdf: dict[str, list[str]] = field(default_factory=dict)

    def resolve(self, raw: str) -> Path:
        p = Path(raw.strip())
        return p if p.is_absolute() else (self.root / p)

    def pdf_pages(self, path: Path) -> list[str]:
        key = path.as_posix()
        if key not in self._pdf:
            import fitz  # PyMuPDF — text layer only, never an OCR or a digest
            with fitz.open(path) as doc:
                self._pdf[key] = [page.get_text() for page in doc]
        return self._pdf[key]

    def is_declared_verbatim(self, path: Path) -> bool:
        return path.resolve().as_posix().lower() in self.verbatim

    def verify(self, quote_text: str, raw_path: str, locator: str) -> tuple[str, str]:
        """Return (verdict, detail). verdict 'ok' only if quote_text is verbatim in the source."""
        path = self.resolve(raw_path)
        want = normalise(quote_text).strip('"')
        if not path.exists():
            return "source_unreadable", f"source not found: {path.as_posix()}"
        if path.suffix.lower() == ".pdf":
            try:
                pages = self.pdf_pages(path)
            except Exception as exc:  # unreadable source is a failure, never a pass
                return "source_unreadable", f"{type(exc).__name__}: {exc}"[:200]
            located = parse_pages(locator)

            def found_in(texts: list[str]) -> bool:
                blob = "\n".join(texts)
                return want in normalise(blob) or want in normalise(dehyphenate(blob))
            if located:
                chosen = [pages[i - 1] for i in located if 1 <= i <= len(pages)]
                if chosen and found_in(chosen):
                    return "ok", f"pdf text layer pages {located[0]}-{located[-1]}"
                if found_in(pages):
                    return "locator_mismatch", (f"quote is in the PDF text layer but not on the "
                                                f"located page(s) {located}")
                return "source_mismatch", f"not verbatim on pages {located} nor elsewhere in the PDF"
            if found_in(pages):
                return "ok", "pdf text layer (whole document; locator names no page)"
            return "source_mismatch", "not verbatim anywhere in the PDF text layer"
        if DIGEST_NAME_RE.search(path.name) and not self.is_declared_verbatim(path):
            return "digest_source", (f"{path.name} is an agent-written KB digest, never a quote "
                                     "source; re-read the page text layer or a declared verbatim file")
        if not self.is_declared_verbatim(path):
            return "digest_source", (f"{path.name} is not a PDF and not declared verbatim "
                                     "(--verbatim-list); undeclared text is not a quote source")
        text = path.read_text(encoding="utf-8", errors="replace")
        if want in normalise(text) or want in normalise(dehyphenate(text)):
            return "ok", "declared verbatim text file"
        return "source_mismatch", "not verbatim in the declared verbatim text file"


# ------------------------------------------------------------------ ledger
def read_ledger(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in LEDGER_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"ledger {path.as_posix()} lacks required columns {missing}")
        return list(reader)


def used_in_matches(cell: str, name: str) -> bool:
    tokens = [t.strip() for t in re.split(r"[;,|]", cell or "") if t.strip()]
    return any(t == name or Path(t).name == name or Path(t).stem == name for t in tokens)


def span_in_quote(span_norm: str, quote_norm: str) -> bool:
    """Each ellipsis-separated fragment of the span occurs in the ledgered quote, in order."""
    frags = [f.strip(" \"'.,;:") for f in ELLIPSIS_RE.split(span_norm)]
    frags = [f for f in frags if f]
    if not frags:
        return False
    pos = 0
    for f in frags:
        at = quote_norm.find(f, pos)
        if at < 0:
            return False
        pos = at + len(f)
    return True


# ------------------------------------------------------------------ main check
def check_document(doc: Path, ledger_rows: list[dict], used_in: str, reader: SourceReader,
                   min_words: int = 1) -> dict:
    spans = extract_spans(doc)
    rows = [r for r in ledger_rows if used_in_matches(r.get("used_in", ""), used_in)]
    verified: dict[str, tuple[str, str]] = {}
    results, exempt = [], []
    matched_rows: set[str] = set()
    for sp in spans:
        norm = normalise(sp.text).strip('"')
        if len(norm.split()) < min_words:
            exempt.append({"line": sp.line, "span": norm})
            continue
        hit = next((r for r in rows if span_in_quote(norm, normalise(r["quote_text"]).strip('"'))),
                   None)
        rec = {"line": sp.line, "kind": sp.kind, "span": norm[:160]}
        if hit is None:
            best, best_id = 0.0, None
            for r in rows:
                s = difflib.SequenceMatcher(None, norm.lower(),
                                            normalise(r["quote_text"]).lower()).ratio()
                if s > best:
                    best, best_id = s, r["quote_id"]
            if best >= PARAPHRASE_SIMILARITY:
                rec.update(verdict="paraphrase_in_quotation_marks", nearest_quote_id=best_id,
                           similarity=round(best, 3),
                           detail="text inside quotation marks is not verbatim; quote exactly or "
                                  "remove the quotation marks")
            else:
                rec.update(verdict="unledgered_quotation",
                           detail=f"no QUOTE_LEDGER row with used_in={used_in!r} contains this span")
            results.append(rec)
            continue
        qid = hit["quote_id"]
        matched_rows.add(qid)
        rec["quote_id"] = qid
        empty = [c for c in REQUIRED_VALUES if not (hit.get(c) or "").strip()]
        if empty:
            rec.update(verdict="ledger_row_incomplete", detail=f"empty ledger fields {empty}")
        else:
            if qid not in verified:
                verified[qid] = reader.verify(hit["quote_text"], hit["source_kb_path"],
                                              hit["locator"])
            verdict, detail = verified[qid]
            rec.update(verdict=verdict, detail=detail, source_kb_path=hit["source_kb_path"],
                       locator=hit["locator"])
        results.append(rec)
    n = len(results)
    ok = sum(1 for r in results if r["verdict"] == "ok")
    status = "no-quotes" if n == 0 else ("PASS" if ok == n else "FAIL")
    unused = sorted(r["quote_id"] for r in rows if r["quote_id"] not in matched_rows)
    return {"document": doc.as_posix(), "used_in": used_in, "quotes_found": n, "quotes_ok": ok,
            "gate_line": f"quotes={ok}/{n}", "status": status,
            "exempt_short_spans": exempt, "ledger_rows_for_document": len(rows),
            "ledger_rows_unused": unused, "results": results}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="check_quotes.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", action="append", required=True, help=".tex or .md (repeatable)")
    ap.add_argument("--ledger", required=True, help="QUOTE_LEDGER-style CSV")
    ap.add_argument("--used-in", default=None,
                    help="used_in token naming the document (default: each document's file stem)")
    ap.add_argument("--root", default=".", help="root for relative source_kb_path values")
    ap.add_argument("--verbatim-list", default=None,
                    help="file listing declared verbatim text sources, one path per line (# comments)")
    ap.add_argument("--min-words", type=int, default=1,
                    help="spans shorter than this are listed as exempt, never silently dropped")
    ap.add_argument("--json", default=None, help="write the full result as JSON here")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    try:
        ledger = read_ledger(Path(args.ledger).resolve())
    except (OSError, ValueError) as exc:
        print(f"ABORT: {exc}", file=sys.stderr)
        return 2
    verbatim: set[str] = set()
    if args.verbatim_list:
        for ln in Path(args.verbatim_list).read_text(encoding="utf-8").splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln:
                p = Path(ln)
                verbatim.add((p if p.is_absolute() else root / p).resolve().as_posix().lower())
    reader = SourceReader(root=root, verbatim=verbatim)
    reports = []
    for d in args.doc:
        doc = Path(d).resolve()
        if not doc.exists():
            print(f"ABORT: document not found: {doc.as_posix()}", file=sys.stderr)
            return 2
        try:
            reports.append(check_document(doc, ledger, args.used_in or doc.stem, reader,
                                          args.min_words))
        except ValueError as exc:
            print(f"ABORT: {exc}", file=sys.stderr)
            return 2
    n = sum(r["quotes_found"] for r in reports)
    ok = sum(r["quotes_ok"] for r in reports)
    overall = "no-quotes" if n == 0 else ("PASS" if ok == n else "FAIL")
    for r in reports:
        print(f"DOC12 {r['status']} quotes={r['quotes_ok']}/{r['quotes_found']} "
              f"exempt_short={len(r['exempt_short_spans'])} {r['document']}")
        for x in r["results"]:
            if x["verdict"] != "ok":
                print(f"  line {x['line']}: {x['verdict']} — {x.get('detail', '')} :: {x['span'][:80]!r}")
    print(f"DOC12 overall={overall} quotes={ok}/{n}")
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"rule": "DOC12", "overall": overall,
                                   "gate_line": f"quotes={ok}/{n}", "documents": reports},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if overall == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
