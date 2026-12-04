"""Identifiers: missing, malformed or misformatted ISRCs; bad UPC/EAN barcodes."""
from __future__ import annotations

from collections import defaultdict

from ..identifiers import isrc_problem, normalize_isrc, normalize_upc, upc_problem
from ..names import norm_title
from . import Flag

NAME = "identifiers"


def run(partner: dict, rows: list[dict]) -> list[Flag]:
    pid, flags = partner["id"], []

    # ---- ISRC, one per track
    for r in rows:
        raw = r["isrc"]
        problem = isrc_problem(raw)
        if problem == "missing":
            flags.append(Flag(pid, r["row_id"], NAME, "isrc_missing", "error", "isrc",
                              f"'{r['track_title']}' has no ISRC, so its streams can't be tracked or paid out",
                              "ISRC field is empty",
                              suggested_fix="Get the ISRC from the partner, or assign a new one if the recording never had one"))
        elif problem:
            flags.append(Flag(pid, r["row_id"], NAME, "isrc_malformed", "error", "isrc",
                              f"ISRC '{raw}' is not valid: it {problem}",
                              f"ISO 3901 structure is CC-XXX-YY-NNNNN (12 characters); '{normalize_isrc(raw)}' {problem}",
                              suggested_fix="Confirm the correct ISRC with the partner; don't guess, ISRCs have no check digit"))
        elif raw != normalize_isrc(raw):
            fixed = normalize_isrc(raw)
            flags.append(Flag(pid, r["row_id"], NAME, "isrc_formatting", "warning", "isrc",
                              f"ISRC '{raw}' is written in display format; distribution needs '{fixed}'",
                              "Valid once hyphens, spaces and lowercase are removed",
                              suggested_fix=f"Replace with {fixed}", auto_fixable=True))

    # ---- the same ISRC twice on one release is always wrong
    by_release_isrc = defaultdict(list)
    for r in rows:
        code = normalize_isrc(r["isrc"])
        if code and isrc_problem(code) is None:
            by_release_isrc[(norm_title(r["release_title"]), normalize_upc(r["upc"]), code)].append(r)
    for (_, _, code), group in by_release_isrc.items():
        if len(group) > 1:
            ids = [g["row_id"] for g in group]
            for g in group:
                flags.append(Flag(pid, g["row_id"], NAME, "isrc_duplicate_on_release", "error", "isrc",
                                  f"ISRC {code} is used by {len(group)} tracks on '{g['release_title']}'",
                                  f"Rows {', '.join(ids)} share it", related_rows=";".join(ids),
                                  suggested_fix="Each track on a release needs its own ISRC"))

    # ---- UPC/EAN, checked once per release
    releases = defaultdict(list)
    for r in rows:
        releases[(r["release_title"], normalize_upc(r["upc"]))].append(r)
    for (title, upc), group in releases.items():
        problem = upc_problem(upc)
        if not problem:
            continue
        ids = [g["row_id"] for g in group]
        msg = (f"Release '{title}' has no UPC" if problem == "missing"
               else f"UPC {upc} on '{title}' is invalid: {problem}")
        flags.append(Flag(pid, group[0]["row_id"], NAME, "upc_invalid", "error", "upc", msg,
                          f"Mod-10 GTIN check on the barcode; applies to {len(group)} track(s)",
                          related_rows=";".join(ids),
                          suggested_fix="Confirm the barcode with the partner before delivery; a store will reject it"))

    # ---- one release, several UPCs / one UPC, several releases
    by_upc = defaultdict(set)
    by_release = defaultdict(set)
    for r in rows:
        upc = normalize_upc(r["upc"])
        if upc and not upc_problem(upc):
            by_upc[upc].add(r["release_title"])
            by_release[(norm_title(r["release_title"]), r["release_type"], r["release_date"])].add(upc)
    for upc, titles in by_upc.items():
        if len(titles) > 1:
            first = next(r for r in rows if normalize_upc(r["upc"]) == upc)
            flags.append(Flag(pid, first["row_id"], NAME, "upc_shared", "error", "upc",
                              f"UPC {upc} is used by {len(titles)} different releases",
                              "Releases: " + "; ".join(sorted(titles)),
                              suggested_fix="Each release (and each edition) needs its own UPC"))
    for key, upcs in by_release.items():
        if len(upcs) > 1:
            first = next(r for r in rows if (norm_title(r["release_title"]), r["release_type"], r["release_date"]) == key)
            flags.append(Flag(pid, first["row_id"], NAME, "release_multiple_upcs", "error", "upc",
                              f"'{first['release_title']}' has {len(upcs)} different UPCs across its tracks",
                              "UPCs: " + ", ".join(sorted(upcs)),
                              suggested_fix="All tracks on one release share one UPC"))
    return flags
