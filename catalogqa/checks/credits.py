"""Credits: missing artists, writers and producers, and one person spelled several ways.

Name matching here is the rules layer: exact matches after ignoring case,
punctuation and accents are high confidence; near matches go to human review
until the Claude layer weighs them with MusicBrainz evidence.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from ..identifiers import normalize_upc
from ..names import initial_match, norm_name, norm_title, similarity, split_list, typo_distance
from . import Flag

NAME = "credits"
NAME_FIELDS = ("primary_artist", "featured_artists", "writers", "producers")
FUZZY_THRESHOLD = 0.86


def _names_in(row: dict, field: str) -> list[str]:
    if field == "primary_artist":
        name = row[field].strip()
        return [name] if name else []
    return split_list(row[field])


def run(partner: dict, rows: list[dict]) -> list[Flag]:
    pid, flags = partner["id"], []

    # ---- required credits
    for r in rows:
        if not r["primary_artist"].strip():
            flags.append(Flag(pid, r["row_id"], NAME, "artist_missing", "error", "primary_artist",
                              f"'{r['track_title']}' has no primary artist", "primary_artist is empty",
                              suggested_fix="Add the primary artist exactly as on the release"))
        if not split_list(r["writers"]) and r["is_cover"] != "Y":  # covers: rights check
            flags.append(Flag(pid, r["row_id"], NAME, "writer_missing", "error", "writers",
                              f"'{r['track_title']}' has no songwriter credited, so publishing royalties have nowhere to go",
                              "writers is empty",
                              suggested_fix="Collect writer names (and splits) from the partner before release"))

    # ---- producer missing when the rest of the release credits one
    releases = defaultdict(list)
    for r in rows:
        releases[(norm_title(r["release_title"]), normalize_upc(r["upc"]))].append(r)
    for group in releases.values():
        if len(group) < 3:
            continue
        with_producer = [g for g in group if split_list(g["producers"])]
        share = len(with_producer) / len(group)
        if share < 0.6:
            continue  # this release just doesn't list producers; nothing to compare against
        usual = Counter(p for g in with_producer for p in split_list(g["producers"])).most_common(1)[0][0]
        for g in group:
            if not split_list(g["producers"]):
                flags.append(Flag(pid, g["row_id"], NAME, "producer_missing", "warning", "producers",
                                  f"'{g['track_title']}' has no producer, but {len(with_producer)} of the other "
                                  f"{len(group) - 1} tracks on '{g['release_title']}' credit one",
                                  f"Most common producer on this release: {usual}",
                                  confidence="high" if share >= 0.8 else "medium",
                                  suggested_fix=f"Confirm the producer with the partner (likely {usual})"))

    # ---- one person, several spellings
    usage: dict[str, list[tuple[str, str]]] = defaultdict(list)  # display name -> [(row_id, field)]
    for r in rows:
        for field in NAME_FIELDS:
            for name in _names_in(r, field):
                usage[name].append((r["row_id"], field))
    by_norm = defaultdict(list)
    for name in usage:
        by_norm[norm_name(name)].append(name)

    def count(names):  # distinct tracks a spelling appears on (not field occurrences)
        return len({row_id for n in names for row_id, _ in usage[n]})

    def fields_of(variant):  # row_id -> fields where the variant appears (one flag per row)
        out = defaultdict(list)
        for row_id, field in usage[variant]:
            out[row_id].append(field)
        return out

    # (a) same name after ignoring case/punctuation/accents: high confidence, safe to auto-fix
    for key, names in by_norm.items():
        if len(names) < 2:
            continue
        canonical = max(names, key=lambda n: len(usage[n]))
        for variant in names:
            if variant == canonical:
                continue
            for row_id, fields in fields_of(variant).items():
                flags.append(Flag(pid, row_id, NAME, "name_variant", "warning", ";".join(fields),
                                  f"'{variant}' ({', '.join(fields)}) looks like '{canonical}' written differently",
                                  f"Identical once case, punctuation and accents are ignored; '{canonical}' is "
                                  f"on {count([canonical])} tracks, '{variant}' on {count([variant])}",
                                  suggested_fix=f"Use '{canonical}'", auto_fixable=True))

    # (b) near matches: probably a typo, but two real people can have similar names
    keys = list(by_norm)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            initials = initial_match(a, b)  # initials shorten a name a lot: no length shortcut
            if not initials and abs(len(a) - len(b)) > 4:
                continue
            ratio = similarity(a, b)
            one_typo = max(len(a), len(b)) >= 4 and typo_distance(a, b) == 1
            if ratio < FUZZY_THRESHOLD and not initials and not one_typo:
                continue
            ca, cb = count(by_norm[a]), count(by_norm[b])
            if max(ca, cb) < 2 * min(ca, cb):
                # Similar usage: can't tell which spelling is right, and two real people
                # can have near-identical names. Ask a person, low confidence.
                pair_rows = sorted({r for n in by_norm[a] + by_norm[b] for r, _ in usage[n]})
                spellings = [max(by_norm[k], key=lambda n: len(usage[n])) for k in (a, b)]
                for row_id in pair_rows:
                    flags.append(Flag(pid, row_id, NAME, "name_variant_unclear", "warning", "credits",
                                      f"'{spellings[0]}' and '{spellings[1]}' may be one person spelled two ways",
                                      f"{'initial' if initials else 'one-letter difference' if one_typo else f'similarity {ratio:.2f}'}; "
                                      f"each spelling is on {ca} and {cb} track(s), so neither is clearly the usual one",
                                      confidence="low", related_rows=";".join(pair_rows),
                                      suggested_fix="Check with the partner whether these are the same person"))
                continue
            canonical_key, variant_key = (a, b) if ca > cb else (b, a)
            canonical = max(by_norm[canonical_key], key=lambda n: len(usage[n]))
            why = ("same surname, first name shortened to an initial" if initials
                   else "one letter dropped, added, changed or swapped" if one_typo
                   else f"spelling similarity {ratio:.2f}")
            for variant in by_norm[variant_key]:
                for row_id, fields in fields_of(variant).items():
                    flags.append(Flag(pid, row_id, NAME, "name_variant", "warning", ";".join(fields),
                                      f"'{variant}' ({', '.join(fields)}) may be a misspelling of '{canonical}'",
                                      f"{why}; '{canonical}' is on {count(by_norm[canonical_key])} tracks "
                                      f"in this catalog, '{variant}' on {count([variant])}",
                                      confidence="medium",
                                      suggested_fix=f"Probably '{canonical}'; confirm before changing"))
    return flags
