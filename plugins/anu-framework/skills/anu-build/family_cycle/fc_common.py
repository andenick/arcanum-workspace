"""Shared helpers for the anu-build family cycle ("rebuild-family" mode, C1-C21).

Every family-cycle script takes `--root <project root>` (default: the working directory) and
resolves every relative path against it. Nothing here names a project, a module or a campaign:
all such constants live in the family's FAMILY.json or on the command line.

The arm census is NOT duplicated here: `census_module()` imports the generic port shipped by
anu-extension (`anu-extension/scripts/census_arms.py`).
"""
from __future__ import annotations

import hashlib
import importlib
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS_DIR = HERE.parents[1]                      # .../.claude/skills
CENSUS_DIR = SKILLS_DIR / "anu-extension" / "scripts"
STAGES = [f"C{i}" for i in range(1, 22)]          # the canonical family cycle


def census_module():
    """The anu-extension arm census (read_arms, DuplicateArmYear, parse_series, resolve_targets…)."""
    if str(CENSUS_DIR) not in sys.path:
        sys.path.insert(0, str(CENSUS_DIR))
    return importlib.import_module("census_arms")


def project_root(value: str | os.PathLike | None) -> Path:
    """The project root every relative path hangs from (default: the working directory)."""
    return Path(value).resolve() if value else Path.cwd().resolve()


def resolve(root: Path, raw: str | os.PathLike) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else root / path


def rel(path: Path, root: Path) -> str:
    """POSIX path relative to `root`, or the absolute POSIX path when outside it."""
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(path).resolve().as_posix()


def sha_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha_file(path: Path, exclude_names: frozenset[str] = frozenset()) -> str:
    """sha256 of a file; for a directory `dir:` + sha256 of its sorted `relpath<TAB>sha256` manifest
    (files whose NAME is in `exclude_names` are left out); '' only when the path does not exist
    (a directory is never recorded as missing)."""
    path = Path(path)
    if path.is_file():
        return sha_bytes(path.read_bytes())
    if path.is_dir():
        lines = [f"{p.relative_to(path).as_posix()}\t{sha_bytes(p.read_bytes())}"
                 for p in sorted(q for q in path.rglob("*") if q.is_file() and q.name not in exclude_names)]
        return "dir:" + sha_bytes("\n".join(lines).encode("utf-8"))
    return ""


def jwrite_bytes(path: Path, payload: bytes) -> None:
    """Atomic UTF-8 write (temp file + os.replace); never a bare json.dump."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, path)


def textwrite(path: Path, text: str) -> None:
    jwrite_bytes(Path(path), text.encode("utf-8"))


def module_of_registry(path: Path) -> str:
    """Module label of a registry: the name of the directory that holds series_registry.json."""
    return Path(path).resolve().parent.name
