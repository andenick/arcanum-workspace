#!/usr/bin/env python3
"""Self-tests for anu-doctor framework check D23 (release-version agreement).

D23 was added in the 12.3.1 maintenance release for the classic repository layout
(README headline == VERSION, VERSION's X.Y == framework line). In the plugin layout
VERSION is the calendar SUITE release, so D23 compares README headline (when one
exists) and plugin.json "version" with VERSION instead. Each test copies the files
the doctor reads into `tmp_path`; the package itself is never changed:

  1. plugin layout, plugin.json == VERSION                -> D23 PASS
  2. plugin layout, plugin.json differs from VERSION      -> D23 FAIL (expected-red)
  3. a README headline that disagrees with VERSION        -> D23 FAIL (expected-red)
  4. no VERSION file (skills-only install)                -> D23 PASS, nothing to compare
  5. classic layout, VERSION from another framework line  -> D23 FAIL (expected-red)
  6. classic layout, no README headline                   -> D23 FAIL (expected-red)

Run:  python -m pytest -q tests/test_framework_d23.py   (cwd: repository root)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _copy_repo(dest: Path, version: str | None = "2026.12.0", plugin: bool = True) -> Path:
    for name in ("skills", "docs", "tools"):
        shutil.copytree(REPO_ROOT / name, dest / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(REPO_ROOT / "README.md", dest / "README.md")
    if plugin:
        (dest / ".claude-plugin").mkdir()
        manifest = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        manifest["version"] = version or manifest.get("version", "0")
        (dest / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    if version is not None:
        (dest / "VERSION").write_text(version + "\n", encoding="utf-8")
    return dest


def _d23_lines(root: Path) -> tuple[int, list[str]]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    run = subprocess.run([sys.executable, "-B", str(root / "tools" / "check_framework.py")],
                         capture_output=True, text=True, encoding="utf-8", cwd=root, env=env)
    return run.returncode, [line for line in run.stdout.splitlines() if "D23" in line or line.startswith("        - ") and ("VERSION" in line or "headline" in line)]


def _set_headline(root: Path, text: str) -> None:
    readme = root / "README.md"
    body = readme.read_text(encoding="utf-8")
    body = re.sub(r"\*\*Version\s+[\d.]+\*\*", "", body)
    readme.write_text(f"**Version {text}**\n\n" + body, encoding="utf-8")


def test_plugin_layout_passes(tmp_path):
    code, lines = _d23_lines(_copy_repo(tmp_path))
    assert any("D23" in line and "[PASS]" in line for line in lines), lines
    assert code == 0


def test_plugin_version_differing_from_version_file_fails(tmp_path):
    root = _copy_repo(tmp_path)
    (root / "VERSION").write_text("2026.99.0\n", encoding="utf-8")
    code, lines = _d23_lines(root)
    assert code != 0
    assert any("D23" in line and "[FAIL]" in line for line in lines), lines


def test_wrong_readme_headline_fails(tmp_path):
    root = _copy_repo(tmp_path)
    _set_headline(root, "9.9")
    code, lines = _d23_lines(root)
    assert code != 0
    assert any("D23" in line and "[FAIL]" in line for line in lines), lines


def test_matching_readme_headline_passes(tmp_path):
    root = _copy_repo(tmp_path)
    _set_headline(root, "2026.12.0")
    code, lines = _d23_lines(root)
    assert code == 0
    assert any("D23" in line and "[PASS]" in line for line in lines), lines


def test_no_version_file_passes(tmp_path):
    root = _copy_repo(tmp_path, version=None)
    code, lines = _d23_lines(root)
    assert code == 0
    assert any("D23" in line and "[PASS]" in line for line in lines), lines


def test_classic_layout_version_from_another_line_fails(tmp_path):
    root = _copy_repo(tmp_path, version="11.0.0", plugin=False)
    _set_headline(root, "11.0.0")
    code, lines = _d23_lines(root)
    assert code != 0
    assert any("D23" in line and "[FAIL]" in line for line in lines), lines


def test_classic_layout_without_headline_fails(tmp_path):
    root = _copy_repo(tmp_path, version="12.4.0", plugin=False)
    code, lines = _d23_lines(root)
    assert code != 0
    assert any("D23" in line and "[FAIL]" in line for line in lines), lines
