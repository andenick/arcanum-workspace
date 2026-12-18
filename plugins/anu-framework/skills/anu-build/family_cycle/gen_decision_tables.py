# -*- coding: utf-8 -*-
"""Family-agnostic decision-table emitter: DECISION_INVENTORY.csv -> _decision_tables.tex.

Stage C16 of the canonical family cycle (docs/ANU_FAMILY_CYCLE_STANDARD.md).

Generalised from a campaign generator that carried the banned-terms list, the plain-name
dictionary, the relation map, the actor roster, the column layout and a fixed row-count
assertion as Python constants. All of those are now data: a `--plain-dictionary` JSON drives them, and the
inventory's own rows decide the actors. The abort-on-banned-term behaviour is kept
exactly: a workspace identifier that survives sanitising kills the run (exit 3), it is
never rendered into a reader-facing table.

Dictionary JSON (every key optional; omitted keys fall back to the generic defaults below;
a family adds its own project names and id patterns to `banned_terms`):
{
  "banned_terms":   ["(?i)Technical/", ...],            # regexes; hit -> abort
  "plain":          [["S607-A", "the source-faithful line"], ...], # literal, longest-first
  "plain_regex":    [["\\\\bDIV-\\\\d+", "a register entry"], ...],    # applied after `plain`
  "relations":      {"SAME": "same", "-": "---"},       # value map for the relation column
  "actor_column":   "actor",
  "columns":        ["dimension", "differs_how", "measured_effect"],
  "headers":        ["Dimension", "Relation", "Measured effect"],
  "widths":         ["3.55cm", "1.75cm", "8.6cm"],
  "relation_column":"differs_how",
  "caption":        "Decisions recorded for {actor}",
  "label_prefix":   "dec",
  "expected_rows":  67                                   # optional row-count assertion
}

Run:
  python gen_decision_tables.py --inventory <DECISION_INVENTORY.csv> \
      --plain-dictionary <dict.json> --out <_decision_tables.tex>

Exit codes: 0 ok · 2 usage/schema error · 3 a banned term survived sanitising
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

# Generic workspace banned terms (24 patterns). Project names and project id schemes are NOT
# defaults: a family lists them in its dictionary's `banned_terms` (which replaces this list).
DEFAULT_BANNED = [
    r"(?i)D:[/]", r"(?i)Projects/", r"(?i)Technical/", r"(?i)Counc[i]l/",
    r"(?i)Knowledge_Base", r"(?i)\bKB\b", r"(?i)chunk", r"(?i)subagent",
    r"(?i)\bagent\b", r"(?i)validator", r"(?i)registry", r"(?i)\bDIV-\d+",
    r"(?i)\bDPR\b", r"(?i)\bEPR\b", r"(?i)\bAnu\b",
    r"(?i)\bCMP-", r"(?i)\bXS\d", r"(?i)\bS\d{3}-", r"(?i)\barm\b", r"(?i)\bAI\b",
    r"(?i)megaexecute", r"(?i)HDARP", r"(?i)workbook sheet", r"(?i)spreadsheet cell",
]
DEFAULT_RELATIONS = {
    "SAME": "same", "NARROWER": "narrower", "BROADER": "broader", "REBASED": "rebased",
    "RENAMED-VINTAGE": "renamed vintage", "CONSTRUCT-ADDED": "construct added",
    "INTERNAL-INCONSISTENCY": "print artifact", "CORRECTION": "correction",
    "COMPARISON-CELL": "comparison cell", "-": "---",
}
UNICODE_MAP = [("\u2212", "-"), ("\u2013", "--"), ("\u2014", "---"), ("\u2018", "`"),
               ("\u2019", "'"), ("\u201c", "``"), ("\u201d", "''"),
               ("\u00d7", "$\\times$"), ("\u00b7", "$\\cdot$"), ("\u2264", "$\\leq$"),
               ("\u2265", "$\\geq$"), ("\u2248", "$\\approx$"), ("\u00b1", "$\\pm$"),
               ("\u2260", "$\\neq$"), ("\u2192", "$\\to$")]


class Dictionary:
    def __init__(self, data: dict) -> None:
        self.banned = data.get("banned_terms") or DEFAULT_BANNED
        literal = data.get("plain") or []
        literal = sorted(literal, key=lambda pair: -len(pair[0]))
        self.substitutions = [(re.escape(a), b) for a, b in literal]
        self.substitutions += [(a, b) for a, b in (data.get("plain_regex") or [])]
        self.relations = data.get("relations") or DEFAULT_RELATIONS
        self.actor_column = data.get("actor_column", "actor")
        self.columns = data.get("columns")
        self.headers = data.get("headers")
        self.widths = data.get("widths")
        self.relation_column = data.get("relation_column", "differs_how")
        self.caption = data.get("caption", "Decisions recorded for {actor}")
        self.label_prefix = data.get("label_prefix", "dec")
        self.expected_rows = data.get("expected_rows")
        # The reference column is a LOOKUP KEY, not prose. Running the plain-name
        # dictionary over it once rewrote thirteen second-review row ids ("V2-XXX-06"
        # became "V2-an audit row"), so a report that cited the row by id sent the
        # reader to a row that no longer carried it. Identifier
        # columns are escaped and banned-checked like every other cell, but never
        # substituted. Default: the first declared column.
        self.identifier_columns = set(
            data.get("identifier_columns")
            or ([self.columns[0]] if self.columns else []))

    def sanitize(self, text: str) -> str:
        text = text or ""
        for pattern, replacement in self.substitutions:
            text = re.sub(pattern, replacement, text)
        return text


def tex(dictionary: Dictionary, text: str, substitute: bool = True) -> str:
    if substitute:
        text = dictionary.sanitize(text)
    text = text.replace("\\", "\\textbackslash{}")
    for char in "&%$#_":
        text = text.replace(char, "\\" + char)
    for source, target in UNICODE_MAP:
        text = text.replace(source, target)
    text = text.replace("\\_", "\\_\\allowbreak{}")
    text = text.replace("/", "/\\allowbreak{}")
    for pattern in dictionary.banned:
        hit = re.search(pattern, text)
        if hit:
            print(f"ABORT: banned pattern {pattern!r} survived sanitize: {hit.group(0)!r} "
                  f"in: {text[:160]}", file=sys.stderr)
            sys.exit(3)
    return text


def slug(value: str) -> str:
    return re.sub(r"[^A-Za-z]", "", value) or "X"


def build(inventory: Path, dictionary: Dictionary) -> tuple[str, dict]:
    with inventory.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        print(f"ABORT: inventory has no rows: {inventory}", file=sys.stderr)
        sys.exit(2)
    if dictionary.expected_rows is not None and len(rows) != dictionary.expected_rows:
        print(f"ABORT: expected {dictionary.expected_rows} inventory rows, got {len(rows)}",
              file=sys.stderr)
        sys.exit(2)
    fields = list(rows[0].keys())
    columns = dictionary.columns or [c for c in fields if c != dictionary.actor_column][:3]
    missing = [c for c in columns if c not in fields] + (
        [dictionary.actor_column] if dictionary.actor_column not in fields else [])
    if missing:
        print(f"ABORT: inventory is missing column(s) {missing}", file=sys.stderr)
        sys.exit(2)
    headers = dictionary.headers or [c.replace("_", " ").title() for c in columns]
    widths = dictionary.widths or ["{:.2f}cm".format(13.9 / len(columns))] * len(columns)
    actors = sorted({(r.get(dictionary.actor_column) or "").strip() for r in rows})

    lines = [f"% GENERATED by gen_decision_tables.py from {inventory.name} \u2014 DO NOT EDIT.",
             f"% {len(rows)} inventory rows; one longtable per {dictionary.actor_column}.",
             "% Workspace identifiers are rendered by the supplied plain-name dictionary;",
             "% every numeral is quoted unchanged from the inventory.", ""]
    counts = {}
    for index, actor in enumerate(actors, 1):
        subset = [r for r in rows if (r.get(dictionary.actor_column) or "").strip() == actor]
        counts[actor] = len(subset)
        spec = "".join("p{%s}" % w for w in widths)
        header_row = " & ".join(tex(dictionary, h) for h in headers) + " \\\\"
        caption = tex(dictionary, dictionary.caption.format(actor=actor))
        # unique per table: the letter slug collides for actors that differ only by digits (V1/V2),
        # so the table index is appended as a roman-free letter suffix (fix 2026-09-15, C16 finding)
        label = f"{dictionary.label_prefix}{slug(actor)}{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[(index - 1) % 26]}"
        lines += ["\\footnotesize", "\\begin{longtable}{%s}" % spec,
                  f"\\caption{{{caption}}}\\label{{tab:{label}}}\\\\",
                  "\\hline", header_row, "\\hline", "\\endfirsthead",
                  f"\\caption{{{caption} (continued)}}\\\\\\hline", header_row, "\\hline",
                  "\\endhead", "\\hline", "\\endfoot"]
        for row in subset:
            cells = []
            for column in columns:
                value = row.get(column, "")
                if column == dictionary.relation_column:
                    value = dictionary.relations.get(value, value)
                cells.append(tex(dictionary, value,
                                 substitute=column not in dictionary.identifier_columns))
            lines.append(" & ".join(cells) + " \\\\")
        lines += ["\\end{longtable}", "\\normalsize", ""]
    return "\n".join(lines) + "\n", {"rows": len(rows), "actors": counts,
                                     "columns": columns}


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="gen_decision_tables.py",
        description="Emit reader-facing decision tables from a family's DECISION_INVENTORY.csv, "
                    "aborting if any banned workspace term survives the plain-name dictionary.")
    parser.add_argument("--inventory", required=True, help="DECISION_INVENTORY.csv")
    parser.add_argument("--plain-dictionary", default=None,
                        help="JSON carrying banned_terms / plain / relations / columns "
                             "(default: the generic banned list, no substitutions)")
    parser.add_argument("--out", required=True, help="_decision_tables.tex to write")
    args = parser.parse_args()

    data = {}
    if args.plain_dictionary:
        data = json.loads(Path(args.plain_dictionary).read_text(encoding="utf-8-sig"))
    dictionary = Dictionary(data)
    text, summary = build(Path(args.inventory).resolve(), dictionary)
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"status": "PASS", "out": out.as_posix(), **summary}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
