"""Shared fixtures: synthetic source trees only (neutral 'acme' / 'widget' names)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
FIX = HERE / "fixtures"

sys.path.insert(0, str(SCRIPTS))
import _gcommon as gc  # noqa: E402,F401

BLOB = b"\x00\x01ACMEROOT/\r\n\xff\xfe"


def run(script: str, *args, env_extra: dict | None = None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPTS / script), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", env=env,
    )


@pytest.fixture()
def src_root(tmp_path: Path) -> Path:
    """Copy fixtures/src into tmp, turning *.src files back into their real names."""
    dst = tmp_path / "src"
    for f in (FIX / "src").rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(FIX / "src")
        target = dst / rel
        if f.suffix == ".src":
            target = target.with_suffix(".md")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, target)
    blob = dst / "skills-src" / "widget-core" / "assets" / "blob.bin"
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(BLOB)
    return dst


def build(manifest: str, src: Path, out: Path, *extra):
    return run("genericize.py", FIX / "manifests" / manifest, "--out", out, "--source-root", src, *extra)


@pytest.fixture()
def packages(tmp_path: Path, src_root: Path) -> Path:
    pk = tmp_path / "packages"
    for name in ("widget-core", "widget-extras"):
        r = build(f"{name}.toml", src_root, pk / name)
        assert r.returncode == 0, r.stderr
    return pk


@pytest.fixture()
def private_record(tmp_path: Path) -> Path:
    return tmp_path / "private" / "release.private.json"


@pytest.fixture()
def repos(tmp_path: Path, packages: Path, private_record: Path) -> Path:
    out = tmp_path / "repos"
    r = run("assemble.py", FIX / "manifests" / "release.toml", "--packages", packages, "--repos", out,
            "--private-record", private_record)
    assert r.returncode == 0, r.stderr
    return out


def overlay_manifest(tmp_path: Path, upstream: str = '["skills-src/widget-core/references/guide.md", "skills-src/nameless/**"]',
                     name: str = "widget-core") -> Path:
    """widget-core manifest plus an [overlay] pointing at the fixture overlay folder."""
    base = (FIX / "manifests" / f"{name}.toml").read_text(encoding="utf-8")
    extra = (f'\n[overlay]\nroot = "{(FIX / "overlay").as_posix()}"\n\n[[overlay.map]]\n'
             f'src = "widget-core/**"\ndest = "skills/widget-core/"\nupstream = {upstream}\n')
    m = tmp_path / "overlay-manifest.toml"
    m.write_text(base + extra, encoding="utf-8")
    return m


def write_denylist(tmp_path: Path, lines=(r"\bSecretCorp\b",)) -> Path:
    p = tmp_path / "deny.txt"
    p.write_text("# fixture denylist\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return p


def gate_findings(json_path: Path) -> list[dict]:
    return json.loads(json_path.read_text(encoding="utf-8"))["findings"]
