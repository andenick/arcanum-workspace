#!/usr/bin/env python3
"""anu-doctor project — canonical entry point at tools/.

Framework-level canonical wrapper around the maintained implementation in
`skills/anu-doctor/check_project.py`. Delegating
keeps both locations in lock-step (Code is Source of Truth, per
`docs/rules/anu-framework.md`; doctor D22 enforces that this file defines
no check logic of its own).

Every flag the skill script accepts is forwarded verbatim, including the
doctor 2.13 output switches `--json` (one JSON document on stdout, every item,
writes nothing), `--full` (no console truncation) and `--export-root <path>`
(the export P50/P51 score).

Read-only by default (Anu v12.4): the pre-v12.4 wrapper
wrote `<project>/Technical/Handoffs/ANU_DOCTOR_RUN_<UTC>.json` on every
`--json` run. That file is now written ONLY behind the explicit
`--json-out <path>` switch, which captures the skill's `--json` document and
saves it to the named path (the document is still printed to stdout).

Usage:
    python check_project.py --project <PATH> [--json] [--full] [--strict]
                            [--check P01,P02,...] [--export-root <PATH>]
                            [--write-matrix] [--stamp] [--json-out <PATH>]

`--write-matrix` and `--stamp` are the v2.8 opt-in side-effect switches. Exit
code 3 means UNSUPPORTED-LAYOUT (see the skill implementation's registry-shape
gate).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import runpy
import sys
from pathlib import Path

SKILL_IMPL = (
    Path(__file__).resolve().parent.parent
    / "skills" / "anu-doctor" / "check_project.py"
)


def build_forwarded(args: argparse.Namespace) -> list[str]:
    """The argv handed to the skill script (every doctor flag, verbatim)."""
    forwarded = ["--project", args.project]
    if args.check:
        forwarded += ["--check", args.check]
    if args.export_root:
        forwarded += ["--export-root", args.export_root]
    for flag in ("strict", "write_matrix", "stamp", "json", "full"):
        if getattr(args, flag):
            forwarded.append("--" + flag.replace("_", "-"))
    return forwarded


def _run_skill(forwarded: list[str]) -> int:
    saved = sys.argv
    sys.argv = [str(SKILL_IMPL), *forwarded]
    try:
        runpy.run_path(str(SKILL_IMPL), run_name="__main__")
        return 0
    except SystemExit as e:
        return int(e.code or 0)
    finally:
        sys.argv = saved


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="anu-doctor project (canonical wrapper)")
    p.add_argument("--project", default=".")
    p.add_argument("--check", default=None,
                   help="Comma-separated list of P##-checks (default: all)")
    p.add_argument("--strict", action="store_true",
                   help="Fail on WARN-severity hits too")
    p.add_argument("--json", action="store_true",
                   help="Print one JSON document to stdout (every item; writes nothing)")
    p.add_argument("--full", action="store_true",
                   help="Console: print every item of every check (no truncation)")
    p.add_argument("--export-root", default=None, metavar="PATH",
                   help="Export directory P50/P51 score (default: newest export)")
    p.add_argument("--json-out", default=None, metavar="PATH",
                   help="Also save the --json document to PATH (implies --json); "
                        "the only switch under which this wrapper writes a run file")
    p.add_argument("--write-matrix", action="store_true",
                   help="Also write SERIES_CORRESPONDENCE_MATRIX.json into the project (P23)")
    p.add_argument("--stamp", action="store_true",
                   help="Also write an anu_doctor_certification block into the project")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not SKILL_IMPL.exists():
        sys.stderr.write(
            f"[anu-doctor] canonical implementation missing: {SKILL_IMPL}\n"
        )
        return 2

    if args.json_out:
        args.json = True
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _run_skill(build_forwarded(args))
        text = buf.getvalue()
        sys.stdout.write(text)
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        sys.stderr.write(f"[anu-doctor] wrote {out}\n")
        return rc

    return _run_skill(build_forwarded(args))


if __name__ == "__main__":
    sys.exit(main())
