"""
rdb_retier.py — re-apply the config tier policy to existing xtables rows.

Used when config.tiers changes after harvest (tier promotion/demotion). Honors the
framework invariant: rows with enrichment_status='enriched' are never demoted, and
enrichment_status moves pending<->mechanical_only to track the new tier.

Usage: python rdb_retier.py --config <robertdb_config.json>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rdb_lib import Config, open_db, assert_project, RunLedger, utcnow  # noqa: E402

SCRIPT_NAME = "rdb_retier.py"
SCRIPT_VERSION = "1.0.0"

TIER_ORDER = {"A": 3, "B": 2, "C": 1}


def tier_for(category: str | None, campaign: str | None, tiers: dict) -> str:
    for tier in ("A", "B"):
        rules = tiers.get(tier, [])
        if category is not None and category in rules:
            return tier
        if campaign is not None and f"campaign:{campaign}" in rules:
            return tier
    return tiers.get("default", "C")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    args = ap.parse_args()

    cfg = Config(args.config)
    con = open_db(cfg)
    assert_project(con, cfg)
    ledger = RunLedger(con, cfg, stage="harvest", script_name=SCRIPT_NAME,
                       script_version=SCRIPT_VERSION, mode="retier")

    tiers = cfg.raw["tiers"]
    changed = {"promoted": 0, "demoted": 0, "unchanged": 0, "protected": 0}
    rows = con.execute(
        "SELECT x.table_uid, x.enrichment_tier, x.enrichment_status,"
        " d.category_raw, d.campaign"
        " FROM xtables x JOIN documents d ON d.doc_id = x.doc_id").fetchall()
    now = utcnow()
    for r in rows:
        new = tier_for(r["category_raw"], r["campaign"], tiers)
        old = r["enrichment_tier"]
        if new == old:
            changed["unchanged"] += 1
            continue
        demotion = old is not None and TIER_ORDER.get(new, 0) < TIER_ORDER.get(old, 0)
        if demotion and r["enrichment_status"] == "enriched":
            changed["protected"] += 1
            continue
        # status follows the new tier unless already enriched/skipped
        status = r["enrichment_status"]
        if status in ("pending", "mechanical_only"):
            status = "pending" if new in ("A", "B") else "mechanical_only"
        con.execute(
            "UPDATE xtables SET enrichment_tier=?, enrichment_status=?, updated_at=?"
            " WHERE table_uid=?", (new, status, now, r["table_uid"]))
        changed["promoted" if not demotion else "demoted"] += 1
    con.commit()
    ledger.n_processed = len(rows)
    ledger.finish(notes=str(changed))

    print(f"rdb_retier: {changed}")
    print("tier histogram:",
          dict(con.execute("SELECT COALESCE(enrichment_tier,'-'), COUNT(*)"
                           " FROM xtables GROUP BY 1").fetchall()))
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
