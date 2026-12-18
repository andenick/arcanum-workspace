"""hopper_integrate.py — /hopper-integrate on-ramp orchestrator (KBIP v1.0, W3).

Chains the four proven KBIP scripts (TAG -> CATALOG -> LEDGERS -> SAFE-PACKAGE) over a finished
Hopper Line v2 (HL2) KB, then prints the robert-side handoff. LAND is assumed already done (a
finished Hopper KB is either on the floor $HOPPER_HOME/Outputs/<doc> — copy into the project KB first —
or already at <project>/Knowledge_Base/, where LAND is a no-op verify).

DRY-RUN IS THE DEFAULT. In --dry-run nothing is tagged, no ledger row is appended, no package is
combined; CATALOG (read-only on the KB, writes only to the project's own Technical/ tree) and the
LEDGERS dry-run run so the report is real. Pass --apply to actually TAG + write ledgers + safe-package.

Stdlib-only. Run with the eval venv + PYTHONUTF8=1:
  python hopper_integrate.py --project example-project --kb-root projects/<project>/Knowledge_Base --dry-run
  python hopper_integrate.py --project example-project --apply [--zip]

Hopper != HDARP: every artifact is tagged read_method=Hopper / process_type=Hopper. GPU-free.
"""
from __future__ import annotations
import argparse
import subprocess
import sys
from pathlib import Path

HOP = Path(__file__).parent
PY = sys.executable  # the venv this script is launched with


def _run(args: list[str], label: str) -> int:
    print(f"\n=== {label} ===")
    print("  $ " + " ".join(str(a) for a in args))
    r = subprocess.run([PY, *[str(a) for a in args]], cwd=str(HOP))
    return r.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="KBIP v1.0 Hopper on-ramp orchestrator")
    ap.add_argument("--project", required=True)
    ap.add_argument("--kb-root", default=None,
                    help="default projects/<project>/Knowledge_Base")
    ap.add_argument("--out", default=None,
                    help="catalog/package out dir; default Projects/<project>/Technical/KBIP_Integration")
    ap.add_argument("--batch", default=None, help="default <PROJECT>_HL2")
    ap.add_argument("--apply", action="store_true", help="actually write (TAG + ledgers + safe-package)")
    ap.add_argument("--dry-run", action="store_true", help="list planned artifacts, write nothing (DEFAULT)")
    ap.add_argument("--zip", action="store_true", help="with --apply: write the dated KB_HOPPER zip")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--only", default=None)
    a = ap.parse_args()

    apply = a.apply and not a.dry_run  # dry-run wins; default (neither flag) = dry-run
    mode = "APPLY" if apply else "DRY-RUN"

    kb = Path(a.kb_root) if a.kb_root else Path(__import__("os").environ.get("HOPPER_PROJECTS_ROOT", "projects")) / a.project / "Knowledge_Base"
    out = Path(a.out) if a.out else Path(__import__("os").environ.get("HOPPER_PROJECTS_ROOT", "projects")) / a.project / "Technical" / "KBIP_Integration"
    batch = a.batch or f"{a.project.upper()}_HL2"
    audit_csv = out / "DOCUMENT_AUDIT.csv"
    # KB path relative to Projects/<project> so ledgers record the real kb_path/output_location
    # (example-project -> "Knowledge_Base"; an example corpus -> "Technical/Knowledge_Base"). Cosmetic; md5 is the join key.
    try:
        kb_rel = kb.resolve().relative_to(Path(__import__("os").environ.get("HOPPER_PROJECTS_ROOT", "projects")) / a.project.resolve()).as_posix()
    except ValueError:
        kb_rel = "Knowledge_Base"

    docs = sorted(d for d in kb.iterdir() if d.is_dir() and d.name.startswith("DOC")) if kb.exists() else []
    print(f"/hopper-integrate {a.project}  [{mode}]")
    print(f"  KB        : {kb}  ({len(docs)} DOC* folders)")
    print(f"  out       : {out}")
    print(f"  batch     : {batch}")
    if not kb.exists():
        print(f"  ERROR: KB root not found: {kb}  (LAND the Hopper Outputs into the project KB first)")
        return 2
    print("  LAND      : verify (docs assumed already in project KB; copy floor Outputs first if not)")

    # 1. TAG — only writes inside the KB (additive). Skipped in dry-run.
    if apply:
        cmd = [HOP / "kbip_backfill.py", kb]
        if a.limit:
            cmd += ["--limit", a.limit]
        if a.only:
            cmd += ["--only", a.only]
        if _run(cmd, "TAG (kbip_backfill.py) — RDB_METADATA + READ_METHOD + manifest + FULL_TEXT header"):
            print("  TAG failed; stopping.")
            return 1
    else:
        print("\n=== TAG (kbip_backfill.py) — DRY-RUN: would write per-doc RDB_METADATA.jsonl, "
              "READ_METHOD.json, manifest.read_method, FULL_TEXT header (nothing written) ===")

    # 2. CATALOG — read-only on KB; writes only to the project's Technical/ tree. Always run (report).
    if _run([HOP / "kbip_catalog.py", kb, out, "--batch", batch],
            "CATALOG (kbip_catalog.py) — KBIP v1.0 DOCUMENT_AUDIT + family"):
        print("  CATALOG failed; stopping.")
        return 1

    # 3. LEDGERS — dry-run by default; --apply appends (backed up, idempotent).
    led = [HOP / "kbip_ledgers.py", audit_csv, "--project", a.project, "--batch", batch, "--kb-rel", kb_rel]
    if apply:
        led.append("--apply")
    if _run(led, f"LEDGERS (kbip_ledgers.py) — {'APPLY' if apply else 'DRY-RUN'}; "
                 "PROCESSING_LOG/KB_CATALOG/PROVENANCE_LEDGER by source_md5"):
        print("  LEDGERS step returned non-zero (see above).")

    # 4. SAFE-PACKAGE — gate + manifest; COMBINE only on PASS. Skipped in dry-run (it would COMBINE).
    if apply:
        sp = [HOP / "kbip_safepackage.py", kb, "--project", a.project]
        if a.zip:
            sp.append("--zip")
        _run(sp, "SAFE-PACKAGE (kbip_safepackage.py) — INTEGRATION_CHECK gate + BACKUP_MANIFEST"
                 + (" + zip" if a.zip else ""))
    else:
        print("\n=== SAFE-PACKAGE (kbip_safepackage.py) — DRY-RUN: would write INTEGRATION_CHECK_{date}.json "
              "gate + BACKUP_MANIFEST.json; COMBINE only on PASS (not run) ===")

    print("\n=== HANDOFF ===")
    print(f"  /kb-integrate-pipeline {a.project} --engine hopper")
    print(f"  robert-db-build {a.project}   (READ_METHOD.json-aware -> process_type=Hopper)")
    if not apply:
        print("\n[DRY-RUN] No tags written, no ledger rows appended, no package combined. "
              "Re-run with --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
