"""
rdb_audit.py — Robert Database Framework v1.0 audit gate.

Runs a fixed battery of integrity / honesty / publish-readiness checks against
robertdb.sqlite and writes a machine report (audit/AUDIT_REPORT.json) plus a
readable report (audit/AUDIT_REPORT.md). Config-driven, project-agnostic by
contract: nothing here references a project by name.

Checks (A1..A10) each yield {check_id, status PASS|WARN|FAIL, detail, counts}.
Overall is FAIL if ANY check is FAIL. A9 may WRITE DUPLICATE_CONTENT_HASH flags
(idempotently). Everything else is read-only.

CLI:
    python rdb_audit.py --config <path> [--gate]

Exit 0 on overall PASS (WARNs allowed), 1 on overall FAIL. RunLedger stage='audit'.
Idempotent: re-running yields the same report and the same flag set.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, FRAMEWORK_VERSION, SCHEMA_VERSION, RunLedger,
    OBS_STATUS_VOCAB, PAGE_BASIS_VOCAB, TRANSCRIPTION_VOCAB,
    add_flag, assert_project, atomic_write_text, content_digest, get_meta, open_db,
    load_build_state, save_build_state, sha256_file, utcnow,
)

SCRIPT_NAME = "rdb_audit.py"
SCRIPT_VERSION = "1.0.0"

# Core metadata fields whose basis every published table must carry (A4 / A8).
CORE_BASIS_FIELDS = ("title_raw", "page", "units", "footnotes")

# Enum vocabularies the schema constrains (used by A5; schema CHECKs already bar
# bad writes, but the audit reports them defensively and catches legacy data).
PARSE_STATUS_VOCAB = {"ok", "ragged", "empty", "marker_no_tables", "unparseable"}
GRADE_VOCAB = {"A", "B", "C", "D"}
TIER_VOCAB = {"A", "B", "C"}
ENRICH_STATUS_VOCAB = {"pending", "mechanical_only", "enriched", "skipped"}
VERIFICATION_VOCAB = {"unverified", "spot_checked_ok", "spot_checked_issue", "human_verified"}
SEVERITY_VOCAB = {"info", "warn", "error"}

PUBLISHABLE_PARSE = ("ok", "ragged")


# ---------------------------------------------------------------------------
# Result helper
# ---------------------------------------------------------------------------

class Check:
    def __init__(self, check_id: str, title: str):
        self.check_id = check_id
        self.title = title
        self.status = "PASS"
        self.detail = ""
        self.counts: dict = {}

    def set(self, status: str, detail: str, **counts):
        # Severity ladder: FAIL > WARN > PASS. Never downgrade.
        order = {"PASS": 0, "WARN": 1, "FAIL": 2}
        if order[status] >= order[self.status]:
            self.status = status
        self.detail = detail
        if counts:
            self.counts.update(counts)
        return self

    def to_dict(self) -> dict:
        return {"check_id": self.check_id, "title": self.title, "status": self.status,
                "detail": self.detail, "counts": self.counts}


def _publishable_uids(con) -> list[str]:
    rows = con.execute(
        "SELECT table_uid FROM xtables "
        "WHERE is_marker_file=0 AND parse_status IN (?,?) ORDER BY table_uid",
        PUBLISHABLE_PARSE).fetchall()
    return [r["table_uid"] for r in rows]


def _tier_a_policy(cfg: Config) -> tuple[set, set]:
    """Return (category_set, campaign_set) that map to enrichment tier A per config."""
    tiers = cfg.raw.get("tiers", {})
    cats, camps = set(), set()
    for entry in tiers.get("A", []) or []:
        if isinstance(entry, str) and entry.startswith("campaign:"):
            camps.add(entry.split(":", 1)[1])
        else:
            cats.add(entry)
    return cats, camps


def _is_tier_a(cfg: Config, category_raw, campaign, enrichment_tier) -> bool:
    """A table is Tier A if its stored enrichment_tier=='A', or (fallback) its
    document category/campaign matches the config tier-A policy."""
    if enrichment_tier == "A":
        return True
    cats, camps = _tier_a_policy(cfg)
    if category_raw is not None and category_raw in cats:
        return True
    if campaign is not None and campaign in camps:
        return True
    return False


# ---------------------------------------------------------------------------
# A1 — referential integrity
# ---------------------------------------------------------------------------

def check_a1(con) -> Check:
    c = Check("A1", "Referential integrity")
    problems = []

    orphans = con.execute(
        "SELECT COUNT(*) AS n FROM xtables x "
        "LEFT JOIN documents d ON d.doc_id=x.doc_id WHERE d.doc_id IS NULL").fetchone()["n"]
    if orphans:
        problems.append(f"{orphans} xtables row(s) reference a missing document")

    child_tables = ("field_provenance", "columns", "table_taxonomy",
                    "concordance_members", "quality_flags")
    child_orphans = {}
    for t in child_tables:
        # quality_flags.table_uid is nullable (doc-level flags) -> only check non-null.
        n = con.execute(
            f"SELECT COUNT(*) AS n FROM {t} c "
            f"LEFT JOIN xtables x ON x.table_uid=c.table_uid "
            f"WHERE c.table_uid IS NOT NULL AND x.table_uid IS NULL").fetchone()["n"]
        if n:
            child_orphans[t] = n
            problems.append(f"{n} {t} row(s) reference a missing table_uid")

    # taxonomy parents must resolve
    bad_parents = con.execute(
        "SELECT COUNT(*) AS n FROM taxonomy_terms t "
        "WHERE t.parent_term_id IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM taxonomy_terms p WHERE p.term_id=t.parent_term_id)").fetchone()["n"]
    if bad_parents:
        problems.append(f"{bad_parents} taxonomy term(s) have an unresolvable parent")

    # concordance_members.cluster_id and table_taxonomy.term_id must resolve too
    bad_clusters = con.execute(
        "SELECT COUNT(*) AS n FROM concordance_members m "
        "WHERE NOT EXISTS (SELECT 1 FROM concordances c WHERE c.cluster_id=m.cluster_id)"
    ).fetchone()["n"]
    if bad_clusters:
        problems.append(f"{bad_clusters} concordance member(s) reference a missing cluster")
    bad_terms = con.execute(
        "SELECT COUNT(*) AS n FROM table_taxonomy tt "
        "WHERE NOT EXISTS (SELECT 1 FROM taxonomy_terms t WHERE t.term_id=tt.term_id)"
    ).fetchone()["n"]
    if bad_terms:
        problems.append(f"{bad_terms} table_taxonomy row(s) reference a missing term")

    c.counts = {"xtable_doc_orphans": orphans, "child_orphans": child_orphans,
                "taxonomy_bad_parents": bad_parents,
                "concordance_bad_clusters": bad_clusters,
                "table_taxonomy_bad_terms": bad_terms}
    if problems:
        c.set("FAIL", "; ".join(problems))
    else:
        c.set("PASS", "all foreign keys resolve")
    return c


# ---------------------------------------------------------------------------
# A2 — meta sanity
# ---------------------------------------------------------------------------

def check_a2(con, cfg: Config) -> Check:
    c = Check("A2", "Meta sanity")
    required = ("schema_version", "framework_version", "project", "project_code", "created_at")
    present = {k: get_meta(con, k) for k in required}
    missing = [k for k, v in present.items() if v is None]
    problems = []
    if missing:
        problems.append(f"missing meta keys: {missing}")
    if present.get("project_code") not in (None, cfg.project_code):
        problems.append(
            f"meta.project_code={present.get('project_code')!r} != config {cfg.project_code!r}")
    sv = present.get("schema_version")
    if sv is not None and sv != SCHEMA_VERSION:
        problems.append(f"schema_version {sv!r} unknown (expected {SCHEMA_VERSION!r})")
    fw = present.get("framework_version")
    if fw is not None and fw != FRAMEWORK_VERSION:
        problems.append(f"framework_version {fw!r} != {FRAMEWORK_VERSION!r}")

    c.counts = {"meta": present}
    if problems:
        c.set("FAIL", "; ".join(problems))
    else:
        c.set("PASS", "meta keys present and consistent with config")
    return c


# ---------------------------------------------------------------------------
# A3 — ID discipline
# ---------------------------------------------------------------------------

def check_a3(con, cfg: Config) -> Check:
    c = Check("A3", "ID discipline")
    pj = re.escape(cfg.project_code)
    uid_re = re.compile(rf"^{pj}-T-\d{{6}}$")
    cluster_re = re.compile(rf"^{pj}-K-\d{{4}}$")
    term_re = re.compile(rf"^{pj}-X-\d{{4}}$")
    problems = []

    uids = [r["table_uid"] for r in con.execute(
        "SELECT table_uid FROM xtables ORDER BY table_uid").fetchall()]
    bad_uids = [u for u in uids if not uid_re.match(u or "")]
    # PRIMARY KEY already bars duplicates; surface defensively.
    dup_uids = len(uids) - len(set(uids))
    if bad_uids:
        problems.append(f"{len(bad_uids)} table_uid(s) violate ^{cfg.project_code}-T-NNNNNN$")
    if dup_uids:
        problems.append(f"{dup_uids} duplicate table_uid(s)")

    clusters = [r["cluster_id"] for r in con.execute(
        "SELECT cluster_id FROM concordances").fetchall()]
    bad_clusters = [k for k in clusters if not cluster_re.match(k or "")]
    if bad_clusters:
        problems.append(f"{len(bad_clusters)} cluster_id(s) violate ^{cfg.project_code}-K-NNNN$")

    terms = [r["term_id"] for r in con.execute(
        "SELECT term_id FROM taxonomy_terms").fetchall()]
    bad_terms = [t for t in terms if not term_re.match(t or "")]
    if bad_terms:
        problems.append(f"{len(bad_terms)} term_id(s) violate ^{cfg.project_code}-X-NNNN$")

    c.counts = {"n_tables": len(uids), "bad_table_uids": bad_uids[:10],
                "duplicate_table_uids": dup_uids,
                "bad_cluster_ids": bad_clusters[:10], "bad_term_ids": bad_terms[:10]}
    if problems:
        c.set("FAIL", "; ".join(problems))
    else:
        c.set("PASS", "all IDs well-formed and unique")
    return c


# ---------------------------------------------------------------------------
# A4 — basis coverage (HONESTY CONTRACT)
# ---------------------------------------------------------------------------

def check_a4(con, cfg: Config, publishable: set) -> Check:
    c = Check("A4", "Basis coverage (honesty contract)")
    # basis values present in DB must be in vocabulary
    from rdb_lib import BASIS_VOCAB
    bad_basis = con.execute(
        "SELECT COUNT(*) AS n FROM field_provenance WHERE basis NOT IN ({})".format(
            ",".join("?" * len(BASIS_VOCAB))), tuple(BASIS_VOCAB)).fetchone()["n"]

    # per-table presence of a field_provenance row for each core field
    prov = {}
    for r in con.execute(
            "SELECT table_uid, field_name FROM field_provenance "
            "WHERE field_name IN (?,?,?,?)", CORE_BASIS_FIELDS).fetchall():
        prov.setdefault(r["table_uid"], set()).add(r["field_name"])

    non_marker = [r["table_uid"] for r in con.execute(
        "SELECT table_uid FROM xtables WHERE is_marker_file=0").fetchall()]

    missing_pub = []   # published tables lacking a core basis -> FAIL
    missing_other = 0  # non-marker non-published tables lacking a core basis -> WARN
    for uid in non_marker:
        have = prov.get(uid, set())
        if not set(CORE_BASIS_FIELDS).issubset(have):
            if uid in publishable:
                missing_pub.append(uid)
            else:
                missing_other += 1

    c.counts = {"non_marker_tables": len(non_marker),
                "publishable_missing_core_basis": len(missing_pub),
                "publishable_missing_sample": missing_pub[:10],
                "other_missing_core_basis": missing_other,
                "basis_out_of_vocab": bad_basis,
                "core_fields": list(CORE_BASIS_FIELDS)}
    if bad_basis:
        c.set("FAIL", f"{bad_basis} field_provenance row(s) carry an out-of-vocabulary basis")
    if missing_pub:
        c.set("FAIL", f"{len(missing_pub)} publishable table(s) lack core-field basis "
                      f"({', '.join(CORE_BASIS_FIELDS)})")
    elif missing_other:
        c.set("WARN", f"{missing_other} non-published table(s) lack core-field basis "
                      f"(not publish-bound)")
    else:
        if c.status == "PASS":
            c.set("PASS", "every non-marker table carries basis for all core fields")
    return c


# ---------------------------------------------------------------------------
# A5 — vocabulary compliance
# ---------------------------------------------------------------------------

def check_a5(con, cfg: Config) -> Check:
    c = Check("A5", "Vocabulary compliance")
    problems = []

    # flag_code subset of config flag_vocabulary
    flag_codes = [r["flag_code"] for r in con.execute(
        "SELECT DISTINCT flag_code FROM quality_flags").fetchall()]
    bad_flags = sorted(set(flag_codes) - cfg.flag_vocabulary)
    if bad_flags:
        problems.append(f"flag_code(s) outside config vocabulary: {bad_flags}")

    bad_sev = [r["severity"] for r in con.execute(
        "SELECT DISTINCT severity FROM quality_flags").fetchall() if r["severity"] not in SEVERITY_VOCAB]
    if bad_sev:
        problems.append(f"bad severity value(s): {bad_sev}")

    enum_checks = [
        ("xtables", "parse_status", PARSE_STATUS_VOCAB, False),
        ("xtables", "page_basis", PAGE_BASIS_VOCAB, True),
        ("xtables", "transcription_status", TRANSCRIPTION_VOCAB, True),
        ("xtables", "obs_status", OBS_STATUS_VOCAB, True),
        ("xtables", "quality_grade", GRADE_VOCAB, True),
        ("xtables", "enrichment_tier", TIER_VOCAB, True),
        ("xtables", "enrichment_status", ENRICH_STATUS_VOCAB, False),
        ("xtables", "verification_status", VERIFICATION_VOCAB, False),
    ]
    enum_violations = {}
    for table, col, vocab, nullable in enum_checks:
        rows = con.execute(
            f"SELECT DISTINCT {col} AS v FROM {table}").fetchall()
        bad = []
        for r in rows:
            v = r["v"]
            if v is None:
                if not nullable:
                    bad.append("NULL")
                continue
            if v not in vocab:
                bad.append(v)
        if bad:
            enum_violations[f"{table}.{col}"] = bad
            problems.append(f"{table}.{col} out-of-range: {bad}")

    c.counts = {"bad_flag_codes": bad_flags, "bad_severities": bad_sev,
                "enum_violations": enum_violations}
    if problems:
        c.set("FAIL", "; ".join(problems))
    else:
        c.set("PASS", "flags and enums within vocabulary")
    return c


# ---------------------------------------------------------------------------
# A6 — count reconciliation
# ---------------------------------------------------------------------------

def check_a6(con) -> Check:
    c = Check("A6", "Count reconciliation (found vs reported)")
    # n_tables_found per document = count of non-marker xtables
    found = {r["doc_id"]: r["n"] for r in con.execute(
        "SELECT doc_id, COUNT(*) AS n FROM xtables WHERE is_marker_file=0 "
        "GROUP BY doc_id").fetchall()}
    docs = con.execute(
        "SELECT doc_id, n_tables_reported FROM documents").fetchall()

    considered = 0
    mismatches = []
    for d in docs:
        rep = d["n_tables_reported"]
        if rep is None:
            continue  # exclude NULL reported
        considered += 1
        f = found.get(d["doc_id"], 0)
        if int(rep) != f:
            mismatches.append({"doc_id": d["doc_id"], "reported": int(rep), "found": f})

    pct = (len(mismatches) / considered * 100.0) if considered else 0.0
    c.counts = {"docs_with_reported": considered, "mismatches": len(mismatches),
                "mismatch_pct": round(pct, 1), "mismatch_sample": mismatches[:10]}
    if considered == 0:
        c.set("PASS", "no documents carry n_tables_reported; nothing to reconcile")
    elif pct > 20.0:
        c.set("FAIL", f"{pct:.1f}% of documents mismatch reported table count (>20%)")
    elif pct > 5.0:
        c.set("WARN", f"{pct:.1f}% of documents mismatch reported table count (>5%)")
    else:
        c.set("PASS", f"{pct:.1f}% mismatch (within 5% tolerance)")
    return c


# ---------------------------------------------------------------------------
# A7 — quality completeness
# ---------------------------------------------------------------------------

def check_a7(con, cfg: Config) -> Check:
    c = Check("A7", "Quality completeness")
    missing = con.execute(
        "SELECT COUNT(*) AS n FROM xtables WHERE is_marker_file=0 "
        "AND (confidence_score IS NULL OR quality_grade IS NULL)").fetchone()["n"]
    sample = [r["table_uid"] for r in con.execute(
        "SELECT table_uid FROM xtables WHERE is_marker_file=0 "
        "AND (confidence_score IS NULL OR quality_grade IS NULL) "
        "ORDER BY table_uid LIMIT 10").fetchall()]

    # campaign weights cover all campaigns present
    weights = cfg.raw.get("quality", {}).get("campaign_weights", {})
    campaigns = [r["campaign"] for r in con.execute(
        "SELECT DISTINCT campaign FROM documents WHERE campaign IS NOT NULL").fetchall()]
    uncovered = sorted(set(campaigns) - set(weights.keys()))

    c.counts = {"missing_quality": missing, "missing_sample": sample,
                "campaigns_present": sorted(campaigns),
                "campaigns_without_weight": uncovered}
    if missing:
        c.set("FAIL", f"{missing} non-marker table(s) lack confidence_score/grade "
                      f"(run rdb_quality.py)")
    if uncovered:
        c.set("WARN", f"campaign(s) without configured weight: {uncovered}")
    if c.status == "PASS":
        c.set("PASS", "every non-marker table scored; all campaigns weighted")
    return c


# ---------------------------------------------------------------------------
# A8 — publish-readiness (gate only)
# ---------------------------------------------------------------------------

def check_a8(con, cfg: Config) -> Check:
    c = Check("A8", "Publish-readiness")
    rows = con.execute(
        "SELECT x.table_uid, x.quality_grade, x.enrichment_tier, x.enrichment_status, "
        "x.verification_status, d.pdf_md5, d.category_raw, d.campaign "
        "FROM xtables x JOIN documents d ON d.doc_id=x.doc_id "
        "WHERE x.is_marker_file=0 AND x.parse_status IN (?,?)",
        PUBLISHABLE_PARSE).fetchall()
    n_pub = len(rows)

    # core-field basis presence
    prov = {}
    for r in con.execute(
            "SELECT table_uid, field_name FROM field_provenance "
            "WHERE field_name IN (?,?,?,?)", CORE_BASIS_FIELDS).fetchall():
        prov.setdefault(r["table_uid"], set()).add(r["field_name"])

    no_grade, bad_md5, no_basis = [], [], []
    tier_a_total = 0
    tier_a_pending = []
    tier_a_verified = 0
    pub_verified = 0
    for r in rows:
        uid = r["table_uid"]
        if r["quality_grade"] is None:
            no_grade.append(uid)
        # pdf_md5: value or literal 'NOT_CAPTURED'; NULL is FAIL
        if r["pdf_md5"] is None:
            bad_md5.append(uid)
        if not set(CORE_BASIS_FIELDS).issubset(prov.get(uid, set())):
            no_basis.append(uid)
        if r["verification_status"] != "unverified":
            pub_verified += 1
        if _is_tier_a(cfg, r["category_raw"], r["campaign"], r["enrichment_tier"]):
            tier_a_total += 1
            if r["enrichment_status"] not in ("enriched", "skipped"):
                tier_a_pending.append(uid)
            if r["verification_status"] != "unverified":
                tier_a_verified += 1

    problems = []
    if no_grade:
        problems.append(f"{len(no_grade)} publishable table(s) without a grade")
    if bad_md5:
        problems.append(f"{len(bad_md5)} publishable table(s) on a document with NULL pdf_md5")
    if no_basis:
        problems.append(f"{len(no_basis)} publishable table(s) lacking core-field basis")
    if tier_a_pending:
        problems.append(f"{len(tier_a_pending)} Tier A table(s) still enrichment-pending")

    # spot-check coverage thresholds
    tier_a_cov = (tier_a_verified / tier_a_total) if tier_a_total else 1.0
    pub_cov = (pub_verified / n_pub) if n_pub else 1.0
    cov_fail = []
    if tier_a_total and tier_a_cov < 0.03:
        cov_fail.append(f"Tier A spot-check coverage {tier_a_cov*100:.1f}% < 3%")
    if n_pub and pub_cov < 0.01:
        cov_fail.append(f"publishable spot-check coverage {pub_cov*100:.1f}% < 1%")

    c.counts = {
        "publishable": n_pub,
        "without_grade": len(no_grade), "without_grade_sample": no_grade[:10],
        "null_pdf_md5": len(bad_md5), "null_pdf_md5_sample": bad_md5[:10],
        "without_core_basis": len(no_basis), "without_core_basis_sample": no_basis[:10],
        "tier_a_total": tier_a_total, "tier_a_pending": len(tier_a_pending),
        "tier_a_pending_sample": tier_a_pending[:10],
        "tier_a_verified": tier_a_verified, "tier_a_coverage_pct": round(tier_a_cov * 100, 1),
        "publishable_verified": pub_verified, "publishable_coverage_pct": round(pub_cov * 100, 1),
    }
    if problems:
        c.set("FAIL", "; ".join(problems))
    if cov_fail:
        # coverage is FAIL only under --gate; caller decides. We mark FAIL here and
        # the gate logic respects it; in non-gate runs A8 is not even computed.
        c.set("FAIL", "; ".join(cov_fail))
    if c.status == "PASS":
        c.set("PASS", f"{n_pub} publishable table(s) ready "
                      f"(Tier A cov {tier_a_cov*100:.1f}%, all-pub cov {pub_cov*100:.1f}%)")
    return c


def check_a8_warn_coverage(con, cfg: Config) -> Check:
    """Non-gate variant: same as A8 but spot-check coverage shortfalls are WARN
    (not FAIL), per spec ('else WARN otherwise'). Hard publishability problems
    (grade/md5/basis/tier-A-pending) are reported as informational WARN here,
    since they only HARD-gate under --gate."""
    full = check_a8(con, cfg)
    # Re-grade: coverage and readiness problems become WARN in non-gate mode.
    c = Check("A8", "Publish-readiness (advisory; run with --gate to enforce)")
    c.counts = full.counts
    if full.status == "FAIL":
        c.set("WARN", "advisory: " + (full.detail or "publish-readiness issues present "
                                                     "(would FAIL under --gate)"))
    else:
        c.set("PASS", full.detail)
    return c


# ---------------------------------------------------------------------------
# A9 — duplicate content
# ---------------------------------------------------------------------------

def check_a9(con, cfg: Config, run_id: str) -> Check:
    c = Check("A9", "Duplicate content hashes")
    dup_rows = con.execute(
        "SELECT content_sha256, COUNT(*) AS n, GROUP_CONCAT(table_uid, '|') AS uids "
        "FROM xtables WHERE content_sha256 IS NOT NULL AND content_sha256 != '' "
        "AND is_marker_file=0 "
        "GROUP BY content_sha256 HAVING COUNT(*) > 1 ORDER BY content_sha256").fetchall()

    groups = []
    flagged = 0
    for r in dup_rows:
        uids = sorted(r["uids"].split("|"))
        groups.append({"content_sha256": r["content_sha256"], "n": r["n"], "table_uids": uids})
        for uid in uids:
            # idempotent: only add the flag if not already present for this table
            existing = con.execute(
                "SELECT 1 FROM quality_flags WHERE flag_code='DUPLICATE_CONTENT_HASH' "
                "AND table_uid=? LIMIT 1", (uid,)).fetchone()
            if existing is None:
                add_flag(con, cfg, flag_code="DUPLICATE_CONTENT_HASH", severity="info",
                         table_uid=uid, run_id=run_id,
                         detail=f"content_sha256={r['content_sha256'][:16]}… shared by {r['n']} tables")
                flagged += 1

    c.counts = {"duplicate_groups": len(groups), "flags_written": flagged,
                "groups_sample": groups[:10]}
    # informational: duplicates are not a failure, just flagged.
    c.set("PASS" if not groups else "WARN",
          "no duplicate content hashes" if not groups
          else f"{len(groups)} duplicate-content group(s) flagged")
    return c


# ---------------------------------------------------------------------------
# A10 — view freshness
# ---------------------------------------------------------------------------

def check_a10(con, cfg: Config, this_run_id: str) -> Check:
    """View freshness. DB_MANIFEST.json must exist and reflect the DB as of the
    last CONTENT-mutating run.

    A live raw-file-hash comparison is self-defeating here on two counts: (1) the
    audit itself writes a runs-ledger row (and A9 flags), and (2) the DB runs in WAL
    mode, so a checkpoint reorders pages and the raw sha of robertdb.sqlite changes
    with ZERO logical change. We therefore judge freshness by run-ledger timing — the
    manifest is fresh if it was generated at-or-after the last run that mutated content
    (any stage except audit/views/publish) — and report TWO comparisons as context: a
    stable, WAL-invariant `content_digest_match` (the meaningful signal) and the legacy
    raw-file `hash_match_live` (advisory only; expected to be false on a live WAL DB)."""
    c = Check("A10", "View freshness")
    manifest_path = cfg.views_dir / "DB_MANIFEST.json"
    if not manifest_path.exists():
        c.counts = {"manifest": str(manifest_path), "exists": False}
        c.set("WARN", "DB_MANIFEST.json missing — run rdb_views.py")
        return c
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as e:
        c.counts = {"exists": True, "parse_error": str(e)}
        c.set("WARN", f"DB_MANIFEST.json unreadable ({e}) — run rdb_views.py")
        return c

    man_gen = manifest.get("generated_at")
    # last content-mutating run. Exclude audit + views (never mutate content) AND
    # publish (a publish run recorded after a views regen does not mutate DB content;
    # counting it spuriously flipped A10 to WARN). Also exclude this very audit run.
    last_mut = con.execute(
        "SELECT MAX(COALESCE(ended_at, started_at)) AS t FROM runs "
        "WHERE stage NOT IN ('audit','views','publish') AND run_id != ?",
        (this_run_id,)).fetchone()["t"]

    # Stable content signal: a WAL-invariant digest over (table_uid, content_sha256)
    # + row counts. This is the signal to trust — it is true iff the manifest was
    # generated from the same harvested content that is live now.
    live_digest = content_digest(con)
    man_digest = manifest.get("content_digest")  # None on manifests predating this field
    content_digest_match = (man_digest is not None and man_digest == live_digest)

    # Legacy raw-file hash comparison (advisory only). Commit our own pending writes
    # first, then checkpoint so the .sqlite file is canonical; tolerate a busy
    # checkpoint (it only degrades this advisory hash, never the verdict).
    con.commit()
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.OperationalError:
        pass
    cur_sha = sha256_file(cfg.db_path)
    man_sha = manifest.get("generated_from_db_sha256")

    fresh = (last_mut is None) or (man_gen is not None and man_gen >= last_mut)
    c.counts = {"manifest_generated_at": man_gen, "last_content_mutation": last_mut,
                "manifest_content_digest": man_digest, "live_content_digest": live_digest,
                "content_digest_match": content_digest_match,
                "manifest_db_sha256": man_sha, "current_db_sha256": cur_sha,
                "hash_match_live": man_sha == cur_sha,
                "hash_match_live_note": "advisory only - always false on a live WAL DB "
                                        "(page reordering); use content_digest_match",
                "fresh": fresh}
    if fresh:
        c.set("PASS", "views reflect the latest content mutation")
    else:
        c.set("WARN", "views stale — run rdb_views.py")
    return c


# ---------------------------------------------------------------------------
# Report writers
# ---------------------------------------------------------------------------

def write_reports(cfg: Config, con, checks: list[Check], gate: bool, overall: str) -> None:
    report = {
        "framework_version": FRAMEWORK_VERSION,
        "schema_version": SCHEMA_VERSION,
        "project": get_meta(con, "project") or cfg.project,
        "project_code": cfg.project_code,
        "generated_at": utcnow(),
        "gate": gate,
        "overall": overall,
        "checks": [c.to_dict() for c in checks],
    }
    atomic_write_text(cfg.audit_dir / "AUDIT_REPORT.json",
                      json.dumps(report, indent=2, ensure_ascii=False) + "\n")

    L = []
    a = L.append
    a(f"# Audit Report — {report['project']} ({cfg.project_code})")
    a("")
    a(f"- **Framework:** {FRAMEWORK_VERSION}")
    a(f"- **Generated:** {report['generated_at']}")
    a(f"- **Gate mode:** {'ON (--gate)' if gate else 'off'}")
    a(f"- **Overall:** **{overall}**")
    a("")
    a("| check | status | detail |")
    a("|---|---|---|")
    for c in checks:
        a(f"| {c.check_id} {c.title} | **{c.status}** | {_md_escape(c.detail)} |")
    a("")
    for c in checks:
        a(f"## {c.check_id} — {c.title} — {c.status}")
        a("")
        a(_md_escape(c.detail))
        a("")
        if c.counts:
            a("```json")
            a(json.dumps(c.counts, indent=2, ensure_ascii=False))
            a("```")
        a("")
    atomic_write_text(cfg.audit_dir / "AUDIT_REPORT.md", "\n".join(L) + "\n")


def _md_escape(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robert Database Framework audit gate.")
    ap.add_argument("--config", required=True, help="Path to robertdb_config.json")
    ap.add_argument("--gate", action="store_true",
                    help="Enforce publish-readiness (A8) as a hard gate.")
    args = ap.parse_args(argv)

    try:
        cfg = Config(args.config)
    except Exception as e:
        print(f"ERROR: invalid config: {e}", file=sys.stderr)
        return 2

    try:
        con = open_db(cfg, must_exist=True)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    try:
        assert_project(con, cfg)
        cfg.audit_dir.mkdir(parents=True, exist_ok=True)

        ledger = RunLedger(con, cfg, stage="audit", script_name=SCRIPT_NAME,
                           script_version=SCRIPT_VERSION,
                           mode="gate" if args.gate else "report")

        publishable = set(_publishable_uids(con))

        checks: list[Check] = []
        checks.append(check_a1(con))
        checks.append(check_a2(con, cfg))
        checks.append(check_a3(con, cfg))
        checks.append(check_a4(con, cfg, publishable))
        checks.append(check_a5(con, cfg))
        checks.append(check_a6(con))
        checks.append(check_a7(con, cfg))
        if args.gate:
            checks.append(check_a8(con, cfg))
        else:
            checks.append(check_a8_warn_coverage(con, cfg))
        checks.append(check_a9(con, cfg, ledger.run_id))   # may write flags
        checks.append(check_a10(con, cfg, ledger.run_id))

        con.commit()  # persist A9 flags

        overall = "FAIL" if any(c.status == "FAIL" for c in checks) else "PASS"
        write_reports(cfg, con, checks, args.gate, overall)

        ledger.n_processed = len(checks)
        ledger.n_errors = sum(1 for c in checks if c.status == "FAIL")
        ledger.finish(notes=f"overall={overall} gate={args.gate}")

        state = load_build_state(cfg)
        state.setdefault("stages", {})["audit"] = {
            "status": "done", "run_id": ledger.run_id, "overall": overall, "gate": args.gate}
        save_build_state(cfg, state)
    except Exception as e:
        import traceback
        print(f"ERROR: audit failed: {e}", file=sys.stderr)
        traceback.print_exc()
        try:
            con.close()
        except Exception:
            pass
        return 1
    finally:
        try:
            con.close()
        except Exception:
            pass

    # Console summary
    print("=" * 64)
    print(f"  Robert Database Framework v1.0 — audit ({'GATE' if args.gate else 'report'})")
    print("=" * 64)
    print(f"  project : {cfg.project} ({cfg.project_code})")
    for c in checks:
        print(f"    {c.check_id} {c.status:4s}  {c.title}: {c.detail}")
    print(f"  OVERALL : {overall}")
    print(f"  reports : {cfg.audit_dir / 'AUDIT_REPORT.json'}")
    print(f"            {cfg.audit_dir / 'AUDIT_REPORT.md'}")
    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
