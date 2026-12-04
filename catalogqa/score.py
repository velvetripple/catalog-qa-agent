"""Score the agent's flags against the answer key: caught, missed, false alarms.

A planted error counts as caught when an error/warning flag from one of its
expected checks lands on one of its affected rows. A false alarm is an
error/warning flag on a row that has no planted error at all (the clean rows
are clean by construction, so these are real mistakes by the agent).
Errors that need a capability this build doesn't have yet are reported as
"not scored yet" instead of being quietly dropped.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pandas as pd

from .checks import CAPABILITIES, Flag
from .config import ANSWER_KEY, OUT

ALARM = ("error", "warning")


def load_key(answer_key: Path = ANSWER_KEY) -> list[dict]:
    return pd.read_csv(answer_key, dtype=str, keep_default_na=False).to_dict("records")


def score(flags: list[Flag], key: list[dict] | None = None, capabilities=CAPABILITIES) -> dict:
    key = load_key() if key is None else key
    alarms = [f for f in flags if f.severity in ALARM]
    by_row = defaultdict(list)
    for f in alarms:
        by_row[(f.partner_id, f.row_id)].append(f)

    planted_rows = set()
    for k in key:
        for row_id in k["affected_rows"].split(";"):
            planted_rows.add((k["partner_id"], row_id))

    results = []
    for k in key:
        expected = set(k["expected_checks"].split(";"))
        rows = [(k["partner_id"], r) for r in k["affected_rows"].split(";")]
        hits = [f for row in rows for f in by_row.get(row, []) if f.check in expected]
        # Caught counts even when the error "needs" a later capability: a rule got there first.
        status = "caught" if hits else ("pending" if k["needs"] not in capabilities else "missed")
        results.append({**k, "status": status,
                        "caught_by": "; ".join(sorted({f"{f.check}/{f.code}" for f in hits}))})

    def touches_planted(f: Flag) -> bool:
        # A flag about a group of rows (e.g. two tracks sharing an ISRC) is fair if any row in it is planted.
        rows = {f.row_id, *filter(None, f.related_rows.split(";"))}
        return any((f.partner_id, r) in planted_rows for r in rows)

    false_alarms = [f for f in alarms if not touches_planted(f)]
    distinct_false = {(f.partner_id, f.row_id, f.check, f.code) for f in false_alarms}
    scored = [r for r in results if r["status"] != "pending"]
    caught = [r for r in scored if r["status"] == "caught"]
    return {
        "results": results,
        "scored": len(scored),
        "caught": len(caught),
        "missed": [r for r in scored if r["status"] == "missed"],
        "pending": [r for r in results if r["status"] == "pending"],
        "false_alarms": false_alarms,
        "false_alarm_count": len(distinct_false),
        "verified_ok": len({(f.partner_id, f.row_id) for f in flags if f.severity == "info"}),
    }


def write_scorecard(result: dict, sizes: dict, flags: list[Flag], out_dir: Path = OUT) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = ["# Catalog QA Agent: scorecard", "",
             "Scored against the answer key of planted errors (`data/answer_key.csv`). "
             "All catalogs, splits and streams are synthetic test data built on public MusicBrainz recordings.", "",
             f"- **Tracks checked:** {sum(sizes.values())} across {len(sizes)} partners",
             f"- **Planted errors caught:** {result['caught']} of {result['scored']} scored",
             f"- **False alarms:** {result['false_alarm_count']}",
             f"- **Not scored yet:** {len(result['pending'])} (need the MusicBrainz comparison, next milestone)",
             f"- **Checked and fine:** {result['verified_ok']} tracks that reuse an ISRC correctly (same recording on two releases)",
             f"- **Sent to human review:** {sum(1 for f in flags if f.route == 'human-review')} flags", "",
             "## By error type", "", "| Error type | Planted | Caught | Missed | Not scored yet |",
             "|---|---|---|---|---|"]
    by_type = defaultdict(lambda: {"planted": 0, "caught": 0, "missed": 0, "pending": 0})
    for r in result["results"]:
        t = by_type[r["fault_type"]]
        t["planted"] += 1
        t[r["status"]] += 1
    for ftype, t in sorted(by_type.items()):
        lines.append(f"| {ftype} | {t['planted']} | {t['caught']} | {t['missed']} | {t['pending']} |")
    if result["missed"]:
        lines += ["", "## Missed", ""]
        lines += [f"- {r['fault_id']} `{r['fault_type']}` on {r['row_id']} ({r['field']}): "
                  f"'{r['clean_value']}' -> '{r['planted_value']}'" for r in result["missed"]]
    if result["false_alarms"]:
        lines += ["", "## False alarms", ""]
        lines += [f"- {f.partner_id} {f.row_id} `{f.check}/{f.code}`: {f.message}" for f in result["false_alarms"]]
    path = out_dir / "scorecard.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
