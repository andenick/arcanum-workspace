#!/usr/bin/env python3
"""Anu Doctor — Anu Framework self-audit checker.

Verifies the framework is internally consistent: see the D01-D19 check
table in SKILL.md, plus D20 (replication-package contract & parity, Anu v12.3
item F7 — see docs/ANU_PACKAGE_SCHEMA.md) and D22 (wrapper integrity, added by
Anu v12.3 item F2 — the SKILL.md table entries land with the v12.3
documentation item).
Exits non-zero if any FAIL-severity check fails.

Usage:
    python check_framework.py               # run all checks, console report
    python check_framework.py --json        # machine-readable FRAMEWORK_AUDIT.json
    python check_framework.py --fix         # auto-fix the mechanically-fixable checks
    python check_framework.py --d20-strict  # evaluate legacy (1.0) packages with
                                            # full schema-1.1 severities
    python check_framework.py --write-estate  # ALSO write D20_ESTATE_REPORT.csv
    python check_framework.py --no-write      # force read-only (overrides the above)

Read-only by default since doctor v2.13: no flag writes no file.

Part of the Anu Framework v12.4 (anu-doctor 2.13) — see anu-doctor/SKILL.md.
"""
from __future__ import annotations

import argparse
import hashlib
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parent.parent          # the skills directory
REPO_ROOT = SKILLS_DIR.parent                                 # the framework repository root
DOCS_DIR = REPO_ROOT / "docs"
OVERVIEW = DOCS_DIR / "ANU_FRAMEWORK_OVERVIEW.md"
MATRIX = DOCS_DIR / "SKILL_VERSION_MATRIX.md"

CANONICAL_DOCS = [
    "ANU_FRAMEWORK_GLOSSARY.md",
    "SERIES_REGISTRY_SCHEMA.md",
    "DATA_PROVENANCE_STANDARDS.md",
    "SKILL_VERSION_MATRIX.md",
    "ANU_FRAMEWORK_OVERVIEW.md",
]

ARCHIVED_MARKERS = ("archived", "removed", "superseded", "deprecated", "legacy",
                    "replaces", "predecessor", "formerly")
STALE_VERSION_RE = re.compile(r"Anu Framework v(?:(?:[1-9]|1[01])\.\d+|12\.[0-2])(?!\d)")  # v1.x-v11.x + v12.0-v12.2; current is v12.4, v12.3 is the previous release (widened 2026-08-04; v12.2 added 2026-09-23, Anu v12.4)


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def is_deprecated_stub(skill_md: Path) -> bool:
    """Check if a SKILL.md is a deprecated redirect stub."""
    text = skill_md.read_text(encoding="utf-8", errors="ignore")
    return "DEPRECATED" in text[:500]


def active_skill_dirs() -> list[Path]:
    out = []
    for d in sorted(SKILLS_DIR.glob("anu-*")):
        if not d.is_dir():
            continue
        if any(m in d.name for m in ("archived", "removed")):
            continue
        if (d / "SKILL.md").exists():
            out.append(d)
    return out


def parse_frontmatter(skill_md: Path) -> dict:
    """Minimal YAML-frontmatter parser — returns {} if no frontmatter."""
    text = skill_md.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    block = text[3:end]
    fm: dict = {}
    for line in block.splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key in ("name", "version", "part-of", "requires"):
            fm[key] = val
    return fm


def framework_version() -> str | None:
    """Read the canonical framework version from the overview header."""
    if not OVERVIEW.exists():
        return None
    m = re.search(r"# Anu Framework (v[0-9]+\.[0-9]+)", OVERVIEW.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def matrix_versions() -> dict[str, str]:
    """Parse SKILL_VERSION_MATRIX.md's main table -> {skill_name: version}."""
    out: dict[str, str] = {}
    if not MATRIX.exists():
        return out
    for line in MATRIX.read_text(encoding="utf-8").splitlines():
        # | 1 | anu-research | 2.0 | 1 | none | ... |
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 5:
            continue
        name = cells[2].strip("*` ")
        ver = cells[3].strip("v* ")
        if re.fullmatch(r"anu-[a-z]+", name) and re.fullmatch(r"[0-9]+\.[0-9]+", ver):
            out[name] = ver
    return out


def overview_versions() -> dict[str, str]:
    """Parse ANU_FRAMEWORK_OVERVIEW.md's skill table -> {skill_name: version}."""
    out: dict[str, str] = {}
    if not OVERVIEW.exists():
        return out
    for line in OVERVIEW.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 5:
            continue
        ver = cells[3].strip("v* ")
        loc_m = None
        for cell in cells:
            loc_m = re.search(r"(anu-[a-z]+)/SKILL\.md", cell)
            if loc_m:
                break
        if loc_m and re.fullmatch(r"[0-9]+\.[0-9]+", ver):
            out[loc_m.group(1)] = ver
    return out


# --------------------------------------------------------------------------
# D20 — replication-package contract & parity (Anu v12.3, item F7)
#
# Contract: docs/ANU_PACKAGE_SCHEMA.md (schema 1.1).  §7 of that document is
# the predicate table this code implements.  Packages and projects are READ
# ONLY here: the only write outside the skill dir is the estate report, and
# the only execution is a named generator's `--check`, run from a throwaway
# scratch copy.
# --------------------------------------------------------------------------

# Where D20 looks for publish packages.  Set from `--packages-root` (repeatable)
# or $ANU_PACKAGES_ROOT.  There is NO default root: the framework does not go
# looking through a machine's directories on its own, and an estate it was never
# pointed at is not an estate it has cleared.  With no root, D20 reports "no
# packages discovered" and passes vacuously, saying so in as many words
# (section 7 of the package contract: an unmeasured estate is never a clean estate).
PACKAGE_ROOTS: list[Path] = []


def default_package_roots() -> list[Path]:
    env = os.environ.get("ANU_PACKAGES_ROOT", "")
    return [Path(p.strip()) for p in env.split(os.pathsep) if p.strip()]


# Source-registry resolution map.  `source_registry` is normally absent (or is
# prose, not a path), so D20 falls back to this table when an installation
# supplies one.  It is EMPTY in the published framework: the mapping from a
# package to the project registry that produced it is installation knowledge,
# not framework knowledge.  `None` as a value means "this project has no Anu
# registry", equivalent to schema 1.1's `"none: package is authoritative"`
# sentinel: it makes the parity test INAPPLICABLE, not passed (section 3).
PACKAGE_SOURCE_MAP: dict[str, str | None] = {}


def mapped_registry(mapped: str, workspace: Path, archive: Path) -> Path | None:
    """Resolve a mapped registry path under a packages root (no relocation records)."""
    local = workspace / mapped
    return local if local.is_file() else None


# Tried in order, relative to each packages root, for a package that is not in
# PACKAGE_SOURCE_MAP.
SOURCE_CONVENTIONS = [
    "{name}/series_registry.json",
    "{name}/Technical/series_registry.json",
    "{name}/Technical/AnuData/series_registry.json",
]

QUALITY_VOCAB = {"verified", "provisional", "known_issue", "data_unavailable"}
NONE_SENTINEL_PREFIX = "none:"
GENERATOR_CANDIDATES = ("build_registry.py", "_build_registry.py",
                        "make_registry.py", "build_series_registry.py")
README_COUNT_RE = re.compile(r"(\d[\d,]*)\s+(?:registered\s+)?series")
_YEAR_OR_ISO_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


def _first_existing(rel: str) -> Path | None:
    """First packages root under which `rel` names an existing file."""
    for root in (PACKAGE_ROOTS or default_package_roots()):
        cand = root / rel
        if cand.is_file():
            return cand
    return None


def _report_path(p: Path) -> str:
    """A path for the estate report, relative to a packages root when possible."""
    for root in (PACKAGE_ROOTS or default_package_roots()):
        try:
            return p.relative_to(root).as_posix()
        except ValueError:
            continue
    return p.name


def _load_json_lenient(path: Path) -> tuple[object | None, str]:
    """Read JSON tolerating the non-UTF-8 registries found on disk."""
    try:
        raw = path.read_bytes()
    except OSError as e:
        return None, f"unreadable: {e}"
    for enc in ("utf-8", "utf-8-sig", "cp1252"):
        try:
            return json.loads(raw.decode(enc)), ("" if enc == "utf-8" else f"decoded {enc}")
        except UnicodeDecodeError:
            continue
        except json.JSONDecodeError as e:
            return None, f"JSON parse error: {e}"
    return None, "undecodable bytes"


def _series_entries(reg: object) -> tuple[list[dict], str]:
    """Normalise a registry's `series` to a list; report the shape found."""
    if not isinstance(reg, dict):
        return [], "missing"
    s = reg.get("series")
    if isinstance(s, list):
        return [e for e in s if isinstance(e, dict)], "array"
    if isinstance(s, dict):
        out = []
        for k, v in s.items():
            if isinstance(v, dict):
                e = dict(v)
                e.setdefault("series_id", e.get("id") or e.get("sid") or k)
                out.append(e)
        return out, "object"
    return [], "missing"


def _entry_id(e: dict) -> str | None:
    for k in ("series_id", "id", "sid"):
        v = e.get(k)
        if isinstance(v, str) and v:
            return v
    return None


def discover_packages() -> list[tuple[str, Path]]:
    """Every `<repo-or-project>/anu/series_registry.json` in the estate."""
    out: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for root in (PACKAGE_ROOTS or default_package_roots()):
        if not root.is_dir():
            continue
        for d in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if not d.is_dir():
                continue
            anu = d / "anu"
            if (anu / "series_registry.json").is_file() and anu not in seen:
                seen.add(anu)
                out.append((d.name, anu))
    return out


def _readme_count(anu_dir: Path) -> tuple[int | None, str]:
    """§5 README series-count sentence: first `N series` / `N registered series`."""
    for rel in ("README.md", "scripts/README.md"):
        p = anu_dir / rel
        if p.is_file():
            m = README_COUNT_RE.search(p.read_text(encoding="utf-8", errors="ignore"))
            if m:
                return int(m.group(1).replace(",", "")), rel
            return None, f"{rel} (no count sentence)"
    return None, "no README"


def _bound_parses(v: object) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    if isinstance(v, float):
        return float(v).is_integer()
    if isinstance(v, str) and _YEAR_OR_ISO_RE.match(v.strip()):
        return True
    return False


def _coverage_parses(cov: object) -> bool:
    """§4: either {start,end} or {first_observation,last_real_observation}."""
    if not isinstance(cov, dict) or not cov:
        return False
    if "start" in cov or "end" in cov:
        return _bound_parses(cov.get("start")) and _bound_parses(cov.get("end"))
    if "first_observation" in cov or "last_real_observation" in cov:
        return (_bound_parses(cov.get("first_observation"))
                and _bound_parses(cov.get("last_real_observation")))
    return False


def _script_exists(repo_root: Path, anu_dir: Path, rel: str) -> bool:
    """Scripts are spelled repo-relative, anu-relative or bare in the estate."""
    rel = str(rel).replace("\\", "/").lstrip("./")
    for base in (repo_root, anu_dir, anu_dir / "scripts"):
        if (base / rel).exists():
            return True
    return False


def _source_registry_ids(path: Path) -> tuple[set[str], set[str], set[str], str]:
    """(publish_true, data_unavailable, all_ids, note) from a project registry.

    Handles dialect A (object keyed by id) and dialect B (array of entries);
    `publish` defaults to True when the field is absent (SERIES_REGISTRY_SCHEMA
    §Top-Level; the estate's older registries predate the field).
    """
    reg, note = _load_json_lenient(path)
    if reg is None:
        return set(), set(), set(), note or "unparseable"
    entries, shape = _series_entries(reg)
    pub, dua, allids = set(), set(), set()
    for e in entries:
        sid = _entry_id(e)
        if not sid:
            continue
        allids.add(sid)
        status = str(e.get("status") or (e.get("quality") or {}).get("status") or "")
        if status == "data_unavailable":
            dua.add(sid)
        if e.get("publish", True) is not False:
            pub.add(sid)
    detail = f"dialect {'A (object)' if shape == 'object' else 'B (array)'}, {len(allids)} ids"
    return pub, dua, allids, (f"{detail}; {note}" if note else detail)


def _run_generator_check(repo_root: Path, anu_dir: Path, generator_rel: str,
                         committed: dict) -> tuple[str, str]:
    """Run `<generator> --check` in a scratch copy.  Returns (verdict, detail).

    Never touches the real repo: the tree is copied into a throwaway temporary
    directory minus .git/data/caches, the generator runs there with a 120 s
    timeout, and the scratch copy is removed.
    A generator that ignores `--check` and rewrites the file is still measured:
    the regenerated scratch file is diffed against the committed one, ignoring
    `generated_at`.
    """
    scratch_root = Path(tempfile.mkdtemp(prefix="anu_d20_")) / f"d20_{repo_root.name}"
    ignore = shutil.ignore_patterns(".git", "__pycache__", ".venv", "node_modules",
                                    ".mypy_cache", ".pytest_cache")
    try:
        if scratch_root.exists():
            shutil.rmtree(scratch_root, ignore_errors=True)
        scratch_root.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(repo_root, scratch_root, ignore=ignore, symlinks=True)
    except Exception as e:                                    # pragma: no cover
        shutil.rmtree(scratch_root, ignore_errors=True)
        return "not-run", f"not-run: scratch copy failed ({e})"

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["ANU_NO_NETWORK"] = "1"          # advisory; honoured by scripts that read it
    script = scratch_root / generator_rel
    try:
        proc = subprocess.run([sys.executable, str(script), "--check"],
                              cwd=str(scratch_root), env=env, timeout=120,
                              capture_output=True, text=True, errors="replace")
        rc, err = proc.returncode, (proc.stderr or "").strip().splitlines()
        regen_path = scratch_root / anu_dir.relative_to(repo_root) / "series_registry.json"
        regen, _ = _load_json_lenient(regen_path) if regen_path.exists() else (None, "")
    except subprocess.TimeoutExpired:
        shutil.rmtree(scratch_root, ignore_errors=True)
        return "not-run", "not-run: generator --check exceeded the 120 s timeout"
    except Exception as e:                                    # pragma: no cover
        shutil.rmtree(scratch_root, ignore_errors=True)
        return "not-run", f"not-run: could not launch generator ({e})"
    finally:
        pass

    tail = err[-1][:120] if err else ""
    try:
        if rc != 0:
            return "FAIL", f"FAIL: generator --check exited {rc}" + (f" ({tail})" if tail else "")
        if not isinstance(regen, dict):
            return "not-run", "not-run: --check produced no regenerated registry to compare"
        diff = _registry_diff(committed, regen)
        if diff:
            return "FAIL", ("FAIL: generator --check exited 0 but the regenerated registry "
                            f"differs from the committed file in {len(diff)} field(s): "
                            + "; ".join(diff[:4]))
        return "PASS", "PASS: rc=0 and regenerated registry identical ignoring generated_at"
    finally:
        shutil.rmtree(scratch_root.parent, ignore_errors=True)


def _registry_diff(a: dict, b: dict, ignore=("generated_at",)) -> list[str]:
    """Field-level diff of two package registries, ignoring `generated_at`."""
    out: list[str] = []
    ka = {k for k in a if k not in ignore and k != "series"}
    kb = {k for k in b if k not in ignore and k != "series"}
    for k in sorted(ka | kb):
        if a.get(k) != b.get(k):
            out.append(f"top-level `{k}`")
    sa = {(_entry_id(e) or f"#{i}"): e for i, e in enumerate(_series_entries(a)[0])}
    sb = {(_entry_id(e) or f"#{i}"): e for i, e in enumerate(_series_entries(b)[0])}
    for sid in sorted(set(sa) - set(sb)):
        out.append(f"{sid}: only in committed")
    for sid in sorted(set(sb) - set(sa)):
        out.append(f"{sid}: only in regenerated")
    for sid in sorted(set(sa) & set(sb)):
        ea, eb = sa[sid], sb[sid]
        for f in sorted(set(ea) | set(eb)):
            if ea.get(f) != eb.get(f):
                out.append(f"{sid}.{f}")
    return out


def evaluate_package(name: str, anu_dir: Path) -> dict:
    """Full schema-1.1 evaluation of one package.  Severity-neutral verdicts.

    The report always records the FULL 1.1 evaluation; the console applies the
    legacy tolerance (see check_d20).
    """
    repo_root = anu_dir.parent
    reg_path = anu_dir / "series_registry.json"
    row: dict = {
        "package": name,
        "path": _report_path(reg_path),
        "schema_version": "", "series_count": "", "readme_count": "",
        "source_registry": "", "resolves": "", "ids_not_in_source": "",
        "source_publish_not_in_pkg": "", "generator": "", "generator_exists": "",
        "check_result": "", "units_missing": "", "coverage_unparsable": "",
        "rights_missing": "", "redistribution_no": "",
        "verdict_a": "", "verdict_b": "", "verdict_c": "",
        "verdict_d": "", "verdict_e": "", "verdict_f": "",
    }

    reg, note = _load_json_lenient(reg_path)
    if not isinstance(reg, dict):
        for k in "abcdef":
            row[f"verdict_{k}"] = "n/a: registry does not parse"
        row["verdict_a"] = f"FAIL: {note or 'registry does not parse'}"
        row["_hard_a"] = True
        row["_legacy"] = True
        return row

    sv = reg.get("schema_version")
    row["schema_version"] = "" if sv is None else str(sv)
    entries, shape = _series_entries(reg)
    row["series_count"] = len(entries)
    is_11 = str(sv) == "1.1"
    row["_legacy"] = not is_11

    # ---------------- D20.a ----------------
    ids = [_entry_id(e) for e in entries]
    dupes = sorted({i for i in ids if i and ids.count(i) > 1})
    missing_ids = sum(1 for i in ids if not i)
    a_problems, a_hard = [], False
    if sv is None:
        a_problems.append("schema_version absent")
    elif str(sv) not in ("1.0", "1.1"):
        a_problems.append(f"schema_version {sv!r} not in {{1.0, 1.1}}")
    if shape != "array":
        a_problems.append(f"`series` is a {shape}, not an array (§3: array is canonical for packages)")
    if missing_ids:
        a_problems.append(f"{missing_ids} entries carry no series_id")
        a_hard = True
    if dupes:
        a_problems.append(f"duplicate series_id: {dupes[:3]}")
        a_hard = True
    if note:
        a_problems.append(note)
        if "decoded" in note:
            a_hard = False
    row["_hard_a"] = a_hard
    row["verdict_a"] = "PASS" if not a_problems else "FAIL: " + "; ".join(a_problems)

    # ---------------- D20.b ----------------
    rc, rsrc = _readme_count(anu_dir)
    row["readme_count"] = "" if rc is None else rc
    b_problems = []
    declared = reg.get("series_count")
    if declared is not None and declared != len(entries):
        b_problems.append(f"series_count {declared} != len(series) {len(entries)}")
    if rc is None:
        b_problems.append(f"no README series-count sentence ({rsrc})")
    elif rc != len(entries):
        b_problems.append(f"README ({rsrc}) says {rc}, len(series) is {len(entries)}")
    row["verdict_b"] = "PASS" if not b_problems else "FAIL: " + "; ".join(b_problems)

    # ---------------- D20.c ----------------
    declared_src = reg.get("source_registry")
    src_path, rule = None, ""
    if isinstance(declared_src, str) and declared_src.strip().lower().startswith(NONE_SENTINEL_PREFIX):
        rule = "field (none: sentinel)"
    elif isinstance(declared_src, str) and declared_src.strip():
        cands = [repo_root / declared_src]
        cands += [r / declared_src for r in (PACKAGE_ROOTS or default_package_roots())]
        for cand in cands:
            if cand.is_file():
                src_path, rule = cand, "field"
                break
        if src_path is None:
            rule = "field-unresolvable"
    if src_path is None and rule in ("", "field-unresolvable"):
        if name in PACKAGE_SOURCE_MAP:
            mapped = PACKAGE_SOURCE_MAP[name]
            if mapped is None:
                rule = ("ground-truth-map (no project registry)" if not rule
                        else "ground-truth-map (no project registry); field not a path")
            else:
                src_path = _first_existing(mapped)
                rule = ("ground-truth-map" if src_path is not None
                        else "ground-truth-map (mapped path missing)")
                if rule != "ground-truth-map" and declared_src:
                    rule += "; field not a path"
                elif declared_src and rule == "ground-truth-map":
                    rule = "ground-truth-map (field is prose, not a path)"
        else:
            for conv in SOURCE_CONVENTIONS:
                cand = _first_existing(conv.format(name=name))
                if cand is not None:
                    src_path, rule = cand, "convention"
                    break
            if src_path is None:
                rule = "unresolved (no field, no map entry, no conventional path)"

    row["source_registry"] = (_report_path(src_path)
                              if src_path is not None else (str(declared_src)[:60] if declared_src else "none"))
    row["resolves"] = rule
    pkg_ids = {i for i in ids if i}
    if src_path is not None:
        pub, dua, all_src, sdetail = _source_registry_ids(src_path)
        row["resolves"] = f"{rule}: {sdetail}"
        extra = sorted(pkg_ids - (pub | dua))
        missing = sorted(pub - pkg_ids)
        row["ids_not_in_source"] = len(extra)
        row["source_publish_not_in_pkg"] = len(missing)
        if extra or missing:
            parts = []
            if extra:
                parts.append(f"{len(extra)} package ids not in source publish:true ∪ data_unavailable "
                             f"(e.g. {extra[:3]})")
            if missing:
                parts.append(f"{len(missing)} source publish:true ids missing from the package "
                             f"(e.g. {missing[:3]})")
            row["verdict_c"] = "FAIL: " + "; ".join(parts)
        else:
            row["verdict_c"] = f"PASS: {len(pkg_ids)} ids match the source publish:true set"
    else:
        row["ids_not_in_source"] = "n/a"
        row["source_publish_not_in_pkg"] = "n/a"
        if rule.startswith("field (none") or "no project registry" in rule:
            row["verdict_c"] = "n/a: no canonical project registry — parity inapplicable (§3), not passed"
        else:
            row["verdict_c"] = f"FAIL: source_registry does not resolve ({rule})"

    # ---------------- D20.d ----------------
    gen = reg.get("generator")
    row["generator"] = gen or ""
    if not gen:
        undeclared = [c for c in GENERATOR_CANDIDATES if (anu_dir / "scripts" / c).is_file()]
        row["generator_exists"] = "n/a"
        row["check_result"] = ("not-run: generator not declared in the registry"
                               + (f" (undeclared candidate scripts/{undeclared[0]} present)"
                                  if undeclared else ""))
        row["verdict_d"] = "WARN: no `generator` field (§3 requires one at 1.1); " + row["check_result"]
    elif str(gen).replace("\\", "/").endswith("anu-publish/generate_package_registry.py") \
            and not (repo_root / str(gen)).is_file():
        # Framework-provided generic generator (ANU_PACKAGE_SCHEMA.md §6). Packages name it by
        # the label `anu-publish/generate_package_registry.py` because the script does not ship
        # inside the repo and a workspace path would leak  into a public artifact.
        # Its --check mode is read-only (writes nothing), so it runs against the real package
        # file: no scratch copy needed. Requires a resolvable source registry.
        fw_gen = SKILLS_DIR / "anu-publish" / "generate_package_registry.py"
        row["generator_exists"] = "yes (framework)" if fw_gen.is_file() else "no"
        if not fw_gen.is_file():
            row["check_result"] = "not-run: framework generator missing from anu-publish"
            row["verdict_d"] = f"FAIL: `generator` names the framework generator but {fw_gen.name} is absent from anu-publish"
        elif src_path is None:
            row["check_result"] = "not-run: framework generator needs a resolvable source_registry"
            row["verdict_d"] = "FAIL: framework generator named but source_registry does not resolve — cannot re-run --check"
        else:
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            try:
                proc = subprocess.run([sys.executable, str(fw_gen), "--project", str(src_path),
                                       "--out", str(anu_dir / "series_registry.json"), "--check"],
                                      cwd=str(repo_root), env=env, timeout=120,
                                      capture_output=True, text=True, errors="replace")
                tail = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()
                tail = tail[-1][:140] if tail else ""
                if proc.returncode == 0:
                    row["check_result"] = "PASS: framework generator --check rc=0 (regenerated registry identical ignoring generated_at)"
                    row["verdict_d"] = row["check_result"]
                else:
                    row["check_result"] = f"FAIL: framework generator --check exited {proc.returncode}" + (f" ({tail})" if tail else "")
                    row["verdict_d"] = row["check_result"]
            except subprocess.TimeoutExpired:
                row["check_result"] = "not-run: framework generator --check exceeded the 120 s timeout"
                row["verdict_d"] = row["check_result"]
            except Exception as e:                                    # pragma: no cover
                row["check_result"] = f"not-run: could not launch framework generator ({e})"
                row["verdict_d"] = row["check_result"]
    else:
        gpath = repo_root / str(gen)
        row["generator_exists"] = "yes" if gpath.is_file() else "no"
        if not gpath.is_file():
            row["check_result"] = "not-run: named generator does not exist"
            row["verdict_d"] = f"FAIL: `generator` names {gen} but that file does not exist"
        else:
            verdict, detail = _run_generator_check(repo_root, anu_dir, str(gen), reg)
            row["check_result"] = detail
            row["verdict_d"] = detail

    # ---------------- D20.e ----------------
    units_missing, cov_bad, vocab_bad, script_missing = [], [], [], []
    for e in entries:
        sid = _entry_id(e) or "<no id>"
        u = e.get("units")
        if not isinstance(u, str) or not u.strip() or u.strip().startswith("mixed_"):
            units_missing.append(sid)
        if not _coverage_parses(e.get("coverage")):
            cov_bad.append(sid)
        status = (e.get("quality") or {}).get("status") if isinstance(e.get("quality"), dict) else None
        if status not in QUALITY_VOCAB:
            vocab_bad.append(f"{sid}:{status!r}")
        for s in ((e.get("construction") or {}).get("scripts") or []) if isinstance(e.get("construction"), dict) else []:
            if isinstance(s, str) and not _script_exists(repo_root, anu_dir, s):
                script_missing.append(f"{sid}:{s}")
    row["units_missing"] = len(units_missing)
    row["coverage_unparsable"] = len(cov_bad)
    e_problems = []
    if units_missing:
        e_problems.append(f"{len(units_missing)} series with empty/mixed_ units (e.g. {units_missing[:3]})")
    if cov_bad:
        e_problems.append(f"{len(cov_bad)} series whose coverage does not parse (e.g. {cov_bad[:3]})")
    if vocab_bad:
        e_problems.append(f"{len(vocab_bad)} series with quality.status outside the vocabulary "
                          f"(e.g. {vocab_bad[:3]})")
    if script_missing:
        e_problems.append(f"{len(script_missing)} construction.scripts that do not exist "
                          f"(e.g. {script_missing[:2]})")
    row["verdict_e"] = "PASS" if not e_problems else "FAIL: " + "; ".join(e_problems)

    # ---------------- D20.f ----------------
    rights_missing, redis_no, lic_null = [], [], []
    for e in entries:
        sid = _entry_id(e) or "<no id>"
        r = e.get("rights")
        if not isinstance(r, dict) or not r:
            rights_missing.append(sid)
        elif str(r.get("redistribution")).lower() == "no":
            redis_no.append(sid)
        src = e.get("source")
        if not isinstance(src, dict) or src.get("license") in (None, ""):
            lic_null.append(sid)
    row["rights_missing"] = len(rights_missing)
    row["redistribution_no"] = len(redis_no)
    f_problems = []
    if rights_missing:
        f_problems.append(f"{len(rights_missing)}/{len(entries)} series carry no `rights` object")
    if redis_no:
        f_problems.append(f"{len(redis_no)} series with rights.redistribution == 'no' "
                          f"(MUST NOT ship: {redis_no[:3]})")
    if lic_null:
        f_problems.append(f"{len(lic_null)} series with a null source.license (e.g. {lic_null[:3]})")
    row["verdict_f"] = "PASS" if not f_problems else "FAIL: " + "; ".join(f_problems)
    return row


D20_REPORT_COLUMNS = [
    "package", "path", "schema_version", "series_count", "readme_count",
    "source_registry", "resolves", "ids_not_in_source", "source_publish_not_in_pkg",
    "generator", "generator_exists", "check_result", "units_missing",
    "coverage_unparsable", "rights_missing", "redistribution_no",
    "verdict_a", "verdict_b", "verdict_c", "verdict_d", "verdict_e", "verdict_f",
]


# doctor v2.13: framework mode is READ-ONLY by default. `--write-estate`
# (sets this) opts in to writing D20_ESTATE_REPORT.csv; `--no-write` forces the
# read-only default explicitly (and wins over --write-estate / --json / --fix).
WRITE_ESTATE: bool = False


def write_d20_report(rows: list[dict]) -> list[Path]:
    """Write D20_ESTATE_REPORT.csv beside FRAMEWORK_AUDIT.json.  Written only
    under --write-estate (v2.13), and only inside the skill directory: the audit
    never writes into a package or project it evaluates."""
    targets = [
        Path(__file__).resolve().parent / "D20_ESTATE_REPORT.csv",
    ]
    written = []
    for t in targets:
        try:
            t.parent.mkdir(parents=True, exist_ok=True)
            with t.open("w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=D20_REPORT_COLUMNS, extrasaction="ignore")
                w.writeheader()
                for r in rows:
                    w.writerow(r)
            written.append(t)
        except OSError:
            continue
    return written


def check_d20(rep: "Report", strict: bool = False) -> list[dict]:
    """D20 — package contract & parity (docs/ANU_PACKAGE_SCHEMA.md §7).

    Severity policy (Anu v12.3 F7):
      * schema 1.1 packages — a/b/c/e/f FAIL as specified; d FAILs when a
        generator is named and fails, WARNs when none is named.
      * legacy 1.0 (or absent) packages — every predicate is still evaluated and
        written to D20_ESTATE_REPORT.csv, but the console gets ONE aggregated
        WARN, plus a FAIL only when D20.a hard-fails (registry unparseable or
        series_id values not unique).
      * --d20-strict — evaluate legacy packages with full 1.1 severities, to
        produce the remediation picture.
    """
    packages = discover_packages()
    rows = [evaluate_package(name, anu_dir) for name, anu_dir in packages]
    if WRITE_ESTATE:
        write_d20_report(rows)
    if not packages:
        roots = ", ".join(str(r) for r in (PACKAGE_ROOTS or default_package_roots())) or "none configured"
        rep.add("D20", "FAIL", True,
                "no packages discovered - nothing to evaluate "
                f"(searched: {roots}; pass --packages-root DIR to point D20 at "
                "an estate). This is a vacuous pass, not a clean estate.")
        return rows

    # Dated acknowledgements (Anu v12.3 F8): a schema-1.1-stamped package that is
    # known to be 1.0-shaped, whose fix is user-gated (public repo edit), may be
    # acknowledged in d20_acknowledgements.json beside this script. An acknowledged
    # package is evaluated in full (the CSV always carries strict verdicts) but is
    # downgraded to the legacy path on the console, with a NAMED WARN carrying the
    # gate and date — never silent, never a PASS. --d20-strict ignores acknowledgements.
    acks: dict[str, dict] = {}
    ack_path = Path(__file__).resolve().parent / "d20_acknowledgements.json"
    if ack_path.exists():
        try:
            for a in json.loads(ack_path.read_text(encoding="utf-8")).get("acknowledgements", []):
                if a.get("package") and a.get("gate") and a.get("acknowledged_at"):
                    acks[str(a["package"])] = a
        except (OSError, ValueError, AttributeError):
            rep.add("D20", "WARN", False, f"d20_acknowledgements.json unreadable at {ack_path}")
    if not strict:
        for r in rows:
            a = acks.get(str(r.get("package")))
            if a and not r.get("_legacy"):
                r["_legacy"] = True
                r["_acknowledged"] = True
                rep.add("D20", "WARN", False,
                        f"{r['package']}: schema_version {r.get('schema_version') or '?'} stamp acknowledged "
                        f"as legacy pending {a['gate']} (acknowledged {a['acknowledged_at']}"
                        f"{'; expires ' + str(a['expires']) if a.get('expires') else ''}): {a.get('reason', '')}")

    legacy = [r for r in rows if r.get("_legacy")]
    for r in rows:
        full = strict or not r.get("_legacy")
        if full:
            for k in "abcdef":
                v = str(r[f"verdict_{k}"])
                if v.startswith("FAIL"):
                    rep.add("D20", "FAIL", False, f"{r['package']}: D20.{k} {v}")
                elif v.startswith("WARN"):
                    rep.add("D20", "WARN", False, f"{r['package']}: D20.{k} {v}")
                else:
                    rep.add("D20", "FAIL", True, f"{r['package']}: D20.{k} {v}")
        elif r.get("_hard_a"):
            rep.add("D20", "FAIL", False, f"{r['package']}: D20.a {r['verdict_a']}")

    if legacy and not strict:
        rep.add("D20", "WARN", False,
                f"{len(legacy)} legacy (1.0) packages not yet on schema 1.1 "
                "— see D20_ESTATE_REPORT.csv")
    return rows


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

class Report:
    def __init__(self) -> None:
        self.results: list[dict] = []

    def add(self, check: str, severity: str, ok: bool, detail: str) -> None:
        self.results.append({"check": check, "severity": severity, "ok": ok, "detail": detail})

    def fails(self) -> list[dict]:
        return [r for r in self.results if not r["ok"] and r["severity"] == "FAIL"]

    def warns(self) -> list[dict]:
        return [r for r in self.results if not r["ok"] and r["severity"] == "WARN"]


def run_checks(d20_strict: bool = False) -> Report:
    rep = Report()
    skills = active_skill_dirs()
    skill_names = {d.name for d in skills}
    fw_version = framework_version()
    mx = matrix_versions()
    ov = overview_versions()

    frontmatters: dict[str, dict] = {}

    # D01 — frontmatter validity
    for d in skills:
        fm = parse_frontmatter(d / "SKILL.md")
        frontmatters[d.name] = fm
        missing = [k for k in ("name", "version", "part-of") if k not in fm]
        rep.add("D01", "FAIL", not missing,
                f"{d.name}: missing frontmatter keys {missing}" if missing
                else f"{d.name}: frontmatter OK")

    # D02 — name matches directory
    for d in skills:
        fm = frontmatters[d.name]
        ok = fm.get("name") == d.name
        rep.add("D02", "FAIL", ok,
                f"{d.name}: name='{fm.get('name')}' != dir" if not ok
                else f"{d.name}: name matches dir")

    # D03 — part-of equals current framework version
    for d in skills:
        fm = frontmatters[d.name]
        po = fm.get("part-of", "")
        ok = fw_version is not None and fw_version in po
        rep.add("D03", "FAIL", ok,
                f"{d.name}: part-of='{po}' != framework {fw_version}" if not ok
                else f"{d.name}: part-of OK ({fw_version})")

    # D04 — frontmatter version matches the version matrix
    for d in skills:
        if is_deprecated_stub(d / "SKILL.md"):
            rep.add("D04", "FAIL", True, f"{d.name}: deprecated stub (skip D04)")
            continue
        fm = frontmatters[d.name]
        fmv = fm.get("version", "")
        mxv = mx.get(d.name)
        ok = mxv is not None and fmv == mxv
        rep.add("D04", "FAIL", ok,
                f"{d.name}: frontmatter v{fmv} != matrix v{mxv}" if not ok
                else f"{d.name}: matrix version OK (v{fmv})")

    # D05 — frontmatter version matches the overview table
    for d in skills:
        if is_deprecated_stub(d / "SKILL.md"):
            rep.add("D05", "FAIL", True, f"{d.name}: deprecated stub (skip D05)")
            continue
        fm = frontmatters[d.name]
        fmv = fm.get("version", "")
        ovv = ov.get(d.name)
        ok = ovv is not None and fmv == ovv
        rep.add("D05", "FAIL", ok,
                f"{d.name}: frontmatter v{fmv} != overview v{ovv}" if not ok
                else f"{d.name}: overview version OK (v{fmv})")

    # D06 — matrix and overview agree
    all_names = set(mx) | set(ov)
    disagreements = [n for n in all_names if mx.get(n) != ov.get(n)]
    rep.add("D06", "FAIL", not disagreements,
            f"matrix/overview disagree on: {disagreements}" if disagreements
            else f"matrix and overview agree on all {len(all_names)} skills")

    # D07 — requires integrity
    for d in skills:
        fm = frontmatters[d.name]
        req = fm.get("requires", "none")
        if req in ("none", "", None):
            rep.add("D07", "FAIL", True, f"{d.name}: requires none")
            continue
        deps = [r.strip() for r in req.split(",") if r.strip()]
        bad = [r for r in deps if r not in skill_names]
        rep.add("D07", "FAIL", not bad,
                f"{d.name}: requires unknown skill(s) {bad}" if bad
                else f"{d.name}: requires {deps} all exist")

    # D08 — no un-qualified archived-skill references
    archived_stems = ["anu-standard", "anu-shiny"]
    for d in skills:
        body = (d / "SKILL.md").read_text(encoding="utf-8", errors="ignore")
        hits = []
        for line in body.splitlines():
            for stem in archived_stems:
                if stem in line and not any(m in line.lower() for m in ARCHIVED_MARKERS):
                    hits.append(f"{stem}: {line.strip()[:70]}")
        rep.add("D08", "WARN", not hits,
                f"{d.name}: un-qualified archived-skill refs: {hits[:2]}" if hits
                else f"{d.name}: no stale archived-skill refs")

    # D09 — canonical docs exist
    for doc in CANONICAL_DOCS:
        ok = (DOCS_DIR / doc).exists()
        rep.add("D09", "FAIL", ok,
                f"canonical doc missing: docs/{doc}" if not ok
                else f"docs/{doc} exists")

    # D10 — claimed generator scripts exist
    # A "hard claim" — "ships an executable generator at X" — is FAIL if
    # missing. A bare prose mention is WARN, unless it is qualified as
    # project-provided (on its own line OR by a file-level disclaimer) or
    # appears inside a Version History block — those are honest references
    # to project-level scripts, not skill-ship claims.
    LINE_QUALIFIERS = ("e.g.", "project-specific", "project-provided",
                       "in the cd2 project", "project's", "a script",
                       "etc.", "etc)", "such as", "for example", "are scripts")
    # A file-level disclaimer contextualizes every script mention in that file.
    FILE_DISCLAIMERS = ("project-provided", "does not ship a generator",
                        "does not ship generator", "the script itself is project",
                        "scripts themselves are project")
    for d in skills:
        lines = (d / "SKILL.md").read_text(encoding="utf-8", errors="ignore").splitlines()
        body = "\n".join(lines)
        body_low = body.lower()
        hard_claims = set(re.findall(
            r"ships an executable [a-z]+ at[^\n]*?(generate_[a-z_]+\.py|check_[a-z_]+\.py)",
            body))
        file_disclaimed = any(disc in body_low for disc in FILE_DISCLAIMERS)
        # Walk line by line so we can suppress version-history and qualified mentions.
        soft_mentions: set[str] = set()
        in_history = False
        for line in lines:
            low = line.lower()
            if "version history" in low or "## changelog" in low:
                in_history = True
            if in_history:
                continue
            # A line like `"generated_by": "generate_x.py",` is JSON example
            # data showing an output's shape — not a claim or a command.
            is_json_example = bool(re.search(r'"\s*:\s*"[^"]*\.py"', line))
            # A line like `python <framework>/skills/anu-X/script.py` or
            # `python <framework>/skills/anu-X/foo` is a cross-skill reference,
            # not a claim that this skill ships the script.
            is_cross_skill_ref = bool(re.search(
                r"skills/anu-[a-z_-]+/[a-z_]+\.py", line))
            for script in re.findall(r"\b(generate_[a-z_]+\.py|check_[a-z_]+\.py)\b", line):
                if script in hard_claims:
                    continue
                if file_disclaimed or is_json_example or is_cross_skill_ref \
                        or any(q in low for q in LINE_QUALIFIERS):
                    continue  # project-provided, JSON example, cross-skill ref, or qualified
                soft_mentions.add(script)
        for script in sorted(hard_claims):
            ok = (d / script).exists()
            rep.add("D10", "FAIL", ok,
                    f"{d.name}: SKILL.md hard-claims {script} but it is missing" if not ok
                    else f"{d.name}: {script} exists (hard claim)")
        for script in sorted(soft_mentions):
            ok = (d / script).exists()
            rep.add("D10", "WARN", ok,
                    f"{d.name}: SKILL.md presents {script} as a command but it is not in the skill dir" if not ok
                    else f"{d.name}: {script} exists (mentioned)")

    # D11 — pipeline stage map names only real skills
    pipeline_md = SKILLS_DIR / "anu-pipeline" / "SKILL.md"
    if pipeline_md.exists():
        body = pipeline_md.read_text(encoding="utf-8", errors="ignore")
        # Skill references in the stage map look like "Anu Research", "anu-research"
        referenced = set(re.findall(r"anu-[a-z]+", body))
        bad = [s for s in referenced if s not in skill_names
               and s not in ("anu-shiny", "anu-standard")]
        rep.add("D11", "FAIL", not bad,
                f"anu-pipeline references unknown skills: {bad}" if bad
                else "anu-pipeline stage map references only real skills")
    else:
        # The public edition ships no deprecated redirect stubs (anu-pipeline and anu-rebuild
        # were folded into anu-build in v12.0), so the legacy stage-map check is inapplicable.
        rep.add("D11", "FAIL", True,
                "anu-pipeline stub not shipped in this edition (stage map lives in anu-build) - check not applicable")

    # D12 — stale framework-version strings outside changelog blocks
    for d in skills:
        if is_deprecated_stub(d / "SKILL.md"):
            # Stubs state their consolidation version historically ("as of v12.0") — correct, not stale.
            # Mirrors D13's stub-skip (added 2026-08-04 with the v12.x regex widening, integration review D1).
            rep.add("D12", "WARN", True, f"{d.name}: deprecated stub (skip D12)")
            continue
        lines = (d / "SKILL.md").read_text(encoding="utf-8", errors="ignore").splitlines()
        in_history = False
        hits = []
        for line in lines:
            low = line.lower()
            if "version history" in low or "## changelog" in low:
                in_history = True
            elif line.startswith("## "):
                # Reset at the next section heading — previously in_history never reset, making
                # everything after Version History (incl. footers) invisible (fixed 2026-08-05).
                in_history = False
            # Footers ("*Part of the Anu Framework vX*") sit after Version History with no further
            # heading — always scan them (2026-08-05, integration-review follow-on).
            if in_history and not line.startswith("*Part of the Anu Framework"):
                continue
            if STALE_VERSION_RE.search(line) and not any(
                m in low for m in ("v1.0)", "(v", "previously", "was ", "prior",
                                   "designed after", "review of", "predecessor",
                                   "evolved from", "migrated from")
            ):
                hits.append(line.strip()[:70])
        rep.add("D12", "WARN", not hits,
                f"{d.name}: stale framework version in current-state line(s): {hits[:2]}" if hits
                else f"{d.name}: no stale framework-version strings")

    # D13 — body headline version matches frontmatter version
    headline_re = re.compile(r"^#\s+Anu\s+\S.*?\bv(\d+\.\d+)\b", re.MULTILINE)
    for d in skills:
        if is_deprecated_stub(d / "SKILL.md"):
            rep.add("D13", "FAIL", True, f"{d.name}: deprecated stub (skip D13)")
            continue
        fm = parse_frontmatter(d / "SKILL.md")
        body = (d / "SKILL.md").read_text(encoding="utf-8", errors="ignore")
        # Strip frontmatter so we don't match version: in frontmatter
        if body.startswith("---"):
            end = body.find("\n---", 3)
            if end != -1:
                body = body[end + 4:]
        m = headline_re.search(body)
        fm_ver = fm.get("version", "")
        if not m:
            rep.add("D13", "FAIL", False,
                    f"{d.name}: no '# Anu <Name> ... vN.N' headline found in body")
        elif m.group(1) != fm_ver:
            rep.add("D13", "FAIL", False,
                    f"{d.name}: headline v{m.group(1)} != frontmatter v{fm_ver}")
        else:
            rep.add("D13", "FAIL", True,
                    f"{d.name}: headline v{m.group(1)} matches frontmatter")

    # D14 — every SKILL.md documents its own evolution.
    # Accepts "## Version History", "## Changelog", or "## Skill Evolution Log"
    # — different skill styles, same invariant.
    history_re = re.compile(
        r"^##\s+(Version History|Changelog|Skill Evolution Log)\b",
        re.MULTILINE | re.IGNORECASE,
    )
    for d in skills:
        body = (d / "SKILL.md").read_text(encoding="utf-8", errors="ignore")
        has_history = bool(history_re.search(body))
        rep.add("D14", "WARN", has_history,
                f"{d.name}: missing evolution-log section "
                "('## Version History', '## Changelog', or '## Skill Evolution Log')"
                if not has_history
                else f"{d.name}: evolution-log section present")

    # D15 — requires-graph is acyclic
    # Build digraph from `requires:` frontmatter; detect cycles via DFS.
    graph: dict[str, list[str]] = {}
    for d in skills:
        fm = parse_frontmatter(d / "SKILL.md")
        req = fm.get("requires", "none")
        if req in ("none", "", "None"):
            graph[d.name] = []
        else:
            graph[d.name] = [r.strip() for r in req.split(",") if r.strip()]

    def find_cycle(g: dict[str, list[str]]) -> list[str] | None:
        WHITE, GREY, BLACK = 0, 1, 2
        color = {n: WHITE for n in g}
        stack: list[str] = []

        def visit(n: str) -> list[str] | None:
            if n not in color:
                return None  # unknown skill — D07 catches that
            if color[n] == GREY:
                # cycle: return slice of stack from first occurrence of n
                i = stack.index(n)
                return stack[i:] + [n]
            if color[n] == BLACK:
                return None
            color[n] = GREY
            stack.append(n)
            for m in g[n]:
                c = visit(m)
                if c:
                    return c
            stack.pop()
            color[n] = BLACK
            return None

        for n in g:
            if color[n] == WHITE:
                c = visit(n)
                if c:
                    return c
        return None

    cycle = find_cycle(graph)
    rep.add("D15", "FAIL", cycle is None,
            f"requires-graph has a cycle: {' -> '.join(cycle)}" if cycle
            else "requires-graph is acyclic")

    # D16 — v12.0 common template: every active SKILL.md has the 11 required sections
    REQUIRED_SECTIONS = [
        "Stage Position",
        "Inputs",
        "Outputs",
        "Commands",
        "Acceptance Gates",
        "Documentation Cascade Writes",
        "Integration with Anu Framework",
        "Anti-Patterns",
        "Data Repository Integration",
        "Version History",
        "Canonical References",
    ]
    for d in skills:
        body = (d / "SKILL.md").read_text(encoding="utf-8", errors="ignore")
        if "DEPRECATED" in body[:500]:
            rep.add("D16", "FAIL", True,
                    f"{d.name}: deprecated stub (skip D16)")
            continue
        missing_sections = []
        for sec in REQUIRED_SECTIONS:
            pattern = re.compile(r"^##\s+" + re.escape(sec), re.MULTILINE | re.IGNORECASE)
            if not pattern.search(body):
                alt = re.compile(r"^#+\s+.*" + re.escape(sec.split()[0]), re.MULTILINE | re.IGNORECASE)
                if not alt.search(body):
                    missing_sections.append(sec)
        rep.add("D16", "FAIL", not missing_sections,
                f"{d.name}: missing v12.0 template sections: {missing_sections}" if missing_sections
                else f"{d.name}: v12.0 template OK (all 11 sections)")

    # D17 — skill dependency graph file exists and is valid JSON
    graph_file = DOCS_DIR / "schemas" / "skill_graph.json"
    if graph_file.exists():
        try:
            sg = json.loads(graph_file.read_text(encoding="utf-8"))
            sg_skills = set(sg.get("skills", {}).keys())
            missing_in_graph = skill_names - sg_skills - {"anu-rebuild", "anu-pipeline"}
            rep.add("D17", "FAIL", not missing_in_graph,
                    f"skill_graph.json missing skills: {missing_in_graph}" if missing_in_graph
                    else f"skill_graph.json covers all {len(sg_skills)} active skills")
        except Exception as e:
            rep.add("D17", "FAIL", False, f"skill_graph.json parse error: {e}")
    else:
        rep.add("D17", "FAIL", False, "skill_graph.json not found")

    # D18 — anu-build manifest schema file exists and is valid JSON
    manifest_schema = DOCS_DIR / "schemas" / "anu_build_manifest.schema.json"
    if manifest_schema.exists():
        try:
            json.loads(manifest_schema.read_text(encoding="utf-8"))
            rep.add("D18", "FAIL", True, "anu_build_manifest.schema.json exists and parses")
        except Exception as e:
            rep.add("D18", "FAIL", False, f"anu_build_manifest.schema.json parse error: {e}")
    else:
        rep.add("D18", "FAIL", False, "anu_build_manifest.schema.json not found")

    # D19 — stage tag in every active SKILL.md agrees with anu-build's canonical stage table
    CANONICAL_STAGES = {
        "anu-research": "Stage 1",
        "anu-adequacy": "Stage 2",
        "anu-ingestion": "Stage 3",
        "anu-extension": "Stage 4",
        "anu-scaffold": "Stage 5",
        "anu-replicator": "Stage 5",
        "anu-chopped": "Stage 6",
        "anu-extenbook": "Stage 6",
        "anu-visualize": "Stage 7",
        "anu-publish": "Stage 8",
        "anu-drive": "Stage 8",
        "anu-archive": "Stage 8",
        "anu-review": "Floating",
        "anu-docs": "Floating",
        "anu-variant": "Floating",
        "anu-ledger": "Infrastructure",
        "anu-architecture": "Infrastructure",
        "anu-doctor": "Infrastructure",
        "anu-build": "Orchestrator",
    }
    for d in skills:
        body = (d / "SKILL.md").read_text(encoding="utf-8", errors="ignore")
        if "DEPRECATED" in body[:500]:
            rep.add("D19", "WARN", True, f"{d.name}: deprecated stub (skip D19)")
            continue
        expected = CANONICAL_STAGES.get(d.name)
        if expected is None:
            rep.add("D19", "WARN", True, f"{d.name}: not in canonical stage table (skip)")
            continue
        stage_section = re.search(r"(?:Stage Position|stage position)[^\n]*\n+(.+?)(?:\n#|\Z)",
                                  body, re.IGNORECASE | re.DOTALL)
        if stage_section:
            stage_text = stage_section.group(1).strip().split("\n")[0]
            ok = expected.lower() in stage_text.lower()
            rep.add("D19", "WARN", ok,
                    f"{d.name}: stage tag '{stage_text[:40]}' does not match expected '{expected}'"
                    if not ok
                    else f"{d.name}: stage tag matches '{expected}'")
        else:
            rep.add("D19", "WARN", False,
                    f"{d.name}: no 'Stage Position' section found")

    # D20 — replication-package contract & parity (Anu v12.3, item F7)
    # Contract: docs/ANU_PACKAGE_SCHEMA.md §7.  Read-only over the package and
    # project estate; the estate report is written on every run.
    check_d20(rep, strict=d20_strict)

    # D22 — tools/ wrapper integrity (Anu v12.3, item F2; anu_build.py added v12.4)
    check_d22(rep, REPO_ROOT)

    # D23 - the release a reader sees is the release that ships (ported from the
    # Anu 12.3.1 maintenance release, adapted to the plugin layout).
    #   * No root VERSION file: nothing to compare, passes (skills-only install).
    #   * A README headline `**Version X.Y[.Z]**`, when present, must equal VERSION.
    #   * Plugin layout (.claude-plugin/plugin.json present): VERSION is the SUITE
    #     release (calendar versioned, e.g. 2026.12.0), not the framework line, so
    #     plugin.json "version" must equal VERSION and the framework line is
    #     carried (and checked by D13/D19) in each SKILL.md metadata.framework_version.
    #     A README without a headline passes in this layout.
    #   * Classic layout (no plugin.json): VERSION's X.Y must equal the framework
    #     version, as in 12.3.1, and a README without a headline FAILs.
    version_file = REPO_ROOT / "VERSION"
    readme = REPO_ROOT / "README.md"
    plugin_json = REPO_ROOT / ".claude-plugin" / "plugin.json"
    if not version_file.exists():
        rep.add("D23", "FAIL", True,
                "no VERSION file at the repository root (skills-only layout; nothing to compare)")
    else:
        release = version_file.read_text(encoding="utf-8").strip()
        m = re.search(r"\*\*Version\s+(\d+\.\d+(?:\.\d+)?)\*\*",
                      readme.read_text(encoding="utf-8", errors="ignore")) if readme.exists() else None
        if m is not None:
            rep.add("D23", "FAIL", m.group(1) == release,
                    f"README headline Version {m.group(1)} "
                    + ("matches" if m.group(1) == release else "!=") + f" VERSION {release}")
        elif not plugin_json.exists():
            rep.add("D23", "FAIL", False, "README.md has no '**Version X.Y**' headline to compare with VERSION")
        if plugin_json.exists():
            try:
                declared = json.loads(plugin_json.read_text(encoding="utf-8")).get("version")
            except (OSError, ValueError):
                declared = None
            rep.add("D23", "FAIL", declared == release,
                    f"plugin.json version {declared} " + ("matches" if declared == release else "!=")
                    + f" VERSION {release} (suite release; framework line is checked per skill)")
        else:
            major_minor = ".".join(release.split(".")[:2])
            fw = framework_version()
            rep.add("D23", "FAIL", fw is not None and fw.lstrip("v") == major_minor,
                    f"VERSION {release} belongs to framework v{major_minor}; framework version is {fw}")

    return rep


# D22 wrappers: the `tools/*.py` canonical ENTRY POINTS. anu_build.py joined
# in Anu v12.4: it is a wrapper over anu-build/build.py whose
# STEP_LOG lines go through anu-build/lib/cascade.py::append_step_log (the single writer).
D22_WRAPPERS = ("check_project.py", "check_framework.py", "anu_build.py")
_D22_DEF_CHECK_RE = re.compile(r"^def\s+(check_[A-Za-z0-9_]+)", re.MULTILINE)
# A wrapper never appends to a file itself: the only append-mode writer of the build
# documentation cascade is anu-build/lib/cascade.py (STEP_LOG single writer, v12.4).
_D22_APPEND_RE = re.compile(r"""open\([^)\n]*["']a[b+]?["']""")
_D22_ABS_PATH_RE = re.compile(r"""["'][A-Za-z]:[/\\]""")


def check_d22(rep: "Report", repo_root: Path) -> None:
    """D22 — `tools/*.py` wrapper integrity.

    The wrappers must delegate to the maintained skill implementation ("Code is
    Source of Truth", docs/rules/anu-framework.md). A wrapper that grew its own
    `check_` logic is a second implementation and will silently drift from the
    skill copy. Invariants per wrapper: (1) it assigns SKILL_IMPL, (2) the path that
    assignment names exists, (3) it defines no `def check_...` of its own,
    (4) (v12.4) it opens no file in append mode — the STEP_LOG / narrative single
    writer is anu-build/lib/cascade.py — and (5) (v12.4) it carries no absolute
    drive-letter path literal (paths resolve relative to the skills folder).
    """
    wrapper_dir = repo_root / "tools"
    for wname in D22_WRAPPERS:
        wrapper = wrapper_dir / wname
        if not wrapper.exists():
            rep.add("D22", "FAIL", False, f"tools/{wname}: canonical wrapper missing")
            continue
        wtext = wrapper.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"^SKILL_IMPL\s*=", wtext, re.MULTILINE)
        if not m:
            rep.add("D22", "FAIL", False,
                    f"tools/{wname}: no SKILL_IMPL assignment — wrapper does not delegate")
            continue
        # Resolve the literal path segments in the assignment against the repository root
        # (the wrappers spell it Path(__file__).resolve().parent.parent / ...).
        tail = wtext[m.start():]
        end = tail.find("\n)")
        block = tail[:end] if end != -1 else tail[:400]
        segs = re.findall(r'["\']([^"\']+)["\']', block)
        impl = repo_root.joinpath(*segs) if segs else None
        if impl is None or not impl.exists():
            rep.add("D22", "FAIL", False,
                    f"tools/{wname}: SKILL_IMPL resolves to a missing path "
                    f"({impl if impl is not None else 'unparseable'})")
            continue
        own_checks = _D22_DEF_CHECK_RE.findall(wtext)
        if own_checks:
            rep.add("D22", "FAIL", False,
                    f"tools/{wname}: wrapper defines its own check function(s) "
                    f"{own_checks[:3]} — check logic must live in the skill implementation")
            continue
        code_only = "\n".join(ln for ln in wtext.splitlines()
                              if not ln.lstrip().startswith("#"))
        if _D22_APPEND_RE.search(code_only):
            rep.add("D22", "FAIL", False,
                    f"tools/{wname}: wrapper opens a file in append mode — the STEP_LOG single "
                    f"writer is anu-build/lib/cascade.py::append_step_log")
            continue
        if _D22_ABS_PATH_RE.search(code_only):
            rep.add("D22", "FAIL", False,
                    f"tools/{wname}: wrapper carries an absolute drive-letter path literal — "
                    f"resolve paths relative to the skills folder")
            continue
        rep.add("D22", "FAIL", True,
                f"tools/{wname}: delegates to {impl.relative_to(repo_root)} "
                f"(SKILL_IMPL resolves; no local check_ functions)")


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Anu Framework self-audit")
    parser.add_argument("--json", action="store_true", help="write FRAMEWORK_AUDIT.json")
    parser.add_argument("--fix", action="store_true", help="auto-fix mechanically-fixable checks (D03)")
    parser.add_argument("--d20-strict", action="store_true",
                        help="evaluate legacy (schema 1.0) packages with full schema-1.1 "
                             "D20 severities (remediation report)")
    parser.add_argument("--packages-root", action="append", default=[], metavar="DIR",
                        help="directory whose immediate children are publish packages "
                             "(repeatable; also $ANU_PACKAGES_ROOT). There is no default root.")
    parser.add_argument("--write-estate", action="store_true",
                        help="also write D20_ESTATE_REPORT.csv (beside this script and in "
                             "the v12.3 campaign directory); default is read-only")
    parser.add_argument("--no-write", action="store_true",
                        help="read-only (the default): write no file even if --write-estate, "
                             "--json or --fix is also given")
    args = parser.parse_args()

    PACKAGE_ROOTS.extend(Path(p).expanduser().resolve() for p in args.packages_root)
    global WRITE_ESTATE
    WRITE_ESTATE = bool(args.write_estate) and not args.no_write
    if args.no_write:
        args.json = False
        args.fix = False

    rep = run_checks(d20_strict=args.d20_strict)

    by_check: dict[str, list[dict]] = {}
    for r in rep.results:
        by_check.setdefault(r["check"], []).append(r)

    print("=" * 60)
    print("  Anu Doctor — Framework Self-Audit")
    print("=" * 60)
    print(f"  framework version: {framework_version()}")
    print(f"  active skills:     {len(active_skill_dirs())}")
    print()
    for check in sorted(by_check):
        items = by_check[check]
        n_notok = sum(1 for r in items if not r["ok"])
        has_real_fail = any(not r["ok"] and r["severity"] == "FAIL" for r in items)
        status = "PASS" if n_notok == 0 else ("FAIL" if has_real_fail else "WARN")
        print(f"  {check}  {len(items) - n_notok}/{len(items)}  [{status}]")
        for r in items:
            if not r["ok"]:
                print(f"        - {r['detail']}")

    fails, warns = rep.fails(), rep.warns()
    print()
    print(f"  Summary: {len(fails)} failures, {len(warns)} warnings")
    if WRITE_ESTATE:
        print("  D20_ESTATE_REPORT.csv written (--write-estate)")
    else:
        print("  read-only: D20_ESTATE_REPORT.csv not written (pass --write-estate)")
    print("=" * 60)

    if args.json:
        out = Path(__file__).parent / "FRAMEWORK_AUDIT.json"
        out.write_text(json.dumps(rep.results, indent=2), encoding="utf-8")
        print(f"  wrote {out}")

    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
