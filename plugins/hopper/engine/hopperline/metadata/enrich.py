"""Hopper Line — online bibliographic enrichment client (master-plan §3, §5, Phase 6/9).

Turn a *partial* captured catalog record (a :class:`~hopperline.metadata.schema.MetadataRecord`
produced by the offline Stage-2 VLM pass) into a *complete* one by querying free,
public, read-only bibliographic APIs keyed by the record's already-validated
identifiers.

DESIGN CONTRACT (non-negotiable):
  * **CPU + NETWORK only.** No GPU, no models. stdlib ``urllib``/``json`` only —
    zero third-party HTTP dependency.
  * **ADDITIVE + DEFAULT-OFF.** :func:`enrich_record` is a *no-op* unless called
    with ``online=True``. With ``online=False`` (the default) the input record is
    returned unchanged.
  * **NEVER overwrite a high-confidence CAPTURED value with a lower-confidence API
    value.** The merge only fills ``None`` / ``NOT_CAPTURED`` / empty fields, or
    *upgrades* a value whose recorded confidence is below the API tier's confidence.
    Every fill records the winning source in ``_meta.provenance[field]`` and a
    ``_meta.confidence[field]``.
  * **Graceful failure.** Any network error, timeout, non-200, or unparseable body
    makes a client return ``None`` — never raises out of :func:`enrich_record`.
  * **Polite.** A descriptive ``User-Agent`` carrying a contact email is sent on
    every request; Crossref/LoC get the ``mailto`` polite-pool param; a
    ``min_interval_s`` throttle (default 1.0s) spaces *live* calls; an on-disk JSON
    cache keyed by isbn/doi/lccn avoids re-hitting the APIs.

The four clients (Open Library, Google Books, Crossref, LoC SRU) each take the
*fetch function* as an injectable seam (``fetch=...``) so the unit tests can run
fully offline by monkeypatching a stub in. The default fetch is :func:`_http_get`.

API response shapes are documented inline. Where a shape is uncertain (notably the
LoC SRU MARCXML payload, whose record envelope varies), the parser is written
defensively — it extracts the fields it can recognize and otherwise degrades to
returning the raw record plus whatever was parsed, and **never crashes**.
"""
from __future__ import annotations

import json
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from .identifiers import normalize_isbn, normalize_lccn, validate_doi
from .schema import NOT_CAPTURED, Contributor, MetadataRecord, new_record

# --------------------------------------------------------------------------- #
# Confidence tiers per source (master-plan §3 enrichment order).
# Open Library is the richest free source and ranked first; the others fill gaps.
# These are the confidences *stamped on an API-sourced fill*. A CAPTURED field is
# only overwritten if its existing confidence is strictly below the API tier — i.e.
# a high-confidence capture (>= ~0.8) is NEVER displaced by any of these.
# --------------------------------------------------------------------------- #
SOURCE_CONFIDENCE: dict[str, float] = {
    "openlibrary": 0.75,
    "google_books": 0.70,
    "crossref": 0.72,
    "loc_sru": 0.78,   # authoritative MARC, but parsing is best-effort
}

#: Default polite contact (overridden by the ``contact_email`` arg in practice).
_DEFAULT_CONTACT = "hopperline-client"

#: Short network timeout (seconds) — fail fast, this is a best-effort enrichment.
_DEFAULT_TIMEOUT = 8.0

#: A descriptive UA template; ``{contact}`` is filled with the caller's email.
_USER_AGENT = "HopperLine/1.0 (the workspace bibliographic enrichment; mailto:{contact})"


# --------------------------------------------------------------------------- #
# Low-level HTTP (stdlib only). Returns decoded text or None on any failure.
# --------------------------------------------------------------------------- #
def _http_get(
    url: str,
    *,
    contact_email: str = _DEFAULT_CONTACT,
    timeout: float = _DEFAULT_TIMEOUT,
    accept: str = "application/json",
) -> Optional[str]:
    """GET ``url`` and return the decoded body, or ``None`` on ANY failure.

    Sends a descriptive ``User-Agent`` carrying ``contact_email`` (API etiquette).
    Never raises — network errors, timeouts, non-2xx, and decode errors all yield
    ``None`` so the enrichment can degrade gracefully.
    """
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT.format(contact=contact_email),
            "Accept": accept,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (trusted public APIs)
            if getattr(resp, "status", 200) and resp.status >= 400:
                return None
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.read().decode(charset, errors="replace")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError):
        return None


def _http_get_json(url: str, **kwargs: Any) -> Optional[dict]:
    """:func:`_http_get` + ``json.loads``; ``None`` if the GET fails or isn't JSON."""
    body = _http_get(url, **kwargs)
    if not body:
        return None
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else {"_list": data}


#: A fetch seam: ``(url) -> decoded text | None``. Tests inject a stub here.
FetchFn = Callable[[str], Optional[str]]


def _default_fetch_factory(contact_email: str, timeout: float) -> FetchFn:
    """Build the default text-fetch closure bound to a contact email + timeout."""
    def _fetch(url: str) -> Optional[str]:
        return _http_get(url, contact_email=contact_email, timeout=timeout)
    return _fetch


# --------------------------------------------------------------------------- #
# On-disk JSON cache (keyed by scheme:value, e.g. "isbn:9780306406157").
# --------------------------------------------------------------------------- #
@dataclass
class EnrichCache:
    """Tiny on-disk JSON cache so repeated lookups don't re-hit the APIs.

    One file per (source, key) under ``cache_dir``. A cache *miss* returns the
    :data:`_MISS` sentinel; a cached ``None`` result (a negative lookup) is stored
    and honored so we don't repeatedly hammer an API for a record it doesn't have.
    """

    cache_dir: Path

    def __post_init__(self) -> None:
        self.cache_dir = Path(self.cache_dir)
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass  # a read-only cache dir simply disables caching (still functional)

    @staticmethod
    def _safe(s: str) -> str:
        return re.sub(r"[^A-Za-z0-9._:-]", "_", s)

    def _path(self, source: str, key: str) -> Path:
        return self.cache_dir / f"{self._safe(source)}__{self._safe(key)}.json"

    def get(self, source: str, key: str) -> Any:
        """Return the cached payload (possibly ``None``), or :data:`_MISS`."""
        p = self._path(source, key)
        if not p.exists():
            return _MISS
        try:
            with p.open("r", encoding="utf-8") as fh:
                wrapper = json.load(fh)
            return wrapper.get("payload", _MISS)
        except (OSError, json.JSONDecodeError, ValueError):
            return _MISS

    def put(self, source: str, key: str, payload: Any) -> None:
        """Store ``payload`` (JSON-serializable, ``None`` allowed) for (source, key)."""
        p = self._path(source, key)
        try:
            with p.open("w", encoding="utf-8") as fh:
                json.dump({"source": source, "key": key, "payload": payload},
                          fh, ensure_ascii=False)
        except (OSError, TypeError, ValueError):
            pass  # caching is best-effort; never let it break enrichment


#: Cache-miss sentinel (distinct from a cached ``None`` negative result).
_MISS = object()


# --------------------------------------------------------------------------- #
# Throttle — space out LIVE calls (cache hits are not throttled).
# --------------------------------------------------------------------------- #
class _Throttle:
    """Block until at least ``min_interval_s`` has passed since the last live call."""

    def __init__(self, min_interval_s: float) -> None:
        self.min_interval_s = max(0.0, float(min_interval_s))
        self._last = 0.0

    def wait(self) -> None:
        if self.min_interval_s <= 0:
            return
        now = time.monotonic()
        delta = now - self._last
        if delta < self.min_interval_s:
            time.sleep(self.min_interval_s - delta)
        self._last = time.monotonic()


# =========================================================================== #
# API CLIENTS
# Each returns a normalized ``dict`` of catalog fields (a partial MetadataRecord
# field map) on success, or ``None`` on any failure. Keys, where present, are the
# MetadataRecord field names: name, subtitle, author/editor/translator (lists of
# {family,given,role}), publisher ({"name"}), publicationPlace, datePublished,
# numberOfPages, inLanguage, identifiers{}, classification{}, subject[].
# =========================================================================== #
def _split_name(full: str) -> dict:
    """Best-effort split of a flat 'Given … Family' string into {family,given,role}.

    Bibliographic APIs (Open Library, Google) give flat display names; we split on
    the last whitespace token as the family name. This is heuristic and stamped as
    such by the confidence tier — captured structured names always win the merge.
    """
    full = (full or "").strip()
    if not full:
        return {"family": "", "given": "", "role": "author"}
    if "," in full:  # "Family, Given" form
        family, _, given = full.partition(",")
        return {"family": family.strip(), "given": given.strip(), "role": "author"}
    parts = full.split()
    if len(parts) == 1:
        return {"family": parts[0], "given": "", "role": "author"}
    return {"family": parts[-1], "given": " ".join(parts[:-1]), "role": "author"}


def openlibrary_by_isbn(
    isbn: str,
    *,
    fetch: Optional[FetchFn] = None,
) -> Optional[dict]:
    """Open Library lookup by ISBN — the richest free source (master-plan §3).

    Hits ``/isbn/{isbn}.json`` (the edition record) and, additively, the
    ``/api/books?bibkeys=ISBN:..&jscmd=data`` endpoint (cleaner authors/subjects/
    classifications). Returns a normalized field map, or ``None``.

    Mapped: title, subtitle, authors, publishers, publish_date, publish_places,
    number_of_pages, subjects, identifiers{lccn,oclc,openlibrary}, classifications
    {lc->lcc, dewey->ddc}, languages->inLanguage.
    """
    norm = normalize_isbn(isbn)
    if not norm:
        return None
    key_isbn = norm["isbn13"] or norm["isbn10"] or isbn
    fetch = fetch or _default_fetch_factory(_DEFAULT_CONTACT, _DEFAULT_TIMEOUT)

    out: dict[str, Any] = {"identifiers": {}, "classification": {}}

    # 1) the edition record  /isbn/{isbn}.json
    ed_txt = fetch(f"https://openlibrary.org/isbn/{key_isbn}.json")
    edition = _loads_or_none(ed_txt)
    if isinstance(edition, dict):
        _ol_apply_edition(edition, out)

    # 2) the bibkeys "data" view (additive, fills authors/subjects/classifications)
    data_txt = fetch(
        "https://openlibrary.org/api/books?"
        + urllib.parse.urlencode(
            {"bibkeys": f"ISBN:{key_isbn}", "jscmd": "data", "format": "json"}
        )
    )
    data = _loads_or_none(data_txt)
    if isinstance(data, dict):
        rec = data.get(f"ISBN:{key_isbn}")
        if isinstance(rec, dict):
            _ol_apply_data(rec, out)

    return _nonempty_or_none(out)


def _ol_apply_edition(ed: dict, out: dict) -> None:
    """Apply Open Library *edition* (/isbn/.json) fields into ``out`` in place."""
    if ed.get("title"):
        out["name"] = ed["title"]
    if ed.get("subtitle"):
        out["subtitle"] = ed["subtitle"]
    if ed.get("publish_date"):
        out.setdefault("datePublished", str(ed["publish_date"]))
    if ed.get("number_of_pages"):
        out.setdefault("numberOfPages", _as_int(ed["number_of_pages"]))
    pubs = ed.get("publishers")
    if isinstance(pubs, list) and pubs:
        out.setdefault("publisher", {"name": str(pubs[0])})
    places = ed.get("publish_places")
    if isinstance(places, list) and places:
        # publish_places entries may be strings or {"name": ...} dicts
        first = places[0]
        out.setdefault("publicationPlace", first.get("name") if isinstance(first, dict) else str(first))
    # identifiers nested under the edition
    ids = ed.get("identifiers") or {}
    if isinstance(ids, dict):
        if ids.get("lccn"):
            out["identifiers"].setdefault("lccn", _first(ids["lccn"]))
        if ids.get("oclc"):
            out["identifiers"].setdefault("oclc", _first(ids["oclc"]))
    if ed.get("lccn"):
        out["identifiers"].setdefault("lccn", _first(ed["lccn"]))
    if ed.get("oclc_numbers"):
        out["identifiers"].setdefault("oclc", _first(ed["oclc_numbers"]))
    if ed.get("key"):  # "/books/OL...M" -> the OL id
        out["identifiers"].setdefault("openlibrary", str(ed["key"]).split("/")[-1])
    # classifications on the edition
    if ed.get("lc_classifications"):
        out["classification"].setdefault("lcc", _first(ed["lc_classifications"]))
    if ed.get("dewey_decimal_class"):
        out["classification"].setdefault("ddc", _first(ed["dewey_decimal_class"]))


def _ol_apply_data(rec: dict, out: dict) -> None:
    """Apply the Open Library *data* (jscmd=data) view fields into ``out`` in place."""
    if rec.get("title") and "name" not in out:
        out["name"] = rec["title"]
    if rec.get("subtitle"):
        out.setdefault("subtitle", rec["subtitle"])
    authors = rec.get("authors")
    if isinstance(authors, list) and authors:
        out.setdefault("author", [_split_name(a.get("name", "")) for a in authors
                                  if isinstance(a, dict) and a.get("name")])
    pubs = rec.get("publishers")
    if isinstance(pubs, list) and pubs and "publisher" not in out:
        first = pubs[0]
        out["publisher"] = {"name": first.get("name") if isinstance(first, dict) else str(first)}
    places = rec.get("publish_places")
    if isinstance(places, list) and places and "publicationPlace" not in out:
        first = places[0]
        out["publicationPlace"] = first.get("name") if isinstance(first, dict) else str(first)
    if rec.get("publish_date"):
        out.setdefault("datePublished", str(rec["publish_date"]))
    if rec.get("number_of_pages"):
        out.setdefault("numberOfPages", _as_int(rec["number_of_pages"]))
    subjects = rec.get("subjects")
    if isinstance(subjects, list) and subjects:
        out.setdefault("subject", [s.get("name") if isinstance(s, dict) else str(s)
                                   for s in subjects][:25])
    classifications = rec.get("classifications") or {}
    if isinstance(classifications, dict):
        if classifications.get("lc_classifications"):
            out["classification"].setdefault("lcc", _first(classifications["lc_classifications"]))
        if classifications.get("dewey_decimal_class"):
            out["classification"].setdefault("ddc", _first(classifications["dewey_decimal_class"]))
    # identifiers block in the data view (lccn/oclc/openlibrary nested)
    ids = rec.get("identifiers") or {}
    if isinstance(ids, dict):
        if ids.get("lccn"):
            out["identifiers"].setdefault("lccn", _first(ids["lccn"]))
        if ids.get("oclc"):
            out["identifiers"].setdefault("oclc", _first(ids["oclc"]))
        if ids.get("openlibrary"):
            out["identifiers"].setdefault("openlibrary", _first(ids["openlibrary"]))


def googlebooks_by_isbn(
    isbn: str,
    *,
    api_key: Optional[str] = None,
    fetch: Optional[FetchFn] = None,
) -> Optional[dict]:
    """Google Books lookup by ISBN — good for subtitle/categories gaps (§3).

    Hits ``/books/v1/volumes?q=isbn:{isbn}``; works keyless (lower quota) and
    accepts an optional ``api_key``. Maps ``volumeInfo``: title, subtitle, authors,
    publisher, publishedDate, industryIdentifiers (-> identifiers), categories
    (-> subject), language (-> inLanguage), pageCount (-> numberOfPages).
    """
    norm = normalize_isbn(isbn)
    if not norm:
        return None
    key_isbn = norm["isbn13"] or norm["isbn10"] or isbn
    fetch = fetch or _default_fetch_factory(_DEFAULT_CONTACT, _DEFAULT_TIMEOUT)

    params = {"q": f"isbn:{key_isbn}"}
    if api_key:
        params["key"] = api_key
    url = "https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(params)
    data = _loads_or_none(fetch(url))
    if not isinstance(data, dict):
        return None
    items = data.get("items")
    if not isinstance(items, list) or not items:
        return None
    vi = items[0].get("volumeInfo") if isinstance(items[0], dict) else None
    if not isinstance(vi, dict):
        return None

    out: dict[str, Any] = {"identifiers": {}, "classification": {}}
    if vi.get("title"):
        out["name"] = vi["title"]
    if vi.get("subtitle"):
        out["subtitle"] = vi["subtitle"]
    if isinstance(vi.get("authors"), list) and vi["authors"]:
        out["author"] = [_split_name(a) for a in vi["authors"]]
    if vi.get("publisher"):
        out["publisher"] = {"name": vi["publisher"]}
    if vi.get("publishedDate"):
        out["datePublished"] = str(vi["publishedDate"])
    if vi.get("language"):
        out["inLanguage"] = vi["language"]
    if vi.get("pageCount"):
        out["numberOfPages"] = _as_int(vi["pageCount"])
    if isinstance(vi.get("categories"), list) and vi["categories"]:
        out["subject"] = list(vi["categories"])[:25]
    for ind in vi.get("industryIdentifiers") or []:
        if not isinstance(ind, dict):
            continue
        t, v = ind.get("type"), ind.get("identifier")
        if not v:
            continue
        if t == "ISBN_13":
            out["identifiers"].setdefault("isbn13", v)
        elif t == "ISBN_10":
            out["identifiers"].setdefault("isbn10", v)
    return _nonempty_or_none(out)


def crossref_by_doi(
    doi: str,
    *,
    contact_email: str = _DEFAULT_CONTACT,
    fetch: Optional[FetchFn] = None,
) -> Optional[dict]:
    """Crossref lookup by DOI — academic works (master-plan §3).

    Hits ``/works/{doi}?mailto=<contact>`` (the polite pool). Maps the ``message``:
    title[0], author[{given,family}], publisher, published/issued date-parts ->
    EDTF-ish ``datePublished``, ISBN[] -> identifiers, subject[] -> subject,
    container-title -> isPartOf.name.
    """
    if not validate_doi(doi):
        return None
    fetch = fetch or _default_fetch_factory(contact_email, _DEFAULT_TIMEOUT)
    url = (
        "https://api.crossref.org/works/"
        + urllib.parse.quote(doi.strip(), safe="")
        + "?"
        + urllib.parse.urlencode({"mailto": contact_email})
    )
    data = _loads_or_none(fetch(url))
    if not isinstance(data, dict):
        return None
    msg = data.get("message")
    if not isinstance(msg, dict):
        return None

    out: dict[str, Any] = {"identifiers": {"doi": doi.strip()}, "classification": {}}
    titles = msg.get("title")
    if isinstance(titles, list) and titles:
        out["name"] = titles[0]
    subtitles = msg.get("subtitle")
    if isinstance(subtitles, list) and subtitles:
        out["subtitle"] = subtitles[0]
    authors = msg.get("author")
    if isinstance(authors, list) and authors:
        out["author"] = [
            {"family": a.get("family", ""), "given": a.get("given", ""), "role": "author"}
            for a in authors if isinstance(a, dict) and (a.get("family") or a.get("given"))
        ]
    if msg.get("publisher"):
        out["publisher"] = {"name": msg["publisher"]}
    edtf = _crossref_date(msg.get("published") or msg.get("issued")
                          or msg.get("published-print") or msg.get("published-online"))
    if edtf:
        out["datePublished"] = edtf
    isbns = msg.get("ISBN")
    if isinstance(isbns, list):
        for raw in isbns:
            norm = normalize_isbn(raw)
            if norm:
                out["identifiers"].setdefault("isbn13", norm["isbn13"])
                if norm["isbn10"]:
                    out["identifiers"].setdefault("isbn10", norm["isbn10"])
                break
    if isinstance(msg.get("subject"), list) and msg["subject"]:
        out["subject"] = list(msg["subject"])[:25]
    containers = msg.get("container-title")
    if isinstance(containers, list) and containers:
        out["isPartOf"] = {"name": containers[0]}
    return _nonempty_or_none(out)


def _crossref_date(node: Any) -> Optional[str]:
    """Turn a Crossref ``date-parts`` node into an EDTF-shaped Y[-MM[-DD]] string."""
    if not isinstance(node, dict):
        return None
    parts = node.get("date-parts")
    if not isinstance(parts, list) or not parts or not isinstance(parts[0], list):
        return None
    ymd = [p for p in parts[0] if isinstance(p, int)]
    if not ymd:
        return None
    if len(ymd) == 1:
        return f"{ymd[0]:04d}"
    if len(ymd) == 2:
        return f"{ymd[0]:04d}-{ymd[1]:02d}"
    return f"{ymd[0]:04d}-{ymd[1]:02d}-{ymd[2]:02d}"


def loc_sru_by_lccn(
    lccn: str,
    *,
    contact_email: str = _DEFAULT_CONTACT,
    fetch: Optional[FetchFn] = None,
) -> Optional[dict]:
    """Library of Congress SRU lookup by LCCN — authoritative MARC (master-plan §3).

    Queries the LoC SRU endpoint (``lx2.loc.gov:210/LCDB``) with a CQL search on the
    normalized LCCN, requesting MARCXML, and best-effort-parses the core fields out
    of the returned MARC record. The SRU/MARCXML envelope varies, so this is
    DEFENSIVE: it extracts the MARC fields it recognizes (245 title, 100/700 names,
    260/264 publication, 300 extent, 020 ISBN, 050 LCC, 082 DDC, 010 LCCN) and, if
    parsing yields nothing, returns ``{"_raw": <record text>}`` rather than crashing.

    NOTE: the SRU XML shape is the most uncertain of the four sources; treat the
    structured fields as best-effort and let captured/earlier-source values win.
    """
    norm = normalize_lccn(lccn)
    if not norm:
        return None
    fetch = fetch or _default_fetch_factory(contact_email, _DEFAULT_TIMEOUT)
    query = urllib.parse.urlencode({
        "version": "1.1",
        "operation": "searchRetrieve",
        "query": f'bath.lccn="{norm}"',
        "maximumRecords": "1",
        "recordSchema": "marcxml",
    })
    url = f"http://lx2.loc.gov:210/LCDB?{query}"
    body = fetch(url)
    if not body:
        return None
    parsed = _parse_marcxml(body)
    if parsed is None:
        # could not parse XML at all — return the raw record so the caller has *something*
        return {"_raw": body[:20000]}
    parsed.setdefault("identifiers", {}).setdefault("lccn", norm)
    return _nonempty_or_none(parsed)


# MARC namespace (MARCXML). SRU may or may not namespace it; we handle both.
_MARC_NS = "http://www.loc.gov/MARC21/slim"


def _parse_marcxml(body: str) -> Optional[dict]:
    """Best-effort MARCXML -> field map. ``None`` if the body is not parseable XML."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None

    # Find the first <record> regardless of namespacing / SRU wrapping.
    record = _find_first(root, "record")
    if record is None:
        record = root  # some endpoints return a bare record

    out: dict[str, Any] = {"identifiers": {}, "classification": {}}

    def subfields(tag: str, codes: str) -> list[str]:
        """Concatenated subfield values (in ``codes``) for each datafield ``tag``."""
        vals: list[str] = []
        for df in _iter_datafields(record, tag):
            chunk = [sf.text or "" for sf in _iter_subfields(df) if _sf_code(sf) in codes]
            joined = " ".join(c.strip() for c in chunk if c and c.strip())
            if joined:
                vals.append(joined.strip(" /:.,"))
        return vals

    # 245 title (a) + remainder/subtitle (b)
    title_a = subfields("245", "a")
    if title_a:
        out["name"] = title_a[0]
    title_b = subfields("245", "b")
    if title_b:
        out["subtitle"] = title_b[0]

    # 100 main author / 700 added authors (a = name, often "Family, Given")
    authors = subfields("100", "a") + subfields("700", "a")
    if authors:
        out["author"] = [_split_name(a) for a in authors][:10]

    # 260/264 publication: a=place, b=publisher, c=date
    place = subfields("260", "a") or subfields("264", "a")
    pub = subfields("260", "b") or subfields("264", "b")
    date = subfields("260", "c") or subfields("264", "c")
    if place:
        out["publicationPlace"] = place[0].strip(" :;,")
    if pub:
        out["publisher"] = {"name": pub[0].strip(" :;,")}
    if date:
        m = re.search(r"(1[0-9]{3}|2[0-9]{3})", date[0])
        if m:
            out["datePublished"] = m.group(1)

    # 300 extent -> numberOfPages (first integer)
    extent = subfields("300", "a")
    if extent:
        m = re.search(r"(\d+)\s*(?:p|pages)", extent[0], flags=re.IGNORECASE)
        if m:
            out["numberOfPages"] = int(m.group(1))

    # 020 ISBN (a)
    for raw in subfields("020", "a"):
        nz = normalize_isbn(raw.split()[0] if raw else "")
        if nz:
            out["identifiers"].setdefault("isbn13", nz["isbn13"])
            if nz["isbn10"]:
                out["identifiers"].setdefault("isbn10", nz["isbn10"])
            break

    # 010 LCCN (a)
    lccn_vals = subfields("010", "a")
    if lccn_vals:
        nz = normalize_lccn(lccn_vals[0])
        if nz:
            out["identifiers"]["lccn"] = nz

    # 050 LCC class (a+b), 082 DDC (a)
    lcc = subfields("050", "ab")
    if lcc:
        out["classification"]["lcc"] = lcc[0]
    ddc = subfields("082", "a")
    if ddc:
        out["classification"]["ddc"] = ddc[0]

    return out


def _local(tag: str) -> str:
    """Strip any ``{ns}`` prefix from an ElementTree tag -> the local name."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _find_first(root: ET.Element, local: str) -> Optional[ET.Element]:
    for el in root.iter():
        if _local(el.tag) == local:
            return el
    return None


def _iter_datafields(record: ET.Element, tag: str):
    for el in record.iter():
        if _local(el.tag) == "datafield" and el.get("tag") == tag:
            yield el


def _iter_subfields(datafield: ET.Element):
    for el in datafield.iter():
        if _local(el.tag) == "subfield":
            yield el


def _sf_code(sf: ET.Element) -> str:
    return sf.get("code", "")


# --------------------------------------------------------------------------- #
# small coercion helpers
# --------------------------------------------------------------------------- #
def _loads_or_none(text: Optional[str]) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError, TypeError):
        return None


def _first(v: Any) -> Any:
    """First element of a list, else the value itself (Open Library lists scalars)."""
    if isinstance(v, list):
        return v[0] if v else None
    return v


def _as_int(v: Any) -> Any:
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


def _nonempty_or_none(out: dict) -> Optional[dict]:
    """Drop empty identifiers/classification sub-dicts; ``None`` if nothing left."""
    if out.get("identifiers") == {}:
        out.pop("identifiers", None)
    if out.get("classification") == {}:
        out.pop("classification", None)
    return out or None


# =========================================================================== #
# MERGE — the heart of the contract.
# =========================================================================== #
#: Scalar catalog fields the merge fills (lists/dicts handled specially below).
_SCALAR_FIELDS = (
    "name", "subtitle", "publicationPlace", "datePublished",
    "copyrightYear", "printingDate", "bookEdition", "inLanguage", "numberOfPages",
)


def _is_empty(value: Any) -> bool:
    """A field is 'fillable' when it is unset, ``NOT_CAPTURED``, or empty."""
    if value is None or value == NOT_CAPTURED:
        return True
    if isinstance(value, (list, dict, str)) and len(value) == 0:
        return True
    return False


def _existing_conf(record: MetadataRecord, field: str) -> float:
    """Recorded confidence for ``field`` (0.0 if none) — drives the upgrade rule."""
    try:
        return float(record._meta.get("confidence", {}).get(field, 0.0))
    except (TypeError, ValueError):
        return 0.0


def _accept(record: MetadataRecord, field: str, current: Any, source_conf: float) -> bool:
    """The merge rule: fill an empty field, or upgrade a strictly-lower-conf one.

    A high-confidence CAPTURED value is NEVER displaced by an API value because the
    API tier confidences (~0.70–0.78) are below a high capture (>=~0.8); and even
    against a lower capture, we require ``source_conf > existing_conf`` to upgrade.
    """
    if _is_empty(current):
        return True
    return source_conf > _existing_conf(record, field)


def _record_provenance(record: MetadataRecord, field: str, source: str, conf: float) -> None:
    record._meta.setdefault("provenance", {})[field] = source
    record._meta.setdefault("confidence", {})[field] = conf


def merge_api_fields(
    record: MetadataRecord,
    api: Optional[dict],
    *,
    source: str,
    source_conf: Optional[float] = None,
) -> MetadataRecord:
    """Merge one API field map into ``record`` IN PLACE, honoring the contract.

    * Scalars: filled if empty, or upgraded if ``source_conf`` exceeds the recorded
      confidence; provenance + confidence stamped on each fill.
    * Agent lists (author/editor/translator/contributor): only set when the record
      has none (captured agents always win — they carry structured names + roles).
    * ``identifiers`` / ``classification`` dicts: per-key fill of missing keys only.
    * ``subject``: union-extend (additive), de-duplicated, capped.
    * ``publisher`` / ``isPartOf``: treated as scalars (fill-or-upgrade).
    """
    if not api:
        return record
    conf = SOURCE_CONFIDENCE.get(source, 0.6) if source_conf is None else source_conf

    # scalars + publisher + isPartOf
    for field in (*_SCALAR_FIELDS, "publisher", "isPartOf"):
        if field not in api or api[field] in (None, ""):
            continue
        current = getattr(record, field)
        if _accept(record, field, current, conf):
            setattr(record, field, api[field])
            _record_provenance(record, field, source, conf)

    # agent lists — captured wins; only fill when the record has none
    for field in ("author", "editor", "translator", "contributor"):
        incoming = api.get(field)
        if not incoming:
            continue
        if not getattr(record, field):
            setattr(record, field, [_to_contrib(a) for a in incoming])
            _record_provenance(record, field, source, conf)

    # identifiers / classification — per-key fill of missing keys
    for block in ("identifiers", "classification"):
        incoming = api.get(block)
        if not isinstance(incoming, dict):
            continue
        target = getattr(record, block)
        for k, v in incoming.items():
            if v in (None, ""):
                continue
            if target.get(k) in (None, "", NOT_CAPTURED):
                target[k] = v
                _record_provenance(record, f"{block}.{k}", source, conf)

    # subjects — additive union (de-dup, cap)
    incoming_subjects = api.get("subject")
    if isinstance(incoming_subjects, list) and incoming_subjects:
        seen = {s.lower() for s in record.subject if isinstance(s, str)}
        added = False
        for s in incoming_subjects:
            if isinstance(s, str) and s.lower() not in seen:
                record.subject.append(s)
                seen.add(s.lower())
                added = True
        if added:
            record._meta.setdefault("provenance", {}).setdefault("subject", source)
            record._meta.setdefault("confidence", {}).setdefault("subject", conf)

    return record


def _to_contrib(a: Any) -> Contributor:
    if isinstance(a, Contributor):
        return a
    if isinstance(a, dict):
        return Contributor(family=a.get("family", ""), given=a.get("given", ""),
                           role=a.get("role", "author"))
    return Contributor(**_split_name(str(a)))


# =========================================================================== #
# ORCHESTRATOR
# =========================================================================== #
def _keys_from_record(record: MetadataRecord) -> dict:
    """Pull the validated lookup keys (isbn13, doi, lccn) out of a record."""
    ids = record.identifiers or {}
    keys: dict[str, Optional[str]] = {"isbn": None, "doi": None, "lccn": None}

    raw_isbn = ids.get("isbn13") or ids.get("isbn10")
    if raw_isbn:
        norm = normalize_isbn(raw_isbn)
        if norm:
            keys["isbn"] = norm["isbn13"] or norm["isbn10"]

    raw_doi = ids.get("doi")
    if raw_doi and validate_doi(str(raw_doi).strip()):
        keys["doi"] = str(raw_doi).strip()

    raw_lccn = ids.get("lccn")
    if raw_lccn:
        nz = normalize_lccn(str(raw_lccn))
        if nz:
            keys["lccn"] = nz
    return keys


def enrich_record(
    record: MetadataRecord,
    *,
    contact_email: str,
    google_key: Optional[str] = None,
    online: bool = False,
    cache_dir: Optional[str] = None,
    min_interval_s: float = 1.0,
    timeout: float = _DEFAULT_TIMEOUT,
    fetch: Optional[FetchFn] = None,
) -> MetadataRecord:
    """Fill the gaps in a partial catalog ``record`` from free bibliographic APIs.

    DEFAULT-OFF: with ``online=False`` (the default) this is a **no-op** — the input
    record is returned unchanged. Set ``online=True`` to query, in order:

        Open Library (ISBN) -> Google Books (ISBN) -> Crossref (DOI) -> LoC SRU (LCCN)

    keyed by the record's validated identifiers. Each source is merged field-by-field
    via :func:`merge_api_fields` (captured high-confidence values are never
    overwritten; gaps are filled / low-confidence values upgraded), and the winning
    source + confidence are recorded in ``record._meta``.

    Args:
      contact_email: descriptive UA / polite-pool contact (REQUIRED — API etiquette).
      google_key:    optional Google Books API key (works keyless at lower quota).
      online:        the default-OFF guard. ``False`` returns the record unchanged.
      cache_dir:     on-disk JSON cache dir (default: a temp dir) so repeats don't
                     re-hit the APIs.
      min_interval_s: polite throttle between *live* calls (default 1.0s).
      timeout:       per-request network timeout (seconds).
      fetch:         injectable text-fetch seam ``(url)->str|None`` (tests stub this).
                     When ``None``, a real stdlib HTTP fetch bound to ``contact_email``
                     + ``timeout`` is used.

    Returns the same ``MetadataRecord`` (mutated in place) for convenience.
    """
    if not online:
        return record  # DEFAULT-OFF guard — no network, no mutation.

    keys = _keys_from_record(record)
    if not any(keys.values()):
        return record  # nothing to key a lookup on

    fetch = fetch or _default_fetch_factory(contact_email, timeout)
    cache = EnrichCache(Path(cache_dir) if cache_dir else Path(tempfile.gettempdir()) / "hopper_enrich_cache")
    throttle = _Throttle(min_interval_s)

    def cached_call(source: str, key: str, fn: Callable[[], Optional[dict]]) -> Optional[dict]:
        """Run ``fn`` unless (source,key) is cached; throttle only LIVE calls."""
        hit = cache.get(source, key)
        if hit is not _MISS:
            return hit
        throttle.wait()
        result = fn()
        cache.put(source, key, result)
        return result

    # 1) Open Library (richest) by ISBN
    if keys["isbn"]:
        api = cached_call("openlibrary", keys["isbn"],
                          lambda: openlibrary_by_isbn(keys["isbn"], fetch=fetch))
        merge_api_fields(record, api, source="openlibrary")

    # 2) Google Books by ISBN (fills subtitle/categories gaps)
    if keys["isbn"]:
        api = cached_call("google_books", keys["isbn"],
                          lambda: googlebooks_by_isbn(keys["isbn"], api_key=google_key, fetch=fetch))
        merge_api_fields(record, api, source="google_books")

    # 3) Crossref by DOI (academic)
    if keys["doi"]:
        api = cached_call("crossref", keys["doi"],
                          lambda: crossref_by_doi(keys["doi"], contact_email=contact_email, fetch=fetch))
        merge_api_fields(record, api, source="crossref")

    # 4) LoC SRU by LCCN (authoritative MARC; best-effort parse)
    if keys["lccn"]:
        api = cached_call("loc_sru", keys["lccn"],
                          lambda: loc_sru_by_lccn(keys["lccn"], contact_email=contact_email, fetch=fetch))
        # the raw-record fallback ({"_raw": ...}) carries no mergeable fields — skip it
        if isinstance(api, dict) and set(api.keys()) - {"_raw"}:
            merge_api_fields(record, api, source="loc_sru")

    return record


__all__ = [
    "openlibrary_by_isbn",
    "googlebooks_by_isbn",
    "crossref_by_doi",
    "loc_sru_by_lccn",
    "enrich_record",
    "merge_api_fields",
    "EnrichCache",
    "SOURCE_CONFIDENCE",
]
