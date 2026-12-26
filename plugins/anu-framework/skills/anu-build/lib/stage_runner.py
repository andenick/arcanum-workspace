#!/usr/bin/env python3
"""Per-stage entry points for the anu-build orchestrator.

Each stage function checks preconditions, describes what the agent should do,
and validates postconditions. These are gate-checkers and instruction generators
for LLM agents — NOT automation scripts that run skills directly.

Part of the Anu Framework — see anu-build/SKILL.md.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

STAGE_MAP: dict[int, tuple[str, str]] = {
    0: ("INVENTORY", "anu-build"),
    1: ("RESEARCH", "anu-research"),
    2: ("ADEQUACY", "anu-adequacy"),
    3: ("INGESTION", "anu-ingestion"),
    4: ("EXTENSION", "anu-extension"),
    5: ("REPLICATION", "anu-scaffold + anu-replicator"),
    6: ("OUTPUT", "anu-chopped + anu-extenbook"),
    7: ("VISUALIZATION", "anu-visualize"),
    8: ("DISTRIBUTION", "anu-publish + anu-drive + anu-archive"),
}

_STAGE_DESCRIPTIONS: dict[int, str] = {
    0: (
        "Build the project inventory. Create series_registry.json with all series "
        "definitions, set up the Build/ directory for orchestration state, and produce "
        "SUBSERIES_PLAN.json mapping each series to its subseries decomposition."
    ),
    1: (
        "Conduct source research for every series. Use anu-research to mine quotes, "
        "methodology notes, and provenance details from the Knowledge Base. Each series "
        "should produce a research JSON in research/<sid>_research.json."
    ),
    2: (
        "Run adequacy assessment on all series. Use anu-adequacy to verify that data "
        "sources are sufficient for each series. Every series must score >= 80 in its "
        "ADEQUACY report before proceeding."
    ),
    3: (
        "Ingest all series into the registry. Use anu-ingestion to decompose subseries, "
        "create DPRs (Data Provenance Records), and finalize the registry. Every series "
        "must have a docs/series/<sid>_DPR.md and a finalized registry entry."
    ),
    4: (
        "Extend series with modern data where applicable. Use anu-extension to create "
        "EPRs (Extension Provenance Records) for every series whose registry entry has "
        "extension != null. Series with no extension target are skipped."
    ),
    5: (
        "Scaffold and validate the replication code. Use anu-scaffold to generate "
        "L01/P02/V03 script stubs, then use anu-replicator to fill them in. Every "
        "series must have a complete L01/P02/V03 triad and VALIDATION_REPORT.json "
        "entries must all PASS."
    ),
    6: (
        "Produce output artifacts. Use anu-chopped to generate machine-readable CSVs "
        "and anu-extenbook to build 4-sheet Excel workbooks (Data, Provenance, "
        "Research, Construction). Both chopped/ and extenbooks/ must be populated."
    ),
    7: (
        "Build interactive visualizations. Use anu-visualize to create the R Shiny "
        "and/or Plotly Dash application. The viz/app.py entry point must exist and "
        "viz/data/ must contain the datasets the app needs."
    ),
    8: (
        "Distribute the final package. Use anu-publish, anu-drive, and/or anu-archive "
        "to produce distributable output in Outputs/Publish/, Outputs/Drive/, or "
        "Outputs/Archive/. At least one distribution channel must be non-empty."
    ),
}


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _count_series(project_root: Path) -> int:
    reg = _load_json(project_root / "series_registry.json")
    if reg is None:
        return 0
    return len(reg.get("series", {}))


def _series_ids(project_root: Path) -> list[str]:
    reg = _load_json(project_root / "series_registry.json")
    if reg is None:
        return []
    return list(reg.get("series", {}).keys())


def _extensible_series(project_root: Path) -> list[str]:
    reg = _load_json(project_root / "series_registry.json")
    if reg is None:
        return []
    return [
        sid for sid, entry in reg.get("series", {}).items()
        if entry.get("extension") is not None
    ]


def check_gate(project_root: Path, stage: int) -> dict[str, Any]:
    """Check whether the gate for the given stage is satisfied.

    Returns {"passed": bool, "failures": [...], "warnings": [...]}.
    """
    failures: list[str] = []
    warnings: list[str] = []

    if stage == 0:
        if not (project_root / "series_registry.json").exists():
            failures.append("series_registry.json does not exist")
        if not (project_root / "Build").is_dir():
            failures.append("Build/ directory does not exist")
        if not (project_root / "SUBSERIES_PLAN.json").exists():
            failures.append("SUBSERIES_PLAN.json does not exist")

    elif stage == 1:
        research_dir = project_root / "research"
        series_count = _count_series(project_root)
        if series_count == 0:
            failures.append("No series in registry (stage 0 incomplete?)")
        elif not research_dir.is_dir():
            failures.append("research/ directory does not exist")
        else:
            research_jsons = list(research_dir.glob("*_research.json"))
            if len(research_jsons) < series_count:
                failures.append(
                    f"research JSONs ({len(research_jsons)}) < series count ({series_count})"
                )

    elif stage == 2:
        adequacy_dir = project_root / "Build" / "adequacy"
        sids = _series_ids(project_root)
        if not sids:
            failures.append("No series in registry")
        elif not adequacy_dir.is_dir():
            failures.append("Build/adequacy/ directory does not exist")
        else:
            for sid in sids:
                report_path = adequacy_dir / f"{sid}_adequacy.json"
                if not report_path.exists():
                    failures.append(f"Missing adequacy report: {sid}")
                    continue
                report = _load_json(report_path)
                if report is None:
                    failures.append(f"Unparseable adequacy report: {sid}")
                    continue
                score = report.get("score", 0)
                if score < 80:
                    failures.append(f"{sid} adequacy score {score} < 80")

    elif stage == 3:
        docs_series = project_root / "docs" / "series"
        sids = _series_ids(project_root)
        if not sids:
            failures.append("No series in registry")
        else:
            for sid in sids:
                dpr = docs_series / f"{sid}_DPR.md"
                if not dpr.exists():
                    failures.append(f"Missing DPR: {sid}")
            reg = _load_json(project_root / "series_registry.json")
            if reg:
                for sid, entry in reg.get("series", {}).items():
                    status = entry.get("status", "")
                    if not status or status in ("data_unavailable",):
                        warnings.append(f"{sid} status is '{status}' — not yet finalized")

    elif stage == 4:
        docs_series = project_root / "docs" / "series"
        ext_sids = _extensible_series(project_root)
        if not ext_sids:
            warnings.append("No series have extension targets — stage is trivially passed")
        else:
            for sid in ext_sids:
                epr = docs_series / f"{sid}_EPR.md"
                if not epr.exists():
                    failures.append(f"Missing EPR for extensible series: {sid}")

    elif stage == 5:
        code_dir = project_root / "code"
        sids = _series_ids(project_root)
        if not sids:
            failures.append("No series in registry")
        elif not code_dir.is_dir():
            failures.append("code/ directory does not exist")
        else:
            l01_dir = code_dir / "L01_loaders"
            p02_dir = code_dir / "P02_processors"
            v03_dir = code_dir / "V03_validators"
            reg = _load_json(project_root / "series_registry.json") or {}
            all_entries = reg.get("series", {})
            for sid in sids:
                entry = all_entries.get(sid, {})
                is_derived = entry.get("content_type") == "derived"
                if not is_derived and not any((l01_dir).glob(f"L01_{sid}*.py")):
                    failures.append(f"Missing L01 loader: {sid}")
                if not any((p02_dir).glob(f"P02_{sid}*.py")):
                    failures.append(f"Missing P02 processor: {sid}")
                if not any((v03_dir).glob(f"V03_{sid}*.py")):
                    failures.append(f"Missing V03 validator: {sid}")

            val_report = _load_json(project_root / "VALIDATION_REPORT.json")
            if val_report is None:
                failures.append("VALIDATION_REPORT.json does not exist")
            else:
                for sid, result in val_report.get("series", {}).items():
                    if result.get("status") != "PASS":
                        failures.append(f"Validation not PASS for {sid}: {result.get('status')}")

    elif stage == 6:
        chopped_dir = project_root / "chopped"
        extenbooks_dir = project_root / "extenbooks"
        sids = _series_ids(project_root)
        if not sids:
            failures.append("No series in registry")
        else:
            if not chopped_dir.is_dir():
                failures.append("chopped/ directory does not exist")
            else:
                chopped_files = {f.stem for f in chopped_dir.glob("*.csv")}
                for sid in sids:
                    if sid not in chopped_files:
                        failures.append(f"Missing chopped CSV: {sid}")
            if not extenbooks_dir.is_dir():
                failures.append("extenbooks/ directory does not exist")
            else:
                extenbook_files = {f.stem for f in extenbooks_dir.glob("*.xlsx")}
                for sid in sids:
                    if sid not in extenbook_files:
                        failures.append(f"Missing extenbook: {sid}")

    elif stage == 7:
        viz_dir = project_root / "viz"
        if not (viz_dir / "app.py").exists():
            failures.append("viz/app.py does not exist")
        data_dir = viz_dir / "data"
        if not data_dir.is_dir():
            failures.append("viz/data/ directory does not exist")
        elif not any(data_dir.iterdir()):
            failures.append("viz/data/ is empty")

    elif stage == 8:
        outputs = project_root / "Outputs"
        channels = ["Publish", "Drive", "Archive"]
        found_any = False
        for channel in channels:
            channel_dir = outputs / channel
            if channel_dir.is_dir() and any(channel_dir.iterdir()):
                found_any = True
                break
        if not found_any:
            failures.append(
                "No distribution channel populated "
                "(need Outputs/Publish/, Outputs/Drive/, or Outputs/Archive/)"
            )

    else:
        failures.append(f"Unknown stage: {stage}")

    return {"passed": len(failures) == 0, "failures": failures, "warnings": warnings}


def describe_stage(stage: int) -> str:
    """Return a human-readable description of what the agent should do at this stage."""
    if stage not in STAGE_MAP:
        return f"Unknown stage {stage}. Valid stages: 0–{max(STAGE_MAP)}."
    name, skills = STAGE_MAP[stage]
    description = _STAGE_DESCRIPTIONS.get(stage, "")
    return f"Stage {stage} — {name} (skills: {skills})\n\n{description}"


def next_action(
    project_root: Path, stage: int, ledger: dict[str, Any], plan: dict[str, Any]
) -> dict[str, Any]:
    """Determine the next concrete action the agent should take.

    Looks at the ledger to find the first series that hasn't completed this
    stage's artifacts. Returns {"action", "series", "details", "skill"}.
    """
    if stage not in STAGE_MAP:
        return {
            "action": "error",
            "series": None,
            "details": f"Unknown stage {stage}",
            "skill": "",
        }

    name, skills = STAGE_MAP[stage]
    primary_skill = skills.split(" + ")[0].split("+")[0].strip()
    sids = plan.get("series_order") or _series_ids(project_root)
    ledger_series = ledger.get("series", {})

    if stage == 0:
        gate = check_gate(project_root, 0)
        if gate["passed"]:
            return {
                "action": "advance",
                "series": None,
                "details": "Stage 0 gate satisfied — ready to advance to stage 1",
                "skill": primary_skill,
            }
        return {
            "action": "build_inventory",
            "series": None,
            "details": f"Fix gate failures: {'; '.join(gate['failures'])}",
            "skill": primary_skill,
        }

    artifact_key = _stage_artifact_key(stage)

    for sid in sids:
        entry = ledger_series.get(sid, {})
        artifacts = entry.get("artifacts", {})
        if not artifacts.get(artifact_key):
            return {
                "action": f"run_{name.lower()}",
                "series": sid,
                "details": f"Series {sid} is missing artifact '{artifact_key}'",
                "skill": primary_skill,
            }

    gate = check_gate(project_root, stage)
    if gate["passed"]:
        return {
            "action": "advance",
            "series": None,
            "details": f"All series complete for stage {stage} — ready to advance",
            "skill": primary_skill,
        }

    return {
        "action": f"fix_{name.lower()}",
        "series": None,
        "details": f"Ledger shows complete but gate fails: {'; '.join(gate['failures'])}",
        "skill": primary_skill,
    }


def _stage_artifact_key(stage: int) -> str:
    """Map a stage number to the ledger artifact key that signals completion."""
    return {
        1: "research_json",
        2: "adequacy_report",
        3: "dpr",
        4: "epr",
        5: "validation_pass",
        6: "chopped_csv",
        7: "viz_app",
        8: "distribution",
    }.get(stage, f"stage_{stage}_complete")


def validate_postconditions(project_root: Path, stage: int) -> dict[str, Any]:
    """After a stage is complete, verify all postconditions.

    Returns {"valid": bool, "issues": [...]}.
    """
    issues: list[str] = []

    gate = check_gate(project_root, stage)
    if not gate["passed"]:
        issues.extend(gate["failures"])

    if stage == 0:
        reg = _load_json(project_root / "series_registry.json")
        if reg is not None:
            series = reg.get("series", {})
            if not series:
                issues.append("series_registry.json exists but contains no series")
            for sid, entry in series.items():
                if not entry.get("name"):
                    issues.append(f"{sid}: missing 'name' field in registry")
                if not entry.get("subseries"):
                    issues.append(f"{sid}: missing 'subseries' decomposition")

        plan = _load_json(project_root / "SUBSERIES_PLAN.json")
        if plan is not None and reg is not None:
            plan_sids = set(plan.get("series", {}).keys())
            reg_sids = set(reg.get("series", {}).keys())
            if plan_sids != reg_sids:
                diff = (plan_sids ^ reg_sids)
                issues.append(
                    f"SUBSERIES_PLAN.json and registry disagree on series: {sorted(diff)}"
                )

    elif stage == 1:
        research_dir = project_root / "research"
        if research_dir.is_dir():
            for f in research_dir.glob("*_research.json"):
                data = _load_json(f)
                if data is None:
                    issues.append(f"Unparseable research JSON: {f.name}")
                elif not data.get("quotes") and not data.get("methodology"):
                    issues.append(f"{f.name}: no quotes or methodology extracted")

    elif stage == 2:
        adequacy_dir = project_root / "Build" / "adequacy"
        if adequacy_dir.is_dir():
            for f in adequacy_dir.glob("*_adequacy.json"):
                data = _load_json(f)
                if data and not data.get("sources"):
                    issues.append(f"{f.name}: adequacy report lists no sources")

    elif stage == 3:
        reg = _load_json(project_root / "series_registry.json")
        if reg:
            for sid, entry in reg.get("series", {}).items():
                if not entry.get("subseries"):
                    issues.append(f"{sid}: registry entry has no subseries after ingestion")
                construction = entry.get("construction")
                if not construction:
                    issues.append(f"{sid}: registry entry has no construction steps")

    elif stage == 5:
        val_report = _load_json(project_root / "VALIDATION_REPORT.json")
        if val_report:
            for sid, result in val_report.get("series", {}).items():
                if result.get("status") == "PASS":
                    tolerances = result.get("tolerances", {})
                    if not tolerances:
                        issues.append(f"{sid}: PASS but no tolerance data recorded")

    elif stage == 6:
        chopped_dir = project_root / "chopped"
        if chopped_dir.is_dir():
            for csv_file in chopped_dir.glob("*.csv"):
                try:
                    text = csv_file.read_text(encoding="utf-8")
                    lines = text.strip().split("\n")
                    if len(lines) < 3:
                        issues.append(f"{csv_file.name}: fewer than 3 rows (metadata + header + data)")
                except OSError:
                    issues.append(f"{csv_file.name}: unreadable")

    elif stage == 7:
        app_path = project_root / "viz" / "app.py"
        if app_path.exists():
            text = app_path.read_text(encoding="utf-8")
            if "import" not in text:
                issues.append("viz/app.py exists but appears to be a stub (no imports)")

    elif stage == 8:
        outputs = project_root / "Outputs"
        for channel in ("Publish", "Drive", "Archive"):
            channel_dir = outputs / channel
            if channel_dir.is_dir():
                readme = channel_dir / "README.md"
                if not readme.exists():
                    issues.append(f"Outputs/{channel}/ has no README.md manifest")

    return {"valid": len(issues) == 0, "issues": issues}
