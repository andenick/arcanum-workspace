#!/usr/bin/env python3
"""Repo-root entry point for skills/anu-publish/audit.py, aimed at this repo.

Delegation, never a second implementation: anu-doctor D22 asserts that this
file assigns SKILL_IMPL, that the path resolves, and that it defines no check
functions of its own ("Code is Source of Truth").
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_IMPL = REPO_ROOT / "skills" / "anu-publish" / "audit.py"

if not SKILL_IMPL.exists():
    print(f"audit.py not found at {SKILL_IMPL}", file=sys.stderr)
    sys.exit(1)

sys.exit(subprocess.run(
    [sys.executable, str(SKILL_IMPL), "--project", str(REPO_ROOT)] + sys.argv[1:]
).returncode)
