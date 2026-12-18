"""Anu v12.4: acceptance checks on the anu-build skill tree and the standard.

* family_cycle/ carries no project constants (acceptance grep for project-name constants = 0);
* no data/licensed file types in the anu-build skill tree;
* every family-cycle script answers --help with exit 0; `build.py family list` resolves every component;
* SKILL.md has the rebuild-family section, the Stage 8 report layer history row, and
  (since the workstream 7 release) frontmatter version 1.4;
* the standard exists and names all 21 stages.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

FRAMEWORK_ROOT = Path(__file__).resolve().parents[1]
SKILL = FRAMEWORK_ROOT / "skills" / "anu-build"
FC = SKILL / "family_cycle"
STANDARD = FRAMEWORK_ROOT / "docs" / "ANU_FAMILY_CYCLE_STANDARD.md"
FORBIDDEN = re.compile(r"[Pp]rojects/[A-Z][A-Za-z0-9]+/Technical|reference project [A-Z]\b")
DATA_SUFFIXES = {".xlsx", ".xls", ".parquet", ".csv", ".pdf", ".docx", ".sqlite", ".duckdb", ".dta", ".sav"}
SCRIPTS = ["scaffold_family", "cycle_state", "restamp_dir_hashes", "trace_dependencies", "wire_component_arms",
           "freeze_build_spec", "load_sources", "source_adapters", "run_fault_catalogue", "gen_numbers_pack",
           "gen_decision_tables", "audit_read_closure", "gate_tables_bib", "make_replay_spec", "check_preservation"]


def test_family_cycle_has_no_project_constants():
    hits = []
    for p in FC.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if FORBIDDEN.search(line):
                    hits.append(f"{p.name}:{i}")
    assert hits == []


def test_no_data_or_licensed_files_in_skill_tree():
    found = [p.relative_to(SKILL).as_posix() for p in SKILL.rglob("*")
             if p.is_file() and p.suffix.lower() in DATA_SUFFIXES]
    assert found == []


def test_every_family_cycle_script_has_help():
    bad = []
    for name in SCRIPTS:
        # -X utf8 + explicit decoding so the test passes under `python -X utf8 -m pytest` too
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(FC / f"{name}.py"), "--help"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        if p.returncode != 0 or "usage" not in (p.stdout + p.stderr).lower():
            bad.append(f"{name} rc={p.returncode}")
    assert bad == []


def test_build_family_list_resolves_every_component():
    p = subprocess.run([sys.executable, "-B", str(SKILL / "build.py"), "family", "list"],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0 and "[MISSING]" not in p.stdout
    for name in ("scaffold", "census", "freeze", "load-sources", "report-gate", "replay"):
        assert re.search(rf"^\s+{re.escape(name)}\s", p.stdout, re.M), name


def test_skill_md_sections_and_version_released():
    # workstream 7 (Anu v12.4 release): anu-build 1.3 -> 1.4; the workstream 4 row is the v1.4 history row.
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert re.search(r"^  version: \"1\.4\"$", text, re.M), "frontmatter version is 1.4 since Anu v12.4"
    assert "# Anu Build v1.4" in text
    assert "## Rebuild-family mode (C1–C21)" in text
    assert "- **v1.4** (2026-09-23, Anu Framework v12.4" in text
    assert "v12.4 candidate" not in text
    for artifact in ("GATE_REPORT.json", "QUOTE_GATE.json", "COLD_READ.md", "BEST_ANSWERS.md"):
        assert artifact in text, artifact
    assert "ANU_FAMILY_CYCLE_STANDARD.md" in text


def test_standard_names_every_stage_and_the_lessons():
    text = STANDARD.read_text(encoding="utf-8")
    for i in range(1, 22):
        assert f"**C{i} " in text, f"C{i}"
    for lesson in ("L06", "L20", "L24", "L27", "L30", "L40", "L41", "L42", "L47", "L48", "L50", "L52",
                   "L53", "L61", "L76", "L77"):
        assert lesson in text, lesson
    assert "anchor_sources" in text and "spec_flag" in text
