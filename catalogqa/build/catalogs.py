"""Turn real MusicBrainz releases into clean partner catalogs.

"Clean" means every row passes every check by construction: it has an ISRC that
belongs to one recording only, a valid UPC, at least one writer and producer, and
splits that add up. Any flag the agent raises on an unplanted row is therefore a
genuine false alarm, which keeps the scorecard honest.
"""
from __future__ import annotations

import json
import math
import random
import re
from collections import Counter, defaultdict

from ..config import PARTNERS_FILE, SEED
from ..identifiers import isrc_problem, to_release_upc
from ..musicbrainz import MusicBrainz
from ..names import format_splits, norm_title

WRITER_ROLES = {"composer", "lyricist", "writer"}
FEAT_RE = re.compile(r"\b(feat\.?|ft\.?|featuring)\s*$", re.IGNORECASE)
SPLIT_TEMPLATES = {2: [(50, 50), (60, 40), (70, 30)], 3: [(34, 33, 33), (40, 30, 30), (50, 25, 25)]}


def load_partners() -> list[dict]:
    return json.loads(PARTNERS_FILE.read_text())["partners"]


# --------------------------------------------------------------- releases
def _track_count(release: dict) -> int:
    return sum(m.get("track-count", 0) for m in release.get("media", []))


def _standard_edition(releases: list[dict]) -> dict:
    """The standard edition of a release group: the most common track count
    (skips deluxe and anniversary editions), then the earliest date, then a
    worldwide digital release if there's a tie."""
    counts = Counter(_track_count(r) for r in releases)
    standard = max(counts, key=lambda n: (counts[n], -n))

    def rank(r):
        formats = {m.get("format") for m in r.get("media", [])}
        return (_track_count(r) != standard, r.get("date") or "9999",
                "Digital Media" not in formats, r.get("country") != "XW")
    return sorted(releases, key=rank)[0]


def pick_release_groups(mb: MusicBrainz, artist_mbid: str) -> tuple[list[dict], list[dict]]:
    """Best release per release group, split into (albums_and_eps, singles).
    Keeps official studio releases where the artist is the main credit and the
    barcode is a valid UPC/EAN; prefers the worldwide digital edition."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for rel in mb.browse_releases(artist_mbid):
        credit = rel.get("artist-credit") or []
        group = rel.get("release-group") or {}
        if not credit or credit[0]["artist"]["id"] != artist_mbid:
            continue
        if group.get("secondary-types") or group.get("primary-type") not in ("Album", "EP", "Single"):
            continue
        if not rel.get("date") or not to_release_upc(rel.get("barcode")):
            continue
        groups[group["id"]].append(rel)
    best = []
    for releases in groups.values():
        rel = _standard_edition(releases)
        group = rel["release-group"]
        best.append({"id": rel["id"], "type": group["primary-type"], "title": rel["title"],
                     "first_date": group.get("first-release-date") or rel["date"]})
    best.sort(key=lambda r: r["first_date"])
    albums = [r for r in best if r["type"] == "Album"] + [r for r in best if r["type"] == "EP"]
    singles = [r for r in best if r["type"] == "Single"]
    return albums, singles


# ----------------------------------------------------------------- tracks
def _artist_credit(credit: list[dict]) -> tuple[str, list[str]]:
    """'Daft Punk feat. Pharrell Williams & Nile Rodgers' -> ('Daft Punk', ['Pharrell Williams', 'Nile Rodgers'])"""
    primary, featured, in_featured = "", [], False
    for part in credit or []:
        if in_featured:
            featured.append(part["name"])
        else:
            primary += part["name"]
            joiner = part.get("joinphrase", "")
            if FEAT_RE.search(joiner.strip()):
                in_featured = True
            else:
                primary += joiner
    return primary.strip(), featured


def _ordered_unique(items):
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def release_tracks(release: dict) -> list[dict]:
    """Flatten a full MusicBrainz release into track dicts with credits."""
    release_producers = [r["artist"]["name"] for r in release.get("relations", [])
                         if r.get("type") == "producer" and "artist" in r]
    group = release.get("release-group") or {}
    out = []
    for medium in release.get("media", []):
        for track in medium.get("tracks", []):
            rec = track["recording"]
            producers = [r["artist"]["name"] for r in rec.get("relations", [])
                         if r.get("type") == "producer" and "artist" in r]
            writers, is_cover = [], False
            for rel in rec.get("relations", []):
                if rel.get("type") == "performance" and "work" in rel:
                    is_cover = is_cover or "cover" in (rel.get("attributes") or [])
                    writers += [w["artist"]["name"] for w in rel["work"].get("relations", [])
                                if w.get("type") in WRITER_ROLES and "artist" in w]
            primary, featured = _artist_credit(track.get("artist-credit") or rec.get("artist-credit"))
            isrcs = sorted(i for i in (rec.get("isrcs") or []) if isrc_problem(i) is None)
            out.append({
                "release_title": release["title"],
                "release_type": group.get("primary-type", ""),
                "upc": to_release_upc(release.get("barcode")) or "",
                "release_date": release.get("date", ""),
                "track_number": len(out) + 1,
                "track_title": rec["title"],
                "primary_artist": primary,
                "featured_artists": "; ".join(featured),
                "isrc": isrcs[0] if isrcs else "",
                "length_ms": rec.get("length") or 0,
                "writers": _ordered_unique(writers),
                "producers": _ordered_unique(producers + release_producers),
                "is_cover": "Y" if is_cover else "N",
                "mb_recording_id": rec["id"],
                "mb_release_id": release["id"],
                "first_release_date": rec.get("first-release-date", ""),
            })
    return out


def _complete(track: dict) -> bool:
    return bool(track["isrc"] and track["writers"] and track["producers"] and track["primary_artist"])


# ------------------------------------------------------------ synthetic bits
def _duration(ms: int) -> str:
    seconds = round(ms / 1000)
    return f"{seconds // 60}:{seconds % 60:02d}"


def _writer_shares(writers: list[str], rng: random.Random) -> list[tuple[str, float]]:
    n = len(writers)
    if n in SPLIT_TEMPLATES:
        return list(zip(writers, rng.choice(SPLIT_TEMPLATES[n])))
    if n == 1:
        return [(writers[0], 100)]
    cents = [10000 // n] * n           # equal shares that still add to exactly 100.00
    for i in range(10000 - sum(cents)):
        cents[i] += 1
    return [(w, c / 100) for w, c in zip(writers, cents)]


def _master_split(partner: dict, artist: str) -> str:
    owner, artist_share = partner["master_split"]["owner"], partner["master_split"]["artist"]
    shares = [(partner["label"], owner), (artist, artist_share)]
    if partner["label"] == artist or owner == 0:
        shares = [(artist, 100)]
    return format_splits([s for s in shares if s[1] > 0])


# ------------------------------------------------------------------ build
def build_partner(mb: MusicBrainz, partner: dict, log=print) -> list[dict]:
    rng = random.Random(f"{SEED}-{partner['id']}")
    quota = math.ceil(partner["target_tracks"] / len(partner["artists"]))
    rows: list[dict] = []
    for artist in partner["artists"]:
        albums, singles = pick_release_groups(mb, artist["mbid"])
        artist_rows, album_titles = [], set()
        for album in albums[: partner["max_albums_per_artist"]]:
            if len(artist_rows) >= quota:
                break
            tracks = [t for t in release_tracks(mb.release_full(album["id"])) if _complete(t)]
            artist_rows += tracks
            album_titles |= {norm_title(t["track_title"]) for t in tracks}
        # Singles that also sit on a chosen album: the same recording on two releases
        # legitimately shares one ISRC, and the agent must not flag that.
        picked = 0
        for single in singles:
            if picked >= partner["max_singles_per_artist"] or norm_title(single["title"]) not in album_titles:
                continue
            tracks = [t for t in release_tracks(mb.release_full(single["id"])) if _complete(t)]
            if tracks:
                artist_rows += tracks[:1]
                picked += 1
        log(f"  {partner['id']} {artist['name']:<26} {len(artist_rows):>3} complete tracks")
        rows += artist_rows

    # Drop anything MusicBrainz itself has tangled: one ISRC on two recordings.
    recordings_by_isrc = defaultdict(set)
    for r in rows:
        recordings_by_isrc[r["isrc"]].add(r["mb_recording_id"])
    rows = [r for r in rows if len(recordings_by_isrc[r["isrc"]]) == 1]
    # Drop exact duplicates (same recording twice on one release).
    seen, unique = set(), []
    for r in rows:
        key = (r["mb_release_id"], r["mb_recording_id"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    rows = unique

    splits_by_release = {}
    for i, r in enumerate(rows, start=1):
        r["row_id"] = f"{partner['id']}-{i:04d}"
        r["label"] = partner["label"]
        r["duration"] = _duration(r.pop("length_ms"))
        key = (r["mb_release_id"], tuple(r["writers"]))
        if key not in splits_by_release:
            splits_by_release[key] = format_splits(_writer_shares(r["writers"], rng))
        r["writer_splits"] = splits_by_release[key]
        r["master_splits"] = _master_split(partner, r["primary_artist"])
        r["writers"] = "; ".join(r["writers"])
        r["producers"] = "; ".join(r["producers"])
    return rows


def synthetic_performance(partner: dict, rows: list[dict]) -> list[dict]:
    """Made-up 28-day streams and saves so the partner page has something to chart.
    Clearly synthetic: lognormal draws, seeded, nothing to do with real plays."""
    rng = random.Random(f"{SEED}-perf-{partner['id']}")
    out = []
    for r in rows:
        boost = 2.5 if r["release_type"] == "Single" else (1.6 if int(r["track_number"]) <= 3 else 1.0)
        streams = int(rng.lognormvariate(10.2, 1.1) * boost)
        out.append({"row_id": r["row_id"], "isrc": r["isrc"], "streams_28d": streams,
                    "saves_28d": int(streams * rng.uniform(0.015, 0.06)), "synthetic": "yes"})
    return out
