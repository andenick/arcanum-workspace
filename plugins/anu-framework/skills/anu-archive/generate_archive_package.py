#!/usr/bin/env python3
"""Anu Archive — comprehensive audit-grade replication archive generator.

Bundles the complete provenance trail of an Anu Framework project into a
single versioned, checksummed archive: code, data, per-series and
per-figure provenance records, knowledge-base extractions, validation
logs, decision log, review history, ledger, and glossary. Writes a
machine-readable MANIFEST.json and a sha256sum-compatible CHECKSUMS.txt,
runs the A01-A15 validation rules, and packages the result as a .zip.

v12.4: --replay-receipt archives the clean-room replay receipt
(anu-replicator/cleanroom_replay.py) under validation/ and records it in the
manifest with `artifact_identity` (sha256 of every certified artifact and
whether the archive holds those exact bytes) — rules A14/A15.

Usage:
    python generate_archive_package.py <project_root> [--version X.Y] [--no-zip]
                                       [--replay-receipt REPLAY_RECEIPT.json]
                                       [--kb-root REL_DIR] [--publish-manifest-sha256 SHA256]

Output: {project}/Outputs/{ProjectName}_Archive_v{VERSION}/  (+ .zip)

Part of the Anu Framework — see anu-archive/SKILL.md. The framework version stamped
into MANIFEST.json and README.md is read at run time from tools/VERSION.txt
(`framework_version_label()`), never hard-coded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import os
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

EXCLUDE_DIR_NAMES = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "cache", ".ipynb_checkpoints"}
SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.]{20,}"),
]
ABS_PATH_PATTERN = re.compile(r"(?:[A-Za-z]:[\\/]|/home/|/Users/|\\\\)")
# Knowledge-base root, relative to the project. Overridable with --kb-root; no
# organization-specific directory name is baked in.
DEFAULT_KB_ROOT_REL = Path("Inputs") / "KB"
KB_ROOT_REL = DEFAULT_KB_ROOT_REL
TEXT_SUFFIXES = {".md", ".txt", ".json", ".py", ".csv", ".yml", ".yaml", ".cff", ".tex", ".r", ".R"}

# Framework release of record (Anu v12.4): read, not hard-coded.
FRAMEWORK_VERSION_FILE = Path(__file__).resolve().parents[2] / "tools" / "VERSION.txt"


def framework_version_label(version_file: Path | None = None) -> str:
    """'Anu Framework vX.Y' from ANU_FRAMEWORK_VERSION in tools/VERSION.txt.

    Falls back to the bare 'Anu Framework' (no invented number) when the file or the
    key is missing, e.g. in a relocated copy of the skill.
    """
    path = version_file or FRAMEWORK_VERSION_FILE
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "ANU_FRAMEWORK_VERSION" and value.strip():
                return f"Anu Framework {value.strip()}"
    except OSError:
        pass
    return "Anu Framework"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def checked_path(path: Path, root: Path) -> Path:
    """Reject lexical escapes, symlinks, junctions and resolved escapes."""
    path, root = Path(path).absolute(), Path(root).absolute()
    if not path.is_relative_to(root):
        raise ValueError(f"Path outside archive boundary: {path}")
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError(f"Linked archive path: {part}")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Resolved archive escape: {path}")
    return path


def safe_component(value: str) -> str:
    # Keep spaces, Unicode and existing names; reject Windows path/control syntax.
    if (not isinstance(value, str) or not value or value in {".", ".."}
            or value[-1:] in {".", " "}
            or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in value)
            or value.split(".")[0].upper() in
            {"CON", "PRN", "AUX", "NUL", *[f"COM{i}" for i in range(1, 10)],
             *[f"LPT{i}" for i in range(1, 10)]}):
        raise ValueError("Unsafe archive filename component")
    return value


def drive_order(path: Path, prefix: str) -> tuple:
    value = path.name[len(prefix):]
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", value):
        parts = tuple(int(p) for p in value.split("."))
        while len(parts) > 1 and parts[-1] == 0:
            parts = parts[:-1]
        return (1, parts, value)
    return (0, (), value)


def copy_tree(src: Path, dst: Path) -> int:
    """Copy a directory tree, skipping noise dirs. Returns file count."""
    count = 0
    checked_path(src, src)
    checked_path(dst, dst)
    if not src.exists():
        return 0
    for item in src.rglob("*"):
        if any(part in EXCLUDE_DIR_NAMES for part in item.parts):
            continue
        checked_path(item, src)
        if item.is_file():
            rel = item.relative_to(src)
            target = dst / rel
            checked_path(target, dst)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            count += 1
    return count


def copy_glob(src_dir: Path, patterns: list[str], dst: Path) -> int:
    count = 0
    checked_path(src_dir, src_dir)
    checked_path(dst, dst)
    if not src_dir.exists():
        return 0
    dst.mkdir(parents=True, exist_ok=True)
    for pattern in patterns:
        for item in src_dir.glob(pattern):
            checked_path(item, src_dir)
            checked_path(dst / item.name, dst)
            if item.is_file():
                shutil.copy2(item, dst / item.name)
                count += 1
    return count


def copy_file(src: Path, dst: Path) -> bool:
    checked_path(src, src.parent)
    checked_path(dst, dst.parent)
    if src.exists() and src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return True
    return False


def categorize(rel_path: Path) -> str:
    top = rel_path.parts[0] if rel_path.parts else ""
    return {
        "code": "code", "data": "data", "provenance": "provenance",
        "validation": "validation", "decisions": "decisions",
        "reviews": "reviews", "reference": "reference",
    }.get(top, "reference")


RECEIPT_ARCHIVE_REL = "validation/REPLAY_RECEIPT.json"


def _receipt_checker():
    """check_receipt() from the sibling anu-replicator skill (one rule, one place)."""
    path = Path(__file__).resolve().parent.parent / "anu-replicator" / "cleanroom_replay.py"
    if not path.is_file():
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("anu_cleanroom_replay_archive", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.check_receipt


def artifact_identity_block(receipt: dict, archive_dir: Path) -> dict:
    """sha256 of every certified artifact, and whether the archive holds those bytes.

    A certified artifact (receipt `artifact_identity`, project-relative path -> sha256)
    is matched to archived files by path suffix; `matches` means the archived bytes ARE
    the certified bytes, `differs` means the archive ships a different artifact.
    """
    certified = receipt.get("artifact_identity") or {}
    identity_sha = hashlib.sha256(json.dumps(certified, sort_keys=True, separators=(",", ":"))
                                  .encode("utf-8")).hexdigest()
    rows = []
    archived = [p for p in archive_dir.rglob("*") if p.is_file()]
    for rel, digest in sorted(certified.items()):
        parts = Path(rel).parts
        found = [p for p in archived
                 if p.parts[-len(parts):] == parts or p.name == Path(rel).name]
        exact = [p for p in found if p.parts[-len(parts):] == parts] or found
        if not exact:
            rows.append({"artifact": rel, "sha256": digest, "archived": "absent"})
            continue
        shas = {sha256_file(p) for p in exact}
        rows.append({"artifact": rel, "sha256": digest,
                     "archived": "matches" if shas == {digest} else "differs",
                     "archived_paths": sorted(p.relative_to(archive_dir).as_posix()
                                              for p in exact)})
    return {"source": RECEIPT_ARCHIVE_REL, "artifacts": rows,
            "certified_count": len(certified), "identity_sha256": identity_sha}


def _publish_files(export: Path, project_name: str, version: str,
                   pin: str | None) -> dict[str, str]:
    """Verify the reviewed anu-publish inventory before creating any output."""
    if not pin or not re.fullmatch(r"[0-9a-fA-F]{64}", pin):
        raise ValueError("Supply the independently reviewed Publish manifest SHA-256.")
    manifest_path = checked_path(export / "MANIFEST.json", export)
    if manifest_path.resolve(strict=True) != manifest_path:
        raise ValueError("Publish manifest must be a local, unlinked file.")
    raw = manifest_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin.lower():
        raise ValueError("Publish manifest differs from the reviewed digest.")
    manifest = json.loads(raw)
    if (not isinstance(manifest, dict) or manifest.get("project") != project_name
            or manifest.get("publish_version") != version
            or manifest.get("profile") not in ("data+pipeline", "data+pipeline+viz", "full")):
        raise ValueError("Expected a matching project, version and pipeline export.")
    rows = manifest.get("files")
    if not isinstance(rows, list) or type(manifest.get("file_count")) is not int or manifest.get("file_count") != len(rows):
        raise ValueError("Invalid Publish file inventory.")
    files = {}
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid Publish file entry.")
        rel, digest = row.get("path"), row.get("sha256")
        if not isinstance(rel, str) or not isinstance(digest, str):
            raise ValueError("Expected a relative file path and SHA-256.")
        parts = rel.split("/")
        if (not re.fullmatch(r"[a-f0-9]{64}", digest) or rel.casefold() in seen
                or any(not p or p.endswith((" ", ".")) or re.search(r'[\\:*?"<>|\x00-\x1f]', p)
                       or p.casefold() in EXCLUDE_DIR_NAMES or p.casefold() == ".env"
                       or p.casefold() in ("manifest.json", "checksums.txt", "publish_audit.json")
                       or getattr(os.path, "isreserved", lambda name: False)(p) for p in parts)):
            raise ValueError("Unsafe, duplicate or malformed Publish inventory entry.")
        src = checked_path(export / rel, export)
        if (src.resolve(strict=True) != src or not src.is_file()
                or src.stat().st_size != row.get("size") or sha256_file(src) != digest):
            raise ValueError(f"Publish file differs from the reviewed inventory: {rel}")
        files[rel] = digest
        seen.add(rel.casefold())
    if "replicate.py" not in files:
        raise ValueError("Publish inventory lacks replicate.py.")
    return files


def build_archive(project: Path, version: str,
                  replay_receipt: Path | None = None, *,
                  publish_manifest_sha256: str | None = None) -> tuple[Path, dict]:
    project = Path(project).absolute()
    checked_path(project, project)
    registry_path = checked_path(project / "Technical" / "series_registry.json", project)
    with open(registry_path, encoding="utf-8") as f:
        registry = json.load(f)
    project_name = safe_component(registry.get("project", "Project"))
    version = safe_component(version)
    cfg = registry.get("drive_config", {})

    archive_dir = project / "Outputs" / f"{project_name}_Archive_v{version}"
    checked_path(archive_dir, project)
    zip_path = Path(str(archive_dir) + ".zip")
    checked_path(zip_path, project)
    if archive_dir.exists() or zip_path.exists():
        raise FileExistsError("Archive directory or ZIP exists; choose a new version")
    kb_src = checked_path(project / KB_ROOT_REL, project)
    if archive_dir.resolve().is_relative_to(kb_src.resolve()):
        raise ValueError("The knowledge base cannot contain the destination")
    export = project / "Outputs" / f"{project_name}_Publish_v{version}"
    inventory = None
    if publish_manifest_sha256 is not None:
        checked_path(export, project)
        inventory = _publish_files(export, project_name, version, publish_manifest_sha256)
    else:
        print("PRIVATE DRAFT: using internal code. No Publish digest supplied.", file=sys.stderr)

    # Check declared input trees without reading arbitrary other projects.
    sources = [project / "Technical" / n for n in
               ("docs", "Reviews", "ANU_REPLICATOR")]
    if inventory is None:
        sources.append(project / "Technical" / "reference-replicator")
    sources += [kb_src]
    prefix = f"{project_name}_Drive_v"
    drive_dirs = [p for p in (project / "Outputs").glob(prefix + "*") if p.is_dir()]
    drive_dirs.sort(key=lambda p: drive_order(p, prefix))
    if drive_dirs:
        sources.append(drive_dirs[-1])
    sources += [registry_path, project / "GLOSSARY.md",
                project / "Technical" / "ANU_LEDGER.json",
                project / "Technical" / "PIPELINE_STATE.json"]
    if replay_receipt is not None:
        # Existing callers may supply a receipt outside the project; read-only,
        # but it must be a regular unlinked file with unlinked ancestors.
        checked_path(Path(replay_receipt), Path(replay_receipt).parent)
    for source in sources:
        checked_path(source, project)
        if source.is_dir():
            for item in source.rglob("*"):
                checked_path(item, project)
    archive_dir.mkdir(parents=True)

    print(f"Anu Archive — generating {project_name} Archive v{version}")
    print(f"  output: {archive_dir}")

    # A supplied digest selects only the reviewed files. Never fall back on a mismatch.
    if inventory is None:
        n_code = copy_tree(project / "Technical" / "reference-replicator", archive_dir / "code")
    else:
        for rel, digest in inventory.items():
            dst = archive_dir / "code" / rel
            if not copy_file(export / rel, dst) or sha256_file(dst) != digest:
                raise ValueError(f"Publish file changed while copying: {rel}")
        n_code = len(inventory)
    print(f"  code/        {n_code} files")

    # data/ — mirror of the latest Drive package
    n_data = 0
    if drive_dirs:
        latest_drive = drive_dirs[-1]
        master_dst = archive_dir / "data" / "master"
        master_dst.mkdir(parents=True, exist_ok=True)
        drive_version = latest_drive.name[len(prefix):]
        # Only the Drive package's own deliverables are archived; stray files
        # (drafts, scratch exports) in the folder are never swept in.
        allowed = {
            f"{project_name}_All_Series_v{drive_version}.xlsx",
            f"{project_name}_All_Series_v{drive_version}.csv",
            f"{project_name}_Codebook_v{drive_version}.csv",
            f"{project_name}_Methodology_v{drive_version}.pdf",
            "README.md", "README_codebook_columns.md", "README_per_series_excel_format.md",
        }
        for item in latest_drive.iterdir():
            if item.name in allowed and item.is_file():
                shutil.copy2(item, master_dst / item.name)
                n_data += 1
        series_src = latest_drive / "Series"
        if series_src.exists():
            n_data += copy_tree(series_src, archive_dir / "data" / "series")
        # Methodology PDF up one level for prominence
        for pdf in master_dst.glob("*Methodology*.pdf"):
            shutil.copy2(pdf, archive_dir / "data" / "methodology.pdf")
            break
    print(f"  data/        {n_data} files (from {drive_dirs[-1].name if drive_dirs else 'NONE'})")

    # provenance/
    docs_series = project / "Technical" / "docs" / "series"
    n_prov = copy_glob(docs_series, ["*_DPR.md", "*_EPR.md", "*_DECOMPOSITION.md"],
                       archive_dir / "provenance" / "series")
    docs_figures = project / "Technical" / "docs" / "figures"
    n_fig = copy_glob(docs_figures, ["*_FPR.md"], archive_dir / "provenance" / "figures")
    kb_src = project / KB_ROOT_REL
    n_kb = copy_tree(kb_src, archive_dir / "provenance" / "knowledge_base")
    copy_file(registry_path, archive_dir / "provenance" / "registry.json")
    print(f"  provenance/  {n_prov} series records, {n_fig} figure records, {n_kb} KB files")

    # validation/
    val_log = project / "Technical" / "ANU_REPLICATOR" / "data" / "final-data" / "logs" / "VALIDATION_LOG.json"
    n_val = 1 if copy_file(val_log, archive_dir / "validation" / "VALIDATION_LOG.json") else 0
    # Any validation reports living under Reviews
    reviews_root = project / "Technical" / "Reviews"
    n_val += copy_glob(reviews_root, ["*VALIDATION*.md", "*VALIDATION*.json"],
                       archive_dir / "validation")
    # v12.4: the clean-room replay receipt travels with the archive.
    receipt = None
    if replay_receipt is not None:
        receipt = json.loads(Path(replay_receipt).read_text(encoding="utf-8"))
        n_val += 1 if copy_file(Path(replay_receipt), archive_dir / RECEIPT_ARCHIVE_REL) else 0
    print(f"  validation/  {n_val} files")

    # decisions/
    repl_docs = project / "Technical" / "ANU_REPLICATOR" / "docs"
    n_dec = copy_glob(repl_docs, ["DECISION_LOG.md", "ASSUMPTIONS.md"],
                      archive_dir / "decisions")
    print(f"  decisions/   {n_dec} files")

    # reviews/
    n_rev = copy_tree(reviews_root, archive_dir / "reviews")
    print(f"  reviews/     {n_rev} files")

    # reference/
    ref_dst = archive_dir / "reference"
    ref_dst.mkdir(parents=True, exist_ok=True)
    n_ref = 0
    n_ref += copy_file(project / "Technical" / "ANU_LEDGER.json", ref_dst / "ledger.json")
    n_ref += copy_file(project / "GLOSSARY.md", ref_dst / "glossary.md")
    n_ref += copy_file(project / "Technical" / "PIPELINE_STATE.json", ref_dst / "pipeline_state.json")
    print(f"  reference/   {n_ref} files")

    # README.md
    _write_readme(archive_dir, registry, version)

    # MANIFEST.json + CHECKSUMS.txt
    extra = None
    if receipt is not None:
        checker = _receipt_checker()
        problems = checker(receipt) if checker else ["anu-replicator/cleanroom_replay.py not found"]
        extra = {"replay_receipt": {"path": RECEIPT_ARCHIVE_REL,
                                    "sha256": sha256_file(archive_dir / RECEIPT_ARCHIVE_REL),
                                    "status": receipt.get("status"),
                                    "attempt_id": receipt.get("attempt_id"),
                                    "certifying": not problems, "problems": problems},
                 "artifact_identity": artifact_identity_block(receipt, archive_dir)}
    extra = extra or {}
    if inventory is None:
        extra["code_source"] = "internal-draft"
        readme = archive_dir / "README.md"
        readme.write_text("**Private draft. Contains internal code.**\n\n" +
                          readme.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        extra["code_source"] = "anu-publish"
        extra["publish_manifest_sha256"] = publish_manifest_sha256.lower()
    manifest = _write_manifest(archive_dir, project, registry, version, extra)
    _write_checksums(archive_dir, manifest)

    return archive_dir, manifest


def _write_readme(archive_dir: Path, registry: dict, version: str) -> None:
    cfg = registry.get("drive_config", {})
    ow = cfg.get("original_work", {})
    author = cfg.get("author", {})
    title = ow.get("title", "the source work")
    lines = [
        f"# {title} — Comprehensive Replication Archive",
        "",
        f"**Archive version:** {version}  ",
        f"**Generated:** {datetime.now(timezone.utc).strftime('%Y-%m-%d')}  ",
        f"**Framework:** {framework_version_label()}  ",
        f"**License:** {cfg.get('license', '')}",
        "",
        "## What this is",
        "",
        "This archive is the audit-grade replication package for "
        f"{author.get('first_name', '')} {author.get('last_name', '')}'s reconstruction "
        f"and extension of the empirical data in *{title}* "
        f"({ow.get('author', '')}, {ow.get('year', '')}, {ow.get('publisher', '')}).",
        "",
        "It contains everything an outside auditor needs to verify every value "
        "and every methodological decision — without reaching back into the "
        "project's live internal workspace.",
        "",
        "## How to navigate",
        "",
        "| Directory | Contents |",
        "|---|---|",
        "| `code/` | The full reproduction pipeline. Run `python replicate.py` to regenerate all series. |",
        "| `data/` | The constructed data: master workbook, codebook, per-series Excel workbooks, methodology PDF. |",
        "| `provenance/series/` | Per-series Data Provenance Records (DPR), Extension Provenance Records (EPR), and decompositions. |",
        "| `provenance/figures/` | Per-figure Provenance Records (FPR) mapping series to the book's figures. |",
        "| `provenance/knowledge_base/` | Source-text extractions from the book — the ground-truth trail. |",
        "| `provenance/registry.json` | The canonical series registry: the single source of truth. |",
        "| `validation/` | Validation logs and reports — proof the data was checked. |",
        "| `decisions/` | The decision log and assumptions register — every methodological choice with rationale. |",
        "| `reviews/` | The complete quality-audit history. |",
        "| `reference/` | Artifact ledger, glossary, and pipeline-state snapshot. |",
        "",
        "## Integrity",
        "",
        "`MANIFEST.json` is the machine-readable inventory of every file in this "
        "archive, with size, SHA-256 hash, category, and original source path. "
        "`CHECKSUMS.txt` is a `sha256sum -c` compatible checksum file — run "
        "`sha256sum -c CHECKSUMS.txt` to verify archive integrity.",
        "",
        "## How to cite",
        "",
        f"> {author.get('last_name', '')}, {author.get('first_name', '')}. (2026). "
        f"*{title} — Comprehensive Replication Archive* "
        f"[Data set, Archive v{version}]. {cfg.get('institution', '')}.",
        "",
        f"Please also cite the original work: {ow.get('author', '')}. "
        f"({ow.get('year', '')}). *{title}*. {ow.get('publisher', '')}.",
        "",
        f"Repository: {cfg.get('repo_url', '')}",
        "",
    ]
    (archive_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_manifest(archive_dir: Path, project: Path, registry: dict, version: str,
                    extra: dict | None = None) -> dict:
    cfg = registry.get("drive_config", {})
    files = []
    category_counts: dict[str, int] = {}
    total_bytes = 0

    for item in sorted(archive_dir.rglob("*")):
        if not item.is_file():
            continue
        if item.relative_to(archive_dir).as_posix() in ("MANIFEST.json", "CHECKSUMS.txt"):
            continue
        rel = item.relative_to(archive_dir)
        size = item.stat().st_size
        cat = categorize(rel)
        category_counts[cat] = category_counts.get(cat, 0) + 1
        total_bytes += size
        files.append({
            "path": str(rel).replace("\\", "/"),
            "size": size,
            "sha256": sha256_file(item),
            "category": cat,
        })

    author = cfg.get("author", {})
    manifest = {
        "project": registry.get("project", "Project"),
        "archive_version": version,
        "generated": datetime.now(timezone.utc).isoformat(),
        "framework_version": framework_version_label(),
        "citation": {
            "title": cfg.get("project_title", ""),
            "authors": [{
                "family-names": author.get("last_name", ""),
                "given-names": author.get("first_name", ""),
            }],
            "original_work": cfg.get("original_work", {}),
            "license": cfg.get("license", ""),
            "repository_code": cfg.get("repo_url", ""),
        },
        "category_counts": category_counts,
        "file_count": len(files),
        "total_bytes": total_bytes,
        "files": files,
    }
    if extra:
        manifest.update(extra)
    (archive_dir / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _write_checksums(archive_dir: Path, manifest: dict) -> None:
    lines = [f"{entry['sha256']}  {entry['path']}" for entry in manifest["files"]]
    (archive_dir / "CHECKSUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# Validation (A01-A13)
# --------------------------------------------------------------------------

def _validate_archive(archive_dir: Path) -> tuple[list[str], list[str]]:
    """Return (failures, warnings)."""
    failures: list[str] = []
    warnings: list[str] = []

    manifest_path = archive_dir / "MANIFEST.json"
    checksums_path = archive_dir / "CHECKSUMS.txt"
    readme_path = archive_dir / "README.md"

    # A01
    for name, p in [("MANIFEST.json", manifest_path), ("CHECKSUMS.txt", checksums_path),
                    ("README.md", readme_path)]:
        if not p.exists():
            failures.append(f"A01: {name} missing at archive root")
    if failures:
        return failures, warnings

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_paths = {}
    for entry in manifest["files"]:
        p = entry["path"]
        if not isinstance(p, str) or "\\" in p or any(x in {"", ".", ".."} for x in p.split("/")):
            raise ValueError("Unsafe manifest path")
        checked_path(archive_dir / p, archive_dir)
        if p in manifest_paths:
            raise ValueError("Duplicate manifest path")
        manifest_paths[p] = entry
    expected_checksums = "".join(f"{e['sha256']}  {e['path']}\n" for e in manifest["files"])
    if checksums_path.read_text(encoding="utf-8") != expected_checksums:
        failures.append("A04: CHECKSUMS.txt differs from manifest")

    # A02 — every file on disk is in the manifest
    on_disk = set()
    for item in archive_dir.rglob("*"):
        if item.is_file() and item.relative_to(archive_dir).as_posix() not in ("MANIFEST.json", "CHECKSUMS.txt"):
            on_disk.add(str(item.relative_to(archive_dir)).replace("\\", "/"))
    for p in sorted(on_disk - set(manifest_paths)):
        failures.append(f"A02: file on disk not in manifest: {p}")

    # A03 + A04 — manifest entries resolve, hashes match
    for p, entry in manifest_paths.items():
        fpath = archive_dir / p
        if not fpath.exists():
            failures.append(f"A03: manifest entry has no file: {p}")
            continue
        if sha256_file(fpath) != entry["sha256"]:
            failures.append(f"A04: checksum mismatch: {p}")

    # A05/A06/A07/A08 — provenance coverage
    reg_path = archive_dir / "provenance" / "registry.json"
    if reg_path.exists():
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
        prov_series = archive_dir / "provenance" / "series"
        prov_figures = archive_dir / "provenance" / "figures"
        dpr = {f.name.replace("_DPR.md", "") for f in prov_series.glob("*_DPR.md")} if prov_series.exists() else set()
        epr = {f.name.replace("_EPR.md", "") for f in prov_series.glob("*_EPR.md")} if prov_series.exists() else set()
        decomp = {f.name.replace("_DECOMPOSITION.md", "") for f in prov_series.glob("*_DECOMPOSITION.md")} if prov_series.exists() else set()
        fpr = {f.name.replace("_FPR.md", "") for f in prov_figures.glob("*_FPR.md")} if prov_figures.exists() else set()
        all_figs: set[str] = set()
        for sid, entry in registry.get("series", {}).items():
            if sid not in dpr:
                failures.append(f"A05: series {sid} has no DPR")
            if isinstance(entry.get("extension"), dict) and sid not in epr:
                failures.append(f"A06: extended series {sid} has no EPR")
            if sid not in decomp:
                warnings.append(f"A07: series {sid} has no decomposition")
            for fig in entry.get("figures", []) or []:
                all_figs.add(fig.replace(".", ""))
        for fig in sorted(all_figs):
            # FPR filenames use the Fig2.1 form; normalize both sides
            if fig not in {f.replace(".", "") for f in fpr}:
                warnings.append(f"A08: figure {fig} has no FPR")

    # A09/A10 — secrets + absolute paths
    for p in sorted(manifest_paths):
        fpath = archive_dir / p
        if fpath.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                failures.append(f"A09: possible secret in {p}")
                break
        if ABS_PATH_PATTERN.search(text):
            warnings.append(f"A10: absolute machine path in {p}")

    # A11 — code/ runnable entry point
    if not (archive_dir / "code" / "replicate.py").exists():
        failures.append("A11: code/replicate.py missing — no runnable entry point")

    # A12 — data/ has master + at least one per-series workbook
    data_master = archive_dir / "data" / "master"
    data_series = archive_dir / "data" / "series"
    has_master = data_master.exists() and any(data_master.glob("*All_Series*"))
    has_series = data_series.exists() and any(data_series.glob("*.xlsx"))
    if not has_master:
        failures.append("A12: data/master/ has no master workbook")
    if not has_series:
        failures.append("A12: data/series/ has no per-series workbooks")

    # A13 — glossary present and non-empty
    glossary = archive_dir / "reference" / "glossary.md"
    if not glossary.exists() or glossary.stat().st_size == 0:
        warnings.append("A13: reference/glossary.md missing or empty")

    # A14 — replay receipt (v12.4): the archive names the clean-room
    # replay that certified it; the receipt file is present, hash-matched and certifying.
    rr = manifest.get("replay_receipt")
    if not rr:
        warnings.append("A14: no replay receipt in the manifest (run anu-replicator "
                        "cleanroom_replay.py and pass --replay-receipt)")
    else:
        rpath = checked_path(archive_dir / rr.get("path", RECEIPT_ARCHIVE_REL), archive_dir)
        if not rpath.is_file():
            failures.append(f"A14: replay receipt {rr.get('path')} missing from the archive")
        elif sha256_file(rpath) != rr.get("sha256"):
            failures.append("A14: replay receipt bytes differ from the manifest record")
        else:
            checker = _receipt_checker()
            problems = checker(json.loads(rpath.read_text(encoding="utf-8"))) if checker \
                else ["anu-replicator/cleanroom_replay.py not found"]
            for p in problems:
                failures.append(f"A14: replay receipt does not certify: {p}")

    # A15 — artifact identity: an archived copy of a certified artifact must carry the
    # certified bytes (a different file under the certified name is not what was replayed).
    ai = manifest.get("artifact_identity") or {}
    for row in ai.get("artifacts", []):
        for rel in row.get("archived_paths", []):
            f = checked_path(archive_dir / rel, archive_dir)
            if f.is_file() and sha256_file(f) != row.get("sha256"):
                failures.append(f"A15: archived {rel} is not the certified artifact "
                                f"{row.get('artifact')} (sha256 differs)")

    return failures, warnings


def validate_archive(archive_dir: Path) -> tuple[list[str], list[str]]:
    """Fail closed on malformed inventories and linked archive content."""
    try:
        checked_path(archive_dir, archive_dir)
        for item in archive_dir.rglob("*"):
            checked_path(item, archive_dir)
        return _validate_archive(archive_dir)
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
        return [f"A00: invalid archive: {exc}"], []


def package_verified(archive_dir: Path, manifest: dict) -> Path:
    """Expose the completed ZIP only after reading every member back."""
    final = archive_dir.with_name(archive_dir.name + ".zip")
    expected = {e["path"]: e["sha256"] for e in manifest["files"]}
    for name in ("MANIFEST.json", "CHECKSUMS.txt"):
        expected[name] = sha256_file(archive_dir / name)
    with tempfile.NamedTemporaryFile(dir=archive_dir.parent, suffix=".partial", delete=False) as handle:
        partial = Path(handle.name)
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in sorted(expected):
                src = checked_path(archive_dir / name, archive_dir)
                zf.write(src, f"{archive_dir.name}/{name}")
        with zipfile.ZipFile(partial) as zf:
            if len(zf.infolist()) != len(expected):
                raise ValueError("Unexpected ZIP member count")
            for name, checksum in expected.items():
                h = hashlib.sha256()
                with zf.open(f"{archive_dir.name}/{name}") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        h.update(block)
                if h.hexdigest() != checksum:
                    raise ValueError(f"ZIP contents changed during packaging: {name}")
        # Only create a new destination. Never replace an existing archive.
        os.link(partial, final)
        return final
    finally:
        partial.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate an Anu Archive comprehensive replication package")
    parser.add_argument("project_root", help="Path to the project root")
    parser.add_argument("--version", help="Archive version (e.g. 1.0)")
    parser.add_argument("--no-zip", action="store_true", help="Skip .zip packaging")
    parser.add_argument("--kb-root", default=str(DEFAULT_KB_ROOT_REL),
                        help="Knowledge-base root relative to the project "
                             f"(default: {DEFAULT_KB_ROOT_REL.as_posix()})")
    parser.add_argument("--replay-receipt", default=None,
                        help="REPLAY_RECEIPT.json from anu-replicator/cleanroom_replay.py; "
                             "archived under validation/ and recorded (with artifact_identity) "
                             "in MANIFEST.json")
    parser.add_argument("--publish-manifest-sha256",
                        help="Reviewed Publish digest. Omit only for private internal drafts.")
    args = parser.parse_args()
    global KB_ROOT_REL
    KB_ROOT_REL = Path(args.kb_root)

    project = Path(args.project_root).absolute()
    try:
        checked_path(project / KB_ROOT_REL, project)
        registry_path = checked_path(project / "Technical" / "series_registry.json", project)
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        version = args.version or registry.get("drive_config", {}).get("drive_version", "1.0")
        archive_dir, manifest = build_archive(
            project, version,
            Path(args.replay_receipt).absolute() if args.replay_receipt else None,
            publish_manifest_sha256=args.publish_manifest_sha256)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print()
    print(f"  MANIFEST: {manifest['file_count']} files, "
          f"{manifest['total_bytes'] / 1024 / 1024:.1f} MB")
    print(f"  categories: {manifest['category_counts']}")

    print()
    print("── Validation (A01-A15) ──")
    failures, warnings = validate_archive(archive_dir)
    for w in warnings[:15]:
        print(f"  WARN  {w}")
    if len(warnings) > 15:
        print(f"  ... and {len(warnings) - 15} more warnings")
    for fail in failures[:15]:
        print(f"  FAIL  {fail}")
    if len(failures) > 15:
        print(f"  ... and {len(failures) - 15} more failures")
    print(f"  Summary: {len(failures)} failures, {len(warnings)} warnings")

    if not args.no_zip and not failures:
        try:
            zip_path = package_verified(archive_dir, manifest)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            print(f"ERROR: ZIP packaging failed: {exc}", file=sys.stderr)
            return 2
        print(f"  packaged: {zip_path.name} "
              f"({zip_path.stat().st_size / 1024 / 1024:.1f} MB)")

    print(f"Done. Archive at {archive_dir}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
