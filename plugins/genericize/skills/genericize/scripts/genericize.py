#!/usr/bin/env python3
"""Turn a private source tree into a clean plugin package, driven by a TOML manifest.

Usage:
    genericize.py <manifest.toml> --out <dir> [--list] [--source-root <path>] [--version V]
                  [--private-out <file>]

The package gets a public PROVENANCE.json (hashes only). Source paths go to the private
record, <out>.private.json beside the output folder by default, which is never shipped.

Deterministic: same inputs give byte-identical output (sorted JSON keys, LF endings,
no timestamps). Binary files are copied byte-for-byte and never rewritten.
"""
from __future__ import annotations

import argparse
import glob as globmod
import hashlib
import re
import shutil
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gcommon as gc  # noqa: E402

TEXT_EXT = {".md", ".py", ".toml", ".json", ".yaml", ".yml", ".txt", ".csv", ".sql",
            ".R", ".ps1", ".sh", ".j2", ".html"}
ALWAYS_EXCLUDE = ["**/__pycache__/**", "**/*.pyc", "**/.pytest_cache/**"]
# Markers count only when they stand alone on their own line, so prose that mentions them survives.
PRIVATE_BLOCK = re.compile(r"^[ \t]*<!--\s*private:begin\s*-->[ \t]*\n.*?^[ \t]*<!--\s*private:end\s*-->[ \t]*(?:\n|\Z)", re.S | re.M)
PRIVATE_MARKER = re.compile(r"^[ \t]*<!--\s*private:(?:begin|end)\s*-->[ \t]*$", re.M)
PRIVATE_LINE = re.compile(r"(?:#\s*private-line|<!--\s*private-line\s*-->)\s*$")
PLUGIN_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class Fatal(Exception):
    pass


def glob_to_regex(pattern: str) -> re.Pattern:
    """Translate a ** style glob to an anchored regex over posix relpaths."""
    pattern = pattern.replace("\\", "/")
    i, out = 0, []
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def static_prefix(pattern: str) -> str:
    kept = []
    parts = pattern.split("/")
    for idx, part in enumerate(parts):
        if any(c in part for c in "*?["):
            break
        kept.append(part)
    else:
        kept = parts[:-1]  # a plain file path: prefix is its folder
    return "/".join(kept)


def resolve_includes(manifest: dict, root: Path):
    """Yield (source_relpath, dest_relpath) for every included file, sorted by dest."""
    excludes = [glob_to_regex(g) for g in ALWAYS_EXCLUDE + list(manifest.get("exclude", {}).get("globs", []))]
    results: dict[str, str] = {}
    for n, inc in enumerate(manifest.get("include", [])):
        pat = str(inc["src"]).replace("\\", "/")
        dest = str(inc["dest"]).replace("\\", "/")
        if Path(pat).is_absolute() or re.match(r"^[A-Za-z]:/", pat):
            try:
                pat = Path(pat).relative_to(root).as_posix()
            except ValueError:
                raise Fatal(f"include {n}: absolute src is outside the source root")
        hits = sorted(globmod.glob(pat, root_dir=str(root), recursive=True, include_hidden=True))
        files = [h.replace("\\", "/") for h in hits if (root / h).is_file()]
        if not files:
            raise Fatal(f"include {n}: src pattern matched no files")
        prefix = static_prefix(pat)
        single = "{relpath}" not in dest and not dest.endswith("/")
        if single and len(files) != 1:
            raise Fatal(f"include {n}: dest names a file but src matched {len(files)} files")
        for rel in files:
            if any(rx.match(rel) for rx in excludes):
                continue
            sub = rel[len(prefix) + 1:] if prefix and rel.startswith(prefix + "/") else rel
            if "{relpath}" in dest:
                out = dest.replace("{relpath}", sub)
            elif dest.endswith("/"):
                out = dest + sub
            else:
                out = dest
            if out.startswith("/") or ".." in out.split("/"):
                raise Fatal(f"include {n}: unsafe destination")
            if out in results and results[out] != rel:
                raise Fatal(f"two sources map to one destination: {out}")
            results[out] = rel
    return sorted(((src, dst) for dst, src in results.items()), key=lambda t: t[1])


def resolve_overlays(manifest: dict, root: Path):
    """Return (overlay_pairs, upstream_relpaths).

    [overlay] root = private folder of hand-genericized files. Each [[overlay.map]] has
    src (glob under the overlay root), dest (as for [[include]]) and upstream (globs under
    the source root naming the canonical files the overlay stands in for). Overlay files
    win over included files at the same destination. Upstream files are hashed into
    the private record's "upstream" map so a currency check notices when the canonical source changes.
    """
    ov = manifest.get("overlay")
    if not ov:
        return [], set()
    oroot = Path(ov.get("root", "")).resolve()
    if not oroot.is_dir():
        raise Fatal("[overlay].root is not a folder")
    maps = ov.get("map", [])
    if not maps:
        raise Fatal("[overlay] has no [[overlay.map]] entries")
    pairs = resolve_includes({"include": [{"src": m["src"], "dest": m["dest"]} for m in maps],
                              "exclude": manifest.get("exclude", {})}, oroot)
    upstream: set[str] = set()
    for n, m in enumerate(maps):
        globs = m.get("upstream", [])
        if not globs:
            raise Fatal(f"overlay map {n}: upstream is required")
        for g in globs:
            hits = [h.replace("\\", "/") for h in globmod.glob(g, root_dir=str(root), recursive=True,
                                                                include_hidden=True)
                    if (root / h).is_file()]
            excl = [glob_to_regex(x) for x in ALWAYS_EXCLUDE]
            hits = [h for h in hits if not any(rx.match(h) for rx in excl)]
            if not hits:
                raise Fatal(f"overlay map {n}: upstream pattern matched no files")
            upstream.update(hits)
    return pairs, upstream


def process_text(text: str, rewrites: list, dest_rel: str, framework_version, claude_only: bool):
    text = text.replace("\r\n", "\n").lstrip("\ufeff")
    text = PRIVATE_BLOCK.sub("", text)
    if PRIVATE_MARKER.search(text):
        raise Fatal(f"{dest_rel}: unbalanced private block markers")
    text = "\n".join(l for l in text.split("\n") if not PRIVATE_LINE.search(l))
    applied = []
    for idx, (rx, repl) in enumerate(rewrites):
        new, count = rx.subn(repl, text)
        if count:
            applied.append(idx)
            text = new
    if dest_rel.rsplit("/", 1)[-1] == "SKILL.md":
        folder = dest_rel.split("/")[-2] if "/" in dest_rel else ""
        text, notes = gc.normalize_skill(text, folder, framework_version, claude_only)
        for note in notes:
            print(f"note: {dest_rel}: {note}", file=sys.stderr)
    return text, applied


def default_readme(name: str, description: str, marketplaces: list | None = None) -> str:
    """Plugin README. marketplaces = [[marketplace_name, "owner/repo"], ...] from [readme].marketplaces;
    without it the install line names a <marketplace> placeholder."""
    head = (
        f"# {name}\n\n"
        f"{description}\n\n"
        "This package is generated from a private source tree and is not edited by hand. "
        "Each skill, command or agent inside it is a plain Markdown file that Claude Code "
        "loads on demand, so installing the plugin adds capabilities without changing any "
        "other part of your setup.\n\n"
        "## Install\n\n"
    )
    if marketplaces:
        body = "Add one marketplace that lists this plugin, then install it from there:\n\n"
        for mk, repo in marketplaces:
            body += f"```\n/plugin marketplace add {repo}\n/plugin install {name}@{mk}\n```\n\n"
        return head + body + "See PROVENANCE.json for the hash of every shipped file.\n"
    return head + (
        "```\n"
        f"/plugin install {name}@<marketplace>\n"
        "```\n\n"
        "Replace `<marketplace>` with the name of the marketplace that lists this plugin. "
        "See PROVENANCE.json for the hash of every shipped file.\n"
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build a plugin package from a TOML manifest.")
    ap.add_argument("manifest")
    ap.add_argument("--out", required=True, help="plugin output folder")
    ap.add_argument("--list", action="store_true", help="print resolved source files and exit")
    ap.add_argument("--source-root", help="source root (default: [source].root in the manifest)")
    ap.add_argument("--version", help="override [plugin].version")
    ap.add_argument("--private-out", help="private record file (default: <out>.private.json beside --out)")
    args = ap.parse_args(argv)
    try:
        return run(args)
    except Fatal as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def run(args) -> int:
    manifest = tomllib.loads(Path(args.manifest).read_text(encoding="utf-8"))
    plugin = manifest.get("plugin", {})
    name = plugin.get("name", "")
    if not PLUGIN_NAME_RE.match(name):
        raise Fatal("[plugin].name must be kebab-case")
    root_str = args.source_root or manifest.get("source", {}).get("root")
    if not root_str:
        raise Fatal("no source root: pass --source-root or set [source].root")
    root = Path(root_str).resolve()
    if not root.is_dir():
        raise Fatal("source root is not a folder")
    pairs = resolve_includes(manifest, root) if manifest.get("include") else []
    overlay_pairs, upstream = resolve_overlays(manifest, root)
    overlay_dests = {d for _, d in overlay_pairs}
    pairs = [(s, d) for s, d in pairs if d not in overlay_dests]
    if not pairs and not overlay_pairs:
        raise Fatal("manifest selects no files")
    if args.list:
        for src, dst in pairs:
            print(f"{src} -> {dst}")
        for src, dst in overlay_pairs:
            print(f"overlay:{src} -> {dst}")
        for rel in sorted(upstream):
            print(f"upstream {rel}")
        return 0

    rewrites = []
    for i, r in enumerate(manifest.get("rewrite", [])):
        try:
            rewrites.append((re.compile(r["pattern"]), r["replace"]))
        except (re.error, KeyError) as exc:
            raise Fatal(f"rewrite {i}: invalid ({type(exc).__name__})")

    version = args.version or plugin.get("version")
    if not version:
        raise Fatal("no version")
    fw = plugin.get("framework_version")
    claude_only = bool(plugin.get("claude_only_keys", False))

    out = Path(args.out).resolve()
    private_out = Path(args.private_out).resolve() if args.private_out \
        else out.with_name(out.name + ".private.json")
    if private_out == out or out in private_out.parents:
        raise Fatal("--private-out must not be inside --out (the private record is never shipped)")
    if out.exists() and any(out.iterdir()):
        if not (out / "PROVENANCE.json").exists():
            raise Fatal("output folder is not empty and holds no earlier PROVENANCE.json")
        for child in out.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    out.mkdir(parents=True, exist_ok=True)

    prov_files = []
    overlay_root = Path(manifest["overlay"]["root"]).resolve() if overlay_pairs else None
    jobs = [(root / s, s, d, False) for s, d in pairs]
    jobs += [(overlay_root / s, "overlay:" + s, d, True) for s, d in overlay_pairs]
    jobs.sort(key=lambda j: j[2])
    for src, src_rel, dst_rel, _is_overlay in jobs:
        raw = src.read_bytes()
        dst = out / dst_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        applied: list[int] = []
        data = raw
        if Path(src_rel).suffix in TEXT_EXT:
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = None
            if text is not None:
                # overlays are hand-genericized already: no rewrites, only frontmatter normalization
                new_text, applied = process_text(text, [] if _is_overlay else rewrites, dst_rel, fw, claude_only)
                data = new_text.encode("utf-8")
        dst.write_bytes(data)
        prov_files.append({
            "relpath": dst_rel,
            "source_relpath": src_rel,
            "source_sha256": gc.sha256_bytes(raw),
            "output_sha256": gc.sha256_bytes(data),
            "rules_applied": applied,
        })
    prov_files.sort(key=lambda e: e["relpath"])

    pj = {
        "name": name,
        "version": version,
        "description": plugin.get("description", ""),
        "author": {"name": plugin.get("author", "")},
        "license": plugin.get("license", ""),
        "homepage": plugin.get("homepage", ""),
        "repository": plugin.get("repository", ""),
    }
    if plugin.get("keywords"):
        pj["keywords"] = list(plugin["keywords"])
    if plugin.get("dependencies"):
        pj["dependencies"] = plugin["dependencies"]
    pj = {k: v for k, v in pj.items() if v not in ("", None)}
    gc.write_text(out / ".claude-plugin" / "plugin.json", gc.dump_json(pj))

    if not (out / "README.md").exists():
        body = manifest.get("readme", {}).get("text")
        gc.write_text(out / "README.md",
                      body if body else default_readme(name, plugin.get("description", ""),
                                                  manifest.get("readme", {}).get("marketplaces")))

    # upstream = canonical source files this package tracks for currency: every directly
    # included file plus every file an overlay declares it replaces. PRIVATE only.
    ups = {e["source_relpath"]: e["source_sha256"] for e in prov_files
           if not e["source_relpath"].startswith("overlay:")}
    ups.update({rel: gc.sha256_file(root / rel) for rel in upstream})
    ups = dict(sorted(ups.items()))
    digest = hashlib.sha256()
    for rel, sha in ups.items():
        digest.update(f"{rel}\0{sha}\n".encode("utf-8"))

    public = {
        "plugin": name,
        "version": version,
        "framework_version": fw or "",
        "claude_only_keys": claude_only,
        "files": [{"relpath": e["relpath"], "output_sha256": e["output_sha256"],
                   "source_sha256": e["source_sha256"], "rules_applied": e["rules_applied"]}
                  for e in prov_files],
        "source_digest": digest.hexdigest(),
    }
    gc.write_text(out / "PROVENANCE.json", gc.dump_json(public))
    private = {
        "plugin": name,
        "version": version,
        "source_root": root_str,
        "files": prov_files,
        "upstream": ups,
    }
    gc.write_text(private_out, gc.dump_json(private))
    print(f"{name} {version}: {len(prov_files)} files written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
