"""Normalized shared prices with membership-first projections and conservative remapping."""

import hashlib
import json
import math
import sqlite3
from dataclasses import asdict, replace
from typing import Any

from steamcompass.auth import Auth
from steamcompass.library import GameMissing
from steamcompass.price_evidence import private_steam_quotes
from steamcompass.pricing import (
    FRESH_SECONDS,
    OBSERVED_POPULATION,
    PRIVATE_STEAM_POPULATION,
    Mapping,
    Money,
    Offer,
    Prices,
    gid,
    safe_link,
)
from steamcompass.records import ValidationError, integer, text
from steamcompass.repository import Actor, Store
from steamcompass.tracking import COMBINED, DIRECT
from steamcompass.wishlist import MEMBER


def write_mapping(c: sqlite3.Connection, m: Mapping) -> None:
    integer(m.appid, 2**32 - 1)
    if m.uuid is not None:
        gid(m.uuid)
    if m.state not in ("found", "not_found", "unsupported", "ambiguous", "invalid"):
        raise ValidationError("invalid price mapping state")
    prior = c.execute("SELECT * FROM price_mappings WHERE appid=?", (m.appid,)).fetchone()
    if prior and prior["observed"] > m.observed:
        return
    if prior and prior["uuid"] is not None and m.uuid != prior["uuid"]:
        # Persist ambiguity, retain old identity and prevent any reuse of its history/rules.
        c.execute(
            "UPDATE price_mappings SET state='ambiguous',revision=revision+1,observed=? "
            "WHERE appid=?",
            (m.observed, m.appid),
        )
        return
    if prior and prior["state"] == "ambiguous":
        return  # explicit operator requalification needed, not a later silent lookup
    if prior and prior["observed"] == m.observed:
        if (prior["uuid"], prior["state"]) != (m.uuid, m.state):
            c.execute(
                "UPDATE price_mappings SET state='ambiguous',revision=revision+1 WHERE appid=?",
                (m.appid,),
            )
        return
    c.execute(
        "INSERT INTO price_mappings VALUES(?,?,?,?,?,?,1) "
        "ON CONFLICT(appid) DO UPDATE SET uuid=excluded.uuid,state=excluded.state,"
        "app_type=excluded.app_type,source=excluded.source,observed=excluded.observed",
        (m.appid, m.uuid, m.state, m.app_type, m.source, m.observed),
    )


def observation_id(aid: int, revision: int, o: Offer) -> str:
    # Identity includes exact normalized evidence, never a user/profile or secret.
    values = asdict(o)
    values.pop("retrieved")
    return hashlib.sha256(json.dumps([aid, revision, values], sort_keys=True).encode()).hexdigest()


def persist_prices(
    c: sqlite3.Connection,
    aid: int,
    p: Prices,
    retrieved: float,
    *,
    include_provider_lows: bool = True,
) -> None:
    text(p.population, 256)
    if (
        p.coverage not in ("observed-series", "complete-population")
        or (
            p.as_of is not None
            and (
                type(p.as_of) not in (float, int)
                or not math.isfinite(p.as_of)
                or p.as_of > retrieved
            )
        )
        or (
            p.coverage == "complete-population"
            and (
                p.as_of is None
                or p.population == OBSERVED_POPULATION
                or any(o.observed > p.as_of for o in p.offers)
            )
        )
    ):
        raise ValidationError("invalid or unqualified population contract")
    m = c.execute("SELECT * FROM price_mappings WHERE appid=? AND state='found'", (aid,)).fetchone()
    if not m or m["uuid"] != p.uuid:
        raise ValidationError("pricing identity is not established")
    prior_health = c.execute(
        "SELECT last_success FROM price_health WHERE appid=?", (aid,)
    ).fetchone()
    if prior_health and prior_health[0] is not None:
        if prior_health[0] > retrieved:
            return
        if prior_health[0] == retrieved:
            previous = {
                r[0]
                for r in c.execute(
                    "SELECT observation_id FROM price_current WHERE appid=? AND mapping_revision=?",
                    (aid, m["revision"]),
                )
            }
            incoming = {observation_id(aid, m["revision"], o) for o in p.offers}
            scope = c.execute(
                "SELECT coverage,population,as_of FROM price_retrieval_scope WHERE appid=?", (aid,)
            ).fetchone()
            if scope and tuple(scope) != (p.coverage, p.population, p.as_of):
                raise ValidationError("conflicting equal-time population contract")
            if previous != incoming:
                raise ValidationError("conflicting equal-time price retrieval")
            return
    for o in p.offers:
        if o.uuid != m["uuid"] or o.country != "US" or o.price.currency != "USD":
            raise ValidationError("offer scope mismatch")
        safe_link(o.url)
        existing = c.execute(
            "SELECT * FROM price_observations WHERE appid=? AND mapping_revision=? "
            "AND shop=? AND observed=? AND url=? AND voucher IS ?",
            (aid, m["revision"], o.shop, o.observed, o.url, o.voucher),
        ).fetchone()
        if existing and observation_id(aid, m["revision"], row_offer(existing)) != observation_id(
            aid, m["revision"], o
        ):
            raise ValidationError("conflicting equal-time price evidence")
    c.execute(
        "DELETE FROM price_current WHERE appid=? AND mapping_revision=?", (aid, m["revision"])
    )
    for o in p.offers:
        oid = observation_id(aid, m["revision"], o)
        c.execute(
            "INSERT INTO price_observations VALUES(" + ",".join("?" for _ in range(21)) + ") "
            "ON CONFLICT(id) DO NOTHING",
            (
                observation_id(aid, m["revision"], o),
                aid,
                m["revision"],
                o.uuid,
                o.shop,
                o.retailer,
                o.country,
                o.price.currency,
                o.price.minor,
                o.regular.minor,
                o.discount,
                o.observed,
                o.retrieved,
                o.expiry,
                o.url,
                json.dumps(o.drm),
                o.voucher,
                o.edition,
                o.activation,
                int(o.eligible_retailer),
                o.evidence,
            ),
        )
        c.execute("INSERT INTO price_current VALUES(?,?,?,?)", (aid, m["revision"], oid, retrieved))
    c.execute(
        "INSERT INTO price_retrieval_scope VALUES(?,?,?,?,?,?) ON CONFLICT(appid) "
        "DO UPDATE SET mapping_revision=excluded.mapping_revision,retrieved=excluded.retrieved,"
        "coverage=excluded.coverage,population=excluded.population,as_of=excluded.as_of",
        (aid, m["revision"], retrieved, p.coverage, p.population, p.as_of),
    )
    if include_provider_lows:
        # Broad lows have explicit scopes and cannot be used by strict rule evaluation.
        for scope, value in [
            ("provider-all", p.all_low),
            ("provider-year", p.year_low),
            ("provider-quarter", p.quarter_low),
        ]:
            c.execute(
                "INSERT INTO price_lows VALUES(?,?,?,?,'USD','US',NULL,?) "
                "ON CONFLICT(appid,mapping_revision,scope) DO UPDATE SET minor=excluded.minor,"
                "observed=excluded.observed WHERE excluded.observed>price_lows.observed",
                (aid, m["revision"], scope, value.minor if value else None, retrieved),
            )
    c.execute(
        "INSERT INTO price_health VALUES(?,'complete',?,?,?) "
        "ON CONFLICT(appid) DO UPDATE SET state=excluded.state,last_attempt=excluded.last_attempt,"
        "last_success=excluded.last_success,complete_observed=excluded.complete_observed "
        "WHERE excluded.last_attempt>price_health.last_attempt",
        (aid, retrieved, retrieved, max((o.observed for o in p.offers), default=None)),
    )


def row_offer(row: sqlite3.Row) -> Offer:
    return Offer(
        row["uuid"],
        row["shop"],
        row["retailer"],
        Money(row["minor"], row["currency"]),
        Money(row["regular"], row["currency"]),
        row["discount"],
        row["observed"],
        row["retrieved"],
        row["expiry"],
        row["url"],
        tuple(json.loads(row["drm"])),
        row["voucher"],
        row["country"],
        row["edition"],
        row["activation"],
        bool(row["eligible"]),
        row["evidence"],
    )


def projection(c: sqlite3.Connection, pid: int, aid: int, now: float) -> dict[str, Any]:
    # Callers authorize the profile inside the same transaction first, including count/search.
    w = c.execute(
        "SELECT * FROM wishlist w WHERE profile_id=? AND appid=? AND " + MEMBER, (pid, aid)
    ).fetchone()
    if not w:
        raise GameMissing()
    m = c.execute("SELECT * FROM price_mappings WHERE appid=? AND state='found'", (aid,)).fetchone()
    periods = [
        dict(r)
        for r in c.execute(
            "SELECT started,ended,origin FROM tracking_periods WHERE "
            "profile_id=? AND appid=? ORDER BY started,id",
            (pid, aid),
        )
    ]
    active_start = next((p["started"] for p in periods if p["ended"] is None), None)
    empty: dict[str, Any] = dict(
        offers=[],
        best=None,
        direct=None,
        observations=[],
        lows=[],
        health=None,
        refresh_state="unavailable",
        local_low=None,
        lifetime_low=None,
        direct_lifetime_low=None,
        tracking_best=None,
        active_start=active_start,
        tracking_start=periods[0]["started"] if periods else None,
        periods=periods,
        population=None,
        private_quote=None,
        private_scope=False,
        provider_history=[],
        refresh_health=[],
    )
    if not m:
        return empty
    rows = c.execute(
        "SELECT o.* FROM price_observations o WHERE appid=? AND mapping_revision=? "
        "AND EXISTS(SELECT 1 FROM tracking_periods t WHERE t.profile_id=? AND t.appid=o.appid "
        "AND t.started<=o.observed AND (t.ended IS NULL OR t.ended>o.observed)) "
        "ORDER BY observed DESC,id LIMIT 500",
        (aid, m["revision"], pid),
    ).fetchall()
    health = c.execute("SELECT * FROM price_health WHERE appid=?", (aid,)).fetchone()
    # Only the latest complete retrieval is current. Older retained observations remain history.
    current = [
        dict(id=r["id"], offer=replace(row_offer(r), retrieved=r["current_retrieved"]))
        for r in c.execute(
            "SELECT o.*,pc.retrieved AS current_retrieved FROM price_current pc "
            "JOIN price_observations o ON o.id=pc.observation_id WHERE pc.appid=? "
            "AND pc.mapping_revision=? ORDER BY o.shop,o.id LIMIT 500",
            (aid, m["revision"]),
        )
    ]
    eligible = [r for r in current if r["offer"].qualifies(now)]
    best = min(
        eligible, key=lambda r: (r["offer"].price.minor, r["offer"].shop, r["id"]), default=None
    )
    direct = min(
        (r for r in eligible if r["offer"].activation == "direct-steam"),
        key=lambda r: (r["offer"].price.minor, r["id"]),
        default=None,
    )
    lifetime = c.execute(
        "SELECT minor,first_retrieved,observed,scope FROM tracking_lows "
        "WHERE profile_id=? AND appid=? AND mapping_revision=? AND scope=?",
        (pid, aid, m["revision"], COMBINED),
    ).fetchone()
    direct_lifetime = c.execute(
        "SELECT minor,first_retrieved,observed,scope FROM tracking_lows "
        "WHERE profile_id=? AND appid=? AND mapping_revision=? AND scope=?",
        (pid, aid, m["revision"], DIRECT),
    ).fetchone()
    population = c.execute(
        "SELECT * FROM price_retrieval_scope WHERE appid=? AND mapping_revision=?",
        (aid, m["revision"]),
    ).fetchone()
    # Preserve retained evidence while making a failed or aged refresh visible.
    state = "fresh" if best and health and health["state"] == "complete" else "unavailable"
    if (
        health
        and health["last_success"] is not None
        and (
            health["state"] != "complete"
            or not 0 <= now - health["last_success"] <= FRESH_SECONDS
            or (not best and any(r["offer"].qualifies(r["offer"].retrieved) for r in current))
        )
    ):
        state = "stale"
    private_scope = population is not None and population["population"] == PRIVATE_STEAM_POPULATION
    private_quote = private_steam_quotes(c, pid, (aid,), now).get(aid) if private_scope else None
    if private_quote is not None and private_quote.state == "stale":
        state = "stale"
    return dict(
        refresh_state=state,
        private_quote=private_quote,
        private_scope=private_scope,
        periods=periods,
        active_start=active_start,
        tracking_start=periods[0]["started"] if periods else None,
        population=dict(population) if population else None,
        direct_lifetime_low=dict(direct_lifetime) if direct_lifetime else None,
        tracking_best=min(
            (
                r
                for r in eligible
                if active_start is not None and r["offer"].observed >= active_start
            ),
            key=lambda r: (r["offer"].price.minor, r["id"]),
            default=None,
        ),
        provider_history=[
            dict(r)
            for r in c.execute(
                "SELECT h.kind,h.scope,h.shop,h.observed,h.minor,h.currency,h.country,"
                "hc.retrieved AS retrieved "
                "FROM pricing_history_current hc JOIN pricing_history h ON h.id=hc.record_id "
                "WHERE hc.appid=? AND hc.mapping_revision=? "
                "ORDER BY hc.retrieved DESC,h.observed DESC,h.id LIMIT 100",
                (aid, m["revision"]),
            )
        ],
        refresh_health=[
            dict(r)
            for r in c.execute(
                "SELECT kind,state,last_attempt,last_success,records FROM pricing_refresh_health "
                "WHERE appid=? ORDER BY kind",
                (aid,),
            )
        ],
        lifetime_low=dict(lifetime) if lifetime else None,
        offers=current,
        best=best,
        direct=direct,
        observations=[dict(id=r["id"], offer=row_offer(r)) for r in rows],
        lows=[
            dict(r)
            for r in c.execute(
                "SELECT * FROM price_lows WHERE appid=? AND mapping_revision=? ORDER BY scope",
                (aid, m["revision"]),
            )
        ],
        health=dict(health) if health else None,
        local_low=min(
            (r["minor"] for r in rows if row_offer(r).qualifies(r["retrieved"])), default=None
        ),
    )


def detail(store: Store, auth: Auth, token: str, pid: int, aid: int) -> dict[str, Any]:
    with store.database.transaction() as c:
        s = auth._session(c, token)
        store._authorize(c, Actor(s.user_id, store._authority), pid)
        return projection(c, pid, aid, auth.clock())
