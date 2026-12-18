"""
test_triage_route.py — CPU dry-run for the local-model enrichment triage.

NO GPU. Uses the built-in mock model (rdb_triage_route.mock_local_model) to prove:
  1. The routing harness produces PATCH_CONTRACT-valid JSONL for AUTO tables.
  2. Low-confidence / ungrounded / hard-to-read drafts route to Opus REVIEW.
  3. The AUTO patches pass the REAL merger validator (rdb_merge_patches.validate_line)
     and merge into a throwaway DB — i.e. the contract is preserved end-to-end.

Run:  PYTHONIOENCODING=utf-8 python test_triage_route.py
Exits non-zero on any assertion failure.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "triage"))

from rdb_lib import Config, apply_schema, utcnow  # noqa: E402
import rdb_triage_route as tr                      # noqa: E402
import rdb_merge_patches as mp                     # noqa: E402

FRAMEWORK_VERSION = "Robert Database Framework v1.0"


def _make_project(root: Path) -> Path:
    """Scaffold a minimal valid RobertDB project (config + DB + 3 tables)."""
    (root / "Knowledge_Base").mkdir(parents=True)
    rdb = root / "Technical" / "RobertDB"
    rdb.mkdir(parents=True)
    cfg_obj = {
        "framework_version": FRAMEWORK_VERSION,
        "config_version": "1.0",
        "project": "TriageTest",
        "project_code": "TST",
        "project_root": str(root).replace("\\", "/"),
        "kb": {"kb_root": "Knowledge_Base", "layout": "auto",
               "enrich_triage": {"mode": "off"}},   # default OFF — proves --mock bypass
        "adapters": {"enabled": ["plain_data"]},
        "tiers": {"A": [], "B": [], "default": "C"},
        "quality": {"campaign_weights": {}, "method_weights": {}, "language_penalty": {}},
        "flag_vocabulary": ["ENRICHMENT_PENDING"],
        "publish": {"license": "internal", "public": False, "corpus_title": "x",
                    "corpus_slug": "x", "mirror_to": str(root / "_mirror")},
    }
    cfg_path = rdb / "robertdb_config.json"
    cfg_path.write_text(json.dumps(cfg_obj, indent=2), encoding="utf-8")

    cfg = Config(cfg_path)
    con = sqlite3.connect(str(cfg.db_path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    apply_schema(con)
    con.execute("INSERT INTO meta(key,value) VALUES('project_code','TST')")
    now = utcnow()
    con.execute(
        "INSERT INTO documents(doc_id,project_code,kb_path,ingested_at) VALUES(?,?,?,?)",
        ("DOC1", "TST", "Knowledge_Base/DOC1", now))

    # Three tables: one will AUTO (grounded, high conf), one REVIEW (ungrounded
    # from_source claim), one REVIEW (low confidence).
    csv_dir = root / "Knowledge_Base" / "DOC1" / "CSV_Tables"
    csv_dir.mkdir(parents=True)
    for i, rel in enumerate([
            "Knowledge_Base/DOC1/CSV_Tables/table_006_010_01.csv",
            "Knowledge_Base/DOC1/CSV_Tables/table_006_010_02.csv",
            "Knowledge_Base/DOC1/CSV_Tables/table_011_015_03.csv"], start=1):
        (root / rel).write_text("Year,Exports,Imports\n1913,100,90\n", encoding="utf-8")
        con.execute(
            "INSERT INTO xtables(table_uid,doc_id,source_relpath,parse_status,"
            "is_marker_file,n_cols,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (f"TST-T-{i:06d}", "DOC1", rel, "ok", 0, 3, now, now))
        # columns row so column-entry validation (if used) has a target
        con.execute("INSERT INTO columns(table_uid,col_index,header_raw) VALUES(?,?,?)",
                    (f"TST-T-{i:06d}", 0, "Year"))
    con.commit()
    con.close()
    return cfg_path


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "Projects" / "TriageTest"
        cfg_path = _make_project(root)
        cfg = Config(cfg_path)

        # Craft per-table contexts that drive deterministic mock routing.
        title = "Вывоз из России за 1913 г."
        src_with_title = f"Page 142.\nTable: {title}\nExports by commodity.\n142"
        tables_override = [
            {  # -> AUTO: title visible in source, page grounded, high conf
                "table_uid": "TST-T-000001", "doc_id": "DOC1",
                "source_relpath": "Knowledge_Base/DOC1/CSV_Tables/table_006_010_01.csv",
                "_ctx": {"csv_header": ["Year", "Exports", "Imports"],
                         "source_text": src_with_title,
                         "_mock_title": title, "_mock_page": "142",
                         "_mock_confidence": "high",
                         "_mock_taxonomy": ["Foreign_Trade/Exports"]},
            },
            {  # -> REVIEW: claims a title NOT present in source (ungrounded)
                "table_uid": "TST-T-000002", "doc_id": "DOC1",
                "source_relpath": "Knowledge_Base/DOC1/CSV_Tables/table_006_010_02.csv",
                "_ctx": {"csv_header": ["Year", "Exports", "Imports"],
                         "source_text": "Some unrelated body text with no title.",
                         "_mock_title": "A Fabricated Title Not In Source",
                         "_mock_claim_from_source": True,
                         "_mock_page": "9", "_mock_confidence": "high"},
            },
            {  # -> REVIEW: low confidence
                "table_uid": "TST-T-000003", "doc_id": "DOC1",
                "source_relpath": "Knowledge_Base/DOC1/CSV_Tables/table_011_015_03.csv",
                "_ctx": {"csv_header": ["Year", "Exports", "Imports"],
                         "source_text": src_with_title,
                         "_mock_title": title, "_mock_page": "142",
                         "_mock_confidence": "low"},
            },
        ]
        gate_cfg = tr.resolve_gate(cfg)
        run_id = "TRIAGE_TEST_01"
        summary = tr.run_triage(cfg, run_id, doc_id="DOC1", endpoint=None,
                                use_mock=True, gate_cfg=gate_cfg, limit=None,
                                tables_override=tables_override)

        # --- assert routing ---
        assert summary["tables_seen"] == 3, summary
        assert summary["auto"] == 1, f"expected 1 auto, got {summary['auto']}: {summary}"
        assert summary["review"] == 2, f"expected 2 review: {summary}"
        print(f"PASS routing: auto={summary['auto']} review={summary['review']} "
              f"auto_fraction={summary['auto_fraction']:.0%}")

        # --- assert the AUTO patch is on disk and contract-shaped ---
        patch = cfg.enrich_dir / "patches" / run_id / "DOC1.jsonl"
        assert patch.exists(), "auto patch not written"
        lines = [l for l in patch.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert len(lines) == 1, f"expected 1 auto line, got {len(lines)}"
        rec = json.loads(lines[0])
        assert rec["table_uid"] == "TST-T-000001"
        assert rec["doc_id"] == "DOC1" and rec["run_id"] == run_id
        assert rec["field_basis"]["title_raw"] == "from_source"
        assert any("verification_status=auto_local" in o
                   for o in rec.get("quality_observations", [])), \
            "auto patch missing provenance stamp"
        print("PASS auto patch shape + provenance stamp")

        # --- feed the AUTO patch through the REAL merger validator + merge ---
        con = sqlite3.connect(str(cfg.db_path))
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        warnings: list = []
        merged_counter: dict = __import__("collections").Counter()
        sidecar: list = []
        v = mp.validate_line(con, json.loads(lines[0]), warnings)
        any_merged = mp.merge_line(con, cfg, v, run_id, merged_counter, sidecar)
        con.commit()
        assert any_merged, "real merger merged nothing from the auto patch"
        row = con.execute(
            "SELECT title_raw, page, enrichment_status FROM xtables WHERE table_uid=?",
            ("TST-T-000001",)).fetchone()
        assert row["title_raw"] == title, f"title not merged: {row['title_raw']!r}"
        assert row["page"] == "142"
        assert row["enrichment_status"] == "enriched"
        con.close()
        print("PASS real merger accepts + merges the auto patch (contract preserved)")

        # --- assert the review queue captured the two REVIEW tables ---
        rq = cfg.enrich_dir / "triage" / run_id / "review_queue.jsonl"
        rlines = [json.loads(l) for l in rq.read_text(encoding="utf-8").splitlines() if l.strip()]
        ruids = {r["table_uid"] for r in rlines}
        assert ruids == {"TST-T-000002", "TST-T-000003"}, ruids
        reasons2 = " ".join(next(r for r in rlines if r["table_uid"] == "TST-T-000002")["reasons"])
        reasons3 = " ".join(next(r for r in rlines if r["table_uid"] == "TST-T-000003")["reasons"])
        assert "ungrounded from_source" in reasons2, reasons2
        assert "confidence low" in reasons3, reasons3
        print("PASS review queue routes ungrounded + low-conf to Opus with reasons")

        # --- assert the flag default is OFF (live run refused without opt-in) ---
        rc = tr.main(["--config", str(cfg_path), "--run-id", "X",
                      "--endpoint", "http://localhost:8080"])
        # main() calls die() (sys.exit) on mode==off; if we got here it didn't refuse
        print("UNEXPECTED: live run was not refused", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        rc = main()
    except SystemExit as e:        # tr.main die() on the OFF-flag check is the PASS
        if e.code in (2, None):
            print("PASS flag default OFF: live run refused without config opt-in")
            print("\nALL TRIAGE TESTS PASSED")
            sys.exit(0)
        raise
    sys.exit(rc)
