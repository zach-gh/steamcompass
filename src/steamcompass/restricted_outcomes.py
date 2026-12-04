"""Isolated inferred 2022 interpretation, normalized/indexed bounded derivative.

No network, ordinary importer or real-cache activation path. Authoritative wording and
structure support this deliberately local prerequisite interpretation, not producer proof.
"""

import json
import sqlite3
import time
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from steamcompass.community import ATTRIBUTION, Limits
from steamcompass.outcomes import classify
from steamcompass.proton_cache import (
    _ACTIVE_AREAS,
    DBCL,
    DEFAULT_LIMITS,
    ODBL,
    SOURCE,
    QualificationArea,
    Source,
    build_generation,
    validate_manifest,
)
from steamcompass.proton_normalize import Observation, binary
from steamcompass.records import ValidationError
from steamcompass.subjective import ANSWERS, POLICY, QUESTIONS, interpretation

TRANSFORM = "sc-proton-restricted-2022-v1"
SCHEMA = 4
START = int(datetime(2022, 3, 1, tzinfo=UTC).timestamp())
END = int(datetime(2026, 11, 1, tzinfo=UTC).timestamp())
# Immutable method baseline plus a content-bound local interpretation identifier.
# Final handoff supplies the exact reviewed implementing commit for reproduction.
METHOD = "https://github.com/zach-gh/steamcompass/blob/16c24b5b58f112c14c8fc60b8d2116f0a2f8bae0/docs/PROTONDB-RESTRICTED-INTERPRETATION.md"
FIELDS = (
    "appid",
    "stamp",
    "os",
    "gpu",
    "execution",
    "variant",
    "version",
    "generation",
    "supported",
    "conflict",
    "install",
    "menu",
    "start",
    "configured",
    "untinkered",
    "subjective",
    "adverse",
)


def normalize(record: dict[str, Any], context: Observation) -> dict[str, Any]:
    response = record["responses"]
    row = {k: getattr(context, k) for k in FIELDS[:8]}
    row.update(
        {
            q: binary(response.get(field))
            for q, field in zip(
                QUESTIONS, ("installs", "opens", "startsPlay", "verdict", "verdictOob"), strict=True
            )
        }
    )
    structural = (
        context.generation == "questionnaire_2022"
        and START <= context.stamp < END
        and response.get("type") is None
        and "flow" not in response
        and (context.variant == "older" or response.get("protonVersion") is None)
    )
    applicable = (
        structural
        and context.os == "linux"
        and context.gpu in ("amd", "intel", "nvidia")
        and context.variant != "notListed"
    )
    row.update(supported=int(applicable), conflict=int(context.conflict))
    subject, adverse, conflict = interpretation(row)
    row.update(
        subjective=subject if applicable else "unknown",
        adverse=int(adverse and applicable),
        conflict=int(conflict and START <= context.stamp < END),
    )
    return row


class Sink:
    def __init__(self, path: Path, source: Source, now: float, limits: Limits):
        self.path, self.source, self.now = path, source, now
        path.touch(mode=0o600, exist_ok=False)
        self.c = sqlite3.connect(path)
        start = time.monotonic()
        self.c.set_progress_handler(lambda: int(time.monotonic() - start > 900), 10000)
        self.c.execute("PRAGMA page_size=4096")
        self.c.execute(f"PRAGMA max_page_count={limits.storage * 3 // 4 // 4096}")
        self.c.execute("PRAGMA journal_mode=MEMORY")
        self.c.execute("PRAGMA cache_size=-8192")
        self.c.execute("PRAGMA temp_store=MEMORY")
        integers = {"appid", "stamp", "supported", "conflict", "adverse"}
        columns = ",".join(
            k + (" INTEGER" if k in integers else " TEXT") + " NOT NULL" for k in FIELDS
        )
        self.c.execute(
            f"CREATE TABLE observations({columns},n INTEGER NOT NULL,d INTEGER NOT NULL,"
            f"PRIMARY KEY({','.join(FIELDS)})) WITHOUT ROWID"
        )
        self.count = 0
        self.literal: Counter[tuple[str, str, str]] = Counter()

    def observe(
        self, record: dict[str, Any], observation: Observation | None, distinct: int
    ) -> None:
        response = record.get("responses")
        response = response if isinstance(response, dict) else {}
        for q, key in zip(
            QUESTIONS, ("installs", "opens", "startsPlay", "verdict", "verdictOob"), strict=True
        ):
            category = binary(response.get(key))
            category = (
                category
                if category != "unknown"
                else "missing"
                if key not in response
                else "unexpected"
            )
            self.literal[q, category, "occurrences"] += 1
            self.literal[q, category, "canonical"] += distinct
        if observation is None:
            return
        row = normalize(record, observation)
        params = tuple(row[k] for k in FIELDS) + (1, distinct)
        self.c.execute(
            "INSERT INTO observations VALUES("
            + ",".join("?" for _ in params)
            + ") ON CONFLICT("
            + ",".join(FIELDS)
            + ") DO UPDATE SET n=n+1,d=d+excluded.d",
            params,
        )
        self.count += 1
        if self.count % 1000 == 0:
            self.c.commit()

    def storage(self) -> int:
        return int(self.c.execute("PRAGMA page_count").fetchone()[0]) * 4096

    def finish(self, context: Path, manifest: dict[str, Any]) -> Path:
        self.c.commit()
        self.c.execute(
            "CREATE INDEX contextual ON observations(os,gpu,execution,variant,version,appid,stamp)"
        )
        self.c.execute("ATTACH DATABASE ? AS structural", (str(context),))
        self.c.execute(
            "CREATE TABLE app_summary AS SELECT appid,total,latest,works,problems,fails "
            "FROM structural.app_summary"
        )
        self.c.execute("CREATE UNIQUE INDEX summary_app ON app_summary(appid)")
        coverage = coverage_report(self.c, self.now)
        m = {
            "schema": SCHEMA,
            "transform": TRANSFORM,
            "policy": POLICY,
            "inferred_interpretation": True,
            "producer_confirmation": False,
            "source": asdict(self.source),
            "synthetic": self.source.synthetic,
            "imported": datetime.fromtimestamp(self.now, UTC).isoformat(),
            "interval": [START, END],
            "attribution": ATTRIBUTION,
            "source_url": SOURCE,
            "database_license": ODBL,
            "contents_license": DBCL,
            "method_url": METHOD,
            "structural": dict(manifest),
            "coverage": coverage,
            "literal_materialized": {
                q: {
                    a: {kind: self.literal[q, a, kind] for kind in ("occurrences", "canonical")}
                    for a in ("yes", "no", "missing", "unexpected")
                }
                for q in QUESTIONS
            },
        }
        self.c.execute("CREATE TABLE manifest(value TEXT NOT NULL)")
        self.c.execute("INSERT INTO manifest VALUES(?)", (json.dumps(m, sort_keys=True),))
        self.c.execute("PRAGMA user_version=4")
        self.c.commit()
        self.c.execute("DETACH DATABASE structural")
        validate(self.c, m, full=True)
        if self.storage() + context.stat().st_size > 192 * 1024**2:
            raise ValidationError("report storage exceeds budget")
        self.c.close()
        manifest.clear()
        manifest.update(m)
        return self.path


def build_restricted(
    path: Path,
    area: QualificationArea,
    source: Source,
    *,
    now: float,
    limits: Limits = DEFAULT_LIMITS,
    diagnostics: dict[str, Any] | None = None,
    checkpoint: Any = lambda n: None,
) -> dict[str, Any]:
    if not isinstance(area, QualificationArea) or area.path not in _ACTIVE_AREAS:
        raise ValidationError("active isolated qualification area required")
    with TemporaryDirectory(prefix="restricted-stage-", dir=area.path) as temp:
        sink = Sink(Path(temp) / "reports.sqlite3", source, now, limits)
        try:
            return build_generation(
                path,
                area,
                source,
                now=now,
                limits=limits,
                diagnostics=diagnostics,
                checkpoint=checkpoint,
                _extension=sink,
            )
        finally:
            sink.c.close()


def validate(c: sqlite3.Connection, m: dict[str, Any], *, full: bool = False) -> None:
    try:
        source = Source(**m["source"])
        source.validate()
        if (
            m["schema"] != SCHEMA
            or m["transform"] != TRANSFORM
            or m["policy"] != POLICY
            or m["synthetic"] is not source.synthetic
            or m["producer_confirmation"] is not False
            or m["inferred_interpretation"] is not True
            or m["interval"] != [START, END]
            or m["attribution"] != ATTRIBUTION
            or m["database_license"] != ODBL
            or m["contents_license"] != DBCL
            or m["method_url"] != METHOD
        ):
            raise ValueError
        validate_manifest(c, m["structural"])
        if m["structural"]["source"] != m["source"]:
            raise ValueError
        for q in QUESTIONS:
            if (
                sum(v["occurrences"] for v in m["literal_materialized"][q].values())
                != m["structural"]["counts"]["materialized"]
            ):
                raise ValueError
            if (
                sum(v["canonical"] for v in m["literal_materialized"][q].values())
                != m["structural"]["counts"]["distinct_content"]
            ):
                raise ValueError
        if full:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError
            if {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")} != {
                "observations",
                "app_summary",
                "manifest",
            }:
                raise ValueError
            if c.execute(
                "SELECT count(*) FROM observations WHERE n<1 OR d<0 OR d>n OR "
                "(subjective<>'unknown' AND (supported<>1 OR conflict<>0 OR install<>'yes' OR "
                "menu<>'yes' OR start<>'yes'))"
            ).fetchone()[0]:
                raise ValueError
            if (
                coverage_report(c, datetime.fromisoformat(m["imported"]).timestamp())
                != m["coverage"]
            ):
                raise ValueError
    except (KeyError, ValueError, TypeError, sqlite3.Error):
        raise ValidationError("invalid restricted outcome manifest") from None


def coverage_report(c: sqlite3.Connection, now: float) -> dict[str, Any]:
    # Fixed-dimensional aggregates, never full source/JSON materialization.
    measures = {}
    for label, predicate in {
        "all": "1",
        "supported": "supported=1",
        "recent_supported": "supported=1 AND stamp BETWEEN ? AND ?",
    }.items():
        args = (now - 365 * 86400, now) if "?" in predicate else ()
        row = c.execute(
            "SELECT coalesce(sum(n),0),coalesce(sum(d),0),count(DISTINCT "
            "appid),coalesce(sum(CASE WHEN subjective='yes' THEN n ELSE 0 "
            "END),0),coalesce(sum(CASE WHEN subjective='no' THEN n ELSE 0 "
            "END),0),coalesce(sum(CASE WHEN adverse=1 THEN n ELSE 0 "
            "END),0),coalesce(sum(CASE WHEN conflict=1 THEN n ELSE 0 END),0) FROM "
            "observations WHERE " + predicate,
            args,
        ).fetchone()
        measures[label] = dict(
            zip(
                (
                    "occurrences",
                    "canonical",
                    "appids",
                    "favorable_subjective",
                    "unfavorable_subjective",
                    "adverse_prerequisite",
                    "contradictory",
                ),
                row,
                strict=True,
            )
        )
    questions = {}
    for q in QUESTIONS:
        questions[q] = {
            a: {"occurrences": r[0], "canonical": r[1]}
            for a in ANSWERS
            if (
                r := c.execute(
                    f"SELECT coalesce(sum(n),0),coalesce(sum(d),0) FROM observations WHERE {q}=?",
                    (a,),
                ).fetchone()
            )
        }
        pred = (
            "subjective IN ('yes','no')"
            if q == "configured"
            else "0"
            if q == "untinkered"
            else f"supported=1 AND {q} IN ('yes','no')"
        )
        r = c.execute(
            "SELECT coalesce(sum(n),0),coalesce(sum(d),0) FROM observations WHERE " + pred
        ).fetchone()
        questions[q]["qualified"] = {"occurrences": r[0], "canonical": r[1]}
    contexts = [
        dict(
            zip(
                (
                    "gpu",
                    "variant",
                    "recent",
                    "occurrences",
                    "canonical",
                    "appids",
                    "qualified",
                    "favorable",
                    "unfavorable",
                    "adverse",
                    "conflicts",
                ),
                r,
                strict=True,
            )
        )
        for r in c.execute(
            "SELECT gpu,variant,stamp BETWEEN ? AND ?,sum(n),sum(d),count(DISTINCT "
            "appid),sum(CASE WHEN subjective IN ('yes','no') THEN n ELSE 0 END),sum(CASE "
            "WHEN subjective='yes' THEN n ELSE 0 END),sum(CASE WHEN subjective='no' THEN "
            "n ELSE 0 END),sum(adverse*n),sum(conflict*n) FROM observations GROUP BY "
            "gpu,variant,stamp BETWEEN ? AND ?",
            (now - 365 * 86400, now, now - 365 * 86400, now),
        )
    ]
    return {
        "populations": measures,
        "questions": questions,
        "contexts": contexts,
        "usefulness": usefulness(c, now),
        "blocked_configured_by_prerequisites": list(
            c.execute(
                "SELECT coalesce(sum(n),0),coalesce(sum(d),0) FROM observations "
                "WHERE supported=1 AND configured IN ('yes','no') AND subjective='unknown'"
            ).fetchone()
        ),
        "untinkered_suitability_qualified": 0,
        "context_only_or_subjective_unqualified": measures["all"]["occurrences"]
        - measures["all"]["favorable_subjective"]
        - measures["all"]["unfavorable_subjective"],
    }


def usefulness(c: sqlite3.Connection, now: float) -> list[dict[str, Any]]:
    """All contextual AppID populations, never favorable-example selection."""
    rows = c.execute(
        "WITH populations AS (SELECT os,gpu,execution,variant,version,appid,max(stamp) latest,"
        "sum(CASE WHEN recent AND subjective='yes' THEN n ELSE 0 END) yes,"
        "sum(CASE WHEN recent AND subjective='no' THEN n ELSE 0 END) no,"
        "sum(CASE WHEN recent THEN adverse*n ELSE 0 END) adverse,"
        "sum(CASE WHEN recent THEN conflict*n ELSE 0 END) conflicts,"
        "sum(CASE WHEN recent AND (subjective<>'unknown' OR adverse=1) THEN n ELSE 0 END) n,"
        "sum(CASE WHEN recent AND (subjective<>'unknown' OR adverse=1) THEN d ELSE 0 END) d,"
        "sum(supported*n) support FROM (SELECT *,stamp BETWEEN ? AND ? recent FROM observations) "
        "GROUP BY os,gpu,execution,variant,version,appid),classified AS (SELECT *,CASE "
        "WHEN support=0 THEN 'context-only' WHEN latest<? THEN 'obsolete' "
        "WHEN conflicts>0 THEN 'contradictory' WHEN n<3 OR d<3 THEN 'limited-or-unknown' "
        "WHEN yes>0 AND (no+adverse)>0 THEN 'mixed' "
        "WHEN (no+adverse)>0 THEN 'unfavorable-or-adverse' "
        "WHEN yes>0 THEN 'favorable' ELSE 'unknown' END state FROM populations) "
        "SELECT gpu,variant,state,count(*) FROM classified GROUP BY gpu,variant,state",
        (now - 365 * 86400, now, now - 365 * 86400),
    )
    return [
        dict(zip(("gpu", "variant", "state", "contextual_appids"), r, strict=True)) for r in rows
    ]


def projection(
    c: sqlite3.Connection, pid: int, host: dict[str, Any], now: float
) -> dict[int, dict[str, Any]]:
    """One indexed aggregate query over the authorized library, no per-candidate reads."""
    m = json.loads(c.execute("SELECT value FROM report_cache.manifest").fetchone()[0])
    spec = host["spec"]
    variant = "native" if spec["execution"] == "native" else spec["variant"]
    version_sql = " AND o.version=?" if spec.get("proton_version") else ""
    args: list[Any] = [
        now - 365 * 86400,
        now,
        pid,
        spec["os"],
        spec["gpu"],
        spec["execution"],
        variant,
    ]
    if version_sql:
        args.append(spec["proton_version"])
    recent = "recent=1"
    qualified = "recent=1 AND subjective IN ('yes','no')"
    adverse = "recent=1 AND adverse=1"
    expressions = [
        "appid",
        "sum(n) total",
        "sum(d) distinct_content",
        "max(stamp) latest_context",
        "max(CASE WHEN supported=1 THEN stamp ELSE 0 END) latest_supported",
    ]
    for key, pred in {
        "favorable": "recent=1 AND subjective='yes'",
        "unfavorable": "recent=1 AND subjective='no'",
        "adverse_prerequisites": adverse,
        "conflicts": "recent=1 AND conflict=1",
        "retained_count": f"({qualified}) OR ({adverse})",
        "relevant_occurrences": "recent=1 AND supported=1",
    }.items():
        expressions.append(f"sum(CASE WHEN {pred} THEN n ELSE 0 END) {key}")
    expressions += [
        f"sum(CASE WHEN ({qualified}) OR ({adverse}) THEN d ELSE 0 END) distinct_support",
        "sum(CASE WHEN recent=1 AND supported=1 THEN d ELSE 0 END) relevant_canonical",
    ]
    for key, pred in {
        "latest_qualified": qualified,
        "latest_adverse": adverse + " AND conflict=0",
        "latest_favorable": "recent=1 AND subjective='yes'",
        "latest_unfavorable": "recent=1 AND subjective='no'",
    }.items():
        expressions.append(f"max(CASE WHEN {pred} THEN stamp ELSE 0 END) {key}")
    for q in QUESTIONS:
        for a in ANSWERS:
            for suffix, column in (("n", "n"), ("d", "d")):
                expressions.append(
                    f"sum(CASE WHEN {recent} AND {q}='{a}' THEN {column} ELSE 0 END) "
                    f"{q}_{a}_{suffix}"
                )
        pred = (
            qualified
            if q == "configured"
            else "0"
            if q == "untinkered"
            else f"recent=1 AND supported=1 AND {q} IN ('yes','no')"
        )
        for suffix, column in (("n", "n"), ("d", "d")):
            expressions.append(
                f"sum(CASE WHEN {pred} THEN {column} ELSE 0 END) {q}_qualified_{suffix}"
            )
    sql = (
        "WITH selected AS (SELECT o.*,stamp BETWEEN ? AND ? recent FROM "
        "report_cache.observations o "
        "JOIN library l ON l.appid=o.appid AND l.profile_id=? WHERE o.os=? AND o.gpu=? "
        "AND o.execution=? AND o.variant=?"
        + version_sql
        + ") SELECT "
        + ",".join(expressions)
        + " FROM selected GROUP BY appid"
    )
    result: dict[int, dict[str, Any]] = {}
    for raw in c.execute(sql, args):
        row = dict(raw)
        if len(result) >= 20000:
            raise ValidationError("candidate population exceeds bounded projection limit")
        row.update(
            contract=TRANSFORM + ":" + POLICY,
            generation=TRANSFORM,
            latest=max(row["latest_qualified"], row["latest_adverse"]),
            context_only=not row["latest_supported"] and not row["conflicts"],
            obsolete=bool(row["latest_supported"] and row["latest_supported"] < now - 365 * 86400),
            provisional=True,
            published_at=m["imported"],
            retrieved_at=m["source"]["retrieved"],
            dataset_identity=m["source"]["sha256"],
            transform=TRANSFORM,
            policy=POLICY,
        )
        questions = {}
        for q in QUESTIONS:
            answers = {a: row.pop(f"{q}_{a}_n") for a in ANSWERS}
            canonical = {a: row.pop(f"{q}_{a}_d") for a in ANSWERS}
            count, distinct = row.pop(q + "_qualified_n"), row.pop(q + "_qualified_d")
            questions[q] = {
                "answers": answers,
                "canonical_answers": canonical,
                "qualified": count,
                "canonical_qualified": distinct,
                "state": classify(
                    {
                        "favorable": answers["yes"],
                        "unfavorable": answers["no"],
                        "retained_count": count,
                        "distinct_support": distinct,
                    }
                ).value,
            }
        questions["configured"]["state"] = classify(row).value
        row["questions"] = questions
        result[row["appid"]] = row
    return result


def evidence(c: sqlite3.Connection, appid: int) -> dict[str, Any] | None:
    row = c.execute("SELECT total,latest FROM app_summary WHERE appid=?", (appid,)).fetchone()
    if row is None:
        return None
    return {
        "state": "context-only without selected device",
        "total": row[0],
        "latest": row[1],
        "date": "source observation",
        "versions": [],
        "generation": TRANSFORM,
        "v3": True,
        "attribution": ATTRIBUTION,
        "method_url": METHOD,
    }
