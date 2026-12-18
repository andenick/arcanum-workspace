"""
adapters.py — Robert Database Framework v1.0 per-FILE convention detection + parsing.

Each KB table CSV was produced by an HDARP/SPHDARP/Hopper agent that picked one of a
handful of *conventions* for embedding table-level metadata (title, page, units,
transliteration) alongside the data. This module sniffs the convention from the first
~12 rows, parses the file with the matching adapter, and returns an honest ``ParsedTable``.

Contract (frozen):
  - Detection is per-file signature, never assumed. Adapters are tried in the order given
    by ``enabled`` (from robertdb_config.json adapters.enabled). First confident match wins.
  - No confident match -> parse_status='unparseable' + UNPARSEABLE_CONVENTION flag. Never guess.
  - NEVER raise on bad input. Always return a ParsedTable with an honest parse_status.
  - n_rows / n_cols count DATA rows / DATA cols only (metadata + header rows excluded).
  - field_basis records the basis ('from_source' | 'mechanical' | 'not_captured') for every
    table-level metadata field the adapter actually set; harvest fills not_captured for the rest.

Public API:
    parse_table_csv(path: Path, enabled: list[str]) -> ParsedTable
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class ColumnInfo:
    col_index: int
    header_raw: str | None = None
    header_translit: str | None = None
    header_en: str | None = None
    role: str = "unknown"            # dimension|measure|metadata_embedded|unknown
    units: str | None = None
    dtype_inferred: str | None = None


@dataclass
class ParsedTable:
    convention_code: str
    parse_status: str                # ok|ragged|empty|marker_no_tables|unparseable (DB CHECK)
    is_marker_file: bool = False
    n_rows: int = 0
    n_cols: int = 0
    title_raw: str | None = None
    title_translit: str | None = None
    title_en: str | None = None
    # extra non-RU/EN title (e.g. French) — harvest appends to table_notes as 'title_<lang>: ...'
    title_other: str | None = None
    title_other_lang: str | None = None
    page: str | None = None
    page_basis: str | None = None    # exact|approx|chunk_derived|not_captured
    units: str | None = None
    footnotes: str | None = None
    headers: list[ColumnInfo] = field(default_factory=list)
    field_basis: dict[str, str] = field(default_factory=dict)
    flags: list[tuple[str, str, str]] = field(default_factory=list)  # (flag_code, severity, detail)

    def flag(self, code: str, severity: str, detail: str = "") -> None:
        self.flags.append((code, severity, detail))


# ---------------------------------------------------------------------------
# Low-level helpers: encoding, delimiter, reading
# ---------------------------------------------------------------------------

_ENCODINGS = ("utf-8-sig", "utf-8", "cp1251", "latin-1")
_CYRILLIC_RE = re.compile(r"[Ѐ-ӿԀ-ԯꙀ-ꚟ]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def _read_text(path: Path) -> tuple[str | None, str | None]:
    """Read file trying the encoding ladder. Returns (text, encoding_used).
    On total failure returns (None, None) — caller emits 'empty'/'unparseable'."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None, None
    if not raw.strip():
        return "", None
    for enc in _ENCODINGS:
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    # latin-1 never fails, but be defensive:
    return raw.decode("latin-1", errors="replace"), "latin-1"


def _sniff_delimiter(sample: str) -> str:
    """Pick a delimiter. Real KB files are overwhelmingly comma, but some
    (e.g. agr_stat_1893) use semicolons. Decide from the first few non-empty lines."""
    lines = [ln for ln in sample.splitlines() if ln.strip()][:8]
    if not lines:
        return ","
    candidates = {",": 0, ";": 0, "\t": 0}
    for ln in lines:
        for d in candidates:
            candidates[d] += ln.count(d)
    # require a delimiter to appear on most lines, else default comma
    best = max(candidates, key=lambda d: candidates[d])
    if candidates[best] == 0:
        return ","
    # tie-break: comma wins unless semicolon clearly dominates
    if best == ";" and candidates[";"] > candidates[","] * 1.5:
        return ";"
    if best == "\t" and candidates["\t"] > candidates[","]:
        return "\t"
    return "," if candidates[","] > 0 else best


def _parse_rows(text: str, delimiter: str) -> list[list[str]]:
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    # strip a trailing fully-empty row artifact
    while rows and all((c is None or c == "") for c in rows[-1]):
        rows.pop()
    return rows


def is_cyrillic_dominant(s: str | None, threshold: float = 0.30) -> bool:
    if not s:
        return False
    cyr = len(_CYRILLIC_RE.findall(s))
    letters = cyr + len(_LATIN_RE.findall(s))
    if letters == 0:
        return False
    return (cyr / letters) >= threshold


def _is_ascii_dominant(s: str | None) -> bool:
    if not s:
        return False
    cyr = len(_CYRILLIC_RE.findall(s))
    lat = len(_LATIN_RE.findall(s))
    return lat > 0 and lat >= cyr


def _has_translit_marks(s: str | None) -> bool:
    """Transliteration rows often carry apostrophes / diacritics and are latin-script."""
    if not s:
        return False
    if is_cyrillic_dominant(s):
        return False
    return bool(_LATIN_RE.search(s))


def _norm(s: str | None) -> str:
    return (s or "").strip().lower()


def _clean(s: str | None) -> str | None:
    if s is None:
        return None
    s = s.strip()
    return s or None


# Combined "RU — EN" cells like "Вывоз ... — Exports from Russia ...".
_EMDASH_SPLIT = re.compile(r"\s+[—–-]{1,2}\s+")


def split_bilingual_title(cell: str) -> tuple[str, str | None]:
    """If a title cell is 'Cyrillic-part — ASCII-part', split it.
    Returns (raw, en) where en is None when no confident split is found."""
    if not cell:
        return cell, None
    parts = _EMDASH_SPLIT.split(cell)
    if len(parts) == 2:
        left, right = parts[0].strip(), parts[1].strip()
        if is_cyrillic_dominant(left) and _is_ascii_dominant(right):
            return left, right
    return cell, None


# ---------------------------------------------------------------------------
# dtype inference
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^-?\d{1,3}(?:[ ,]\d{3})*$|^-?\d+$")
_NUM_RE = re.compile(r"^-?\d{1,3}(?:[ ,]\d{3})*(?:[.,]\d+)?$|^-?\d*[.,]\d+$")
_YEAR_RE = re.compile(r"^(1[5-9]\d{2}|20\d{2})$")
_DATE_RE = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}$")
_NULLISH = {"", "-", "—", "–", "n/a", "na", "...", "…", "x", "*"}


def infer_dtype(values: list[str]) -> str:
    """Infer column dtype from sampled cell values (already up to 50)."""
    seen = set()
    nonnull = 0
    for v in values:
        s = (v or "").strip()
        if s.lower() in _NULLISH:
            continue
        nonnull += 1
        if _YEAR_RE.match(s):
            seen.add("year")
        elif _DATE_RE.match(s):
            seen.add("date")
        elif _INT_RE.match(s):
            seen.add("integer")
        elif _NUM_RE.match(s):
            seen.add("number")
        else:
            seen.add("string")
    if nonnull == 0:
        return "empty"
    if len(seen) == 1:
        return next(iter(seen))
    # collapse numeric family
    if seen <= {"integer", "number", "year"}:
        if seen == {"year"}:
            return "year"
        return "number" if "number" in seen else "integer"
    return "mixed"


# ---------------------------------------------------------------------------
# Metadata-column vocabulary (Alpha meta_cols_embedded / marker)
# ---------------------------------------------------------------------------

_META_COL_NAMES = {
    "table_id", "source_doc", "chunk", "page_approx", "page_in_chunk",
    "table_title", "note", "notes", "doc_page", "source_page",
}
_NO_TABLES_RE = re.compile(r"\bno\s+tables?\b", re.IGNORECASE)


def _grid_width(rows: list[list[str]]) -> int:
    return max((len(r) for r in rows), default=0)


def _ragged(rows: list[list[str]]) -> bool:
    widths = {len(r) for r in rows if any(c.strip() for c in r)}
    return len(widths) > 1


def _populated_width(row: list[str]) -> int:
    """Number of non-empty cells in a row."""
    return sum(1 for c in row if (c or "").strip())


def _modal_populated_width(rows: list[list[str]]) -> int:
    """Most common non-empty-cell width across populated rows. Ties break toward the
    WIDER width (a genuine grid is rarely narrower than its most common row)."""
    counts: dict[int, int] = {}
    for r in rows:
        w = _populated_width(r)
        if w:
            counts[w] = counts.get(w, 0) + 1
    if not counts:
        return 0
    return max(counts, key=lambda w: (counts[w], w))


def _strip_leading_preamble(rows: list[list[str]]) -> list[list[str]]:
    """Drop leading single-populated-cell 'preamble' rows (a comma-free title/caption
    line sitting above the real grid) so the header is detected as the first
    modal-width row rather than the 1-column title.

    Real KB CSVs sometimes lead with a delimiter-free title row, e.g.

        Table 5: Bank assets, 1900-1950     <- one cell, no commas
        year,assets,liabilities,equity      <- the real header
        1900,100,80,20
        ...

    Without this, the plain/source_page/multirow adapters take row 0 as the header and
    report n_cols=1 for a genuinely multi-column table (the harvest n_cols undercount
    an earlier review flagged). We only strip when the table's MODAL
    populated width is >1: a genuinely single-column table (modal width 1) is returned
    unchanged, and stripping stops at the first row that is not a lone populated cell
    (so real data is never discarded). Forward-only header-detection fix."""
    if _modal_populated_width(rows) <= 1:
        return rows
    n = 0
    for r in rows:
        if _populated_width(r) == 1:
            n += 1
        else:
            break
    return rows[n:] if n else rows


def _build_columns(header: list[str], data_rows: list[list[str]],
                   roles: list[str] | None = None) -> list[ColumnInfo]:
    cols: list[ColumnInfo] = []
    width = len(header)
    for i in range(width):
        sample = [r[i] if i < len(r) else "" for r in data_rows[:50]]
        ci = ColumnInfo(
            col_index=i,
            header_raw=_clean(header[i]) if i < len(header) else None,
            role=(roles[i] if roles and i < len(roles) else "unknown"),
            dtype_inferred=infer_dtype(sample),
        )
        cols.append(ci)
    return cols


# ---------------------------------------------------------------------------
# Convention adapters. Each returns a ParsedTable or None (no confident match).
# Signature: adapter(rows, ctx) -> ParsedTable | None
# ctx carries delimiter + encoding for flag detail.
# ---------------------------------------------------------------------------


def _enc_flag(pt: ParsedTable, encoding: str | None) -> None:
    if encoding and encoding not in ("utf-8", "utf-8-sig"):
        pt.flag("NONSTANDARD_ENCODING", "info", f"decoded as {encoding}")


def _header_looks_meta(header: list[str]) -> int:
    """How many leading header cells are recognised metadata column names."""
    n = 0
    for h in header:
        if _norm(h) in _META_COL_NAMES:
            n += 1
        else:
            break
    return n


# --- 1. marker_no_tables ---------------------------------------------------

def _adapt_marker_no_tables(rows, ctx) -> ParsedTable | None:
    if not rows:
        return None
    header = rows[0]
    hnorm = [_norm(h) for h in header]
    if "table_title" not in hnorm and "note" not in hnorm and "notes" not in hnorm:
        return None
    # must actually contain a NO TABLES marker somewhere in the data cells
    body = rows[1:]
    marker_hit = any(_NO_TABLES_RE.search(c or "") for r in body for c in r)
    if not marker_hit:
        return None
    pt = ParsedTable(convention_code="marker_no_tables", parse_status="marker_no_tables",
                     is_marker_file=True, n_rows=0, n_cols=0)
    title_idx = hnorm.index("table_title") if "table_title" in hnorm else None
    page_idx = hnorm.index("page_in_chunk") if "page_in_chunk" in hnorm else None
    first = body[0] if body else []
    if title_idx is not None and title_idx < len(first):
        t = _clean(first[title_idx])
        if t:
            pt.title_raw = t
            pt.field_basis["title_raw"] = "from_source"
    if page_idx is not None and page_idx < len(first):
        p = _clean(first[page_idx])
        if p and p.lower() not in ("n/a", "na", ""):
            pt.page = p
            pt.page_basis = "chunk_derived"
            pt.field_basis["page"] = "from_source"
    return pt


# --- 2/3. meta_cols_embedded  &  meta_stub_only ----------------------------

def _adapt_meta_cols_embedded(rows, ctx) -> ParsedTable | None:
    if not rows:
        return None
    header = rows[0]
    n_meta = _header_looks_meta(header)
    # need at least table_id-style leading metadata column to qualify
    if n_meta == 0 or _norm(header[0]) not in {"table_id"}:
        return None
    hnorm = [_norm(h) for h in header]
    body = [r for r in rows[1:] if any((c or "").strip() for c in r)]
    data_col_idx = list(range(n_meta, len(header)))

    # meta_stub_only: zero data columns
    if not data_col_idx:
        pt = ParsedTable(convention_code="meta_stub_only", parse_status="ok",
                         n_rows=0, n_cols=0)
        _extract_meta_cols_fields(pt, header, hnorm, body, n_meta)
        # EMPTY_TABLE only if not a no-tables marker (markers handled earlier)
        pt.flag("EMPTY_TABLE", "info", "metadata stub: no data columns")
        return pt

    pt = ParsedTable(convention_code="meta_cols_embedded", parse_status="ok")
    _extract_meta_cols_fields(pt, header, hnorm, body, n_meta)

    # data rows = body rows that carry any non-empty data cell
    data_rows = []
    for r in body:
        cells = [r[i] if i < len(r) else "" for i in data_col_idx]
        if any((c or "").strip() for c in cells):
            data_rows.append(r)

    if _ragged(rows[1:]):
        pt.parse_status = "ragged"
        pt.flag("RAGGED_ROWS", "warn", "rows of differing width")

    if not data_rows:
        # only metadata rows present -> treat as stub
        pt.convention_code = "meta_stub_only"
        pt.n_rows = 0
        pt.n_cols = 0
        pt.flag("EMPTY_TABLE", "info", "metadata header present but no data rows")
        return pt

    # build columns: metadata cols flagged role='metadata_embedded', rest are data
    roles = ["metadata_embedded"] * n_meta + ["dimension"] * (len(header) - n_meta)
    data_grid = [[(r[i] if i < len(r) else "") for i in range(len(header))] for r in data_rows]
    cols = _build_columns(header, data_grid, roles)
    # data columns get dimension/measure split by dtype
    for i in data_col_idx:
        if cols[i].dtype_inferred in ("integer", "number"):
            cols[i].role = "measure"
        else:
            cols[i].role = "dimension"
    pt.headers = cols
    pt.n_cols = len(data_col_idx)
    pt.n_rows = len(data_rows)
    pt.flag("METADATA_EMBEDDED_IN_DATA", "info",
            f"{n_meta} metadata column(s) embedded in data grid")
    return pt


def _extract_meta_cols_fields(pt, header, hnorm, body, n_meta) -> None:
    first = body[0] if body else []

    def col(name):
        if name in hnorm:
            i = hnorm.index(name)
            if i < len(first):
                return _clean(first[i])
        return None

    title = col("table_title")
    if title:
        raw, en = split_bilingual_title(title)
        pt.title_raw = raw
        pt.field_basis["title_raw"] = "from_source"
        if en:
            pt.title_en = en
            pt.field_basis["title_en"] = "from_source"
    # page from page_approx (~45 -> 45, approx) or page_in_chunk
    pa = col("page_approx")
    if pa:
        cleaned = pa.lstrip("~").strip()
        cleaned = re.sub(r"^p\.?\s*", "", cleaned, flags=re.IGNORECASE)
        if cleaned and cleaned.lower() not in ("n/a", "na"):
            pt.page = cleaned
            pt.page_basis = "approx"
            pt.field_basis["page"] = "from_source"
            pt.flag("PAGE_APPROXIMATE", "info", f"page_approx={pa!r}")
    elif col("page_in_chunk") and col("page_in_chunk").lower() not in ("n/a", "na"):
        pt.page = col("page_in_chunk")
        pt.page_basis = "chunk_derived"
        pt.field_basis["page"] = "from_source"


# --- 4. meta_block_then_data (Examplia) ----------------------------------------

# Key-value metadata keys observed in real files.
_KV_KEYS = {
    "table_title": "title_raw",
    "table_title_transliteration": "title_translit",
    "table_title_english": "title_en",
    "title": "title_raw",
    "title_ru": "title_raw",
    "title_en": "title_en",
    "title_english": "title_en",
    "title_translit": "title_translit",
    "title_transliteration": "title_translit",
    "title_fr": "_title_fr",
    "title_french": "_title_fr",
    "source_page": "page",
    "page": "page",
    "data_as_of": "_data_as_of",
    "unit": "units",
    "units": "units",
}


def _adapt_meta_block_then_data(rows, ctx) -> ParsedTable | None:
    if len(rows) < 2:
        return None

    # Variant A: key-value block. Rows of form [key, value] where key is a known
    # metadata key; block ends at first blank row.
    if _looks_like_kv_block(rows):
        return _parse_kv_block(rows, ctx)

    # Variant B: single metadata header row + single values row, then blank, then data.
    return _parse_row_pair_block(rows, ctx)


def _looks_like_kv_block(rows) -> bool:
    hits = 0
    for r in rows[:8]:
        if not r:
            continue
        key = _norm(r[0])
        if key == "":
            break
        if key in _KV_KEYS:
            hits += 1
        else:
            # a non-key first cell that is not blank breaks the kv interpretation
            # (unless it's the very first and it's table_title etc — already covered)
            if hits == 0:
                return False
            break
    return hits >= 2


def _split_block(rows) -> tuple[list[list[str]], list[list[str]]]:
    """Split into (meta_block, data_rows) at the first fully-blank row."""
    blank = None
    for i, r in enumerate(rows):
        if not any((c or "").strip() for c in r):
            blank = i
            break
    if blank is None:
        return rows, []
    meta = rows[:blank]
    data = [r for r in rows[blank + 1:] if any((c or "").strip() for c in r)]
    return meta, data


def _parse_kv_block(rows, ctx) -> ParsedTable:
    meta, data = _split_block(rows)
    pt = ParsedTable(convention_code="meta_block_then_data", parse_status="ok")
    fr_title = None
    for r in meta:
        if not r:
            continue
        key = _norm(r[0])
        target = _KV_KEYS.get(key)
        if not target:
            continue
        val = _clean(r[1]) if len(r) > 1 else None
        if val is None:
            continue
        if target == "_title_fr":
            fr_title = val
        elif target == "_data_as_of":
            # store as period_coverage-ish note; keep in footnotes? attach to table_notes via title_other? No.
            # period coverage is a real metadata field — record into footnotes detail only if useful.
            pt.footnotes = (pt.footnotes + " | " if pt.footnotes else "") + f"data_as_of: {val}"
            pt.field_basis["footnotes"] = "from_source"
        elif target == "page":
            pt.page = _normalize_page(val)
            pt.page_basis = "exact"
            pt.field_basis["page"] = "from_source"
        elif target == "title_raw":
            raw, en = split_bilingual_title(val)
            pt.title_raw = raw
            pt.field_basis["title_raw"] = "from_source"
            if en and not pt.title_en:
                pt.title_en = en
                pt.field_basis["title_en"] = "from_source"
        else:  # title_translit, title_en, units
            setattr(pt, target, val)
            pt.field_basis[target] = "from_source"
    if fr_title and not pt.title_en:
        pt.title_other = fr_title
        pt.title_other_lang = "fr"
    _finalize_data_grid(pt, data, ctx)
    return pt


def _parse_row_pair_block(rows, ctx) -> ParsedTable | None:
    """First row = metadata field-names, second row = their values, blank, then data.
    Recognised only when row 0 is a metadata field-name header and a blank separator
    exists before the real table."""
    header = rows[0]
    hnorm = [_norm(h) for h in header]
    META_HEADER_SETS = (
        {"chunk", "table", "title", "source_page"},
        {"table_id", "source_page", "title_ru", "title_fr"},
        {"table_id", "source_page", "title_ru", "title_en"},
        {"chunk", "table", "title"},
    )
    hset = set(hnorm)
    matched = any(s <= hset for s in META_HEADER_SETS)
    if not matched:
        return None
    if len(rows) < 2:
        return None
    # need a blank separator within the first few rows (meta header + values then blank)
    meta, data = _split_block(rows)
    if not data or len(meta) < 2:
        return None
    values = meta[1]

    def mv(name):
        if name in hnorm:
            i = hnorm.index(name)
            if i < len(values):
                return _clean(values[i])
        return None

    pt = ParsedTable(convention_code="meta_block_then_data", parse_status="ok")
    title = mv("title") or mv("title_ru")
    if title:
        raw, en = split_bilingual_title(title)
        pt.title_raw = raw
        pt.field_basis["title_raw"] = "from_source"
        if en:
            pt.title_en = en
            pt.field_basis["title_en"] = "from_source"
    if mv("title_en"):
        pt.title_en = mv("title_en")
        pt.field_basis["title_en"] = "from_source"
    if mv("title_fr"):
        if not pt.title_en:
            pt.title_other = mv("title_fr")
            pt.title_other_lang = "fr"
    sp = mv("source_page")
    if sp:
        pt.page = _normalize_page(sp)
        pt.page_basis = "exact"
        pt.field_basis["page"] = "from_source"
    _finalize_data_grid(pt, data, ctx)
    return pt


def _normalize_page(val: str) -> str:
    """'1 (document page 1)' -> '1'; 'XI' stays; 'pp. 42-43' stays."""
    val = val.strip()
    m = re.match(r"^([0-9ivxlcIVXLC]+(?:[-–][0-9ivxlcIVXLC]+)?)\b", val)
    if m:
        return m.group(1)
    return val


# --- 5. multirow_header ----------------------------------------------------

def _adapt_multirow_header(rows, ctx) -> ParsedTable | None:
    """Plain CSV (no meta block) whose first 2-3 rows are parallel header rows:
    row1 Cyrillic-dominant, row2 transliteration, row3 English (or 2-row RU+EN)."""
    # If there is a metadata key-value or meta-col header, defer to those adapters.
    if not rows:
        return None
    rows = _strip_leading_preamble(rows)  # drop a delimiter-free leading title row
    if len(rows) < 4:
        return None
    if _header_looks_meta(rows[0]) > 0 or _norm(rows[0][0]) in _KV_KEYS:
        return None
    width = _grid_width(rows[:6])
    if width < 2:
        return None
    r0 = rows[0]
    if not is_cyrillic_dominant(" ".join(r0)):
        return None
    # candidate header rows
    h_translit = None
    h_en = None
    n_header = 1
    if len(rows) >= 3 and _row_is_translit(rows[1], r0) and not _row_is_data(rows[1]):
        h_translit = rows[1]
        n_header = 2
        if len(rows) >= 4 and _row_is_english(rows[2]) and not _row_is_data(rows[2]):
            h_en = rows[2]
            n_header = 3
    elif len(rows) >= 3 and _row_is_english(rows[1]) and not _row_is_data(rows[1]):
        h_en = rows[1]
        n_header = 2
    if n_header == 1:
        return None  # only one header row -> let source_page/plain handle it

    data = [r for r in rows[n_header:] if any((c or "").strip() for c in r)]
    if not data:
        return None
    pt = ParsedTable(convention_code="multirow_header", parse_status="ok")
    cols: list[ColumnInfo] = []
    for i in range(width):
        sample = [r[i] if i < len(r) else "" for r in data[:50]]
        dt = infer_dtype(sample)
        cols.append(ColumnInfo(
            col_index=i,
            header_raw=_clean(r0[i]) if i < len(r0) else None,
            header_translit=_clean(h_translit[i]) if h_translit and i < len(h_translit) else None,
            header_en=_clean(h_en[i]) if h_en and i < len(h_en) else None,
            role=("measure" if dt in ("integer", "number", "year") else "dimension"),
            dtype_inferred=dt,
        ))
    pt.headers = cols
    pt.n_cols = width
    pt.n_rows = len(data)
    if _ragged(rows[n_header:]):
        pt.parse_status = "ragged"
        pt.flag("RAGGED_ROWS", "warn", "rows of differing width")
    pt.flag("TRANSLATION_UNCERTAIN", "info",
            f"{n_header}-row multilingual header merged") if h_en else None
    return pt


def _label_cell(row) -> str:
    """The first non-empty cell of a header/data row — the stub/label column.
    Multilingual header rows differ in this textual cell; data cells are numeric
    in both the header and the body, so they cannot distinguish the two."""
    for c in row:
        if (c or "").strip():
            return c.strip()
    return ""


def _row_is_translit(row, cyr_row) -> bool:
    """A transliteration header row: its LABEL cell is latin-script (with translit
    marks) and not Cyrillic, while the reference row's label was Cyrillic."""
    label = _label_cell(row)
    if not label:
        return False
    return _has_translit_marks(label) and not is_cyrillic_dominant(label)


def _row_is_english(row) -> bool:
    label = _label_cell(row)
    if not label:
        return False
    return _is_ascii_dominant(label) and not is_cyrillic_dominant(label) and bool(_LATIN_RE.search(label))


def _row_is_data(row) -> bool:
    """A row whose LABEL (first textual) cell is itself numeric is a data row,
    not a header. Header rows have a textual stub/label in the first column even
    when every other cell is a year/number."""
    label = _label_cell(row)
    if not label:
        return False
    s = label.replace(" ", "")
    return bool(_NUM_RE.match(s) or _INT_RE.match(s) or _YEAR_RE.match(s))


# --- 6. source_page_col ----------------------------------------------------

def _adapt_source_page_col(rows, ctx) -> ParsedTable | None:
    """Plain data CSV whose header includes a source_page / source / page attribution
    column. Keep it as a data column (role='dimension'), but lift page from it when
    the value is constant down the rows."""
    if not rows:
        return None
    rows = _strip_leading_preamble(rows)  # drop a delimiter-free leading title row
    if len(rows) < 2:
        return None
    header = rows[0]
    hnorm = [_norm(h) for h in header]
    attr_cols = [i for i, h in enumerate(hnorm)
                 if h in ("source_page", "source", "page", "doc_page", "page_start", "page_no")]
    if not attr_cols:
        return None
    # must not be the meta_cols_embedded signature (leading table_id) — that adapter
    # runs earlier and owns those files. Leading chunk/doc_page cols are fine here.
    if _norm(header[0]) == "table_id":
        return None
    data = [r for r in rows[1:] if any((c or "").strip() for c in r)]
    if not data:
        return None
    pt = ParsedTable(convention_code="source_page_col", parse_status="ok")
    # lift page if a source_page-ish column is constant
    pidx = attr_cols[0]
    vals = {_clean(r[pidx]) for r in data if pidx < len(r) and _clean(r[pidx])}
    if len(vals) == 1:
        pt.page = _normalize_page(next(iter(vals)))
        pt.page_basis = "exact"
        pt.field_basis["page"] = "from_source"
    data_grid = [[(r[i] if i < len(r) else "") for i in range(len(header))] for r in data]
    cols = _build_columns(header, data_grid)
    for ci in cols:
        if ci.dtype_inferred in ("integer", "number", "year"):
            ci.role = "measure"
        else:
            ci.role = "dimension"
    pt.headers = cols
    pt.n_cols = len(header)
    pt.n_rows = len(data)
    if _ragged(rows[1:]):
        pt.parse_status = "ragged"
        pt.flag("RAGGED_ROWS", "warn", "rows of differing width")
    return pt


# --- 7. plain_data (fallback) ----------------------------------------------

def _adapt_plain_data(rows, ctx) -> ParsedTable | None:
    if not rows:
        return None
    rows = _strip_leading_preamble(rows)  # drop a delimiter-free leading title row
    if not rows:
        return None
    header = rows[0]
    data = [r for r in rows[1:] if any((c or "").strip() for c in r)]
    pt = ParsedTable(convention_code="plain_data", parse_status="ok")
    if not data:
        pt.parse_status = "ok"
        pt.n_rows = 0
        pt.n_cols = len([h for h in header if (h or "").strip()])
        pt.flag("EMPTY_TABLE", "info", "header only, no data rows")
        return pt
    data_grid = [[(r[i] if i < len(r) else "") for i in range(len(header))] for r in data]
    cols = _build_columns(header, data_grid)
    for ci in cols:
        if ci.dtype_inferred in ("integer", "number", "year"):
            ci.role = "measure"
        else:
            ci.role = "dimension"
    pt.headers = cols
    pt.n_cols = len(header)
    pt.n_rows = len(data)
    if _ragged(rows[1:]):
        pt.parse_status = "ragged"
        pt.flag("RAGGED_ROWS", "warn", "rows of differing width")
    # plain_data captures no table-level metadata -> all standard fields not_captured
    # (harvest fills not_captured rows for the standard fields adapter didn't set)
    return pt


# --- cover_sheet_stub ---------
# Hopper captures the OTS / Comptroller examination-program cover-sheet field block
# ("Exam Date / Prepared By / Reviewed By / Docket #", sometimes with a "page N of M"
# counter or "[click&type]" form fillers) as a table on every program page — 880 such
# tables in a real harvest, a deterministic false positive. Verdict `empty` with
# convention_code `cover_sheet_stub` is content-derived (re-harvest stable); the publish
# predicate excludes it because it is not in ('ok','ragged'). Rollback: remove this block and the _ADAPTERS entry
# (backup adapters.py.bak_pre_cp01_20260907).
_STUB_LABELS = {
    "exam date", "prepared by", "reviewed by", "reviewer", "docket", "docket no",
    "docket number", "entity name", "institution", "city, state", "city", "state",
}
_STUB_FILLER_RE = re.compile(r"^(page \d+ of \d+|\[click&type\]|\[click & type\])$")


def _norm_stub_cell(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "")).strip().lower()
    return s.rstrip(":#").strip()


def _adapt_cover_sheet_stub(rows, ctx) -> ParsedTable | None:
    cells = [_norm_stub_cell(c) for r in rows for c in r]
    cells = [c for c in cells if c and not _STUB_FILLER_RE.match(c)]
    if not cells or len(cells) > 8:
        return None
    if not {"exam date", "docket"} & set(cells) or "exam date" not in cells:
        return None
    if not all(c in _STUB_LABELS for c in cells):
        return None
    if not ({"docket", "docket no", "docket number"} & set(cells)):
        return None
    # parse_status must satisfy the xtables CHECK constraint ('ok','ragged','empty',
    # 'marker_no_tables','unparseable'); a cover sheet has zero data rows, so 'empty' is the
    # honest in-vocabulary verdict. The stub identity lives in convention_code + the flag.
    pt = ParsedTable(convention_code="cover_sheet_stub", parse_status="empty", n_rows=0, n_cols=0)
    pt.flag("COVER_SHEET_STUB", "info",
            "OTS/Comptroller exam-program cover-sheet field block captured as a table; excluded from publish")
    return pt


_ADAPTERS = {
    "cover_sheet_stub": _adapt_cover_sheet_stub,
    "marker_no_tables": _adapt_marker_no_tables,
    "meta_block_then_data": _adapt_meta_block_then_data,
    "meta_cols_embedded": _adapt_meta_cols_embedded,
    "meta_stub_only": None,  # produced by meta_cols_embedded path; no standalone sniff
    "multirow_header": _adapt_multirow_header,
    "source_page_col": _adapt_source_page_col,
    "plain_data": _adapt_plain_data,
}


def _finalize_data_grid(pt: ParsedTable, data: list[list[str]], ctx) -> None:
    """Given the real data block (header row + data rows) build columns.
    Detects an optional multi-row header (RU/translit/EN) inside the data block."""
    data = [r for r in data if any((c or "").strip() for c in r)]
    if not data:
        pt.n_rows = 0
        pt.n_cols = 0
        pt.flag("EMPTY_TABLE", "info", "metadata block present but no data rows")
        return
    width = _grid_width(data)
    # detect a multilingual header trio/duo at the top of the data block
    r0 = data[0]
    h_translit = None
    h_en = None
    n_head = 1
    if is_cyrillic_dominant(" ".join(r0)):
        if len(data) >= 3 and _row_is_translit(data[1], r0) and not _row_is_data(data[1]):
            h_translit = data[1]
            n_head = 2
            if len(data) >= 4 and _row_is_english(data[2]) and not _row_is_data(data[2]):
                h_en = data[2]
                n_head = 3
        elif len(data) >= 3 and _row_is_english(data[1]) and not _row_is_data(data[1]):
            h_en = data[1]
            n_head = 2
    body = [r for r in data[n_head:] if any((c or "").strip() for c in r)]
    if not body:
        # header rows only
        body = data[1:]
        n_head = 1
        h_translit = h_en = None
    cols: list[ColumnInfo] = []
    for i in range(width):
        sample = [r[i] if i < len(r) else "" for r in body[:50]]
        dt = infer_dtype(sample)
        cols.append(ColumnInfo(
            col_index=i,
            header_raw=_clean(r0[i]) if i < len(r0) else None,
            header_translit=_clean(h_translit[i]) if h_translit and i < len(h_translit) else None,
            header_en=_clean(h_en[i]) if h_en and i < len(h_en) else None,
            role=("measure" if dt in ("integer", "number", "year") else "dimension"),
            dtype_inferred=dt,
        ))
    pt.headers = cols
    pt.n_cols = width
    pt.n_rows = len(body)
    if _ragged(data[n_head:]):
        pt.parse_status = "ragged"
        pt.flag("RAGGED_ROWS", "warn", "rows of differing width in data block")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def parse_table_csv(path: Path, enabled: list[str]) -> ParsedTable:
    """Detect convention and parse. Never raises; returns an honest ParsedTable."""
    path = Path(path)
    text, encoding = _read_text(path)

    if text is None:
        pt = ParsedTable(convention_code="none", parse_status="unparseable")
        pt.flag("UNPARSEABLE_CONVENTION", "error", "file could not be read")
        return pt
    if text.strip() == "":
        pt = ParsedTable(convention_code="none", parse_status="empty")
        pt.flag("EMPTY_TABLE", "warn", "file is empty")
        return pt

    # Filename convention: NO_TABLES_*.csv is a marker artifact regardless of its
    # internal layout — HDARP emits several marker shapes (structured rows,
    # key-value pairs, prose notes incl. superseded-marker notices) and only the
    # structured shape is content-sniffable.
    if "marker_no_tables" in enabled and path.name.upper().startswith("NO_TABLES"):
        pt = ParsedTable(convention_code="marker_no_tables", parse_status="marker_no_tables",
                         is_marker_file=True, n_rows=0, n_cols=0)
        first_line = text.strip().splitlines()[0][:200]
        _attach_parse_note(pt, f"filename marker; first line: {first_line}")
        return pt

    delimiter = _sniff_delimiter(text[:4000])
    try:
        rows = _parse_rows(text, delimiter)
    except (csv.Error, Exception):
        pt = ParsedTable(convention_code="none", parse_status="unparseable")
        pt.flag("UNPARSEABLE_CONVENTION", "error", "csv.reader failed")
        return pt

    if not rows:
        pt = ParsedTable(convention_code="none", parse_status="empty")
        pt.flag("EMPTY_TABLE", "warn", "no rows after parse")
        return pt

    ctx = {"delimiter": delimiter, "encoding": encoding}

    for code in enabled:
        adapter = _ADAPTERS.get(code)
        if adapter is None:
            continue
        try:
            pt = adapter(rows, ctx)
        except Exception as e:  # an adapter bug must never crash the harvest
            pt = None
            _last_err = e
        if pt is not None:
            # record encoding + delimiter on an in-vocabulary info flag if non-default
            notes = []
            if encoding and encoding not in ("utf-8", "utf-8-sig"):
                notes.append(f"encoding={encoding}")
            if delimiter != ",":
                notes.append(f"delimiter={delimiter!r}")
            if notes:
                _attach_parse_note(pt, "; ".join(notes))
            return pt

    # nothing matched
    pt = ParsedTable(convention_code="none", parse_status="unparseable")
    pt.flag("UNPARSEABLE_CONVENTION", "error",
            f"no enabled adapter matched (delimiter={delimiter!r}, encoding={encoding})")
    return pt


def _attach_parse_note(pt: ParsedTable, note: str) -> None:
    """Carry encoding/delimiter parse notes on the dedicated info flag."""
    pt.flag("NONSTANDARD_ENCODING", "info", f"parse note: {note}")
