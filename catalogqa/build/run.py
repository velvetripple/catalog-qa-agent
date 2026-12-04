"""`python -m catalogqa build-data`: rebuild every demo file from MusicBrainz (or its cache)."""
from __future__ import annotations

import copy
import csv
from pathlib import Path

from ..config import ANSWER_KEY, CATALOG_COLUMNS, CATALOG_DIR, PERFORMANCE_DIR, TRUTH_DIR
from ..musicbrainz import MusicBrainz
from .catalogs import build_partner, load_partners, synthetic_performance
from .plant import Planter

TRUTH_EXTRA = ["mb_recording_id", "mb_release_id", "first_release_date"]
KEY_COLUMNS = ["fault_id", "partner_id", "row_id", "fault_type", "field", "clean_value",
               "planted_value", "expected_checks", "needs", "affected_rows", "note"]


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_all(offline: bool = False, rate: float = 0.10, log=print) -> dict:
    mb = MusicBrainz(offline=offline)
    answer_key, summary = [], {}
    for partner in load_partners():
        log(f"Building partner {partner['id']} · {partner['name']} ({partner['kind']})")
        clean = build_partner(mb, partner, log=log)
        submitted = copy.deepcopy(clean)
        faults = Planter(partner["id"], submitted).plant(rate=rate)
        answer_key += faults
        slug = f"{partner['id']}_{partner['name'].lower().replace(' ', '-')}"
        write_csv(TRUTH_DIR / f"{slug}_clean.csv", clean, CATALOG_COLUMNS + TRUTH_EXTRA)
        write_csv(CATALOG_DIR / f"{slug}.csv", submitted, CATALOG_COLUMNS)
        write_csv(PERFORMANCE_DIR / f"{slug}_performance.csv", synthetic_performance(partner, clean),
                  ["row_id", "isrc", "streams_28d", "saves_28d", "synthetic"])
        summary[partner["id"]] = {"tracks": len(clean), "planted": len(faults)}
        log(f"  -> {len(clean)} tracks, {len(faults)} planted errors\n")
    write_csv(ANSWER_KEY, answer_key, KEY_COLUMNS)
    log(f"MusicBrainz: {mb.stats['requests']} requests, {mb.stats['cache_hits']} cache hits, "
        f"{mb.stats['retries']} retries")
    return summary
