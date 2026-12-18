# -*- coding: utf-8 -*-
"""Validate the quote contract of ``*_research.json`` files (Anu v12.4).

Rules (anu-research "Quote contract"):

  RQ1  ``quote`` is verbatim only: an entry whose ``confidence`` is ``paraphrase`` or
       ``inference`` must carry its text in ``paraphrase`` (or ``content``), never in ``quote``.
  RQ2  ``verbatim_check: true`` requires non-empty ``verifier``, ``locator`` and ``checked_utc``
       (ISO-8601 UTC). A flag without its evidence is an unverified claim.
  RQ3  An agent-written KB digest is never a quote source: an entry with a non-empty ``quote``
       whose ``quote_source`` (or, absent that, ``kb_reference``) names a digest
       (``FULL_TEXT*``, ``*digest*``, ``*summary*``, ``*synthesis*``) FAILs.
  RQ4  ``confidence: exact_quote`` requires a non-empty ``quote``.

Run:  python validate_research_quotes.py <research.json | directory> [...]
Exit: 0 all pass · 1 any failure · 2 usage error.
"""
from __future__ import annotations

from datetime import datetime
import json
import re
import sys
from pathlib import Path

DIGEST_RE = re.compile(r"(^|[/\\])(FULL_TEXT[^/\\]*|[^/\\]*(digest|summary|synthesis)[^/\\]*)$", re.I)
UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|\+00:00)$")


def check_entry(e: dict) -> list[str]:
    errs = []
    eid = e.get("entry_id") or e.get("entry_type") or "?"
    for field in ("quote", "confidence"):
        if e.get(field) is not None and not isinstance(e[field], str):
            errs.append(f"{eid}: {field} must be a string or null")
    if errs:
        return errs
    quote = (e.get("quote") or "").strip()
    conf = (e.get("confidence") or "").strip()
    if quote and conf in ("paraphrase", "inference"):
        errs.append(f"RQ1 {eid}: confidence={conf} but text is in `quote`; move it to `paraphrase`")
    if conf == "exact_quote" and not quote:
        errs.append(f"RQ4 {eid}: confidence=exact_quote with an empty `quote`")
    if "verbatim_check" in e and type(e["verbatim_check"]) is not bool:
        errs.append(f"RQ2 {eid}: verbatim_check must be a boolean")
    if e.get("verbatim_check") is True:
        missing = [k for k in ("verifier", "locator", "checked_utc")
                   if not isinstance(e.get(k), str) or not e[k].strip()]
        if missing:
            errs.append(f"RQ2 {eid}: verbatim_check=true without nonempty text for {missing}")
        else:
            # The format check requires UTC. Calendar parsing also rejects dates
            # such as 31 April that would otherwise look like valid receipts.
            stamp = e["checked_utc"].strip()
            try:
                if not UTC_RE.fullmatch(stamp):
                    raise ValueError
                datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            except ValueError:
                errs.append(f"RQ2 {eid}: checked_utc must be a valid ISO-8601 UTC timestamp")
    src = str(e.get("quote_source") or e.get("kb_reference") or "").split("#", 1)[0].strip()
    if quote and src and DIGEST_RE.search(src):
        errs.append(f"RQ3 {eid}: quote sourced from an agent-written digest ({src}); re-read the "
                    "page text layer or page image")
    return errs


def check_file(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return [f"{path.name}: expected an entries array"]
    out = []
    for number, e in enumerate(data["entries"], 1):
        if not isinstance(e, dict):
            out.append(f"{path.name}: entry {number} must be an object")
        else:
            out.extend(f"{path.name}: {m}" for m in check_entry(e))
    return out


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(__doc__)
        return 2
    files: list[Path] = []
    errors: list[str] = []
    for a in args:
        p = Path(a)
        if p.is_dir():
            matches = sorted(p.glob("*_research.json"))
            if not matches:
                errors.append(f"No research files found in {p.name}")
            files.extend(matches)
        else:
            files.append(p)
    n = 0
    for f in files:
        n += 1
        if not f.is_file():
            errors.append(f"Missing required input: {f.name}")
            continue
        try:
            errors.extend(check_file(f))
        except json.JSONDecodeError as exc:
            errors.append(f"{f.name}: invalid JSON at line {exc.lineno}, column {exc.colno}")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{f.name}: unable to read input ({type(exc).__name__})")
    for e in errors:
        print("FAIL", e)
    print(f"research_quote_contract files={n} failures={len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
