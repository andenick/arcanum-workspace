# -*- coding: utf-8 -*-
"""Family-agnostic numbers pack: FACT_CATALOGUE.csv -> _numbers.tex + _numbers_source.json.

Stage C16 of the canonical family cycle (docs/ANU_FAMILY_CYCLE_STANDARD.md).

Generalised from a campaign generator that hard-wired its cells in Python and whose compat
layer records the defect this tool exists to prevent: five macro names ended in digits
(TeX control words cannot contain digits) and one macro was emitted twice. Here both are
hard errors at generation time, not a downstream repair.

Contract
--------
FACT_CATALOGUE.csv columns: macro_name,source_path,source_key,column,unit,display_precision
  macro_name        LETTER-ONLY [A-Za-z]+ and unique across the catalogue (enforced; exit 2)
  source_path       a REPORT_FACTS-shaped .json  -> source_key is a fact_id
                    a .csv                       -> source_key is a row selector
                                                    "col=value;col=value" and `column`
                                                    names the value column
                    blank                        -> falls back to --facts
  column            value column (csv) / field of the fact record (json, default "value")
  unit              free text, carried into the source map and the .tex comment
  display_precision integer decimal places, or blank/"raw" to emit the value verbatim

Every row yields exactly one `\\newcommand{\\<macro_name>}{<value>}` line.
_numbers_source.json maps macro -> {source_path, source_key, column, unit,
display_precision, value, sha256} where sha256 is of the source FILE, so the C18
tracer (report_gate.py) can reconcile the rendered report against the sources.

Determinism: rows are emitted in catalogue order, the source map is written with
sorted keys, no timestamp or host path is ever written into either output. A second
run over unchanged inputs is byte-identical.

Run:
  python gen_numbers_pack.py --catalogue <FACT_CATALOGUE.csv> --facts <REPORT_FACTS.json> \
      --out-tex <_numbers.tex> --out-source <_numbers_source.json> [--root <project>]

Exit codes: 0 ok · 2 catalogue schema/macro-name violation · 3 source resolution failure
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

HEADER = "% GENERATED \u2014 DO NOT EDIT"
MACRO_RE = re.compile(r"^[A-Za-z]+$")
COLUMNS = ["macro_name", "source_path", "source_key", "column", "unit", "display_precision"]


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_catalogue(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        fail(2, f"catalogue has no rows: {path}")
    missing = [c for c in COLUMNS if c not in rows[0]]
    if missing:
        fail(2, f"catalogue missing required columns {missing} in {path}")
    return rows


def fail(code: int, message: str) -> None:
    print(f"ABORT: {message}", file=sys.stderr)
    sys.exit(code)


def validate_macro_names(rows: list[dict]) -> None:
    """Letter-only and unique. This is the G1 guard; it never repairs, it refuses."""
    bad, seen, duplicates = [], {}, []
    for index, row in enumerate(rows, start=2):  # +1 header, +1 to 1-base
        name = (row.get("macro_name") or "").strip()
        if not MACRO_RE.fullmatch(name):
            bad.append((index, name))
        if name in seen:
            duplicates.append((index, name, seen[name]))
        else:
            seen[name] = index
    if bad or duplicates:
        for line, name in bad:
            print(f"ABORT: catalogue line {line}: macro_name {name!r} is not letter-only "
                  f"([A-Za-z]+); TeX control words cannot contain digits or underscores.",
                  file=sys.stderr)
        for line, name, first in duplicates:
            print(f"ABORT: catalogue line {line}: duplicate macro_name {name!r} "
                  f"(first defined on line {first}).", file=sys.stderr)
        sys.exit(2)


def parse_selector(text: str) -> dict:
    selector = {}
    for clause in text.split(";"):
        clause = clause.strip()
        if not clause:
            continue
        if "=" not in clause:
            fail(3, f"row selector clause {clause!r} is not col=value")
        key, value = clause.split("=", 1)
        selector[key.strip()] = value.strip()
    return selector


class SourceCache:
    def __init__(self) -> None:
        self.data: dict[Path, object] = {}
        self.hashes: dict[Path, str] = {}

    def load(self, path: Path):
        if path not in self.data:
            if not path.exists():
                fail(3, f"source not found: {path}")
            self.hashes[path] = sha256_of(path)
            if path.suffix.lower() == ".json":
                self.data[path] = json.loads(path.read_text(encoding="utf-8-sig"))
            else:
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    self.data[path] = list(csv.DictReader(stream))
        return self.data[path]


def resolve_json(source, key: str, column: str, macro: str):
    """REPORT_FACTS-shaped lookup by fact_id, with a /-pointer fallback."""
    if isinstance(source, dict) and isinstance(source.get("facts"), list):
        matches = [f for f in source["facts"] if str(f.get("fact_id")) == key]
        if len(matches) == 1:
            record = matches[0]
            field = column or "value"
            if field not in record:
                fail(3, f"{macro}: fact {key!r} has no field {field!r}")
            return record[field]
        if len(matches) > 1:
            fail(3, f"{macro}: fact_id {key!r} is not unique ({len(matches)} records)")
    node = source
    for part in [p for p in key.split("/") if p]:
        try:
            node = node[int(part)] if isinstance(node, list) else node[part]
        except (KeyError, IndexError, ValueError, TypeError):
            fail(3, f"{macro}: cannot resolve {key!r} in the json source")
    if column:
        try:
            node = node[column]
        except (KeyError, IndexError, TypeError):
            fail(3, f"{macro}: cannot resolve column {column!r} under {key!r}")
    return node


def resolve_csv(rows: list[dict], key: str, column: str, macro: str):
    if not column:
        fail(3, f"{macro}: a csv source needs a `column`")
    selector = parse_selector(key)
    selected = [r for r in rows if all(str(r.get(k, "")) == str(v) for k, v in selector.items())]
    if len(selected) != 1:
        fail(3, f"{macro}: row selector {key!r} matched {len(selected)} rows (need exactly 1)")
    if column not in selected[0]:
        fail(3, f"{macro}: column {column!r} absent from the csv source")
    return selected[0][column]


# A verbatim-carried cell may hold a character that TeX reads as markup. A printed
# comparison table that prints its cells as "44%" broke a pack: an unescaped per-cent
# sign opens a comment that swallows the closing brace of the \newcommand, so the whole
# pack stops parsing. These five have no meaning inside a rendered quantity and are
# escaped here; a value formatted to a decimal precision can never contain one.
TEX_SPECIALS = {"%": r"\%", "&": r"\&", "#": r"\#", "$": r"\$", "_": r"\_"}


def escape_verbatim(text: str) -> str:
    return "".join(TEX_SPECIALS.get(ch, ch) for ch in text)


def render(value, precision: str, macro: str) -> str:
    text = "" if value is None else str(value).strip()
    if text == "":
        fail(3, f"{macro}: the selected source cell is empty. An empty macro would render as "
                f"nothing on the page; record the absence in the family's facts pack "
                f"(NOT CAPTURED) instead of emitting a blank \\newcommand.")
    if precision.strip() == "" or precision.strip().lower() == "raw":
        return escape_verbatim(text)
    try:
        places = int(precision)
    except ValueError:
        fail(2, f"{macro}: display_precision {precision!r} is neither an integer nor blank/raw")
    try:
        number = float(text.replace(",", ""))
    except ValueError:
        fail(3, f"{macro}: value {text!r} is not numeric but display_precision={precision}")
    return f"{number:.{places}f}"


def build(catalogue: Path, facts: Path | None, root: Path) -> tuple[str, dict]:
    rows = read_catalogue(catalogue)
    validate_macro_names(rows)
    cache = SourceCache()
    lines = [HEADER,
             f"% {len(rows)} macros generated by gen_numbers_pack.py from "
             f"{catalogue.name}; every macro name is letter-only and unique.",
             "% Source selectors, units and file hashes: the companion _numbers_source.json."]
    source_map: dict[str, dict] = {}
    for row in rows:
        macro = row["macro_name"].strip()
        raw_path = (row.get("source_path") or "").strip()
        if raw_path:
            path = Path(raw_path)
            if not path.is_absolute():
                path = (root / raw_path)
        elif facts is not None:
            path = facts
            raw_path = facts.as_posix()
        else:
            fail(3, f"{macro}: blank source_path and no --facts fallback given")
        path = path.resolve()
        source = cache.load(path)
        key = (row.get("source_key") or "").strip()
        column = (row.get("column") or "").strip()
        value = (resolve_json(source, key, column, macro) if path.suffix.lower() == ".json"
                 else resolve_csv(source, key, column, macro))
        precision = (row.get("display_precision") or "").strip()
        text = render(value, precision, macro)
        unit = (row.get("unit") or "").strip()
        lines.append(f"% {macro} <- {raw_path.replace(chr(92), '/')}#{key}"
                     + (f"[{column}]" if column else "") + (f" [{unit}]" if unit else ""))
        lines.append("\\newcommand{\\%s}{%s}" % (macro, text))
        source_map[macro] = {
            "source_path": raw_path.replace("\\", "/"),
            "source_key": key,
            "column": column,
            "unit": unit,
            "display_precision": precision,
            "value": text,
            "raw_value": value if isinstance(value, (int, float)) else str(value),
            "sha256": cache.hashes[path],
        }
    return "\n".join(lines) + "\n", source_map


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="gen_numbers_pack.py",
        description="Emit a letter-only LaTeX numbers pack and its source map from "
                    "a family's FACT_CATALOGUE.csv.")
    parser.add_argument("--catalogue", required=True, help="FACT_CATALOGUE.csv")
    parser.add_argument("--facts", default=None,
                        help="default source (REPORT_FACTS.json or a csv) for catalogue "
                             "rows that leave source_path blank")
    parser.add_argument("--root", default=".",
                        help="root that relative source_path values resolve against "
                             "(default: the working directory)")
    parser.add_argument("--out-tex", required=True, help="_numbers.tex to write")
    parser.add_argument("--out-source", required=True, help="_numbers_source.json to write")
    args = parser.parse_args()

    catalogue = Path(args.catalogue).resolve()
    facts = Path(args.facts).resolve() if args.facts else None
    root = Path(args.root).resolve()
    tex, source_map = build(catalogue, facts, root)

    out_tex = Path(args.out_tex).resolve()
    out_source = Path(args.out_source).resolve()
    out_tex.parent.mkdir(parents=True, exist_ok=True)
    out_source.parent.mkdir(parents=True, exist_ok=True)
    out_tex.write_text(tex, encoding="utf-8", newline="\n")
    out_source.write_text(
        json.dumps(source_map, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")
    digits = [m for m in source_map if re.search(r"[0-9_]", m)]
    print(json.dumps({"status": "PASS", "macros": len(source_map),
                      "digit_or_underscore_macro_names": len(digits),
                      "out_tex": out_tex.as_posix(), "out_tex_sha256": sha256_of(out_tex),
                      "out_source": out_source.as_posix(),
                      "out_source_sha256": sha256_of(out_source)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
