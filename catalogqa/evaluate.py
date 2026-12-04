"""Stress test: plant fresh errors into the clean catalogs many times and score each set.

The main demo catalogs were also used to build the rules, so their score could be
flattering. Fresh, randomly planted error sets that the rules have never seen give
a more honest estimate of how the agent would do on new data.
"""
from __future__ import annotations

import copy
from collections import Counter

import pandas as pd

from .build.catalogs import load_partners
from .build.plant import Planter
from .checks import all_checks
from .config import CATALOG_COLUMNS, TRUTH_DIR
from .pipeline import partner_slug
from .score import score


def load_clean(partner: dict) -> list[dict]:
    frame = pd.read_csv(TRUTH_DIR / f"{partner_slug(partner)}_clean.csv", dtype=str, keep_default_na=False)
    return frame[CATALOG_COLUMNS].to_dict("records")


def stress_test(n_sets: int = 25, rate: float = 0.10) -> dict:
    partners = load_partners()
    clean = {p["id"]: load_clean(p) for p in partners}
    totals = Counter()
    missed_types, false_codes = Counter(), Counter()
    for s in range(1, n_sets + 1):
        flags, key = [], []
        for partner in partners:
            rows = copy.deepcopy(clean[partner["id"]])
            key += Planter(partner["id"], rows, seed=f"stress-{s}").plant(rate=rate)
            for check in all_checks():
                flags += check.run(partner, rows)
        result = score(flags, key)
        totals["scored"] += result["scored"]
        totals["caught"] += result["caught"]
        totals["pending"] += len(result["pending"])
        totals["false_alarms"] += result["false_alarm_count"]
        missed_types.update(r["fault_type"] for r in result["missed"])
        false_codes.update(f"{f.check}/{f.code}" for f in result["false_alarms"])
    return {"sets": n_sets, **totals, "missed_by_type": dict(missed_types.most_common()),
            "false_alarms_by_code": dict(false_codes.most_common())}
