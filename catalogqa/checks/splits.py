"""Splits: writer (publishing) and master ownership shares must each add up to 100%,
and the people holding writer shares must be the people credited as writers."""
from __future__ import annotations

from ..names import norm_name, parse_splits, split_list
from . import Flag

NAME = "splits"
TOLERANCE = 0.011  # 33.33 + 33.33 + 33.33 = 99.99 is a rounding artifact, not an error


def _total_flags(pid, r, field, label) -> list[Flag]:
    shares, bad = parse_splits(r[field])
    out = []
    if bad:
        out.append(Flag(pid, r["row_id"], NAME, f"{field}_unreadable", "error", field,
                        f"Can't read {label} entries: {', '.join(bad)}",
                        "Expected entries like 'Name 50%' separated by semicolons",
                        suggested_fix="Rewrite as 'Name NN%; Name NN%'"))
    if not shares:
        if not bad:
            out.append(Flag(pid, r["row_id"], NAME, f"{field}_missing", "error", field,
                            f"No {label} for '{r['track_title']}'", f"{field} is empty",
                            suggested_fix=f"Collect the {label} from the partner"))
        return out
    total = round(sum(s for _, s in shares), 4)
    if abs(total - 100) > TOLERANCE:
        out.append(Flag(pid, r["row_id"], NAME, f"{field}_total", "error", field,
                        f"{label.capitalize()} for '{r['track_title']}' add up to {total:g}%, not 100%",
                        f"{r[field]}  (sum {total:g}%)",
                        suggested_fix=f"Correct the shares so they total 100% ({100 - total:+g}% to place)"))
    return out


def run(partner: dict, rows: list[dict]) -> list[Flag]:
    pid, flags = partner["id"], []
    for r in rows:
        writers = split_list(r["writers"])
        if writers:  # rows with no writers belong to the credits check
            flags += _total_flags(pid, r, "writer_splits", "writer splits")
            shares, _ = parse_splits(r["writer_splits"])
            if shares:
                credited = {norm_name(w): w for w in writers}
                holders = {norm_name(n): n for n, _ in shares}
                for key, name in holders.items():
                    if key not in credited:
                        flags.append(Flag(pid, r["row_id"], NAME, "split_holder_not_credited", "error",
                                          "writer_splits",
                                          f"{name} holds a writer share on '{r['track_title']}' but isn't credited as a writer",
                                          f"Writers: {r['writers']} | Splits: {r['writer_splits']}",
                                          suggested_fix=f"Either credit {name} as a writer or move the share to a credited writer"))
                for key, name in credited.items():
                    if key not in holders:
                        flags.append(Flag(pid, r["row_id"], NAME, "writer_without_split", "error",
                                          "writer_splits",
                                          f"{name} is credited as a writer on '{r['track_title']}' but has no share",
                                          f"Writers: {r['writers']} | Splits: {r['writer_splits']}",
                                          suggested_fix=f"Add {name}'s share, or confirm a 0% agreement in writing"))
        flags += _total_flags(pid, r, "master_splits", "master ownership splits")
    return flags
