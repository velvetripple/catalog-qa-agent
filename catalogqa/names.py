"""Helpers for comparing names and titles the way a person would."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher


def _ascii_fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c))


def norm_name(name: str) -> str:
    """'Parker, Kevin' and 'kevin  PARKER' -> 'kevin parker'. Punctuation, accents,
    case and unicode hyphens are ignored."""
    s = _ascii_fold(name).lower().replace("&", " and ")
    if s.count(",") == 1:
        last, first = (p.strip() for p in s.split(","))
        if first and last and len(last.split()) <= 2:
            s = f"{first} {last}"
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_title(title: str) -> str:
    """Case, punctuation and apostrophe style don't matter when comparing titles."""
    s = _ascii_fold(title).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def typo_distance(a: str, b: str) -> int:
    """Edits needed to turn a into b, where a dropped, added, changed or swapped
    character counts as one (optimal string alignment distance). Capped at 2."""
    if abs(len(a) - len(b)) > 1:
        return 2
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return min(prev[-1], 2)


def initial_match(a: str, b: str) -> bool:
    """'k parker' vs 'kevin parker': same surname, first name shortened to an initial."""
    ta, tb = a.split(), b.split()
    if len(ta) < 2 or len(tb) < 2 or ta[-1] != tb[-1]:
        return False
    fa, fb = ta[0], tb[0]
    return fa != fb and (len(fa) == 1 or len(fb) == 1) and fa[0] == fb[0]


def split_list(value: str) -> list[str]:
    """'A; B;C' -> ['A', 'B', 'C']"""
    return [p.strip() for p in (value or "").split(";") if p.strip()]


_SPLIT_RE = re.compile(r"^(?P<name>.+?)\s+(?P<share>\d+(?:\.\d+)?)\s*%$")


def parse_splits(value: str) -> tuple[list[tuple[str, float]], list[str]]:
    """'Kevin Parker 50%; Jay Watson 50%' -> ([('Kevin Parker', 50.0), ...], unparsed_parts)"""
    parsed, bad = [], []
    for part in split_list(value):
        m = _SPLIT_RE.match(part)
        if m:
            parsed.append((m.group("name").strip(), float(m.group("share"))))
        else:
            bad.append(part)
    return parsed, bad


def format_splits(shares: list[tuple[str, float]]) -> str:
    return "; ".join(f"{name} {share:g}%" for name, share in shares)
