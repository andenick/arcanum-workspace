#!/usr/bin/env python3
"""kbip_intake_check.py — post-copy validity census for KB tree intakes.

the F1 lesson — a timeout-killed
copytree leaves PARTIAL trees that pass presence checks. This utility census-validates
every doc tree an intake (LAND/swap/migration) just touched: manifest parses, READ_METHOD
parses, RDB_METADATA line-count == table-CSV count, FULL_TEXT present. Exit 1 with a
named offender list on any failure — wire it after every bulk copy.

Usage:
    python kbip_intake_check.py <kb_root> [doc_id ...]   # all docs, or just the named ones
"""
from __future__ import annotations
import json, sys
from pathlib import Path


def artifacts_dir(d: Path) -> Path:
    return d / "artifacts" if (d / "artifacts").exists() else d / "hdarp"


def check_doc(d: Path) -> list[str]:
    issues = []
    try:
        json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    except Exception as e:
        issues.append(f"manifest.json: {e}")
    try:
        rm = json.loads((d / "READ_METHOD.json").read_text(encoding="utf-8"))
        if not rm.get("read_method"):
            issues.append("READ_METHOD.json: no read_method field")
    except FileNotFoundError:
        issues.append("READ_METHOD.json: MISSING (the F1 signature — sidecars must travel with swaps)")
    except Exception as e:
        issues.append(f"READ_METHOD.json: {e}")
    hd = artifacts_dir(d)
    n_csv = len(list((hd / "CSV_Tables").glob("*.csv"))) if (hd / "CSV_Tables").exists() else 0
    rdb = d / "RDB_METADATA.jsonl"
    if rdb.exists():
        n_lines = sum(1 for _ in rdb.open(encoding="utf-8"))
        if n_lines != n_csv:
            issues.append(f"RDB_METADATA lines {n_lines} != table CSVs {n_csv}")
    if not list((hd).glob("FULL_TEXT*.md")):
        issues.append("no FULL_TEXT*.md")
    return issues


def main() -> int:
    kb = Path(sys.argv[1])
    named = sys.argv[2:]
    docs = [kb / n for n in named] if named else [p for p in kb.glob("DOC*") if p.is_dir()]
    bad = 0
    for d in docs:
        if not d.is_dir():
            print(f"BAD {d.name}: not a directory"); bad += 1; continue
        for issue in check_doc(d):
            print(f"BAD {d.name}: {issue}"); bad += 1
    print(f"[intake-check] {len(docs)} docs checked, {bad} issue(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
