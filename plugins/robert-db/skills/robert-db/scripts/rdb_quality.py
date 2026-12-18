"""
rdb_quality.py — Robert Database Framework v1.0 quality stage.

Deterministic per-table confidence_score (0-100) + quality_grade and
transcription_status derivation. Config-driven, project-agnostic.

CLI:
    python rdb_quality.py --config <path> [--recompute-all]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, open_db, assert_project, RunLedger, add_flag, utcnow, die,
)

SCRIPT_NAME = "rdb_quality.py"
SCRIPT_VERSION = "1.0.0"

GRADE_A, GRADE_B, GRADE_C = 85, 70, 50


def grade_for(score: float | None) -> str | None:
    if score is None:
        return None
    if score >= GRADE_A:
        return "A"
    if score >= GRADE_B:
        return "B"
    if score >= GRADE_C:
        return "C"
    return "D"


def flag_exists(con, flag_code: str, table_uid: str | None = None,
                doc_id: str | None = None) -> bool:
    if table_uid is not None:
        row = con.execute(
            "SELECT 1 FROM quality_flags WHERE flag_code=? AND table_uid=? LIMIT 1",
            (flag_code, table_uid)).fetchone()
    else:
        row = con.execute(
            "SELECT 1 FROM quality_flags WHERE flag_code=? AND doc_id=? LIMIT 1",
            (flag_code, doc_id)).fetchone()
    return row is not None


def histogram(con) -> dict:
    h = {"A": 0, "B": 0, "C": 0, "D": 0, "NULL": 0}
    for row in con.execute(
            "SELECT quality_grade AS g, COUNT(*) AS n FROM xtables GROUP BY quality_grade"):
        key = row["g"] if row["g"] in ("A", "B", "C", "D") else "NULL"
        h[key] += row["n"]
    return h


def print_hist(label: str, h: dict) -> None:
    print(f"  {label:8s} A={h['A']} B={h['B']} C={h['C']} D={h['D']} NULL={h['NULL']}")


def compute_score(cfg: Config, con, row, run_id: str,
                  doc_early_flagged: set) -> tuple[float, list[str]]:
    """Return (score, notes). Side effects: may add doc/table flags."""
    q = cfg.raw["quality"]
    campaign_weights = q.get("campaign_weights", {})
    method_weights = q.get("method_weights", {})
    language_penalty = q.get("language_penalty", {})
    notes: list[str] = []

    parse_status = row["parse_status"]
    table_uid = row["table_uid"]
    doc_id = row["doc_id"]

    # Unparseable => fixed score 10.
    if parse_status == "unparseable":
        return 10.0, ["parse_status=unparseable -> fixed 10"]

    score = 60.0

    # Doc component.
    dqs = row["doc_quality_score"]
    if dqs is not None:
        score += (float(dqs) / 27.0) * 20.0
    else:
        score += 8.0
        notes.append("doc_quality_score absent (+8)")

    # Campaign multiplier (lookup by documents.campaign).
    campaign = row["campaign"]
    if campaign is not None and campaign in campaign_weights:
        score *= float(campaign_weights[campaign])
    else:
        score *= 0.85
        # Info flag once per doc.
        if doc_id not in doc_early_flagged and not flag_exists(
                con, "CAMPAIGN_VINTAGE_EARLY", doc_id=doc_id):
            add_flag(con, cfg, flag_code="CAMPAIGN_VINTAGE_EARLY", severity="info",
                     doc_id=doc_id, run_id=run_id,
                     detail=f"unknown campaign {campaign!r}; applied default 0.85 weight")
        doc_early_flagged.add(doc_id)
        notes.append(f"unknown campaign {campaign!r} (x0.85)")

    # Method multiplier.
    method = row["extraction_method"] or "unknown"
    mw = method_weights.get(method)
    if mw is None:
        mw = method_weights.get("unknown", 0.80)
        notes.append(f"method {method!r} not in weights (used unknown)")
    score *= float(mw)

    # Language penalty.
    lang = row["language_profile"]
    if lang is not None and lang in language_penalty:
        score -= float(language_penalty[lang])

    # Parse penalties.
    if parse_status == "ragged":
        score -= 15.0
    elif parse_status == "empty":
        score -= 40.0

    # four_type_ok == 0 => -5.
    if row["four_type_ok"] == 0:
        score -= 5.0

    # Doc-level HDARP validation bonus: the batch passed an Opus validator pass.
    if (row["hdarp_status"] or "").upper().startswith("VERIFIED"):
        score += 8.0

    # Empirical Data Bonus
    if row["obs_status"] == 'A' and row["transcription_status"] in ('H', 'V'):
        score += 20.0
        notes.append("empirical data & high-fidelity (+20)")

    # Verification adjustments.
    vs = row["verification_status"]
    if vs == "spot_checked_ok":
        score += 10.0
    elif vs == "human_verified":
        score += 15.0
    elif vs == "spot_checked_issue":
        score -= 25.0

    # Clamp.
    score = max(0.0, min(100.0, score))
    return score, notes


def derive_transcription(row, grade: str | None) -> str | None:
    """Return transcription_status to set, or None to leave unchanged.

    'V' (verified vs source) only for human_verified / spot_checked_ok.
    spot_checked_issue -> 'L'. Else grade A/B -> 'H', C/D -> 'L'.
    Never overwrite a non-NULL existing value.
    """
    if row["transcription_status"] is not None:
        return None
    vs = row["verification_status"]
    if vs in ("human_verified", "spot_checked_ok"):
        return "V"
    if vs == "spot_checked_issue":
        return "L"
    if grade in ("A", "B"):
        return "H"
    if grade in ("C", "D"):
        return "L"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robert DB quality stage")
    ap.add_argument("--config", required=True)
    ap.add_argument("--recompute-all", action="store_true")
    args = ap.parse_args(argv)

    try:
        cfg = Config(args.config)
    except Exception as e:  # contract violation -> non-zero exit
        die(f"config error: {e}")
    con = open_db(cfg)
    assert_project(con, cfg)

    ledger = RunLedger(con, cfg, stage="quality",
                       script_name=SCRIPT_NAME, script_version=SCRIPT_VERSION,
                       mode="recompute_all" if args.recompute_all else "incremental")

    # Last quality run boundary (the run before the one we just opened).
    last_run = con.execute(
        "SELECT started_at FROM runs WHERE stage='quality' AND run_id != ?"
        " ORDER BY started_at DESC LIMIT 1", (ledger.run_id,)).fetchone()
    last_quality_at = last_run["started_at"] if last_run else None

    before = histogram(con)

    # Select rows to (re)compute.
    rows = con.execute(
        "SELECT x.table_uid, x.doc_id, x.parse_status, x.is_marker_file,"
        " x.transcription_status, x.verification_status, x.extraction_method,"
        " x.campaign, x.updated_at, x.obs_status,"
        " d.doc_quality_score, d.language_profile, d.campaign AS doc_campaign,"
        " d.four_type_ok AS four_type_ok, d.hdarp_status AS hdarp_status"
        " FROM xtables x JOIN documents d ON d.doc_id = x.doc_id").fetchall()

    doc_early_flagged: set = set()
    n = 0
    for row in rows:
        # Prefer the document campaign for the multiplier lookup.
        # xtables.campaign mirrors it but documents.campaign is canonical.
        r = dict(row)
        r["campaign"] = row["doc_campaign"]

        # Incremental gating.
        if not args.recompute_all and last_quality_at is not None:
            if row["updated_at"] is None or row["updated_at"] <= last_quality_at:
                continue

        table_uid = row["table_uid"]

        # Marker files: grade NULL, score left as-is (no scoring).
        if row["is_marker_file"] == 1:
            con.execute(
                "UPDATE xtables SET quality_grade=NULL, updated_at=? WHERE table_uid=?",
                (utcnow(), table_uid))
            n += 1
            continue

        score, _notes = compute_score(cfg, con, _Row(r), ledger.run_id, doc_early_flagged)
        grade = grade_for(score)

        # Analytical-digest info flag (idempotent per table).
        if (row["extraction_method"] == "analytical_digest"
                and not flag_exists(con, "ANALYTICAL_DIGEST_NOT_VERBATIM",
                                    table_uid=table_uid)):
            add_flag(con, cfg, flag_code="ANALYTICAL_DIGEST_NOT_VERBATIM",
                     severity="info", table_uid=table_uid, run_id=ledger.run_id,
                     detail="extraction_method=analytical_digest (not verbatim)")

        # Transcription status derivation (never overwrite non-NULL).
        new_ts = derive_transcription(_Row(r), grade)
        if new_ts is not None:
            con.execute(
                "UPDATE xtables SET confidence_score=?, quality_grade=?,"
                " transcription_status=?, updated_at=? WHERE table_uid=?",
                (round(score, 2), grade, new_ts, utcnow(), table_uid))
        else:
            con.execute(
                "UPDATE xtables SET confidence_score=?, quality_grade=?,"
                " updated_at=? WHERE table_uid=?",
                (round(score, 2), grade, utcnow(), table_uid))
        n += 1

    con.commit()
    after = histogram(con)
    ledger.n_processed = n
    ledger.finish(notes=f"recomputed {n} tables")

    print(f"rdb_quality: processed {n} table(s) "
          f"({'recompute-all' if args.recompute_all else 'incremental'})")
    print("Grade histogram:")
    print_hist("before", before)
    print_hist("after", after)
    con.close()
    return 0


class _Row:
    """Lightweight attribute/index accessor over a dict so compute_score and
    derive_transcription can use row['x'] uniformly for sqlite3.Row and dict."""

    def __init__(self, d: dict):
        self._d = d

    def __getitem__(self, k):
        return self._d.get(k)


if __name__ == "__main__":
    sys.exit(main())
