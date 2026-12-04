"""Conservative local prerequisite policy, independent of producer branch assertions."""

from typing import Any

POLICY = "sc-configured-prerequisites-v1"
QUESTIONS = ("install", "menu", "start", "configured", "untinkered")
ANSWERS = ("yes", "no", "unknown", "conflict", "inapplicable")


def interpretation(r: dict[str, Any]) -> tuple[str, bool, bool]:
    """Return qualified subjective answer, explicit adverse prerequisite, contradiction.

    Never rewrite a literal question answer. Untinkered qualification is intentionally
    absent. Unknown prerequisites withhold this record's subjective interpretation.
    """
    prerequisites = tuple(r[q] for q in QUESTIONS[:3])
    adverse = "no" in prerequisites
    conflict = (
        bool(r.get("conflict"))
        or "conflict" in prerequisites
        or (r["install"] == "no" and (r["menu"] == "yes" or r["start"] == "yes"))
        or (r["menu"] == "no" and r["start"] == "yes")
        or (r["configured"] == "yes" and adverse)
        or r["configured"] == "conflict"
    )
    qualified = (
        r["configured"]
        if all(v == "yes" for v in prerequisites)
        and r["configured"] in ("yes", "no")
        and not conflict
        else "unknown"
    )
    return qualified, adverse, conflict
