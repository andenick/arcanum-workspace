#!/usr/bin/env python3
"""anu-doctor framework — canonical entry point at tools/.

Framework-level canonical wrapper around the maintained implementation in
`skills/anu-doctor/check_framework.py`. Delegating
keeps both locations in lock-step (Code is Source of Truth, per
`docs/rules/anu-framework.md`).

The underlying script already supports `--json` (writes FRAMEWORK_AUDIT.json
sibling to itself); this wrapper forwards all flags transparently.

Usage:
    python check_framework.py [--json] [--fix]
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

SKILL_IMPL = (
    Path(__file__).resolve().parent.parent
    / "skills" / "anu-doctor" / "check_framework.py"
)

if not SKILL_IMPL.exists():
    sys.stderr.write(
        f"[anu-doctor] canonical implementation missing: {SKILL_IMPL}\n"
        f"  Restore the anu-doctor skill before running this wrapper.\n"
    )
    sys.exit(2)

sys.argv[0] = str(SKILL_IMPL)
try:
    runpy.run_path(str(SKILL_IMPL), run_name="__main__")
except SystemExit as e:
    sys.exit(int(e.code or 0))
