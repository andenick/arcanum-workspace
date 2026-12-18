"""Synthetic producer that reads a file by an ABSOLUTE path given on the command line.

In the clean room that path points back into the original tree, so the guard must deny it
(expected-red fixture: an undeclared read outside the room fails the replay).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    target = Path(sys.argv[sys.argv.index("--extra") + 1])
    target.read_text(encoding="utf-8")
    out = ROOT / "out" / "result.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("year,value\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
