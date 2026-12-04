"""Consistency: values that must agree with each other, and (next milestone) with
public MusicBrainz data.

Rules today:
  * every track on one release shares its release date, label and type
  * one recording (same ISRC, artist and duration) keeps one title everywhere
Next: look up each ISRC on MusicBrainz and compare title, artist, featured
artists and date, with Claude judging the ambiguous differences.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from ..identifiers import normalize_upc
from ..names import norm_title
from . import Flag
from .isrc_groups import multi_release_groups

NAME = "consistency"
RELEASE_FIELDS = ("release_date", "label", "release_type")


def run(partner: dict, rows: list[dict]) -> list[Flag]:
    pid, flags = partner["id"], []

    # ---- fields shared by every track on a release
    releases = defaultdict(list)
    for r in rows:
        releases[(norm_title(r["release_title"]), normalize_upc(r["upc"]))].append(r)
    for group in releases.values():
        if len(group) < 2:
            continue
        for field in RELEASE_FIELDS:
            counts = Counter(g[field] for g in group)
            if len(counts) == 1:
                continue
            majority, n = counts.most_common(1)[0]
            confident = n / len(group) >= 2 / 3
            for g in group:
                if g[field] == majority:
                    continue
                flags.append(Flag(pid, g["row_id"], NAME, f"{field}_inconsistent", "error", field,
                                  f"'{g['track_title']}' says {field.replace('_', ' ')} '{g[field]}', but "
                                  f"{n} of {len(group)} tracks on '{g['release_title']}' say '{majority}'",
                                  "Values on this release: " + ", ".join(f"{v} x{c}" for v, c in counts.most_common()),
                                  confidence="high" if confident else "medium",
                                  suggested_fix=f"Set to '{majority}' after confirming with the partner"))

    # ---- one recording on two releases with two different titles
    for code, group, kind in multi_release_groups(rows):
        if kind != "title_differs":
            continue
        titles = Counter(g["track_title"] for g in group)
        ids = ";".join(g["row_id"] for g in group)
        evidence = (f"ISRC {code}, same artist and duration ({group[0]['duration']}) on: "
                    + "; ".join(f"'{g['track_title']}' on {g['release_title']}" for g in group))
        majority, n = titles.most_common(1)[0]
        clear_majority = n > len(group) / 2 and len(titles) == 2 and n >= 2
        for g in group:
            if clear_majority and g["track_title"] == majority:
                continue
            flags.append(Flag(pid, g["row_id"], NAME, "title_differs_same_recording", "warning", "track_title",
                              f"'{g['track_title']}' is the same recording as "
                              + " / ".join(f"'{t}'" for t in titles if t != g["track_title"])
                              + " but the titles don't match",
                              evidence, related_rows=ids,
                              confidence="high" if clear_majority else "medium",
                              suggested_fix=(f"Use '{majority}'" if clear_majority else
                                             "Pick the title printed on the original release (MusicBrainz lookup will settle it)")))
    return flags
