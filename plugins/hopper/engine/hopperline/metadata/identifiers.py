"""Hopper Line — bibliographic identifier validators / normalizers (master-plan §3).

Pure, deterministic, CPU-only. No network, no models. These catch OCR errors in
captured identifiers *before* trusting them (a failed check digit flags the
source page for re-OCR — master-plan Stage 6 hook) and canonicalize the values
that go into the metadata record's ``identifiers`` block.

Covers:
  * ISBN-10 (mod-11 check, weights 10..1, 'X' == 10) and ISBN-13 (mod-10,
    alternating weights 1/3), with ISBN-10<->13 conversion (978 prefix only;
    979 has no ISBN-10) and a ``normalize_isbn`` that strips separators,
    validates, and returns both canonical forms.
  * LCCN normalization per the Library of Congress structure (pre-2001:
    3-alpha prefix + 2-digit year + 6-digit serial; 2001+: 2-alpha prefix +
    4-digit year + 6-digit serial), plus a permissive validator.
  * Crossref-style DOI regex, a text extractor, and a validator.
"""
from __future__ import annotations

import re
from typing import Optional


# --------------------------------------------------------------------------- #
# ISBN
# --------------------------------------------------------------------------- #
def _strip_isbn(s: str) -> str:
    """Drop hyphens, spaces, and a leading ``ISBN`` label; uppercase the X."""
    if s is None:
        return ""
    out = s.strip()
    # tolerate a leading "ISBN" / "ISBN-13:" label that OCR/copy often leaves on
    out = re.sub(r"(?i)^\s*isbn(?:-1[03])?\s*:?\s*", "", out)
    out = re.sub(r"[\s\-‐-―−]", "", out)  # hyphens incl. unicode dashes
    return out.upper()


def validate_isbn10(s: str) -> bool:
    """True iff ``s`` is a valid ISBN-10 (mod-11, weights 10..1, 'X' == 10)."""
    digits = _strip_isbn(s)
    if len(digits) != 10:
        return False
    total = 0
    for i, ch in enumerate(digits):
        if ch == "X" and i == 9:
            value = 10
        elif ch.isdigit():
            value = int(ch)
        else:
            return False
        total += value * (10 - i)
    return total % 11 == 0


def validate_isbn13(s: str) -> bool:
    """True iff ``s`` is a valid ISBN-13 (mod-10, alternating weights 1, 3)."""
    digits = _strip_isbn(s)
    if len(digits) != 13 or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(digits):
        weight = 1 if i % 2 == 0 else 3
        total += int(ch) * weight
    return total % 10 == 0


def _isbn13_check_digit(first12: str) -> str:
    """Compute the ISBN-13 mod-10 check digit for the first 12 digits."""
    total = sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(first12))
    return str((10 - (total % 10)) % 10)


def _isbn10_check_digit(first9: str) -> str:
    """Compute the ISBN-10 mod-11 check digit ('X' for 10) for the first 9 digits."""
    total = sum(int(ch) * (10 - i) for i, ch in enumerate(first9))
    check = (11 - (total % 11)) % 11
    return "X" if check == 10 else str(check)


def isbn10_to_13(s: str) -> Optional[str]:
    """Convert a valid ISBN-10 to ISBN-13 (always 978-prefixed). None if invalid."""
    digits = _strip_isbn(s)
    if not validate_isbn10(digits):
        return None
    body = "978" + digits[:9]
    return body + _isbn13_check_digit(body)


def isbn13_to_10(s: str) -> Optional[str]:
    """Convert a valid 978-prefixed ISBN-13 to ISBN-10. None if invalid or 979."""
    digits = _strip_isbn(s)
    if not validate_isbn13(digits):
        return None
    if not digits.startswith("978"):
        return None  # 979-prefixed ISBN-13s have no ISBN-10 equivalent
    body = digits[3:12]  # the 9 significant digits
    return body + _isbn10_check_digit(body)


def normalize_isbn(s: str) -> Optional[dict]:
    """Strip separators, validate, and canonicalize an ISBN to both forms.

    Returns ``{"isbn13": <str>, "isbn10": <str|None>}`` (isbn10 is None for
    979-prefixed ISBNs) or ``None`` if the input is not a valid ISBN-10/13.
    """
    digits = _strip_isbn(s)
    if len(digits) == 10 and validate_isbn10(digits):
        return {"isbn13": isbn10_to_13(digits), "isbn10": digits}
    if len(digits) == 13 and validate_isbn13(digits):
        return {"isbn13": digits, "isbn10": isbn13_to_10(digits)}
    return None


# --------------------------------------------------------------------------- #
# LCCN  (Library of Congress Control Number)
# --------------------------------------------------------------------------- #
# Pre-2001 structure:  up to 3 alpha + 2-digit year  + serial (zero-padded to 6)
# 2001+   structure:   up to 2 alpha + 4-digit year  + serial (zero-padded to 6)
_LCCN_RE = re.compile(
    r"""^\s*
        (?P<prefix>[A-Za-z]{0,3})        # optional alpha prefix
        (?P<year>\d{2}|\d{4})            # 2-digit (pre-2001) or 4-digit (2001+) year
        -?                               # optional hyphen between year and serial
        (?P<serial>\d{1,6})              # serial, 1..6 digits, zero-pad to 6
        \s*$""",
    re.VERBOSE,
)


def normalize_lccn(s: str) -> Optional[str]:
    """Normalize an LCCN to canonical form (lowercase prefix, no hyphen, 6-digit serial).

    Pre-2001 LCCNs use a 2-digit year (e.g. ``n78-89035`` -> ``n78089035``);
    2001+ LCCNs use a 4-digit year (e.g. ``2001-000002`` -> ``2001000002``).
    Returns the normalized string, or ``None`` if it does not parse.
    """
    if not s:
        return None
    raw = s.strip().replace(" ", "")
    m = _LCCN_RE.match(raw)
    if not m:
        return None
    prefix = m.group("prefix").lower()
    year = m.group("year")
    serial = m.group("serial").zfill(6)
    if len(serial) != 6:
        return None
    return f"{prefix}{year}{serial}"


def validate_lccn(s: str) -> bool:
    """True iff ``s`` normalizes to a structurally valid LCCN."""
    return normalize_lccn(s) is not None


# --------------------------------------------------------------------------- #
# DOI  (Crossref pattern)
# --------------------------------------------------------------------------- #
#: Crossref-recommended DOI pattern (anchored, single identifier).
DOI_REGEX = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Za-z0-9]+$")

#: Unanchored variant for scanning free text (the same body, no anchors).
_DOI_SCAN_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")


def validate_doi(s: str) -> bool:
    """True iff ``s`` is a single, well-formed Crossref-style DOI."""
    if not s:
        return False
    return DOI_REGEX.match(s.strip()) is not None


def extract_dois(text: str) -> list[str]:
    """Return all DOIs found in free text, in order, de-duplicated.

    A trailing period or closing bracket is trimmed (common when a DOI ends a
    sentence) since those are not part of the identifier in practice.
    """
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for m in _DOI_SCAN_RE.finditer(text):
        doi = m.group(0).rstrip(").,;]")
        if doi not in seen:
            seen.add(doi)
            found.append(doi)
    return found
