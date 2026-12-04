"""Load partner catalogs, run every check, write the flag files."""
from __future__ import annotations

import csv
from dataclasses import fields as dc_fields
from pathlib import Path

import pandas as pd

from .build.catalogs import load_partners
from .checks import Flag, all_checks
from .config import CATALOG_DIR, OUT


def partner_slug(partner: dict) -> str:
    return f"{partner['id']}_{partner['name'].lower().replace(' ', '-')}"


def load_catalog(partner: dict, catalog_dir: Path = CATALOG_DIR) -> list[dict]:
    path = catalog_dir / f"{partner_slug(partner)}.csv"
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)  # keep '' as '', never NaN
    return frame.to_dict("records")


def run_checks(partners: list[dict] | None = None, catalog_dir: Path = CATALOG_DIR) -> tuple[list[Flag], dict]:
    partners = partners or load_partners()
    flags, sizes = [], {}
    for partner in partners:
        rows = load_catalog(partner, catalog_dir)
        sizes[partner["id"]] = len(rows)
        for check in all_checks():
            flags += check.run(partner, rows)
    return flags, sizes


def write_flags(flags: list[Flag], out_dir: Path = OUT) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    columns = [f.name for f in dc_fields(Flag)]
    order = {"error": 0, "warning": 1, "info": 2}
    flags = sorted(flags, key=lambda f: (f.partner_id, order[f.severity], f.row_id, f.check))
    paths = {
        "flags": out_dir / "flags.csv",
        "human_review": out_dir / "human_review.csv",
        "auto_fix": out_dir / "auto_fixes.csv",
    }
    selections = {
        "flags": flags,
        "human_review": [f for f in flags if f.route == "human-review"],
        "auto_fix": [f for f in flags if f.route == "auto-fix"],
    }
    for key, path in paths.items():
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns)
            writer.writeheader()
            writer.writerows(f.as_row() for f in selections[key])
    return paths
