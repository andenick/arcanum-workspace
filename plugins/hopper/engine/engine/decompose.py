"""Hopper decompose — VLM HTML output -> the 4 HDARP content types.

Splits a model's HTML into: body text (tables/equations/figures removed), tables (as
row lists for CSV), equations (LaTeX), figure descriptions. Tolerant of imperfect HTML.
"""
from __future__ import annotations
import csv
import io
import re

from bs4 import BeautifulSoup

_DISPLAY_EQ = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]", re.DOTALL)


def _span(v) -> int:
    """Robustly parse a colspan/rowspan attr. VLMs sometimes emit quoted or garbled
    values (e.g. '"2"', "2,") that plain int() chokes on; extract the first integer,
    default 1."""
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else 1


def _table_rows(table) -> list[list[str]]:
    rows = []
    for tr in table.find_all("tr"):
        cells = []
        for cell in tr.find_all(["td", "th"]):
            txt = cell.get_text(" ", strip=True)
            cells.append(txt)
            for _ in range(max(0, _span(cell.get("colspan", 1)) - 1)):
                cells.append("")          # expand merged cells so columns align
        if cells:
            rows.append(cells)
    return rows


def decompose(html: str) -> dict:
    soup = BeautifulSoup(html or "", "lxml")

    tables = [_table_rows(t) for t in soup.find_all("table")]
    for t in soup.find_all("table"):
        t.decompose()

    equations = [m.get_text(" ", strip=True) for m in soup.find_all("math")]
    for m in soup.find_all("math"):
        m.decompose()

    figures = []
    for f in soup.find_all("figure"):
        img = f.find("img")
        figures.append((img.get("alt") if img else "") or f.get_text(" ", strip=True))
        f.decompose()
    for img in soup.find_all("img"):
        if img.get("alt"):
            figures.append(img.get("alt"))
        img.decompose()

    body = soup.get_text("\n", strip=True)
    # display equations written as $$...$$ / \[...\] in body text
    for a, b in _DISPLAY_EQ.findall(body):
        equations.append((a or b).strip())
    body = _DISPLAY_EQ.sub(" ", body)

    return {"body": body, "tables": [r for r in tables if r],
            "equations": [e for e in equations if e], "figures": [f for f in figures if f]}


def table_to_csv(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    width = max((len(r) for r in rows), default=0)
    for r in rows:
        w.writerow(r + [""] * (width - len(r)))
    return buf.getvalue()
