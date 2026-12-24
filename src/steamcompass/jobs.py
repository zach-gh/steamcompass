"""SQLite single-flight jobs with explicit principals, fenced leases and durable retries."""

import json
import random
import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from steamcompass.config import Settings
from steamcompass.engine_models import SUCCESS, Outcome, Result, Scope
from steamcompass.records import Consent, ValidationError
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.snapshots import Snapshots
from steamcompass.steam import SteamAdapter, SyntheticCredentials

DEFAULT_SCOPE = Scope()
DEFAULT_SETTINGS = Settings()
LEASE_SECONDS = 60.0
ATTEMPT_BUDGET = 30.0
MIN_REQUEST_INTERVAL = 1.0  # conservative local policy, not verified provider quota


class GuardDenied(Exception):
    def __init__(self, outcome: Outcome = Outcome.CANCELLED) -> None:
        self.outcome = outcome
        super().__init__(outcome.value)


@dataclass(frozen=True)
class Gate:
    configured: bool = False
    synthetic_enabled: bool = False
    credentials: SyntheticCredentials | None = field(default=None, repr=False)
    owner_enabled: bool = False


def scope_from_key(key: str) -> Scope:
    if key in ("owned:free=0:appinfo=1", "owned:free=1:appinfo=1"):
        return Scope(include_free="free=1" in key)
    if key.startswith("recent:count="):
        try:
            count = int(key.split("=", 1)[1])
            scope = Scope("recent", recent_count=count)
            if scope.key == key:
                return scope
        except (ValueError, ValidationError):
            pass
    raise ValidationError("unsupported persisted job scope")


class Jobs:
    def __init__(
        self,
        store: Store,
        adapter: SteamAdapter | None = None,
        gate: Gate = Gate(),
        *,
        settings: Settings = DEFAULT_SETTINGS,
        clock: Callable[[], float] = time.time,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self.settings = settings
        self.store = store
        self.adapter = adapter or SteamAdapter(clock=clock)
        self.gate = gate
        self.clock = clock
        self.jitter = jitter

    def _actor(self, row: sqlite3.Row) -> Actor:
        # Principal originated from authorized submission, never a worker-supplied role.
        return Actor(int(row["principal"]), self.store._authority)

    def _check_key(self, c: sqlite3.Connection) -> None:
        assert self.gate.credentials is not None
        key = self.gate.credentials.key()
        if not isinstance(key, str) or not key:
            raise GuardDenied(Outcome.UNCONFIGURED)

    def _prerequisites(
        self, c: sqlite3.Connection, actor: Actor, profile: int, scope: Scope
    ) -> None:
        self.store._authorize(c, actor, profile)
        if scope.kind not in ("owned", "recent"):
            raise GuardDenied(Outcome.UNSUPPORTED)
        if not (
            (self.adapter.synthetic and self.gate.synthetic_enabled)
            or (self.adapter.owner and self.gate.owner_enabled)
        ):
            raise GuardDenied(Outcome.DISABLED)
        if not self.gate.configured or self.gate.credentials is None:
            raise GuardDenied(Outcome.UNCONFIGURED)
        row = c.execute(
            "SELECT scope,status,changed_at,notice_version,confirmation FROM profile_consent "
            "WHERE profile_id=? AND scope=?",
            (profile, scope.consent),
        ).fetchone()
        try:
            if row is None or Consent(**dict(row)).status != "granted":
                raise GuardDenied()
            self._check_key(c)
        except GuardDenied:
            raise
        except Exception:
            raise GuardDenied(Outcome.UNCONFIGURED) from None

    def _authorization(
        self, c: sqlite3.Connection, actor: Actor, profile: int, scope: Scope
    ) -> str:
        revisions = []
        for kind, principal, target, key in (
            ("identity", actor.user_id, 0, ""),
            ("assignment", actor.user_id, profile, ""),
            ("consent", 0, profile, scope.consent),
        ):
            row = c.execute(
                "SELECT revision FROM authorization_revisions WHERE kind=? AND "
                "principal=? AND profile_id=? AND scope=?",
                (kind, principal, target, key),
            ).fetchone()
            revisions.append(row[0] if row else 0)
        return json.dumps(revisions)

    def _check_authorization(self, c: sqlite3.Connection, row: sqlite3.Row) -> None:
        if row["authorization"] != self._authorization(
            c, self._actor(row), row["profile_id"], scope_from_key(row["scope"])
        ):
            raise GuardDenied()

    def _submit(self, c: sqlite3.Connection, actor: Actor, profile: int, scope: Scope) -> str:
        self._prerequisites(c, actor, profile, scope)
        row = c.execute(
            "SELECT * FROM sync_jobs WHERE provider='steam' AND profile_id=? AND scope=? "
            "AND state IN ('pending','running')",
            (profile, scope.key),
        ).fetchone()
        if row:
            try:
                self._check_authorization(c, row)
                return str(row["id"])
            except GuardDenied:
                c.execute(
                    "UPDATE sync_jobs SET "
                    "state='cancelled',outcome='cancelled',completed=?,lease=NULL WHERE id=?",
                    (self.clock(), row["id"]),
                )
        job = uuid.uuid4().hex
        now = self.clock()
        c.execute(
            "INSERT INTO "
            "sync_jobs(id,principal,profile_id,provider,scope,state,"
            "created,eligible,authorization) "
            "VALUES (?,?,?,'steam',?,'pending',?,?,?)",
            (
                job,
                actor.user_id,
                profile,
                scope.key,
                now,
                now,
                self._authorization(c, actor, profile, scope),
            ),
        )
        return job

    def submit(self, actor: Actor, profile: int, scope: Scope = DEFAULT_SCOPE) -> str:
        with self.store.database.transaction(write=True) as c:
            return self._submit(c, actor, profile, scope)

    def inspect(self, actor: Actor, profile: int) -> list[dict[str, Any]]:
        with self.store.database.transaction() as c:
            self.store._authorize(c, actor, profile)
            return [
                dict(row)
                for row in c.execute(
                    "SELECT "
                    "id,scope,state,created,started,completed,"
                    "eligible,attempts,outcome FROM sync_jobs "
                    "WHERE profile_id=? ORDER BY created,id LIMIT 100",
                    (profile,),
                )
            ]

    def claim(self, job: str) -> int | None:
        with self.store.database.transaction(write=True) as c:
            row = c.execute("SELECT * FROM sync_jobs WHERE id=?", (job,)).fetchone()
            if row is None or row["state"] != "pending" or row["eligible"] > self.clock():
                return None
            try:
                self._check_authorization(c, row)
                self._prerequisites(
                    c, self._actor(row), row["profile_id"], scope_from_key(row["scope"])
                )
            except (AccessDenied, GuardDenied, ValidationError):
                c.execute(
                    "UPDATE sync_jobs SET "
                    "state='cancelled',outcome='cancelled',completed=? WHERE id=?",
                    (self.clock(), job),
                )
                return None
            fence = int(row["fence"]) + 1
            c.execute(
                "UPDATE sync_jobs SET "
                "state='running',fence=?,lease=?,started=COALESCE(started,?) WHERE id=?",
                (fence, self.clock() + LEASE_SECONDS, self.clock(), job),
            )
            return fence

    def _check(self, c: sqlite3.Connection, job: str, fence: int) -> sqlite3.Row:
        row = c.execute("SELECT * FROM sync_jobs WHERE id=?", (job,)).fetchone()
        if (
            row is None
            or row["state"] != "running"
            or row["fence"] != fence
            or row["lease"] <= self.clock()
        ):
            raise GuardDenied(Outcome.INTERRUPTED)
        self._check_authorization(c, row)
        self._prerequisites(c, self._actor(row), row["profile_id"], scope_from_key(row["scope"]))
        return cast(sqlite3.Row, row)

    def _guard(self, c: sqlite3.Connection, job: str, fence: int) -> None:
        self._check(c, job, fence)

    def recover(self) -> int:
        """Explicit host-worker maintenance: expire only elapsed leases, never active work."""
        with self.store.database.transaction(write=True) as c:
            expired = c.execute(
                "SELECT profile_id,scope FROM sync_jobs WHERE state='running' AND lease<=?",
                (self.clock(),),
            ).fetchall()
            cursor = c.execute(
                "UPDATE sync_jobs SET state='interrupted',outcome='interrupted',fence=fence+1,"
                "completed=?,lease=NULL WHERE state='running' AND lease<=?",
                (self.clock(), self.clock()),
            )
            for row in expired:
                c.execute(
                    "UPDATE sync_health SET outcome='interrupted' WHERE profile_id=? AND scope=?",
                    (row["profile_id"], row["scope"]),
                )
            return cursor.rowcount

    def _finish(self, c: sqlite3.Connection, job: str, fence: int, outcome: Outcome) -> None:
        row = self._check(c, job, fence)
        state = (
            "cancelled"
            if outcome == Outcome.CANCELLED
            else "interrupted"
            if outcome == Outcome.INTERRUPTED
            else "successful"
            if outcome in (Outcome.COMPLETE, Outcome.EMPTY)
            else "partial"
            if outcome == Outcome.PARTIAL
            else "failed"
        )
        now = self.clock()
        c.execute(
            "UPDATE sync_jobs SET state=?,outcome=?,completed=?,lease=NULL WHERE id=?",
            (state, outcome.value, now, job),
        )
        authoritative = c.execute(
            "SELECT observed FROM scope_heads WHERE profile_id=? AND scope=? AND conflicted=0",
            (row["profile_id"], row["scope"]),
        ).fetchone()
        c.execute(
            "INSERT INTO "
            "sync_health(profile_id,scope,last_attempt,last_success,outcome,last_complete) "
            "VALUES (?,?,?,?,?,?) ON "
            "CONFLICT(profile_id,scope) DO UPDATE SET "
            "last_attempt=COALESCE(sync_health.last_attempt,excluded.last_attempt),"
            "last_success=COALESCE(excluded.last_success,sync_health.last_success),"
            "last_complete=CASE WHEN excluded.last_complete IS NULL "
            "THEN sync_health.last_complete WHEN sync_health.last_complete IS NULL "
            "THEN excluded.last_complete ELSE max(excluded.last_complete,"
            "sync_health.last_complete) END,outcome=excluded.outcome",
            (
                row["profile_id"],
                row["scope"],
                now,
                now if outcome in (Outcome.COMPLETE, Outcome.EMPTY) else None,
                outcome.value,
                authoritative[0]
                if authoritative is not None and outcome in (Outcome.COMPLETE, Outcome.EMPTY)
                else None,
            ),
        )

    def _cancel(self, job: str, fence: int, outcome: Outcome) -> None:
        with self.store.database.transaction(write=True) as c:
            row = c.execute(
                "UPDATE sync_jobs SET state='cancelled',outcome=?,completed=?,lease=NULL "
                "WHERE id=? AND state='running' AND fence=? AND lease>? RETURNING profile_id,scope",
                (outcome.value, self.clock(), job, fence, self.clock()),
            ).fetchone()
            if row is not None:
                c.execute(
                    "UPDATE sync_health SET outcome=? WHERE profile_id=? AND scope=?",
                    (outcome.value, row["profile_id"], row["scope"]),
                )

    def _retry(self, c: sqlite3.Connection, row: sqlite3.Row) -> bool:
        return True

    def run(self, job: str) -> None:
        fence = self.claim(job)
        if fence is None:
            return
        start = self.clock()
        try:
            with self.store.database.transaction(write=True) as c:
                row = self._check(c, job, fence)
                scope = scope_from_key(row["scope"])
                budget = c.execute(
                    "SELECT next_attempt FROM provider_budget WHERE provider='steam'"
                ).fetchone()
                if budget is not None and budget[0] > self.clock():
                    c.execute(
                        "UPDATE sync_jobs SET state='pending',eligible=?,lease=NULL WHERE id=?",
                        (budget[0], job),
                    )
                    return
                if row["attempts"] >= 3 or row["execution_seconds"] >= ATTEMPT_BUDGET:
                    self._finish(c, job, fence, Outcome.TRANSIENT)
                    return
                c.execute(
                    "INSERT INTO provider_budget VALUES ('steam',?) ON CONFLICT DO "
                    "UPDATE SET next_attempt=excluded.next_attempt",
                    (self.clock() + MIN_REQUEST_INTERVAL,),
                )
                c.execute("UPDATE sync_jobs SET attempts=attempts+1 WHERE id=?", (job,))
                c.execute(
                    "INSERT INTO "
                    "sync_health(profile_id,scope,last_attempt,last_success,outcome) "
                    "VALUES (?,?,?,NULL,'running') ON "
                    "CONFLICT(profile_id,scope) "
                    "DO UPDATE SET last_attempt=excluded.last_attempt,outcome='running'",
                    (row["profile_id"], row["scope"], self.clock()),
                )
                steam_id = c.execute(
                    "SELECT steamid FROM steam_profiles WHERE id=?", (row["profile_id"],)
                ).fetchone()[0]
                actor = self._actor(row)
            # Repeat immediately before dispatch; no write transaction spans external work.
            with self.store.database.transaction() as c:
                self._check(c, job, fence)
            assert self.gate.credentials is not None
            result = self.adapter.fetch(
                scope,
                steam_id,
                self.gate.credentials,
                budget_seconds=min(10.0, ATTEMPT_BUDGET - row["execution_seconds"]),
            )
            # A validated provider cooldown survives terminal budgets and withdrawn authority.
            # This provider-only fact contains no profile data and cannot authorize a commit.
            if self.gate.owner_enabled and result.outcome in (Outcome.DENIED, Outcome.RATE_LIMITED):
                with self.store.database.transaction(write=True) as c:
                    c.execute(
                        "UPDATE provider_budget SET next_attempt=max(next_attempt,?) "
                        "WHERE provider='steam'",
                        (self.clock() + 3600,),
                    )
            if result.retry_after is not None and result.outcome in (
                Outcome.RATE_LIMITED,
                Outcome.TRANSIENT,
            ):
                with self.store.database.transaction(write=True) as c:
                    c.execute(
                        "INSERT INTO provider_budget VALUES ('steam',?) ON "
                        "CONFLICT(provider) DO UPDATE SET "
                        "next_attempt=max(provider_budget.next_attempt,excluded.next_attempt)",
                        (self.clock() + result.retry_after,),
                    )
            with self.store.database.transaction(write=True) as c:
                self._check(c, job, fence)
                c.execute(
                    "UPDATE sync_jobs SET execution_seconds=execution_seconds+? WHERE id=?",
                    (max(0.0, self.clock() - start), job),
                )
            if self.clock() - start + row["execution_seconds"] >= ATTEMPT_BUDGET:
                result = Result(Outcome.TIMEOUT, scope, self.clock())
            if result.outcome in SUCCESS:
                Snapshots(self.store).apply(
                    actor,
                    row["profile_id"],
                    result,
                    guard=lambda c: self._guard(c, job, fence),
                    complete=lambda c, outcome: self._finish(c, job, fence, outcome),
                )
                return
            with self.store.database.transaction(write=True) as c:
                current = self._check(c, job, fence)
                if (
                    result.outcome in (Outcome.TRANSIENT, Outcome.TIMEOUT, Outcome.RATE_LIMITED)
                    and self._retry(c, current)
                    and current["attempts"] < 3
                    and current["execution_seconds"] < ATTEMPT_BUDGET
                ):
                    backoff = min(60.0, 2.0 ** current["attempts"]) * (
                        0.75 + 0.5 * max(0.0, min(1.0, self.jitter()))
                    )
                    delay = max(backoff, result.retry_after or 0, MIN_REQUEST_INTERVAL)
                    # Retry is persisted, never sleeping in a worker or holding a DB lock.
                    c.execute(
                        "UPDATE sync_jobs SET "
                        "state='pending',eligible=?,lease=NULL,outcome=? WHERE id=?",
                        (self.clock() + delay, result.outcome.value, job),
                    )
                    c.execute(
                        "UPDATE provider_budget SET "
                        "next_attempt=max(next_attempt,?) "
                        "WHERE provider='steam'",
                        (self.clock() + delay,),
                    )
                    c.execute(
                        "UPDATE sync_health SET outcome=? WHERE profile_id=? AND scope=?",
                        (result.outcome.value, row["profile_id"], row["scope"]),
                    )
                else:
                    self._finish(c, job, fence, result.outcome)
            # One dispatch per run; Retry-After is persisted without blocking a worker.
            assert self.clock() - start >= 0
        except (AccessDenied, GuardDenied, ValidationError) as exc:
            self._cancel(
                job, fence, exc.outcome if isinstance(exc, GuardDenied) else Outcome.CANCELLED
            )

    def schedule(
        self, actor: Actor, profile: int, scope: Scope, cadence: float | None = None
    ) -> None:
        if cadence is None:
            cadence = (
                self.settings.owned_hours if scope.kind == "owned" else self.settings.recent_hours
            ) * 3600
        if type(cadence) not in (float, int) or not 3600 <= cadence <= 604800:
            raise ValidationError("invalid refresh cadence")
        with self.store.database.transaction(write=True) as c:
            self._prerequisites(c, actor, profile, scope)
            c.execute(
                "INSERT INTO sync_schedules VALUES (?,?,?,?,?,?) ON "
                "CONFLICT(principal,profile_id,scope) "
                "DO UPDATE SET due=CASE WHEN cadence!=excluded.cadence THEN excluded.due "
                "ELSE due END,cadence=excluded.cadence,authorization=excluded.authorization",
                (
                    actor.user_id,
                    profile,
                    scope.key,
                    cadence,
                    self.clock() + cadence,
                    self._authorization(c, actor, profile, scope),
                ),
            )

    def _due(self, c: sqlite3.Connection) -> list[sqlite3.Row]:
        return c.execute(
            "SELECT * FROM sync_schedules WHERE due<=? ORDER BY due LIMIT 100", (self.clock(),)
        ).fetchall()

    def tick(self) -> int:
        submitted = 0
        with self.store.database.transaction(write=True) as c:
            for row in self._due(c):
                try:
                    self._check_authorization(c, row)
                    self._submit(
                        c, self._actor(row), row["profile_id"], scope_from_key(row["scope"])
                    )
                    submitted += 1
                except (AccessDenied, GuardDenied, ValidationError):
                    pass
                c.execute(
                    "UPDATE sync_schedules SET due=? WHERE principal=? AND "
                    "profile_id=? AND scope=?",
                    (
                        self.clock() + row["cadence"],
                        row["principal"],
                        row["profile_id"],
                        row["scope"],
                    ),
                )
        return submitted

    def health(
        self, actor: Actor, profile: int, scope: Scope = DEFAULT_SCOPE, cadence: float | None = None
    ) -> dict[str, Any]:
        with self.store.database.transaction() as c:
            self.store._authorize(c, actor, profile)
            row = c.execute(
                "SELECT * FROM sync_health WHERE profile_id=? AND scope=?", (profile, scope.key)
            ).fetchone()
            if cadence is None:
                cadence = (
                    self.settings.owned_hours
                    if scope.kind == "owned"
                    else self.settings.recent_hours
                ) * 3600
            status = (
                "disabled"
                if not (
                    (self.adapter.synthetic and self.gate.synthetic_enabled)
                    or (self.adapter.owner and self.gate.owner_enabled)
                )
                else "not_configured"
                if not self.gate.configured
                else "stale"
            )
            try:
                self._prerequisites(c, actor, profile, scope)
            except GuardDenied as error:
                status = (
                    "disabled"
                    if error.outcome == Outcome.DISABLED
                    else "not_configured"
                    if error.outcome == Outcome.UNCONFIGURED
                    else "failed"
                )
            if status not in ("disabled", "not_configured", "failed") and row:
                status = (
                    "stale"
                    if row["last_success"] is None
                    or self.clock() - row["last_success"] > cadence * 2
                    else "healthy"
                )
                if row["outcome"] not in ("complete", "valid_empty"):
                    status = "degraded" if row["last_success"] is not None else "failed"
            return {
                "state": status,
                "last_attempt": row["last_attempt"] if row else None,
                "last_success": row["last_success"] if row else None,
                "last_complete": row["last_complete"] if row else None,
                "outcome": row["outcome"] if row else "not_attempted",
            }
