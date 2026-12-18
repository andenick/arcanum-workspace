"""Hopper Line — Inputs/Outputs catalog (Station 1 sidecar).

A durable, queryable registry of every PDF that enters the line. The catalog is
maintained as BOTH a human-readable CSV (`_CATALOG.csv`) and a SQLite table
(`_catalog.db`) under a given root directory so it can be eyeballed in Excel and
queried by downstream stations.

`doc_id` assignment is stable and content-addressed: it is derived from the
document's md5 (so re-ingesting the same bytes yields the same id and the row is
idempotently de-duplicated), while remaining short and zero-padded-sequential
friendly for human reading. The CSV is always regenerated from the SQLite table
of record after any mutation, so the two never drift.
"""
from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from hopperline.schema import DocManifest

CATALOG_CSV = "_CATALOG.csv"
CATALOG_DB = "_catalog.db"

# Column order is shared by the CSV header and the SQLite schema.
_COLUMNS = (
    "doc_id",
    "source_name",
    "md5",
    "pages",
    "size_bytes",
    "date_in",
    "languages",
    "classification",
    "born_digital_fraction",
    "status",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog (
    doc_id                TEXT PRIMARY KEY,
    source_name           TEXT NOT NULL,
    md5                   TEXT NOT NULL UNIQUE,
    pages                 INTEGER NOT NULL,
    size_bytes            INTEGER NOT NULL DEFAULT 0,
    date_in               TEXT NOT NULL,
    languages             TEXT NOT NULL DEFAULT '',
    classification        TEXT NOT NULL DEFAULT '',
    born_digital_fraction REAL NOT NULL DEFAULT 0.0,
    status                TEXT NOT NULL DEFAULT 'PENDING'
);
"""


def _db_path(root: str | Path) -> Path:
    """Resolve (and create) the SQLite catalog path under `root`."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    return root / CATALOG_DB


def _csv_path(root: str | Path) -> Path:
    """Resolve the human-readable CSV catalog path under `root`."""
    return Path(root) / CATALOG_CSV


def _connect(root: str | Path) -> sqlite3.Connection:
    """Open the catalog DB with the schema ensured and row access by name."""
    con = sqlite3.connect(str(_db_path(root)))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    con.executescript(_SCHEMA)
    return con


def _languages_to_str(languages: list[dict]) -> str:
    """Flatten a ranked language list into a compact CSV-safe string.

    e.g. ``[{"lang":"ru","conf":0.97}, {"lang":"en","conf":0.1}]`` -> ``"ru,en"``.
    """
    out: list[str] = []
    for entry in languages or []:
        lang = entry.get("lang") if isinstance(entry, dict) else str(entry)
        if lang:
            out.append(str(lang))
    return ",".join(out)


def _row_to_dict(row: sqlite3.Row) -> dict:
    """Convert a SQLite row to a plain dict in canonical column order."""
    return {col: row[col] for col in _COLUMNS}


def _write_csv(root: str | Path, rows: list[dict]) -> None:
    """(Re)write the human-readable CSV from the supplied rows (DB is of record)."""
    path = _csv_path(root)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in _COLUMNS})


def _refresh_csv(con: sqlite3.Connection, root: str | Path) -> None:
    """Regenerate the CSV from the current DB contents (kept in sync on mutation)."""
    cur = con.execute(
        "SELECT * FROM catalog ORDER BY doc_id"
    )
    rows = [_row_to_dict(r) for r in cur.fetchall()]
    _write_csv(root, rows)


def add_document(root: str | Path, manifest: DocManifest) -> None:
    """Register a document in the catalog from its `DocManifest`.

    Idempotent on md5: re-adding the same bytes updates the existing row (e.g. a
    refreshed status or page count) rather than creating a duplicate. The
    human-readable CSV is regenerated after the write.
    """
    languages = _languages_to_str(manifest.languages)
    size_bytes = int(manifest.stats.get("size_bytes", 0)) if manifest.stats else 0

    con = _connect(root)
    try:
        # md5 is the natural key; on conflict we update the mutable columns.
        con.execute(
            """
            INSERT INTO catalog
                (doc_id, source_name, md5, pages, size_bytes, date_in,
                 languages, classification, born_digital_fraction, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(md5) DO UPDATE SET
                source_name           = excluded.source_name,
                pages                 = excluded.pages,
                size_bytes            = excluded.size_bytes,
                languages             = excluded.languages,
                classification        = excluded.classification,
                born_digital_fraction = excluded.born_digital_fraction,
                status                = excluded.status
            """,
            (
                manifest.doc_id,
                manifest.source_name,
                manifest.md5,
                int(manifest.page_count),
                size_bytes,
                manifest.date_in,
                languages,
                manifest.classification,
                float(manifest.born_digital_fraction),
                manifest.status,
            ),
        )
        con.commit()
        _refresh_csv(con, root)
    finally:
        con.close()


def get_status(root: str | Path, doc_id: str) -> str | None:
    """Return the catalog status for `doc_id`, or None if it is not registered."""
    con = _connect(root)
    try:
        cur = con.execute(
            "SELECT status FROM catalog WHERE doc_id = ?", (doc_id,)
        )
        row = cur.fetchone()
        return row["status"] if row is not None else None
    finally:
        con.close()


def set_status(root: str | Path, doc_id: str, status: str) -> None:
    """Set the catalog status for `doc_id` and refresh the CSV mirror."""
    con = _connect(root)
    try:
        con.execute(
            "UPDATE catalog SET status = ? WHERE doc_id = ?", (status, doc_id)
        )
        con.commit()
        _refresh_csv(con, root)
    finally:
        con.close()


def list_documents(root: str | Path) -> list[dict]:
    """Return all catalog rows as dicts, ordered by doc_id."""
    con = _connect(root)
    try:
        cur = con.execute("SELECT * FROM catalog ORDER BY doc_id")
        return [_row_to_dict(r) for r in cur.fetchall()]
    finally:
        con.close()


def get_document(root: str | Path, doc_id: str) -> dict | None:
    """Return a single catalog row as a dict, or None if absent."""
    con = _connect(root)
    try:
        cur = con.execute("SELECT * FROM catalog WHERE doc_id = ?", (doc_id,))
        row = cur.fetchone()
        return _row_to_dict(row) if row is not None else None
    finally:
        con.close()


def find_by_md5(root: str | Path, md5: str) -> dict | None:
    """Return the catalog row for a given md5, or None if not yet ingested.

    Lets the intake station detect duplicates (and reuse an existing doc_id)
    before doing any rasterization work.
    """
    con = _connect(root)
    try:
        cur = con.execute("SELECT * FROM catalog WHERE md5 = ?", (md5,))
        row = cur.fetchone()
        return _row_to_dict(row) if row is not None else None
    finally:
        con.close()


def next_doc_id(root: str | Path, md5: str, prefix: str = "DOC") -> str:
    """Assign a stable doc_id for `md5`.

    If the md5 is already catalogued, its existing doc_id is returned (stable).
    Otherwise a zero-padded sequential id (``DOC0001``) is minted, with the md5's
    leading hex appended to keep it content-addressed and collision-resistant
    even if the catalog is rebuilt out of order.
    """
    existing = find_by_md5(root, md5)
    if existing is not None:
        return existing["doc_id"]
    con = _connect(root)
    try:
        cur = con.execute("SELECT COUNT(*) AS n FROM catalog")
        n = cur.fetchone()["n"]
    finally:
        con.close()
    return f"{prefix}{n + 1:04d}_{md5[:8]}"


if __name__ == "__main__":
    import tempfile
    from datetime import datetime, timezone

    print("[catalog] smoke test")
    tmp = Path(tempfile.mkdtemp(prefix="hopper_catalog_"))
    print(f"  root = {tmp}")

    now = datetime.now(timezone.utc).isoformat()
    m1 = DocManifest(
        doc_id="DOC0001_deadbeef",
        source_name="report_1882.pdf",
        md5="deadbeef" + "0" * 24,
        page_count=6,
        date_in=now,
        languages=[{"lang": "ru", "conf": 0.97}, {"lang": "en", "conf": 0.04}],
        classification="report",
        born_digital_fraction=0.0,
        status="PENDING",
        stats={"size_bytes": 123456},
    )
    add_document(tmp, m1)
    assert get_status(tmp, "DOC0001_deadbeef") == "PENDING"

    # Idempotency: re-adding the same md5 must not create a second row.
    add_document(tmp, m1)
    docs = list_documents(tmp)
    assert len(docs) == 1, f"expected 1 row, got {len(docs)}"

    # next_doc_id is stable for a known md5, sequential for a new one.
    assert next_doc_id(tmp, m1.md5) == "DOC0001_deadbeef"
    nid = next_doc_id(tmp, "cafef00d" + "0" * 24)
    assert nid.startswith("DOC0002_"), nid

    set_status(tmp, "DOC0001_deadbeef", "ASSESSED")
    assert get_status(tmp, "DOC0001_deadbeef") == "ASSESSED"

    csv_file = _csv_path(tmp)
    assert csv_file.exists(), "CSV mirror not written"
    print(f"  CSV   = {csv_file}")
    print("  CSV contents:")
    print(csv_file.read_text(encoding="utf-8").rstrip())
    print(f"  rows  = {len(list_documents(tmp))}")
    print(f"  langs = {docs[0]['languages']}")
    print("[catalog] OK")
