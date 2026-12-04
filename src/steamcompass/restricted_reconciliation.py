"""Independent stream authority and bounded readback equations, not tamper resistance.

Counters are populated before derivative insertion. source_context is a separate
source-derived AppID aggregate; no source-record identity/digest or text is retained.
"""

import sqlite3
from collections import Counter
from datetime import datetime
from typing import Any

from steamcompass.proton_normalize import Observation
from steamcompass.subjective import ANSWERS, QUESTIONS, qualified_answer

CONTRACT = "sc-source-reconciliation-v1"
GENERATIONS = ("questionnaire_2019", "questionnaire_2022")
REASONS = ("structural_rejection", "timestamp_unqualified", "generation_unqualified")
PARTITIONS = ("materialized", "unresolved", "recognized", "structural_conflicts", "usable_context")
METRICS = {
    "recognized": "1",
    "structural_conflicts": "structural_conflict=1",
    "usable_context": "structural_conflict=0",
    "supported_semantic_context": "supported=1",
    "recent_supported_context": "supported=1 AND recent",
    "qualified_favorable": "subjective='yes'",
    "qualified_unfavorable": "subjective='no'",
    "adverse_prerequisites": "adverse=1",
    "semantic_contradictions": "conflict=1 AND structural_conflict=0",
    "contradictory_evidence": "conflict=1",
    "context_only_or_unqualified": "subjective='unknown'",
    "recent_qualified_favorable": "subjective='yes' AND recent",
    "recent_qualified_unfavorable": "subjective='no' AND recent",
    "recent_adverse_prerequisites": "adverse=1 AND recent",
}


def pair(n: int = 0, d: int = 0) -> dict[str, int]:
    return {"occurrences": n, "canonical": d}


def question_predicate(q: str) -> str:
    return (
        "subjective IN ('yes','no')"
        if q == "configured"
        else "0"
        if q == "untinkered"
        else f"supported=1 AND {q} IN ('yes','no')"
    )


class StreamAuthority:
    def __init__(self) -> None:
        self.counts: Counter[tuple[str, ...]] = Counter()

    def add(self, key: tuple[str, ...], distinct: int) -> None:
        self.counts[(*key, "occurrences")] += 1
        self.counts[(*key, "canonical")] += distinct

    def read(self, *key: str) -> dict[str, int]:
        return pair(self.counts[(*key, "occurrences")], self.counts[(*key, "canonical")])

    def track(
        self,
        observation: Observation | None,
        reason: str,
        row: dict[str, Any] | None,
        distinct: int,
        now: float,
    ) -> None:
        self.add(("partitions", "materialized"), distinct)
        if observation is None:
            if reason not in REASONS:
                raise ValueError("unrecognized source accounting reason")
            self.add(("partitions", "unresolved"), distinct)
            self.add(("unresolved_reasons", reason), distinct)
            return
        if reason != "partial_fields" or observation.generation not in GENERATIONS or row is None:
            raise ValueError("unrecognized source generation authority")
        self.add(("partitions", "recognized"), distinct)
        part = "structural_conflicts" if observation.conflict else "usable_context"
        self.add(("partitions", part), distinct)
        recent = now - 365 * 86400 <= observation.stamp <= now
        flags = {
            "recognized": True,
            "structural_conflicts": observation.conflict,
            "usable_context": not observation.conflict,
            "supported_semantic_context": bool(row["supported"]),
            "recent_supported_context": bool(row["supported"] and recent),
            "qualified_favorable": row["subjective"] == "yes",
            "qualified_unfavorable": row["subjective"] == "no",
            "adverse_prerequisites": bool(row["adverse"]),
            "semantic_contradictions": bool(row["conflict"] and not observation.conflict),
            "contradictory_evidence": bool(row["conflict"]),
            "context_only_or_unqualified": row["subjective"] == "unknown",
            "recent_qualified_favorable": row["subjective"] == "yes" and recent,
            "recent_qualified_unfavorable": row["subjective"] == "no" and recent,
            "recent_adverse_prerequisites": bool(row["adverse"] and recent),
        }
        for metric, applies in flags.items():
            if applies:
                self.add(("generations", observation.generation, metric), distinct)
        for q in QUESTIONS:
            self.add(("questions", q, "literal", row[q]), distinct)
            self.add(
                ("generation_questions", observation.generation, q, "literal", row[q]), distinct
            )
            answer = qualified_answer(row, q)
            if answer is not None:
                self.add(("questions", q, "qualified", answer), distinct)
                self.add(
                    ("generation_questions", observation.generation, q, "qualified", answer),
                    distinct,
                )

    def snapshot(self) -> dict[str, Any]:
        return {
            "partitions": {p: self.read("partitions", p) for p in PARTITIONS},
            "unresolved_reasons": {r: self.read("unresolved_reasons", r) for r in REASONS},
            "generations": {
                g: {k: self.read("generations", g, k) for k in METRICS} for g in GENERATIONS
            },
            "generation_questions": {
                g: {
                    q: {
                        "literal": {
                            a: self.read("generation_questions", g, q, "literal", a)
                            for a in ANSWERS
                        },
                        "qualified": {
                            a: self.read("generation_questions", g, q, "qualified", a)
                            for a in ("yes", "no")
                        },
                    }
                    for q in QUESTIONS
                }
                for g in GENERATIONS
            },
            "questions": {
                q: {
                    "literal": {a: self.read("questions", q, "literal", a) for a in ANSWERS},
                    "qualified": {
                        a: self.read("questions", q, "qualified", a) for a in ("yes", "no")
                    },
                }
                for q in QUESTIONS
            },
        }


def generation_report(c: sqlite3.Connection, now: float) -> dict[str, Any]:
    expressions = ["generation"]
    names = []
    for name, predicate in METRICS.items():
        for kind, column in (("occurrences", "n"), ("canonical", "d")):
            expressions.append(f"coalesce(sum(CASE WHEN {predicate} THEN {column} ELSE 0 END),0)")
            names.append((name, kind))
    result = {g: {k: pair() for k in METRICS} for g in GENERATIONS}
    rows = c.execute(
        "WITH snapshot AS (SELECT *,stamp BETWEEN ? AND ? recent FROM observations) "
        "SELECT " + ",".join(expressions) + " FROM snapshot GROUP BY generation",
        (now - 365 * 86400, now),
    )
    for row in rows:
        if row[0] not in result:
            raise ValueError("unexpected derivative generation")
        for (name, kind), value in zip(names, tuple(row)[1:], strict=True):
            result[row[0]][name][kind] = value
    return result


def generation_questions(c: sqlite3.Connection) -> dict[str, Any]:
    expressions = ["generation"]
    keys = []
    result = {
        g: {
            q: {
                "literal": {a: pair() for a in ANSWERS},
                "qualified": {a: pair() for a in ("yes", "no")},
            }
            for q in QUESTIONS
        }
        for g in GENERATIONS
    }
    for q in QUESTIONS:
        for part, answers in (("literal", ANSWERS), ("qualified", ("yes", "no"))):
            column = "subjective" if part == "qualified" and q == "configured" else q
            predicate = question_predicate(q) if part == "qualified" else "1"
            for a in answers:
                for kind, count in (("occurrences", "n"), ("canonical", "d")):
                    expressions.append(
                        f"sum(CASE WHEN ({predicate}) AND {column}='{a}' THEN {count} ELSE 0 END)"
                    )
                    keys.append((q, part, a, kind))
    for row in c.execute(
        "SELECT " + ",".join(expressions) + " FROM observations GROUP BY generation"
    ):
        if row[0] not in result:
            raise ValueError("unexpected derivative generation")
        for (q, part, a, kind), value in zip(keys, tuple(row)[1:], strict=True):
            result[row[0]][q][part][a][kind] = value
    return result


def valid_pair(value: Any) -> bool:
    return (
        type(value) is dict
        and set(value) == {"occurrences", "canonical"}
        and all(type(v) is int for v in value.values())
        and 0 <= value["canonical"] <= value["occurrences"]
    )


def validate_authority(m: dict[str, Any]) -> None:
    a, s = m["source_accounting"], m["structural"]
    if m["validation_contract"] != CONTRACT or set(a) != {
        "partitions",
        "unresolved_reasons",
        "generations",
        "questions",
        "generation_questions",
    }:
        raise ValueError
    p = a["partitions"]
    if set(p) != set(PARTITIONS) or not all(valid_pair(v) for v in p.values()):
        raise ValueError
    expected = {
        "materialized": "materialized",
        "unresolved": "semantic_unqualified",
        "recognized": "partial_fields",
        "structural_conflicts": "conflicting",
        "usable_context": "usable_context",
    }
    if any(p[k]["occurrences"] != s["counts"].get(v, 0) for k, v in expected.items()):
        raise ValueError
    if (
        p["materialized"]["canonical"] != s["counts"]["distinct_content"]
        or p["usable_context"]["canonical"] != s["distinct_eligible_canonical"]
    ):
        raise ValueError
    for kind in ("occurrences", "canonical"):
        if (
            p["materialized"][kind] != p["recognized"][kind] + p["unresolved"][kind]
            or p["recognized"][kind] != p["structural_conflicts"][kind] + p["usable_context"][kind]
        ):
            raise ValueError
    reasons = a["unresolved_reasons"]
    if set(reasons) != set(REASONS) or not all(valid_pair(v) for v in reasons.values()):
        raise ValueError
    for kind in ("occurrences", "canonical"):
        if sum(v[kind] for v in reasons.values()) != p["unresolved"][kind]:
            raise ValueError
    if reasons["generation_unqualified"]["occurrences"] != s["counts"].get(
        "unsupported_contracts", 0
    ):
        raise ValueError
    if reasons["structural_rejection"]["occurrences"] + reasons["timestamp_unqualified"][
        "occurrences"
    ] != s["counts"].get("base_structure_rejected", 0):
        raise ValueError
    generations = a["generations"]
    if set(generations) != set(GENERATIONS):
        raise ValueError
    for g, metrics in generations.items():
        if set(metrics) != set(METRICS) or not all(valid_pair(v) for v in metrics.values()):
            raise ValueError
        for k, expected_map in (
            ("recognized", "supported_generations"),
            ("usable_context", "usable_generations"),
        ):
            if metrics[k]["occurrences"] != s[expected_map].get(g, 0):
                raise ValueError
        for kind in ("occurrences", "canonical"):
            if (
                metrics["recognized"][kind]
                != metrics["usable_context"][kind] + metrics["structural_conflicts"][kind]
                or metrics["recognized"][kind]
                != metrics["qualified_favorable"][kind]
                + metrics["qualified_unfavorable"][kind]
                + metrics["context_only_or_unqualified"][kind]
            ):
                raise ValueError
            if any(v[kind] > metrics["recognized"][kind] for v in metrics.values()):
                raise ValueError
    for partition in ("recognized", "structural_conflicts", "usable_context"):
        for kind in ("occurrences", "canonical"):
            if sum(v[partition][kind] for v in generations.values()) != p[partition][kind]:
                raise ValueError
    if set(a["questions"]) != set(QUESTIONS):
        raise ValueError
    for q, data in a["questions"].items():
        if (
            set(data) != {"literal", "qualified"}
            or set(data["literal"]) != set(ANSWERS)
            or set(data["qualified"]) != {"yes", "no"}
        ):
            raise ValueError
        if not all(valid_pair(v) for part in data.values() for v in part.values()):
            raise ValueError
        for kind in ("occurrences", "canonical"):
            if sum(v[kind] for v in data["literal"].values()) != p["recognized"][kind]:
                raise ValueError
            if sum(v[kind] for v in data["qualified"].values()) > p["recognized"][kind]:
                raise ValueError
        if q == "untinkered" and any(
            v for pair_ in data["qualified"].values() for v in pair_.values()
        ):
            raise ValueError
    gq = a["generation_questions"]
    if set(gq) != set(GENERATIONS):
        raise ValueError
    for g in GENERATIONS:
        if set(gq[g]) != set(QUESTIONS):
            raise ValueError
        for q in QUESTIONS:
            if set(gq[g][q]) != {"literal", "qualified"}:
                raise ValueError
            for part, answers in (("literal", ANSWERS), ("qualified", ("yes", "no"))):
                if set(gq[g][q][part]) != set(answers) or not all(
                    valid_pair(v) for v in gq[g][q][part].values()
                ):
                    raise ValueError
                for answer in answers:
                    for kind in ("occurrences", "canonical"):
                        if (
                            sum(gq[gen][q][part][answer][kind] for gen in GENERATIONS)
                            != a["questions"][q][part][answer][kind]
                        ):
                            raise ValueError
            for kind in ("occurrences", "canonical"):
                if (
                    sum(v[kind] for v in gq[g][q]["literal"].values())
                    != generations[g]["recognized"][kind]
                ):
                    raise ValueError
    if m["coverage"]["generations"] != generations or m["coverage"]["generation_questions"] != gq:
        raise ValueError


def same_rows(c: sqlite3.Connection, left: str, right: str) -> bool:
    return (
        c.execute(f"SELECT 1 FROM ({left} EXCEPT {right}) LIMIT 1").fetchone() is None
        and c.execute(f"SELECT 1 FROM ({right} EXCEPT {left}) LIMIT 1").fetchone() is None
    )


def validate_rows(c: sqlite3.Connection, m: dict[str, Any]) -> None:
    a = m["source_accounting"]
    now = datetime.fromisoformat(m["imported"]).timestamp()
    if (
        generation_report(c, now) != a["generations"]
        or generation_questions(c) != a["generation_questions"]
    ):
        raise ValueError
    total = c.execute("SELECT coalesce(sum(n),0),coalesce(sum(d),0) FROM observations").fetchone()
    if tuple(total) != tuple(
        a["partitions"]["recognized"][k] for k in ("occurrences", "canonical")
    ):
        raise ValueError
    reference = "SELECT appid,n,d,first,last FROM source_context"
    actual = (
        "SELECT appid,sum(n),sum(d),min(stamp),max(stamp) FROM observations "
        "WHERE structural_conflict=0 GROUP BY appid"
    )
    summary = "SELECT appid,total,distinct_content,earliest,latest FROM app_summary"
    if not same_rows(c, reference, actual) or not same_rows(c, reference, summary):
        raise ValueError
    if (
        c.execute("SELECT count(*) FROM source_context").fetchone()[0]
        != m["structural"]["appid_coverage"]
    ):
        raise ValueError
    usable = c.execute(
        "SELECT coalesce(sum(n),0),coalesce(sum(d),0) FROM source_context"
    ).fetchone()
    if tuple(usable) != tuple(
        a["partitions"]["usable_context"][k] for k in ("occurrences", "canonical")
    ):
        raise ValueError
    for q, expected in a["questions"].items():
        for answer, counts in expected["literal"].items():
            row = c.execute(
                f"SELECT coalesce(sum(n),0),coalesce(sum(d),0) FROM observations WHERE {q}=?",
                (answer,),
            ).fetchone()
            if tuple(row) != (counts["occurrences"], counts["canonical"]):
                raise ValueError
        for answer, counts in expected["qualified"].items():
            column = "subjective" if q == "configured" else q
            row = c.execute(
                "SELECT coalesce(sum(n),0),coalesce(sum(d),0) FROM observations "
                f"WHERE ({question_predicate(q)}) AND {column}=?",
                (answer,),
            ).fetchone()
            if tuple(row) != (counts["occurrences"], counts["canonical"]):
                raise ValueError
