"""C20 bridge: derive an anu-replicator REPLAY_SPEC.json from a family's frozen BUILD_CONFIG.

The clean-room / portable replay itself is anu-replicator `cleanroom_replay.py` (declared-source
closure, six negative controls, two offline rounds, values vs bytes reported separately, replay
receipt with artifact_identity). This script only translates the family's frozen stage commands
and FAMILY.json `harness` keys into that tool's spec, so the family cycle carries no replay engine
of its own.

    make_replay_spec.py --root <project> --family <F>/spec/FAMILY.json \
        [--build-config <F>/spec/BUILD_CONFIG.json] [--out <F>/verification/final/REPLAY_SPEC.json]
then
    python <skills>/anu-replicator/cleanroom_replay.py --spec <REPLAY_SPEC.json> --workdir <snapshot dir>

The replay tool resolves source paths against the project root, so a rebased, project-relative copy
of the family's SOURCE_REQUESTS (`REPLAY_SOURCE_REQUESTS.json`, no base_dir) is written beside the
spec and declared instead.
FAMILY.json harness keys used: code_dir, code_modules (default: every stage script), spec_dir,
config_files (default: BUILD_CONFIG.json, VALIDATION_CONTRACT.json, ARM_MATRIX.csv),
source_requests, accepted_outputs, undeclared_read_probe, closure_allow, provenance_columns.
Exit codes: 0 written · 2 usage/declaration error
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fc_common import SKILLS_DIR, jwrite_bytes, project_root, resolve  # noqa: E402

REPLAY_TOOL = SKILLS_DIR / "anu-replicator" / "cleanroom_replay.py"


def _project_rel(value: str, root: Path) -> str:
    p = Path(value)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(root).as_posix()
        except ValueError:
            return value
    return value


def build(root: Path, family_path: Path, config_path: Path, out: Path) -> dict:
    family = json.loads(family_path.read_text(encoding="utf-8-sig"))
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    harness = family.get("harness", {})
    campaign = resolve(root, family["campaign_root"]).resolve()
    camp_rel = campaign.relative_to(root).as_posix()
    code_dir = harness.get("code_dir", "code")
    spec_dir = harness.get("spec_dir", "spec")

    stages, scripts = [], []
    for name in config.get("stage_order", []):
        argv = config["stage_commands"][name]["argv"]
        idx = next((i for i, a in enumerate(argv) if a.endswith(".py")), None)
        if idx is None:
            raise ValueError(f"stage {name}: no .py script in argv")
        rel_argv = [_project_rel(a, root) for a in argv[idx:]]
        scripts.append(rel_argv[0])
        stages.append({"name": name, "argv": rel_argv})
    code = [f"{camp_rel}/{code_dir}/{m}" for m in harness.get("code_modules", [])] or sorted(set(scripts))
    config_files = harness.get("config_files") or ["BUILD_CONFIG.json", "VALIDATION_CONTRACT.json", "ARM_MATRIX.csv"]
    outputs = [f"{camp_rel}/{o}" for o in harness.get("accepted_outputs", [])]
    probe = harness.get("undeclared_read_probe", "")
    if not outputs:
        raise ValueError("FAMILY.json harness.accepted_outputs is empty: nothing to certify")
    if not probe:
        raise ValueError("FAMILY.json harness.undeclared_read_probe is empty: the undeclared-read "
                         "control would be vacuous")
    # The replay tool resolves every source path against the project root; a family's
    # SOURCE_REQUESTS resolves against its `base_dir` (or its own directory). Write a rebased,
    # project-relative copy beside the spec and declare that one.
    req_path = campaign / harness.get("source_requests", "spec/SOURCE_REQUESTS.json")
    requests = json.loads(req_path.read_text(encoding="utf-8-sig"))
    base = Path(requests.get("base_dir", req_path.parent))
    rebased = {k: v for k, v in requests.items() if k != "base_dir"}
    rebased["sources"] = []
    for src in requests.get("sources", []):
        item = dict(src)
        item["path"] = _project_rel(str(resolve(base, src["path"]).resolve()), root)
        if src.get("metadata_evidence"):
            item["metadata_evidence"] = [dict(m, path=_project_rel(str(resolve(base, m["path"]).resolve()), root))
                                         for m in src["metadata_evidence"]]
        rebased["sources"].append(item)
    rebased["rebased_from"] = _project_rel(str(req_path), root)
    replay_requests = out.parent / "REPLAY_SOURCE_REQUESTS.json"
    jwrite_bytes(replay_requests, (json.dumps(rebased, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    spec = {
        "schema_version": 1,
        "project_root": Path(os.path.relpath(root, out.parent)).as_posix(),
        "source_requests": _project_rel(str(replay_requests), root),
        "code": code,
        "config": [f"{camp_rel}/{spec_dir}/{c}" for c in config_files],
        "stages": stages,
        "outputs": outputs,
        "undeclared_read_probe": _project_rel(probe, root),
        "closure_allow": [_project_rel(a, root) for a in harness.get("closure_allow", [])],
        "compare": {"provenance_columns": harness.get("provenance_columns", [])},
        "family_id": family["family_id"],
        "derived_from": {"build_config": _project_rel(str(config_path), root),
                         "family_json": _project_rel(str(family_path), root)},
    }
    return spec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="make_replay_spec.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=None, help="project root (default: cwd)")
    ap.add_argument("--family", required=True)
    ap.add_argument("--build-config", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    root = project_root(a.root)
    family_path = resolve(root, a.family).resolve()
    family = json.loads(family_path.read_text(encoding="utf-8-sig"))
    campaign = resolve(root, family["campaign_root"]).resolve()
    config_path = resolve(root, a.build_config).resolve() if a.build_config else campaign / "spec" / "BUILD_CONFIG.json"
    out = resolve(root, a.out).resolve() if a.out else campaign / "verification" / "final" / "REPLAY_SPEC.json"
    try:
        spec = build(root, family_path, config_path, out)
    except (ValueError, KeyError, OSError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, indent=2))
        return 2
    jwrite_bytes(out, (json.dumps(spec, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(json.dumps({"status": "written", "replay_spec": out.as_posix(), "stages": len(spec["stages"]),
                      "outputs": len(spec["outputs"]),
                      "next": f"python {REPLAY_TOOL.as_posix()} --spec {out.as_posix()} --workdir <snapshot dir>"},
                     indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
