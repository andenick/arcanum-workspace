"""Explicit-selector source adapters for the anu-build family cycle (C7). No network access.

Keyless agency-format adapters are the format standard: BEA workbooks, flat files and API
payloads, BLS flat files and JSON, FRB text, FRED CSV, declared long CSV. Every table id,
sheet name, row/column coordinate, series id, expected unit text and expected label
comes from the family's SOURCE_REQUESTS.json selectors; nothing agency-specific is
hard-coded here. Adding a family means adding selectors, never editing this file.
"""
from __future__ import annotations

import csv
import json
import math
import re
from io import BytesIO
from pathlib import Path

import openpyxl

FIELDS = "source_id table_id line_id industry_id asset_id year frequency value unit vintage raw_locator month variable".split()


class SourceError(ValueError):
    """A pinned source contradicts its declared selector or metadata."""


def number(value: object) -> float:
    """Reject missing, boolean and nonfinite observations rather than filling."""
    if isinstance(value, bool) or value is None:
        raise SourceError(f"Invalid numeric cell: {value!r}")
    try:
        result = float(str(value).replace(",", ""))
    except ValueError as error:
        raise SourceError(f"Invalid numeric cell: {value!r}") from error
    if not math.isfinite(result):
        raise SourceError(f"Nonfinite cell: {value!r}")
    return result


def year_number(value: object) -> int:
    """Require an explicit four-digit source year."""
    if not re.fullmatch(r"\d{4}", str(value)):
        raise SourceError(f"Invalid year: {value!r}")
    return int(str(value))


def record(source: dict, selector: dict, year: int, value: object, locator: str, **extra: object) -> dict:
    """Keep original source units; no implicit scaling or construction."""
    row = {field: "" for field in FIELDS}
    row.update(source_id=source["source_id"], table_id=selector.get("table_id", selector.get("sheet", "")),
               line_id=selector["line_id"], industry_id=selector.get("industry_id", ""),
               asset_id=selector.get("asset_id", ""), year=year,
               frequency=selector.get("frequency", source.get("frequency", "A")), value=number(value),
               unit=selector.get("unit", source.get("unit", "")), vintage=source["vintage"],
               raw_locator=f"{source['path']}|{locator}", variable=selector.get("variable", ""))
    row.update(extra)
    if not row["unit"]:
        raise SourceError("Missing explicit source unit")
    return row


def coverage(rows: list[dict], selector: dict) -> None:
    """Check every required year and complete monthly year when requested."""
    if not rows:
        raise SourceError(f"Empty selector {selector}")
    required = set(selector.get("required_years", []))
    seen = {row["year"] for row in rows}
    if required and seen != required:
        raise SourceError(f"Year coverage mismatch: missing={sorted(required-seen)}, extra={sorted(seen-required)}")
    if selector.get("require_complete_months", False):
        for year in seen:
            months = [row["month"] for row in rows if row["year"] == year]
            if sorted(months) != list(range(1, 13)):
                raise SourceError(f"Incomplete or repeated monthly year {year}: {months}")


def bea_xlsx(path: Path, source: dict) -> list[dict]:
    """Read frozen workbook row/year coordinates and verify code, label and units."""
    workbook = openpyxl.load_workbook(BytesIO(path.read_bytes()), read_only=True, data_only=True)
    result = []
    try:
        sheets = {}
        for selector in source["selectors"]:
            sheet = selector["sheet"]
            if sheet not in workbook.sheetnames:
                raise SourceError(f"Missing worksheet {sheet}")
            if sheet not in sheets:
                sheets[sheet] = list(workbook[sheet].values)
            values = sheets[sheet]
            unit_row = selector.get("unit_row", 2)
            actual_unit = str(values[unit_row-1][0]).strip()
            if actual_unit != selector["expected_unit_text"]:
                raise SourceError(f"Unit mismatch {sheet}: {actual_unit!r}")
            row_number = selector["row"]
            raw = values[row_number-1]
            if str(raw[0]).strip() != str(selector["line_id"]):
                raise SourceError(f"Line identity mismatch {sheet} row{row_number}")
            if str(raw[1]).strip() != selector["expected_label"]:
                raise SourceError(f"Label mismatch {sheet} row{row_number}")
            if "expected_code" in selector and raw[2] != selector["expected_code"]:
                raise SourceError(f"Series code mismatch {sheet} row{row_number}")
            header = values[selector.get("year_header_row", 8)-1]
            columns = [(i, year_number(value)) for i, value in enumerate(header)
                       if i >= selector.get("first_year_column_index", 3) and value is not None]
            if len({y for _, y in columns}) != len(columns):
                raise SourceError(f"Repeated year columns in sheet {sheet}")
            required = set(selector.get("required_years", []))
            selected = [record(source, selector, year, raw[col], f"{sheet}!row{row_number},column{col+1};code={raw[2]}")
                        for col, year in columns if not required or year in required]
            coverage(selected, selector)
            result.extend(selected)
    finally:
        workbook.close()
    return result


def bls_json(path: Path, source: dict) -> list[dict]:
    """Read explicit BLS series; keep monthly observations and source units."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("status") != "REQUEST_SUCCEEDED":
        raise SourceError("BLS response did not succeed")
    series = data.get("Results", {}).get("series", [])
    ids = [row["seriesID"] for row in series]
    if len(ids) != len(set(ids)):
        raise SourceError("Repeated BLS series object")
    result = []
    for selector in source["selectors"]:
        matched = [row for row in series if row["seriesID"] == selector["series_id"]]
        if len(matched) != 1:
            raise SourceError(f"Missing BLS series {selector['series_id']}")
        selected = []
        required = set(selector.get("required_years", []))
        for row in matched[0]["data"]:
            year = year_number(row["year"])
            if required and year not in required:
                continue
            period = row["period"]
            if period == "M13":
                continue  # This adapter's declared frequency is monthly.
            if not re.fullmatch(r"M(0[1-9]|1[0-2])", period):
                raise SourceError(f"Unknown BLS period {period}")
            selected.append(record(source, selector, year, row["value"],
                                   f"series={selector['series_id']};year={year};period={period}",
                                   month=int(period[1:]), frequency="M"))
        coverage(selected, selector)
        result.extend(selected)
    return result


def long_csv(path: Path, source: dict) -> list[dict]:
    """Read explicitly filtered CSV columns, including independent book anchors."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        preamble = [handle.readline().rstrip("\r\n") for _ in range(source.get("skip_rows", 0))]
        if "expected_preamble" in source and preamble != source["expected_preamble"]:
            raise SourceError("CSV preamble mismatch")
        raw_rows = list(csv.DictReader(handle))
    result = []
    for selector in source["selectors"]:
        mapping = selector.get("columns", source.get("columns", {}))
        selected = []
        required = set(selector.get("required_years", []))
        for row_number, row in enumerate(raw_rows, 2):
            if any(row.get(key) != str(value) for key, value in selector.get("where", {}).items()):
                continue
            year = year_number(row[mapping.get("year", "year")])
            if required and year not in required:
                continue
            if selector.get("unit_from_spec", False):
                if not source.get("metadata_evidence") or not source.get("unit_provenance"):
                    raise SourceError("Unlabelled CSV unit requires pinned metadata evidence")
                unit = selector.get("unit", source.get("unit"))
            else:
                unit = row[mapping.get("unit", "unit")]
            if unit != selector.get("expected_unit_text", selector.get("unit", source.get("unit"))):
                raise SourceError(f"CSV unit mismatch row{row_number}: {unit!r}")
            extra = {}
            for field in ("month", "variable", "table_id", "frequency"):
                if field in mapping:
                    extra[field] = row[mapping[field]]
            if extra.get("month"):
                extra["month"] = int(extra["month"])
            locator = row.get(mapping.get("raw_locator", "raw_locator"), "")
            selected.append(record(source, selector, year, row[mapping.get("value", "value")],
                                   f"CSVrow{row_number};{locator}", **extra))
        coverage(selected, selector)
        result.extend(selected)
    return result


def frb_txt(path: Path, source: dict) -> list[dict]:
    """Read only a declared FRB series, retaining partial years if selected."""
    lines = path.read_text(encoding="utf-8").splitlines()
    result = []
    for selector in source["selectors"]:
        selected = []
        required = set(selector.get("required_years", []))
        for line_number, line in enumerate(lines, 1):
            match = re.match(r'^"' + re.escape(selector["series_id"]) + r'"\s+(\d{4})\s+(.+)$', line)
            if not match:
                continue
            year = year_number(match[1])
            if required and year not in required:
                continue
            cells = match[2].split()
            if len(cells) > 12:
                raise SourceError("FRB row has more than 12 months")
            for month, value in enumerate(cells, 1):
                if value in {"NA", "ND", "...", "."}:
                    continue  # The complete-month check rejects missing selected cells.
                selected.append(record(source, selector, year, value,
                                       f"line{line_number};month{month};series={selector['series_id']}",
                                       month=month, frequency="M"))
        coverage(selected, selector)
        result.extend(selected)
    return result


def author_xlsx(path: Path, source: dict) -> list[dict]:
    """Read explicit author cell coordinates; preserve repeated year identities."""
    workbook = openpyxl.load_workbook(BytesIO(path.read_bytes()), read_only=True, data_only=True)
    result = []
    try:
        for selector in source["selectors"]:
            sheet = workbook[selector["sheet"]]
            selected = []
            for cell in selector["cells"]:
                # Stable variable identity includes the original duplicate column label.
                value = sheet.cell(row=cell["row"], column=cell["column"]).value
                selected.append(record(source, selector, year_number(cell["year"]), value,
                                       f"{sheet.title}!row{cell['row']},column{cell['column']};"
                                       f"role={selector.get('role','unspecified')}",
                                       variable=cell.get("variable", selector.get("variable", ""))))
            coverage(selected, selector)
            result.extend(selected)
    finally:
        workbook.close()
    return result


def _text(value: object) -> str:
    """Trimmed cell text; an empty cell reads as the empty string."""
    return "" if value is None else str(value).strip()


def _axis_index(keys: list[str], first: int) -> tuple[dict[str, int], set[str]]:
    """Map each axis key to its first zero-based offset, and report the ambiguous ones."""
    index: dict[str, int] = {}
    repeated: set[str] = set()
    for offset in range(first, len(keys)):
        key = keys[offset]
        if not key:
            continue
        if key in index:
            repeated.add(key)
            continue
        index[key] = offset
    return index, repeated


def _matrix_cell(grid: list[list], row: int, column: int) -> object:
    """Value at a zero-based coordinate; a short row reads as an absent cell."""
    line = grid[row] if row < len(grid) else ()
    return line[column] if column < len(line) else None


def _sut_sheet(source: dict, selector: dict, sheet: str, year: int, grid: list[list],
               stats: dict) -> list[dict]:
    """Assert one year sheet's identity, then read every declared (row, column) cell."""
    def at(row_number: int, column_number: int) -> str:
        return _text(_matrix_cell(grid, row_number - 1, column_number - 1))

    if at(selector["title_row"], selector.get("title_column", 1)) != selector["expected_title_text"]:
        raise SourceError(f"Title mismatch {sheet}: {at(selector['title_row'], 1)!r}")
    if at(selector["unit_row"], selector.get("unit_column", 1)) != selector["expected_unit_text"]:
        raise SourceError(f"Unit mismatch {sheet}: {at(selector['unit_row'], 1)!r}")
    if at(selector["corner_row"], selector["corner_column"]) != selector["expected_corner_text"]:
        raise SourceError(f"Header corner mismatch {sheet}: "
                          f"{at(selector['corner_row'], selector['corner_column'])!r}")
    if "year_stamp_row" in selector and at(selector["year_stamp_row"], 1) != str(year):
        raise SourceError(f"Year stamp mismatch on sheet {sheet}: {at(selector['year_stamp_row'], 1)!r}")

    code_row = [_text(v) for v in grid[selector["code_row"] - 1]]
    name_row = [_text(v) for v in grid[selector["name_row"] - 1]]
    first_column = selector["first_data_column"] - 1
    columns_by = selector["columns"]["by"]
    column_index, repeated_columns = _axis_index(
        code_row if columns_by == "code" else name_row, first_column)

    first_row = selector["first_data_row"] - 1
    rows_by = selector["rows"]["by"]
    key_column = (selector["code_column"] if rows_by == "code" else selector["label_column"]) - 1
    stop = selector.get("row_stop_prefixes", ["Legend", "Note", "1.", "2.", "3."])
    row_keys: list[str] = []
    for offset in range(first_row, len(grid)):
        code = _text(_matrix_cell(grid, offset, selector["code_column"] - 1))
        if any(code.startswith(prefix) for prefix in stop):
            row_keys.append("")
            continue
        row_keys.append(_text(_matrix_cell(grid, offset, key_column)))
    row_index, repeated_rows = _axis_index(row_keys, 0)
    row_index = {key: first_row + offset for key, offset in row_index.items()}
    ambiguous = (repeated_rows & set(selector["rows"]["values"])) | \
                (repeated_columns & set(selector["columns"]["values"]))
    if ambiguous:
        raise SourceError(f"Declared key {sorted(ambiguous)} is ambiguous in sheet {sheet}")

    if selector.get("exhaustive_rows", False):
        declared, present = set(selector["rows"]["values"]), set(row_index)
        if declared != present:
            raise SourceError(f"Row roster drift {sheet}: missing={sorted(declared-present)}, "
                              f"undeclared={sorted(present-declared)}")
    if selector.get("exhaustive_columns", False):
        declared, present = set(selector["columns"]["values"]), set(column_index)
        if declared != present:
            raise SourceError(f"Column roster drift {sheet}: missing={sorted(declared-present)}, "
                              f"undeclared={sorted(present-declared)}")

    token = selector.get("suppressed_zero_token")
    if token is not None:
        authority = selector["suppressed_zero_authority"]
        if authority["kind"] == "sheet_note":
            column = authority.get("column", 1) - 1
            notes = {_text(_matrix_cell(grid, offset, column)) for offset in range(len(grid))}
            if authority["text"] not in notes:
                raise SourceError(f"Declared suppressed-zero note absent from sheet {sheet}")
        elif authority["kind"] != "declared":
            raise SourceError(f"Unknown suppressed_zero_authority kind {authority['kind']!r}")

    selected = []
    for row_key in selector["rows"]["values"]:
        if row_key not in row_index:
            raise SourceError(f"Declared row {row_key!r} absent from sheet {sheet}")
        row_offset = row_index[row_key]
        for column_key in selector["columns"]["values"]:
            if column_key not in column_index:
                raise SourceError(f"Declared column {column_key!r} absent from sheet {sheet}")
            column_offset = column_index[column_key]
            raw = _matrix_cell(grid, row_offset, column_offset)
            if token is not None and isinstance(raw, str) and raw.strip() == token:
                stats["suppressed_zero_cells"] = stats.get("suppressed_zero_cells", 0) + 1
                continue  # The source withholds published zeros; no observation is invented.
            stats["value_cells"] = stats.get("value_cells", 0) + 1
            selected.append(record(source, selector, year, raw,
                                   f"{sheet}!r{row_offset+1}c{column_offset+1};"
                                   f"row={row_key};col={column_key}",
                                   line_id=row_key, industry_id=column_key))
    return selected


MATRIX_STATS: dict = {}


def sut_matrix_xlsx(path: Path, source: dict) -> list[dict]:
    """Year-per-sheet matrix workbook (BEA historical Supply-Use): read declared cells only.

    Every coordinate is declared by the selector and asserted against the sheet; nothing is
    inferred and no cell is filled. Selector contract:

      sheet_pattern              regex a worksheet name must fully match to be a year sheet
      required_years             the exact year sheets this selector must yield
      title_row/expected_title_text, unit_row/expected_unit_text   asserted sheet identity+unit
      corner_row/corner_column/expected_corner_text                asserted header anchor
      code_row, name_row         1-based header rows carrying the axis codes and names
      code_column, label_column  1-based columns carrying each row's code and label
      first_data_row, first_data_column
      rows    {"by": "code"|"label", "values": [...]}    what to read down
      columns {"by": "code"|"name",  "values": [...]}    what to read across
      exhaustive_rows/exhaustive_columns   require the declared roster to be the whole axis
      suppressed_zero_token + suppressed_zero_authority
                                 the literal token the source prints for a withheld zero, and
                                 the authority for reading it that way ({"kind":"sheet_note",
                                 "text": ...} asserts the note is on the sheet; {"kind":
                                 "declared","citation": ...} records that it is not)
      unit, variable, table_id, role

    Any other non-numeric cell -- including an empty one -- raises. There is no `_num()`-style
    zero fallback here (a silent zero-fill was a measured build-audit defect).
    """
    workbook = openpyxl.load_workbook(BytesIO(path.read_bytes()), read_only=True, data_only=True)
    result = []
    try:
        grids: dict[str, list[list]] = {}
        for selector in source["selectors"]:
            stats = MATRIX_STATS.setdefault(f"{source['source_id']}|{selector['line_id']}", {})
            pattern = re.compile(selector["sheet_pattern"])
            sheets = {year_number(name): name for name in workbook.sheetnames
                      if pattern.fullmatch(name)}
            required = selector.get("required_years")
            if not required:
                raise SourceError("sut_matrix_xlsx requires an explicit required_years list")
            missing = sorted(set(required) - set(sheets))
            if missing:
                raise SourceError(f"Missing year sheets {missing} in {path.name}")
            selected = []
            for year in sorted(required):
                sheet = sheets[year]
                if sheet not in grids:
                    grids[sheet] = [list(row) for row in workbook[sheet].iter_rows(values_only=True)]
                selected.extend(_sut_sheet(source, selector, sheet, year, grids[sheet], stats))
            coverage(selected, selector)
            result.extend(selected)
    finally:
        workbook.close()
    return result


def bea_api_io_json(path: Path, source: dict) -> list[dict]:
    """BEA INPUTOUTPUT API payload: one record per declared (Year, RowCode, ColCode).

    The payload is {"BEAAPI": {"Request": ..., "Results": [{"Data": [...], "Notes": [...]}]}}.
    Only the Results/Data and Results/Notes members are read; the Request block (which carries
    the caller's USERID on a BEA pull) is never opened, so no credential can reach an artifact.

    Selector contract:
      expected_table_id      asserted against every record's TableID
      expected_table_title   asserted against a Results Notes NoteText
      required_years
      rows / columns  {"by": "code", "values": [...]} | {"by": "code", "all": true,
                       "expected_count": N}
      row_type / col_type    asserted RowType / ColType when declared
      unit, variable, table_id, role

    A blank RowCode/ColCode is keyed `DESCR:<description>` so that the published total rows stay
    distinguishable from one another. Every DataValue goes through `number()`.
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    results = payload["BEAAPI"]["Results"]
    results = results if isinstance(results, list) else [results]
    if len(results) != 1:
        raise SourceError(f"Expected one Results block in {path.name}, got {len(results)}")
    data = results[0]["Data"]
    if not data:
        raise SourceError(f"{path.name}: empty Data block")
    titles = {note.get("NoteText", "").strip() for note in results[0].get("Notes", [])}
    result = []
    for selector in source["selectors"]:
        if selector["expected_table_title"] not in titles:
            raise SourceError(f"{path.name}: declared table title absent from Notes")
        required = set(selector["required_years"])
        rows_all = selector["rows"].get("all", False)
        columns_all = selector["columns"].get("all", False)
        row_values = None if rows_all else set(selector["rows"]["values"])
        column_values = None if columns_all else set(selector["columns"]["values"])
        selected, seen_rows, seen_columns = [], set(), set()
        for entry in data:
            if entry["TableID"] != selector["expected_table_id"]:
                raise SourceError(f"{path.name}: TableID {entry['TableID']!r} is not the declared "
                                  f"{selector['expected_table_id']!r}")
            year = year_number(entry["Year"])
            if year not in required:
                continue
            row_key = entry["RowCode"] or f"DESCR:{entry['RowDescr'].strip()}"
            column_key = entry["ColCode"] or f"DESCR:{entry['ColDescr'].strip()}"
            seen_rows.add(row_key)
            seen_columns.add(column_key)
            if row_values is not None and row_key not in row_values:
                continue
            if column_values is not None and column_key not in column_values:
                continue
            if "row_type" in selector and entry["RowType"] != selector["row_type"]:
                raise SourceError(f"{path.name}: RowType {entry['RowType']!r} is not the declared "
                                  f"{selector['row_type']!r}")
            if "col_type" in selector and entry["ColType"] != selector["col_type"]:
                raise SourceError(f"{path.name}: ColType {entry['ColType']!r} is not the declared "
                                  f"{selector['col_type']!r}")
            selected.append(record(source, selector, year, entry["DataValue"],
                                   f"TableID={entry['TableID']};Year={year};"
                                   f"RowCode={row_key};ColCode={column_key}",
                                   line_id=row_key, industry_id=column_key))
        for axis, spec, seen in (("rows", selector["rows"], seen_rows),
                                 ("columns", selector["columns"], seen_columns)):
            if spec.get("all", False) and spec["expected_count"] != len(seen):
                raise SourceError(f"{path.name}: {axis} roster is {len(seen)}, declared "
                                  f"{spec['expected_count']}")
            if not spec.get("all", False):
                absent = sorted(set(spec["values"]) - seen)
                if absent:
                    raise SourceError(f"{path.name}: declared {axis} absent {absent}")
        coverage(selected, selector)
        result.extend(selected)
    return result


def declared_long_csv(path: Path, source: dict) -> list[dict]:
    """Long-format CSV whose unit is declared in the selector, and asserted where the file says it.

    `long_csv` above requires either a per-row unit column or the source-level
    `metadata_evidence` + `unit_provenance` pair. The BEA API exports and the FRED extracts in
    this family carry neither shape: the BEA NIPA/Fixed-Assets exports state the unit across
    three separate columns (METRIC_NAME / CL_UNIT / UNIT_MULT) and the GDP-by-Industry and FRED
    exports state it nowhere in the file at all. This adapter makes that difference explicit
    rather than papering over it.

    Selector contract:
      where               {column: exact value} row filter
      columns             {field: column} for year, value and any of industry_id, line_id,
                          asset_id, variable, table_id, frequency, month
      year_from           {"column":..., "regex":..., "year_group":1, "month_group":2,
                           "frequency":"Q"} when the year is embedded in a date column
      unit                the unit recorded on every emitted row (required)
      unit_column + expected_unit_text   asserted per row when the file carries a unit column
      unit_declared_reason               required instead, when it does not
      required_years, variable, line_id, role
    """
    with path.open(encoding="utf-8-sig", newline="") as handle:
        preamble = [handle.readline().rstrip("\r\n") for _ in range(source.get("skip_rows", 0))]
        if "expected_preamble" in source and preamble != source["expected_preamble"]:
            raise SourceError("CSV preamble mismatch")
        raw_rows = list(csv.DictReader(handle))
    result = []
    for selector in source["selectors"]:
        if "unit_column" not in selector and not selector.get("unit_declared_reason"):
            raise SourceError("A CSV selector without a unit column must state "
                              "unit_declared_reason")
        mapping = selector.get("columns", {})
        stamp = selector.get("year_from")
        required = set(selector.get("required_years", []))
        selected = []
        for row_number, row in enumerate(raw_rows, 2):
            if any(row.get(key) != str(value) for key, value in selector.get("where", {}).items()):
                continue
            extra: dict[str, object] = {}
            if stamp:
                match = re.fullmatch(stamp["regex"], row[stamp["column"]])
                if not match:
                    raise SourceError(f"Row {row_number}: {row[stamp['column']]!r} does not match "
                                      f"the declared date pattern")
                year = year_number(match[stamp["year_group"]])
                if "month_group" in stamp:
                    extra["month"] = int(match[stamp["month_group"]])
                if "frequency" in stamp:
                    extra["frequency"] = stamp["frequency"]
            else:
                year = year_number(row[mapping["year"]])
            if required and year not in required:
                continue
            if "unit_column" in selector:
                actual = row[selector["unit_column"]]
                if actual != selector["expected_unit_text"]:
                    raise SourceError(f"CSV unit mismatch row{row_number}: {actual!r}")
            for field in ("industry_id", "line_id", "asset_id", "variable", "table_id",
                          "frequency", "month"):
                if field in mapping:
                    extra[field] = row[mapping[field]]
            if extra.get("month"):
                extra["month"] = int(extra["month"])
            selected.append(record(source, selector, year, row[mapping["value"]],
                                   f"CSVrow{row_number}", **extra))
        coverage(selected, selector)
        result.extend(selected)
    return result


_BLS_FLATFILE_CACHE: dict[str, dict] = {}
_BLS_CATALOGUE_CACHE: dict[str, list[dict]] = {}

BLS_MISSING_TOKENS = {"", "-", "(NA)", "."}


def _bls_catalogue(path: Path) -> list[dict]:
    """Read a tab-delimited BLS flat-file catalogue (ce.series, ce.datatype, ...).

    Every field is stripped: the BLS flat files pad `series_id` and `value` with spaces.
    """
    key = path.as_posix()
    if key not in _BLS_CATALOGUE_CACHE:
        if not path.exists():
            raise SourceError(f"Declared BLS catalogue absent: {key}")
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines:
            raise SourceError(f"Empty BLS catalogue: {key}")
        header = [cell.strip() for cell in lines[0].split("\t")]
        rows = []
        for line in lines[1:]:
            cells = [cell.strip() for cell in line.split("\t")]
            if len(cells) < len(header):
                cells = cells + [""] * (len(header) - len(cells))
            rows.append(dict(zip(header, cells)))
        _BLS_CATALOGUE_CACHE[key] = rows
    return _BLS_CATALOGUE_CACHE[key]


def _bls_flatfile(path: Path, wanted: set[str]) -> dict[str, dict[int, dict]]:
    """Index one `ce.data.*` flat file: {series_id: {year: {"M13": v, "months": {m: v}}}}.

    Only the declared series ids are kept; the files run to tens of megabytes and nothing
    undeclared is normalized. Missing-value tokens are dropped rather than read as numbers,
    so a year holding them cannot reach twelve months and will be rejected as partial.
    """
    key = path.as_posix() + "|" + ",".join(sorted(wanted))
    if key in _BLS_FLATFILE_CACHE:
        return _BLS_FLATFILE_CACHE[key]
    index: dict[str, dict[int, dict]] = {}
    with path.open(encoding="utf-8", errors="replace") as handle:
        header = [cell.strip() for cell in handle.readline().split("\t")]
        if header[:4] != ["series_id", "year", "period", "value"]:
            raise SourceError(f"Unexpected BLS flat-file header in {path.name}: {header}")
        for line in handle:
            cells = line.split("\t")
            if len(cells) < 4:
                continue
            series_id = cells[0].strip()
            if series_id not in wanted:
                continue
            raw_year, period, value = cells[1].strip(), cells[2].strip(), cells[3].strip()
            if not re.fullmatch(r"\d{4}", raw_year):
                raise SourceError(f"Invalid year in {path.name}: {raw_year!r}")
            year = int(raw_year)
            bucket = index.setdefault(series_id, {}).setdefault(year, {"M13": None, "months": {}})
            if value in BLS_MISSING_TOKENS:
                continue
            if period == "M13":
                if bucket["M13"] is not None:
                    raise SourceError(f"Repeated M13 for {series_id} {year} in {path.name}")
                bucket["M13"] = value
            elif re.fullmatch(r"M(0[1-9]|1[0-2])", period):
                month = int(period[1:])
                if month in bucket["months"]:
                    raise SourceError(f"Repeated {period} for {series_id} {year} in {path.name}")
                bucket["months"][month] = value
            elif re.fullmatch(r"Q0[1-5]|S0[1-3]|A01", period):
                continue  # quarterly/semiannual aggregates are not this adapter's frequency
            else:
                raise SourceError(f"Unknown BLS period {period!r} for {series_id} in {path.name}")
    _BLS_FLATFILE_CACHE[key] = index
    return index


def bls_flatfile_tsv(path: Path, source: dict) -> list[dict]:
    """BLS time-series flat file (`download.bls.gov/pub/time.series/ce/ce.data.*`) -> ANNUAL records.

    The file is tab-delimited `series_id / year / period / value / footnote_codes`, with the
    monthly observations `M01`-`M12` and, on the not-seasonally-adjusted (`CEU...`) twin, BLS's
    own annual average `M13`.

    Annual rule (FAMILY.json contract_constants.annual_from_monthly, the ONLY accepted
    value of `annual_rule`): **`M13` where BLS publishes it, otherwise the mean of exactly
    twelve monthly observations; a partial year is rejected, never averaged.** Which of the two
    produced each record is written into that record's `raw_locator` (`rule=bls_M13` or
    `rule=mean_of_12`), together with the month count, so no downstream reader has to guess.

    Selector contract:
      series_id             the exact BLS series id to read (nothing else is normalized)
      required_years        the exact annual years this selector must yield
      annual_rule           must be "M13_else_mean_of_12"
      unit                  the unit recorded on every emitted row (required)
      unit_catalogue        {"path": <catalogue file beside the data file>, "key_field",
                             "key", "text_field", "expected_text"} -- asserts the published
                             unit text of the data type against BLS's own `ce.datatype`
      unit_declared_reason  required INSTEAD of unit_catalogue when no catalogue asserts it
      series_catalogue      {"path": ..., "expected": {field: value}} -- asserts the series
                            row of `ce.series` (title, data type, industry, supersector)
      variable, line_id, table_id, role, frequency
    """
    wanted = {selector["series_id"] for selector in source["selectors"]}
    index = _bls_flatfile(path, wanted)
    result = []
    for selector in source["selectors"]:
        if selector.get("annual_rule") != "M13_else_mean_of_12":
            raise SourceError(f"bls_flatfile_tsv requires annual_rule 'M13_else_mean_of_12', "
                              f"got {selector.get('annual_rule')!r}")
        if "unit_catalogue" not in selector and not selector.get("unit_declared_reason"):
            raise SourceError("A BLS flat-file selector without a unit_catalogue must state "
                              "unit_declared_reason")
        if "unit_catalogue" in selector:
            catalogue = selector["unit_catalogue"]
            rows = _bls_catalogue(path.parent / catalogue["path"])
            matched = [row for row in rows
                       if row.get(catalogue["key_field"]) == catalogue["key"]]
            if len(matched) != 1:
                raise SourceError(f"{catalogue['path']}: {catalogue['key_field']}="
                                  f"{catalogue['key']!r} matched {len(matched)} rows")
            actual = matched[0].get(catalogue["text_field"], "")
            if actual != catalogue["expected_text"]:
                raise SourceError(f"Unit text mismatch for {selector['series_id']}: "
                                  f"{catalogue['path']} says {actual!r}, selector declares "
                                  f"{catalogue['expected_text']!r}")
        if "series_catalogue" in selector:
            catalogue = selector["series_catalogue"]
            rows = _bls_catalogue(path.parent / catalogue["path"])
            matched = [row for row in rows if row.get("series_id") == selector["series_id"]]
            if len(matched) != 1:
                raise SourceError(f"{catalogue['path']}: series {selector['series_id']} matched "
                                  f"{len(matched)} rows")
            for field, expected in catalogue["expected"].items():
                if matched[0].get(field) != expected:
                    raise SourceError(f"Series identity mismatch {selector['series_id']} "
                                      f"{field}: {matched[0].get(field)!r} is not the declared "
                                      f"{expected!r}")
        years = index.get(selector["series_id"])
        if not years:
            raise SourceError(f"Series {selector['series_id']} absent from {path.name}")
        required = selector.get("required_years")
        if not required:
            raise SourceError("bls_flatfile_tsv requires an explicit required_years list")
        selected = []
        for year in sorted(set(required)):
            bucket = years.get(year)
            if not bucket:
                raise SourceError(f"{selector['series_id']}: required year {year} absent from "
                                  f"{path.name}")
            months = bucket["months"]
            if bucket["M13"] is not None:
                value, rule = bucket["M13"], "bls_M13"
            elif len(months) == 12:
                value = sum(number(months[m]) for m in range(1, 13)) / 12.0
                rule = "mean_of_12"
            else:
                raise SourceError(
                    f"{selector['series_id']} {year}: partial year rejected -- no BLS M13 "
                    f"annual average and only {len(months)} monthly observations "
                    f"({sorted(months)}); the annual rule never averages a partial year")
            selected.append(record(source, selector, year, value,
                                   f"series={selector['series_id']};year={year};rule={rule};"
                                   f"n_months={len(months)};"
                                   f"period={'M13' if rule == 'bls_M13' else 'M01-M12'}",
                                   frequency=selector.get("frequency", "A")))
        coverage(selected, selector)
        result.extend(selected)
    return result


ADAPTERS = {"bea_xlsx": bea_xlsx, "bls_json": bls_json, "frb_txt": frb_txt,
            "csv": long_csv, "anchor_csv": long_csv, "author_xlsx": author_xlsx}

# Additive only: no adapter above is removed or redefined. `bea_hist_sut_xlsx`,
# `bea_api_long_csv` and `fred_csv` are adapter names frozen specs already use; they resolve to
# the generic implementations rather than to family-specific code.
ADAPTERS.update({"sut_matrix_xlsx": sut_matrix_xlsx, "bea_hist_sut_xlsx": sut_matrix_xlsx,
                 "bea_api_io_json": bea_api_io_json,
                 "declared_long_csv": declared_long_csv,
                 "bea_api_long_csv": declared_long_csv, "fred_csv": declared_long_csv})

# Additive only. `bls_flatfile_tsv` reads the BLS time-series flat files and emits ANNUAL
# records under the family's declared annual rule. BEA NIPA flat exports carry METRIC_NAME /
# CL_UNIT / UNIT_MULT columns, so they are read by the existing `declared_long_csv`
# (registered under the name `bea_nipa_flatfile_csv`) rather than by NIPA-specific code.
ADAPTERS.update({"bls_flatfile_tsv": bls_flatfile_tsv,
                 "bea_nipa_flatfile_csv": declared_long_csv})


def normalize(path: Path, source: dict) -> list[dict]:
    """Normalize only explicitly frozen selectors and reject identity collisions."""
    if source["adapter"] == "file_only":
        if source.get("selectors"):
            raise SourceError("file_only cannot pretend to normalize selectors")
        return []
    if source["adapter"] not in ADAPTERS:
        raise SourceError(f"Unknown adapter {source['adapter']}")
    if not source.get("selectors"):
        raise SourceError("No admitted selectors")
    rows = ADAPTERS[source["adapter"]](path, source)
    keys = [tuple(row[field] for field in FIELDS if field not in {"value", "raw_locator", "unit", "vintage"})
            for row in rows]
    if len(keys) != len(set(keys)):
        raise SourceError("Duplicate normalized identity; preserve distinct source variable IDs")
    return rows


def main() -> int:
    """Report the adapter roster. This module is a library; loading runs through load_sources.py."""
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="Print the adapter names and normalized fields")
    parser.parse_args()
    print(json.dumps({"adapters": sorted(ADAPTERS) + ["file_only"], "normalized_fields": FIELDS,
                      "note": "Selectors, ids, units and coordinates come from SOURCE_REQUESTS.json; "
                              "run loading through load_sources.py"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
