"""Paths and constants shared by the whole project."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"

PARTNERS_FILE = DATA / "partners.json"
MB_CACHE_DIR = DATA / "mb_cache"        # cached MusicBrainz responses (committed)
CATALOG_DIR = DATA / "catalogs"         # partner submissions: the agent's input
TRUTH_DIR = DATA / "truth"              # clean versions, used only for scoring
PERFORMANCE_DIR = DATA / "performance"  # synthetic streams and saves
ANSWER_KEY = DATA / "answer_key.csv"    # every planted error, kept apart from the input

MB_BASE = "https://musicbrainz.org/ws/2"
# MusicBrainz asks every client to identify itself with a name, version and contact.
USER_AGENT = "CatalogQAAgent/0.1 ( https://github.com/velvetripple/catalog-qa-agent )"

SEED = 1214  # fixed so the demo catalogs and planted errors are reproducible

# Columns of a partner catalog, in order. One row per track on a release.
CATALOG_COLUMNS = [
    "row_id", "release_title", "release_type", "upc", "release_date", "label",
    "track_number", "track_title", "primary_artist", "featured_artists", "isrc",
    "duration", "writers", "writer_splits", "producers", "master_splits", "is_cover",
]
