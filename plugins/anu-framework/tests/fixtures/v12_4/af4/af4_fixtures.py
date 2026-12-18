"""Synthetic fixtures for the workstream 4 family-cycle tests (invented values; no project data).

`make_project(root)` writes a miniature project: one module registry with three series (wide,
long, a declared period that disagrees with the finite span), planted chopped variants, two
synthetic pinned sources, a generic FAMILY.json (anchor_sources[], spec_flag, free module name)
and three producers (one accepting --spec, one not, one hiding an undeclared read).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

FAM_REL = "Technical/REBUILD/SYNFAM"
RIGHTS = "synthetic test fixture (invented values)"


def _w(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


PRODUCER_SPEC = ('import argparse\nap = argparse.ArgumentParser()\nap.add_argument("--spec")\n'
                 'ap.add_argument("--output")\nap.parse_args()\n')
PRODUCER_NOSPEC = ('import argparse, csv\nfrom pathlib import Path\nap = argparse.ArgumentParser()\n'
                   'ap.add_argument("--output", required=True)\na = ap.parse_args()\n'
                   'src = Path(__file__).resolve().parents[1] / "sources" / "probes" / "series.csv"\n'
                   'rows = list(csv.DictReader(src.open(encoding="utf-8", newline="")))\n'
                   'Path(a.output).parent.mkdir(parents=True, exist_ok=True)\n'
                   'Path(a.output).write_text("year,value\\n" + "".join(f"{r[\'year\']},{r[\'value\']}\\n" for r in rows), '
                   'encoding="utf-8")\n')
PRODUCER_LEAKY = ('import argparse\nfrom pathlib import Path\nap = argparse.ArgumentParser()\n'
                  'ap.add_argument("--output", required=True)\na = ap.parse_args()\n'
                  'fam = Path(__file__).resolve().parents[1]\n'
                  '(fam / "sources" / "probes" / "series.csv").read_text(encoding="utf-8")\n'
                  'try:\n    (fam.parents[2] / "Technical" / "MODX" / "series_registry.json").read_text(encoding="utf-8")\n'
                  'except OSError:\n    pass\nPath(a.output).parent.mkdir(parents=True, exist_ok=True)\n'
                  'Path(a.output).write_text("x\\n", encoding="utf-8")\n')


def family(sources: list[dict], stages: list[dict] | None = None) -> dict:
    return {
        "family_id": "SYNFAM", "display_name": "Synthetic test family", "plan": "Technical/docs/PLAN.md",
        "item_row": "ROW-1", "campaign_root": FAM_REL, "snapshot_prefix": "synfam",
        "module_targets": ["MODX"],
        "series_cohort": {"S101": ["S101-A", "S101-EXT"], "S103": ["S103-A"]},
        "protected_consumers": [{"id": "S103-A", "kind": "arm", "path": "Technical/MODX/chopped/S103.csv"}],
        "registry_id_pattern": "^CMP-SYN-[0-9]{3}$",
        "candidate_classes": [
            {"class_id": "BASE", "year_set": [2001, 2003], "year_set_is_range": True,
             "definition": {"concept": "level", "numerator": "SRC_CSV", "denominator": "SRC_FRED",
                            "role": "primary", "era": "base", "unit": "ratio", "source_ids": "SRC_CSV",
                            "rights": "synthetic", "admissibility": "admitted", "reason": "declared"},
             "candidates": [{"candidate_id": "SY-A"}, {"candidate_id": "SY-B"}]}],
        "definition_dimensions": ["concept", "numerator", "denominator"],
        "diagnostic_years": [2001, 2003], "era_boundaries": [{"era": "base", "first_year": 2001, "last_year": 2003}],
        "seam_years": [2003],
        "anchor_sources": [{"anchor_set_id": "PRINTED_T1", "kind": "printed_table", "series_ids": ["S101"],
                            "locator": "Table 1", "pages": [3]}],
        "source_endpoints": [{"source_id": s["source_id"], "adapter": s["adapter"], "path": s["path"],
                              "rights": RIGHTS, "keyless": True} for s in sources],
        "review_findings": [], "divergences": [], "doctor_baseline_ids": [],
        "output_study_root": "Outputs/Studies/SynFam", "report_doc_names": ["SYNFAM_REPORT"],
        "cancellable": False, "extension_ceiling_policy": "exact complete-source intersection",
        "matrix_rules": [{"rule_id": "MR-1", "candidate_id_prefix": "SY-B", "field": "unit",
                          "forbid_substring": "flow", "reason": "spine-field rule"}],
        "harness": {
            "python": "PYTHON_PLACEHOLDER",
            "operand_fields": ["numerator", "denominator"],
            "source_requests_proposed": "spec/SOURCE_REQUESTS_PROPOSED.json",
            "stages": stages if stages is not None else [
                {"stage": "loaders", "script": "load.py", "output": "sources", "spec_flag": "auto"},
                {"stage": "components", "script": "build.py", "output": "data/OUT.csv", "spec_flag": None},
                {"stage": "leaky", "script": "leaky.py", "output": "data/LEAKY.csv"}],
            "code_modules": ["build.py"], "accepted_outputs": ["data/OUT.csv"],
            "undeclared_read_probe": "Technical/MODX/series_registry.json",
            "closure_allow": [],
        },
    }


def make_project(root: Path, python: str) -> dict:
    mod = root / "Technical/MODX"
    _w(root / "CLAUDE.md", "synthetic\n")
    _w(mod / "series_registry.json", json.dumps({"series": {
        "S101": {"units": "index", "construction": [{"op": "load"}],
                 "subseries": {"S101-A": {"role": "book", "period": [2001, 2003]},
                               "S101-EXT": {"role": "extension", "period": [2004, 2005]}}},
        "S102": {"components": ["S101"], "subseries": {"S102-A": {"period": [2001, 2003]}}},
        "S103": {"subseries": {"S103-A": {"period": [2001, 2004]}}}}}, indent=1))
    _w(mod / "chopped/S101.csv", "banner,a,b\nYear,S101-A,S101-EXT\n2001,1,\n2002,2,\n2003,3,\n2004,,4\n2005,,5\n")
    _w(mod / "chopped/S102.csv", "Year,S102-A\n2001,1\n2002,2\n2003,3\n")
    _w(mod / "chopped/S103.csv", "year,value,subseries_id\n2001,1,S103-A\n2002,2,S103-A\n2003,3,S103-A\n")
    _w(mod / "chopped_planted/S101_dup.csv", "Year,S101-A,S101-EXT\n2001,1,\n2001,1.5,\n")
    _w(mod / "chopped_planted/S101_noext.csv", "Year,S101-A\n2001,1\n2002,2\n2003,3\n")
    _w(mod / "code/lib_a.py", "X = 1\n")
    _w(mod / "code/P02_S102.py", "import lib_a\nP = 'chopped/S101.csv'\n")
    fam = root / FAM_REL
    csv_src = _w(fam / "sources/probes/series.csv",
                 "year,value,unit,raw_locator\n2001,1.5,index,r1\n2002,2.5,index,r2\n2003,3.5,index,r3\n")
    fred = _w(fam / "sources/probes/fred.csv", "observation_date,V\n2001-01-01,10.5\n2002-01-01,11.5\n")
    sources = [
        {"source_id": "SRC_CSV", "path": "sources/probes/series.csv", "sha256": _sha(csv_src), "adapter": "csv",
         "rights": RIGHTS, "vintage": "v1",
         "selectors": [{"line_id": "L1", "unit": "index", "expected_unit_text": "index",
                        "required_years": [2001, 2002, 2003]}]},
        {"source_id": "SRC_FRED", "path": "sources/probes/fred.csv", "sha256": _sha(fred), "adapter": "fred_csv",
         "rights": RIGHTS, "vintage": "v1",
         "selectors": [{"line_id": "F1", "unit": "usd", "unit_declared_reason": "no unit column",
                        "year_from": {"column": "observation_date", "regex": "(\\d{4})-01-01", "year_group": 1},
                        "columns": {"value": "V"}, "required_years": [2001, 2002]}]},
    ]
    _w(fam / "spec/SOURCE_REQUESTS_PROPOSED.json", json.dumps(
        {"schema_version": 1, "base_dir": fam.resolve().as_posix(), "sources": sources}, indent=1))
    _w(fam / "code/load.py", PRODUCER_SPEC)
    _w(fam / "code/build.py", PRODUCER_NOSPEC)
    _w(fam / "code/leaky.py", PRODUCER_LEAKY)
    fam_json = family(sources)
    fam_json["harness"]["python"] = python
    src = _w(root / "Technical/REBUILD/_src/SYNFAM.json", json.dumps(fam_json, indent=2))
    return {"root": root, "family_src": src, "family_dir": fam, "module": mod, "sources": sources}
