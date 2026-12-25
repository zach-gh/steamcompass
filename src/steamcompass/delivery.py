"""Persistent optional synthetic delivery, isolated from in-app event creation.

Ambiguous send outcomes stop for explicit operator review, avoiding automatic duplicate
replay. Destination object is supplied from protected configuration, never from events.
"""

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict
from uuid import uuid4

from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, Secret, Vault
from steamcompass.enrichment import authorization_stamp
from steamcompass.ntfy import Destination, Ntfy
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Actor, Store

SCOPE = "ntfy.delivery"


class DeliveryQueue:
    def __init__(
        self,
        store: Store,
        auth: Auth,
        vault: Vault,
        destination: Destination | None = None,
        adapter: Ntfy | None = None,
        *,
        clock: Callable[[], float] = time.time,
        resolver: Callable[[str], tuple[str, ...]] | None = None,
        include_archived: bool = False,
    ) -> None:
        self.store, self.auth, self.vault = store, auth, vault
        self.include_archived = include_archived
        self.destination, self.adapter, self.clock, self.resolver = (
            destination,
            adapter or Ntfy(),
            clock,
            resolver,
        )

    def _digest(self) -> str:
        if self.destination is None:
            raise AccessDenied()
        return hashlib.sha256(
            json.dumps(asdict(self.destination), sort_keys=True).encode()
        ).hexdigest()

    def configure(self, token: str, csrf: str, enabled: bool, expected_revision: int = 0) -> None:
        if type(enabled) is not bool or (
            enabled and (not self.adapter.synthetic or self.resolver is None)
        ):
            raise AccessDenied()
        with self.store.database.transaction(write=True) as c:
            s = self.auth._session(c, token, admin=True, recent=True)
            self.auth.check_csrf(csrf, csrf, s)
            previous = c.execute("SELECT revision FROM notification_configuration").fetchone()
            if (previous[0] if previous else 0) != expected_revision:
                raise ValidationError("notification configuration changed")
            revision = expected_revision + 1
            identity = authorization_stamp(c, s.user_id, 0, "")[0]
            digest = self._digest() if enabled else "disabled"
            c.execute(
                "INSERT INTO notification_configuration VALUES(1,?,?,?,?,?) ON CONFLICT(id) "
                "DO UPDATE SET"
                " destination_digest=excluded.destination_digest,principal=excluded.principal,"
                "identity_revision=excluded.identity_revision,revision=excluded.revision,"
                "enabled=excluded.enabled",
                (digest, s.user_id, identity, revision, int(enabled)),
            )
            c.execute(
                "UPDATE delivery_outbox SET"
                " state=CASE WHEN state='running' THEN 'ambiguous' ELSE 'cancelled' END,"
                "fence=fence+1,outcome='configuration changed; prior delivery may have occurred' "
                "WHERE state IN ('pending','running')"
            )

    def _guard(self, c: sqlite3.Connection, event: sqlite3.Row) -> tuple[sqlite3.Row, str, str]:
        config = c.execute(
            "SELECT * FROM notification_configuration WHERE id=1 AND enabled=1"
        ).fetchone()
        if (
            not config
            or not self.adapter.synthetic
            or (event["kind"] != "compatibility" and not self.include_archived)
            or config["destination_digest"] != self._digest()
        ):
            raise AccessDenied()
        actor = Actor(config["principal"], self.store._authority)
        self.store._authorize(c, actor, event["profile_id"])
        user = self.store._identity(c, actor)
        stamp = authorization_stamp(c, actor.user_id, event["profile_id"], SCOPE)
        if user.role != "admin" or stamp[0] != config["identity_revision"]:
            raise AccessDenied()
        consent = c.execute(
            "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?",
            (event["profile_id"], SCOPE),
        ).fetchone()
        if event["kind"] == "compatibility":
            from steamcompass.backlog import personal
            from steamcompass.devices import execution, experience, get_device
            from steamcompass.devices import stamp as device_stamp

            rule = c.execute(
                "SELECT * FROM compatibility_rules WHERE profile_id=? AND appid=? AND device_id=?",
                (event["profile_id"], event["appid"], event["device_id"]),
            ).fetchone()
            p = personal(c, event["profile_id"], event["appid"])
            device = get_device(c, event["profile_id"], event["device_id"])
            local_consent = c.execute(
                "SELECT status FROM profile_consent WHERE profile_id=? AND scope='local.profile'",
                (event["profile_id"],),
            ).fetchone()
            if (
                not consent
                or consent[0] != "granted"
                or not local_consent
                or local_consent[0] != "granted"
                or not rule
                or not rule["enabled"]
                or rule["revision"] != event["rule_revision"]
                or p["excluded"]
                or experience(c, event["profile_id"], event["appid"], device)["assessment"]
                in ("avoid", "fails")
                or p["revision"] != rule["personal_revision"]
                or rule["context_stamp"]
                != device_stamp(device, execution(c, event["profile_id"], device))
                or rule["authority"]
                != json.dumps(
                    authorization_stamp(c, rule["principal"], event["profile_id"], "local.profile")
                )
                or event["created"] < self.clock() - 90 * 86400
            ):
                raise AccessDenied()
            self.store._authorize(
                c, Actor(rule["principal"], self.store._authority), event["profile_id"]
            )
            return config, json.dumps(stamp), self.vault.stamp(c, "ntfy", "bearer")
        rule = c.execute(
            "SELECT revision,enabled,wish_revision FROM price_rules WHERE"
            " profile_id=? AND appid=? AND kind=?",
            (event["profile_id"], event["appid"], event["kind"]),
        ).fetchone()
        wish = c.execute(
            "SELECT tracking,alerts,revision FROM wishlist WHERE profile_id=? AND appid=?",
            (event["profile_id"], event["appid"]),
        ).fetchone()
        if (
            not consent
            or consent[0] != "granted"
            or not rule
            or not rule["enabled"]
            or rule["revision"] != event["rule_revision"]
            or not wish
            or not all(wish)
            or rule["wish_revision"] != wish["revision"]
            or event["created"] < self.clock() - 90 * 86400
        ):
            raise AccessDenied()
        return config, json.dumps(stamp), self.vault.stamp(c, "ntfy", "bearer")

    def enqueue_event(self, c: sqlite3.Connection, event_id: str) -> int:
        """Atomic optional intent; disabled delivery leaves in-app history independent."""
        event = c.execute("SELECT * FROM notification_details WHERE id=?", (event_id,)).fetchone()
        if (
            not event
            or c.execute("SELECT 1 FROM delivery_outbox WHERE event_id=?", (event_id,)).fetchone()
        ):
            return 0  # changing destinations never automatically replays previous delivery intents
        if (
            c.execute(
                "SELECT count(*) FROM delivery_outbox WHERE state IN ('pending','running')"
            ).fetchone()[0]
            >= 1000
        ):
            return 0
        try:
            config, auth, credential = self._guard(c, event)
        except (AccessDenied, CredentialError):
            return 0
        return c.execute(
            "INSERT INTO delivery_outbox(id,event_id,configuration_revision,credential_revision,"
            "state,eligible,outcome,authorization,credential_stamp) "
            "VALUES(?,?,?,0,'pending',?,'pending',?,?)",
            (uuid4().hex, event_id, config["revision"], self.clock(), auth, credential),
        ).rowcount

    def enqueue(self) -> int:
        count = 0
        with self.store.database.transaction(write=True) as c:
            rows = c.execute(
                "SELECT e.id FROM notification_details e JOIN profile_consent pc ON "
                "pc.profile_id=e.profile_id AND pc.scope='ntfy.delivery' AND pc.status='granted' "
                "WHERE e.created>=? AND NOT EXISTS(SELECT 1 FROM delivery_outbox o "
                "WHERE o.event_id=e.id) AND ("
                "(? AND e.kind!='compatibility' AND EXISTS(SELECT 1 FROM wishlist w "
                "JOIN price_rules r ON r.profile_id=w.profile_id AND r.appid=w.appid "
                "AND r.kind=e.kind WHERE w.profile_id=e.profile_id AND w.appid=e.appid "
                "AND w.tracking=1 "
                "AND w.alerts=1 AND r.enabled=1 AND r.revision=e.rule_revision "
                "AND r.wish_revision=w.revision)) OR "
                "(e.kind='compatibility' AND EXISTS(SELECT 1 FROM compatibility_rules r "
                "WHERE r.profile_id=e.profile_id AND r.appid=e.appid AND r.device_id=e.device_id "
                "AND r.enabled=1 AND r.revision=e.rule_revision))) "
                "ORDER BY e.created,e.id LIMIT 100",
                (self.clock() - 90 * 86400, self.include_archived),
            ).fetchall()
            for row in rows:
                count += self.enqueue_event(c, row["id"])
        return count

    def _valid(self, c: sqlite3.Connection, row: sqlite3.Row) -> bool:
        event = c.execute(
            "SELECT * FROM notification_details WHERE id=?", (row["event_id"],)
        ).fetchone()
        if not event:
            return False
        try:
            config, auth, credential = self._guard(c, event)
            return bool(
                config["revision"] == row["configuration_revision"]
                and auth == row["authorization"]
                and credential == row["credential_stamp"]
            )
        except (AccessDenied, CredentialError):
            return False

    def _secret(self, job_id: str, fence: int) -> Secret:
        # Invoked after DNS checks, immediately before constructing authenticated dispatch.
        with self.store.database.transaction() as c:
            row = c.execute("SELECT * FROM delivery_outbox WHERE id=?", (job_id,)).fetchone()
            if (
                not row
                or row["state"] != "running"
                or row["fence"] != fence
                or row["lease"] <= self.clock()
                or not self._valid(c, row)
            ):
                raise AccessDenied()
            return self.vault.dispatch_secret(
                "ntfy", "bearer", mock=True, expected_stamp=row["credential_stamp"]
            )

    def run(self, job_id: str) -> str:
        with self.store.database.transaction(write=True) as c:
            row = c.execute("SELECT * FROM delivery_outbox WHERE id=?", (job_id,)).fetchone()
            if not row or row["state"] != "pending":
                return "inactive"
            if not self._valid(c, row):
                c.execute(
                    "UPDATE delivery_outbox SET state='cancelled',outcome='authorization"
                    " changed' WHERE id=?",
                    (job_id,),
                )
                return "cancelled"
            if c.execute(
                "SELECT 1 FROM delivery_outbox WHERE state='running' AND lease>? AND id<>?",
                (self.clock(), job_id),
            ).fetchone():
                return "deferred"
            budget = c.execute(
                "SELECT next_attempt FROM provider_budget WHERE provider='ntfy'"
            ).fetchone()
            now = self.clock()
            if row["eligible"] > now or budget and budget[0] > now:
                return "deferred"
            c.execute(
                "INSERT INTO provider_budget VALUES('ntfy',?) ON CONFLICT(provider) "
                "DO UPDATE SET next_attempt=max(next_attempt,excluded.next_attempt)",
                (now + 1,),
            )
            c.execute(
                "UPDATE delivery_outbox SET"
                " state='running',lease=?,fence=fence+1,attempts=attempts+1 WHERE id=?",
                (now + 30, job_id),
            )
            fence = row["fence"] + 1
        assert self.destination is not None and self.resolver is not None
        reply = self.adapter.send(
            self.destination,
            secret=lambda: self._secret(job_id, fence),
            resolve=self.resolver,
            now=self.clock(),
        )
        with self.store.database.transaction(write=True) as c:
            if reply.retry is not None:
                c.execute(
                    "INSERT INTO provider_budget VALUES('ntfy',?) ON CONFLICT(provider) "
                    "DO UPDATE SET next_attempt=max(next_attempt,excluded.next_attempt)",
                    (self.clock() + reply.retry,),
                )
            row = c.execute("SELECT * FROM delivery_outbox WHERE id=?", (job_id,)).fetchone()
            if row["state"] != "running" or row["fence"] != fence or row["lease"] <= self.clock():
                return "expired or invalidated"
            if not self._valid(c, row):
                state = "ambiguous" if reply.state in ("accepted", "ambiguous") else "cancelled"
            elif reply.state == "accepted":
                state = "delivered"
            elif reply.state == "ambiguous":
                state = "ambiguous"
            elif reply.state in ("transient", "rate_limited") and row["attempts"] < 3:
                state = "pending"
                c.execute(
                    "UPDATE delivery_outbox SET eligible=? WHERE id=?",
                    (self.clock() + max(2 ** row["attempts"], reply.retry or 60), job_id),
                )
            else:
                state = "failed"
            c.execute(
                "UPDATE delivery_outbox SET state=?,outcome=?,lease=NULL WHERE id=?",
                (state, reply.state, job_id),
            )
            return state

    def recover(self) -> int:
        with self.store.database.transaction(write=True) as c:
            return c.execute(
                "UPDATE delivery_outbox SET state='ambiguous',outcome='interrupted after intent',"
                "fence=fence+1,lease=NULL WHERE state='running' AND lease<=?",
                (self.clock(),),
            ).rowcount
