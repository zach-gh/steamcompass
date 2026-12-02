"""Explicit mock-only pricing jobs on the existing SQLite budget/lease architecture.

No startup worker or operational activation. One request per run, no sleeping retry.
Private participant revisions authorize dispatch/commit; status never exposes the cohort.
"""

import hashlib
import json
import random
import sqlite3
import time
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from steamcompass.alerts import evaluate
from steamcompass.credentials import CredentialError, Vault
from steamcompass.enrichment import authorization_stamp
from steamcompass.price_store import persist_prices, write_mapping
from steamcompass.pricing import ITAD, batch, mapping, prices
from steamcompass.records import ValidationError, integer
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.wishlist import MEMBER

SCOPE = "itad.pricing"


class PriceJobs:
    def __init__(
        self,
        store: Store,
        vault: Vault,
        adapter: ITAD | None = None,
        *,
        clock: Callable[[], float] = time.time,
        event_sink: Callable[[sqlite3.Connection, str], object] | None = None,
    ) -> None:
        self.store, self.vault, self.adapter, self.clock = store, vault, adapter or ITAD(), clock
        self.event_sink = event_sink

    def _guard(self, c: sqlite3.Connection, actor: Actor, pid: int, aid: int) -> tuple[str, int]:
        self.store._authorize(c, actor, pid)
        row = c.execute(
            "SELECT revision,tracking FROM wishlist w WHERE profile_id=? AND appid=? AND " + MEMBER,
            (pid, aid),
        ).fetchone()
        consent = c.execute(
            "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?", (pid, SCOPE)
        ).fetchone()
        if (
            not self.adapter.synthetic
            or not row
            or not row["tracking"]
            or not consent
            or consent[0] != "granted"
        ):
            raise AccessDenied()
        return json.dumps(authorization_stamp(c, actor.user_id, pid, SCOPE)), int(row["revision"])

    def submit(
        self,
        participants: tuple[tuple[Actor, int, int], ...],
        kind: str = "prices",
        *,
        schedule_stamp: str | None = None,
    ) -> str:
        if kind not in ("lookup", "prices") or not 1 <= len(participants) <= 1000:
            raise ValidationError("invalid bounded pricing job")
        with self.store.database.transaction(write=True) as c:
            payload: dict[str, Any]
            members = []
            appids = set()
            for actor, pid, aid in participants:
                integer(aid, 2**32 - 1)
                stamp, revision = self._guard(c, actor, pid, aid)
                if schedule_stamp is not None and schedule_stamp != stamp:
                    raise AccessDenied()
                members.append((actor.user_id, pid, aid, stamp, revision))
                appids.add(aid)
            members = sorted(set(members))
            if kind == "lookup":
                if len(appids) != 1:
                    raise ValidationError("lookup job requires one AppID")
                payload = {"appid": next(iter(appids))}
            else:
                pairs = []
                for aid in sorted(appids):
                    m = c.execute(
                        "SELECT uuid,revision FROM price_mappings WHERE appid=? AND state='found'",
                        (aid,),
                    ).fetchone()
                    if not m:
                        raise ValidationError("mapping qualification required")
                    pairs.append((aid, m["uuid"], m["revision"]))
                ids = tuple(sorted({p[1] for p in pairs}))
                batch(ids)
                baselines = {}
                for aid, _uuid, _revision in pairs:
                    health = c.execute(
                        "SELECT last_success FROM price_health WHERE appid=?", (aid,)
                    ).fetchone()
                    baselines[str(aid)] = health[0] if health else None
                payload = {"ids": ids, "mappings": pairs, "baselines": baselines}
            credential = self.vault.stamp(c, "itad", "api-key")
            encoded = json.dumps(payload, sort_keys=True)
            signature = hashlib.sha256(
                json.dumps([kind, payload, members, credential], sort_keys=True).encode()
            ).hexdigest()
            old = c.execute(
                "SELECT id FROM price_jobs WHERE signature=? AND state IN ('pending','running')",
                (signature,),
            ).fetchone()
            if old:
                return str(old[0])
            if (
                c.execute(
                    "SELECT count(*) FROM price_jobs WHERE state IN ('pending','running')"
                ).fetchone()[0]
                >= 256
            ):
                raise ValidationError("pricing queue full")
            job = uuid4().hex
            c.execute(
                "INSERT INTO price_jobs(id,kind,signature,payload,credential_stamp,state,eligible,"
                "outcome,created) VALUES(?,?,?,?,?,'pending',?,'pending',?)",
                (job, kind, signature, encoded, credential, self.clock(), self.clock()),
            )
            c.executemany(
                "INSERT INTO price_job_members VALUES(?,?,?,?,?,?)", [(job, *m) for m in members]
            )
            return job

    def _members(self, c: sqlite3.Connection, job: sqlite3.Row) -> list[sqlite3.Row]:
        if (
            not self.adapter.synthetic
            or self.vault.stamp(c, "itad", "api-key") != job["credential_stamp"]
        ):
            raise AccessDenied()
        rows = c.execute("SELECT * FROM price_job_members WHERE job_id=?", (job["id"],)).fetchall()
        if not rows:
            raise AccessDenied()
        for row in rows:
            stamp, revision = self._guard(
                c, Actor(row["principal"], self.store._authority), row["profile_id"], row["appid"]
            )
            if stamp != row["authorization"] or revision != row["wish_revision"]:
                raise AccessDenied()
        if job["kind"] == "prices":
            for aid, uuid, revision in json.loads(job["payload"])["mappings"]:
                current = c.execute(
                    "SELECT uuid,revision,state FROM price_mappings WHERE appid=?", (aid,)
                ).fetchone()
                if not current or tuple(current) != (uuid, revision, "found"):
                    raise AccessDenied()
        return rows

    def run(self, job_id: str) -> str:
        with self.store.database.transaction(write=True) as c:
            job = c.execute("SELECT * FROM price_jobs WHERE id=?", (job_id,)).fetchone()
            if not job or job["state"] != "pending":
                return "inactive"
            try:
                self._members(c, job)
            except (AccessDenied, CredentialError):
                c.execute(
                    "UPDATE price_jobs SET state='cancelled',outcome='authority changed' "
                    "WHERE id=?",
                    (job_id,),
                )
                return "cancelled"
            now = self.clock()
            if c.execute(
                "SELECT 1 FROM price_jobs WHERE state='running' AND lease>? AND id<>?",
                (now, job_id),
            ).fetchone():
                return "deferred"
            payload = json.loads(job["payload"])
            if job["kind"] == "prices" and all(
                c.execute(
                    "SELECT 1 FROM price_health WHERE appid=? AND state='complete' "
                    "AND last_success IS NOT ? AND last_success>=? "
                    "AND last_success BETWEEN ? AND ?",
                    (aid, payload["baselines"][str(aid)], job["created"], now - 14400, now),
                ).fetchone()
                for aid, _uuid, _revision in payload["mappings"]
            ):
                for member in self._members(c, job):
                    evaluate(
                        c, member["profile_id"], member["appid"], now, on_event=self.event_sink
                    )
                c.execute(
                    "UPDATE price_jobs SET state='complete',outcome='available' WHERE id=?",
                    (job_id,),
                )
                return "available"
            budget = c.execute(
                "SELECT next_attempt FROM provider_budget WHERE provider='itad'"
            ).fetchone()
            if job["eligible"] > now or budget and budget[0] > now:
                return "deferred"
            c.execute(
                "INSERT INTO provider_budget VALUES('itad',?) ON CONFLICT(provider) "
                "DO UPDATE SET next_attempt=max(next_attempt,excluded.next_attempt)",
                (now + 1,),
            )
            c.execute(
                "UPDATE price_jobs SET state='running',fence=fence+1,attempts=attempts+1,"
                "lease=? WHERE id=?",
                (now + 30, job_id),
            )
            fence = job["fence"] + 1
            payload = json.loads(job["payload"])
        # A second guarded read immediately before credential retrieval/dispatch.
        # Requests already dispatched cannot be undone; commit guard discards revoked results.
        cancelled = False
        with self.store.database.transaction() as c:
            current = c.execute("SELECT * FROM price_jobs WHERE id=?", (job_id,)).fetchone()
            try:
                self._members(c, current)
                if (
                    current["state"] != "running"
                    or current["fence"] != fence
                    or current["lease"] <= self.clock()
                ):
                    raise AccessDenied()
            except (AccessDenied, CredentialError):
                cancelled = True
        if cancelled:
            return self._cancel(job_id, fence)
        reply = self.adapter.fetch(
            job["kind"],
            secret=lambda: self.vault.dispatch_secret(
                "itad", "api-key", mock=True, expected_stamp=job["credential_stamp"]
            ),
            ids=tuple(payload.get("ids", ())),
            appid=payload.get("appid"),
        )
        with self.store.database.transaction(write=True) as c:
            now = self.clock()
            cooldown = reply.retry
            if reply.state in ("rate_limited", "transient", "timeout"):
                cooldown = max(cooldown or 0, 60 if reply.state == "rate_limited" else 2)
            if cooldown is not None:
                c.execute(
                    "INSERT INTO provider_budget VALUES('itad',?) ON CONFLICT(provider) "
                    "DO UPDATE SET next_attempt=max(next_attempt,excluded.next_attempt)",
                    (now + cooldown,),
                )
            current = c.execute("SELECT * FROM price_jobs WHERE id=?", (job_id,)).fetchone()
            if (
                current["state"] != "running"
                or current["fence"] != fence
                or current["lease"] <= now
            ):
                return "expired"
            try:
                members = self._members(c, current)
            except (AccessDenied, CredentialError):
                c.execute(
                    "UPDATE price_jobs SET state='cancelled',outcome='authority changed' "
                    "WHERE id=?",
                    (job_id,),
                )
                return "cancelled"
            state, outcome = "failed", reply.state
            successful_uuids: set[str] = set()
            if reply.state == "available":
                c.execute("SAVEPOINT validated_pricing")
                try:
                    if current["kind"] == "lookup":
                        write_mapping(c, mapping(payload["appid"], reply.data, reply.retrieved))
                    else:
                        normalized = prices(tuple(payload["ids"]), reply.data, reply.retrieved)
                        indexed = {p.uuid: p for p in normalized}
                        for aid, uuid, _revision in payload["mappings"]:
                            if uuid in indexed:
                                persist_prices(c, aid, indexed[uuid], reply.retrieved)
                                successful_uuids.add(uuid)
                        # Missing IDs are partial and cannot evaluate/rearm any affected rule.
                        for member in members:
                            uuid = next(
                                p[1] for p in payload["mappings"] if p[0] == member["appid"]
                            )
                            if uuid in indexed:
                                evaluate(
                                    c,
                                    member["profile_id"],
                                    member["appid"],
                                    now,
                                    on_event=self.event_sink,
                                )
                        if len(indexed) != len(payload["ids"]):
                            outcome = "partial"
                    c.execute("RELEASE validated_pricing")
                    state = "complete"
                except ValidationError:
                    c.execute("ROLLBACK TO validated_pricing")
                    c.execute("RELEASE validated_pricing")
                    successful_uuids.clear()
                    # Parsing is performed before mutations in each kind. Any persistence fault
                    # propagates and rolls back the transaction; invalid normalized values fail.
                    outcome = "invalid"
            elif (
                reply.state in ("timeout", "transient", "rate_limited") and current["attempts"] < 3
            ):
                state = "pending"
                # Persist eligibility instead of sleeping; uncapped Retry-After above wins globally.
                c.execute(
                    "UPDATE price_jobs SET eligible=? WHERE id=?",
                    (
                        now
                        + max(
                            (2 ** current["attempts"]) * random.uniform(0.75, 1.25), cooldown or 0
                        ),
                        job_id,
                    ),
                )
            if current["kind"] == "prices":
                for aid, uuid, _revision in payload["mappings"]:
                    if uuid not in successful_uuids:
                        c.execute(
                            "INSERT INTO price_health VALUES(?,?,?,NULL,NULL) "
                            "ON CONFLICT(appid) DO UPDATE SET state=excluded.state,"
                            "last_attempt=excluded.last_attempt WHERE "
                            "excluded.last_attempt>=price_health.last_attempt",
                            (aid, "missing" if outcome == "partial" else outcome, now),
                        )
            c.execute(
                "UPDATE price_jobs SET state=?,outcome=?,lease=NULL WHERE id=?",
                (state, outcome, job_id),
            )
            return outcome

    def _cancel(self, job: str, fence: int) -> str:
        with self.store.database.transaction(write=True) as c:
            c.execute(
                "UPDATE price_jobs SET state='cancelled',outcome='authority changed' "
                "WHERE id=? AND fence=? AND state='running'",
                (job, fence),
            )
        return "cancelled"

    def schedule(self, actor: Actor, pid: int, kind: str, cadence: int | None = None) -> None:
        if kind not in ("prices", "lookup"):
            raise ValidationError("unsupported pricing cadence")
        seconds = cadence if cadence is not None else (14400 if kind == "prices" else 604800)
        integer(seconds, 604800, minimum=3600)
        with self.store.database.transaction(write=True) as c:
            self.store._authorize(c, actor, pid)
            consent = c.execute(
                "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?", (pid, SCOPE)
            ).fetchone()
            if not self.adapter.synthetic or not consent or consent[0] != "granted":
                raise AccessDenied()
            stamp = json.dumps(authorization_stamp(c, actor.user_id, pid, SCOPE))
            c.execute(
                "INSERT INTO price_schedules VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(principal,profile_id,kind) DO UPDATE SET "
                "authorization=excluded.authorization,cadence=excluded.cadence,due=excluded.due",
                (actor.user_id, pid, kind, stamp, seconds, self.clock()),
            )

    def tick(self) -> int:
        """Bounded explicit synthetic tick; coalesce missed intervals, retain authority stamps."""
        if not self.adapter.synthetic:
            return 0
        with self.store.database.transaction() as c:
            schedules = [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM price_schedules WHERE due<=? "
                    "ORDER BY due,principal,profile_id,kind LIMIT 100",
                    (self.clock(),),
                )
            ]
        submitted = 0
        for schedule in schedules:
            with self.store.database.transaction() as c:
                actor = Actor(schedule["principal"], self.store._authority)
                try:
                    self.store._authorize(c, actor, schedule["profile_id"])
                    current = json.dumps(
                        authorization_stamp(c, actor.user_id, schedule["profile_id"], SCOPE)
                    )
                    if current != schedule["authorization"]:
                        continue
                    clause = (
                        " AND NOT EXISTS(SELECT 1 FROM price_mappings pm WHERE "
                        "pm.appid=w.appid AND (pm.observed>? OR pm.state='ambiguous'))"
                        if schedule["kind"] == "lookup"
                        else ""
                    )
                    args = [schedule["profile_id"]]
                    if schedule["kind"] == "lookup":
                        args.append(self.clock() - schedule["cadence"])
                    aids = [
                        r[0]
                        for r in c.execute(
                            "SELECT appid FROM wishlist w WHERE profile_id=? "
                            "AND tracking=1 AND " + MEMBER + clause + " ORDER BY appid LIMIT 1000",
                            args,
                        )
                    ]
                except AccessDenied:
                    continue
            chunks = (
                [aids[i : i + 200] for i in range(0, len(aids), 200)]
                if schedule["kind"] == "prices"
                else [[aid] for aid in aids]
            )
            for group in chunks:
                if submitted >= 100:
                    return submitted
                try:
                    self.submit(
                        tuple((actor, schedule["profile_id"], aid) for aid in group),
                        schedule["kind"],
                        schedule_stamp=schedule["authorization"],
                    )
                    submitted += 1
                except (AccessDenied, CredentialError, ValidationError):
                    continue
            with self.store.database.transaction(write=True) as c:
                c.execute(
                    "UPDATE price_schedules SET due=? WHERE principal=? AND profile_id=? "
                    "AND kind=? AND authorization=? AND due=?",
                    (
                        self.clock() + schedule["cadence"],
                        schedule["principal"],
                        schedule["profile_id"],
                        schedule["kind"],
                        schedule["authorization"],
                        schedule["due"],
                    ),
                )
        return submitted

    def recover(self) -> int:
        with self.store.database.transaction(write=True) as c:
            return c.execute(
                "UPDATE price_jobs SET state='interrupted',outcome='lease expired',"
                "fence=fence+1,lease=NULL WHERE state='running' AND lease<=?",
                (self.clock(),),
            ).rowcount

    def status(self, actor: Actor, pid: int) -> list[dict[str, Any]]:
        with self.store.database.transaction() as c:
            self.store._authorize(c, actor, pid)
            return [
                dict(r)
                for r in c.execute(
                    "SELECT DISTINCT j.kind,j.state,j.outcome,j.created "
                    "FROM price_jobs j JOIN price_job_members m ON m.job_id=j.id "
                    "WHERE m.profile_id=? "
                    "ORDER BY j.created DESC LIMIT 50",
                    (pid,),
                )
            ]
