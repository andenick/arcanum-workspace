# -*- coding: utf-8 -*-
"""Synthetic workstream 6 fixtures (Anu v12.4): tiny PDFs, ledgers, reports and workbooks.

Everything here is invented for tests. No project path, datum or quotation from any real
project enters these fixtures. Binary fixtures (PDF, XLSX) are built at test time into a
pytest tmp_path so the fixture tree stays text-only.
"""
from __future__ import annotations

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[6]
SKILLS = WS / "skills"

# An invented "source book": two pages of text in a synthetic PDF.
PAGE_1 = ("Chapter One. The measured ratio of widget output to widget labour rose steadily "
          "across the sample, and the author concludes that the gain was not an accident of "
          "classification.")
PAGE_2 = ("Chapter Two. Every series in this study is built from the same census of widget "
          "makers, so that the numerator and the denominator share one perimeter.")

VERBATIM_1 = "the gain was not an accident of classification"
VERBATIM_2 = "the numerator and the denominator share one perimeter"
PARAPHRASE_1 = "the gain was not caused by how things were classified"

LEDGER_COLUMNS = ["quote_id", "quote_text", "source_cite_key", "source_kb_path", "locator",
                  "used_in", "verified_date", "verified_against_kb"]


def make_pdf(path: Path, pages: list[str]) -> Path:
    import fitz
    doc = fitz.open()
    for text in pages:
        page = doc.new_page(width=595, height=842)
        page.insert_textbox(fitz.Rect(72, 72, 523, 770), text, fontsize=11, fontname="helv")
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


def write_ledger(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=LEDGER_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in LEDGER_COLUMNS})
    return path


def ledger_row(qid: str, text: str, source: str, locator: str, used_in: str) -> dict:
    return {"quote_id": qid, "quote_text": text, "source_cite_key": "Synthetic2026",
            "source_kb_path": source, "locator": locator, "used_in": used_in,
            "verified_date": "2026-09-22", "verified_against_kb": "pdf_text_layer"}


def quote_project(tmp: Path) -> dict:
    """A synthetic source PDF + ledger + one .tex and one .md document quoting it verbatim."""
    pdf = make_pdf(tmp / "sources" / "synthetic_book.pdf", [PAGE_1, PAGE_2])
    ledger = write_ledger(tmp / "QUOTE_LEDGER.csv", [
        ledger_row("Q001", VERBATIM_1, "sources/synthetic_book.pdf", "pdf_page=1",
                   "report;brief"),
        ledger_row("Q002", VERBATIM_2, "sources/synthetic_book.pdf", "pdf_page=2", "report"),
    ])
    tex = tmp / "report.tex"
    tex.write_text(
        "\\section{Findings}\n"
        f"The author writes that ``{VERBATIM_1}'' and that ``{VERBATIM_2}''.\n"
        "% ``this commented quotation is not part of the document''\n", encoding="utf-8")
    md = tmp / "brief.md"
    md.write_text(
        "# Brief\n\n"
        f"> ... {VERBATIM_1}.\n>\n> -- Synthetic (2026), p. 1 <!-- kb: ch01 -->\n\n"
        "Code such as `\"not a quote\"` is ignored.\n", encoding="utf-8")
    return {"root": tmp, "pdf": pdf, "ledger": ledger, "tex": tex, "md": md}


def numbers_project(tmp: Path) -> dict:
    """A letter-only numbers pack, a facts map, a report body and a PDF rendered from them."""
    parts = tmp / "_numbers.tex"
    parts.write_text("% GENERATED - DO NOT EDIT\n"
                     "\\newcommand{\\GrowthRate}{3.2}\n"
                     "\\newcommand{\\ShareLabour}{61.75}\n", encoding="utf-8")
    facts = tmp / "_numbers_source.json"
    facts.write_text('{"GrowthRate": {"value": 3.2, "display_precision": 1},\n'
                     ' "ShareLabour": {"value": 61.75, "display_precision": 2}}\n',
                     encoding="utf-8")
    report = tmp / "report.tex"
    report.write_text("\\input{_numbers}\nOutput grew \\GrowthRate\\ per cent a year; the labour "
                      "share (wages over net output) was \\ShareLabour\\ per cent.\n",
                      encoding="utf-8")
    pdf = make_pdf(tmp / "report.pdf", ["Output grew 3.2 per cent a year; the labour share "
                                        "(wages over net output) was 61.75 per cent."])
    return {"parts": parts, "facts": facts, "report": report, "pdf": pdf}


def make_workbook(path: Path, rows: list[list]) -> Path:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    for r in rows:
        ws.append(r)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))
    return path
