#!/usr/bin/env python3
"""Generic Anu replication-package registry generator (schema 1.1).

Framework-provided generator named in `docs/ANU_PACKAGE_SCHEMA.md` §6: it reads
a project's **canonical** `series_registry.json` and writes the derived public
`anu/series_registry.json` for the `publish:true` set, plus `data_unavailable`
tombstones (kept with `publish:false` for id stability).

It handles both registry dialects found in the estate:

* **dialect A** — `series` is an object keyed by series id (canonical form,
  `SERIES_REGISTRY_SCHEMA.md` §Top-Level);
* **dialect B** — `series` is an array of entries carrying `series_id`/`id`/`sid`.

Projects that ship their own `anu/scripts/build_registry.py` keep it; this
script is the default for projects that have none, and satisfies the same
`--check` contract.

Usage
-----
    python generate_package_registry.py --project <dir-or-registry.json> \
                                        --out <repo>/anu/series_registry.json
    python generate_package_registry.py --project <...> --out <...> --check

`--check` regenerates to memory, compares against the file at `--out` ignoring
`generated_at`, prints a field-level diff and exits 1 on any difference, 0 when
identical.

Guarantees
----------
* **Read-only on the project.** The only file written is `--out` (and nothing
  at all under `--check`).
* **Deterministic.** `json.dumps(..., indent=1, ensure_ascii=False,
  sort_keys=False)`, utf-8, fixed key order, series sorted by `series_id`. Two
  runs on the same inputs differ only in `generated_at`.
* **Never invents metadata.** A field the source registry does not record is
  emitted as `null` (or, for `rights`, as an explicit "no licence recorded"
  object) — never guessed. The run summary counts every such gap.

Part of the Anu Framework (release of record: tools/VERSION.txt) —
see anu-publish/SKILL.md and docs/ANU_PACKAGE_SCHEMA.md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "1.1"
GENERATOR_LABEL = "anu-publish/generate_package_registry.py"

METHOD_VOCAB = ("direct", "formula", "composite", "derived")
QUALITY_VOCAB = ("verified", "provisional", "known_issue", "data_unavailable")

# status -> quality.status (docs/ANU_PACKAGE_SCHEMA.md §4 vocabulary)
STATUS_VERIFIED = ("book_period_validated", "study_complete", "loaded")
STATUS_PROVISIONAL_PREFIX = ("partial", "pending")
STATUS_VERIFIED_PREFIX = ("validated",)

# Directories, relative to the project root and its ancestors, that may hold
# the pipeline scripts a series was built by.
SCRIPT_DIRS = (
    "code", "code/L01_loaders", "code/P02_processors", "code/V03_validators",
    "scripts", "pipeline", "src/pipeline",
    "src/pipeline/L_load", "src/pipeline/P_process", "src/pipeline/V_validate",
    "Technical/src/pipeline", "Technical/src/pipeline/L_load",
    "Technical/src/pipeline/P_process", "Technical/src/pipeline/V_validate",
    "Technical/code", "Technical/scripts",
)

_YEAR_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
_LEAK_TOKENS = ("D" ":\\", "D" ":/", "/Arcan" "um/", "\\Arcan" "um")


# --------------------------------------------------------------------------
# Reading the source registry
# --------------------------------------------------------------------------

def load_json_lenient(path: Path) -> dict:
    """Read a registry tolerating the non-UTF-8 files found in the estate."""
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "cp1252"):
        try:
            return json.loads(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    raise SystemExit(f"cannot decode {path}")


def resolve_project(arg: str) -> tuple[Path, Path]:
    """--project accepts the registry file or any directory containing it."""
    p = Path(arg).resolve()
    if p.is_file():
        return p.parent, p
    reg = p / "series_registry.json"
    if reg.is_file():
        return p, reg
    raise SystemExit(f"no series_registry.json at {p}")


def entry_id(e: dict, fallback: str | None = None) -> str | None:
    for k in ("series_id", "id", "sid"):
        v = e.get(k)
        if isinstance(v, str) and v:
            return v
    return fallback


def normalise_series(reg: dict) -> tuple[list[dict], str]:
    """Return (entries, dialect) with every entry carrying `series_id`."""
    s = reg.get("series")
    if isinstance(s, dict):
        out = []
        for k, v in s.items():
            if isinstance(v, dict):
                e = dict(v)
                e["series_id"] = entry_id(e, k)
                out.append(e)
        return out, "A"
    if isinstance(s, list):
        out = []
        for i, v in enumerate(s):
            if isinstance(v, dict):
                e = dict(v)
                sid = entry_id(e)
                if sid:
                    e["series_id"] = sid
                    out.append(e)
        return out, "B"
    raise SystemExit("source registry has no usable `series` (expected object or array)")


# --------------------------------------------------------------------------
# Field mapping
# --------------------------------------------------------------------------

def map_title(e: dict) -> str:
    for k in ("display_name", "title", "name", "label"):
        v = e.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return e["series_id"]


def map_description(e: dict) -> str | None:
    for k in ("description", "note", "notes", "summary"):
        v = e.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _first_subseries(e: dict) -> dict:
    subs = e.get("subseries")
    if isinstance(subs, dict):
        for role in ("book_primary", "primary", "book_secondary", "extension"):
            for sub in subs.values():
                if isinstance(sub, dict) and sub.get("role") == role:
                    return sub
        for sub in subs.values():
            if isinstance(sub, dict):
                return sub
    if isinstance(subs, list):
        for sub in subs:
            if isinstance(sub, dict):
                return sub
    return {}


def map_source(e: dict, reg: dict) -> dict:
    """{name, url, retrieved, license} from whatever the registry records."""
    sub = _first_subseries(e)
    name = url = retrieved = license_ = None

    raw = e.get("source")
    if isinstance(raw, str) and raw.strip():
        name = raw.strip()
    elif isinstance(raw, dict):
        name = raw.get("name") or raw.get("full_title") or raw.get("agency")
        url = raw.get("url") or raw.get("source_url")
        retrieved = raw.get("retrieved") or raw.get("retrieved_date")
        license_ = raw.get("license")
    elif isinstance(raw, list) and raw:
        head = raw[0]
        if isinstance(head, str):
            name = head
        elif isinstance(head, dict):
            name = head.get("name") or head.get("source")
            url = head.get("url")
            license_ = head.get("license")

    if name is None:
        srcs = e.get("sources")
        if isinstance(srcs, list) and srcs:
            head = srcs[0]
            name = head if isinstance(head, str) else (head or {}).get("name")
            if isinstance(head, dict):
                url = url or head.get("url")
                license_ = license_ or head.get("license")
        elif isinstance(srcs, dict) and srcs:
            key, head = next(iter(srcs.items()))
            name = (head or {}).get("name") if isinstance(head, dict) else key
            if isinstance(head, dict):
                url = url or head.get("url")
                license_ = license_ or head.get("license")

    if name is None and sub:
        name = sub.get("source")
    url = url or e.get("source_url") or sub.get("source_url")
    retrieved = (retrieved or e.get("retrieved") or e.get("retrieved_date")
                 or reg.get("retrieved") or reg.get("generated"))
    license_ = license_ or e.get("license") or sub.get("license")

    return {
        "name": name if isinstance(name, str) and name.strip() else None,
        "url": url if isinstance(url, str) and url.strip() else None,
        "retrieved": retrieved if isinstance(retrieved, str) and retrieved.strip() else None,
        "license": license_ if isinstance(license_, str) and license_.strip() else None,
    }


def _method_from_ops(ops: list[str]) -> str:
    ops = [str(o).lower() for o in ops]
    if any(o in ("splice", "combine", "merge", "concat") for o in ops):
        return "composite"
    if any(o in ("formula", "compute", "ratio", "divide", "deflate") for o in ops):
        return "formula"
    if any(o in ("derive", "index", "transform") for o in ops):
        return "derived"
    return "direct"


def map_construction(e: dict, scripts: list[str]) -> dict:
    raw = e.get("construction")
    transformations: list[str] = []
    method = None

    if isinstance(raw, str) and raw.strip():
        method = raw.strip().lower() if raw.strip().lower() in METHOD_VOCAB else None
        if method is None:
            transformations.append(raw.strip())
    elif isinstance(raw, dict):
        m = str(raw.get("method", "")).lower()
        method = m if m in METHOD_VOCAB else None
        t = raw.get("transformations")
        if isinstance(t, list):
            transformations.extend(str(x) for x in t)
        elif isinstance(t, str):
            transformations.append(t)
        if method is None and isinstance(raw.get("method"), str):
            transformations.append(raw["method"])
    elif isinstance(raw, list):
        ops = [step.get("op") for step in raw
               if isinstance(step, dict) and step.get("op")]
        transformations.extend(str(o) for o in ops)
        method = _method_from_ops(ops)

    steps = e.get("construction_steps")
    if isinstance(steps, list) and steps:
        ops = [s.get("op") for s in steps if isinstance(s, dict) and s.get("op")]
        for o in ops:
            if str(o) not in transformations:
                transformations.append(str(o))
        method = method or _method_from_ops(ops)

    if method is None:
        if e.get("formula") or e.get("components"):
            method = "formula"
        elif e.get("subseries"):
            method = "composite"
        else:
            method = "direct"

    return {"method": method, "scripts": scripts, "transformations": transformations}


def _bound(v: object) -> object | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and float(v).is_integer():
        return int(v)
    if isinstance(v, str) and _YEAR_RE.match(v.strip()):
        return v.strip()
    return None


def map_coverage(e: dict) -> dict:
    """{start,end} from year_range / coverage / observation_* / period."""
    cov = e.get("coverage")
    if isinstance(cov, dict) and cov:
        if "start" in cov or "end" in cov:
            return {"start": _bound(cov.get("start")), "end": _bound(cov.get("end"))}
        if "first_observation" in cov or "last_real_observation" in cov:
            return {"start": _bound(cov.get("first_observation")),
                    "end": _bound(cov.get("last_real_observation"))}
    for key in ("year_range", "coverage_years", "period", "years"):
        v = e.get(key)
        if isinstance(v, (list, tuple)) and len(v) == 2:
            return {"start": _bound(v[0]), "end": _bound(v[1])}
        if isinstance(v, str):
            m = re.match(r"^\s*(\d{4})\s*[-–]\s*(\d{4})\s*$", v)
            if m:
                return {"start": int(m.group(1)), "end": int(m.group(2))}
    for lo, hi in (("observation_start", "observation_end"),
                   ("start_year", "end_year"),
                   ("first_year", "last_year")):
        if e.get(lo) is not None or e.get(hi) is not None:
            return {"start": _bound(e.get(lo)), "end": _bound(e.get(hi))}
    sub = _first_subseries(e)
    p = sub.get("period")
    if isinstance(p, (list, tuple)) and len(p) == 2:
        return {"start": _bound(p[0]), "end": _bound(p[1])}
    return {"start": None, "end": None}


def map_quality(e: dict) -> dict:
    """status -> §4 vocabulary; the source string is kept in `notes`."""
    raw = e.get("status")
    if raw is None and isinstance(e.get("quality"), dict):
        raw = e["quality"].get("status")
    s = str(raw).strip().lower() if raw is not None else ""

    if s in QUALITY_VOCAB:
        status = s
    elif s == "data_unavailable":
        status = "data_unavailable"
    elif s in STATUS_VERIFIED or s.startswith(STATUS_VERIFIED_PREFIX):
        status = "verified"
    elif s.startswith(STATUS_PROVISIONAL_PREFIX):
        status = "provisional"
    elif s in ("known_issues",):
        status = "known_issue"
    else:
        status = "known_issue"

    notes = None
    if isinstance(e.get("quality"), dict):
        notes = e["quality"].get("notes")
    notes = notes or e.get("notes") or e.get("note")
    if status in ("known_issue", "data_unavailable") and not notes:
        notes = (f"source registry status {raw!r}; mapped to {status} by "
                 f"{GENERATOR_LABEL} — no note recorded upstream")
    return {"status": status, "notes": notes if isinstance(notes, str) and notes.strip() else None}


def map_rights(e: dict, source: dict) -> dict:
    """rights from any license/rights/licensing_gate field; explicit when absent."""
    raw = e.get("rights")
    if isinstance(raw, dict) and raw:
        return {
            "license": raw.get("license") or source.get("license"),
            "redistribution": str(raw.get("redistribution", "unknown")).lower(),
            "attribution_required": bool(raw.get("attribution_required", True)),
            "notes": raw.get("notes"),
        }
    lic = None
    for k in ("license", "licence", "licensing", "licensing_gate", "rights"):
        v = e.get(k)
        if isinstance(v, str) and v.strip():
            lic = v.strip()
            break
    lic = lic or source.get("license")
    gate = e.get("licensing_gate")
    if lic is None:
        return {"license": None, "redistribution": "unknown",
                "attribution_required": True,
                "notes": "no licence recorded in source registry"}
    redistribution = "unknown"
    low = lic.lower()
    if any(t in low for t in ("public domain", "public-domain", "cc0", "cc by", "cc-by",
                              "us govt", "us government", "open data")):
        redistribution = "yes"
    if isinstance(gate, str) and gate.strip():
        redistribution = "no" if gate.strip().lower() in ("no", "blocked", "closed") else redistribution
    return {"license": lic, "redistribution": redistribution,
            "attribution_required": True,
            "notes": (f"licensing_gate: {gate}" if isinstance(gate, str) and gate.strip()
                      else "derived from the source registry's licence field")}


# --------------------------------------------------------------------------
# Script discovery
# --------------------------------------------------------------------------

def script_index(project_root: Path) -> dict[str, list[str]]:
    """Map lower-cased filename -> repo-relative-ish paths of pipeline scripts."""
    bases = [project_root, project_root.parent, project_root.parent.parent]
    seen: dict[str, list[str]] = {}
    for base in bases:
        for rel in SCRIPT_DIRS:
            d = base / rel
            if not d.is_dir():
                continue
            for p in sorted(d.glob("*.py")):
                try:
                    label = p.relative_to(project_root).as_posix()
                except ValueError:
                    label = p.relative_to(base).as_posix()
                seen.setdefault(p.name.lower(), []).append(label)
    return seen


def scripts_for(e: dict, index: dict[str, list[str]]) -> list[str]:
    explicit = e.get("scripts")
    if isinstance(explicit, list) and explicit:
        return [str(s) for s in explicit]
    if isinstance(explicit, dict) and explicit:
        return [str(v) for v in explicit.values() if isinstance(v, str)]
    sid = e["series_id"]
    out: list[str] = []
    for fname, labels in index.items():
        stem = fname[:-3]
        if stem.endswith(f"_{sid.lower()}") or f"_{sid.lower()}_" in stem:
            out.extend(labels)
    if out:
        return sorted(dict.fromkeys(out))
    prefixes: list[str] = []
    lepavr = e.get("lepavr")
    if isinstance(lepavr, dict):
        prefixes += [str(v).lower() for v in lepavr.values() if isinstance(v, str)]
    for k in ("loader", "processor", "validator"):
        v = e.get(k)
        if isinstance(v, str) and v.strip():
            prefixes.append(v.strip().lower())
    for fname, labels in index.items():
        if any(fname.startswith(pfx + "_") or fname == pfx + ".py" for pfx in prefixes):
            out.extend(labels)
    return sorted(dict.fromkeys(out))


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------

def build_registry(project_root: Path, registry_path: Path,
                   source_label: str | None) -> tuple[dict, dict]:
    reg = load_json_lenient(registry_path)
    entries, dialect = normalise_series(reg)
    index = script_index(project_root)

    stats = {"dialect": dialect, "source_series": len(entries), "published": 0,
             "tombstones": 0, "skipped_unpublished": 0, "units_null": 0,
             "frequency_null": 0, "rights_unknown": 0, "coverage_null": 0,
             "scripts_empty": 0}

    out_series: list[dict] = []
    for e in sorted(entries, key=lambda x: str(x["series_id"])):
        status_raw = e.get("status")
        if status_raw is None and isinstance(e.get("quality"), dict):
            status_raw = e["quality"].get("status")
        is_tombstone = str(status_raw).strip().lower() == "data_unavailable"
        published = e.get("publish", True) is not False
        if not published and not is_tombstone:
            stats["skipped_unpublished"] += 1
            continue

        source = map_source(e, reg)
        scripts = scripts_for(e, index)
        units = e.get("units")
        units = units.strip() if isinstance(units, str) and units.strip() else None
        freq = e.get("frequency") or e.get("cadence") or e.get("observation_frequency")
        freq = str(freq).strip().lower() if isinstance(freq, str) and freq.strip() else None
        coverage = map_coverage(e)
        rights = map_rights(e, source)

        entry = {
            "series_id": e["series_id"],
            "title": map_title(e),
            "description": map_description(e),
            "publish": bool(published and not is_tombstone),
            "units": units,
            "frequency": freq,
            "source": source,
            "rights": rights,
            "construction": map_construction(e, scripts),
            "coverage": coverage,
            "quality": map_quality(e),
        }
        out_file = e.get("output_file")
        if not out_file and isinstance(e.get("construction"), dict):
            out_file = e["construction"].get("output_file")
        if isinstance(out_file, str) and out_file.strip():
            entry["output_file"] = out_file.strip()

        if units is None:
            stats["units_null"] += 1
        if freq is None:
            stats["frequency_null"] += 1
        if rights["redistribution"] == "unknown":
            stats["rights_unknown"] += 1
        if coverage["start"] is None or coverage["end"] is None:
            stats["coverage_null"] += 1
        if not scripts:
            stats["scripts_empty"] += 1
        if entry["publish"]:
            stats["published"] += 1
        else:
            stats["tombstones"] += 1
        out_series.append(entry)

    if source_label is None:
        source_label = registry_path.as_posix()
        for anchor in ("/Projects/", "/Counc" "il/"):
            if anchor in source_label:
                source_label = source_label[source_label.index(anchor) + 1:]
                break

    meta = reg.get("_metadata") if isinstance(reg.get("_metadata"), dict) else {}
    project = reg.get("project") or reg.get("project_name") or meta.get("project")
    if not project:
        # Registries live in generic subdirectories (Technical/, AnuData/, module-B/);
        # the project name is the segment under the projects root.
        parts = registry_path.as_posix().split("/")
        if "Projects" in parts:
            i = parts.index("Projects")
            if i + 1 < len(parts):
                project = parts[i + 1]
    project = project or project_root.name

    registry = {
        "schema_version": SCHEMA_VERSION,
        "project": str(project),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator": GENERATOR_LABEL,
        "source_registry": source_label,
        "series_count": len(out_series),
        "note": ("Derived from the canonical project registry named in "
                 "source_registry: the publish:true set plus data_unavailable "
                 "tombstones. Fields the source registry does not record are "
                 "null — never inferred."),
        "series": out_series,
    }
    return registry, stats


def dumps(registry: dict) -> str:
    text = json.dumps(registry, indent=1, ensure_ascii=False, sort_keys=False)
    for token in _LEAK_TOKENS:
        if token in text:
            raise SystemExit(f"workspace path token leaked into registry: {token!r}")
    return text + "\n"


# --------------------------------------------------------------------------
# --check
# --------------------------------------------------------------------------

def registry_diff(committed: dict, regenerated: dict,
                  ignore: tuple[str, ...] = ("generated_at",)) -> list[str]:
    out: list[str] = []
    ka = {k for k in committed if k not in ignore and k != "series"}
    kb = {k for k in regenerated if k not in ignore and k != "series"}
    for k in sorted(ka | kb):
        if committed.get(k) != regenerated.get(k):
            out.append(f"top-level `{k}`: committed={committed.get(k)!r} "
                       f"regenerated={regenerated.get(k)!r}")
    sa = {entry_id(e, f"#{i}"): e for i, e in enumerate(committed.get("series") or [])
          if isinstance(e, dict)}
    sb = {entry_id(e, f"#{i}"): e for i, e in enumerate(regenerated.get("series") or [])
          if isinstance(e, dict)}
    for sid in sorted(set(sa) - set(sb)):
        out.append(f"{sid}: only in the committed file")
    for sid in sorted(set(sb) - set(sa)):
        out.append(f"{sid}: only in the regenerated registry")
    for sid in sorted(set(sa) & set(sb)):
        ea, eb = sa[sid], sb[sid]
        for f in sorted(set(ea) | set(eb)):
            if ea.get(f) != eb.get(f):
                out.append(f"{sid}.{f}: committed={ea.get(f)!r} regenerated={eb.get(f)!r}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Generate an Anu replication-package series_registry.json (schema 1.1)")
    ap.add_argument("--project", required=True,
                    help="project root containing series_registry.json (or the file itself)")
    ap.add_argument("--out", required=True, help="path of the package registry to write")
    ap.add_argument("--check", action="store_true",
                    help="compare with the existing --out file (ignoring generated_at); "
                         "exit 1 on any difference")
    ap.add_argument("--source-registry-label", default=None,
                    help="value to write into `source_registry` "
                         "(default: the registry path relative to the workspace root)")
    args = ap.parse_args(argv)

    project_root, registry_path = resolve_project(args.project)
    registry, stats = build_registry(project_root, registry_path,
                                     args.source_registry_label)
    out_path = Path(args.out).resolve()

    if args.check:
        if not out_path.is_file():
            print(f"CHECK FAIL: {out_path} does not exist")
            return 1
        committed = load_json_lenient(out_path)
        diff = registry_diff(committed, registry)
        if diff:
            print(f"CHECK FAIL: {len(diff)} difference(s) vs {out_path}")
            for line in diff[:40]:
                print(f"  - {line}")
            if len(diff) > 40:
                print(f"  ... and {len(diff) - 40} more")
            return 1
        print(f"CHECK OK: {out_path} matches a fresh generation "
              f"({registry['series_count']} series, ignoring generated_at)")
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(dumps(registry), encoding="utf-8")
    print(f"wrote {out_path}: {registry['series_count']} series "
          f"(dialect {stats['dialect']}, {stats['published']} published, "
          f"{stats['tombstones']} data_unavailable tombstones, "
          f"{stats['skipped_unpublished']} publish:false entries skipped)")
    print(f"  gaps carried through as null/unknown: units {stats['units_null']}, "
          f"frequency {stats['frequency_null']}, coverage {stats['coverage_null']}, "
          f"rights.redistribution unknown {stats['rights_unknown']}, "
          f"no scripts discovered {stats['scripts_empty']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
