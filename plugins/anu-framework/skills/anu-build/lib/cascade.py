"""Documentation cascade writers for the anu-build orchestrator.

Maintains four coordinated files under a project's Technical/ directory:

  Build/STEP_LOG.jsonl     – append-only JSONL event stream (single writer: append_step_log
                             allocates STEP-NNNNNN ids and refuses a write whose pre-hash
                             does not match)
  Build/BUILD_NARRATIVE.md – append-only markdown narrative
  ANU_LEDGER.json          – per-series artifact state (read + regenerate)
  PIPELINE_STATE.json      – top-level orchestration state (read + update)

All timestamps are UTC ISO-8601. JSONL lines use ensure_ascii=False.

Part of the Anu Framework — anu-build skill.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _technical(project_root: Path) -> Path:
    p = Path(project_root)
    if p.name == "Technical":
        return p
    tech = p / "Technical"
    return tech if tech.exists() else p


def _build_dir(project_root: Path) -> Path:
    return _technical(project_root) / "Build"


def _ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict) -> None:
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# STEP_LOG.jsonl
# ---------------------------------------------------------------------------

STEP_LOG_NAME = "STEP_LOG.jsonl"

STEP_LOG_FIELDS = (
    "ts", "step_id", "mode", "stage", "cohort", "series", "action",
    "inputs", "outputs", "doctor_check_ids",
    "outcome", "artifacts_emitted", "notes",
)

STEP_ID_PREFIX = "STEP-"
STEP_LOG_LOCK_TIMEOUT = 10.0  # seconds a writer waits for the STEP_LOG lock before refusing
_STEP_ID_RE = re.compile(r"^STEP-(\d{6})$")


class StepLogConflict(RuntimeError):
    """STEP_LOG.jsonl changed since the caller read it, or another writer holds the lock."""


def step_log_path(project_root: Path) -> Path:
    return _build_dir(project_root) / STEP_LOG_NAME


def step_log_hash(project_root: Path) -> str:
    """sha256 of STEP_LOG.jsonl's bytes ('' when the file does not exist yet).

    A writer reads this at the start of its turn and passes it back as ``expected_pre_hash``;
    a mismatch at append time means a second writer is live and the append is refused.
    """
    path = step_log_path(project_root)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def _next_step_id(text: str) -> str:
    highest = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            sid = str(json.loads(line).get("step_id", ""))
        except json.JSONDecodeError:
            continue
        m = _STEP_ID_RE.match(sid)
        if m:
            highest = max(highest, int(m.group(1)))
    return f"{STEP_ID_PREFIX}{highest + 1:06d}"


class _StepLogLock:
    """Exclusive create-lock beside STEP_LOG.jsonl (one writer at a time, across processes)."""

    def __init__(self, log_path: Path, timeout: float | None = None) -> None:
        self.path = log_path.with_name(log_path.name + ".lock")
        self.timeout = STEP_LOG_LOCK_TIMEOUT if timeout is None else timeout
        self.fd = None

    def __enter__(self):
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                if time.monotonic() > deadline:
                    raise StepLogConflict(f"STEP_LOG lock held by another writer: {self.path.as_posix()}")
                time.sleep(0.05)

    def __exit__(self, *exc) -> None:
        if self.fd is not None:
            os.close(self.fd)
        self.path.unlink(missing_ok=True)


def append_step_log(project_root: Path, entry: dict,
                    expected_pre_hash: str | None = None) -> str:
    """Append one JSONL line to Build/STEP_LOG.jsonl — the single writer. Returns the step id.

    *entry* should conform to the step-log schema::

        {ts, step_id, mode, stage, cohort, series, action,
         inputs[], outputs[], doctor_check_ids[],
         outcome: pass|fail|deferred, artifacts_emitted[], notes}

    The writer, not the caller, allocates ``step_id`` (``STEP-NNNNNN``, one past the highest
    allocated id in the file): concurrent lanes that picked their own ids collided. A
    caller-supplied ``step_id`` is kept as ``step_ref`` (a label, not a key).

    Hash-and-recheck: when *expected_pre_hash* is given (the ``step_log_hash`` the caller read at
    the start of its turn) and the file no longer hashes to it, nothing is written and
    ``StepLogConflict`` is raised — re-read, merge, retry. Independently, the file is re-hashed
    under an exclusive lock between reading it and appending, so a foreign write in between is
    refused the same way. ``ts`` is injected automatically if absent.
    """
    log_path = _ensure_dir(_build_dir(project_root)) / STEP_LOG_NAME
    with _StepLogLock(log_path):
        before = log_path.read_bytes() if log_path.is_file() else b""
        before_hash = hashlib.sha256(before).hexdigest() if log_path.is_file() else ""
        if expected_pre_hash is not None and expected_pre_hash != before_hash:
            raise StepLogConflict(
                f"STEP_LOG.jsonl changed since it was read (expected {expected_pre_hash[:16] or '<absent>'}…, "
                f"found {before_hash[:16] or '<absent>'}…); re-read and merge before appending")
        record = dict(entry)
        caller_id = record.pop("step_id", None)
        if caller_id and not _STEP_ID_RE.match(str(caller_id)):
            record["step_ref"] = caller_id
        step_id = _next_step_id(before.decode("utf-8", errors="replace"))
        record = {"ts": record.pop("ts", None) or _utc_now(), "step_id": step_id, **record}
        line = json.dumps(record, ensure_ascii=False)
        now_hash = hashlib.sha256(log_path.read_bytes()).hexdigest() if log_path.is_file() else ""
        if now_hash != before_hash:
            raise StepLogConflict("STEP_LOG.jsonl changed during the append (foreign writer)")
        prefix = "" if not before or before.endswith(b"\n") else "\n"
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(prefix + line + "\n")
    entry["step_id"] = step_id
    return step_id


# ---------------------------------------------------------------------------
# BUILD_NARRATIVE.md
# ---------------------------------------------------------------------------

NARRATIVE_NAME = "BUILD_NARRATIVE.md"


def append_narrative(project_root: Path, text: str, step_id: str) -> None:
    """Append a timestamped markdown entry to Build/BUILD_NARRATIVE.md."""
    nar_path = _ensure_dir(_build_dir(project_root)) / NARRATIVE_NAME
    ts = _utc_now()
    block = (
        f"\n### [{step_id}] — {ts}\n\n"
        f"{text.rstrip()}\n"
    )
    with nar_path.open("a", encoding="utf-8") as fh:
        fh.write(block)


# ---------------------------------------------------------------------------
# ANU_LEDGER.json — read / patch / regenerate
# ---------------------------------------------------------------------------

LEDGER_NAME = "ANU_LEDGER.json"


def read_ledger(project_root: Path) -> dict:
    """Read ANU_LEDGER.json and return its contents."""
    return _read_json(_technical(project_root) / LEDGER_NAME)


def patch_ledger_series(
    project_root: Path,
    series_id: str,
    updates: dict,
) -> None:
    """Update specific fields for one series in the ledger.

    *updates* may include: ``stage``, ``status_enum``, ``last_action_at``,
    ``last_action_step_id``, any artifact boolean (``research``, ``dpr``,
    ``loader``, …), or keys within ``artifact_paths``.
    """
    ledger_path = _technical(project_root) / LEDGER_NAME
    ledger = _read_json(ledger_path)

    inventory = ledger.setdefault("series_inventory", {})
    series = inventory.setdefault(series_id, {})

    for key, value in updates.items():
        if key == "artifact_paths":
            sub = series.setdefault("artifact_paths", {})
            sub.update(value)
        else:
            series[key] = value

    series["last_action_at"] = _utc_now()
    _write_json(ledger_path, ledger)


def regenerate_ledger(
    project_root: Path,
    registry_path: Path,
) -> dict:
    """Scan the project tree and regenerate ANU_LEDGER.json from scratch.

    Walks standard Anu Architecture directories to set artifact booleans:
      code/L01_loaders, code/P02_processors, code/V03_validators,
      research/, docs/series/, chopped/, extenbooks/

    Returns the new ledger dict.
    """
    tech = _technical(project_root)
    registry = _read_json(Path(registry_path))
    series_list: dict[str, dict[str, Any]] = registry.get("series", {})

    def _glob_ids(base: Path, prefix: str) -> set[str]:
        """Collect series IDs from filenames like L01_S101_*.py."""
        ids: set[str] = set()
        if not base.is_dir():
            return ids
        for child in base.iterdir():
            name = child.stem
            parts = name.split("_")
            for part in parts:
                if part.startswith("S") and part[1:].isdigit():
                    ids.add(part)
                    break
            else:
                if name.startswith(prefix):
                    pass
        return ids

    def _dir_series(base: Path) -> set[str]:
        """Collect series IDs from files named S###_*."""
        ids: set[str] = set()
        if not base.is_dir():
            return ids
        for child in base.iterdir():
            name = child.stem
            if name.startswith("S") and "_" in name:
                sid = name.split("_")[0]
                if sid[1:].isdigit():
                    ids.add(sid)
        return ids

    rep = tech / "ANU_REPLICATOR"
    code_root = rep / "code" if rep.is_dir() else tech / "code"
    data_root = rep / "data" / "final-data" if rep.is_dir() else tech / "data" / "final-data"

    loaders     = _glob_ids(code_root / "L01_loaders", "L")
    processors  = _glob_ids(code_root / "P02_processors", "P")
    validators  = _glob_ids(code_root / "V03_validators", "V")
    research_ids = _dir_series(tech / "research")
    docs_ids     = _dir_series(tech / "docs" / "series")
    chopped_ids  = _dir_series(data_root / "chopped")
    extenbook_ids = _dir_series(data_root / "extenbooks")

    inventory: dict[str, dict] = {}
    chapter_stats: dict[str, dict[str, int]] = {}

    for sid, sinfo in series_list.items():
        chapter = str(sinfo.get("chapter", "0"))
        cs = chapter_stats.setdefault(chapter, {"total": 0, "complete": 0})
        cs["total"] += 1

        artifacts = {
            "research":   sid in research_ids,
            "dpr":        sid in docs_ids,
            "loader":     sid in loaders,
            "processor":  sid in processors,
            "validator":  sid in validators,
            "chopped":    sid in chopped_ids,
            "extenbook":  sid in extenbook_ids,
        }
        complete = all(artifacts.values())
        if complete:
            cs["complete"] += 1

        inventory[sid] = {
            "name":     sinfo.get("name", sid),
            "chapter":  chapter,
            "tier":     sinfo.get("tier", 1),
            "artifacts": artifacts,
            "complete": complete,
        }

    total_series = len(inventory)
    total_complete = sum(1 for s in inventory.values() if s["complete"])
    health = round(total_complete / total_series * 100, 1) if total_series else 0.0

    ledger: dict[str, Any] = {
        "version": "1.0",
        "project": registry.get("project", project_root.name),
        "generated": _utc_now(),
        "generator": "cascade.regenerate_ledger",
        "project_summary": {
            "total_series":       total_series,
            "chapters_active":    sorted(chapter_stats.keys()),
            "documentation_health": health,
            "last_pipeline_run":  _utc_now(),
        },
        "series_inventory": inventory,
        "chapter_stats":    chapter_stats,
    }

    _write_json(_technical(project_root) / LEDGER_NAME, ledger)
    return ledger


# ---------------------------------------------------------------------------
# PIPELINE_STATE.json — read / advance
# ---------------------------------------------------------------------------

PIPELINE_STATE_NAME = "PIPELINE_STATE.json"

STAGE_LABELS = {
    1: "research",
    2: "adequacy",
    3: "ingestion",
    4: "extension",
    5: "replication",
    6: "output",
    7: "visualization",
    8: "distribution",
}


def read_pipeline_state(project_root: Path) -> dict:
    """Read PIPELINE_STATE.json and return its contents."""
    return _read_json(_technical(project_root) / PIPELINE_STATE_NAME)


def advance_stage(
    project_root: Path,
    new_stage: int,
    stage_label: str,
) -> None:
    """Update PIPELINE_STATE.json for a stage transition.

    Marks the previous stage as ``complete``, sets *new_stage* as
    ``in_progress``, and updates ``last_updated``.
    """
    state_path = _technical(project_root) / PIPELINE_STATE_NAME
    state = _read_json(state_path)

    prev_stage = state.get("current_stage")
    chapters = state.get("chapters", {})

    for _ch_key, ch in chapters.items():
        if prev_stage is not None:
            prev_key = f"stage_{prev_stage}_{STAGE_LABELS.get(prev_stage, str(prev_stage))}"
            if prev_key in ch:
                ch[prev_key]["status"] = "complete"
                ch[prev_key]["completed_date"] = _utc_now()

        new_key = f"stage_{new_stage}_{stage_label}"
        if new_key not in ch:
            ch[new_key] = {
                "status": "not_started",
                "completed_date": None,
                "artifacts": [],
            }
        ch[new_key]["status"] = "in_progress"

    state["current_stage"] = new_stage
    state["current_stage_label"] = stage_label
    state["last_updated"] = _utc_now()

    _write_json(state_path, state)


# ---------------------------------------------------------------------------
# Cascade initialisation
# ---------------------------------------------------------------------------

def init_cascade(
    project_root: Path,
    project_name: str,
    mode: str,
) -> None:
    """Initialize all cascade files for a new or resumed build.

    Creates the ``Build/`` directory, writes STEP_LOG.jsonl and
    BUILD_NARRATIVE.md headers, and ensures PIPELINE_STATE.json carries
    ``cascade_pointers`` linking to the cascade files.
    """
    build = _ensure_dir(_build_dir(project_root))
    tech  = _technical(project_root)
    ts    = _utc_now()

    # --- STEP_LOG header --------------------------------------------------
    log_path = build / STEP_LOG_NAME
    if not log_path.exists():
        header = json.dumps({
            "ts": ts,
            "step_id": "CASCADE_INIT",
            "mode": mode,
            "stage": 0,
            "cohort": None,
            "series": None,
            "action": "init_cascade",
            "inputs": [],
            "outputs": [],
            "doctor_check_ids": [],
            "outcome": "pass",
            "artifacts_emitted": [str(log_path)],
            "notes": f"Cascade initialized for {project_name} ({mode})",
        }, ensure_ascii=False)
        log_path.write_text(header + "\n", encoding="utf-8")

    # --- BUILD_NARRATIVE header -------------------------------------------
    nar_path = build / NARRATIVE_NAME
    if not nar_path.exists():
        nar_path.write_text(
            f"# Build Narrative — {project_name}\n\n"
            f"_Mode: {mode} | Started: {ts}_\n\n"
            f"---\n",
            encoding="utf-8",
        )

    # --- Ensure cascade_pointers in PIPELINE_STATE.json -------------------
    state_path = tech / PIPELINE_STATE_NAME
    if state_path.exists():
        state = _read_json(state_path)
    else:
        state = {
            "project": project_name,
            "current_stage": 0,
            "current_stage_label": "init",
            "last_updated": ts,
            "chapters": {},
        }

    state.setdefault("cascade_pointers", {})
    state["cascade_pointers"].update({
        "step_log":        f"Build/{STEP_LOG_NAME}",
        "build_narrative": f"Build/{NARRATIVE_NAME}",
        "anu_ledger":      LEDGER_NAME,
        "pipeline_state":  PIPELINE_STATE_NAME,
    })
    state["last_updated"] = ts

    _write_json(state_path, state)
