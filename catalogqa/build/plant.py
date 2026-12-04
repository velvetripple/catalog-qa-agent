"""Plant known errors into clean catalogs and record every one in an answer key.

The agent never sees the answer key. The scorer compares the agent's flags with
it to report caught, missed and false alarms. Errors are realistic data-entry
mistakes; they are NOT constrained to what the checks can detect.
"""
from __future__ import annotations

import random
import unicodedata
from collections import Counter, defaultdict

from ..config import SEED
from ..identifiers import gtin_check_digit
from ..names import format_splits, norm_title, parse_splits, split_list

# fault type -> (checks expected to catch it, capability it needs)
FAULT_TYPES = {
    "isrc_malformed":    (("identifiers",), "rules"),
    "isrc_formatting":   (("identifiers",), "rules"),
    "isrc_missing":      (("identifiers",), "rules"),
    "isrc_collision":    (("rights", "identifiers"), "rules"),
    "upc_check_digit":   (("identifiers",), "rules"),
    "splits_total":      (("splits",), "rules"),
    "splits_mismatch":   (("splits",), "rules"),
    "writer_missing":    (("credits",), "rules"),
    "producer_missing":  (("credits",), "rules"),
    "name_variant":      (("credits",), "rules"),
    "artist_misspelled": (("credits", "consistency"), "rules"),
    "cover_no_writer":   (("rights", "credits"), "rules"),
    "date_mismatch":     (("consistency",), "rules"),
    "title_mismatch":    (("consistency",), "musicbrainz"),
    "featured_missing":  (("consistency",), "musicbrainz"),
}
ORDER = list(FAULT_TYPES)


def _release_key(row: dict) -> tuple:
    return (row["release_title"], row["upc"])


def _typo(name: str, rng: random.Random) -> str:
    """A realistic misspelling: dropped, doubled or swapped letter, an initial, or lost accents."""
    folded = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    options = ["drop", "double", "swap"]
    if folded != name:
        options.append("accent")
    if len(name.split()) >= 2 and len(name.split()[0]) > 2:
        options.append("initial")
    for _ in range(30):
        kind = rng.choice(options)
        letters = [i for i, c in enumerate(name) if c.isalpha() and 0 < i < len(name) - 1]
        i = rng.choice(letters)
        if kind == "accent":
            out = folded
        elif kind == "initial":
            first, rest = name.split(" ", 1)
            out = f"{first[0]}. {rest}"
        elif kind == "drop":
            out = name[:i] + name[i + 1:]
        elif kind == "double":
            out = name[:i] + name[i] + name[i:]
        else:
            out = name[:i] + name[i + 1] + name[i] + name[i + 2:] if name[i] != name[i + 1] else name
        if out != name:
            return out
    return name + "e"


class Planter:
    def __init__(self, partner_id: str, rows: list[dict], seed=SEED):
        self.pid = partner_id
        self.rows = rows
        self.by_id = {r["row_id"]: r for r in rows}
        self.rng = random.Random(f"{seed}-plant-{partner_id}")
        self.used: set[str] = set()
        self.key: list[dict] = []

    # ------------------------------------------------------------ helpers
    def _free(self, pred=lambda r: True) -> list[dict]:
        return [r for r in self.rows if r["row_id"] not in self.used and pred(r)]

    def _record(self, ftype, rows, field, clean, planted, note=""):
        checks, needs = FAULT_TYPES[ftype]
        ids = [r["row_id"] for r in rows]
        self.used.update(ids)
        self.key.append({
            "fault_id": f"{self.pid}-F{len(self.key) + 1:02d}", "partner_id": self.pid,
            "row_id": ids[0], "fault_type": ftype, "field": field,
            "clean_value": clean, "planted_value": planted,
            "expected_checks": ";".join(checks), "needs": needs,
            "affected_rows": ";".join(ids), "note": note,
        })
        return True

    def _isrc_rows(self, isrc):
        return [r for r in self.rows if r["isrc"] == isrc]

    # ------------------------------------------------------- fault planters
    def isrc_malformed(self):
        cands = self._free(lambda r: len(self._isrc_rows(r["isrc"])) == 1)
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean, code = r["isrc"], r["isrc"]
        kind = self.rng.choice(["short", "letter_o", "long"])
        if kind == "short":
            bad = code[:-1]
        elif kind == "long":
            bad = code + str(self.rng.randint(0, 9))
        else:
            digits = [i for i in range(7, 12) if code[i] == "0"] or [8]
            i = self.rng.choice(digits)
            bad = code[:i] + "O" + code[i + 1:]
        r["isrc"] = bad
        return self._record("isrc_malformed", [r], "isrc", clean, bad, kind)

    def isrc_formatting(self):
        cands = self._free(lambda r: len(self._isrc_rows(r["isrc"])) == 1)
        if not cands:
            return False
        r = self.rng.choice(cands)
        c = r["isrc"]
        bad = f"{c[:2]}-{c[2:5]}-{c[5:7]}-{c[7:]}"
        if self.rng.random() < 0.5:
            bad = bad.lower()
        r["isrc"] = bad
        return self._record("isrc_formatting", [r], "isrc", c, bad)

    def isrc_missing(self):
        cands = self._free(lambda r: len(self._isrc_rows(r["isrc"])) == 1)
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean, r["isrc"] = r["isrc"], ""
        return self._record("isrc_missing", [r], "isrc", clean, "")

    def isrc_collision(self):
        cands = self._free(lambda r: len(self._isrc_rows(r["isrc"])) == 1)
        if len(cands) < 2:
            return False
        target = self.rng.choice(cands)
        # Source: a different recording whose rows are all untouched (it may sit on
        # two releases already, which is fine and makes the test harder).
        sources = [r for r in self._free() if r is not target
                   and norm_title(r["track_title"]) != norm_title(target["track_title"])
                   and all(x["row_id"] not in self.used for x in self._isrc_rows(r["isrc"]))]
        if not sources:
            return False
        source = self.rng.choice(sources)
        source_rows = self._isrc_rows(source["isrc"])
        clean = target["isrc"]
        target["isrc"] = source["isrc"]
        return self._record("isrc_collision", [target] + source_rows, "isrc", clean, source["isrc"],
                            f"copied from {source['row_id']}")

    def upc_check_digit(self):
        groups = defaultdict(list)
        for r in self.rows:
            groups[_release_key(r)].append(r)
        cands = [g for g in groups.values() if len(g) >= 2 and not any(r["row_id"] in self.used for r in g)]
        if not cands:
            return False
        group = self.rng.choice(cands)
        clean = group[0]["upc"]
        right = gtin_check_digit(clean[:-1])
        wrong = (right + self.rng.randint(1, 9)) % 10
        bad = clean[:-1] + str(wrong)
        for r in group:
            r["upc"] = bad
        return self._record("upc_check_digit", group, "upc", clean, bad, "release-level")

    def splits_total(self):
        cands = self._free()
        if not cands:
            return False
        r = self.rng.choice(cands)
        field = self.rng.choice(["writer_splits", "master_splits"])
        shares, _ = parse_splits(r[field])
        delta = self.rng.choice([-5, 5, -10])
        name, share = shares[0]
        new_share = share + delta if share + delta > 0 else share - delta
        shares[0] = (name, new_share)
        clean, r[field] = r[field], format_splits(shares)
        return self._record("splits_total", [r], field, clean, r[field])

    def splits_mismatch(self):
        everyone = sorted({w for r in self.rows for w in split_list(r["writers"])})
        cands = self._free(lambda r: len(split_list(r["writers"])) >= 1)
        if not cands or len(everyone) < 2:
            return False
        r = self.rng.choice(cands)
        shares, _ = parse_splits(r["writer_splits"])
        outsiders = [w for w in everyone if w not in split_list(r["writers"])]
        if not outsiders:
            return False
        i = self.rng.randrange(len(shares))
        shares[i] = (self.rng.choice(outsiders), shares[i][1])
        clean, r["writer_splits"] = r["writer_splits"], format_splits(shares)
        return self._record("splits_mismatch", [r], "writer_splits", clean, r["writer_splits"],
                            "split holder not credited as writer")

    def writer_missing(self):
        cands = self._free(lambda r: r["is_cover"] == "N")
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean = r["writers"]
        r["writers"], r["writer_splits"] = "", ""
        return self._record("writer_missing", [r], "writers", clean, "")

    def producer_missing(self):
        groups = defaultdict(list)
        for r in self.rows:
            groups[_release_key(r)].append(r)
        cands = [r for g in groups.values() if len(g) >= 3 for r in g if r["row_id"] not in self.used]
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean, r["producers"] = r["producers"], ""
        return self._record("producer_missing", [r], "producers", clean, "")

    def name_variant(self):
        counts = Counter()
        for r in self.rows:
            for field in ("writers", "producers"):
                for name in split_list(r[field]):
                    counts[name] += 1
        names = [n for n, c in counts.items() if c >= 3 and len(n) >= 8]
        self.rng.shuffle(names)
        for name in names:
            cands = self._free(lambda r: name in split_list(r["writers"]) + split_list(r["producers"]))
            if not cands:
                continue
            r = self.rng.choice(cands)
            variant = _typo(name, self.rng)
            changed = []
            for field in ("writers", "producers"):
                items = split_list(r[field])
                if name in items:
                    r[field] = "; ".join(variant if x == name else x for x in items)
                    changed.append(field)
            shares, _ = parse_splits(r["writer_splits"])
            if any(n == name for n, _ in shares):  # same typo copied into the splits
                r["writer_splits"] = format_splits([(variant if n == name else n, s) for n, s in shares])
                changed.append("writer_splits")
            return self._record("name_variant", [r], ";".join(changed), name, variant)
        return False

    def artist_misspelled(self):
        counts = Counter(r["primary_artist"] for r in self.rows)
        cands = self._free(lambda r: counts[r["primary_artist"]] >= 3 and len(r["primary_artist"]) >= 4)
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean = r["primary_artist"]
        r["primary_artist"] = _typo(clean, self.rng)
        return self._record("artist_misspelled", [r], "primary_artist", clean, r["primary_artist"])

    def cover_no_writer(self):
        cands = self._free(lambda r: r["is_cover"] == "Y")
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean = r["writers"]
        r["writers"], r["writer_splits"] = "", ""
        return self._record("cover_no_writer", [r], "writers", clean, "")

    def date_mismatch(self):
        groups = defaultdict(list)
        for r in self.rows:
            groups[_release_key(r)].append(r)
        cands = [r for g in groups.values() if len(g) >= 3 for r in g if r["row_id"] not in self.used]
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean = r["release_date"]
        year = int(clean[:4]) + self.rng.choice([-1, 1])
        r["release_date"] = f"{year}{clean[4:]}"
        return self._record("date_mismatch", [r], "release_date", clean, r["release_date"])

    def title_mismatch(self):
        cands = self._free(lambda r: len(r["track_title"]) >= 6)
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean = r["track_title"]
        words = clean.split()
        bad = " ".join(words[:-1]) if len(words) >= 3 else _typo(clean, self.rng)
        r["track_title"] = bad
        return self._record("title_mismatch", [r], "track_title", clean, bad)

    def featured_missing(self):
        cands = self._free(lambda r: bool(r["featured_artists"]))
        if not cands:
            return False
        r = self.rng.choice(cands)
        clean, r["featured_artists"] = r["featured_artists"], ""
        return self._record("featured_missing", [r], "featured_artists", clean, "")

    # ---------------------------------------------------------------- run
    def plant(self, rate: float = 0.10) -> list[dict]:
        target = max(1, round(len(self.rows) * rate))
        order = ORDER[:]
        self.rng.shuffle(order)
        attempts = 0
        while len(self.key) < target and attempts < len(order) * 3:
            ftype = order[attempts % len(order)]
            attempts += 1
            if any(k["fault_type"] == ftype for k in self.key) and attempts <= len(order):
                continue
            getattr(self, ftype)()
        return self.key
