"""Hopper Line — bibliographic metadata layer (master-plan §3, Phase 2).

CPU-only, additive, default-OFF. NO GPU, NO models, NO network. This package is
the *cataloging foundation*: a canonical metadata record (schema.org/Book +
DCTERMS crosswalk + EDTF dates + per-field provenance + ``NOT_CAPTURED`` as a
first-class value), plus pure identifier validators/normalizers (ISBN/LCCN/DOI)
and minimal EDTF date helpers.

The metadata-extraction VLM station (Stage 2) and the online enrichment pass
(Stage 9) are separate; this package supplies only the deterministic CPU core
they build on. Nothing here imports torch, opens a network socket, or loads a
model.
"""
from __future__ import annotations

from .identifiers import (
    DOI_REGEX,
    extract_dois,
    isbn10_to_13,
    isbn13_to_10,
    normalize_isbn,
    normalize_lccn,
    validate_doi,
    validate_isbn10,
    validate_isbn13,
    validate_lccn,
)
from .schema import (
    NOT_CAPTURED,
    Contributor,
    MetadataRecord,
    METADATA_JSON_SCHEMA,
    new_record,
)
from .edtf import is_valid_edtf, to_edtf_from_phrase
from .enrich import (
    EnrichCache,
    SOURCE_CONFIDENCE,
    crossref_by_doi,
    enrich_record,
    googlebooks_by_isbn,
    loc_sru_by_lccn,
    merge_api_fields,
    openlibrary_by_isbn,
)

__all__ = [
    # identifiers
    "DOI_REGEX",
    "extract_dois",
    "isbn10_to_13",
    "isbn13_to_10",
    "normalize_isbn",
    "normalize_lccn",
    "validate_doi",
    "validate_isbn10",
    "validate_isbn13",
    "validate_lccn",
    # schema
    "NOT_CAPTURED",
    "Contributor",
    "MetadataRecord",
    "METADATA_JSON_SCHEMA",
    "new_record",
    # edtf
    "is_valid_edtf",
    "to_edtf_from_phrase",
    # enrich (online — default-OFF)
    "enrich_record",
    "merge_api_fields",
    "openlibrary_by_isbn",
    "googlebooks_by_isbn",
    "crossref_by_doi",
    "loc_sru_by_lccn",
    "EnrichCache",
    "SOURCE_CONFIDENCE",
]
