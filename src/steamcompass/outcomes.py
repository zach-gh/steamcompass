"""Shared qualitative states; absence is never affirmative suitability evidence."""

from enum import StrEnum
from typing import Any


class Outcome(StrEnum):
    FAVORABLE = "favorable"
    UNFAVORABLE = "unfavorable"
    MIXED = "mixed"
    INSUFFICIENT = "insufficient"
    OBSOLETE = "obsolete"
    CONTEXT_ONLY = "context-only"
    MISSING = "missing"


LABELS = {
    Outcome.FAVORABLE: "relevant recent qualified synthetic observations",
    Outcome.UNFAVORABLE: "unfavorable relevant synthetic observations",
    Outcome.MIXED: "mixed relevant synthetic observations",
    Outcome.INSUFFICIENT: "insufficient relevant observations",
    Outcome.OBSOLETE: "obsolete relevant observations",
    Outcome.CONTEXT_ONLY: "context-only observations; suitability unknown",
    Outcome.MISSING: "compatibility remains unknown",
}


def classify(ev: dict[str, Any] | None) -> Outcome:
    if not ev:
        return Outcome.MISSING
    if ev.get("context_only"):
        return Outcome.CONTEXT_ONLY
    if ev.get("obsolete"):
        return Outcome.OBSOLETE
    if (
        ev.get("retained_count", ev.get("distinct_support", 0)) < 3
        or ev.get("distinct_support", 0) < 3
    ):
        return Outcome.INSUFFICIENT
    if ev.get("conflicts", 0):
        return Outcome.INSUFFICIENT
    yes, no = ev.get("favorable", 0), ev.get("unfavorable", 0) + ev.get("adverse_prerequisites", 0)
    if yes and no:
        return Outcome.MIXED
    if no:
        return Outcome.UNFAVORABLE
    if yes:
        return Outcome.FAVORABLE
    return Outcome.INSUFFICIENT
