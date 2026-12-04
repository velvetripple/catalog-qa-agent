"""Command line entry point.

  python -m catalogqa              run every check on the demo catalogs and score them
  python -m catalogqa build-data   rebuild the demo catalogs (uses the MusicBrainz cache;
                                   add --online to fetch anything missing)
"""
from __future__ import annotations

import argparse
import sys
import time
from collections import Counter

from . import __version__
from .config import ROOT
from .evaluate import stress_test
from .pipeline import run_checks, write_flags
from .score import score, write_scorecard


def _rel(path):
    try:
        return path.relative_to(ROOT)
    except ValueError:
        return path


def cmd_demo(args) -> int:
    start = time.time()
    flags, sizes = run_checks()
    paths = write_flags(flags)
    result = score(flags)
    card = write_scorecard(result, sizes, flags)
    sev = Counter(f.severity for f in flags)
    routes = Counter(f.route for f in flags)
    print(f"Catalog QA Agent {__version__}")
    print(f"  Checked {sum(sizes.values())} tracks from {len(sizes)} partners in {time.time() - start:.1f}s")
    print(f"  Flags: {sev['error']} errors, {sev['warning']} warnings | "
          f"auto-fix {routes['auto-fix']}, report {routes['report']}, human review {routes['human-review']}")
    print(f"  Checked and fine: {result['verified_ok']} tracks reusing an ISRC correctly")
    print(f"  Planted errors caught: {result['caught']} of {result['scored']} scored "
          f"({len(result['pending'])} more need the MusicBrainz comparison)")
    print(f"  False alarms: {result['false_alarm_count']}")
    for r in result["missed"]:
        print(f"    missed {r['fault_id']} {r['fault_type']} on {r['row_id']}")
    st = stress_test(args.stress_sets) if args.stress_sets else None
    if st:
        pct = 100 * st["caught"] / max(st["scored"], 1)
        line = (f"Stress test: {st['sets']} fresh sets of planted errors, caught {st['caught']} of {st['scored']} "
                f"({pct:.1f}%), {st['false_alarms']} false alarms ({st['pending']} more need the MusicBrainz comparison)")
        print(f"  {line}")
        with card.open("a", encoding="utf-8") as fh:
            fh.write(f"\n## Stress test\n\n{line}.\n")
            if st["missed_by_type"]:
                fh.write("\nMissed by type: " + ", ".join(f"{k} {v}" for k, v in st["missed_by_type"].items()) + "\n")
            if st["false_alarms_by_code"]:
                fh.write("\nFalse alarms by check: " + ", ".join(f"{k} {v}" for k, v in st["false_alarms_by_code"].items()) + "\n")
    print(f"  Files: {_rel(paths['flags'])}, {_rel(paths['human_review'])}, {_rel(paths['auto_fix'])}, {_rel(card)}")
    return 0


def cmd_build(args) -> int:
    from .build.run import build_all
    build_all(offline=not args.online)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="catalogqa", description="Catalog QA Agent")
    sub = parser.add_subparsers(dest="command")
    parser.add_argument("--stress-sets", type=int, default=25,
                        help="fresh error sets for the stress test (0 to skip)")
    sub.add_parser("demo", help="run all checks on the demo catalogs and score them (default)")
    build = sub.add_parser("build-data", help="rebuild demo catalogs from the MusicBrainz cache")
    build.add_argument("--online", action="store_true", help="fetch anything missing from MusicBrainz")
    args = parser.parse_args(argv)
    if args.command == "build-data":
        return cmd_build(args)
    return cmd_demo(args)


if __name__ == "__main__":
    sys.exit(main())
