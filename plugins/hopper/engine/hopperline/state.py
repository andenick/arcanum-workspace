"""Hopper Line — crash-safe per-PAGE status (resume backbone).

A single SQLite database per run/root tracks the lifecycle of every page across
the assembly line. Stations advance pages through:

    PENDING -> ASSESSED -> EXTRACTING -> EXTRACTED -> ASSEMBLED -> VALIDATED

with ERROR as a terminal-but-recoverable side state. Transitions are atomic
(one committed statement each) so a crash never leaves a half-written row, and
on restart `reclaim_inflight()` resets any page stuck mid-extraction back to
PENDING so the work is re-attempted rather than lost.

`meta` is an arbitrary JSON blob per page (e.g. the assessor versions, route,
error string) and is merged — never blindly clobbered — on update.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

# Canonical page lifecycle. ERROR is recoverable (it can be reset to PENDING).
STATUSES = (
    "PENDING",
    "ASSESSED",
    "EXTRACTING",
    "EXTRACTED",
    "ASSEMBLED",
    "VALIDATED",
    "ERROR",
)

# State considered "in flight" — owned by a worker that may have died.
INFLIGHT = ("EXTRACTING",)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS page_state (
    doc_id     TEXT NOT NULL,
    page_idx   INTEGER NOT NULL,
    status     TEXT NOT NULL DEFAULT 'PENDING',
    meta       TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (doc_id, page_idx)
);
CREATE INDEX IF NOT EXISTS idx_page_state_status ON page_state(status);
"""


def _now() -> str:
    """UTC ISO-8601 timestamp for the `updated_at` column."""
    return datetime.now(timezone.utc).isoformat()


def init(db_path: str | Path) -> sqlite3.Connection:
    """Create/open the page-state DB at `db_path` and return a live connection.

    Safe to call repeatedly; the schema is created if missing. WAL journaling is
    enabled for crash safety and concurrent readers.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute("PRAGMA synchronous=NORMAL;")
    con.executescript(_SCHEMA)
    con.commit()
    return con


def _coerce(db: str | Path | sqlite3.Connection) -> tuple[sqlite3.Connection, bool]:
    """Accept either a live connection or a path; return (con, owned).

    `owned` is True when this call opened the connection and should close it.
    """
    if isinstance(db, sqlite3.Connection):
        return db, False
    return init(db), True


def upsert_page(
    db: str | Path | sqlite3.Connection,
    doc_id: str,
    page_idx: int,
    status: str,
    meta: dict | None = None,
) -> None:
    """Create or transition a page row to `status`, merging `meta`.

    Atomic: a single INSERT ... ON CONFLICT statement is committed. Existing
    `meta` keys are preserved unless overwritten by the supplied `meta`.
    """
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {STATUSES}")
    con, owned = _coerce(db)
    try:
        # Merge meta on top of any existing meta for this page.
        existing = con.execute(
            "SELECT meta FROM page_state WHERE doc_id = ? AND page_idx = ?",
            (doc_id, page_idx),
        ).fetchone()
        merged: dict = {}
        if existing is not None:
            try:
                merged = json.loads(existing["meta"]) or {}
            except (ValueError, TypeError):
                merged = {}
        if meta:
            merged.update(meta)
        con.execute(
            """
            INSERT INTO page_state (doc_id, page_idx, status, meta, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(doc_id, page_idx) DO UPDATE SET
                status     = excluded.status,
                meta       = excluded.meta,
                updated_at = excluded.updated_at
            """,
            (doc_id, page_idx, status, json.dumps(merged, ensure_ascii=False), _now()),
        )
        con.commit()
    finally:
        if owned:
            con.close()


def set_status(
    db: str | Path | sqlite3.Connection,
    doc_id: str,
    page_idx: int,
    status: str,
) -> None:
    """Transition an existing page to `status` (meta untouched).

    Equivalent to `upsert_page` with no meta, but kept as a distinct verb for
    callers that only advance the lifecycle. Creates the row if absent.
    """
    upsert_page(db, doc_id, page_idx, status, meta=None)


def get_pending(
    db: str | Path | sqlite3.Connection,
    statuses: list[str] | tuple[str, ...] = ("PENDING",),
) -> list[dict]:
    """Return page rows whose status is in `statuses`, oldest-updated first.

    Despite the name this is the generic "give me the work queue for these
    states" query; pass e.g. ``("ASSESSED",)`` to pull pages ready to extract.
    """
    statuses = tuple(statuses)
    if not statuses:
        return []
    for s in statuses:
        if s not in STATUSES:
            raise ValueError(f"unknown status {s!r}")
    con, owned = _coerce(db)
    try:
        placeholders = ",".join("?" for _ in statuses)
        cur = con.execute(
            f"""
            SELECT doc_id, page_idx, status, meta, updated_at
            FROM page_state
            WHERE status IN ({placeholders})
            ORDER BY updated_at ASC, doc_id ASC, page_idx ASC
            """,
            statuses,
        )
        out = []
        for row in cur.fetchall():
            try:
                meta = json.loads(row["meta"]) or {}
            except (ValueError, TypeError):
                meta = {}
            out.append(
                {
                    "doc_id": row["doc_id"],
                    "page_idx": row["page_idx"],
                    "status": row["status"],
                    "meta": meta,
                    "updated_at": row["updated_at"],
                }
            )
        return out
    finally:
        if owned:
            con.close()


def reclaim_inflight(
    db: str | Path | sqlite3.Connection,
    statuses: list[str] | tuple[str, ...] = INFLIGHT,
) -> int:
    """Reset pages stuck in an in-flight status back to PENDING after a crash.

    Returns the number of pages reclaimed. Call this once on startup before
    pulling work so a worker that died mid-EXTRACTING does not orphan pages.
    """
    statuses = tuple(statuses)
    if not statuses:
        return 0
    con, owned = _coerce(db)
    try:
        placeholders = ",".join("?" for _ in statuses)
        cur = con.execute(
            f"""
            UPDATE page_state
            SET status = 'PENDING', updated_at = ?
            WHERE status IN ({placeholders})
            """,
            (_now(), *statuses),
        )
        con.commit()
        return cur.rowcount
    finally:
        if owned:
            con.close()


def summary(db: str | Path | sqlite3.Connection) -> dict[str, int]:
    """Return a count of pages per status (states with zero pages omitted)."""
    con, owned = _coerce(db)
    try:
        cur = con.execute(
            "SELECT status, COUNT(*) AS n FROM page_state GROUP BY status"
        )
        return {row["status"]: row["n"] for row in cur.fetchall()}
    finally:
        if owned:
            con.close()


if __name__ == "__main__":
    import tempfile

    print("[state] smoke test")
    tmp = Path(tempfile.mkdtemp(prefix="hopper_state_"))
    db_file = tmp / "run_state.db"
    print(f"  db = {db_file}")

    con = init(db_file)

    # Seed 4 pages for one doc.
    for i in range(4):
        upsert_page(con, "DOC0001", i, "PENDING", meta={"src": "smoke"})
    assert summary(con) == {"PENDING": 4}, summary(con)

    # Advance two pages along the lifecycle.
    set_status(con, "DOC0001", 0, "ASSESSED")
    set_status(con, "DOC0001", 0, "EXTRACTING")
    set_status(con, "DOC0001", 1, "EXTRACTING")
    assert summary(con) == {"PENDING": 2, "EXTRACTING": 2}, summary(con)

    # meta merge: add a key without clobbering the original.
    upsert_page(con, "DOC0001", 0, "EXTRACTING", meta={"route": "scan"})
    pend = get_pending(con, ("EXTRACTING",))
    meta0 = next(p["meta"] for p in pend if p["page_idx"] == 0)
    assert meta0 == {"src": "smoke", "route": "scan"}, meta0

    # Crash recovery: reclaim in-flight pages back to PENDING.
    reclaimed = reclaim_inflight(con)
    assert reclaimed == 2, reclaimed
    assert summary(con) == {"PENDING": 4}, summary(con)

    # get_pending queue ordering / filtering.
    set_status(con, "DOC0001", 3, "ASSEMBLED")
    ready = get_pending(con, ("PENDING",))
    assert len(ready) == 3, len(ready)
    assert all(p["status"] == "PENDING" for p in ready)

    print(f"  summary       = {summary(con)}")
    print(f"  reclaimed     = {reclaimed}")
    print(f"  pending pages = {[p['page_idx'] for p in ready]}")
    con.close()
    print("[state] OK")
