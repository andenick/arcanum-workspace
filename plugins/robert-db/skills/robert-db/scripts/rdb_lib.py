"""
rdb_lib.py — shared library for the Robert Database Framework v1.0 engine.

Every engine script imports this. Config-driven, project-agnostic by contract:
nothing in this module (or any engine script) may reference a project by name.

Conventions:
  - All timestamps ISO-8601 UTC ('YYYY-MM-DDTHH:MM:SSZ').
  - All file writes of catalogs/views use atomic write (tmp -> validate -> replace).
  - SQLite opened with WAL + foreign_keys.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "1.0.0"
FRAMEWORK_VERSION = "Robert Database Framework v1.0"

SKILL_ROOT = Path(__file__).resolve().parent.parent          # skills/robert-db/
SCHEMA_SQL = SKILL_ROOT / "schema" / "robertdb_schema.sql"

BASIS_VOCAB = {"mechanical", "from_source", "agent_inferred", "not_captured", "unknown"}
# from_source outranks everything; not_captured/unknown are upgradeable by anything.
BASIS_RANK = {"from_source": 3, "mechanical": 2, "agent_inferred": 2, "unknown": 1, "not_captured": 1}

PAGE_BASIS_VOCAB = {"exact", "approx", "chunk_derived", "not_captured"}
TRANSCRIPTION_VOCAB = {"V", "H", "L", "R", "X"}
OBS_STATUS_VOCAB = {"A", "B", "D", "E", "P", "U", "I", "O", "M", "L"}

METADATA_FIELDS = {
    "title_raw", "title_translit", "title_en", "page", "page_basis",
    "units", "footnotes", "table_notes", "period_coverage", "geography",
}
# Fields that qualify another field rather than standing alone; they ride on the
# parent field's basis and never require their own field_basis entry in patches.
QUALIFIER_FIELDS = {"page_basis"}


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_digest(con: sqlite3.Connection) -> str:
    """Stable logical fingerprint of the DB's harvested content, invariant to the
    WAL page-reordering that makes a raw-file sha (sha256_file on robertdb.sqlite)
    change with zero logical change.

    Computed as an ordered SHA-256 over the documents/xtables row counts followed by
    every table's (table_uid, content_sha256) in table_uid order. Two databases with
    identical harvested content produce the same digest regardless of physical file
    layout, so it is a meaningful "did the content change?" signal for A10 view
    freshness (unlike the always-false live raw-file hash on a WAL DB). It intentionally
    ignores volatile audit-only writes (quality_flags, the runs ledger), so an audit
    run never perturbs it."""
    h = hashlib.sha256()
    n_docs = con.execute("SELECT COUNT(*) AS n FROM documents").fetchone()[0]
    n_tabs = con.execute("SELECT COUNT(*) AS n FROM xtables").fetchone()[0]
    h.update(f"documents={n_docs};xtables={n_tabs}\n".encode("utf-8"))
    for row in con.execute(
            "SELECT table_uid, COALESCE(content_sha256, '') AS csha "
            "FROM xtables ORDER BY table_uid"):
        h.update((str(row[0]) + "\t" + str(row[1]) + "\n").encode("utf-8"))
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

class Config:
    """Validated wrapper around robertdb_config.json."""

    REQUIRED_TOP = ("framework_version", "config_version", "project", "project_code",
                    "project_root", "kb", "adapters", "tiers", "quality",
                    "flag_vocabulary", "publish")

    def __init__(self, config_path: str | Path):
        self.path = Path(config_path).resolve()
        with open(self.path, "r", encoding="utf-8") as f:
            self.raw = json.load(f)
        missing = [k for k in self.REQUIRED_TOP if k not in self.raw]
        if missing:
            raise ValueError(f"robertdb_config.json missing keys: {missing}")
        if self.raw["framework_version"] != FRAMEWORK_VERSION:
            raise ValueError(
                f"config framework_version {self.raw['framework_version']!r} != {FRAMEWORK_VERSION!r}")
        self.project: str = self.raw["project"]
        self.project_code: str = self.raw["project_code"]
        if not (self.project_code.isupper() and len(self.project_code) == 3):
            raise ValueError("project_code must be 3 uppercase letters")
        self.project_root = Path(self.raw["project_root"]).resolve()
        if not self.project_root.is_dir():
            raise FileNotFoundError(f"project_root not found: {self.project_root}")
        self.rdb_dir = self.project_root / "Technical" / "RobertDB"
        self.db_path = self.rdb_dir / "robertdb.sqlite"
        self.views_dir = self.rdb_dir / "views"
        self.state_dir = self.rdb_dir / "state"
        self.enrich_dir = self.rdb_dir / "enrichment"
        self.audit_dir = self.rdb_dir / "audit"
        self.publish_dir = self.rdb_dir / "publish"
        self.kb_root = self.project_root / self.raw["kb"]["kb_root"]
        self.flag_vocabulary = set(self.raw["flag_vocabulary"])

    def catalog_path(self, key: str) -> Path | None:
        rel = self.raw.get("catalogs", {}).get(key)
        if not rel:
            return None
        p = self.project_root / rel
        return p if p.exists() else None

    def unified_path(self, key: str) -> Path | None:
        raw = self.raw.get("unified", {}).get(key)
        if not raw:
            return None
        p = Path(raw)
        return p if p.exists() else None

    def config_hash(self) -> str:
        return sha256_bytes(json.dumps(self.raw, sort_keys=True, ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

def open_db(cfg: Config, must_exist: bool = True) -> sqlite3.Connection:
    if must_exist and not cfg.db_path.exists():
        raise FileNotFoundError(f"robertdb.sqlite not found: {cfg.db_path} (run rdb_init.py first)")
    cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(cfg.db_path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


def apply_schema(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA_SQL.read_text(encoding="utf-8"))


def get_meta(con: sqlite3.Connection, key: str) -> str | None:
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def assert_project(con: sqlite3.Connection, cfg: Config) -> None:
    """Anti-bleed guard: the DB must belong to the config's project."""
    code = get_meta(con, "project_code")
    if code is not None and code != cfg.project_code:
        raise RuntimeError(
            f"DB project_code {code!r} != config project_code {cfg.project_code!r} — refusing to touch")


# ---------------------------------------------------------------------------
# Run ledger
# ---------------------------------------------------------------------------

class RunLedger:
    def __init__(self, con: sqlite3.Connection, cfg: Config, stage: str,
                 script_name: str, script_version: str, mode: str | None = None):
        self.con = con
        now = datetime.now(timezone.utc)
        self.run_id = f"{stage.upper()}_{now.strftime('%Y%m%d_%H%M%S')}_{now.microsecond // 1000:03d}"
        self.n_processed = 0
        self.n_errors = 0
        con.execute(
            "INSERT INTO runs (run_id, stage, mode, script_name, script_version, config_hash, started_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (self.run_id, stage, mode, script_name, script_version, cfg.config_hash(), utcnow()))
        con.commit()
        # mirror to state/runs/ for filesystem visibility
        runs_dir = cfg.state_dir / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        self._fs_path = runs_dir / f"RUN_{self.run_id}.json"
        self._fs_stub = {"run_id": self.run_id, "stage": stage, "script": script_name,
                         "started_at": utcnow(), "status": "running"}
        self._fs_path.write_text(json.dumps(self._fs_stub, indent=2), encoding="utf-8")

    def finish(self, notes: str = "") -> None:
        self.con.execute(
            "UPDATE runs SET ended_at=?, n_processed=?, n_errors=?, notes=? WHERE run_id=?",
            (utcnow(), self.n_processed, self.n_errors, notes, self.run_id))
        self.con.commit()
        self._fs_stub.update({"ended_at": utcnow(), "status": "done",
                              "n_processed": self.n_processed, "n_errors": self.n_errors,
                              "notes": notes})
        self._fs_path.write_text(json.dumps(self._fs_stub, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# ID minting
# ---------------------------------------------------------------------------

def next_table_uid(con: sqlite3.Connection, project_code: str) -> str:
    row = con.execute(
        "SELECT table_uid FROM xtables WHERE table_uid LIKE ? ORDER BY table_uid DESC LIMIT 1",
        (f"{project_code}-T-%",)).fetchone()
    n = int(row["table_uid"].rsplit("-", 1)[1]) + 1 if row else 1
    return f"{project_code}-T-{n:06d}"


def next_id(con: sqlite3.Connection, table: str, col: str, prefix: str, width: int) -> str:
    row = con.execute(
        f"SELECT {col} AS v FROM {table} WHERE {col} LIKE ? ORDER BY {col} DESC LIMIT 1",
        (f"{prefix}%",)).fetchone()
    n = int(row["v"][len(prefix):]) + 1 if row else 1
    return f"{prefix}{n:0{width}d}"


# ---------------------------------------------------------------------------
# Field provenance + flags
# ---------------------------------------------------------------------------

def record_basis(con: sqlite3.Connection, table_uid: str, field: str, basis: str,
                 run_id: str | None, detail: str = "") -> bool:
    """Insert/upgrade a field_provenance row honoring the no-downgrade rule.
    Returns True if written, False if blocked by rank."""
    if basis not in BASIS_VOCAB:
        raise ValueError(f"invalid basis {basis!r}")
    row = con.execute(
        "SELECT basis FROM field_provenance WHERE table_uid=? AND field_name=?",
        (table_uid, field)).fetchone()
    if row and BASIS_RANK[row["basis"]] > BASIS_RANK[basis]:
        return False
    con.execute(
        "INSERT INTO field_provenance (table_uid, field_name, basis, run_id, detail, recorded_at)"
        " VALUES (?,?,?,?,?,?)"
        " ON CONFLICT(table_uid, field_name) DO UPDATE SET"
        " basis=excluded.basis, run_id=excluded.run_id, detail=excluded.detail,"
        " recorded_at=excluded.recorded_at",
        (table_uid, field, basis, run_id, detail, utcnow()))
    return True


def add_flag(con: sqlite3.Connection, cfg: Config, *, flag_code: str, severity: str,
             table_uid: str | None = None, doc_id: str | None = None,
             detail: str = "", run_id: str | None = None) -> None:
    if flag_code not in cfg.flag_vocabulary:
        raise ValueError(f"flag {flag_code!r} not in config flag_vocabulary")
    con.execute(
        "INSERT INTO quality_flags (table_uid, doc_id, flag_code, severity, detail, run_id, recorded_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (table_uid, doc_id, flag_code, severity, detail, run_id, utcnow()))


# ---------------------------------------------------------------------------
# Atomic file writes (CSV-safe-rewrite rule)
# ---------------------------------------------------------------------------

def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        # Windows: AV/indexers can hold a brief lock on the target; retry the swap.
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.2 * (attempt + 1))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    """Write CSV atomically and validate row width before swap."""
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        if len(r) != len(header):
            raise ValueError(f"row width {len(r)} != header width {len(header)} writing {path.name}")
        w.writerow(r)
    atomic_write_text(path, buf.getvalue())


# ---------------------------------------------------------------------------
# Build state (resumability)
# ---------------------------------------------------------------------------

def load_build_state(cfg: Config) -> dict:
    p = cfg.state_dir / "BUILD_STATE.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"framework_version": FRAMEWORK_VERSION, "project_code": cfg.project_code,
            "stages": {}, "updated_at": utcnow()}


def save_build_state(cfg: Config, state: dict) -> None:
    state["updated_at"] = utcnow()
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(cfg.state_dir / "BUILD_STATE.json",
                      json.dumps(state, indent=2, ensure_ascii=False))


def die(msg: str, code: int = 2):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)
