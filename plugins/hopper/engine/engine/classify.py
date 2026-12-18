"""Hopper content-type classifier (A2) — cheap heuristic to drive general-VLM prompt routing.

Classifies a page from a model's HTML output into the routing buckets used by
config.PROMPT_BY_TYPE. Heuristic (no extra model needed beyond the pass-1 output).
"""
from __future__ import annotations
import re

from bs4 import BeautifulSoup

_FORM_KW = re.compile(r"\b(signature|director|trustee|certificate|FFIEC|RSSD|RCON|"
                      r"legal title|date of signature|checkbox|form)\b", re.IGNORECASE)
_MATH = re.compile(r"\$\$|\\frac|\\sum|\\int|\\begin\{|<math")


def classify_html(html: str) -> str:
    """-> one of: cyrillic | equation | table | form | prose."""
    if not html or not html.strip():
        return "prose"
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(" ", strip=True)
    n_tables = len(soup.find_all("table"))
    n_cells = len(soup.find_all(["td", "th"]))
    has_math = bool(soup.find_all("math")) or bool(_MATH.search(html))

    cyr = sum(1 for c in text if "Ѐ" <= c <= "ӿ")
    if cyr > 20:
        return "cyrillic"
    if has_math and n_tables == 0:
        return "equation"
    if n_tables and n_cells >= 8:
        return "table"
    if _FORM_KW.search(text) and n_cells < 8:
        return "form"
    return "prose"
