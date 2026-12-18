"""Protected-consumer preservation check (C14 and C20 of the family cycle).

Recomputes the sha256 of every file in the C1 baseline manifest (and of every FAMILY.json
`protected_consumers[]` entry that carries a `path` + `sha256`) and FAILs on any change or absence.
Value changes to a protected arm are a defect, not a finding: a family that proves a protected arm
wrong registers a divergence and routes it, never repairs in place.

Path separators are normalised before comparison (a baseline manifest written with backslashes
once read FAIL on that alone).

    check_preservation.py --root <project> --manifest <F>/evidence/FILE_MANIFEST.csv \
        [--family <F>/spec/FAMILY.json] [--only-protected] --out <F>/verification/integration/PRESERVATION_CHECKS.json
Manifest columns: a path column (`path`, `relative_path` or `file`) and `sha256`.
Exit codes: 0 all unchanged · 1 changed/missing · 2 usage error
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fc_common import jwrite_bytes, project_root, resolve, sha_file  # noqa: E402

PATH_COLUMNS = ("path", "relative_path", "file")


def norm(raw: str) -> str:
    return raw.strip().replace("\\", "/")


def load_manifest(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return {}
    col = next((c for c in PATH_COLUMNS if c in rows[0]), None)
    if col is None or "sha256" not in rows[0]:
        raise ValueError(f"{path.name}: needs a path column {PATH_COLUMNS} and sha256")
    return {norm(r[col]): r["sha256"].strip() for r in rows if r.get(col)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="check_preservation.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=None, help="project root (default: cwd)")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--family", default=None)
    ap.add_argument("--only-protected", action="store_true",
                    help="check only FAMILY.json protected_consumers (ignore --manifest)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    root = project_root(a.root)
    expected: dict[str, str] = {}
    try:
        if a.manifest and not a.only_protected:
            expected.update(load_manifest(resolve(root, a.manifest)))
        if a.family:
            family = json.loads(resolve(root, a.family).read_text(encoding="utf-8-sig"))
            for pc in family.get("protected_consumers", []):
                if pc.get("path") and pc.get("sha256"):
                    expected[norm(pc["path"])] = pc["sha256"]
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL check_preservation: {exc}", file=sys.stderr)
        return 2
    if not expected:
        print("FAIL check_preservation: nothing to check (empty manifest and no hashed protected consumer)",
              file=sys.stderr)
        return 2
    changed, missing = [], []
    for rel_path, want in sorted(expected.items()):
        got = sha_file(resolve(root, rel_path))
        if not got:
            missing.append(rel_path)
        elif got != want:
            changed.append({"path": rel_path, "expected": want, "observed": got})
    unchanged = len(expected) - len(changed) - len(missing)
    report = {"checked": len(expected), "unchanged": unchanged, "changed": changed, "missing": missing,
              "verdict": "PASS" if not changed and not missing else "FAIL",
              "gate_line": f"preserved={unchanged}/{len(expected)}"}
    jwrite_bytes(resolve(root, a.out), (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(json.dumps({k: report[k] for k in ("verdict", "gate_line")}))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
