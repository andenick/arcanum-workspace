"""
test_content_digest.py — plain-python test for rdb_lib.content_digest (FIX 1b, 2026-07-15).

No pytest dependency. Run:  python test_content_digest.py
Exit code 0 = all PASS, 1 = at least one FAIL.

content_digest is the WAL-invariant "did the harvested content change?" signal that
A10 view-freshness uses in place of the always-false raw-file hash_match_live. These
tests lock its contract: stable across page reordering (VACUUM/checkpoint), stable
across insertion order, and sensitive to any content change (new table, changed
content_sha256, changed row count).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from rdb_lib import content_digest  # noqa: E402


def _fresh_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE documents (doc_id TEXT PRIMARY KEY)")
    con.execute("CREATE TABLE xtables (table_uid TEXT PRIMARY KEY, content_sha256 TEXT)")
    return con


def _seed(con, tables):
    con.execute("INSERT OR IGNORE INTO documents (doc_id) VALUES ('D1')")
    for uid, sha in tables:
        con.execute("INSERT INTO xtables (table_uid, content_sha256) VALUES (?,?)", (uid, sha))
    con.commit()


def main() -> int:
    fails: list[str] = []

    base = [("PRJ-T-000001", "aaa"), ("PRJ-T-000002", "bbb"), ("PRJ-T-000003", "ccc")]

    # 1. Deterministic for identical content.
    a = _fresh_db(); _seed(a, base)
    d1 = content_digest(a)
    b = _fresh_db(); _seed(b, base)
    if content_digest(b) != d1:
        fails.append("digest not deterministic for identical content")

    # 2. Insertion-order invariant (ORDER BY table_uid).
    c = _fresh_db(); _seed(c, list(reversed(base)))
    if content_digest(c) != d1:
        fails.append("digest changed with insertion order (should be table_uid-ordered)")

    # 3. WAL-style page reordering invariant: a VACUUM rewrites/reorders pages but must
    #    not change the logical digest.
    a.execute("VACUUM"); a.commit()
    if content_digest(a) != d1:
        fails.append("digest changed after VACUUM (must be page-layout invariant)")

    # 4. Sensitive to a changed content_sha256 on a pre-existing table.
    e = _fresh_db(); _seed(e, base)
    e.execute("UPDATE xtables SET content_sha256='zzz' WHERE table_uid='PRJ-T-000002'"); e.commit()
    if content_digest(e) == d1:
        fails.append("digest unchanged after a content_sha256 change (should differ)")

    # 5. Sensitive to an added table.
    f = _fresh_db(); _seed(f, base + [("PRJ-T-000004", "ddd")])
    if content_digest(f) == d1:
        fails.append("digest unchanged after adding a table (should differ)")

    # 6. NULL content_sha256 is tolerated (COALESCE to '') and still deterministic.
    g = _fresh_db(); _seed(g, [("PRJ-T-000001", None)])
    if content_digest(g) != content_digest(g):
        fails.append("digest not stable with a NULL content_sha256")

    print("=" * 64)
    print("  rdb_lib.content_digest tests")
    print("=" * 64)
    if not fails:
        print("  PASS  all content_digest invariants hold (6 checks)")
    else:
        for m in fails:
            print(f"  FAIL  - {m}")
    print("-" * 64)
    print(f"  {'0 failed' if not fails else str(len(fails)) + ' failed'}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
