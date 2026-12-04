"""Provisional authored v3 fixtures. No historical wire adapter or acquisition path.

Only explicitly constructed synthetic observations enter this bounded writer. Occurrences
and canonical contents are separate; canonical equality includes every typed field and
stamp. Neither is an independent contributor count. Raw historical responses are refused.
"""

import fcntl
import json
import os
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from steamcompass.community import ATTRIBUTION
from steamcompass.outcomes import LABELS, Outcome, classify
from steamcompass.records import ValidationError, integer
from steamcompass.subjective import POLICY, interpretation

CONTRACT = "sc-proton-outcomes-v3"
GENERATION = "synthetic-2022-variant-v1"
QUESTIONS = ("install", "menu", "start", "configured", "untinkered")


class Answer(StrEnum):
    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"
    CONFLICT = "conflict"
    INAPPLICABLE = "inapplicable"


@dataclass(frozen=True)
class SyntheticObservation:
    appid: int
    stamp: int
    os: str = "linux"
    gpu: str = "amd"
    execution: str = "proton"
    variant: str = "official"
    version: str = "unknown"
    relevance: Answer = Answer.YES
    generation: str = GENERATION
    install: Answer = Answer.UNKNOWN
    menu: Answer = Answer.UNKNOWN
    start: Answer = Answer.UNKNOWN
    configured: Answer = Answer.UNKNOWN
    untinkered: Answer = Answer.UNKNOWN

    def validate(self) -> None:
        integer(self.appid, 2**32 - 1)
        integer(self.stamp, 253402300799, minimum=0)
        if (
            self.generation != GENERATION
            or self.os not in ("linux", "other", "unknown")
            or self.gpu not in ("amd", "intel", "nvidia", "unknown")
            or self.execution not in ("native", "proton", "unknown")
            or self.variant
            not in ("official", "experimental", "ge", "older", "notListed", "native", "unknown")
            or (self.execution == "native") != (self.variant == "native")
            or not isinstance(self.version, str)
            or not 1 <= len(self.version) <= 32
            or any(
                ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_"
                for ch in self.version
            )
            or any(type(getattr(self, q)) is not Answer for q in (*QUESTIONS, "relevance"))
        ):
            raise ValidationError("invalid authored outcome fixture")


def manifest_allowed(m: dict[str, Any]) -> bool:
    return (
        m.get("schema") == CONTRACT
        and m.get("synthetic") is True
        and m.get("provisional") is True
        and m.get("generation") == GENERATION
        and m.get("identity") == "synthetic:outcomes-v3"
        and m.get("policy") == POLICY
    )


def build_synthetic(observations: Iterable[SyntheticObservation], cache: Path) -> None:
    """At most 10,000 authored occurrences; no archive, real source or parser parameter."""
    from steamcompass.proton_cache import _publish

    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (cache / "import.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValidationError("report import already running") from None
        with TemporaryDirectory(prefix="outcome-stage-", dir=cache) as temp:
            staging = Path(temp) / "reports.sqlite3"
            c = sqlite3.connect(staging)
            try:
                c.execute("PRAGMA user_version=3")
                c.execute("CREATE TABLE manifest(value TEXT NOT NULL)")
                c.execute(
                    "CREATE TABLE outcomes(content TEXT PRIMARY KEY,n INTEGER NOT NULL) "
                    "WITHOUT ROWID"
                )
                for index, item in enumerate(observations):
                    if index >= 10000 or type(item) is not SyntheticObservation:
                        raise ValidationError("bounded authored fixtures required")
                    item.validate()
                    content = json.dumps(asdict(item), sort_keys=True, separators=(",", ":"))
                    c.execute(
                        "INSERT INTO outcomes VALUES(?,1) ON CONFLICT(content) DO UPDATE SET n=n+1",
                        (content,),
                    )
                c.execute(
                    "CREATE TABLE app_summary(appid INTEGER PRIMARY KEY,total INTEGER,"
                    "latest INTEGER,"
                    "works INTEGER,problems INTEGER,fails INTEGER)"
                )
                # Generic library summaries deliberately expose only context; selected-device
                # v3 projections below are the sole suitability interpretation.
                c.execute(
                    "INSERT INTO app_summary SELECT json_extract(content,'$.appid'),sum(n),"
                    "max(json_extract(content,'$.stamp')),NULL,NULL,NULL FROM outcomes "
                    "GROUP BY json_extract(content,'$.appid')"
                )
                c.execute(
                    "INSERT INTO manifest VALUES(?)",
                    (
                        json.dumps(
                            {
                                "schema": CONTRACT,
                                "identity": "synthetic:outcomes-v3",
                                "synthetic": True,
                                "provisional": True,
                                "policy": POLICY,
                                "published_at": int(time.time()),
                                "generation": GENERATION,
                            }
                        ),
                    ),
                )
                c.commit()
                if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValidationError("outcome staging integrity failed")
            finally:
                c.close()
            os.chmod(staging, 0o600)
            _publish(staging, cache)


def summarize(rows: list[tuple[dict[str, Any], int]], now: float) -> dict[str, Any]:
    # Literal answers remain independent; policy qualification is a separate field.
    eligible = [(r, n) for r, n in rows if r["relevance"] == "yes" and r["stamp"] <= now]
    recent = [(r, n) for r, n in eligible if r["stamp"] >= now - 365 * 86400]
    selected = recent or eligible
    questions = {}
    for q in QUESTIONS:
        counts = {a.value: sum(n for r, n in selected if r[q] == a.value) for a in Answer}
        canonical = {a.value: sum(1 for r, n in selected if r[q] == a.value) for a in Answer}
        ev = {
            "retained_count": counts["yes"] + counts["no"] + counts["conflict"],
            "distinct_support": canonical["yes"] + canonical["no"] + canonical["conflict"],
            "favorable": counts["yes"],
            "unfavorable": counts["no"],
            "conflicts": counts["conflict"],
            "obsolete": bool(eligible and not recent),
            "context_only": not eligible,
        }
        # A conflict is adverse/uncertain, never affirmative; qualified denominators
        # include explicit yes/no only, with conflicts and inapplicability separate.
        questions[q] = {
            **ev,
            "answers": counts,
            "canonical_answers": canonical,
            "qualified": counts["yes"] + counts["no"],
            "canonical_qualified": canonical["yes"] + canonical["no"],
            "state": classify(ev).value,
        }
    interpreted = [(r, n, *interpretation(r)) for r, n in selected]
    qualified = [
        (r, n, answer) for r, n, answer, adverse, conflict in interpreted if answer in ("yes", "no")
    ]
    adverse_n = sum(n for r, n, answer, adverse, conflict in interpreted if adverse)
    adverse_d = sum(1 for r, n, answer, adverse, conflict in interpreted if adverse)
    conflicts = sum(n for r, n, answer, adverse, conflict in interpreted if conflict)
    primary = {
        **questions["configured"],
        "favorable": sum(n for r, n, answer in qualified if answer == "yes"),
        "unfavorable": sum(n for r, n, answer in qualified if answer == "no"),
        "adverse_prerequisites": adverse_n,
        "conflicts": conflicts,
        "retained_count": sum(n for r, n, answer in qualified) + adverse_n,
        "distinct_support": len(qualified) + adverse_d,
        "qualified": sum(n for r, n, answer in qualified),
        "canonical_qualified": len(qualified),
    }
    primary["state"] = classify(primary).value
    questions["configured"].update(
        qualified=primary["qualified"],
        canonical_qualified=primary["canonical_qualified"],
        state=primary["state"],
    )
    questions["untinkered"].update(qualified=0, canonical_qualified=0, state="insufficient")
    latest_qualified = max((r["stamp"] for r, n, answer in qualified), default=0)
    latest_adverse = max(
        (r["stamp"] for r, n, answer, adverse, conflict in interpreted if adverse and not conflict),
        default=0,
    )
    return {
        **primary,
        "questions": questions,
        "latest": max(latest_qualified, latest_adverse),
        "latest_context": max((r["stamp"] for r, n in rows), default=0),
        "latest_qualified": latest_qualified,
        "latest_adverse": latest_adverse,
        "latest_favorable": max(
            (r["stamp"] for r, n, answer in qualified if answer == "yes"), default=0
        ),
        "latest_unfavorable": max(
            (r["stamp"] for r, n, answer in qualified if answer == "no"), default=0
        ),
        "total": sum(n for r, n in rows),
        "distinct_content": len(rows),
        "relevant_occurrences": sum(n for r, n in recent),
        "relevant_canonical": len(recent),
        "context_occurrences": sum(n for r, n in rows if r["relevance"] != "yes"),
        "contract": CONTRACT + ":" + POLICY,
        "provisional": True,
        "generation": GENERATION,
    }


def projection(
    c: sqlite3.Connection, pid: int, host: dict[str, Any], now: float
) -> dict[int, dict[str, Any]]:
    m = json.loads(c.execute("SELECT value FROM report_cache.manifest").fetchone()[0])
    if not manifest_allowed(m):
        return {}
    spec = host["spec"]
    grouped: dict[int, list[tuple[dict[str, Any], int]]] = {}
    for raw in c.execute(
        "SELECT o.content,o.n FROM report_cache.outcomes o JOIN library l "
        "ON l.appid=json_extract(o.content,'$.appid') WHERE l.profile_id=? LIMIT 10001",
        (pid,),
    ):
        r = json.loads(raw[0])
        if (
            r["os"] == spec["os"]
            and r["gpu"] == spec["gpu"]
            and r["execution"] == spec["execution"]
            and r["variant"] == ("native" if spec["execution"] == "native" else spec["variant"])
            and (not spec.get("proton_version") or r["version"] == spec["proton_version"])
        ):
            grouped.setdefault(r["appid"], []).append((r, raw[1]))
    if sum(len(v) for v in grouped.values()) > 10000:
        return {}
    return {
        aid: {
            **summarize(rows, now),
            "published_at": m.get("published_at"),
            "retrieved_at": None,
            "dataset_identity": m["identity"],
            "transform": CONTRACT,
            "policy": POLICY,
        }
        for aid, rows in grouped.items()
    }


def evidence(c: sqlite3.Connection, appid: int, now: float) -> dict[str, Any] | None:
    rows = [
        (json.loads(r[0]), r[1])
        for r in c.execute(
            "SELECT content,n FROM outcomes WHERE json_extract(content,'$.appid')=? LIMIT 10001",
            (appid,),
        )
    ]
    if not rows or len(rows) > 10000:
        return None
    # Unselected heterogeneous device contexts cannot make a game-wide suitability claim.
    total = sum(n for r, n in rows)
    return {
        "state": LABELS[Outcome.CONTEXT_ONLY],
        "outcome": Outcome.CONTEXT_ONLY.value,
        "total": total,
        "distinct_content": len(rows),
        "v3": True,
        "generation": GENERATION,
        "contract": CONTRACT,
        "attribution": ATTRIBUTION,
        "date": "authored synthetic fixture",
        "versions": [],
        "provisional": True,
        "method_url": "https://github.com/zach-gh/steamcompass/blob/"
        "codex/phase-4-personalized-gaming-intelligence/docs/PHASE-4-SEMANTIC-CONTINUATION.md",
    }
