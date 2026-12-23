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

from steamcompass.activation import ActivationRefused, Activations, Permit
from steamcompass.credentials import CredentialError, synthetic
from steamcompass.enrichment import (
    REVIEW_FIELDS,
    REVIEW_SCOPE,
    SCOPE,
    Enrichment,
    PublicObservation,
    authorization_stamp,
    write_public,
)
from steamcompass.enrichment_provider import EnrichmentAdapter, Reply, achievement_progress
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
        self.activation: tuple[Activations, Permit] | None = None
        integer(review_seconds, 604800, minimum=3600)
        integer(achievement_seconds, 604800, minimum=3600)
        self.cadences = {"reviews": review_seconds, "achievements": achievement_seconds}

    def bind_activation(self, coordinator: Activations, permit: Permit) -> None:
        if (
            not self.adapter.synthetic
            or coordinator.store.database is not self.store.database
            or permit.provider != "steam"
            or permit.operation not in ("steam.reviews", "steam.achievements")
            or self.activation is not None
        ):
            raise ActivationRefused()
        self.activation = (coordinator, permit)

    def _handles(self, row: sqlite3.Row) -> bool:
        revision = json.loads(row["authorization"])
        if self.activation is None:
            return len(revision) == 3
        _, permit = self.activation
        return bool(
            permit.operation == "steam." + row["kind"]
            and permit.principal == row["principal"]
            and permit.profile == row["profile_id"]
            and revision[3:] == [permit.revision]
        )

    def pump(self) -> int:
        """Recover expired leases, then examine one due stage for this permit."""
        if not self.activation:
            raise ActivationRefused()
        _, permit = self.activation
        recovered = self.recover()
        with self.store.database.transaction() as c:
            rows = c.execute(
                "SELECT * FROM enrichment_jobs WHERE profile_id=? AND principal=? AND kind=? "
                "AND state='pending' AND eligible<=? ORDER BY eligible,observed,id",
                (
                    permit.profile,
                    permit.principal,
                    permit.operation.removeprefix("steam."),
                    self.clock(),
                ),
            )
            job = next((row["id"] for row in rows if self._handles(row)), None)
        if job is not None:
            self.run(job)
            return recovered + 1
        return recovered

    def _guard(
        self, c: sqlite3.Connection, actor: Actor, pid: int, appid: int, kind: str
    ) -> tuple[int, ...]:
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
        revision = authorization_stamp(c, actor.user_id, pid, scope)
        if not self.activation:
            return revision
        coordinator, permit = self.activation
        if (permit.profile, permit.principal, permit.operation) != (pid, actor.user_id, scope):
            raise AccessDenied()
        coordinator.check(
            c, permit, "" if kind == "reviews" else "api-key", synthetic_transport=True
        )
        return (*revision, permit.revision)

    def submit(self, actor: Actor, pid: int, appid: int, kind: str) -> str:
        integer(appid, 2**32 - 1)
        with self.store.database.transaction(write=True) as c:
            revision = self._guard(c, actor, pid, appid, kind)
            old = c.execute(
                "SELECT * FROM enrichment_jobs WHERE profile_id=? AND appid=? AND kind=? "
                "AND state IN ('pending','running')",
                (pid, appid, kind),
            ).fetchone()
            if old:
                if old["principal"] == actor.user_id and old["authorization"] == json.dumps(
                    revision
                ):
                    return str(old["id"])
                if not self.activation:
                    raise AccessDenied()
                # A replacement permit must never adopt another generation's schema.
                c.execute(
                    "UPDATE enrichment_jobs SET state='cancelled',outcome='superseded',"
                    "lease=NULL,payload=NULL WHERE id=?",
                    (old["id"],),
                )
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
            expired = [
                row
                for row in c.execute(
                    "SELECT * FROM enrichment_jobs WHERE state='running' AND lease<=?",
                    (self.clock(),),
                )
                if self._handles(row)
            ]
            for row in expired:
                self._health(c, row, "interrupted")
            return c.executemany(
                "UPDATE enrichment_jobs SET state='interrupted',outcome='interrupted',"
                "lease=NULL,payload=NULL WHERE id=?",
                [(row["id"],) for row in expired],
            ).rowcount

    def _health(
        self, c: sqlite3.Connection, row: sqlite3.Row, state: str, success: float | None = None
    ) -> None:
        c.execute(
            "INSERT INTO enrichment_health VALUES(?,?,?,?,?,?) ON "
            "CONFLICT(profile_id,appid,kind) "
            "DO UPDATE SET outcome=excluded.outcome,last_attempt=excluded.last_attempt,"
            "last_success=coalesce(excluded.last_success,enrichment_health.last_success)",
            (row["profile_id"], row["appid"], row["kind"], state, self.clock(), success),
        )

    def _cached_reviews(self, c: sqlite3.Connection, appid: int) -> float | None:
        rows = c.execute(
            "SELECT field,observed,value FROM public_fields WHERE appid=? AND scope=? "
            "AND source='steam.reviews' AND conflicted=0 AND observed<=? AND observed>?",
            (appid, SCOPE, self.clock(), self.clock() - self.cadences["reviews"]),
        ).fetchall()
        if len(rows) != 4 or len({r["observed"] for r in rows}) != 1:
            return None
        game = c.execute(
            "SELECT * FROM game_enrichment WHERE appid=? AND scope=?", (appid, SCOPE)
        ).fetchone()
        fields = {r["field"]: r["value"] for r in rows}
        if (
            not game
            or game["review_scope"] != REVIEW_SCOPE
            or any(game[k] is None or fields.get(k) != json.dumps(game[k]) for k in REVIEW_FIELDS)
            or game["review_total"] != game["review_positive"] + game["review_negative"]
        ):
            return None
        return float(rows[0]["observed"])

    def run(self, job: str) -> None:
        fence = 0
        try:
            with self.store.database.transaction(write=True) as c:
                row = c.execute("SELECT * FROM enrichment_jobs WHERE id=?", (job,)).fetchone()
                if (
                    row is None
                    or row["state"] != "pending"
                    or row["eligible"] > self.clock()
                    or not self._handles(row)
                ):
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
                cached = self._cached_reviews(c, row["appid"]) if row["kind"] == "reviews" else None
                if cached is not None:
                    c.execute(
                        "UPDATE enrichment_jobs SET state='successful',outcome='cached' WHERE id=?",
                        (job,),
                    )
                    self._health(c, row, "cached", cached)
                    return
                budget = c.execute(
                    "SELECT next_attempt FROM provider_budget WHERE provider='steam'"
                ).fetchone()
                eligible = budget[0] if budget else 0
                if self.activation:
                    coordinator, permit = self.activation
                    eligible = coordinator.next_eligible(c, permit)
                if eligible > self.clock():
                    c.execute("UPDATE enrichment_jobs SET eligible=? WHERE id=?", (eligible, job))
                    return
                if row["attempts"] >= 3:
                    c.execute(
                        "UPDATE enrichment_jobs SET state='failed',outcome='budget_exhausted',"
                        "payload=NULL WHERE id=?",
                        (job,),
                    )
                    return
                stamp = None
                if self.activation:
                    coordinator, permit = self.activation
                    slot = "" if row["kind"] == "reviews" else "api-key"
                    coordinator.check(c, permit, slot, synthetic_transport=True, reserve=True)
                    if slot:
                        stamp = coordinator.vault.stamp(c, "steam", slot)
                Activations.defer(c, "steam", self.clock() + 1)
                c.execute(
                    "UPDATE enrichment_jobs SET state='running',attempts=attempts+1,lease=? "
                    "WHERE id=?",
                    (self.clock() + 30, job),
                )
                fence = row["attempts"] + 1
                row = self._check(c, job, fence)
                sid = ""
                if row["stage"] == "achievements":
                    sid = c.execute(
                        "SELECT steamid FROM steam_profiles WHERE id=?", (row["profile_id"],)
                    ).fetchone()[0]
            key = self.synthetic_key if row["kind"] == "achievements" else ""
            if self.activation and stamp is not None:
                key = (
                    self.activation[0]
                    .vault.dispatch_secret("steam", "api-key", mock=True, expected_stamp=stamp)
                    .value
                )
                synthetic(key)
            with self.store.database.transaction() as c:
                self._check(c, job, fence)
            reply = self.adapter.fetch(row["stage"], row["appid"], sid=sid, synthetic_key=key)
            # Upstream cooldown persists independently of a revoked principal.
            if reply.retry:
                with self.store.database.transaction(write=True) as c:
                    Activations.defer(c, "steam", self.clock() + reply.retry)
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
                if row["kind"] == "achievements":
                    state = self._commit_achievements(c, row, reply)
                elif state == "available":
                    write_public(
                        c,
                        PublicObservation(
                            row["appid"], reply.data, reply.observed, source="steam.reviews"
                        ),
                    )
                success = state in ("available", "no_achievements")
                retry = state in ("rate_limited", "transient", "timeout") and fence < 3
                c.execute(
                    "UPDATE enrichment_jobs SET state=?,outcome=?,eligible=?,lease=NULL,"
                    "payload=CASE WHEN ? THEN payload END WHERE id=?",
                    (
                        "pending" if retry else "successful" if success else "failed",
                        state,
                        self.clock() + max(reply.retry, 60 * 2 ** (fence - 1)),
                        retry,
                        job,
                    ),
                )
                self._health(c, row, state, reply.observed if success else None)
        except (AccessDenied, ActivationRefused, CredentialError, ValidationError):
            with self.store.database.transaction(write=True) as c:
                c.execute(
                    "UPDATE enrichment_jobs SET "
                    "state='cancelled',outcome='authorization_or_response_rejected',"
                    "lease=NULL,payload=NULL "
                    "WHERE id=? AND (state='pending' OR (attempts=? AND state='running'))",
                    (job, fence),
                )

    def _commit_achievements(self, c: sqlite3.Connection, row: sqlite3.Row, reply: Reply) -> str:
        state = reply.state
        if state in ("rate_limited", "transient", "timeout"):
            return state
        definitions = {}
        progress = {}
        if state == "available":
            definitions = json.loads(row["payload"])
            try:
                progress = achievement_progress(row["appid"], reply.data, definitions)
            except ValidationError:
                state = "invalid"
                definitions = {}
        Enrichment(self.store).achievements(
            Actor(row["principal"], self.store._authority),
            row["profile_id"],
            row["appid"],
            state if state != "available" else ("supported" if definitions else "none"),
            definitions,
            progress,
            reply.observed,
            tuple(json.loads(row["authorization"])[:3]),
            _connection=c,
        )
        return "no_achievements" if state == "available" and not definitions else state
