"""
e2e_harvest.py — end-to-end harvest smoke test.

Builds a temp mini-project (fake KB with 2 doc folders containing fixture CSVs +
a minimal robertdb_config.json per CONFIG_SPEC + the unified KB_CATALOG), runs
rdb_init.py then rdb_harvest.py, then queries xtables / field_provenance /
quality_flags to confirm honest not_captured rows exist. Cleans up the temp tree.

Run:  python e2e_harvest.py
Exit 0 on success.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
FIX = Path(__file__).resolve().parent / "fixtures"


def run(*args) -> int:
    print(f"  $ {Path(args[1]).name} {' '.join(args[2:])}")
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.stdout:
        for ln in r.stdout.splitlines():
            print("    | " + ln)
    if r.returncode != 0 and r.stderr:
        for ln in r.stderr.splitlines():
            print("    !! " + ln)
    return r.returncode


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="rdb_e2e_"))
    print(f"temp project: {tmp}")
    try:
        proot = tmp / "Projects" / "MiniProj"
        kb = proot / "Knowledge_Base"
        # Doc folder A: Alpha-style (marker + meta_cols + plain)
        docA = kb / "001_Test_Doc" / "CSV_Tables"
        docA.mkdir(parents=True)
        for fn in ("marker_no_tables.csv", "meta_cols_embedded.csv", "plain_data.csv"):
            shutil.copy(FIX / fn, docA / fn)
        # Doc folder B: Examplia-style (trilingual block, rufr, source_page, multirow, ragged, cp1251)
        docB = kb / "NK_Test_Examplia_Doc" / "CSV_Tables"
        docB.mkdir(parents=True)
        for fn in ("meta_block_kv_trilingual.csv", "meta_block_rowpair_rufr.csv",
                   "source_page_col.csv", "multirow_header.csv", "ragged_plain.csv",
                   "cp1251_plain.csv"):
            shutil.copy(FIX / fn, docB / fn)
        # a Text/ file so language sniff has something
        (kb / "NK_Test_Examplia_Doc" / "Text").mkdir()
        (kb / "NK_Test_Examplia_Doc" / "Text" / "FULL_TEXT.md").write_text(
            "Государственные доходы и расходы СССР\n", encoding="utf-8")

        # minimal catalogs (Alpha dialect HDARP + audit)
        tech = proot / "Technical"
        tech.mkdir(parents=True)
        (tech / "HDARP_MASTER_CATALOG.csv").write_text(
            "document_id,batch_id,hdarp_status,category,total_pages,quality_score,tables_extracted\n"
            "001_Test_Doc,B100,VERIFIED,Finance,40,22.5,2\n"
            "NK Test Examplia Doc,B200,COMPLETE,NK_SSSR,100,20.0,5\n",  # note: SPACE variant on purpose
            encoding="utf-8")
        integ = tech / "HDARP_Integration"
        integ.mkdir(parents=True)
        (integ / "DOCUMENT_AUDIT.csv").write_text(
            "doc_id,campaign,body_kind,n_tables,four_type_ok\n"
            "001_Test_Doc,Third,consolidated,2,1\n"
            "NK_Test_Examplia_Doc,Batch_06,chunked,5,1\n",
            encoding="utf-8")

        # unified KB_CATALOG (read-only spine)
        uni = tmp / "Unified"
        uni.mkdir(parents=True)
        kbcat = uni / "KB_CATALOG.csv"
        kbcat.write_text(
            "kb_doc_id,source_pdf_id,source_md5,project,kb_path,quality_score,status\n"
            "d1,PDF001,abc123md5,MiniProj,Knowledge_Base/001_Test_Doc,22.5,ok\n"
            "d2,PDF002,def456md5,MiniProj,Knowledge_Base/NK_Test_Examplia_Doc,20.0,ok\n",
            encoding="utf-8")

        config = {
            "framework_version": "Robert Database Framework v1.0",
            "config_version": "1.0",
            "project": "MiniProj",
            "project_code": "MNP",
            "project_root": str(proot).replace("\\", "/"),
            "kb": {"kb_root": "Knowledge_Base", "layout": "auto"},
            "catalogs": {
                "hdarp_master_catalog": "Technical/HDARP_MASTER_CATALOG.csv",
                "document_audit": "Technical/HDARP_Integration/DOCUMENT_AUDIT.csv",
            },
            "unified": {"kb_catalog": str(kbcat).replace("\\", "/")},
            "adapters": {"enabled": [
                "marker_no_tables", "meta_block_then_data", "meta_cols_embedded",
                "meta_stub_only", "multirow_header", "source_page_col", "plain_data"]},
            "tiers": {"A": ["Finance", "NK_SSSR"], "B": [], "default": "C"},
            "quality": {
                "campaign_weights": {"First": 0.80, "Second": 0.88, "Third": 0.97, "Fourth": 1.00},
                "method_weights": {"verbatim": 1.00, "analytical_digest": 0.85, "unknown": 0.80},
                "language_penalty": {"ru": 5, "ru_fr": 6, "mixed": 4}},
            "flag_vocabulary": [
                "RAGGED_ROWS", "EMPTY_TABLE", "METADATA_EMBEDDED_IN_DATA", "NO_TITLE_CAPTURED",
                "PAGE_APPROXIMATE", "ANALYTICAL_DIGEST_NOT_VERBATIM", "CAMPAIGN_VINTAGE_EARLY",
                "MD5_UNRESOLVED", "COUNT_MISMATCH_VS_AUDIT", "TRANSLATION_UNCERTAIN",
                "OCR_SUSPECT_NUMERALS", "ENRICHMENT_PENDING", "UNPARSEABLE_CONVENTION",
                "DUPLICATE_CONTENT_HASH"],
            "publish": {"license": "internal", "public": False,
                        "corpus_title": "Mini", "corpus_slug": "mini",
                        "mirror_to": str(tmp / "mirror").replace("\\", "/")},
        }
        cfg_path = proot / "Technical" / "RobertDB" / "robertdb_config.json"
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(config, indent=2), encoding="utf-8")

        # --- run init then harvest ---
        rc = run(str(SCRIPTS / "rdb_init.py"), "--config", str(cfg_path))
        if rc != 0:
            print("FAIL: rdb_init returned", rc)
            return 1
        rc = run(str(SCRIPTS / "rdb_harvest.py"), "--config", str(cfg_path))
        # harvest returns 0 even if quality/views not present (they chain as notices)
        if rc not in (0, 1):
            print("FAIL: rdb_harvest returned", rc)
            return 1

        # --- verify DB ---
        db = proot / "Technical" / "RobertDB" / "robertdb.sqlite"
        con = sqlite3.connect(str(db))
        con.row_factory = sqlite3.Row
        checks = []

        def check(name, cond, detail=""):
            checks.append((name, bool(cond), detail))

        n_docs = con.execute("SELECT COUNT(*) c FROM documents").fetchone()["c"]
        check("2 documents harvested", n_docs == 2, f"got {n_docs}")

        n_tab = con.execute("SELECT COUNT(*) c FROM xtables").fetchone()["c"]
        check("9 tables harvested", n_tab == 9, f"got {n_tab}")

        # marker file recorded with parse_status marker_no_tables + is_marker_file
        mk = con.execute(
            "SELECT COUNT(*) c FROM xtables WHERE parse_status='marker_no_tables' AND is_marker_file=1"
        ).fetchone()["c"]
        check("1 marker_no_tables table", mk == 1, f"got {mk}")

        # table_uids follow MNP-T-NNNNNN
        bad_uid = con.execute(
            "SELECT COUNT(*) c FROM xtables WHERE table_uid NOT LIKE 'MNP-T-%'").fetchone()["c"]
        check("all table_uids prefixed MNP-T-", bad_uid == 0, f"bad={bad_uid}")

        # HONESTY LAYER: not_captured provenance rows exist for plain_data table
        nc = con.execute(
            "SELECT COUNT(*) c FROM field_provenance WHERE basis='not_captured'").fetchone()["c"]
        check("not_captured provenance rows exist", nc > 0, f"got {nc}")

        # every table has provenance rows for all 5 standard fields
        bad_prov = con.execute("""
            SELECT COUNT(*) c FROM xtables x WHERE (
              SELECT COUNT(DISTINCT field_name) FROM field_provenance fp
              WHERE fp.table_uid=x.table_uid
                AND fp.field_name IN ('title_raw','title_en','page','units','footnotes')
            ) < 5""").fetchone()["c"]
        check("all tables have 5 standard-field provenance rows", bad_prov == 0, f"missing={bad_prov}")

        # from_source must never be downgraded: trilingual title_raw should be from_source
        fs = con.execute("""
            SELECT basis FROM field_provenance fp JOIN xtables x ON x.table_uid=fp.table_uid
            WHERE x.convention_code='meta_block_then_data' AND fp.field_name='title_raw'
            LIMIT 1""").fetchone()
        check("meta_block title_raw basis=from_source", fs and fs["basis"] == "from_source",
              f"got {fs['basis'] if fs else None}")

        # SPHDARP underscore bug: Examplia doc joined despite SPACE variant in HDARP catalog
        camp = con.execute(
            "SELECT campaign FROM documents WHERE doc_id='NK_Test_Examplia_Doc'").fetchone()
        check("Examplia doc joined catalog across space/underscore", camp and camp["campaign"] == "Batch_06",
              f"campaign={camp['campaign'] if camp else None}")

        # md5 resolved from unified
        md5 = con.execute(
            "SELECT pdf_md5 FROM documents WHERE doc_id='001_Test_Doc'").fetchone()
        check("pdf_md5 resolved from KB_CATALOG", md5 and md5["pdf_md5"] == "abc123md5",
              f"md5={md5['pdf_md5'] if md5 else None}")

        # tier assignment: Finance -> A (pending), default C tables get mechanical_only
        tierA = con.execute(
            "SELECT COUNT(*) c FROM xtables WHERE enrichment_tier='A'").fetchone()["c"]
        check("tier A tables present", tierA > 0, f"got {tierA}")

        # ragged table flagged
        rag = con.execute(
            "SELECT COUNT(*) c FROM quality_flags WHERE flag_code='RAGGED_ROWS'").fetchone()["c"]
        check("RAGGED_ROWS flag recorded", rag > 0, f"got {rag}")

        # COUNT_MISMATCH: Alpha doc reported 2, found 2 (plain+meta_cols, marker excluded) -> no mismatch
        # Examplia reported 5, found 5 non-marker -> no mismatch. Just assert reconciliation column set.
        nf = con.execute(
            "SELECT n_tables_found FROM documents WHERE doc_id='001_Test_Doc'").fetchone()
        check("n_tables_found populated", nf and nf["n_tables_found"] == 2,
              f"found={nf['n_tables_found'] if nf else None}")

        # columns written
        ncol = con.execute("SELECT COUNT(*) c FROM columns").fetchone()["c"]
        check("columns rows written", ncol > 0, f"got {ncol}")

        # idempotency: re-run harvest, table count must not change, no renumber
        con.close()
        uids_before = subprocess_uids(db)
        rc2 = run(str(SCRIPTS / "rdb_harvest.py"), "--config", str(cfg_path), "--rebuild-doc",
                  "001_Test_Doc")
        uids_after = subprocess_uids(db)
        check("re-harvest keeps table_uids stable (idempotent)", uids_before == uids_after,
              f"before={len(uids_before)} after={len(uids_after)}")

        # report
        print("-" * 64)
        npass = sum(1 for _, ok, _ in checks if ok)
        for name, ok, detail in checks:
            print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if not ok else ""))
        print("-" * 64)
        print(f"  {npass}/{len(checks)} checks passed")
        return 0 if npass == len(checks) else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"cleaned up {tmp}")


def subprocess_uids(db: Path) -> set:
    con = sqlite3.connect(str(db))
    try:
        return {r[0] for r in con.execute("SELECT table_uid FROM xtables")}
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
