"""C18 supplement: decision-table row count and bibliography resolution (thin caller).

Since Anu v12.4 (change request change request 4.1) the two checks live in the anu-docs report gate,
`anu-docs/scripts/report_gate.py` (`decision_tables`, `bibliography`, and the `--inventory`,
`--decision-tex`, `--citations`, `--bibliography`, `--allow-cite` flags). One report gate, not
two implementations: this script keeps its family-cycle CLI and output file for existing callers
and delegates both checks to that module. Prefer passing the flags to `report_gate.py` directly.

  decision_tables  rendered data rows in `_decision_tables.tex` == rows in DECISION_INVENTORY.csv
                   (longtable caption/header/foot blocks are not data rows);
  bibliography     every \\cite key in the report source resolves to a CITATION_REGISTRY key or a
                   declared --allow-cite exception.

Each result carries a counted gate line.

    gate_tables_bib.py --inventory DECISION_INVENTORY.csv [--decision-tex _decision_tables.tex] \
        [--report-tex report.tex ...] [--bibliography _bibliography.tex] [--citations CITATION_REGISTRY.json] \
        [--allow-cite KEY ...] --out TABLES_BIB_GATE.json
Exit codes: 0 PASS · 1 FAIL · 2 usage/input error
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

REPORT_GATE = Path(__file__).resolve().parents[2] / "anu-docs" / "scripts" / "report_gate.py"


def _report_gate():
    spec = importlib.util.spec_from_file_location("anu_docs_report_gate", REPORT_GATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_RG = _report_gate()
count_rendered_rows = _RG.count_rendered_rows
decision_tables = _RG.decision_tables
bibliography = _RG.bibliography


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gate_tables_bib.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inventory", default=None, help="DECISION_INVENTORY.csv")
    ap.add_argument("--decision-tex", default=None, help="_decision_tables.tex")
    ap.add_argument("--report-tex", nargs="*", default=[], help="tex file(s) scanned for \\cite keys")
    ap.add_argument("--bibliography", default=None, help="_bibliography.tex")
    ap.add_argument("--citations", default=None, help="CITATION_REGISTRY.json")
    ap.add_argument("--allow-cite", action="append", default=[],
                    help="a declared report-specific cite key that is not registry-backed")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    for raw in [a.inventory, a.decision_tex, a.bibliography, a.citations, *a.report_tex]:
        if raw and not Path(raw).exists():
            print(f"ABORT: not found: {raw}", file=sys.stderr)
            return 2
    tables = (decision_tables(Path(a.inventory).resolve(),
                              Path(a.decision_tex).resolve() if a.decision_tex else None)
              if a.inventory else {"status": "not-checked", "note": "--inventory not supplied"})
    bib = (bibliography([Path(p).resolve() for p in a.report_tex],
                        Path(a.bibliography).resolve() if a.bibliography else None,
                        Path(a.citations).resolve() if a.citations else None, a.allow_cite)
           if a.report_tex else {"status": "not-checked", "cited": 0, "unresolved": 0,
                                 "note": "--report-tex not supplied"})
    ok = (tables["status"] in ("PASS", "PASS-one-table", "not-checked")
          and bib["status"] in ("PASS", "not-checked")
          and not (tables["status"] == "not-checked" and bib["status"] == "not-checked"))
    report = {"gate": "C18 supplement (decision tables + bibliography)", "tool": "gate_tables_bib.py",
              "implementation": "anu-docs/scripts/report_gate.py",
              "decision_tables": tables, "bibliography": bib, "overall": "PASS" if ok else "FAIL",
              "gate_lines": [r["gate_line"] for r in (tables, bib) if "gate_line" in r]}
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"overall={report['overall']} " + " ".join(report["gate_lines"]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
