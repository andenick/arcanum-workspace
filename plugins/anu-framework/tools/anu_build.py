"""Anu build — legacy project-script wrapper verbs (tools/ entry point).

Since Anu v12.4 (change request change request 4.2, `BUILD_IMPL_DIFF.md`) this file is a
WRAPPER: the canonical anu-build implementation is the skill copy
`skills/anu-build/build.py` (`SKILL_IMPL` below; verbs
init, plan, status, advance, run-stage, audit, handoff, family). This wrapper
keeps six project-script verbs the skill CLI does not carry (validate, chopped,
extenbooks, ledger, viz, review) plus its own status/advance summaries, and it
writes every STEP_LOG line through the single writer
`anu-build/lib/cascade.py::append_step_log` (ids `STEP-NNNNNN` allocated by the
writer, hash-and-recheck under a lock; the verb label is kept as `step_ref`).
anu-doctor D22 checks it like the other `anu/` wrappers. Subcommands:

    status       Print PIPELINE_STATE stage table (gate marks, completion).
    advance      Identify and describe the next pipeline action (no execution).
    validate     Invoke anu-doctor project mode (this repository) or manual audit.
    chopped      Regenerate Anu Chopped CSVs (delegates to O06_output/O01_*).
    extenbooks   Regenerate Anu Extenbook workbooks (delegates to O06_output/O02_*).
    ledger       Regenerate ANU_LEDGER.json (mimic S00_setup/S02_generate_ledger).
    viz          Run viz quality checker (delegates to viz/check_quality.py).
    review       Summarise latest Handoffs/ANU_REVIEW_*.md.
    help         Print this help.

Usage:
    python anu_build.py --project <project-root> <subcommand>

`<project-root>` is the project's top-level directory (containing
`Technical/`). All relative paths are computed from `<project>/Technical/`
per the Anu Framework v12.0+ Technical/ subfolder convention.

State-changing subcommands (advance, chopped, extenbooks, ledger) append a
STEP_LOG entry to `<project>/Technical/Build/STEP_LOG.jsonl`. Read-only
subcommands do not.

Importable surface:
    from anu_build import (
        status, advance, validate, chopped, extenbooks,
        ledger, viz, review, main, BuildContext,
    )
Each subcommand function takes a `BuildContext` (paths bundle) and returns
an int exit code, matching the CLI semantics.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# Canonical anu-build implementation (D22: the wrapper delegates, defines no checks).
SKILL_IMPL = (
    Path(__file__).resolve().parent.parent
    / "skills" / "anu-build" / "build.py"
)
SKILLS_DIR = SKILL_IMPL.parent.parent
CASCADE_IMPL = SKILLS_DIR / "anu-build" / "lib" / "cascade.py"

# Canonical anu-doctor location, resolved relative to the skills folder.
ANU_DOCTOR_PATH = SKILLS_DIR / "anu-doctor" / "check_project.py"


def _cascade():
    """Import anu-build/lib/cascade.py (the STEP_LOG single writer)."""
    spec = importlib.util.spec_from_file_location("anu_build_cascade", CASCADE_IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

STAGE_ORDER = [
    "stage_0", "stage_1", "stage_2", "stage_3",
    "stage_4", "stage_5", "stage_6", "stage_7", "stage_8",
]


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BuildContext:
    """Bundle of resolved per-project paths.

    All paths are absolute. `technical` is the canonical project anchor
    (i.e. `<project>/Technical/`). Every artifact path is computed as a
    descendant of `technical`.
    """

    project_root: Path
    technical: Path

    @property
    def pipeline_state(self) -> Path:
        return self.technical / "PIPELINE_STATE.json"

    @property
    def step_log(self) -> Path:
        return self.technical / "Build" / "STEP_LOG.jsonl"

    @property
    def handoffs_dir(self) -> Path:
        return self.technical / "Handoffs"

    @property
    def ledger_path(self) -> Path:
        return self.technical / "ANU_LEDGER.json"

    @property
    def registry_path(self) -> Path:
        return self.technical / "series_registry.json"

    @property
    def chopped_script(self) -> Path:
        return self.technical / "code" / "O06_output" / "O01_generate_chopped.py"

    @property
    def extenbook_script(self) -> Path:
        return self.technical / "code" / "O06_output" / "O02_generate_extenbook.py"

    @property
    def viz_quality_script(self) -> Path:
        return self.technical / "viz" / "check_quality.py"

    @property
    def ledger_generator(self) -> Path:
        return self.technical / "code" / "S00_setup" / "S02_generate_ledger.py"


def resolve_context(project: str | os.PathLike[str] | None) -> BuildContext:
    """Resolve a `--project` value into a BuildContext.

    Accepts either the project root (the parent of `Technical/`) or the
    `Technical/` directory itself; both produce the same context.
    """
    if project is None:
        project = "."
    root = Path(project).expanduser().resolve()
    # Allow callers to pass either the project root or Technical/ directly.
    if root.name == "Technical" and (root / "PIPELINE_STATE.json").exists():
        technical = root
        project_root = root.parent
    else:
        technical = root / "Technical"
        project_root = root
    return BuildContext(project_root=project_root, technical=technical)


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def load_pipeline_state(ctx: BuildContext) -> dict:
    return json.loads(ctx.pipeline_state.read_text(encoding="utf-8"))


def _rel(ctx: BuildContext, p: Path | str) -> str:
    """Render a path as 'Technical/...' relative to the project root for logging."""
    p = Path(p)
    try:
        return p.relative_to(ctx.project_root).as_posix()
    except ValueError:
        return str(p)


def append_step_log(ctx: BuildContext, step_id: str, action: str, stage: int,
                    inputs: list[str], outputs: list[str], outcome: str,
                    notes: str) -> str:
    """Append one STEP_LOG line through anu-build/lib/cascade.py::append_step_log.

    The cascade writer allocates the `STEP-NNNNNN` id; the verb label passed here
    (`build-<verb>-<UTC>`) is kept as `step_ref`. Returns the allocated id.
    """
    entry = {
        "ts": utc_now_iso(),
        "step_id": step_id,
        "mode": "execute",
        "stage": stage,
        "cohort": None,
        "series": None,
        "action": action,
        "inputs": inputs,
        "outputs": outputs,
        "doctor_check_ids": [],
        "outcome": outcome,
        "artifacts_emitted": [Path(o).name for o in outputs],
        "notes": notes,
    }
    return _cascade().append_step_log(ctx.technical, entry)


def run_python(script: Path, args: list[str] | None = None) -> int:
    """Run a Python script in foreground; return its exit code."""
    args = args or []
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(script.parent),
        env=env,
    )
    return proc.returncode


def gate_mark(stage: dict) -> str:
    status_value = stage.get("status", "unknown")
    if status_value == "complete" and stage.get("gate_passed") is True:
        return "PASS"
    if status_value == "complete_with_waiver":
        return "WAIVER"
    if status_value == "complete" and stage.get("gate_passed") is False:
        return "WAIVER"
    if status_value == "in_progress":
        return "WIP"
    if status_value == "not_started":
        return "-"
    return "FAIL"


# ---------------------------------------------------------------------------
# Subcommand: status
# ---------------------------------------------------------------------------

def status(ctx: BuildContext) -> int:
    state = load_pipeline_state(ctx)
    stages = state.get("stages", {})

    print(f"Project          : {state.get('project', '?')}")
    print(f"Schema           : {state.get('schema_version', '?')}")
    print(f"Last updated     : {state.get('last_updated', '?')}")
    print(f"Current stage    : {state.get('current_stage', '?')}")
    print()
    header = f"{'Stage':<10} {'Label':<16} {'Status':<22} {'Gate':<7} {'Done':<8} {'Note'}"
    print(header)
    print("-" * len(header))
    for key in STAGE_ORDER:
        s = stages.get(key, {})
        label = s.get("label", "?")
        status_value = s.get("status", "?")
        mark = gate_mark(s)
        complete = s.get("series_complete", 0)
        total = s.get("series_total", 0)
        done = f"{complete}/{total}" if total else "-"
        note = (s.get("gate_passed_note") or s.get("waiver") or "")
        note = note.replace("\n", " ")
        if len(note) > 60:
            note = note[:57] + "..."
        print(f"{key:<10} {label:<16} {status_value:<22} {mark:<7} {done:<8} {note}")
    print()
    n_pass = sum(1 for k in STAGE_ORDER if gate_mark(stages.get(k, {})) == "PASS")
    n_waiver = sum(1 for k in STAGE_ORDER if gate_mark(stages.get(k, {})) == "WAIVER")
    n_total = len(STAGE_ORDER)
    print(f"Summary: {n_pass} PASS / {n_waiver} WAIVER / {n_total} total")
    audit = state.get("framework_audit", {})
    if audit:
        print(f"anu-doctor       : {audit.get('anu_doctor_status', '?')} "
              f"({audit.get('anu_doctor_version', '?')}, "
              f"last {audit.get('anu_doctor_last_run', '?')})")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: advance
# ---------------------------------------------------------------------------

def advance(ctx: BuildContext) -> int:
    state = load_pipeline_state(ctx)
    stages = state.get("stages", {})

    next_stage_key = None
    for key in STAGE_ORDER:
        s = stages.get(key, {})
        status_value = s.get("status", "not_started")
        if status_value not in ("complete", "complete_with_waiver"):
            next_stage_key = key
            break

    if next_stage_key is None:
        print("All 9 stages are complete (or complete_with_waiver).")
        print("Next action: clear waivers (see PIPELINE_STATE waiver notes), then run anu-review")
        print("for strict-gate verification, then publish v1.1.")
        plan_note = "all_stages_complete"
    else:
        s = stages[next_stage_key]
        label = s.get("label", "?")
        status_value = s.get("status", "?")
        print(f"Next stage   : {next_stage_key} ({label})")
        print(f"Status now   : {status_value}")
        print()
        print("What would happen next:")
        print(f"  1. Invoke the anu-{label.lower()} skill (or its sub-skills) for {next_stage_key}.")
        print(f"  2. Run the corresponding stage scripts under code/ (search for matching prefix).")
        print(f"  3. Update PIPELINE_STATE.stages.{next_stage_key} on completion.")
        print(f"  4. Append a STEP_LOG entry with stage={next_stage_key[-1]} and outcome=pass.")
        print()
        print("This subcommand does NOT execute the stage. Invoke the skill manually.")
        plan_note = f"next={next_stage_key}/{label}"

    append_step_log(
        ctx,
        step_id=f"build-advance-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        action="advance_plan",
        stage=state.get("current_stage", 0),
        inputs=[_rel(ctx, ctx.pipeline_state), _rel(ctx, ctx.step_log)],
        outputs=[],
        outcome="pass",
        notes=f"anu_build advance: {plan_note}",
    )
    return 0


# ---------------------------------------------------------------------------
# Subcommand: validate (anu-doctor or manual audit)
# ---------------------------------------------------------------------------

def validate(ctx: BuildContext) -> int:
    if ANU_DOCTOR_PATH.exists():
        print(f"Invoking anu-doctor at {ANU_DOCTOR_PATH}")
        print(f"Project root: {ctx.technical}")
        rc = run_python(ANU_DOCTOR_PATH, ["--project", str(ctx.technical)])
        return rc

    print("anu-doctor check_project.py not found at expected location; running manual audit.")
    print(f"  Expected: {ANU_DOCTOR_PATH}")
    print()
    reg = json.loads(ctx.registry_path.read_text(encoding="utf-8"))
    series = reg.get("series", {})
    print(f"Registry series count          : {len(series)}")
    print(f"Pipeline state present         : {ctx.pipeline_state.exists()}")
    print(f"ANU_LEDGER.json present        : {ctx.ledger_path.exists()}")
    print(f"STEP_LOG.jsonl present         : {ctx.step_log.exists()}")
    print(f"O01_generate_chopped.py present: {ctx.chopped_script.exists()}")
    print(f"O02_generate_extenbook.py      : {ctx.extenbook_script.exists()}")
    print(f"viz/check_quality.py present   : {ctx.viz_quality_script.exists()}")
    missing = [k for k in ("PIPELINE_STATE.json", "ANU_LEDGER.json", "series_registry.json")
               if not (ctx.technical / k).exists()]
    if missing:
        print(f"MISSING: {missing}")
        return 1
    print()
    print("Manual audit: OK (artifacts present). Install anu-doctor for the full project-mode sweep.")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: chopped
# ---------------------------------------------------------------------------

def chopped(ctx: BuildContext) -> int:
    if not ctx.chopped_script.exists():
        print(f"ERROR: chopped generator missing at {ctx.chopped_script}", file=sys.stderr)
        return 2
    rc = run_python(ctx.chopped_script)
    outcome = "pass" if rc == 0 else "fail"
    append_step_log(
        ctx,
        step_id=f"build-chopped-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        action="regenerate_chopped",
        stage=6,
        inputs=[_rel(ctx, ctx.registry_path), _rel(ctx, ctx.technical / "data" / "final") + "/"],
        outputs=[_rel(ctx, ctx.technical / "chopped") + "/",
                 _rel(ctx, ctx.technical / "SUBSOURCE_METADATA.json")],
        outcome=outcome,
        notes=f"anu_build chopped wrapper -> O01_generate_chopped.py (rc={rc})",
    )
    return rc


# ---------------------------------------------------------------------------
# Subcommand: extenbooks
# ---------------------------------------------------------------------------

def extenbooks(ctx: BuildContext) -> int:
    if not ctx.extenbook_script.exists():
        print(f"ERROR: extenbook generator missing at {ctx.extenbook_script}", file=sys.stderr)
        return 2
    rc = run_python(ctx.extenbook_script)
    outcome = "pass" if rc == 0 else "fail"
    append_step_log(
        ctx,
        step_id=f"build-extenbooks-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        action="regenerate_extenbooks",
        stage=6,
        inputs=[_rel(ctx, ctx.registry_path),
                _rel(ctx, ctx.technical / "data" / "final") + "/",
                _rel(ctx, ctx.technical / "docs" / "series") + "/"],
        outputs=[_rel(ctx, ctx.technical / "extenbooks") + "/"],
        outcome=outcome,
        notes=f"anu_build extenbooks wrapper -> O02_generate_extenbook.py (rc={rc})",
    )
    return rc


# ---------------------------------------------------------------------------
# Subcommand: ledger
# ---------------------------------------------------------------------------

def ledger(ctx: BuildContext) -> int:
    """Regenerate ANU_LEDGER.json, preferring the canonical S02 generator."""
    if ctx.ledger_generator.exists():
        rc = run_python(ctx.ledger_generator)
        outcome = "pass" if rc == 0 else "fail"
        append_step_log(
            ctx,
            step_id=f"build-ledger-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
            action="regenerate_ledger",
            stage=0,
            inputs=[_rel(ctx, ctx.registry_path)],
            outputs=[_rel(ctx, ctx.ledger_path)],
            outcome=outcome,
            notes=f"anu_build ledger wrapper -> S02_generate_ledger.py (rc={rc})",
        )
        return rc

    print(f"S02_generate_ledger.py not found at {ctx.ledger_generator}; using inline fallback.")
    reg = json.loads(ctx.registry_path.read_text(encoding="utf-8"))
    series = reg.get("series", {})

    def _has(p: Path) -> bool:
        return p.exists()

    def _has_script(stage_dir: str, sid: str) -> bool:
        d = ctx.technical / "code" / stage_dir
        if not d.is_dir():
            return False
        return any(sid in p.name for p in d.glob("*.py"))

    artifacts = {}
    for sid in series:
        artifacts[sid] = {
            "research":  _has(ctx.technical / "research" / f"{sid}_research.json"),
            "dpr":       _has(ctx.technical / "docs" / "series" / f"{sid}_DPR.md"),
            "loader":    _has_script("L01_loaders", sid),
            "processor": _has_script("P02_processors", sid),
            "validator": _has_script("V03_validators", sid),
            "chopped":   any((ctx.technical / "chopped").glob(f"{sid}*.csv")),
            "extenbook": any((ctx.technical / "extenbooks").glob(f"{sid}*.xlsx")),
        }
    coverage = {
        kind: sum(1 for a in artifacts.values() if a[kind])
        for kind in ("research", "dpr", "loader", "processor", "validator", "chopped", "extenbook")
    }
    n = len(series)
    ledger_doc = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "registry_version": reg.get("version"),
        "series_count": n,
        "coverage_counts": coverage,
        "coverage_pct": {k: round(100 * v / n, 1) if n else 0 for k, v in coverage.items()},
        "artifacts": artifacts,
    }
    ctx.ledger_path.write_text(json.dumps(ledger_doc, indent=2), encoding="utf-8")
    print(f"  ANU_LEDGER.json regenerated: {n} series; coverage = {ledger_doc['coverage_pct']}")

    append_step_log(
        ctx,
        step_id=f"build-ledger-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        action="regenerate_ledger",
        stage=0,
        inputs=[_rel(ctx, ctx.registry_path)],
        outputs=[_rel(ctx, ctx.ledger_path)],
        outcome="pass",
        notes="anu_build ledger inline fallback (S02 generator missing)",
    )
    return 0


# ---------------------------------------------------------------------------
# Subcommand: viz
# ---------------------------------------------------------------------------

def viz(ctx: BuildContext) -> int:
    if not ctx.viz_quality_script.exists():
        print(f"ERROR: viz/check_quality.py missing at {ctx.viz_quality_script}", file=sys.stderr)
        return 2
    rc = run_python(ctx.viz_quality_script, ["--json", "--no-cascade"])
    try:
        state = load_pipeline_state(ctx)
        s7 = state.get("stages", {}).get("stage_7", {})
        print()
        print(f"quality_gate  : {s7.get('quality_gate', '?')}")
        print(f"quality_score : {s7.get('quality_score', '?')}")
        print(f"last_checked  : {s7.get('last_checked', '?')}")
    except Exception as exc:
        print(f"[WARN] could not read PIPELINE_STATE summary: {exc}")
    return rc


# ---------------------------------------------------------------------------
# Subcommand: review
# ---------------------------------------------------------------------------

def review(ctx: BuildContext) -> int:
    if not ctx.handoffs_dir.is_dir():
        print(f"No Handoffs directory at {ctx.handoffs_dir}")
        return 1
    reviews = sorted(ctx.handoffs_dir.glob("ANU_REVIEW_*.md"))
    if not reviews:
        print("No ANU_REVIEW_*.md handoff documents found.")
        return 1
    latest = reviews[-1]
    print(f"Latest ANU_REVIEW: {latest.name}")
    text = latest.read_text(encoding="utf-8", errors="replace")

    def first_match(pattern: str) -> str:
        m = re.search(pattern, text, re.MULTILINE)
        return m.group(1).strip() if m else "(not found)"

    integration = first_match(r"Integration Score[^*\n]*\*\*\s*=\s*[0-9.+\s]*\*\*([0-9.]+\s*/\s*100)\*\*")
    if integration == "(not found)":
        integration = first_match(r"Integration Score[^\n]*?([0-9]+\.[0-9]+\s*/\s*100)")
    d13 = first_match(r"D13 score:\s*([0-9.]+\s*/\s*100)")
    d14 = first_match(r"D14 score:\s*([0-9.]+\s*/\s*100)")
    verdict = first_match(r"VERDICT\*\*?\s*:\s*\*?\*?([A-Z_\- ]+)")

    print()
    print(f"Integration Score (D1-D12): {integration}")
    print(f"D13 Data Authenticity     : {d13}")
    print(f"D14 Intelligibility       : {d14}")
    print(f"Verdict                   : {verdict}")
    print()
    lines = [ln for ln in text.splitlines() if ln.strip()]
    print("Excerpt (first 25 substantive lines):")
    print("-" * 60)
    for ln in lines[:25]:
        print(ln)
    return 0


# ---------------------------------------------------------------------------
# Subcommand: help
# ---------------------------------------------------------------------------

def help_cmd(ctx: BuildContext) -> int:  # noqa: ARG001
    print(__doc__)
    print("Subcommands:")
    for name in SUBCOMMANDS:
        print(f"  python anu_build.py --project <path> {name}")
    return 0


SUBCOMMANDS = {
    "status":     status,
    "advance":    advance,
    "validate":   validate,
    "chopped":    chopped,
    "extenbooks": extenbooks,
    "ledger":     ledger,
    "viz":        viz,
    "review":     review,
    "help":       help_cmd,
}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser(default_project: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="anu_build",
        description="Anu build wrapper verbs (9 subcommands); canonical CLI: "
                    "anu-build/build.py.",
        add_help=False,
    )
    parser.add_argument(
        "--project", default=default_project,
        help="Project root (parent of Technical/). Defaults to current dir.",
    )
    parser.add_argument(
        "subcommand", nargs="?", default="help",
        choices=list(SUBCOMMANDS.keys()) + ["--help", "-h"],
        help="One of: " + ", ".join(SUBCOMMANDS.keys()),
    )
    parser.add_argument("-h", "--help", action="store_true", help="Show help.")
    return parser


def main(argv: list[str] | None = None, default_project: str = ".") -> int:
    """CLI entry point.

    `default_project` lets a project-local shim (e.g. reference project A's `build.py`)
    invoke this with its own project root as the default, so users in that
    project's directory don't need to pass `--project` explicitly.
    """
    if argv is None:
        argv = sys.argv[1:]
    parser = _build_parser(default_project)
    args = parser.parse_args(argv)

    sub = args.subcommand.lower().lstrip("-") if args.subcommand else "help"
    if args.help or sub in ("h", "help"):
        return help_cmd(resolve_context(args.project) if Path(args.project).exists() else BuildContext(Path("."), Path(".")))

    fn = SUBCOMMANDS.get(sub)
    if fn is None:
        print(f"Unknown subcommand: {sub!r}", file=sys.stderr)
        return 2

    try:
        ctx = resolve_context(args.project)
    except Exception as exc:
        print(f"ERROR resolving --project={args.project!r}: {exc}", file=sys.stderr)
        return 3

    if not ctx.technical.is_dir():
        print(f"ERROR: Technical/ directory not found under {ctx.project_root}", file=sys.stderr)
        print(f"       Expected: {ctx.technical}", file=sys.stderr)
        return 3

    try:
        return fn(ctx)
    except Exception as exc:
        print(f"ERROR in subcommand {sub!r}: {exc}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 3


if __name__ == "__main__":
    sys.exit(main())
