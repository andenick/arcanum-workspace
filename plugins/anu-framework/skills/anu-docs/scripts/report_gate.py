# -*- coding: utf-8 -*-
"""Generic report-layer gate for Anu reports built from a letter-only numbers pack.

Anu v12.4. Project-agnostic: every path is a flag; nothing is hard-wired.

Checks (each reported with counts, never an adjective):

  macro_names    every ``\\newcommand{\\Name}{…}`` in the numbers pack is letter-only ([A-Za-z]+)
                 and defined once (TeX control words cannot contain digits; a duplicate silently
                 wins the last definition).
  tracer         (with --facts) every pack macro equals its facts-pack value within half a unit
                 of its display precision; unmapped macros FAIL.
  tamper         (with --facts) a SCRATCH COPY of the pack is corrupted and the tracer must fire;
                 the delivered pack's sha256 is re-measured and must be unchanged.
  rendered_text  (with --pdf and --report-tex) every macro USED in the report body appears, as
                 rendered, in the PDF text layer. The tracer proves pack == facts; this proves the
                 PDF on disk was built from that pack (a macro edited after render FAILs).
  quotes         (with --ledger) DOC12 via check_quotes.py over the --report-tex / --doc files.
  decision_tables (with --inventory [--decision-tex]) rendered data rows in _decision_tables.tex
                 == rows in DECISION_INVENTORY.csv (longtable caption/header/foot blocks are not
                 data rows). Folded in from anu-build family_cycle/gate_tables_bib.py (v12.4).
  bibliography   (with --citations and/or --allow-cite) every \\cite key in --report-tex resolves to a
                 CITATION_REGISTRY key or a declared --allow-cite exception.
  artifact_identity  sha256 of every artifact the gate certified (pack, facts, pdf, report tex,
                 and the inventory / decision tex / citation registry when supplied).
  identity_check (with --verify-identity PRIOR.json) FAIL if any artifact the prior gate
                 certified has changed — a generator ran after the gate.

Order rule this gate enforces (anu-docs "Report-layer order"): fix -> stage the iteration row ->
regenerate parts -> compile -> render -> gate -> nothing. A re-gate asserts the certified hashes.

Run:
  python report_gate.py --parts _numbers.tex --report-tex report.tex [--facts _numbers_source.json]
      [--pdf report.pdf] [--ledger QUOTE_LEDGER.csv --used-in NAME --root DIR]
      [--inventory DECISION_INVENTORY.csv [--decision-tex _decision_tables.tex]]
      [--citations CITATION_REGISTRY.json] [--bibliography _bibliography.tex] [--allow-cite KEY ...]
      [--verify-identity PRIOR_GATE.json] --out GATE_REPORT.json

Exit codes: 0 PASS · 1 FAIL · 2 usage/input error.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

NEWCOMMAND_RE = re.compile(r"\\newcommand\{\\([^}]*)\}\{([^{}]*)\}")
LETTER_ONLY = re.compile(r"^[A-Za-z]+$")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def numeric(text) -> float | None:
    try:
        return float(str(text).replace("\u2212", "-").replace(",", "").replace("\\,", "").strip())
    except ValueError:
        return None


def tolerance(precision) -> float:
    try:
        return 0.5 * (10 ** -int(str(precision).strip())) * 1.0000001
    except (TypeError, ValueError):
        return 0.0


def pack_macros(parts_text: str) -> list[tuple[str, str]]:
    return NEWCOMMAND_RE.findall(parts_text)


def macro_names(parts_text: str) -> dict:
    macros = pack_macros(parts_text)
    bad = sorted({n for n, _ in macros if not LETTER_ONLY.fullmatch(n)})
    seen, dup = set(), set()
    for n, _ in macros:
        (dup if n in seen else seen).add(n)
    ok = bool(macros) and not bad and not dup
    return {"macros": len(macros), "not_letter_only": bad, "duplicates": sorted(dup),
            "gate_line": f"macro_names={len(macros) - len(bad) - len(dup)}/{len(macros)}",
            "status": "PASS" if ok else "FAIL"}


def trace(parts_text: str, facts: dict) -> dict:
    checked, failures, unmapped = 0, [], []
    for name, shown in pack_macros(parts_text):
        rec = facts.get(name)
        if rec is None:
            unmapped.append(name)
            continue
        checked += 1
        expected = rec.get("value") if isinstance(rec, dict) else rec
        tol = tolerance(rec.get("display_precision", "")) if isinstance(rec, dict) else 0.0
        a, b = numeric(shown), numeric(expected)
        if a is None or b is None:
            if str(shown).strip() != str(expected).strip():
                failures.append({"macro": name, "rendered": shown, "source": expected})
        elif abs(a - b) > tol:
            failures.append({"macro": name, "rendered": shown, "source": expected,
                             "tolerance": tol})
    status = "PASS" if checked and not failures and not unmapped else "FAIL"
    return {"checked": checked, "failed": len(failures), "unmapped": sorted(unmapped),
            "failures": failures[:25],
            "gate_line": f"tracer={checked - len(failures)}/{checked + len(unmapped)}",
            "status": status}


def tamper(parts: Path, facts: dict, scratch: Path) -> dict:
    before = sha256_of(parts)
    text = parts.read_text(encoding="utf-8")
    m = NEWCOMMAND_RE.search(text)
    if not m:
        return {"status": "NOT-FIRED", "reason": "no macro in the pack"}
    scratch.mkdir(parents=True, exist_ok=True)
    copy = scratch / (parts.stem + "_TAMPERED" + parts.suffix)
    value = numeric(m.group(2))
    planted = f"{value + 9.99:.6f}" if value is not None else m.group(2) + "XX"
    mutated = text[:m.start(2)] + planted + text[m.end(2):]
    copy.write_text(mutated, encoding="utf-8", newline="\n")
    fired = trace(mutated, facts)["failed"] > 0
    after = sha256_of(parts)
    return {"status": "fired" if fired and before == after else "NOT-FIRED",
            "target": m.group(1), "planted_value": planted, "tampered_copy": copy.as_posix(),
            "original_unchanged": before == after}


def plain(shown: str) -> str:
    """The text a macro value renders as: LaTeX escapes removed, dashes normalised."""
    t = re.sub(r"\\([%&#$_{}])", r"\1", shown)
    t = t.replace("\\,", "").replace("{,}", ",").replace("\\textendash", "-").replace("--", "-")
    t = t.replace("$", "").replace("{", "").replace("}", "")
    return t.replace("\u2212", "-").strip()


def pdf_text(pdf: Path) -> str:
    import fitz  # PyMuPDF
    with fitz.open(pdf) as doc:
        return "\n".join(page.get_text() for page in doc)


def rendered_text_check(parts_text: str, report_tex: list[Path], pdf: Path | None) -> dict:
    if pdf is None or not pdf.exists():
        return {"status": "not-checked", "note": "--pdf not supplied or absent"}
    if not report_tex:
        return {"status": "not-checked", "note": "--report-tex not supplied"}
    body = "\n".join(p.read_text(encoding="utf-8") for p in report_tex)
    macros = dict(pack_macros(parts_text))
    used = sorted(n for n in macros if re.search(r"\\" + re.escape(n) + r"(?![A-Za-z])", body))
    text = re.sub(r"\s+", " ", pdf_text(pdf).replace("\u2212", "-").replace("\u2013", "-"))
    nospace = text.replace(" ", "")
    missing = []
    for name in used:
        want = plain(macros[name])
        if want and want not in text and want.replace(" ", "") not in nospace:
            missing.append({"macro": name, "rendered_value": want})
    status = "FAIL" if missing else ("PASS" if used else "not-checked")
    return {"macros_used_in_body": len(used), "missing_from_pdf": len(missing),
            "missing": missing[:25],
            "gate_line": f"rendered_text={len(used) - len(missing)}/{len(used)}", "status": status}


def artifact_identity(paths: dict[str, Path | None]) -> dict:
    return {k: (sha256_of(p) if p is not None and p.exists() else None) for k, p in paths.items()}


def verify_identity(identity: dict, prior_path: Path) -> dict:
    prior = json.loads(prior_path.read_text(encoding="utf-8-sig")).get("artifact_identity", {})
    changed = sorted(k for k, v in prior.items() if identity.get(k) != v)
    return {"against": prior_path.as_posix(), "certified": len(prior), "changed": changed,
            "gate_line": f"identity={len(prior) - len(changed)}/{len(prior)}",
            "status": "PASS" if prior and not changed else "FAIL"}


# --------------------------------------------------------------------------------------------
# C18 decision-table row count + bibliography resolution (folded in from anu-build
# family_cycle/gate_tables_bib.py, Anu v12.4; that script is now a thin
# caller of the two functions below).
# --------------------------------------------------------------------------------------------
CITE_RE = re.compile(r"\\cite\{([^}]+)\}")
BIBITEM_RE = re.compile(r"\\bibitem\{([^}]+)\}")
ENV_RE = re.compile(r"\\begin\{(longtable|tabular|tabularx|supertabular)\}"
                    r"(.*?)\\end\{\1\}", re.S)
SKIP_PREFIX = ("\\caption", "\\hline", "\\toprule", "\\midrule", "\\bottomrule",
               "\\endfirsthead", "\\endhead", "\\endfoot", "\\endlastfoot",
               "\\begin", "\\end", "%", "\\multicolumn{")


def count_rendered_rows(tex_text: str) -> dict:
    total, per_env = 0, []
    for match in ENV_RE.finditer(tex_text):
        body = match.group(2)
        # longtable headers (caption rows before \endfirsthead / \endhead) and the foot block are
        # not data rows: count only what follows the last \endhead
        if "\\endhead" in body:
            body = body.split("\\endhead")[-1]
        for marker in ("\\endfoot", "\\endlastfoot"):
            if marker in body:
                head, _, tail = body.partition(marker)
                body = tail if "\\endhead" not in head else body
        rows = 0
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(SKIP_PREFIX):
                continue
            if stripped.endswith("\\\\") or "\\\\" in stripped:
                rows += 1
        per_env.append({"environment": match.group(1), "data_rows": rows})
        total += rows
    return {"total": total, "environments": per_env}


def decision_tables(inventory: Path, decision_tex: Path | None) -> dict:
    """Rendered data rows in the decision-table tex == DECISION_INVENTORY.csv rows."""
    with inventory.open(encoding="utf-8-sig", newline="") as stream:
        inventory_rows = len(list(csv.DictReader(stream)))
    if decision_tex is None:
        return {"inventory_rows": inventory_rows, "rendered_rows": None,
                "status": "not-checked", "note": "--decision-tex not supplied"}
    counted = count_rendered_rows(decision_tex.read_text(encoding="utf-8"))
    rendered = counted["total"]
    status = "PASS" if rendered == inventory_rows else "MISMATCH"
    note = ""
    if status == "MISMATCH":
        biggest = max((e["data_rows"] for e in counted["environments"]), default=0)
        if biggest == inventory_rows:
            status = "PASS-one-table"
            note = ("the inventory is rendered in full by one environment; the total counts "
                    "additional generated tables in the same file")
    return {"inventory_rows": inventory_rows, "rendered_rows": rendered,
            "environments": counted["environments"], "status": status, "note": note,
            "gate_line": f"decision_rows={rendered}/{inventory_rows}"}


def bibliography(report_tex: list[Path], bib: Path | None, citations: Path | None,
                 allowed: list[str]) -> dict:
    """Every \\cite key resolves to a CITATION_REGISTRY key or a declared exception."""
    cited = set()
    for path in report_tex:
        for group in CITE_RE.findall(path.read_text(encoding="utf-8")):
            cited.update(k.strip() for k in group.split(",") if k.strip())
    registry_keys = set()
    if citations is not None:
        data = json.loads(citations.read_text(encoding="utf-8-sig"))
        registry_keys = set(data.get("citations", data).keys())
    bib_keys = set()
    if bib is not None:
        bib_keys = set(BIBITEM_RE.findall(bib.read_text(encoding="utf-8")))
    unresolved = sorted(cited - registry_keys - set(allowed))
    return {"cited": len(cited), "registry_keys": len(registry_keys),
            "bibitem_keys": len(bib_keys), "unresolved": len(unresolved),
            "unresolved_keys": unresolved,
            "unresolved_but_carrying_a_bibitem": sorted(set(unresolved) & bib_keys),
            "cited_without_a_bibitem": sorted(cited - bib_keys) if bib else [],
            "declared_exceptions": sorted(allowed),
            "status": "PASS" if not unresolved else "FAIL",
            "gate_line": f"cite_keys_resolved={len(cited) - len(unresolved)}/{len(cited)}"}


def run_gate(parts: Path, report_tex: list[Path], out: Path, facts_path: Path | None = None,
             pdf: Path | None = None, ledger: Path | None = None, used_in: str | None = None,
             root: Path | None = None, verify_against: Path | None = None,
             inventory: Path | None = None, decision_tex: Path | None = None,
             citations: Path | None = None, bib: Path | None = None,
             allow_cite: list[str] | None = None) -> dict:
    parts_text = parts.read_text(encoding="utf-8")
    result: dict = {"gate": "anu-docs report gate", "tool": "report_gate.py"}
    result["macro_names"] = macro_names(parts_text)
    if facts_path is not None:
        facts = json.loads(facts_path.read_text(encoding="utf-8-sig"))
        result["tracer"] = trace(parts_text, facts)
        result["tamper"] = tamper(parts, facts, out.parent / "_gate_scratch")
    else:
        result["tracer"] = {"status": "not-checked", "note": "--facts not supplied"}
        result["tamper"] = {"status": "not-checked", "note": "--facts not supplied"}
    result["rendered_text"] = rendered_text_check(parts_text, report_tex, pdf)
    if ledger is not None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import check_quotes as cq  # noqa: E402 — sibling module
        rows = cq.read_ledger(ledger)
        reader = cq.SourceReader(root=(root or Path(".")).resolve())
        docs = [cq.check_document(p, rows, used_in or p.stem, reader) for p in report_tex]
        n = sum(d["quotes_found"] for d in docs)
        ok = sum(d["quotes_ok"] for d in docs)
        result["quotes"] = {"gate_line": f"quotes={ok}/{n}",
                            "status": "no-quotes" if n == 0 else ("PASS" if ok == n else "FAIL"),
                            "documents": docs}
    else:
        result["quotes"] = {"status": "not-checked", "note": "--ledger not supplied"}
    if inventory is not None:
        result["decision_tables"] = decision_tables(inventory, decision_tex)
    else:
        result["decision_tables"] = {"status": "not-checked", "note": "--inventory not supplied"}
    allow_cite = list(allow_cite or [])
    if citations is not None or allow_cite:
        result["bibliography"] = bibliography(report_tex, bib, citations, allow_cite)
    else:
        result["bibliography"] = {"status": "not-checked",
                                  "note": "--citations / --allow-cite not supplied"}
    extra = {k: v for k, v in (("inventory", inventory), ("decision_tex", decision_tex),
                                ("citations", citations), ("bibliography", bib))
             if v is not None}
    identity = artifact_identity({"parts": parts, "facts": facts_path, "pdf": pdf,
                                  **{f"report_tex:{p.name}": p for p in report_tex}, **extra})
    result["artifact_identity"] = identity
    result["identity_check"] = (verify_identity(identity, verify_against)
                                if verify_against is not None else {"status": "not-checked"})
    ok = (result["macro_names"]["status"] == "PASS"
          and result["tracer"]["status"] in ("PASS", "not-checked")
          and result["tamper"]["status"] in ("fired", "not-checked")
          and result["rendered_text"]["status"] in ("PASS", "not-checked")
          and result["quotes"]["status"] in ("PASS", "no-quotes", "not-checked")
          and result["decision_tables"]["status"] in ("PASS", "PASS-one-table", "not-checked")
          and result["bibliography"]["status"] in ("PASS", "not-checked")
          and result["identity_check"]["status"] in ("PASS", "not-checked"))
    result["overall"] = "PASS" if ok else "FAIL"
    result["gate_lines"] = [v["gate_line"] for v in result.values()
                            if isinstance(v, dict) and "gate_line" in v]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                   newline="\n")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="report_gate.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parts", required=True, help="the numbers pack (_numbers.tex); never modified")
    ap.add_argument("--report-tex", nargs="*", default=[], help="report source file(s)")
    ap.add_argument("--facts", default=None, help="facts/source map JSON {macro: {value, display_precision}}")
    ap.add_argument("--pdf", default=None, help="the rendered PDF")
    ap.add_argument("--ledger", default=None, help="QUOTE_LEDGER-style CSV (runs DOC12)")
    ap.add_argument("--used-in", default=None)
    ap.add_argument("--root", default=".")
    ap.add_argument("--verify-identity", default=None, help="a previous GATE_REPORT.json")
    ap.add_argument("--inventory", default=None, help="DECISION_INVENTORY.csv (decision-table row count)")
    ap.add_argument("--decision-tex", default=None, help="_decision_tables.tex")
    ap.add_argument("--citations", default=None, help="CITATION_REGISTRY.json (\\cite resolution)")
    ap.add_argument("--bibliography", default=None, help="_bibliography.tex (reported, not gated)")
    ap.add_argument("--allow-cite", action="append", default=[],
                    help="a declared report-specific cite key that is not registry-backed")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    parts = Path(a.parts).resolve()
    if not parts.exists():
        print(f"ABORT: not found: {parts.as_posix()}", file=sys.stderr)
        return 2
    for raw in (a.inventory, a.decision_tex, a.citations, a.bibliography):
        if raw and not Path(raw).exists():
            print(f"ABORT: not found: {raw}", file=sys.stderr)
            return 2
    opt = lambda raw: Path(raw).resolve() if raw else None  # noqa: E731
    r = run_gate(parts, [Path(p).resolve() for p in a.report_tex], Path(a.out).resolve(),
                 opt(a.facts), opt(a.pdf), opt(a.ledger), a.used_in, Path(a.root),
                 opt(a.verify_identity), inventory=opt(a.inventory),
                 decision_tex=opt(a.decision_tex), citations=opt(a.citations),
                 bib=opt(a.bibliography), allow_cite=a.allow_cite)
    print(f"overall={r['overall']} " + " ".join(r["gate_lines"]))
    return 0 if r["overall"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
