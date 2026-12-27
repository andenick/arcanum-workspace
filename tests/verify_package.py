#!/usr/bin/env python3
"""Verify the staged package with both Git newline policies. No installs or network."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root, project):
    # Refuse links anywhere in the export before any mutation controls run.
    require(not any(p.is_symlink() for p in root.rglob("*")), "symbolic link in staged export")
    require(all(p.is_dir() for p in (root / "plugins").iterdir()), "unexpected plugin root file")
    manifest = read(root / "RELEASE_MANIFEST.json")
    catalog = read(root / ".claude-plugin/marketplace.json")
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    require(version == manifest["suite_version"], "version")
    expected = sorted(manifest["repositories"][project]["plugins"])
    items = sorted((item["name"], item["source"]) for item in catalog["plugins"])
    require(items == [(x, "./plugins/" + x) for x in expected], "catalog membership")
    require(sorted(d.name for d in (root / "plugins").iterdir() if d.is_dir()) == expected,
            "directory membership")
    counts = {"plugins": 0, "files": 0, "provenance": 0}
    for name in expected:
        folder = root / "plugins" / name
        spec = manifest["plugins"][name]
        files = {}
        for file in folder.rglob("*"):
            require(not file.is_symlink(), "unexpected symbolic link")
            if file.is_file():
                files[file.relative_to(folder).as_posix()] = digest(file)
        identity = read(folder / ".claude-plugin/plugin.json")
        require((identity["name"], identity["version"]) == (name, version), "plugin identity")
        output = read(folder / "PROVENANCE.json")["files"]
        paths = set()
        for record in output:
            path = record["relpath"]
            require(path not in paths and path in files and files[path] == record["output_sha256"],
                    f"provenance mismatch in {name}/{path}")
            paths.add(path)
        tree = hashlib.sha256()
        for path in sorted(files):
            tree.update(f"{path}\0{files[path]}\n".encode())
        require(len(files) == spec["files"] and tree.hexdigest() == spec["tree_sha256"],
                "tree mismatch in " + name)
        counts["provenance"] += len(paths)
        counts["files"] += len(files)
        counts["plugins"] += 1
    return counts


def fail_control(root, project, target, data, expected):
    original = target.read_bytes()
    try:
        target.write_bytes(data)
        try:
            inventory(root, project)
        except ValueError as error:
            require(expected in str(error), "wrong error: " + str(error))
        else:
            raise AssertionError("bad fixture accepted: " + expected)
    finally:
        target.write_bytes(original)


def verify(project):
    for policy in ("false", "true"):
        with tempfile.TemporaryDirectory() as tmp:
            export = Path(tmp) / project
            export.mkdir()
            subprocess.run(["git", "-c", "core.autocrlf=" + policy, "checkout-index", "--all",
                            "--prefix=" + export.as_posix() + "/"], cwd=ROOT, check=True)
            counts = inventory(export, project)
            shipped = export / "plugins/genericize/skills/genericize/scripts/check_release.py"
            if shipped.is_file():
                subprocess.run([sys.executable, "-I", "-B", shipped, "--lockstep", export],
                               check=True, cwd=export)
            one = sorted((export / "plugins").iterdir())[0]
            sample = one / read(one / "PROVENANCE.json")["files"][0]["relpath"]
            fail_control(export, project, sample, sample.read_bytes() + b"!", "provenance")
            path = export / ".claude-plugin/marketplace.json"
            catalog = read(path)
            catalog["plugins"].append(catalog["plugins"][0])
            fail_control(export, project, path, json.dumps(catalog).encode(), "catalog membership")
            fail_control(export, project, one / "PROVENANCE.json",
                         (one / "PROVENANCE.json").read_bytes() + b" ", "tree mismatch")
            require(inventory(export, project) == counts, "fixture restoration")
            print(json.dumps(dict(autocrlf=policy, rejected=3, **counts), sort_keys=True))


if __name__ == "__main__":
    # The repository key is fixed so a renamed checkout cannot bypass the manifest.
    verify("arcanum-workspace")
