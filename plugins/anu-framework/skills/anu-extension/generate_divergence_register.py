#!/usr/bin/env python3
"""
Anu Extension — DIVERGENCE_REGISTER.json generator / seeder (anu-extension v4.2).

Purpose
-------
`DIVERGENCE_REGISTER.json` is a REQUIRED Output (#5) and the machine-readable input
to anu-review D13. It is required **once any series in the project is extended**,
regardless of whether any divergence exceeds the >5% significance threshold. An
**empty register is a valid state** — when no significant divergence exists the file
must still exist as `{"schema_version": "1.0", "project": "<name>", "divergences": []}`.

This script:
  1. Reads `series_registry.json` and detects the extended series using the v4.2
     FIELD-based binary-invariant signals (never subseries name suffixes):
       (a) `extension` non-null, (b) `year_range_extension` populated,
       (c) any subseries `role` starting `extension_`.
     (`xs_class: external_study` blocks with `extension.performed_by == "source_study"`
      document the source study's OWN extension and are NOT this-project extensions.)
  2. Seeds candidate divergence entries from machine-readable registry signals
     (`proxy: true`, `extension.known_divergences`, EPR "Known Divergences" tables)
     with `resolution_status: "PENDING_AGENT_COMPLETION"` where a human/agent must
     quantify impact and finalize the ADR. Since v12.4 every seeded entry also carries
     `id` (= its `adr_id`) and `status: "pending"` — the vocabulary anu-doctor P56 checks
     (open, active, registered, accepted, resolved, closed, superseded, retired, pending,
     rejected, withdrawn, wontfix); the agent sets `status` when it resolves the entry.
  3. Emits the register. With `--dry-run` it prints (or writes to `--out`) the
     skeleton it WOULD create WITHOUT touching the project tree — used to preview
     a register for a read-only project.

Usage
-----
    python generate_divergence_register.py <project_path> [--out PATH] [--dry-run]
                                            [--project-name NAME] [--force]

Examples
--------
    # Write Technical/docs/DIVERGENCE_REGISTER.json (only if absent unless --force)
    python generate_divergence_register.py <workspace>/<Project>/Technical/<module>

    # Preview the skeleton for a read-only project; write nothing into the project
    python generate_divergence_register.py <workspace>/<Project>/Technical/<module> --dry-run \
        --out <temp>/EXAMPLE_DIVERGENCE_REGISTER.skeleton.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
GENERATOR = "anu-extension/generate_divergence_register.py v4.2"

# Divergence categories (mirror SKILL.md § Divergence Tracking)
CATEGORIES = {
    "source_methodology_change",
    "coverage_change",
    "classification_change",
    "base_year_change",
    "discontinuity",
    "definition_change",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_registry(project: Path) -> Path | None:
    """Locate the canonical series_registry.json for a project."""
    candidates = [
        project / "Technical" / "series_registry.json",
        project / "series_registry.json",
        project / "Technical" / "ANU_REPLICATOR" / "config" / "series_registry.json",
    ]
    for c in candidates:
        if c.exists():
            return c
    hits = list(project.glob("**/series_registry.json"))
    # prefer a canonical Technical/ path, avoid deny-listed Inputs/ predecessors
    hits = [h for h in hits if "Inputs" not in h.parts]
    return hits[0] if hits else None


def is_extended(entry: dict) -> bool:
    """v4.2 field-based extension detection — NEVER keys on ID name suffixes."""
    ext = entry.get("extension")
    if ext not in (None, {}):
        # external-study provenance blocks describing the SOURCE study's own
        # extension are not a this-project extension.
        if entry.get("xs_class") == "external_study" and isinstance(ext, dict) \
                and ext.get("performed_by") == "source_study":
            return False
        return True
    if entry.get("year_range_extension"):
        return True
    for sub in (entry.get("subseries") or {}).values():
        if isinstance(sub, dict) and str(sub.get("role") or "").startswith("extension_"):
            return True
    return False


def _epr_known_divergences(project: Path, sid: str) -> list[str]:
    """Best-effort scrape of an EPR 'Known Divergences' section into note lines.

    EPRs are prose markdown, so this is heuristic: returns non-empty text lines
    found under a 'Known Divergences' heading. Not authoritative — the agent
    finalizes the ADR. Returns [] if no EPR or no such section.
    """
    epr = project / "Technical" / "docs" / "series" / f"{sid}_EPR.md"
    if not epr.exists():
        return []
    try:
        text = epr.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    m = re.search(r"#+\s*Known Divergences\s*\n(.*?)(?:\n#+\s|\Z)", text,
                  re.IGNORECASE | re.DOTALL)
    if not m:
        return []
    lines = [ln.strip(" -*\t") for ln in m.group(1).splitlines()]
    return [ln for ln in lines if ln and not ln.lower().startswith("none")][:6]


def seed_entries(project: Path, registry: dict) -> tuple[list[dict], list[str], list[str]]:
    """Return (divergence_entries, extended_series, external_study_source_series)."""
    series = registry.get("series", {})
    extended: list[str] = []
    external_study: list[str] = []
    entries: list[dict] = []
    adr_n = 0

    for sid, entry in sorted(series.items()):
        if not isinstance(entry, dict):
            continue
        ext = entry.get("extension")
        if entry.get("xs_class") == "external_study" and isinstance(ext, dict) \
                and ext.get("performed_by") == "source_study":
            external_study.append(sid)
            continue
        if not is_extended(entry):
            continue
        extended.append(sid)

        candidates: list[tuple[str, str]] = []  # (category, description)

        # Signal 1: proxy substitution (machine-readable)
        if entry.get("proxy"):
            just = entry.get("proxy_justification") or "proxy substitution (justification not in registry)"
            candidates.append(("definition_change",
                               f"Proxy substitution for {sid}: {just}"))

        # Signal 2: extension block explicit known_divergences
        if isinstance(ext, dict):
            kd = ext.get("known_divergences")
            if isinstance(kd, list):
                for item in kd:
                    candidates.append(("source_methodology_change", str(item)))
            elif isinstance(kd, str) and kd.strip():
                candidates.append(("source_methodology_change", kd.strip()))
            sm = str(ext.get("splice_method") or "")
            if "not_applicable" in sm or "break" in sm.lower():
                candidates.append(("discontinuity",
                                   f"Splice method '{sm}' flags a potential level break at splice."))

        # Signal 3: EPR 'Known Divergences' prose (heuristic)
        for note in _epr_known_divergences(project, sid):
            candidates.append(("source_methodology_change", f"[EPR] {note}"))

        for category, desc in candidates:
            adr_n += 1
            entries.append({
                # `id` + `status` from the anu-doctor P56 enum (v12.4):
                # a seeded skeleton is identifiable and `pending`, not an unknown status.
                "id": f"ADR-{adr_n:03d}",
                "adr_id": f"ADR-{adr_n:03d}",
                "status": "pending",
                "series_id": sid,
                "category": category if category in CATEGORIES else "source_methodology_change",
                "description": desc,
                "impact": "UNKNOWN — agent must quantify vs overlap-period values (>5% ⇒ keep; <5% ⇒ move to EPR)",
                "resolution_status": "PENDING_AGENT_COMPLETION",
                "resolution_date": None,
            })

    return entries, extended, external_study


def build_register(project: Path, registry: dict, project_name: str) -> dict:
    entries, extended, external_study = seed_entries(project, registry)
    return {
        "schema_version": SCHEMA_VERSION,
        "project": project_name,
        "generated_by": GENERATOR,
        "generated_at": _now(),
        "extended_series_count": len(extended),
        "extended_series": extended,
        "external_study_source_extensions": external_study,
        "note": (
            "Required Output #5 / anu-review D13 input. Present whenever any series is "
            "extended; empty 'divergences' is valid. Seeded entries are SKELETONS "
            "(resolution_status=PENDING_AGENT_COMPLETION) — an agent must quantify impact, "
            "drop <5% items to the EPR, and set resolution_status/resolution_date."
        ),
        "divergences": entries,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate/seed DIVERGENCE_REGISTER.json (anu-extension v4.2)")
    ap.add_argument("project", help="Project root (e.g. <project>/Technical/module-A)")
    ap.add_argument("--out", help="Output path (default: <project>/Technical/docs/DIVERGENCE_REGISTER.json)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Do not write into the project tree; print skeleton (or write to --out).")
    ap.add_argument("--project-name", help="Override project name (default: registry 'project' or dir name)")
    ap.add_argument("--force", action="store_true",
                    help="Overwrite an existing register (default: refuse if present).")
    args = ap.parse_args(argv)

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"ERROR: project path not found: {project}", file=sys.stderr)
        return 2

    reg_path = find_registry(project)
    if reg_path is None:
        print(f"ERROR: no series_registry.json under {project}", file=sys.stderr)
        return 2
    try:
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"ERROR: cannot read registry {reg_path}: {e}", file=sys.stderr)
        return 2

    project_name = args.project_name or registry.get("project") or project.name
    register = build_register(project, registry, project_name)
    payload = json.dumps(register, indent=2, ensure_ascii=False)

    default_out = project / "Technical" / "docs" / "DIVERGENCE_REGISTER.json"

    if args.dry_run:
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(payload + "\n", encoding="utf-8")
            print(f"[dry-run] skeleton written to {out} (NOT into project tree)")
        else:
            print(payload)
        print(
            f"[dry-run] extended={register['extended_series_count']} "
            f"seeded_divergences={len(register['divergences'])} "
            f"external_study_source={len(register['external_study_source_extensions'])}",
            file=sys.stderr,
        )
        return 0

    out = Path(args.out) if args.out else default_out
    if out.exists() and not args.force:
        print(f"ERROR: {out} already exists; use --force to overwrite.", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(payload + "\n", encoding="utf-8")
    print(f"Wrote {out} — extended={register['extended_series_count']} "
          f"seeded_divergences={len(register['divergences'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
