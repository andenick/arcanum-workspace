"""Synthetic producer with a HIDDEN undeclared read (expected-red fixture).

It reads spec/NOTES_UNDECLARED.txt inside try/except, the pattern that lets a room pass
silently while the real build depends on a file nobody declared.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    out = ROOT / (sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "out/result.csv")
    factor = json.loads((ROOT / "spec" / "BUILD.json").read_text(encoding="utf-8"))["factor"]
    try:
        note = (ROOT / "spec" / "NOTES_UNDECLARED.txt").read_text(encoding="utf-8")
    except OSError:
        note = ""
    del note
    with (ROOT / "sources" / "input.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["year", "value"])
        for r in rows:
            w.writerow([r["year"], f"{float(r['value']) * factor:.6f}"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
