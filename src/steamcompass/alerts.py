"""Durable profile rules/events/read state. In-app history is independent of delivery."""

import sqlite3
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from steamcompass.auth import Auth
from steamcompass.library import GameMissing
from steamcompass.price_evidence import prune_history
from steamcompass.price_store import projection
from steamcompass.records import ValidationError, integer
from steamcompass.repository import Actor, Store
from steamcompass.wishlist import MEMBER


def evaluate(
    c: sqlite3.Connection,
    pid: int,
    aid: int,
    now: float,
    *,
    on_event: Callable[[sqlite3.Connection, str], object] | None = None,
) -> None:
    """Internal transaction participant; dispatcher must guard exact consent/authority first.

    Fresh *complete* current evidence alone can trigger/rearm. A missing/failed result
    cannot reuse retained observations to rearm. New low first observation is baseline only.
    """
    w = c.execute(
        "SELECT * FROM wishlist w WHERE profile_id=? AND appid=? AND " + MEMBER, (pid, aid)
    ).fetchone()
    if not w:
        return
    rows = c.execute(
        "SELECT * FROM price_rules WHERE profile_id=? AND appid=?", (pid, aid)
    ).fetchall()
    p = projection(c, pid, aid, now)
    best = p["best"]
    health = p["health"]
    if w["tracking"] and best and health and health["state"] == "complete":
        m = c.execute("SELECT revision FROM price_mappings WHERE appid=?", (aid,)).fetchone()[0]
        c.execute(
            "INSERT INTO wishlist_local_lows VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(profile_id,appid,mapping_revision,scope) DO UPDATE SET "
            "minor=min(minor,excluded.minor),observed=CASE WHEN excluded.minor<minor "
            "THEN excluded.observed ELSE observed END",
            (
                pid,
                aid,
                m,
                "US:USD:Steam:base:unconditional",
                best["offer"].price.minor,
                "USD",
                now,
                best["offer"].observed,
            ),
        )
    for r in rows:
        state = "armed"
        if not r["enabled"] or not w["tracking"] or not w["alerts"]:
            state = "disabled"
        elif (
            not health
            or health["state"] != "complete"
            or not best
            or r["wish_revision"] != w["revision"]
        ):
            state = "suppressed"
        if state != "armed":
            c.execute(
                "UPDATE price_rules SET state=? WHERE profile_id=? AND appid=? AND kind=?",
                (state, pid, aid, r["kind"]),
            )
            continue
        obs = best["offer"]
        m = c.execute("SELECT revision FROM price_mappings WHERE appid=?", (aid,)).fetchone()[0]
        if r["mapping_revision"] is not None and r["mapping_revision"] != m:
            c.execute(
                "UPDATE price_rules SET state='suppressed' WHERE profile_id=? AND appid=? "
                "AND kind=?",
                (pid, aid, r["kind"]),
            )
            continue
        if r["last_observed"] is not None and obs.observed <= r["last_observed"]:
            continue
        value = obs.price.minor
        baseline = r["baseline"]
        armed = r["armed"]
        triggered = False
        episode = r["episode"]
        if r["kind"] == "target":
            if w["target_minor"] is None or w["currency"] != obs.price.currency:
                state = "suppressed"
            elif value <= w["target_minor"]:
                if armed:
                    triggered = True
                    episode += 1
                armed = 0
                state = "triggered" if triggered else "continuing"
            else:
                state = "rearmed" if not armed else "armed"
                armed = 1
        else:
            if baseline is not None and value < baseline:
                triggered = True
                episode += 1
                state = "triggered"
            baseline = value if baseline is None else min(baseline, value)
        if triggered:
            event = uuid4().hex
            c.execute(
                "INSERT INTO price_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    event,
                    pid,
                    aid,
                    r["kind"],
                    r["revision"],
                    episode,
                    best["id"],
                    value,
                    obs.price.currency,
                    obs.retailer,
                    obs.url,
                    obs.observed,
                    now,
                ),
            )
            if on_event is not None:
                on_event(c, event)  # configured optional intent joins this same transaction
        c.execute(
            "UPDATE price_rules SET state=?,armed=?,baseline=?,last_observed=?,episode=?,"
            "mapping_revision=? WHERE profile_id=? AND appid=? AND kind=?",
            (state, armed, baseline, obs.observed, episode, m, pid, aid, r["kind"]),
        )


class Alerts:
    def __init__(self, store: Store, auth: Auth) -> None:
        self.store, self.auth = store, auth

    def configure(
        self,
        token: str,
        pid: int,
        aid: int,
        kind: str,
        enabled: bool,
        wish_revision: int,
        rule_revision: int = 0,
    ) -> None:
        if kind not in ("target", "local_low") or type(enabled) is not bool:
            raise ValidationError("unsupported pricing alert rule")
        integer(wish_revision)
        with self.store.database.transaction(write=True) as c:
            s = self.auth._session(c, token)
            self.store._authorize(c, Actor(s.user_id, self.store._authority), pid)
            row = c.execute(
                "SELECT * FROM wishlist w WHERE profile_id=? AND appid=? AND " + MEMBER, (pid, aid)
            ).fetchone()
            if not row:
                raise GameMissing()
            if row["revision"] != wish_revision:
                raise ValidationError("wishlist changed; reload before editing rules")
            if kind == "target" and enabled and row["target_minor"] is None:
                raise ValidationError("set a target before enabling a target rule")
            current = c.execute(
                "SELECT revision FROM price_rules WHERE profile_id=? AND appid=? AND kind=?",
                (pid, aid, kind),
            ).fetchone()
            if (current[0] if current else 0) != rule_revision:
                raise ValidationError("alert rule changed; reload before editing")
            # Explicit edit/reset starts a new revision and resets local-low baseline.
            c.execute(
                "INSERT INTO price_rules VALUES(?,?,?, ?,1,?,1,NULL,NULL,0,NULL,?) "
                "ON CONFLICT(profile_id,appid,kind) DO UPDATE SET enabled=excluded.enabled,"
                "revision=revision+1,state=excluded.state,armed=1,baseline=NULL,last_observed=NULL,"
                "episode=0,mapping_revision=NULL,wish_revision=excluded.wish_revision",
                (pid, aid, kind, int(enabled), "created" if enabled else "disabled", wish_revision),
            )

    def page(self, token: str, pid: int, page: int = 1, unread: bool = False) -> dict[str, Any]:
        integer(page, 100000)
        with self.store.database.transaction() as c:
            s = self.auth._session(c, token)
            self.store._authorize(c, Actor(s.user_id, self.store._authority), pid)
            where = "e.profile_id=?" + (" AND r.event_id IS NULL" if unread else "")
            join = (
                " FROM price_events e LEFT JOIN notification_reads r ON r.event_id=e.id "
                "AND r.user_id=? "
            )
            count = c.execute(
                "SELECT count(*)" + join + "WHERE " + where, (s.user_id, pid)
            ).fetchone()[0]
            unread_count = c.execute(
                "SELECT count(*)" + join + "WHERE e.profile_id=? AND r.event_id IS NULL",
                (s.user_id, pid),
            ).fetchone()[0]
            events = [
                dict(r)
                for r in c.execute(
                    "SELECT e.*,r.read_at"
                    + join
                    + "WHERE "
                    + where
                    + " ORDER BY e.created DESC,e.id LIMIT 50 OFFSET ?",
                    (s.user_id, pid, (page - 1) * 50),
                )
            ]
            return dict(
                events=events,
                count=count,
                unread_count=unread_count,
                page_number=page,
                unread_only=unread,
            )

    def mark(self, token: str, pid: int, event: str | None, read: bool) -> None:
        if event is not None and (
            len(event) != 32 or any(c not in "0123456789abcdef" for c in event)
        ):
            raise GameMissing()
        with self.store.database.transaction(write=True) as c:
            s = self.auth._session(c, token)
            self.store._authorize(c, Actor(s.user_id, self.store._authority), pid)
            if (
                event is not None
                and not c.execute(
                    "SELECT 1 FROM price_events WHERE id=? AND profile_id=?", (event, pid)
                ).fetchone()
            ):
                raise GameMissing()
            if read:
                c.execute(
                    "INSERT INTO notification_reads SELECT id,?,? FROM price_events "
                    "WHERE profile_id=? AND (? IS NULL OR id=?) "
                    "ON CONFLICT(event_id,user_id) DO NOTHING",
                    (s.user_id, self.auth.clock(), pid, event, event),
                )
            else:
                c.execute(
                    "DELETE FROM notification_reads WHERE user_id=? AND event_id IN "
                    "(SELECT id FROM price_events WHERE profile_id=? AND (? IS NULL OR id=?))",
                    (s.user_id, pid, event, event),
                )


def prune(c: sqlite3.Connection, now: float) -> None:
    """Explicit maintenance only.90d events,30d detailed observations; no raw bodies."""
    c.execute("DELETE FROM price_events WHERE created<?", (now - 90 * 86400,))
    c.execute(
        "DELETE FROM price_observations WHERE retrieved<? AND id NOT IN "
        "(SELECT observation_id FROM price_events) AND NOT EXISTS("
        "SELECT 1 FROM price_current pc WHERE pc.observation_id=price_observations.id "
        "AND pc.retrieved>=?)",
        (now - 30 * 86400, now - 30 * 86400),
    )
    prune_history(c, now)
    c.execute(
        "DELETE FROM price_jobs WHERE state NOT IN ('pending','running') AND created<?",
        (now - 30 * 86400,),
    )
