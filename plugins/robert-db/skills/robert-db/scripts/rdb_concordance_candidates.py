"""
rdb_concordance_candidates.py — Robert Database Framework v1.0 concordance stage.

Two modes:
  propose : cluster related tables across documents -> concordance_candidates.jsonl
            (agent-reviewable; NO DB writes).
  commit  : ingest an agent-reviewed file -> mint cluster_ids, insert
            concordances + concordance_members (idempotent).

CLI:
    python rdb_concordance_candidates.py --config <path> propose
        [--min-size 2] [--kind-hint ...]
    python rdb_concordance_candidates.py --config <path> commit
        --reviewed <file.jsonl>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, open_db, assert_project, RunLedger, next_id, utcnow, die,
    atomic_write_text,
)

SCRIPT_NAME = "rdb_concordance_candidates.py"
SCRIPT_VERSION = "1.0.0"

VALID_KINDS = {"year_series_family", "panel_family", "scenario_family", "topical_group"}
_YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20\d{2})\b")
_VOLNUM_RE = re.compile(
    r"\b(vol(?:ume)?|no|number|part|tom|tome|выпуск|том|часть)\b\.?\s*\.?\s*[ivxlc\d]+",
    re.IGNORECASE)
_DIGIT_RE = re.compile(r"\d+")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WS_RE = re.compile(r"\s+")
_SCENARIO_RE = re.compile(r"\b(dfast|ccar|scenario|stress|baseline|adverse|severely)\b",
                          re.IGNORECASE)


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    t = title.casefold()
    t = _VOLNUM_RE.sub(" ", t)
    t = _YEAR_RE.sub(" ", t)
    t = _DIGIT_RE.sub(" ", t)
    t = _PUNCT_RE.sub(" ", t)
    t = _WS_RE.sub(" ", t).strip()
    return t


def column_fingerprint(con, table_uid: str) -> str:
    rows = con.execute(
        "SELECT col_index, header_en, header_raw FROM columns"
        " WHERE table_uid=? ORDER BY col_index", (table_uid,)).fetchall()
    headers = []
    for r in rows:
        h = r["header_en"] or r["header_raw"] or ""
        headers.append(normalize_title(h))
    blob = "|".join(headers)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra

    def groups(self):
        out = defaultdict(list)
        for x in list(self.parent):
            out[self.find(x)].append(x)
        return list(out.values())


def gather_tables(con):
    rows = con.execute(
        "SELECT x.table_uid, x.doc_id, x.title_en, x.title_raw, d.year"
        " FROM xtables x JOIN documents d ON d.doc_id = x.doc_id"
        " WHERE x.is_marker_file = 0").fetchall()
    out = []
    for r in rows:
        title = r["title_en"] or r["title_raw"]
        # taxonomy/category terms for this table.
        terms = con.execute(
            "SELECT t.label FROM table_taxonomy tt"
            " JOIN taxonomy_terms t ON t.term_id = tt.term_id"
            " WHERE tt.table_uid=?", (r["table_uid"],)).fetchall()
        cats = frozenset(t["label"] for t in terms)
        out.append({
            "table_uid": r["table_uid"],
            "doc_id": r["doc_id"],
            "title": title,
            "title_raw": r["title_raw"] or r["title_en"] or "",
            "year": r["year"],
            "norm": normalize_title(title),
            "fp": column_fingerprint(con, r["table_uid"]),
            "cats": cats,
        })
    return out


def infer_kind(members: list) -> str:
    years = [m["year"] for m in members if m["year"] is not None]
    distinct_years = sorted(set(years))
    if any(_SCENARIO_RE.search(m["title"] or "") for m in members):
        return "scenario_family"
    if len(distinct_years) >= 2 and len(distinct_years) == len(years):
        return "year_series_family"
    return "topical_group"


def modal_label(members: list) -> str:
    c = Counter(m["title_raw"] for m in members if m["title_raw"])
    if c:
        return c.most_common(1)[0][0]
    return members[0]["title_raw"] or members[0]["table_uid"]


def run_propose(cfg: Config, con, min_size: int, kind_hints: list) -> int:
    tables = gather_tables(con)
    by_uid = {t["table_uid"]: t for t in tables}

    # Group keys: normalized_title, and (fingerprint + shared category).
    title_groups = defaultdict(list)
    fp_cat_groups = defaultdict(list)
    for t in tables:
        if t["norm"]:
            title_groups[("title", t["norm"])].append(t["table_uid"])
        # fingerprint + each shared category term forms a key.
        if t["cats"]:
            for cat in t["cats"]:
                fp_cat_groups[("fpcat", t["fp"], cat)].append(t["table_uid"])
        else:
            fp_cat_groups[("fp", t["fp"])].append(t["table_uid"])

    # Union-find merge: groups sharing >=2 tables get merged.
    uf = UnionFind()
    for t in tables:
        uf.find(t["table_uid"])  # register

    all_groups = [g for g in title_groups.values() if len(g) >= 2]
    all_groups += [g for g in fp_cat_groups.values() if len(g) >= 2]

    # Merge tables within each group; then merge groups sharing >=2 members
    # is achieved implicitly by unioning all members of every group.
    # To honor "groups sharing >=2 tables", we first union within groups,
    # then detect cross-group overlaps of >=2 and union those group anchors.
    group_sets = [set(g) for g in all_groups]
    for g in group_sets:
        members = list(g)
        for m in members[1:]:
            uf.union(members[0], m)
    # Cross-group >=2 overlap merge.
    for i in range(len(group_sets)):
        for j in range(i + 1, len(group_sets)):
            if len(group_sets[i] & group_sets[j]) >= 2:
                a = next(iter(group_sets[i]))
                b = next(iter(group_sets[j]))
                uf.union(a, b)

    # Only keep union-find clusters whose members actually appeared in some
    # multi-member group (avoid singletons that were only 'registered').
    grouped_uids = set()
    for g in group_sets:
        grouped_uids |= g

    clusters = []
    for grp in uf.groups():
        grp = [u for u in grp if u in grouped_uids]
        if not grp:
            continue
        members = [by_uid[u] for u in grp]
        docs = {m["doc_id"] for m in members}
        if len(members) < min_size or len(docs) < 2:
            continue
        clusters.append(members)

    # Build candidate records.
    candidates = []
    size_hist = Counter()
    kind_hist = Counter()
    for idx, members in enumerate(sorted(clusters, key=lambda m: -len(m)), start=1):
        members_sorted = sorted(
            members, key=lambda m: (m["year"] if m["year"] is not None else 9999,
                                    m["table_uid"]))
        kind = infer_kind(members_sorted)
        if kind_hints and kind not in kind_hints and len(kind_hints) == 1:
            kind = kind_hints[0]
        # normalized key = modal normalized title.
        nk = Counter(m["norm"] for m in members_sorted if m["norm"])
        normalized_key = nk.most_common(1)[0][0] if nk else ""
        candidates.append({
            "candidate_id": f"CAND-{idx:04d}",
            "proposed_kind": kind,
            "normalized_key": normalized_key,
            "member": [{"table_uid": m["table_uid"], "doc_id": m["doc_id"],
                        "title": m["title"], "year": m["year"]}
                       for m in members_sorted],
            "proposed_label": modal_label(members_sorted),
            "proposed_ordering": "year",
        })
        size_hist[len(members_sorted)] += 1
        kind_hist[kind] += 1

    out_path = cfg.enrich_dir / "concordance_candidates.jsonl"
    text = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in candidates)
    atomic_write_text(out_path, text)

    print(f"rdb_concordance_candidates [propose]")
    print(f"  candidate clusters : {len(candidates)} -> {out_path}")
    print("  by size:")
    for size in sorted(size_hist):
        print(f"    size {size}: {size_hist[size]}")
    print("  by kind:")
    for kind, cnt in kind_hist.most_common():
        print(f"    {kind}: {cnt}")
    return 0


def run_commit(cfg: Config, con, reviewed_path: Path) -> int:
    if not reviewed_path.is_file():
        die(f"reviewed file not found: {reviewed_path}")

    ledger = RunLedger(con, cfg, stage="organize",
                       script_name=SCRIPT_NAME, script_version=SCRIPT_VERSION,
                       mode="commit")

    n_accept = 0
    n_reject = 0
    n_skip_dup = 0
    n_split = 0

    for line_no, raw in enumerate(
            reviewed_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        rec = json.loads(raw)
        action = rec.get("action", "reject")
        if action == "reject":
            n_reject += 1
            continue
        if action == "split":
            # A split record is expected to have been pre-expanded by the agent
            # into separate accept records; a raw 'split' is informational.
            n_split += 1
            continue
        if action != "accept":
            die(f"line {line_no}: invalid action {action!r}", code=1)

        members = rec.get("members") or rec.get("member") or []
        member_uids = []
        for m in members:
            uid = m["table_uid"] if isinstance(m, dict) else m
            member_uids.append(uid)
        if not member_uids:
            die(f"line {line_no}: accept with no members", code=1)

        # Validate kind.
        kind = rec.get("kind")
        if kind not in VALID_KINDS:
            die(f"line {line_no}: invalid kind {kind!r}", code=1)

        # Idempotency: skip if an existing cluster has the exact member-set.
        target_set = frozenset(member_uids)
        existing = con.execute("SELECT cluster_id FROM concordances").fetchall()
        dup = False
        for ex in existing:
            ex_members = frozenset(
                r["table_uid"] for r in con.execute(
                    "SELECT table_uid FROM concordance_members WHERE cluster_id=?",
                    (ex["cluster_id"],)).fetchall())
            if ex_members == target_set:
                dup = True
                break
        if dup:
            n_skip_dup += 1
            continue

        cluster_id = next_id(con, "concordances", "cluster_id",
                             f"{cfg.project_code}-K-", 4)
        curated_by = rec.get("curated_by") or "agent_confirmed"
        label = rec.get("label") or "(unlabeled)"
        con.execute(
            "INSERT INTO concordances (cluster_id, label, description, kind,"
            " method, curated_by, created_at) VALUES (?,?,?,?,?,?,?)",
            (cluster_id, label, rec.get("description"), kind,
             "hybrid", curated_by, utcnow()))
        for m in members:
            if isinstance(m, dict):
                uid = m["table_uid"]
                ordering = m.get("ordering_key")
                note = m.get("member_note")
            else:
                uid, ordering, note = m, None, None
            con.execute(
                "INSERT INTO concordance_members"
                " (cluster_id, table_uid, ordering_key, member_note)"
                " VALUES (?,?,?,?)", (cluster_id, uid, ordering, note))
        n_accept += 1

    con.commit()
    ledger.n_processed = n_accept
    ledger.finish(notes=f"accepted={n_accept} rejected={n_reject} "
                        f"dup_skipped={n_skip_dup} split={n_split}")

    print(f"rdb_concordance_candidates [commit]")
    print(f"  accepted     : {n_accept}")
    print(f"  rejected     : {n_reject}")
    print(f"  dup_skipped  : {n_skip_dup}")
    print(f"  split (info) : {n_split}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robert DB concordance candidates")
    ap.add_argument("--config", required=True)
    sub = ap.add_subparsers(dest="mode", required=True)

    p_prop = sub.add_parser("propose")
    p_prop.add_argument("--min-size", type=int, default=2)
    p_prop.add_argument("--kind-hint", nargs="*", default=[])

    p_commit = sub.add_parser("commit")
    p_commit.add_argument("--reviewed", required=True)

    args = ap.parse_args(argv)

    try:
        cfg = Config(args.config)
    except Exception as e:
        die(f"config error: {e}")
    con = open_db(cfg)
    assert_project(con, cfg)

    if args.mode == "propose":
        rc = run_propose(cfg, con, args.min_size, args.kind_hint)
    else:
        rc = run_commit(cfg, con, Path(args.reviewed))
    con.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
