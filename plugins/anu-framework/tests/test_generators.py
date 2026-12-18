"""Smoke tests for the Anu Framework's executable scripts.

Covered scripts (one per skill, see SCRIPTS):
  - anu-drive/generate_drive_package.py
  - anu-archive/generate_archive_package.py
  - anu-publish/generate_publish_package.py
  - anu-doctor/check_framework.py
  - anu-replicator/cleanroom_replay.py   (v12.4)
  - anu-build/build.py                   (v12.4)

This catches the most common breakage — syntax errors, bad imports, a
broken argparse — without needing a fixture project. anu-doctor is
additionally run for real (it is read-only and audits the live framework)
and must exit 0.

Run:
    pytest tests/test_generators.py
or, without pytest:
    python tests/test_generators.py
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"

SCRIPTS = {
    "anu-drive": "generate_drive_package.py",
    "anu-archive": "generate_archive_package.py",
    "anu-publish": "generate_publish_package.py",
    "anu-doctor": "check_framework.py",
    # Anu v12.4: the clean-room
    # replay tool and the anu-build CLI join the --help smoke.
    "anu-replicator": "cleanroom_replay.py",
    "anu-build": "build.py",
}


def _script_path(skill: str) -> Path:
    return SKILLS_DIR / skill / SCRIPTS[skill]


def test_all_scripts_exist() -> None:
    """Every skill that claims to ship a script actually ships it."""
    missing = [s for s in SCRIPTS if not _script_path(s).exists()]
    assert not missing, f"missing generator scripts: {missing}"


def test_all_scripts_parse() -> None:
    """Every script is syntactically valid Python."""
    errors = []
    for skill in SCRIPTS:
        path = _script_path(skill)
        if not path.exists():
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            errors.append(f"{skill}/{SCRIPTS[skill]}: {exc}")
    assert not errors, f"syntax errors: {errors}"


def test_all_scripts_have_help() -> None:
    """Every script's argparse is wired — `--help` exits 0 and prints usage.

    The generous timeout (240s) accommodates cold `pandas` imports on slow
    Windows I/O — observed at ~2 min wall-clock with near-zero CPU. The
    test verifies argparse is wired, not import speed.
    """
    errors = []
    for skill in SCRIPTS:
        path = _script_path(skill)
        if not path.exists():
            continue
        proc = subprocess.run(
            [sys.executable, str(path), "--help"],
            capture_output=True, text=True, timeout=240,
            env={"PYTHONIOENCODING": "utf-8", **_os_environ()},
        )
        if proc.returncode != 0 or "usage" not in (proc.stdout + proc.stderr).lower():
            errors.append(f"{skill}/{SCRIPTS[skill]}: --help rc={proc.returncode}")
    assert not errors, f"--help failures: {errors}"


def test_anu_doctor_passes() -> None:
    """anu-doctor must report the live framework as consistent (exit 0).

    This is the framework's own integration test — if it fails, a skill
    version, a `requires:`, a cross-reference, or the stage map has drifted.
    """
    path = _script_path("anu-doctor")
    if not path.exists():
        return
    proc = subprocess.run(
        [sys.executable, str(path)],
        capture_output=True, text=True, timeout=120,
        env={"PYTHONIOENCODING": "utf-8", **_os_environ()},
    )
    assert proc.returncode == 0, (
        f"anu-doctor reports framework inconsistency:\n{proc.stdout}\n{proc.stderr}"
    )


def _os_environ() -> dict:
    import os
    return dict(os.environ)


if __name__ == "__main__":
    failures = 0
    for name, fn in [
        ("scripts exist", test_all_scripts_exist),
        ("scripts parse", test_all_scripts_parse),
        ("scripts --help", test_all_scripts_have_help),
        ("anu-doctor passes", test_anu_doctor_passes),
    ]:
        try:
            fn()
            print(f"  PASS  {name}")
        except AssertionError as exc:
            failures += 1
            print(f"  FAIL  {name}: {exc}")
    print()
    if failures:
        print(f"{failures} test(s) failed.")
        sys.exit(1)
    print("All generator smoke tests passed.")
    sys.exit(0)
