"""Hopper Line — canonical bibliographic metadata record (master-plan §3).

The catalog record for one document: schema.org/Book + CreativeWork field names,
MODS-level granularity, EDTF dates, BCP-47 language, per-field provenance +
confidence, and ``NOT_CAPTURED`` as a *first-class value* (never a silent null).

Three DISTINCT dates are kept separate by design: ``datePublished`` (title page /
CIP) != ``copyrightYear`` (© line) != ``printingDate`` (printer's number-line).

The record serializes to two interchange forms:
  * :meth:`MetadataRecord.to_jsonld` — schema.org/Book (+ CreativeWork @context).
  * :meth:`MetadataRecord.to_dcterms` — a Dublin Core (DCTERMS) crosswalk.

``NOT_CAPTURED`` survives both crosswalks (it is emitted, not dropped), so a
downstream consumer can tell "we looked and it's absent" from "we never looked".
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional, Union


#: First-class sentinel for an *attempted but absent* field. Distinct from ``None``
#: (never attempted / not yet populated). Carried verbatim through every crosswalk.
NOT_CAPTURED = "NOT_CAPTURED"

#: A field value is either a concrete value, ``None`` (unset), or ``NOT_CAPTURED``.
FieldValue = Union[str, int, list, dict, None]


@dataclass
class Contributor:
    """One agent (author/editor/translator/contributor) with a structured name + role."""
    family: str = ""
    given: str = ""
    role: str = "author"   # author | editor | translator | contributor

    def to_dict(self) -> dict:
        return asdict(self)

    def display_name(self) -> str:
        """`Given Family`, trimmed (for dc:creator-style flat strings)."""
        return " ".join(p for p in (self.given, self.family) if p).strip()


@dataclass
class MetadataRecord:
    """The canonical per-document catalog record (master-plan §3 schema)."""

    # --- titling ---
    name: FieldValue = None                    # schema:name (title)
    subtitle: FieldValue = None
    alternateName: list = field(default_factory=list)

    # --- agents (each is a Contributor / dict {family,given,role}) ---
    author: list = field(default_factory=list)
    editor: list = field(default_factory=list)
    translator: list = field(default_factory=list)
    contributor: list = field(default_factory=list)

    # --- publication ---
    publisher: FieldValue = None               # {"name": ...}
    publicationPlace: FieldValue = None

    # --- the three DISTINCT dates ---
    datePublished: FieldValue = None           # EDTF (title page / CIP)
    copyrightYear: FieldValue = None           # int (© line)
    printingDate: FieldValue = None            # EDTF (number-line)

    # --- edition / series / language / extent ---
    bookEdition: FieldValue = None
    isPartOf: FieldValue = None                # {"name": ..., "position": ...}
    inLanguage: FieldValue = None              # BCP-47
    numberOfPages: FieldValue = None           # int

    # --- identifiers + classification + subjects ---
    identifiers: dict = field(default_factory=dict)     # isbn13/isbn10/lccn/oclc/doi/openlibrary
    classification: dict = field(default_factory=dict)  # {"lcc": ..., "ddc": ...}
    subject: list = field(default_factory=list)

    # --- provenance + confidence sidecar (per-field) ---
    _meta: dict = field(default_factory=lambda: {"provenance": {}, "confidence": {}})

    #: schema version so a multi-year KB migrates safely.
    schema_version: str = "1.0"

    # ------------------------------------------------------------------ #
    def to_dict(self) -> dict:
        """Plain dict; ``Contributor`` instances become ``{family,given,role}`` dicts."""
        d = asdict(self)
        for key in ("author", "editor", "translator", "contributor"):
            d[key] = [_contrib_to_dict(c) for c in (getattr(self, key) or [])]
        return d

    @staticmethod
    def from_dict(d: dict) -> "MetadataRecord":
        """Inverse of :meth:`to_dict` (agents rehydrated to ``Contributor``)."""
        d = dict(d)
        for key in ("author", "editor", "translator", "contributor"):
            d[key] = [_to_contributor(c) for c in d.get(key, [])]
        valid = {f for f in MetadataRecord.__dataclass_fields__}  # noqa: F841 (clarity)
        return MetadataRecord(**{k: v for k, v in d.items() if k in MetadataRecord.__dataclass_fields__})

    # ------------------------------------------------------------------ #
    def to_jsonld(self) -> dict:
        """Serialize as schema.org/Book JSON-LD (CreativeWork @context).

        ``NOT_CAPTURED`` values are preserved (not stripped). ``None`` (unset)
        fields are omitted so the document stays compact.
        """
        ctx = {"@context": "https://schema.org", "@type": "Book"}
        out: dict[str, Any] = dict(ctx)

        def put(key: str, value: FieldValue) -> None:
            if value is not None:
                out[key] = value

        put("name", self.name)
        put("alternativeHeadline", self.subtitle)  # schema.org has no `subtitle` on Book
        if self.alternateName:
            out["alternateName"] = list(self.alternateName)

        for sch_key, agents, role_type in (
            ("author", self.author, "Person"),
            ("editor", self.editor, "Person"),
            ("translator", self.translator, "Person"),
            ("contributor", self.contributor, "Person"),
        ):
            people = [_person_jsonld(c, role_type) for c in (agents or [])]
            if people:
                out[sch_key] = people

        if self.publisher is not None:
            out["publisher"] = (
                self.publisher
                if self.publisher == NOT_CAPTURED
                else {"@type": "Organization", **_as_name_dict(self.publisher)}
            )
        put("locationCreated", self.publicationPlace)
        put("datePublished", self.datePublished)
        put("copyrightYear", self.copyrightYear)
        if self.printingDate is not None:
            out["printingDate"] = self.printingDate  # custom (no schema.org term)
        put("bookEdition", self.bookEdition)
        if self.isPartOf is not None:
            out["isPartOf"] = (
                self.isPartOf
                if self.isPartOf == NOT_CAPTURED
                else {"@type": "CreativeWorkSeries", **_as_series_dict(self.isPartOf)}
            )
        put("inLanguage", self.inLanguage)
        put("numberOfPages", self.numberOfPages)

        ids = _identifiers_jsonld(self.identifiers)
        if ids:
            out["identifier"] = ids
        if self.classification:
            out["classification"] = dict(self.classification)
        if self.subject:
            out["about"] = list(self.subject)

        out["_meta"] = self._meta
        out["schemaVersion"] = self.schema_version
        return out

    # ------------------------------------------------------------------ #
    def to_dcterms(self) -> dict:
        """Crosswalk to a Dublin Core (DCTERMS) flat record.

        title->dc:title, author->dc:creator, editor/translator->dc:contributor,
        publisher->dc:publisher, datePublished->dcterms:issued,
        copyrightYear->dcterms:dateCopyrighted, bookEdition->dcterms:hasVersion,
        identifiers->dc:identifier[], subjects->dc:subject[], language->dc:language.
        ``NOT_CAPTURED`` is preserved.
        """
        out: dict[str, Any] = {}

        def put(key: str, value: FieldValue) -> None:
            if value is not None:
                out[key] = value

        title = self.name
        if self.subtitle not in (None, NOT_CAPTURED) and title not in (None, NOT_CAPTURED):
            title = f"{self.name}: {self.subtitle}"
        put("dc:title", title)
        if self.alternateName:
            out["dcterms:alternative"] = list(self.alternateName)

        creators = [_agent_flat(c) for c in (self.author or [])]
        if creators:
            out["dc:creator"] = creators
        contributors = [_agent_flat(c) for c in (self.editor or [])] + \
                       [_agent_flat(c) for c in (self.translator or [])] + \
                       [_agent_flat(c) for c in (self.contributor or [])]
        if contributors:
            out["dc:contributor"] = contributors

        if self.publisher is not None:
            out["dc:publisher"] = (
                self.publisher if self.publisher == NOT_CAPTURED
                else _name_of(self.publisher)
            )
        put("dcterms:spatial", self.publicationPlace)
        put("dcterms:issued", self.datePublished)
        put("dcterms:dateCopyrighted",
            self.copyrightYear if self.copyrightYear is None
            else (self.copyrightYear if self.copyrightYear == NOT_CAPTURED else str(self.copyrightYear)))
        put("dcterms:edition", self.bookEdition)
        if self.isPartOf is not None:
            out["dcterms:isPartOf"] = (
                self.isPartOf if self.isPartOf == NOT_CAPTURED
                else _name_of(self.isPartOf)
            )
        put("dc:language", self.inLanguage)
        put("dcterms:extent",
            self.numberOfPages if self.numberOfPages in (None, NOT_CAPTURED)
            else f"{self.numberOfPages} pages")
        put("dc:type", "Text")

        id_list = _identifiers_flat(self.identifiers)
        if id_list:
            out["dc:identifier"] = id_list
        if self.subject:
            out["dc:subject"] = list(self.subject)
        if self.classification.get("lcc"):
            out["dcterms:LCC"] = self.classification["lcc"]
        if self.classification.get("ddc"):
            out["dcterms:DDC"] = self.classification["ddc"]
        return out


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _contrib_to_dict(c: Any) -> dict:
    return c.to_dict() if isinstance(c, Contributor) else dict(c)


def _to_contributor(c: Any) -> Contributor:
    if isinstance(c, Contributor):
        return c
    return Contributor(
        family=c.get("family", ""), given=c.get("given", ""),
        role=c.get("role", "author"),
    )


def _agent_flat(c: Any) -> str:
    if isinstance(c, Contributor):
        return c.display_name()
    given, family = c.get("given", ""), c.get("family", "")
    return " ".join(p for p in (given, family) if p).strip()


def _person_jsonld(c: Any, role_type: str) -> dict:
    d = _contrib_to_dict(c)
    return {
        "@type": role_type,
        "familyName": d.get("family", ""),
        "givenName": d.get("given", ""),
        "name": _agent_flat(c),
        "roleName": d.get("role", "author"),
    }


def _as_name_dict(v: FieldValue) -> dict:
    if isinstance(v, dict):
        return {"name": v.get("name", "")}
    return {"name": v}


def _as_series_dict(v: FieldValue) -> dict:
    if isinstance(v, dict):
        out = {"name": v.get("name", "")}
        if v.get("position") is not None:
            out["position"] = v["position"]
        return out
    return {"name": v}


def _name_of(v: FieldValue) -> FieldValue:
    if isinstance(v, dict):
        return v.get("name", "")
    return v


def _identifiers_jsonld(ids: dict) -> list:
    out = []
    for scheme, val in (ids or {}).items():
        if val is None:
            continue
        out.append({"@type": "PropertyValue", "propertyID": scheme, "value": val})
    return out


def _identifiers_flat(ids: dict) -> list:
    out = []
    for scheme, val in (ids or {}).items():
        if val is None:
            continue
        out.append(f"{scheme}:{val}")
    return out


def new_record(**kwargs: Any) -> MetadataRecord:
    """Construct a :class:`MetadataRecord`, coercing agent dicts to ``Contributor``."""
    for key in ("author", "editor", "translator", "contributor"):
        if key in kwargs and kwargs[key]:
            kwargs[key] = [_to_contributor(c) for c in kwargs[key]]
    return MetadataRecord(**kwargs)


# --------------------------------------------------------------------------- #
# JSON Schema (Draft 2020-12) for the canonical record
# --------------------------------------------------------------------------- #
_AGENT_SCHEMA = {
    "type": "object",
    "properties": {
        "family": {"type": "string"},
        "given": {"type": "string"},
        "role": {"type": "string"},
    },
    "required": ["family"],
    "additionalProperties": True,
}

#: A field that may be a typed value OR the ``NOT_CAPTURED`` sentinel OR null.
def _nullable_or_not_captured(*types: str) -> dict:
    return {"oneOf": [
        {"type": list(types)},
        {"const": NOT_CAPTURED},
        {"type": "null"},
    ]}


METADATA_JSON_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://example.invalid/hopperline/metadata/record.schema.json",
    "title": "Hopper bibliographic metadata record",
    "type": "object",
    "properties": {
        "name": _nullable_or_not_captured("string"),
        "subtitle": _nullable_or_not_captured("string"),
        "alternateName": {"type": "array", "items": {"type": "string"}},
        "author": {"type": "array", "items": _AGENT_SCHEMA},
        "editor": {"type": "array", "items": _AGENT_SCHEMA},
        "translator": {"type": "array", "items": _AGENT_SCHEMA},
        "contributor": {"type": "array", "items": _AGENT_SCHEMA},
        "publisher": _nullable_or_not_captured("object", "string"),
        "publicationPlace": _nullable_or_not_captured("string"),
        "datePublished": _nullable_or_not_captured("string"),
        "copyrightYear": _nullable_or_not_captured("integer", "string"),
        "printingDate": _nullable_or_not_captured("string"),
        "bookEdition": _nullable_or_not_captured("string"),
        "isPartOf": _nullable_or_not_captured("object", "string"),
        "inLanguage": _nullable_or_not_captured("string"),
        "numberOfPages": _nullable_or_not_captured("integer", "string"),
        "identifiers": {
            "type": "object",
            "properties": {
                "isbn13": {"type": ["string", "null"]},
                "isbn10": {"type": ["string", "null"]},
                "lccn": {"type": ["string", "null"]},
                "oclc": {"type": ["string", "null"]},
                "doi": {"type": ["string", "null"]},
                "openlibrary": {"type": ["string", "null"]},
            },
            "additionalProperties": True,
        },
        "classification": {
            "type": "object",
            "properties": {
                "lcc": {"type": ["string", "null"]},
                "ddc": {"type": ["string", "null"]},
            },
            "additionalProperties": True,
        },
        "subject": {"type": "array", "items": {"type": "string"}},
        "_meta": {
            "type": "object",
            "properties": {
                "provenance": {"type": "object"},
                "confidence": {"type": "object"},
            },
        },
        "schema_version": {"type": "string"},
    },
    "additionalProperties": True,
}
