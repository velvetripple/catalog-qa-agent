"""Shared logic: what does it mean when one ISRC shows up on several releases?

  same           same title, artist and duration everywhere: one recording, correctly
                 reused (a single that is also on the album). Not a problem.
  title_differs  same artist and duration but the titles disagree: almost certainly
                 one recording whose title was typed differently. A consistency issue.
  collision      different recordings share the ISRC: streams and royalties for one
                 get credited to the other. A rights issue.
"""
from __future__ import annotations

from collections import defaultdict

from ..identifiers import isrc_problem, normalize_isrc
from ..names import norm_name, norm_title, similarity

DURATION_TOLERANCE_S = 3


def seconds(duration: str) -> int | None:
    try:
        m, s = duration.split(":")
        return int(m) * 60 + int(s)
    except (ValueError, AttributeError):
        return None


def _close(a: dict, b: dict) -> bool:
    da, db = seconds(a["duration"]), seconds(b["duration"])
    return da is not None and db is not None and abs(da - db) <= DURATION_TOLERANCE_S


def _similar_titles(a: str, b: str) -> bool:
    a, b = norm_title(a), norm_title(b)
    return a.startswith(b) or b.startswith(a) or similarity(a, b) >= 0.6


def classify(group: list[dict]) -> str:
    first = group[0]
    same_artist = all(norm_name(g["primary_artist"]) == norm_name(first["primary_artist"]) for g in group)
    same_length = all(_close(first, g) for g in group[1:])
    same_title = all(norm_title(g["track_title"]) == norm_title(first["track_title"]) for g in group)
    if same_artist and same_length and same_title:
        return "same"
    if same_artist and same_length and all(_similar_titles(first["track_title"], g["track_title"]) for g in group):
        return "title_differs"
    return "collision"


def multi_release_groups(rows: list[dict]) -> list[tuple[str, list[dict], str]]:
    """(isrc, rows, kind) for every valid ISRC used on two or more releases."""
    by_isrc = defaultdict(list)
    for r in rows:
        code = normalize_isrc(r["isrc"])
        if code and isrc_problem(code) is None:
            by_isrc[code].append(r)
    out = []
    for code, group in by_isrc.items():
        if len(group) > 1 and len({(g["release_title"], g["upc"]) for g in group}) > 1:
            out.append((code, group, classify(group)))
    return out
