"""Explicit mock-only pricing jobs on the existing SQLite budget/lease architecture.

No startup worker or operational activation. One request per run, no sleeping retry.
Private participant revisions authorize dispatch/commit; status never exposes the cohort.
"""

import hashlib
import json
import random
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any
from uuid import uuid4

from steamcompass.alerts import evaluate
from steamcompass.credentials import CredentialError, Secret, Vault
from steamcompass.enrichment import authorization_stamp
from steamcompass.maintenance import service_lock
from steamcompass.price_evidence import (
    HISTORY_KINDS,
    persist_history,
    persist_retailers,
    refresh_health,
    steam_shop,
)
from steamcompass.price_store import persist_prices, write_mapping
from steamcompass.pricing import ITAD, OBSERVED_POPULATION, batch, historical, mapping, prices
from steamcompass.private_itad import APPIDS, DISPOSABLE_STEAM_ID, SHOP, SPACING, STEPS
from steamcompass.records import ValidationError, integer
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.wishlist import MEMBER

SCOPE = "itad.pricing"
CADENCES = {
    "prices": 14400,
    "lookup": 604800,
    "shops": 604800,
    "shop_map": 604800,
    "history_low": 86400,
    "store_low": 86400,
    "history": 86400,
}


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
        self._private_runner: int | None = None

    def _private_binding(self, c: sqlite3.Connection, principal: int, pid: int, aid: int) -> None:
        transport = self.adapter.private
        if transport is None:
            return
        binding = transport.binding
        db = self.store.database.path
        try:
            identity = db.stat(follow_symlinks=False)
            profiles = c.execute("SELECT id,steamid FROM steam_profiles LIMIT 2").fetchall()
            if (
                transport.closed
                or transport.expired()
                or self._private_runner != threading.get_ident()
                or db != binding.database
                or db.resolve() != db
                or (identity.st_dev, identity.st_ino) != (binding.device, binding.inode)
                or (principal, pid) != (binding.principal, binding.profile)
                or aid not in APPIDS
                or len(profiles) != 1
                or tuple(profiles[0]) != (pid, DISPOSABLE_STEAM_ID)
                or c.execute("SELECT maintenance FROM operation_state").fetchone()[0]
                or json.dumps(authorization_stamp(c, principal, pid, SCOPE)) != binding.authority
                or self.vault.stamp(c, "itad", "api-key") != binding.credential_stamp
            ):
                raise AccessDenied()
        except (OSError, CredentialError):
            raise AccessDenied() from None

    def _guard(self, c: sqlite3.Connection, actor: Actor, pid: int, aid: int) -> tuple[str, int]:
        self.store._authorize(c, actor, pid)
        self._private_binding(c, actor.user_id, pid, aid)
        row = c.execute(
            "SELECT revision,tracking FROM wishlist w WHERE profile_id=? AND appid=? AND " + MEMBER,
            (pid, aid),
        ).fetchone()
        consent = c.execute(
            "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?", (pid, SCOPE)
        ).fetchone()
        if (
            (not self.adapter.synthetic and self.adapter.private is None)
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
        steam_only: bool = False,
    ) -> str:
        if kind not in CADENCES or not 1 <= len(participants) <= 1000:
            raise ValidationError("invalid bounded pricing job")
        if steam_only and (kind != "prices" or schedule_stamp is not None):
            raise ValidationError("direct Steam refresh requires an explicit current-price job")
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
            if self.adapter.private is not None:
                if (
                    schedule_stamp is not None
                    or kind not in {step[0] for step in STEPS}
                    or (kind == "prices" and not steam_only)
                    or (kind != "lookup" and appids != set(APPIDS))
                ):
                    raise ValidationError("request outside the private refresh scope")
            if steam_only and (len(appids) > 2 or len({m[:2] for m in members}) != 1):
                raise ValidationError(
                    "direct Steam refresh requires one requester/profile and at most two AppIDs"
                )
            if kind == "lookup":
                if len(appids) != 1:
                    raise ValidationError("lookup job requires one AppID")
                payload = {"appid": next(iter(appids))}
            elif kind in ("shops", "shop_map"):
                payload = {}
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
                if kind == "history" and len(ids) != 1:
                    raise ValidationError("history job requires one identity")
                if kind in ("store_low", "history") or steam_only:
                    shop = steam_shop(c, self.clock())
                    if shop is None or (self.adapter.private is not None and shop != SHOP):
                        raise ValidationError("fresh direct Steam identity required")
                    payload["shops"] = [shop]
                    if steam_only:
                        if len(ids) != len(pairs):
                            raise ValidationError(
                                "direct Steam refresh requires distinct mapped products"
                            )
                        payload["population"] = f"US:USD:observed-direct-steam:{shop}"
            credential = self.vault.stamp(c, "itad", "api-key")
            if kind != "prices":
                keys = (
                    [kind]
                    if kind in ("shops", "shop_map")
                    else [f"{kind}:{aid}" for aid in sorted(appids)]
                )
                payload["refresh_generations"] = {}
                for key in keys:
                    prior = c.execute(
                        "SELECT generation FROM pricing_refresh_generations WHERE identity=?",
                        (key,),
                    ).fetchone()
                    payload["refresh_generations"][key] = prior[0] if prior else 0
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
        if (not self.adapter.synthetic and self.adapter.private is None) or self.vault.stamp(
            c, "itad", "api-key"
        ) != job["credential_stamp"]:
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
        captured = json.loads(job["payload"]).get("shops")
        if captured and captured != [steam_shop(c, self.clock())]:
            raise AccessDenied()
        if self.adapter.private is not None:
            payload = json.loads(job["payload"])
            aids = {row["appid"] for row in rows}
            if (
                job["kind"] not in {step[0] for step in STEPS}
                or (job["kind"] == "lookup" and aids != {payload.get("appid")})
                or (job["kind"] != "lookup" and aids != set(APPIDS))
                or (
                    job["kind"] == "prices"
                    and (captured != [SHOP] or not payload.get("population"))
                )
            ):
                raise AccessDenied()
        if job["kind"] not in ("lookup", "shops", "shop_map"):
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
            if job["kind"] != "prices" and self.adapter.private is None:
                reusable = True
                for key, generation in payload["refresh_generations"].items():
                    completed = c.execute(
                        "SELECT generation,completed,credential_stamp "
                        "FROM pricing_refresh_generations "
                        "WHERE identity=?",
                        (key,),
                    ).fetchone()
                    if not completed or not (
                        completed["generation"] > generation
                        and completed["credential_stamp"] == job["credential_stamp"]
                        and job["created"] <= completed["completed"] <= now
                        and now - completed["completed"] <= CADENCES[job["kind"]]
                    ):
                        reusable = False
                if reusable:
                    c.execute(
                        "UPDATE price_jobs SET state='complete',outcome='available' WHERE id=?",
                        (job_id,),
                    )
                    return "available"
            if (
                job["kind"] == "prices"
                and not payload.get("shops")
                and all(
                    c.execute(
                        "SELECT 1 FROM price_health h JOIN price_retrieval_scope s USING(appid) "
                        "WHERE h.appid=? AND s.population=? AND h.state='complete' "
                        "AND h.last_success IS NOT ? AND h.last_success>=? "
                        "AND h.last_success BETWEEN ? AND ?",
                        (
                            aid,
                            OBSERVED_POPULATION,
                            payload["baselines"][str(aid)],
                            job["created"],
                            now - 14400,
                            now,
                        ),
                    ).fetchone()
                    for aid, _uuid, _revision in payload["mappings"]
                )
            ):
                for member in self._members(c, job):
                    evaluate(
                        c,
                        member["profile_id"],
                        member["appid"],
                        now,
                        on_event=self.event_sink,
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

        def private_check() -> None:
            with self.store.database.transaction() as c:
                current = c.execute("SELECT * FROM price_jobs WHERE id=?", (job_id,)).fetchone()
                self._members(c, current)
                if (
                    current["state"] != "running"
                    or current["fence"] != fence
                    or current["lease"] <= self.clock()
                ):
                    raise AccessDenied()

        def secret() -> Secret:
            if self.adapter.private is not None:
                return self.vault._resolve_dispatch_secret(
                    "itad", "api-key", expected_stamp=job["credential_stamp"]
                )
            return self.vault.dispatch_secret(
                "itad", "api-key", mock=True, expected_stamp=job["credential_stamp"]
            )

        reply = self.adapter.fetch(
            job["kind"],
            secret=secret,
            ids=tuple(payload.get("ids", ())),
            appid=payload.get("appid"),
            shops=tuple(payload.get("shops", ())),
            private_check=private_check if self.adapter.private is not None else None,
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
                    elif current["kind"] in ("shops", "shop_map"):
                        persist_retailers(c, current["kind"], reply.data, reply.retrieved)
                    elif current["kind"] in HISTORY_KINDS:
                        kind = current["kind"]
                        records = historical(kind, tuple(payload["ids"]), reply.data)
                        if payload.get("shops") and any(
                            r.shop not in payload["shops"] for r in records
                        ):
                            raise ValidationError("historical retailer filter mismatch")
                        present = (
                            set(payload["ids"])
                            if kind == "history"
                            else {r["id"] for r in reply.data}
                        )
                        for aid, uuid, _revision in payload["mappings"]:
                            if uuid in present:
                                persist_history(
                                    c,
                                    aid,
                                    uuid,
                                    kind,
                                    tuple(r for r in records if r.uuid == uuid),
                                    reply.retrieved,
                                )
                                successful_uuids.add(uuid)
                        if present != set(payload["ids"]):
                            outcome = "partial"
                    else:
                        normalized = prices(tuple(payload["ids"]), reply.data, reply.retrieved)
                        if payload.get("population"):
                            if any(
                                o.shop not in payload["shops"] for p in normalized for o in p.offers
                            ):
                                raise ValidationError("current retailer filter mismatch")
                            # A filtered current response does not qualify whole-population
                            # coverage or any provider low. Keep only current observations.
                            normalized = tuple(
                                replace(
                                    p,
                                    population=payload["population"],
                                    all_low=None,
                                    year_low=None,
                                    quarter_low=None,
                                )
                                for p in normalized
                            )
                        indexed = {p.uuid: p for p in normalized}
                        for aid, uuid, _revision in payload["mappings"]:
                            if uuid in indexed:
                                persist_prices(
                                    c,
                                    aid,
                                    indexed[uuid],
                                    reply.retrieved,
                                    include_provider_lows=not payload.get("population"),
                                )
                                successful_uuids.add(uuid)
                        # Private refresh is display-only. Other jobs still require
                        # fresh complete applicable observations for alerts.
                        if not payload.get("population"):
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
                    if current["kind"] != "prices":
                        for key in payload["refresh_generations"]:
                            if current["kind"] == "lookup":
                                mapping_state = c.execute(
                                    "SELECT state FROM price_mappings WHERE appid=?",
                                    (payload["appid"],),
                                ).fetchone()
                                if mapping_state[0] == "ambiguous":
                                    continue
                            elif current["kind"] in HISTORY_KINDS:
                                aid = int(key.split(":")[1])
                                uuid = next(p[1] for p in payload["mappings"] if p[0] == aid)
                                if uuid not in successful_uuids:
                                    continue
                            c.execute(
                                "INSERT INTO pricing_refresh_generations VALUES(?,1,?,?) "
                                "ON CONFLICT(identity) DO UPDATE SET generation=generation+1,"
                                "completed=excluded.completed,credential_stamp=excluded.credential_stamp",
                                (key, now, current["credential_stamp"]),
                            )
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
                self.adapter.private is None
                and not payload.get("population")
                and reply.state in ("timeout", "transient", "rate_limited")
                and current["attempts"] < 3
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
            elif current["kind"] in HISTORY_KINDS:
                for aid, uuid, _revision in payload["mappings"]:
                    if uuid not in successful_uuids:
                        refresh_health(
                            c,
                            aid,
                            current["kind"],
                            "missing" if outcome == "partial" else outcome,
                            now,
                        )
            elif current["kind"] in ("shops", "shop_map") and state != "complete":
                c.execute(
                    "UPDATE pricing_retailer_heads SET state=?,last_attempt=? "
                    "WHERE kind=? AND last_attempt<=?",
                    (outcome, now, current["kind"], now),
                )
            c.execute(
                "UPDATE price_jobs SET state=?,outcome=?,lease=NULL WHERE id=?",
                (state, outcome, job_id),
            )
            return outcome

    def run_private_validation(self, actor: Actor, profile: int) -> tuple[str, ...]:
        """Run only the approved sequence through normal queued dispatch and commit."""
        transport = self.adapter.private
        if transport is None or transport.closed or transport.attempts:
            raise AccessDenied()
        outcomes = []
        try:
            with service_lock(self.store.database.path, exclusive=True):
                self._private_runner = threading.get_ident()
                with self.store.database.transaction() as c:
                    for aid in APPIDS:
                        self._guard(c, actor, profile, aid)
                    if any(
                        c.execute(query).fetchone()
                        for query in (
                            "SELECT 1 FROM sync_schedules LIMIT 1",
                            "SELECT 1 FROM price_schedules LIMIT 1",
                            "SELECT 1 FROM provider_activations WHERE enabled=1 LIMIT 1",
                            "SELECT 1 FROM notification_configuration WHERE enabled=1 LIMIT 1",
                            "SELECT 1 FROM price_jobs WHERE state IN ('pending','running') LIMIT 1",
                        )
                    ):
                        raise AccessDenied()
                    self.vault.validate_available(c, "itad", "api-key")
                transport.begin()
                for kind, appid in STEPS:
                    members = tuple(
                        (actor, profile, aid) for aid in ((appid,) if appid else APPIDS)
                    )
                    job = self.submit(members, kind, steam_only=kind == "prices")
                    outcome = self.run(job)
                    outcomes.append(outcome)
                    if outcome != "available":
                        break
                    if kind != "prices":
                        time.sleep(SPACING)
                return tuple(outcomes)
        finally:
            self._private_runner = None
            transport.close()

    def _cancel(self, job: str, fence: int) -> str:
        with self.store.database.transaction(write=True) as c:
            c.execute(
                "UPDATE price_jobs SET state='cancelled',outcome='authority changed' "
                "WHERE id=? AND fence=? AND state='running'",
                (job, fence),
            )
        return "cancelled"

    def schedule(self, actor: Actor, pid: int, kind: str, cadence: int | None = None) -> None:
        if kind not in CADENCES:
            raise ValidationError("unsupported pricing cadence")
        seconds = cadence if cadence is not None else CADENCES[kind]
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
                if schedule["kind"] in ("prices", "history_low", "store_low")
                else [aids[:1]]
                if schedule["kind"] in ("shops", "shop_map") and aids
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
                    "SELECT j.kind,j.state,j.outcome,j.created,"
                    "count(DISTINCT m.appid) AS requested_games "
                    "FROM price_jobs j JOIN price_job_members m ON m.job_id=j.id "
                    "WHERE m.profile_id=? AND m.principal=? GROUP BY j.id "
                    "ORDER BY j.created DESC,j.id LIMIT 50",
                    (pid, actor.user_id),
                )
            ]
