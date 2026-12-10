"""Normalized retailer identity and broad historical evidence; no strict scope promotion.

Retailer discovery/map agreement proves only a provider-reported direct-store identity.
It grants no third-party eligibility, offer edition or activation qualification.
"""

import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass
from typing import Any, Literal

from steamcompass.pricing import (
    FRESH_SECONDS,
    PRIVATE_STEAM_POPULATION,
    Historical,
    Money,
    gid,
    retailers,
)
from steamcompass.records import ValidationError, integer, text

RETAILER_FRESH = 7 * 86400
HISTORY_KINDS = ("history_low", "store_low", "history")


@dataclass(frozen=True)
class PrivateSteamQuote:
    price: Money | None
    refreshed: float
    state: Literal["current", "stale", "unavailable"]


def private_steam_quotes(
    c: sqlite3.Connection, appids: tuple[int, ...], now: float
) -> dict[int, PrivateSteamQuote]:
    """Read display-only quotes for an already authorized page of Wishlist AppIDs."""
    if not appids:
        return {}
    placeholders = ",".join("?" for _ in appids)
    rows = c.execute(
        "SELECT s.appid,s.retrieved,h.state,h.last_success,o.minor,o.observed "
        "FROM price_retrieval_scope s "
        "JOIN price_mappings m ON m.appid=s.appid AND m.revision=s.mapping_revision "
        "AND m.state='found' "
        "LEFT JOIN price_health h ON h.appid=s.appid "
        "LEFT JOIN price_current pc ON pc.appid=s.appid AND pc.mapping_revision=s.mapping_revision "
        "AND pc.retrieved=s.retrieved "
        "LEFT JOIN price_observations o ON o.id=pc.observation_id AND o.shop=61 "
        "AND lower(o.retailer)='steam' AND o.country='US' AND o.currency='USD' "
        "AND o.voucher IS NULL AND (o.expiry IS NULL OR o.expiry>?) "
        f"WHERE s.population=? AND s.appid IN ({placeholders})",
        (now, PRIVATE_STEAM_POPULATION, *appids),
    )
    quotes: dict[int, PrivateSteamQuote] = {}
    for row in rows:
        aid, refreshed, state, last_success, minor, observed = row
        if (
            state != "complete"
            or last_success != refreshed
            or not (0 <= now - refreshed <= FRESH_SECONDS)
        ):
            quotes[aid] = PrivateSteamQuote(None, refreshed, "stale")
            continue
        previous = quotes.get(aid)
        if minor is not None and 0 <= now - observed <= FRESH_SECONDS:
            if previous is None or previous.price is None or minor < previous.price.minor:
                quotes[aid] = PrivateSteamQuote(Money(minor), refreshed, "current")
        elif previous is None:
            quotes[aid] = PrivateSteamQuote(
                None, refreshed, "stale" if minor is not None else "unavailable"
            )
        elif minor is not None and previous.state == "unavailable":
            quotes[aid] = PrivateSteamQuote(None, refreshed, "stale")
    return quotes


def persist_retailers(c: sqlite3.Connection, kind: str, raw: Any, retrieved: float) -> None:
    if kind == "shops":
        parsed = retailers(raw)
        normalized = [(r.id, r.name) for r in parsed]
    elif kind == "shop_map":
        if not isinstance(raw, list) or len(raw) > 1000:
            raise ValidationError("invalid retailer map")
        try:
            normalized = [(integer(r["id"], 2**31 - 1), text(r["title"], 128)) for r in raw]
        except (KeyError, TypeError):
            raise ValidationError("invalid retailer map") from None
    else:
        raise ValidationError("invalid retailer evidence kind")
    if len({r[0] for r in normalized}) != len(normalized):
        raise ValidationError("duplicate retailer map identity")
    encoded = json.dumps(sorted(normalized))
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    prior = c.execute("SELECT * FROM pricing_retailer_heads WHERE kind=?", (kind,)).fetchone()
    if prior and prior["observed"] >= retrieved:
        if prior["observed"] == retrieved and prior["digest"] != digest:
            raise ValidationError("conflicting equal-time retailer evidence")
        return
    if kind == "shops":
        c.execute("UPDATE pricing_retailers SET active=0,classification='provider-listed'")
        c.executemany(
            "INSERT INTO pricing_retailers VALUES('US',?,?,1,'provider-listed',?) "
            "ON CONFLICT(country,shop) DO UPDATE SET name=excluded.name,active=1,"
            "classification='provider-listed',observed=excluded.observed",
            [(shop, name, retrieved) for shop, name in normalized],
        )
    else:
        c.execute("DELETE FROM pricing_shop_map")
        c.executemany(
            "INSERT INTO pricing_shop_map VALUES(?,?,?)",
            [(shop, name, retrieved) for shop, name in normalized],
        )
    c.execute(
        "INSERT INTO pricing_retailer_heads VALUES(?,?,?,'complete',?) ON CONFLICT(kind) "
        "DO UPDATE SET observed=excluded.observed,digest=excluded.digest,state='complete',"
        "last_attempt=excluded.last_attempt",
        (kind, retrieved, digest, retrieved),
    )
    c.execute("UPDATE pricing_retailers SET classification='provider-listed'")
    candidates = c.execute(
        "SELECT r.shop FROM pricing_retailers r JOIN pricing_shop_map m ON m.shop=r.shop "
        "WHERE r.active=1 AND lower(r.name)='steam' AND lower(m.name)='steam' "
        "AND r.observed>=? AND m.observed>=?",
        (retrieved - RETAILER_FRESH, retrieved - RETAILER_FRESH),
    ).fetchall()
    # Duplicate names in either source make the direct identity ambiguous.
    if len(candidates) == 1 and all(
        c.execute(query).fetchone()[0] == 1
        for query in (
            "SELECT count(*) FROM pricing_retailers WHERE active=1 AND lower(name)='steam'",
            "SELECT count(*) FROM pricing_shop_map WHERE lower(name)='steam'",
        )
    ):
        c.execute(
            "UPDATE pricing_retailers SET classification='direct-steam' WHERE shop=?",
            (candidates[0][0],),
        )


def steam_shop(c: sqlite3.Connection, now: float) -> int | None:
    heads = c.execute("SELECT observed,state FROM pricing_retailer_heads").fetchall()
    if len(heads) != 2 or any(
        r["state"] != "complete" or not 0 <= now - r["observed"] <= RETAILER_FRESH for r in heads
    ):
        return None
    rows = c.execute(
        "SELECT shop FROM pricing_retailers WHERE active=1 AND classification='direct-steam'"
    ).fetchall()
    return int(rows[0][0]) if len(rows) == 1 else None


def refresh_health(
    c: sqlite3.Connection, aid: int, kind: str, state: str, now: float, records: int | None = None
) -> None:
    c.execute(
        "INSERT INTO pricing_refresh_health VALUES(?,?,?,?,?,?) ON CONFLICT(appid,kind) "
        "DO UPDATE SET state=excluded.state,last_attempt=excluded.last_attempt,"
        "last_success=coalesce(excluded.last_success,last_success),"
        "records=coalesce(excluded.records,records) WHERE excluded.last_attempt>=last_attempt",
        (aid, kind, state, now, now if state == "complete" else None, records),
    )


def persist_history(
    c: sqlite3.Connection, aid: int, uuid: str, kind: str, rows: tuple[Historical, ...], now: float
) -> None:
    gid(uuid)
    mapping = c.execute(
        "SELECT uuid,revision FROM price_mappings WHERE appid=? AND state='found'", (aid,)
    ).fetchone()
    if not mapping or mapping["uuid"] != uuid or kind not in HISTORY_KINDS:
        raise ValidationError("historical identity not established")
    revision = mapping["revision"]
    health = c.execute(
        "SELECT last_success FROM pricing_refresh_health WHERE appid=? AND kind=?", (aid, kind)
    ).fetchone()
    if health and health[0] is not None and health[0] > now:
        return
    records = []
    scope = {
        "history_low": "provider-all",
        "store_low": "provider-retailer",
        "history": "provider-history",
    }[kind]
    seen = set()
    for row in rows:
        if (
            row.uuid != uuid
            or row.scope != scope
            or row.observed is not None
            and row.observed > now
        ):
            raise ValidationError("historical scope or time mismatch")
        key = (row.shop, row.observed)
        if key in seen:
            raise ValidationError("duplicate historical identity")
        seen.add(key)
        oid = hashlib.sha256(
            json.dumps([aid, revision, kind, asdict(row)], sort_keys=True).encode()
        ).hexdigest()
        prior = c.execute(
            "SELECT minor FROM pricing_history WHERE appid=? AND mapping_revision=? AND kind=? "
            "AND shop IS ? AND observed IS ?",
            (aid, revision, kind, row.shop, row.observed),
        ).fetchone()
        if prior and prior[0] != (row.price.minor if row.price else None):
            raise ValidationError("conflicting historical observation")
        records.append((oid, row))
    if health and health[0] == now:
        previous = {
            r[0]
            for r in c.execute(
                "SELECT record_id FROM pricing_history_current WHERE appid=? "
                "AND mapping_revision=? AND kind=?",
                (aid, revision, kind),
            )
        }
        if previous != {r[0] for r in records}:
            raise ValidationError("conflicting historical retrieval")
        return
    c.execute(
        "DELETE FROM pricing_history_current WHERE appid=? AND mapping_revision=? AND kind=?",
        (aid, revision, kind),
    )
    for oid, row in records:
        c.execute(
            "INSERT INTO pricing_history VALUES(?,?,?,?,?,?,?,'USD','US',?,?) "
            "ON CONFLICT(id) DO NOTHING",
            (
                oid,
                aid,
                revision,
                kind,
                row.shop,
                row.observed,
                row.price.minor if row.price else None,
                now,
                scope,
            ),
        )
        c.execute(
            "INSERT INTO pricing_history_current VALUES(?,?,?,?,?)", (aid, revision, kind, oid, now)
        )
    refresh_health(c, aid, kind, "complete", now, len(records))


def prune_history(c: sqlite3.Connection, now: float) -> int:
    # Proposed synthetic retention; no raw responses and no strict historical summary inferred.
    cutoff = now - 30 * 86400
    return c.execute(
        "DELETE FROM pricing_history WHERE retrieved<? AND NOT EXISTS(SELECT 1 "
        "FROM pricing_history_current hc WHERE hc.record_id=pricing_history.id "
        "AND hc.retrieved>=?)",
        (cutoff, cutoff),
    ).rowcount
