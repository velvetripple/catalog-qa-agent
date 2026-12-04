"""Rights risk: one ISRC on two different recordings, and covers with no original writer.

Note what is NOT a problem: the same recording on two releases (a single that is
also on the album) correctly keeps one ISRC. Those are marked "verified" so the
report shows they were looked at, instead of drowning the real issues.
"""
from __future__ import annotations

from ..names import split_list
from . import Flag
from .isrc_groups import multi_release_groups

NAME = "rights"


def run(partner: dict, rows: list[dict]) -> list[Flag]:
    pid, flags = partner["id"], []

    # ---- covers need the original writers, or the mechanical license can't be cleared
    for r in rows:
        if r["is_cover"] == "Y" and not split_list(r["writers"]):
            flags.append(Flag(pid, r["row_id"], NAME, "cover_without_writer", "error", "writers",
                              f"'{r['track_title']}' is marked as a cover but credits no original writer",
                              "is_cover = Y and writers is empty",
                              suggested_fix="Add the original songwriters and confirm a mechanical license before release"))

    # ---- ISRC reuse across releases: legit vs collision (title_differs -> consistency check)
    for code, group, kind in multi_release_groups(rows):
        ids = ";".join(g["row_id"] for g in group)
        if kind == "same":
            releases = sorted({g["release_title"] for g in group})
            for g in group:
                flags.append(Flag(pid, g["row_id"], NAME, "isrc_reuse_ok", "info", "isrc",
                                  f"ISRC {code} appears on {len(group)} releases, and it's the same recording each time",
                                  "Same title, artist and duration on: " + "; ".join(releases),
                                  related_rows=ids))
        elif kind == "collision":
            described = "; ".join(f"{g['row_id']} '{g['track_title']}' ({g['duration']}) on {g['release_title']}"
                                  for g in group)
            for g in group:
                flags.append(Flag(pid, g["row_id"], NAME, "isrc_collision", "error", "isrc",
                                  f"ISRC {code} is attached to different recordings; streams and royalties "
                                  f"for one will be credited to the other",
                                  described, related_rows=ids,
                                  suggested_fix="Find which track the ISRC really belongs to and get the correct ISRC for the other"))
    return flags
