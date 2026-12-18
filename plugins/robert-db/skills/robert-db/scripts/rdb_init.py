"""
rdb_init.py — Robert Database Framework v1.0 project initializer.

Idempotent, project-agnostic (driven entirely by --config). Creates the on-disk
RobertDB layout, freezes a copy of the canonical schema, creates/verifies the
per-project SQLite database and its meta stamp, seeds BUILD_STATE.json, and
records a run-ledger entry. Re-running is safe: existing data is never dropped.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, FRAMEWORK_VERSION, SCHEMA_VERSION, SCHEMA_SQL, RunLedger,
    apply_schema, assert_project, atomic_write_text, get_meta,
    load_build_state, open_db, save_build_state, utcnow,
)

SCRIPT_NAME = "rdb_init.py"
SCRIPT_VERSION = "1.0.0"

SUBDIRS = (
    "views",
    "state",
    "state/runs",
    "enrichment/queue",
    "enrichment/patches",
    "audit/spotcheck",
    "publish",
    "schema",
)


def build_tree(cfg: Config) -> None:
    for sub in SUBDIRS:
        (cfg.rdb_dir / sub).mkdir(parents=True, exist_ok=True)


def freeze_schema(cfg: Config) -> Path:
    """Copy the canonical schema into <rdb_dir>/schema/ as a frozen reference."""
    dest = cfg.rdb_dir / "schema" / "robertdb_schema.sql"
    atomic_write_text(dest, SCHEMA_SQL.read_text(encoding="utf-8"))
    return dest


def write_meta(con, cfg: Config, force: bool) -> dict:
    """Create or verify the meta stamp.

    New DB: write all five required keys.
    Existing DB: verify each present key matches config; with --force, only fill
    MISSING keys. Never drop or rewrite an existing differing key silently.
    """
    required = {
        "schema_version": SCHEMA_VERSION,
        "framework_version": FRAMEWORK_VERSION,
        "project": cfg.project,
        "project_code": cfg.project_code,
        "created_at": utcnow(),
    }
    written, verified = [], []
    for key, want in required.items():
        have = get_meta(con, key)
        if have is None:
            con.execute("INSERT INTO meta (key, value) VALUES (?,?)", (key, want))
            written.append(key)
        elif key == "created_at":
            verified.append(key)  # timestamp is per-DB, never compared
        elif have != want:
            if force and key not in ("project", "project_code"):
                # identity keys are immutable even under --force
                con.execute("UPDATE meta SET value=? WHERE key=?", (want, key))
                written.append(key)
            else:
                raise RuntimeError(
                    f"meta[{key!r}]={have!r} in existing DB != config {want!r}; "
                    f"refusing to overwrite (identity/contract violation)")
        else:
            verified.append(key)
    con.commit()
    return {"written": written, "verified": verified}


def main() -> int:
    ap = argparse.ArgumentParser(description="Initialize a Robert Database Framework project.")
    ap.add_argument("--config", required=True, help="Path to robertdb_config.json")
    ap.add_argument("--force", action="store_true",
                    help="Recreate only MISSING meta keys; never drops tables or data")
    args = ap.parse_args()

    try:
        cfg = Config(args.config)
    except Exception as e:
        print(f"ERROR: invalid config: {e}", file=sys.stderr)
        return 2

    db_existed = cfg.db_path.exists()

    try:
        build_tree(cfg)
        frozen = freeze_schema(cfg)

        con = open_db(cfg, must_exist=False)
        try:
            if db_existed:
                assert_project(con, cfg)
            apply_schema(con)
            meta_result = write_meta(con, cfg, args.force)

            tables = [r["name"] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]

            ledger = RunLedger(con, cfg, stage="init",
                               script_name=SCRIPT_NAME, script_version=SCRIPT_VERSION)
            run_id = ledger.run_id

            state = load_build_state(cfg)
            state.setdefault("stages", {})["init"] = {"status": "done", "run_id": run_id}
            save_build_state(cfg, state)

            ledger.n_processed = len(tables)
            ledger.finish(notes=("verified existing DB" if db_existed else "created new DB"))
        finally:
            con.close()
    except Exception as e:
        print(f"ERROR: init failed: {e}", file=sys.stderr)
        return 1

    print("=" * 64)
    print(f"  Robert Database Framework v1.0 — init complete")
    print("=" * 64)
    print(f"  project        : {cfg.project} ({cfg.project_code})")
    print(f"  project_root   : {cfg.project_root}")
    print(f"  rdb_dir        : {cfg.rdb_dir}")
    print(f"  db             : {cfg.db_path}  ({'verified' if db_existed else 'created'})")
    print(f"  frozen schema  : {frozen}")
    print(f"  run_id         : {run_id}")
    print(f"  meta written   : {meta_result['written'] or '(none)'}")
    print(f"  meta verified  : {meta_result['verified'] or '(none)'}")
    print(f"  tables ({len(tables)}) : {', '.join(tables)}")
    print(f"  dir tree       :")
    for sub in SUBDIRS:
        print(f"      {cfg.rdb_dir / sub}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
