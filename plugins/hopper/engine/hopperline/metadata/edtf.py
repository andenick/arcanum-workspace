"""Hopper Line — minimal EDTF (Extended Date/Time Format) helpers (master-plan §3).

EDTF is the Library of Congress profile of ISO 8601-2. It lets the catalog record
say "circa 1850" (``1850~``), "between 1665 and 1668" (``1665/1668``), or
"some year in the 1900s" (``19XX``) *honestly*, and keeps ``datePublished`` (title
page / CIP) distinct from ``copyrightYear`` (© line) and ``printingDate``
(number-line) instead of conflating them.

This is a *minimal* validator/mapper for the levels this pipeline actually emits —
not a full EDTF grammar. CPU-only, no dependencies.

Supported by :func:`is_valid_edtf`:
  * year ``1984``; year-month ``1984-04``; year-month-day ``1984-04-12``
  * approximate ``1984~``; uncertain ``1984?``; both ``1984%``
  * unspecified digits ``19XX`` / ``1984-XX`` / ``1984-04-XX``
  * interval ``1984/1990``
  * open / unknown end ``1984/..`` and ``../1990``
"""
from __future__ import annotations

import re
from typing import Optional


# A single EDTF date (date level 0/1): an optionally-unspecified Y[-M[-D]] with an
# optional trailing qualifier (~ approximate, ? uncertain, % both).
_DATE = r"(?:\d{4}|\d{2}XX|\d{3}X)(?:-(?:\d{2}|XX))?(?:-(?:\d{2}|XX))?[~?%]?"
_DATE_RE = re.compile(rf"^{_DATE}$")

# An interval endpoint may also be open (`..`) or empty (unknown) on one side.
_INTERVAL_RE = re.compile(rf"^(?:{_DATE}|\.\.)?/(?:{_DATE}|\.\.)?$")


def _valid_single(s: str) -> bool:
    """True iff ``s`` is a single EDTF date (no interval)."""
    if not _DATE_RE.match(s):
        return False
    # Reject an entirely-empty/qualifier-only token like "" or "~".
    core = s.rstrip("~?%")
    return bool(core) and core[0].isdigit()


def is_valid_edtf(s: str) -> bool:
    """True iff ``s`` is a valid EDTF value at the levels this pipeline emits."""
    if not s or not isinstance(s, str):
        return False
    s = s.strip()
    if "/" in s:
        if not _INTERVAL_RE.match(s):
            return False
        left, right = s.split("/", 1)
        # at least one endpoint must be a real date (".." / ".." alone is meaningless)
        ok_left = left == ".." or left == "" or _valid_single(left)
        ok_right = right == ".." or right == "" or _valid_single(right)
        has_real = (_valid_single(left) if left not in ("..", "") else False) or (
            _valid_single(right) if right not in ("..", "") else False
        )
        return ok_left and ok_right and has_real
    return _valid_single(s)


# --------------------------------------------------------------------------- #
# phrase -> EDTF
# --------------------------------------------------------------------------- #
_YEAR = r"(1[0-9]{3}|2[0-9]{3})"

_COPYRIGHT_RE = re.compile(rf"(?i)(?:©|\(c\)|copyright|copr\.?)\s*{_YEAR}")
_FIRST_PUB_RE = re.compile(rf"(?i)first\s+published\D*{_YEAR}")
_CIRCA_RE = re.compile(rf"(?i)(?:circa|c\.?|ca\.?)\s*{_YEAR}")
_BETWEEN_RE = re.compile(rf"(?i)between\s+{_YEAR}\s+and\s+{_YEAR}")
_BARE_YEAR_RE = re.compile(rf"\b{_YEAR}\b")


def to_edtf_from_phrase(s: str) -> Optional[str]:
    """Map a human date phrase to an EDTF value, or ``None`` if nothing matches.

    Examples:
      * ``"© 1984"`` / ``"Copyright 1984"`` -> ``"1984"``
      * ``"First published 1984"``          -> ``"1984"``
      * ``"circa 1850"`` / ``"c. 1850"``    -> ``"1850~"`` (approximate)
      * ``"between 1665 and 1668"``         -> ``"1665/1668"`` (interval)
    """
    if not s:
        return None
    text = s.strip()

    m = _BETWEEN_RE.search(text)
    if m:
        return f"{m.group(1)}/{m.group(2)}"

    m = _CIRCA_RE.search(text)
    if m:
        return f"{m.group(1)}~"

    m = _COPYRIGHT_RE.search(text)
    if m:
        return m.group(1)

    m = _FIRST_PUB_RE.search(text)
    if m:
        return m.group(1)

    m = _BARE_YEAR_RE.search(text)
    if m:
        return m.group(1)

    return None
