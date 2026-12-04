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


def qualified_answer(row: dict[str, Any], q: str) -> str | None:
    if q == "untinkered":
        return None
    value = row["subjective"] if q == "configured" else row[q] if row["supported"] else None
    return value if value in ("yes", "no") else None


def question_result(
    answers: dict[str, int],
    canonical: dict[str, int],
    qualified: dict[str, int],
    distinct: dict[str, int],
    *,
    obsolete: bool = False,
    context_only: bool = False,
) -> dict[str, Any]:
    """Classify the qualified subset; literals and overall suitability stay separate."""
    from steamcompass.outcomes import classify

    count, support = sum(qualified.values()), sum(distinct.values())
    ev = {
        "favorable": qualified["yes"],
        "unfavorable": qualified["no"],
        "retained_count": count,
        "distinct_support": support,
        "obsolete": obsolete,
        "context_only": context_only,
    }
    return {
        **ev,
        "answers": answers,
        "canonical_answers": canonical,
        "qualified_answers": qualified,
        "canonical_qualified_answers": distinct,
        "qualified": count,
        "canonical_qualified": support,
        "unqualified": sum(answers.values()) - count,
        "canonical_unqualified": sum(canonical.values()) - support,
        "literal_conflicts": answers["conflict"],
        "state": classify(ev).value,
    }
