"""Shared helpers for the genericize scripts (stdlib only).

Hashing, deterministic JSON, tree hashing and a small SKILL.md frontmatter
reader/normalizer. The frontmatter handling covers the YAML subset that skill
files use: top-level scalars, block scalars, one-level maps and lists.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git"}

ALLOWED_KEYS = ["name", "description", "license", "compatibility", "metadata", "allowed-tools"]
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
KEY_RE = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_-]*):(.*)$")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dump_json(obj) -> str:
    """Deterministic JSON text: sorted keys, 2-space indent, LF, trailing newline."""
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_text(path: Path, text: str) -> None:
    """Write text as UTF-8 with LF endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def tree_files(root: Path) -> list[str]:
    """Sorted posix relpaths of every file under root, skipping cache folders."""
    out = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        out.append(rel.as_posix())
    return sorted(out)


def tree_sha256(root: Path) -> tuple[str, int]:
    """sha256 over sorted 'relpath\\0sha256\\n' lines. Returns (digest, file count)."""
    h = hashlib.sha256()
    files = tree_files(root)
    for rel in files:
        h.update(f"{rel}\0{sha256_file(root / rel)}\n".encode("utf-8"))
    return h.hexdigest(), len(files)


# ---------------------------------------------------------------- frontmatter

def split_frontmatter(text: str):
    """Return (front_lines, body) or None when the text has no frontmatter."""
    text = text.lstrip("\ufeff")
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].rstrip() == "---":
            return lines[1:i], "\n".join(lines[i + 1:])
    return None


def fm_blocks(front_lines: list[str]) -> list[list]:
    """Group frontmatter lines into [key, [lines...]] blocks at column 0."""
    blocks: list[list] = []
    for line in front_lines:
        m = KEY_RE.match(line)
        if m and not line.startswith((" ", "\t")):
            blocks.append([m.group(1), [line]])
        elif blocks:
            blocks[-1][1].append(line)
    return blocks


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        inner = s[1:-1]
        if s[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        else:
            inner = inner.replace("''", "'")
        return inner
    return s


def block_value(key: str, lines: list[str]):
    """Value of one block: str, dict[str,str] or list[str]."""
    first = KEY_RE.match(lines[0]).group(2).strip()
    rest = lines[1:]
    if first in ("|", "|-", "|+", ">", ">-", ">+"):
        body = [r.strip() for r in rest]
        if first.startswith("|"):
            return "\n".join(body).strip()
        parts, para = [], []
        for b in body:
            if b:
                para.append(b)
            elif para:
                parts.append(" ".join(para))
                para = []
        if para:
            parts.append(" ".join(para))
        return "\n".join(parts).strip()
    if first == "":
        items = [r for r in rest if r.strip() and not r.strip().startswith("#")]
        if items and all(i.lstrip().startswith("- ") or i.strip() == "-" for i in items):
            return [_unquote(i.lstrip()[1:].strip()) for i in items]
        result = {}
        for i in items:
            m = re.match(r"^\s+([^:\s][^:]*):\s*(.*)$", i)
            if m:
                result[m.group(1).strip()] = _unquote(m.group(2))
        return result
    cont = [r.strip() for r in rest if r.strip()]
    if cont:
        return " ".join([_unquote(first)] + cont) if first[0] not in "\"'" else _unquote(" ".join([first] + cont))
    return _unquote(first)


def parse_frontmatter(text: str):
    """Return (dict key->value, order list) or None without frontmatter."""
    parts = split_frontmatter(text)
    if parts is None:
        return None
    blocks = fm_blocks(parts[0])
    return {k: block_value(k, ls) for k, ls in blocks}, [k for k, _ in blocks]


def normalize_skill(text: str, folder_name: str, framework_version: str | None,
                    claude_only: bool) -> tuple[str, list[str]]:
    """Rewrite a SKILL.md frontmatter. Returns (new_text, notes)."""
    notes: list[str] = []
    parts = split_frontmatter(text)
    if parts is None:
        return text, ["no frontmatter"]
    front, body = parts
    blocks = fm_blocks(front)
    by_key: dict[str, list[str]] = {}
    order: list[str] = []
    for k, ls in blocks:
        by_key[k] = ls
        order.append(k)
    if "name" not in by_key:
        by_key["name"] = [f"name: {folder_name}"]
        notes.append("name added from folder")
    if not claude_only:
        # Keys outside the open standard are kept as metadata strings rather than lost, when they
        # are single-line scalars (metadata is a string map). Multi-line values are dropped.
        moved = []
        for k in order:
            if k in ALLOWED_KEYS or len(by_key[k]) != 1:
                continue
            value = KEY_RE.match(by_key[k][0]).group(2).strip()
            if not value:
                continue
            meta = by_key.get("metadata")
            if meta is None or KEY_RE.match(meta[0]).group(2).strip() != "":
                meta = by_key["metadata"] = ["metadata:"]
                if "metadata" not in order:
                    order.append("metadata")
            meta.append(f"  {k}: {value}")
            moved.append(k)
        for k in moved:
            del by_key[k]
            order.remove(k)
        if moved:
            notes.append("moved to metadata: " + ", ".join(moved))
    if framework_version:
        meta = by_key.get("metadata")
        fv_line_value = '"' + framework_version.replace('"', '\\"') + '"'
        if meta is None or KEY_RE.match(meta[0]).group(2).strip() != "":
            by_key["metadata"] = ["metadata:", f"  framework_version: {fv_line_value}"]
        else:
            children = [m for m in meta[1:] if m.strip() and not m.strip().startswith("framework_version:")]
            indent = "  "
            for c in children:
                indent = c[: len(c) - len(c.lstrip())] or "  "
                break
            by_key["metadata"] = [meta[0]] + children + [f"{indent}framework_version: {fv_line_value}"]
    out: list[str] = []
    for k in ALLOWED_KEYS:
        if k in by_key:
            out.extend(l.rstrip() for l in by_key[k])
    if claude_only:
        for k in order:
            if k not in ALLOWED_KEYS:
                out.extend(l.rstrip() for l in by_key[k])
    else:
        dropped = [k for k in order if k not in ALLOWED_KEYS]
        if dropped:
            notes.append("dropped keys: " + ", ".join(dropped))
    while out and not out[-1].strip():
        out.pop()
    return "---\n" + "\n".join(out) + "\n---\n" + body, notes
