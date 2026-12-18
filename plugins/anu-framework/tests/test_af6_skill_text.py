#!/usr/bin/env python3
"""Anu v12.4 — static contract of the four workstream 6 skill folders.

* no the reference rebuild project path enters the skill tree (plan §2 rule 6);
* anu-research no longer permits paraphrase in `quote`;
* frontmatter `version:` lines carry the current release versions, each with its history row;
* DOC12 has an implementing .py; the cold-reader brief template exists and is generic.
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parents[0] / "skills"
FOLDERS = ("anu-docs", "anu-review", "anu-research", "anu-adequacy")
# workstream 7 released review 5.2. The October 16 amendment advanced it to 5.4.
FRONTMATTER_VERSIONS = {"anu-docs": "3.1", "anu-review": "5.4", "anu-research": "3.1",
                        "anu-adequacy": "2.1"}


def _texts(folder: str):
    for p in (SKILLS / folder).rglob("*"):
        if p.is_file() and p.suffix in (".md", ".py", ".json", ".csv", ".txt"):
            yield p, p.read_text(encoding="utf-8", errors="replace")


def test_no_red_paths_in_af6_skill_folders():
    hits = [p.as_posix() for f in FOLDERS for p, t in _texts(f) if "<project> reference rebuild" in t
            or "Proj" "ects\\the reference rebuild" in t]
    assert hits == []


def test_research_quote_field_is_verbatim_only():
    text = (SKILLS / "anu-research" / "SKILL.md").read_text(encoding="utf-8")
    assert "Verbatim or paraphrased" not in text
    assert re.search(r"\|\s*`quote`\s*\|[^\n]*[Vv]erbatim only", text)


def test_frontmatter_versions_released():
    for folder, version in FRONTMATTER_VERSIONS.items():
        text = (SKILLS / folder / "SKILL.md").read_text(encoding="utf-8")
        head = text.split("---")[1]
        assert f'version: "{version}"' in head, folder
        release = "5.2" if folder == "anu-review" else version
        if folder == "anu-review":
            assert f"- **v{version}** (2026-10-16)" in text
        assert f"- **v{release}** (2026-09-23, Anu Framework v12.4)" in text \
            or f"| {release} | 2026-09-23 |" in text, folder
        assert "v12.4 candidate" not in text, folder


def test_doc12_has_implementing_script_and_brief_template_exists():
    assert any("DOC12" in t for p, t in _texts("anu-docs") if p.suffix == ".py")
    brief = SKILLS / "anu-review" / "templates" / "COLD_READER_BRIEF.md"
    text = brief.read_text(encoding="utf-8")
    assert "FIX-FIRST" in text and "authored nothing" in text
