#!/usr/bin/env python3
"""Privacy and package gate for a folder that is about to be shared.

Usage:
    gate.py <dir> --denylist <file> [--allowlist <file>] [--max-mb 30]
            [--no-gitleaks] [--json-out <file>]

Findings are {check, severity FAIL|WARN, path, line, detail}. Denylist hits report the
line number and the pattern index (0-based, among the effective pattern lines of the
denylist file) and never echo the matched text. Exit 1 when any FAIL is found.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _gcommon as gc  # noqa: E402

BUILTIN = [
    ("drive-path", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/](?![\\/])"), "Windows drive path"),
    ("user-path", re.compile(r"(?i)[A-Z]:[\\/]+Users[\\/]"), "Windows user-profile path"),
    ("config-dir", re.compile(r"\.claude-d\d"), "private config folder name"),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")  # TLD is letters: pkg@1.2.3 is not an email
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SOURCE_KEYS = re.compile(r'"(source_relpath|source_root|upstream|source_hashes)"\s*:')
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def load_patterns(path: Path) -> list[str]:
    pats = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            pats.append(s)
    return pats


def compile_patterns(pats: list[str], label: str, findings: list):
    out = []
    for i, p in enumerate(pats):
        try:
            out.append((i, re.compile(p)))
        except re.error:
            findings.append(dict(check=f"{label}-regex", severity="FAIL", path=label, line=0,
                                 detail=f"{label} pattern #{i} is not a valid regex"))
    return out


def is_text(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:8192]:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def email_ok(match: str) -> bool:
    local, _, domain = match.partition("@")
    d = domain.lower()
    return local.lower() == "noreply" or d.endswith("example.com") or d.endswith("example.org")


def add(findings, check, sev, path, line, detail):
    findings.append(dict(check=check, severity=sev, path=path, line=line, detail=detail))


def check_skill(rel: str, path: Path, text: str, root: Path, findings: list):
    parsed = gc.parse_frontmatter(text)
    if parsed is None:
        add(findings, "skill-frontmatter", "FAIL", rel, 1, "no parseable frontmatter")
        return
    fm, order = parsed
    name = fm.get("name")
    folder = path.parent.name
    if not isinstance(name, str) or not name:
        add(findings, "skill-name", "FAIL", rel, 1, "name missing")
    else:
        if name != folder:
            add(findings, "skill-name", "FAIL", rel, 1, "name does not equal the parent folder name")
        if not gc.NAME_RE.match(name) or len(name) > 64:
            add(findings, "skill-name", "FAIL", rel, 1, "name violates the Agent Skills name pattern or length")
        if "anthropic" in name or "claude" in name:
            add(findings, "skill-name", "FAIL", rel, 1, "name contains a reserved word")
    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        add(findings, "skill-description", "FAIL", rel, 1, "description missing or empty")
    elif len(desc) > 1024:
        add(findings, "skill-description", "FAIL", rel, 1, "description longer than 1024 characters")
    claude_only = False
    cur = path.parent
    while True:
        prov = cur / "PROVENANCE.json"
        if prov.is_file():
            try:
                claude_only = bool(json.loads(prov.read_text(encoding="utf-8")).get("claude_only_keys"))
            except (OSError, ValueError):
                pass
            break
        if cur == root or cur.parent == cur:
            break
        cur = cur.parent
    if not claude_only:
        extra = [k for k in order if k not in gc.ALLOWED_KEYS]
        if extra:
            add(findings, "skill-keys", "FAIL", rel, 1, "keys outside the Agent Skills set: " + ", ".join(extra))
    n = len(text.splitlines())
    if n > 500:
        add(findings, "skill-length", "WARN", rel, 0, f"SKILL.md has {n} lines (guideline: 500)")


def check_links(rel: str, path: Path, text: str, root: Path, findings: list):
    in_fence = False
    for ln, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = re.sub(r"`[^`]*`", "", line)
        for m in LINK.finditer(line):
            target = m.group(1)
            if target.startswith("#") or SCHEME.match(target) or target.startswith("<"):
                continue
            target = re.split(r"[#?]", target, maxsplit=1)[0]
            if not target:
                continue
            base = root if target.startswith("/") else path.parent
            resolved = (base / target.lstrip("/")).resolve()
            try:
                resolved.relative_to(root)
            except ValueError:
                add(findings, "link", "FAIL", rel, ln, "link leaves the tree")
                continue
            if not resolved.exists():
                add(findings, "link", "FAIL", rel, ln, "relative link does not resolve")


def run_gitleaks(root: Path, findings: list):
    exe = shutil.which("gitleaks")
    if not exe:
        add(findings, "gitleaks", "WARN", "", 0, "gitleaks unavailable: secret scan not run")
        return
    cmd = [exe, "dir", str(root), "--no-banner", "--redact", "--exit-code", "1",
           "--report-format", "json", "--report-path", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode == 0:
        return
    if proc.returncode == 1:
        try:
            leaks = json.loads(proc.stdout or "[]")
        except ValueError:
            leaks = []
        if not leaks:
            add(findings, "gitleaks", "FAIL", "", 0, "gitleaks reported leaks but the report was unreadable")
        for lk in leaks or []:
            fpath = str(lk.get("File", "")).replace("\\", "/")
            try:
                fpath = Path(lk.get("File", "")).resolve().relative_to(root).as_posix()
            except (ValueError, OSError):
                pass
            add(findings, "gitleaks", "FAIL", fpath, int(lk.get("StartLine", 0) or 0),
                f"secret pattern {lk.get('RuleID', 'unknown')} (value redacted)")
        return
    add(findings, "gitleaks", "WARN", "", 0, f"gitleaks exited with code {proc.returncode}: scan incomplete")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Privacy and package gate.")
    ap.add_argument("dir")
    ap.add_argument("--denylist", required=True)
    ap.add_argument("--allowlist")
    ap.add_argument("--max-mb", type=float, default=30)
    ap.add_argument("--no-gitleaks", action="store_true")
    ap.add_argument("--json-out")
    args = ap.parse_args(argv)

    root = Path(args.dir).resolve()
    findings: list[dict] = []
    deny_path = Path(args.denylist).resolve()
    allow_path = Path(args.allowlist).resolve() if args.allowlist else None
    deny_lines = load_patterns(deny_path)
    deny = compile_patterns(deny_lines, "denylist", findings)
    allow = compile_patterns(load_patterns(allow_path), "allowlist", findings) if allow_path else []

    files = []
    total = 0
    for rel in gc.tree_files(root):
        p = root / rel
        if p.resolve() in (deny_path, allow_path):
            continue
        files.append((rel, p))
        total += p.stat().st_size

    scanned = 0
    for rel, p in files:
        text = is_text(p)
        if text is None:
            continue
        scanned += 1
        lines = text.splitlines()
        for ln, line in enumerate(lines, 1):
            spans = [(m.start(), m.end()) for _, rx in allow for m in rx.finditer(line)]
            for idx, rx in deny:
                for m in rx.finditer(line):
                    if m.start() == m.end():
                        continue
                    if any(a <= m.start() and m.end() <= b for a, b in spans):
                        continue
                    add(findings, "denylist", "FAIL", rel, ln, f"denylist pattern #{idx} matched")
            for check, rx, label in BUILTIN:
                if rx.search(line):
                    add(findings, check, "FAIL", rel, ln, label)
            for m in EMAIL.finditer(line):
                if not email_ok(m.group(0)):
                    add(findings, "email", "FAIL", rel, ln, "email address")
        for i, pat in enumerate(deny_lines):
            if pat in text:
                add(findings, "denylist-verbatim", "FAIL", rel, 0,
                    f"file contains denylist line #{i} verbatim")
        if p.name in ("PROVENANCE.json", "RELEASE_MANIFEST.json"):
            for ln, line in enumerate(lines, 1):
                for m in SOURCE_KEYS.finditer(line):
                    add(findings, "source-path-key", "FAIL", rel, ln,
                        f"public record carries a private key ({m.group(1)})")
        if p.name == "SKILL.md":
            check_skill(rel, p, text, root, findings)
        if p.suffix.lower() == ".md":
            check_links(rel, p, text, root, findings)

    if total > args.max_mb * 1024 * 1024:
        add(findings, "size", "FAIL", "", 0, f"total size {total / 1048576:.1f} MB exceeds {args.max_mb} MB")
    if not args.no_gitleaks:
        run_gitleaks(root, findings)

    findings.sort(key=lambda f: (f["severity"] != "FAIL", f["check"], f["path"], f["line"], f["detail"]))
    fails = sum(f["severity"] == "FAIL" for f in findings)
    warns = sum(f["severity"] == "WARN" for f in findings)
    report = {"dir": root.name, "files_total": len(files), "files_scanned": scanned,
              "fail": fails, "warn": warns, "findings": findings}
    out = Path(args.json_out) if args.json_out else root.parent / f"{root.name}.gate.json"
    gc.write_text(out, gc.dump_json(report))
    print(f"gate: {scanned} text files scanned ({len(files)} total), {fails} FAIL, {warns} WARN")
    for f in findings[:50]:
        print(f"  {f['severity']} {f['check']} {f['path']}:{f['line']} {f['detail']}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
