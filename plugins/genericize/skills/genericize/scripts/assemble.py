#!/usr/bin/env python3
"""Assemble an umbrella repository and family repositories from built plugins.

Usage:
    assemble.py <release.toml> --packages <dir-with-built-plugins> --repos <dir>
                --private-record <file>

Each plugin's private record is read from <packages>/<p>.private.json. The public
RELEASE_MANIFEST.json carries only hashes and a source_digest, never a source path; the
--private-record file (source roots and upstream hashes, for currency checks) is written
outside --repos.

Every repository gets plugins/<p>/ copies, a marketplace.json, VERSION,
RELEASE_MANIFEST.json (identical in every repository) and a generated README block.
Only plugins/, .claude-plugin/, VERSION and RELEASE_MANIFEST.json are replaced in an
existing repository folder; any other file there is left alone.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gcommon as gc  # noqa: E402

BLOCK = re.compile(r"<!-- suite:begin -->.*?<!-- suite:end -->", re.S)


def dep_names(plugin_json: dict) -> list[str]:
    names = []
    for d in plugin_json.get("dependencies", []) or []:
        names.append(d if isinstance(d, str) else d.get("name", ""))
    return [n for n in names if n]


def slug(url: str) -> str:
    return urlparse(url).path.strip("/")


def copy_tree(src: Path, dst: Path) -> None:
    for rel in gc.tree_files(src):
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, target)


def suite_block(title_repo: dict, is_umbrella: bool, release: dict, facts: dict,
                repo_plugins: list[str], repos: dict, marketplace: str) -> str:
    suite = release["suite_version"]
    lines = ["<!-- suite:begin -->", f"## Suite release {suite}", "",
             "This repository is generated. The `plugins/` folder is written by a release "
             "script and is never edited by hand; change the private source and regenerate.", "",
             "Add the marketplace, then install a package:", "", "```",
             f"/plugin marketplace add {slug(title_repo['url'])}", "```", "",
             "| Package | Edition | Repositories | Install |", "|---|---|---|---|"]
    for p in repo_plugins:
        links = ", ".join(f"[{r}]({repos[r]['url']})" for r in facts[p]["repositories"])
        lines.append(f"| {p} | {facts[p]['framework_version']} | {links} | "
                     f"`/plugin install {p}@{marketplace}` |")
    lines.append("")
    if not is_umbrella:
        um = release["umbrella"]
        lines.append(f"Umbrella repository with every package: [{um['repo']}]({um['url']}).")
        sibs = [f for f in release.get("family", []) if f["repo"] != title_repo["repo"]]
        if sibs:
            lines.append("")
            lines.append("Sibling repositories:")
            for f in sibs:
                lines.append(f"- [{f['repo']}]({f['url']})")
    else:
        lines.append("Family repositories carry subsets of these packages in lockstep:")
        for f in release.get("family", []):
            lines.append(f"- [{f['repo']}]({f['url']})")
    lines += ["", "<!-- suite:end -->"]
    return "\n".join(lines)


def write_readme(repo_dir: Path, repo_name: str, description: str, block: str) -> None:
    readme = repo_dir / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8").replace("\r\n", "\n")
        if BLOCK.search(text):
            text = BLOCK.sub(lambda _m: block, text, count=1)
        else:
            text = text.rstrip("\n") + "\n\n" + block + "\n"
    else:
        text = f"# {repo_name}\n\n{description}\n\n{block}\n"
    gc.write_text(readme, text)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Assemble umbrella and family repositories.")
    ap.add_argument("release")
    ap.add_argument("--packages", required=True)
    ap.add_argument("--repos", required=True)
    ap.add_argument("--private-record", required=True,
                    help="file to write {suite_version, plugins:{p:{source_root, upstream}}}; outside --repos")
    args = ap.parse_args(argv)

    rel = tomllib.loads(Path(args.release).read_text(encoding="utf-8"))
    suite = rel["suite_version"]
    marketplace = rel["marketplace"]
    owner = rel["owner"]
    packages = Path(args.packages).resolve()
    repos_root = Path(args.repos).resolve()
    private_record = Path(args.private_record).resolve()
    if private_record == repos_root or repos_root in private_record.parents:
        print("ERROR: --private-record must be outside --repos", file=sys.stderr)
        return 1
    repos_root.mkdir(parents=True, exist_ok=True)
    entries = {p["name"]: p for p in rel.get("plugin", [])}

    errors: list[str] = []
    pjson: dict[str, dict] = {}
    prov: dict[str, dict] = {}
    private: dict[str, dict] = {}

    def load(p: str) -> bool:
        if p in pjson:
            return True
        folder = packages / p
        pj_path = folder / ".claude-plugin" / "plugin.json"
        if not pj_path.is_file():
            errors.append(f"plugin folder or plugin.json missing: {p}")
            return False
        pj = json.loads(pj_path.read_text(encoding="utf-8"))
        if pj.get("version") != suite:
            errors.append(f"plugin.json version of {p} differs from suite_version")
        pjson[p] = pj
        pv = folder / "PROVENANCE.json"
        prov[p] = json.loads(pv.read_text(encoding="utf-8")) if pv.is_file() else {}
        pr = packages / f"{p}.private.json"
        if not pr.is_file():
            errors.append(f"private record missing for {p} (expected {p}.private.json beside the package)")
            return False
        private[p] = json.loads(pr.read_text(encoding="utf-8"))
        return True

    def closure(names: list[str]) -> list[str]:
        seen: list[str] = []
        stack = list(names)
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            if not load(n):
                continue
            seen.append(n)
            stack.extend(dep_names(pjson[n]))
        return sorted(seen)

    umbrella = rel["umbrella"]
    all_plugins = closure(sorted(entries))
    families = rel.get("family", [])
    fam_plugins = {f["repo"]: closure(list(f["plugins"])) for f in families}
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    repos = {umbrella["repo"]: {"url": umbrella["url"], "plugins": all_plugins}}
    for f in families:
        repos[f["repo"]] = {"url": f["url"], "plugins": fam_plugins[f["repo"]]}

    facts: dict[str, dict] = {}
    for p in all_plugins:
        digest, count = gc.tree_sha256(packages / p)
        pv = prov[p]
        facts[p] = {
            "framework_version": entries.get(p, {}).get("framework_version") or pv.get("framework_version", ""),
            "tree_sha256": digest,
            "files": count,
            "source_digest": pv.get("source_digest", ""),
            "repositories": sorted(r for r, v in repos.items() if p in v["plugins"]),
        }
    manifest = {"suite_version": suite, "marketplace": marketplace, "plugins": facts, "repositories": repos}
    manifest_text = gc.dump_json(manifest)

    # The private record (source roots and upstream hashes) is written outside every repository.
    record = {"suite_version": suite, "plugins": {
        p: {"source_root": private[p].get("source_root", ""), "upstream": private[p].get("upstream", {})}
        for p in all_plugins}}
    gc.write_text(private_record, gc.dump_json(record))

    jobs = [(umbrella, True, marketplace, all_plugins)]
    jobs += [(f, False, f["repo"], fam_plugins[f["repo"]]) for f in families]
    for spec, is_umbrella, mk_name, plugin_list in jobs:
        repo_dir = (repos_root / spec["repo"]).resolve()
        if repos_root not in repo_dir.parents:
            print("ERROR: repo folder escapes --repos", file=sys.stderr)
            return 1
        repo_dir.mkdir(parents=True, exist_ok=True)
        for sub in ("plugins", ".claude-plugin"):
            if (repo_dir / sub).exists():
                shutil.rmtree(repo_dir / sub)
        for fname in ("VERSION", "RELEASE_MANIFEST.json"):
            if (repo_dir / fname).exists():
                (repo_dir / fname).unlink()
        for p in plugin_list:
            copy_tree(packages / p, repo_dir / "plugins" / p)
        mk = {
            "name": mk_name,
            "owner": {"name": owner},
            "description": spec.get("description", ""),
            "plugins": [{"name": p, "source": f"./plugins/{p}",
                         "description": pjson[p].get("description", "")} for p in plugin_list],
        }
        gc.write_text(repo_dir / ".claude-plugin" / "marketplace.json", gc.dump_json(mk))
        gc.write_text(repo_dir / "VERSION", suite + "\n")
        gc.write_text(repo_dir / "RELEASE_MANIFEST.json", manifest_text)
        block = suite_block(dict(spec, repo=spec["repo"]), is_umbrella, rel, facts, plugin_list, repos, mk_name)
        write_readme(repo_dir, spec["repo"], spec.get("description", ""), block)
        print(f"{spec['repo']}: {len(plugin_list)} plugins")
    return 0


if __name__ == "__main__":
    sys.exit(main())
