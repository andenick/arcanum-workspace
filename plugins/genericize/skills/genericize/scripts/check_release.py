#!/usr/bin/env python3
"""Lockstep and currency checks for assembled repositories.

Usage:
    check_release.py --lockstep <repo_dir> [<repo_dir> ...]
    check_release.py --currency <private_record.json> [--source-root <path>] [--source-map <json>]

--lockstep: every repo has VERSION; all equal; every plugins/*/.claude-plugin/plugin.json
  version equals it; every RELEASE_MANIFEST.json is byte-identical; every plugin tree hash
  equals the manifest value. Exit 1 on any offender.
--currency: the private record (written by assemble.py --private-record) maps each plugin to
  its source_root and upstream {relpath: sha256}. Each upstream file is re-hashed and reported
  STALE (hash differs) or MISSING. Root per plugin: --source-map entry, else --source-root,
  else the recorded source_root.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gcommon as gc  # noqa: E402


def lockstep(repo_dirs: list[str]) -> int:
    bad: list[str] = []
    versions: dict[str, str] = {}
    manifests: dict[str, bytes] = {}
    for rd in repo_dirs:
        repo = Path(rd).resolve()
        name = repo.name
        vf = repo / "VERSION"
        if not vf.is_file():
            bad.append(f"{name}: VERSION missing")
        else:
            versions[name] = vf.read_text(encoding="utf-8").strip()
        mf = repo / "RELEASE_MANIFEST.json"
        if not mf.is_file():
            bad.append(f"{name}: RELEASE_MANIFEST.json missing")
        else:
            manifests[name] = mf.read_bytes()
    if len(set(versions.values())) > 1:
        bad.append("VERSION differs across repos: " + ", ".join(f"{k}={v}" for k, v in sorted(versions.items())))
    if len(set(manifests.values())) > 1:
        ref = manifests[sorted(manifests)[0]]
        for k, v in sorted(manifests.items()):
            if v != ref:
                bad.append(f"{k}: RELEASE_MANIFEST.json differs from {sorted(manifests)[0]}")
    for rd in repo_dirs:
        repo = Path(rd).resolve()
        name = repo.name
        version = versions.get(name)
        manifest = {}
        if name in manifests:
            try:
                manifest = json.loads(manifests[name].decode("utf-8"))
            except ValueError:
                bad.append(f"{name}: RELEASE_MANIFEST.json is not valid JSON")
        if manifest and version and manifest.get("suite_version") != version:
            bad.append(f"{name}: manifest suite_version differs from VERSION")
        plugins_dir = repo / "plugins"
        present = sorted(p.name for p in plugins_dir.iterdir() if p.is_dir()) if plugins_dir.is_dir() else []
        for p in present:
            pj = plugins_dir / p / ".claude-plugin" / "plugin.json"
            if not pj.is_file():
                bad.append(f"{name}: plugins/{p} has no plugin.json")
            elif version and json.loads(pj.read_text(encoding="utf-8")).get("version") != version:
                bad.append(f"{name}: plugins/{p} plugin.json version differs from VERSION")
            want = manifest.get("plugins", {}).get(p, {}).get("tree_sha256")
            if want is None:
                bad.append(f"{name}: plugins/{p} is not in the manifest")
            elif gc.tree_sha256(plugins_dir / p)[0] != want:
                bad.append(f"{name}: plugins/{p} tree hash differs from the manifest")
        for p in manifest.get("repositories", {}).get(name, {}).get("plugins", []):
            if p not in present:
                bad.append(f"{name}: manifest lists plugins/{p} but it is missing")
    for b in bad:
        print(f"OFFENDER: {b}")
    print(f"lockstep: {len(repo_dirs)} repos, {len(bad)} offenders")
    return 1 if bad else 0


def currency(record_path: str, source_root: str | None, source_map: str | None) -> int:
    record = json.loads(Path(record_path).read_text(encoding="utf-8"))
    smap = json.loads(Path(source_map).read_text(encoding="utf-8")) if source_map else {}
    bad = 0
    checked = 0
    for plugin, facts in sorted(record.get("plugins", {}).items()):
        root_str = smap.get(plugin) or source_root or facts.get("source_root")
        if not root_str:
            print(f"MISSING-ROOT {plugin}: no source root given")
            bad += 1
            continue
        root = Path(root_str)
        for relpath, want in sorted(facts.get("upstream", {}).items()):
            checked += 1
            f = root / relpath
            if not f.is_file():
                print(f"MISSING {plugin}: {relpath}")
                bad += 1
            elif gc.sha256_file(f) != want:
                print(f"STALE {plugin}: {relpath}")
                bad += 1
    print(f"currency: {checked} source files checked, {bad} stale or missing")
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Lockstep and currency checks.")
    ap.add_argument("--lockstep", nargs="+", metavar="REPO_DIR")
    ap.add_argument("--currency", metavar="RELEASE_MANIFEST")
    ap.add_argument("--source-root")
    ap.add_argument("--source-map")
    args = ap.parse_args(argv)
    if not args.lockstep and not args.currency:
        ap.error("give --lockstep or --currency")
    code = 0
    if args.lockstep:
        code |= lockstep(args.lockstep)
    if args.currency:
        code |= currency(args.currency, args.source_root, args.source_map)
    return code


if __name__ == "__main__":
    sys.exit(main())
