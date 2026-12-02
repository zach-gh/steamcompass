"""Explicit synthetic on-demand refresh, durable single flight and exact consent fences.

No startup scheduler, transport discovery, page-render fetch or live activation switch.
One bounded request per run, shared Steam cooldown with the library engine.
"""

import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from typing import cast

from steamcompass.enrichment import (
    REVIEW_SCOPE,
    SCOPE,
    Enrichment,
    PublicObservation,
    authorization_stamp,
    write_public,
)
from steamcompass.enrichment_provider import EnrichmentAdapter, achievement_progress
from steamcompass.records import ValidationError, integer
from steamcompass.repository import AccessDenied, Actor, Store


class EnrichmentJobs:
    def __init__(
        self,
        store: Store,
        adapter: EnrichmentAdapter | None = None,
        *,
        clock: Callable[[], float] = time.time,
        synthetic_key: str = "",
        review_seconds: int = 86400,
        achievement_seconds: int = 86400,
    ) -> None:
        self.store = store
        self.adapter = adapter or EnrichmentAdapter()
        self.clock = clock
        self.synthetic_key = synthetic_key
        integer(review_seconds, 604800, minimum=3600)
        integer(achievement_seconds, 604800, minimum=3600)
        self.cadences = {"reviews": review_seconds, "achievements": achievement_seconds}

    def _guard(
        self, c: sqlite3.Connection, actor: Actor, pid: int, appid: int, kind: str
    ) -> tuple[int, int, int]:
        self.store._authorize(c, actor, pid)
        if not self.adapter.synthetic or kind not in ("reviews", "achievements"):
            raise AccessDenied()
        scope = "steam." + kind
        consent = c.execute(
            "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?", (pid, scope)
        ).fetchone()
        if (
            not consent
            or consent[0] != "granted"
            or not c.execute(
                "SELECT 1 FROM library WHERE profile_id=? AND appid=?", (pid, appid)
            ).fetchone()
        ):
            raise AccessDenied()
        return authorization_stamp(c, actor.user_id, pid, scope)

    def submit(self, actor: Actor, pid: int, appid: int, kind: str) -> str:
        integer(appid, 2**32 - 1)
        with self.store.database.transaction(write=True) as c:
            revision = self._guard(c, actor, pid, appid, kind)
            old = c.execute(
                "SELECT id FROM enrichment_jobs WHERE profile_id=? AND appid=? AND kind=? "
                "AND state IN ('pending','running')",
                (pid, appid, kind),
            ).fetchone()
            if old:
                return str(old[0])
            if (
                c.execute(
                    "SELECT count(*) FROM enrichment_jobs WHERE state IN ('pending','running')"
                ).fetchone()[0]
                >= 256
            ):
                raise ValidationError("enrichment queue capacity reached")
            # Ordinary successful refreshes are cached for one day; failures one minute.
            health = c.execute(
                "SELECT * FROM enrichment_health WHERE profile_id=? AND appid=? AND kind=?",
                (pid, appid, kind),
            ).fetchone()
            eligible = self.clock()
            if health:
                eligible = max(eligible, health["last_attempt"] + 60)
                if health["last_success"] is not None:
                    eligible = max(eligible, health["last_success"] + self.cadences[kind])
            job = uuid.uuid4().hex
            c.execute(
                "INSERT INTO enrichment_jobs(id,principal,profile_id,appid,kind,authorization,"
                "state,observed,eligible,outcome,stage) "
                "VALUES(?,?,?,?,?,?,'pending',?,?,'pending',?)",
                (
                    job,
                    actor.user_id,
                    pid,
                    appid,
                    kind,
                    json.dumps(revision),
                    self.clock(),
                    eligible,
                    "schema" if kind == "achievements" else "reviews",
                ),
            )
            return job

    def _check(self, c: sqlite3.Connection, job: str, fence: int) -> sqlite3.Row:
        row = c.execute("SELECT * FROM enrichment_jobs WHERE id=?", (job,)).fetchone()
        if (
            row is None
            or row["state"] != "running"
            or row["attempts"] != fence
            or row["lease"] <= self.clock()
        ):
            raise AccessDenied()
        actor = Actor(row["principal"], self.store._authority)
        revision = self._guard(c, actor, row["profile_id"], row["appid"], row["kind"])
        if json.dumps(revision) != row["authorization"]:
            raise AccessDenied()
        return cast(sqlite3.Row, row)

    def recover(self) -> int:
        with self.store.database.transaction(write=True) as c:
            return c.execute(
                "UPDATE enrichment_jobs SET state='interrupted',outcome='interrupted',lease=NULL "
                "WHERE state='running' AND lease<=?",
                (self.clock(),),
            ).rowcount

    def run(self, job: str) -> None:
        fence = 0
        try:
            with self.store.database.transaction(write=True) as c:
                row = c.execute("SELECT * FROM enrichment_jobs WHERE id=?", (job,)).fetchone()
                if row is None or row["state"] != "pending" or row["eligible"] > self.clock():
                    return
                current = self._guard(
                    c,
                    Actor(row["principal"], self.store._authority),
                    row["profile_id"],
                    row["appid"],
                    row["kind"],
                )
                if json.dumps(current) != row["authorization"]:
                    raise AccessDenied()
                cached = (
                    c.execute(
                        "SELECT observed FROM public_fields WHERE appid=? AND "
                        "field='review_total' AND scope=? AND source='steam.reviews' "
                        "AND observed<=? AND observed>? AND conflicted=0 AND EXISTS(SELECT 1 "
                        "FROM public_fields f "
                        "WHERE f.appid=public_fields.appid AND f.scope=public_fields.scope "
                        "AND f.field='review_scope' AND f.value=? AND f.conflicted=0)",
                        (
                            row["appid"],
                            SCOPE,
                            self.clock(),
                            self.clock() - self.cadences["reviews"],
                            json.dumps(REVIEW_SCOPE),
                        ),
                    ).fetchone()
                    if row["kind"] == "reviews"
                    else None
                )
                if cached:
                    c.execute(
                        "UPDATE enrichment_jobs SET state='successful',outcome='cached' WHERE id=?",
                        (job,),
                    )
                    c.execute(
                        "INSERT INTO enrichment_health VALUES(?,?,?,'cached',?,?) "
                        "ON CONFLICT(profile_id,appid,kind) DO UPDATE SET outcome='cached',"
                        "last_attempt=excluded.last_attempt,last_success=excluded.last_success",
                        (row["profile_id"], row["appid"], row["kind"], self.clock(), cached[0]),
                    )
                    return
                budget = c.execute(
                    "SELECT next_attempt FROM provider_budget WHERE provider='steam'"
                ).fetchone()
                if budget and budget[0] > self.clock():
                    c.execute("UPDATE enrichment_jobs SET eligible=? WHERE id=?", (budget[0], job))
                    return
                if row["attempts"] >= 3:
                    c.execute(
                        "UPDATE enrichment_jobs SET state='failed',outcome='budget_exhausted' "
                        "WHERE id=?",
                        (job,),
                    )
                    return
                c.execute(
                    "INSERT INTO provider_budget VALUES('steam',?) ON CONFLICT(provider) "
                    "DO UPDATE SET next_attempt=excluded.next_attempt",
                    (self.clock() + 1,),
                )
                c.execute(
                    "UPDATE enrichment_jobs SET state='running',attempts=attempts+1,lease=? "
                    "WHERE id=?",
                    (self.clock() + 30, job),
                )
                fence = row["attempts"] + 1
                row = self._check(c, job, fence)
                sid = c.execute(
                    "SELECT steamid FROM steam_profiles WHERE id=?", (row["profile_id"],)
                ).fetchone()[0]
            with self.store.database.transaction() as c:
                self._check(c, job, fence)
            reply = self.adapter.fetch(
                row["stage"], row["appid"], sid=sid, synthetic_key=self.synthetic_key
            )
            # Upstream cooldown persists independently of a revoked principal.
            if reply.retry:
                with self.store.database.transaction(write=True) as c:
                    c.execute(
                        "UPDATE provider_budget SET next_attempt=max(next_attempt,?) WHERE "
                        "provider='steam'",
                        (self.clock() + reply.retry,),
                    )
            with self.store.database.transaction(write=True) as c:
                row = self._check(c, job, fence)
                state = reply.state
                if state == "available" and row["stage"] == "schema":
                    c.execute(
                        "UPDATE enrichment_jobs SET state='pending',stage='achievements',payload=?,"
                        "eligible=?,lease=NULL WHERE id=?",
                        (json.dumps(reply.data), self.clock() + 1, job),
                    )
                    return
                if state == "available":
                    if row["kind"] == "reviews":
                        write_public(
                            c,
                            PublicObservation(
                                row["appid"], reply.data, reply.observed, source="steam.reviews"
                            ),
                        )
                    else:
                        definitions = json.loads(row["payload"])
                        progress = achievement_progress(row["appid"], reply.data, definitions)
                        Enrichment(self.store).achievements(
                            Actor(row["principal"], self.store._authority),
                            row["profile_id"],
                            row["appid"],
                            "supported" if definitions else "none",
                            definitions,
                            progress,
                            reply.observed,
                            tuple(json.loads(row["authorization"])),
                            _connection=c,
                        )
                retry = state in ("rate_limited", "transient", "timeout") and fence < 3
                c.execute(
                    "UPDATE enrichment_jobs SET state=?,outcome=?,eligible=?,lease=NULL WHERE id=?",
                    (
                        "pending" if retry else "successful" if state == "available" else "failed",
                        state,
                        self.clock() + max(reply.retry, 60 * 2 ** (fence - 1)),
                        job,
                    ),
                )
                c.execute(
                    "INSERT INTO enrichment_health VALUES(?,?,?,?,?,?) ON "
                    "CONFLICT(profile_id,appid,kind) "
                    "DO UPDATE SET outcome=excluded.outcome,last_attempt=excluded.last_attempt,"
                    "last_success=coalesce(excluded.last_success,enrichment_health.last_success)",
                    (
                        row["profile_id"],
                        row["appid"],
                        row["kind"],
                        state,
                        self.clock(),
                        reply.observed if state == "available" else None,
                    ),
                )
        except (AccessDenied, ValidationError):
            with self.store.database.transaction(write=True) as c:
                c.execute(
                    "UPDATE enrichment_jobs SET "
                    "state='cancelled',outcome='authorization_or_response_rejected',lease=NULL "
                    "WHERE id=? AND (state='pending' OR (attempts=? AND state='running'))",
                    (job, fence),
                )
