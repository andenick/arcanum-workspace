#!/usr/bin/env python3
"""Anu Build — Master orchestrator CLI for the Anu Framework (anu-build 1.4, Anu v12.4).

Drives every Anu Framework skill through a methodical 9-stage pipeline
with computed construction order, mandatory gates, and a 4-file
documentation cascade.

Usage:
    python build.py init --project <path> --mode {fresh,rebuild,resume}
    python build.py plan
    python build.py status
    python build.py advance
    python build.py run-stage <N>
    python build.py run-to-completion
    python build.py audit
    python build.py handoff
    python build.py family list | <component> [-- component args]   (rebuild-family mode, C1-C21)

Part of the Anu Framework v12.4 — see anu-build/SKILL.md. The framework number written
into generated files is read from tools/VERSION.txt (framework_version_label).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
LIB_DIR = SKILL_DIR / "lib"
sys.path.insert(0, str(LIB_DIR))

from construction_graph import generate_plan
from cascade import (
    init_cascade,
    read_pipeline_state,
    read_ledger,
    advance_stage,
    append_step_log,
    append_narrative,
    regenerate_ledger,
)
from stage_runner import STAGE_MAP, check_gate, describe_stage, next_action


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def framework_version_label() -> str:
    """'Anu Framework vX.Y' — the release of record, read from tools/VERSION.txt.

    Reuses anu-publish's ``framework_version_label()`` (Anu v12.4; the same fix as
    workstream 5 #2) so no generated file carries a hard-coded framework number. Falls back to the
    bare 'Anu Framework' (never an invented number) if that module cannot be loaded.
    """
    import importlib.util
    src = SKILL_DIR.parent / "anu-publish" / "generate_publish_package.py"
    try:
        spec = importlib.util.spec_from_file_location("_anu_publish_version", src)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # stdlib-only module; defines functions, no side effects
        return mod.framework_version_label()
    except Exception:  # noqa: BLE001 — a label must never break a handoff
        return "Anu Framework"


def find_project(args_project: str | None) -> Path:
    if args_project:
        p = Path(args_project).resolve()
    else:
        p = Path.cwd()
    if (p / "series_registry.json").exists():
        return p
    if (p / "Technical" / "series_registry.json").exists():
        return p / "Technical"
    print(f"ERROR: Cannot find series_registry.json under {p}", file=sys.stderr)
    sys.exit(2)


def cmd_init(args: argparse.Namespace) -> int:
    project = find_project(args.project)
    mode = args.mode
    print(f"Initializing anu-build in {mode} mode at {project}")

    registry_path = project / "series_registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    series_count = len(registry.get("series", {}))
    project_name = registry.get("project", project.parent.name)

    init_cascade(project, project_name, mode)

    plan = generate_plan(registry_path)
    plan_path = project / "Build" / "SUBSERIES_PLAN.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    manifest_path = project / "Build" / "ANU_BUILD_MANIFEST.json"
    manifest = json.loads(
        (SKILL_DIR / "templates" / "MANIFEST_TEMPLATE.json").read_text(encoding="utf-8")
    )
    manifest["project"] = project_name
    fw = framework_version_label().replace("Anu Framework", "").strip()
    if fw:  # release of record from VERSION.txt, never the template's static value
        manifest["framework_version"] = fw
    manifest["generated_at"] = now_iso()
    manifest["mode"] = mode
    manifest["series_count"] = series_count
    manifest["subseries_count"] = plan.get("subseries_count", 0)
    prefix_scheme = registry.get("prefix_scheme", {})
    if prefix_scheme:
        manifest["prefix_scheme"] = prefix_scheme
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    ledger = regenerate_ledger(project, registry_path)
    advance_stage(project, 0, "INVENTORY")

    init_step = append_step_log(project, {
        "ts": now_iso(), "step_id": "init", "mode": mode,
        "stage": 0, "cohort": None, "series": None,
        "action": "init_cascade",
        "inputs": [str(registry_path)],
        "outputs": [str(plan_path), str(manifest_path)],
        "doctor_check_ids": [],
        "outcome": "pass",
        "artifacts_emitted": ["SUBSERIES_PLAN.json", "ANU_BUILD_MANIFEST.json"],
        "notes": f"Initialized {mode} build for {project_name} with {series_count} series",
    })

    append_narrative(project,
        f"## Stage 0 — Initialization\n\n"
        f"Initialized anu-build in **{mode}** mode for project **{project_name}**. "
        f"Registry contains **{series_count}** series and **{plan.get('subseries_count', 0)}** subseries. "
        f"Construction graph has **{len(plan.get('layers', []))}** topological layers "
        f"and **{len(plan.get('edges', []))}** dependency edges. "
        f"Cascade files created under `Technical/Build/`.\n",
        init_step)

    print(f"  project:    {project_name}")
    print(f"  series:     {series_count}")
    print(f"  subseries:  {plan.get('subseries_count', 0)}")
    print(f"  topo layers: {len(plan.get('layers', []))}")
    print(f"  edges:      {len(plan.get('edges', []))}")
    print(f"  mode:       {mode}")
    print(f"  cascade:    Technical/Build/")
    print("  INIT COMPLETE")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    project = find_project(args.project)
    plan_path = project / "Build" / "SUBSERIES_PLAN.json"
    if not plan_path.exists():
        print("ERROR: SUBSERIES_PLAN.json not found. Run `build.py init` first.", file=sys.stderr)
        return 2
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    print(f"Subseries Construction Plan — {plan.get('project', '?')}")
    print(f"  Series: {plan['series_count']}  Subseries: {plan['subseries_count']}")
    print(f"  Layers: {len(plan['layers'])}  Edges: {len(plan['edges'])}")
    print()
    for layer in plan["layers"]:
        print(f"  Layer {layer['layer']}: {', '.join(layer['subseries'][:10])}"
              + (f" ... (+{len(layer['subseries'])-10} more)" if len(layer["subseries"]) > 10 else ""))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    project = find_project(args.project)
    state = read_pipeline_state(project)
    ledger = read_ledger(project)

    current = state.get("current_stage", 0)
    print(f"Pipeline Status — {state.get('project', '?')}")
    print(f"  Current stage: {current} ({STAGE_MAP.get(current, ('?','?'))[0]})")
    print(f"  Last updated:  {state.get('last_updated', '?')}")
    print()

    for key in sorted(state.get("stages", {})):
        s = state["stages"][key]
        status = s.get("status", "?")
        label = s.get("label", "?")
        sc = s.get("series_complete", 0)
        st = s.get("series_total", 0)
        gate = "GATE PASSED" if s.get("gate_passed") else ""
        print(f"  {key} ({label}): {status}  [{sc}/{st}] {gate}")

    if ledger:
        print()
        print(f"  Ledger: {ledger.get('series_count', 0)} series")
        for k, v in ledger.get("coverage_pct", {}).items():
            print(f"    {k}: {v:.1f}%")
    return 0


def cmd_advance(args: argparse.Namespace) -> int:
    project = find_project(args.project)
    state = read_pipeline_state(project)
    ledger = read_ledger(project)
    current = state.get("current_stage", 0)

    plan_path = project / "Build" / "SUBSERIES_PLAN.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}

    action = next_action(project, current, ledger, plan)
    print(f"Next action at Stage {current} ({STAGE_MAP.get(current, ('?','?'))[0]}):")
    print(f"  Action:  {action.get('action', '?')}")
    print(f"  Series:  {action.get('series', 'N/A')}")
    print(f"  Skill:   {action.get('skill', '?')}")
    print(f"  Details: {action.get('details', '?')}")
    return 0


def cmd_run_stage(args: argparse.Namespace) -> int:
    project = find_project(args.project)
    stage = args.stage_num
    if stage not in STAGE_MAP:
        print(f"ERROR: Unknown stage {stage}. Valid: 0-8", file=sys.stderr)
        return 2
    label, skill = STAGE_MAP[stage]
    print(f"Running Stage {stage} — {label} (skill: {skill})")
    print(describe_stage(stage))
    print()
    gate = check_gate(project, stage)
    if gate["passed"]:
        print(f"  Gate for Stage {stage} already PASSED")
    else:
        print(f"  Gate failures: {gate['failures']}")
        print(f"  Gate warnings: {gate['warnings']}")
    return 0 if gate["passed"] else 1


def cmd_audit(args: argparse.Namespace) -> int:
    project = find_project(args.project)
    print(f"Auditing project at {project}")
    state = read_pipeline_state(project)
    current = state.get("current_stage", 0)
    for stage in range(current + 1):
        gate = check_gate(project, stage)
        label = STAGE_MAP.get(stage, ("?", "?"))[0]
        status = "PASS" if gate["passed"] else "FAIL"
        print(f"  Stage {stage} ({label}): {status}")
        for f in gate.get("failures", []):
            print(f"    FAIL: {f}")
        for w in gate.get("warnings", []):
            print(f"    WARN: {w}")
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    project = find_project(args.project)
    state = read_pipeline_state(project)
    ts = now_iso()
    ts_file = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    handoffs_dir = project / "Handoffs"
    handoffs_dir.mkdir(parents=True, exist_ok=True)
    handoff_path = handoffs_dir / f"HANDOFF_{ts_file}.md"

    current = state.get("current_stage", 0)
    label = STAGE_MAP.get(current, ("?", "?"))[0]

    handoff_path.write_text(
        f"# Handoff — {state.get('project', '?')}\n\n"
        f"**Date**: {ts}\n"
        f"**Current Stage**: {current} ({label})\n"
        f"**Framework**: {framework_version_label()}\n\n"
        f"## Status\n\nSee `Technical/Build/BUILD_NARRATIVE.md` for recent work.\n"
        f"See `Technical/PIPELINE_STATE.json` for stage progress.\n"
        f"See `Technical/ANU_LEDGER.json` for per-series state.\n\n"
        f"## Next Steps\n\nRun `/anu-build status` to see current progress.\n"
        f"Run `/anu-build advance` to see the next action.\n",
        encoding="utf-8",
    )

    handoff_step = append_step_log(project, {
        "ts": ts, "step_id": f"handoff-{ts_file}", "mode": "handoff",
        "stage": current, "cohort": None, "series": None,
        "action": "handoff",
        "inputs": [], "outputs": [str(handoff_path)],
        "doctor_check_ids": [], "outcome": "pass",
        "artifacts_emitted": [f"Handoffs/HANDOFF_{ts_file}.md"],
        "notes": f"Session handoff at Stage {current} ({label})",
    })
    append_narrative(project,
        f"## Handoff — {ts}\n\nSession ended at Stage {current} ({label}). "
        f"Handoff written to `{handoff_path.name}`. "
        f"Next agent: run `/anu-build status` then `/anu-build advance`.\n",
        handoff_step)

    print(f"  Handoff written: {handoff_path}")
    return 0


FAMILY_CYCLE_DIR = SKILL_DIR / "family_cycle"
# Rebuild-family mode (C1-C21): component -> (script, stages it serves). The census, the report
# gate/quote gate and the clean-room replay are reused from anu-extension / anu-docs /
# anu-replicator; see docs/ANU_FAMILY_CYCLE_STANDARD.md.
FAMILY_COMPONENTS = {
    "scaffold":        ("scaffold_family.py", "C1"),
    "census":          ("../../anu-extension/scripts/census_arms.py", "C1"),
    "trace":           ("trace_dependencies.py", "C1"),
    "state":           ("cycle_state.py", "all"),
    "restamp-dirs":    ("restamp_dir_hashes.py", "all"),
    "freeze":          ("freeze_build_spec.py", "C6"),
    "load-sources":    ("load_sources.py", "C7"),
    "closure":         ("audit_read_closure.py", "C7-C9, C20"),
    "faults":          ("run_fault_catalogue.py", "C7-C13"),
    "guard":           ("wire_component_arms.py", "C8-C14"),
    "preservation":    ("check_preservation.py", "C14, C20"),
    "numbers":         ("gen_numbers_pack.py", "C16"),
    "decision-tables": ("gen_decision_tables.py", "C16"),
    "report-gate":     ("../../anu-docs/scripts/report_gate.py", "C18"),
    "tables-bib-gate": ("gate_tables_bib.py", "C18"),
    "replay-spec":     ("make_replay_spec.py", "C20"),
    "replay":          ("../../anu-replicator/cleanroom_replay.py", "C20"),
}


def cmd_family(args: argparse.Namespace) -> int:
    """Rebuild-family mode: dispatch to a family-cycle component (foreground subprocess)."""
    import subprocess
    if args.component == "list":
        for name, (script, stages) in FAMILY_COMPONENTS.items():
            path = (FAMILY_CYCLE_DIR / script).resolve()
            print(f"  {name:<16} {stages:<12} {path.as_posix()}{'' if path.is_file() else '  [MISSING]'}")
        return 0
    script = (FAMILY_CYCLE_DIR / FAMILY_COMPONENTS[args.component][0]).resolve()
    if not script.is_file():
        print(f"ERROR: component script missing: {script.as_posix()}", file=sys.stderr)
        return 2
    rest = list(args.component_args or [])
    if rest and rest[0] == "--":
        rest = rest[1:]
    return subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), *rest]).returncode


def cmd_run_to_completion(args: argparse.Namespace) -> int:
    print("run-to-completion is reserved: run `run-stage <N>` per stage (every stage boundary is a "
          "gate), or `family <component>` for a rebuild-family cycle.", file=sys.stderr)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(
        description=f"Anu Build — Master orchestrator for the {framework_version_label()}")
    parser.add_argument("--project", type=str, default=None,
                        help="Project root (default: cwd)")
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="Initialize or resume a build")
    p_init.add_argument("--mode", choices=["fresh", "rebuild", "resume"],
                        default="resume")

    sub.add_parser("plan", help="Print SUBSERIES_PLAN topo order")
    sub.add_parser("status", help="Print stage/cohort/series progress")
    sub.add_parser("advance", help="Show the next action to take")

    p_stage = sub.add_parser("run-stage", help="Run all steps in a stage")
    p_stage.add_argument("stage_num", type=int)

    sub.add_parser("run-to-completion", help="Run all remaining stages")
    sub.add_parser("audit", help="Read-only conformance check")
    sub.add_parser("handoff", help="Close session, write handoff doc")

    p_family = sub.add_parser("family", help="Rebuild-family mode (C1-C21): run a family-cycle component")
    p_family.add_argument("component", choices=["list", *FAMILY_COMPONENTS])
    p_family.add_argument("component_args", nargs=argparse.REMAINDER,
                          help="arguments passed to the component (prefix with -- if they start with -)")

    args = parser.parse_args()

    commands = {
        "init": cmd_init,
        "plan": cmd_plan,
        "status": cmd_status,
        "advance": cmd_advance,
        "run-stage": cmd_run_stage,
        "run-to-completion": cmd_run_to_completion,
        "audit": cmd_audit,
        "handoff": cmd_handoff,
        "family": cmd_family,
    }

    if not args.command:
        parser.print_help()
        return 0

    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
