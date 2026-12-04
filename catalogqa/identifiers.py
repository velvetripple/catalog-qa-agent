"""Validation for music identifiers.

ISRC (ISO 3901) identifies a recording: 12 characters, CC-XXX-YY-NNNNN
  CC     country code, 2 letters
  XXX    registrant code, 3 letters or digits
  YY     year of reference, 2 digits
  NNNNN  designation code, 5 digits
ISRCs have NO check digit, so validation is about structure only.

UPC-A (12 digits) and EAN-13 (13 digits) identify a release. Both are GTINs and
end in a mod-10 check digit, so a single mistyped digit can be caught.
"""
from __future__ import annotations

import re

ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}[0-9]{2}[0-9]{5}$")
_ISRC_SEPARATORS = re.compile("[\\s\\-_.\u2010\u2011\u2012\u2013\u2014]")


def normalize_isrc(raw: str | None) -> str:
    """'au-um7-15-00292 ' -> 'AUUM71500292'."""
    return _ISRC_SEPARATORS.sub("", raw or "").upper()


def isrc_problem(raw: str | None) -> str | None:
    """Why an ISRC is invalid, or None if its structure is fine (after normalizing)."""
    code = normalize_isrc(raw)
    if not code:
        return "missing"
    if len(code) != 12:
        return f"has {len(code)} characters (an ISRC has 12)"
    if ISRC_RE.match(code):
        return None
    country, registrant, year, designation = code[:2], code[2:5], code[5:7], code[7:]
    if not country.isalpha():
        return f"country code '{country}' must be 2 letters"
    if not registrant.isalnum():
        return f"registrant code '{registrant}' must be letters or digits"
    if not year.isdigit():
        return f"year '{year}' must be 2 digits"
    if not designation.isdigit():
        return f"designation code '{designation}' must be 5 digits"
    return "contains characters that are not letters or digits"


def gtin_check_digit(body: str) -> int:
    """Mod-10 check digit for a GTIN body (every digit except the last)."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10


def normalize_upc(raw: str | None) -> str:
    return re.sub(r"\s", "", raw or "")


def upc_problem(raw: str | None) -> str | None:
    """Why a UPC/EAN is invalid, or None if it passes."""
    code = normalize_upc(raw)
    if not code:
        return "missing"
    if not code.isdigit():
        return "contains characters that are not digits"
    if len(code) not in (12, 13):
        return f"has {len(code)} digits (UPC-A has 12, EAN-13 has 13)"
    expected = gtin_check_digit(code[:-1])
    if int(code[-1]) != expected:
        return f"check digit is {code[-1]} but should be {expected}"
    return None


def to_release_upc(barcode: str | None) -> str | None:
    """Turn a MusicBrainz barcode into a 12- or 13-digit UPC/EAN, or None if unusable.
    Leading zeros don't change a GTIN check digit, so 14-digit forms shrink safely."""
    code = normalize_upc(barcode)
    if not code.isdigit():
        return None
    code = code.lstrip("0")
    code = code.zfill(12) if len(code) <= 12 else code
    return code if upc_problem(code) is None else None
