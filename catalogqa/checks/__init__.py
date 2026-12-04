"""The QA checks. Each module exposes NAME and run(partner, rows) -> list[Flag].

Every flag carries its evidence and a confidence label, and the routing rule is
the same for all of them:
  info                       -> "verified"      (looked suspicious, checked out fine)
  high confidence + safe fix -> "auto-fix"      (mechanical, e.g. ISRC formatting)
  high confidence            -> "report"        (goes in the QA report with a fix)
  medium / low confidence    -> "human-review"  (a person decides, evidence attached)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

SEVERITIES = ("error", "warning", "info")
CONFIDENCE = ("high", "medium", "low")


@dataclass
class Flag:
    partner_id: str
    row_id: str
    check: str
    code: str
    severity: str
    field: str
    message: str
    evidence: str
    confidence: str = "high"
    suggested_fix: str = ""
    auto_fixable: bool = False
    related_rows: str = ""
    route: str = field(default="", init=False)

    def __post_init__(self):
        assert self.severity in SEVERITIES and self.confidence in CONFIDENCE
        if self.severity == "info":
            self.route = "verified"
        elif self.confidence != "high":
            self.route = "human-review"
        elif self.auto_fixable:
            self.route = "auto-fix"
        else:
            self.route = "report"

    def as_row(self) -> dict:
        return asdict(self)


def all_checks():
    from . import consistency, credits, identifiers, rights, splits
    return [identifiers, credits, splits, rights, consistency]


# Capabilities the current build has. "musicbrainz" is added once the consistency
# check compares titles and featured artists with MusicBrainz (next milestone).
CAPABILITIES = {"rules"}
