"""Durable target-condition witnesses: uncertainty never opens the armed latch."""

import hashlib
import json
import sqlite3
from typing import Any

from steamcompass.pricing import Offer


def identity(o: Offer) -> str:
    return hashlib.sha256(
        json.dumps(
            [
                o.uuid,
                o.shop,
                o.url,
                o.country,
                o.price.currency,
                o.edition,
                o.activation,
                o.eligible_retailer,
                o.evidence,
                o.voucher,
            ]
        ).encode()
    ).hexdigest()


def transition(
    c: sqlite3.Connection,
    pid: int,
    aid: int,
    rule: sqlite3.Row,
    target: int,
    current: list[dict[str, Any]],
    best: dict[str, Any] | None,
    population: dict[str, Any] | None,
    now: float,
) -> tuple[str, int, float | None, bool]:
    """Return state/latch/observation watermark/trigger; caller commits event atomically.

    Default contract is independent observed series, not complete market coverage.
    Missing series remain unresolved. Only a newer exact-series repricing, explicit
    recorded expiry, or qualified same-population as-of snapshot can end a witness.
    """
    watermark = rule["last_observed"]
    armed = rule["armed"]
    key = (pid, aid, rule["revision"])
    scope = population["population"] if population else "legacy-observed-series"
    context = c.execute(
        "SELECT * FROM target_context WHERE profile_id=? AND appid=?", (pid, aid)
    ).fetchone()
    if context and context["rule_revision"] == rule["revision"] and context["population"] != scope:
        return "suppressed", armed, watermark, False
    if not context or context["rule_revision"] != rule["revision"]:
        c.execute("DELETE FROM target_witnesses WHERE profile_id=? AND appid=?", (pid, aid))
        c.execute(
            "INSERT INTO target_context VALUES(?,?,?,?) ON "
            "CONFLICT(profile_id,appid) DO UPDATE SET "
            "rule_revision=excluded.rule_revision,population=excluded.population",
            (*key, scope),
        )
    qualifying = [r for r in current if r["offer"].qualifies(now)]
    lows = [r for r in qualifying if r["offer"].price.minor <= target]
    trigger = bool(
        armed
        and best
        and best["offer"].price.minor <= target
        and (watermark is None or best["offer"].observed > watermark)
    )
    if trigger:
        armed = 0
    if not armed:
        for r in lows:
            o = r["offer"]
            # After a proven end, an older observation cannot resurrect the old episode.
            if watermark is not None and rule["armed"] and o.observed <= watermark:
                continue
            c.execute(
                "INSERT INTO target_witnesses VALUES(?,?,?,?,?,?,NULL) "
                "ON CONFLICT(profile_id,appid,rule_revision,identity) DO UPDATE SET "
                "observed=excluded.observed,expiry=excluded.expiry,ended=NULL "
                "WHERE excluded.observed>=observed "
                "AND (ended IS NULL OR excluded.observed>ended)",
                (*key, identity(o), o.observed, o.expiry),
            )
        if lows:
            watermark = max(
                [r["offer"].observed for r in lows] + ([] if watermark is None else [watermark])
            )
            return "triggered" if trigger else "continuing", armed, watermark, trigger
    witnesses = c.execute(
        "SELECT * FROM target_witnesses WHERE profile_id=? AND appid=? "
        "AND rule_revision=? AND ended IS NULL",
        key,
    ).fetchall()
    complete = bool(
        population
        and population["coverage"] == "complete-population"
        and population["as_of"] is not None
        and population["as_of"] <= now
    )
    uncertain = any(
        not r["offer"].qualifies(now)
        and not (r["offer"].expiry is not None and r["offer"].expiry <= now)
        for r in current
    )
    endings = []
    for witness in witnesses:
        ending = None
        same = next(
            (r["offer"] for r in qualifying if identity(r["offer"]) == witness["identity"]), None
        )
        if same and same.price.minor > target and same.observed > witness["observed"]:
            ending = same.observed
        elif witness["expiry"] is not None and witness["expiry"] <= now:
            ending = witness["expiry"]
        elif (
            complete
            and not uncertain
            and population is not None
            and population["as_of"] > max(witness["observed"], watermark or 0)
        ):
            ending = population["as_of"]
        if ending is not None:
            endings.append(ending)
            c.execute(
                "UPDATE target_witnesses SET ended=? WHERE profile_id=? "
                "AND appid=? AND rule_revision=? AND identity=?",
                (ending, *key, witness["identity"]),
            )
    unresolved = c.execute(
        "SELECT 1 FROM target_witnesses WHERE profile_id=? AND appid=? "
        "AND rule_revision=? AND ended IS NULL LIMIT 1",
        key,
    ).fetchone()
    if not endings:
        previous_end = c.execute(
            "SELECT max(ended) FROM target_witnesses WHERE profile_id=? "
            "AND appid=? AND rule_revision=?",
            key,
        ).fetchone()[0]
        if previous_end is not None and (watermark is None or previous_end > watermark):
            endings.append(previous_end)
    if not armed and not unresolved and not uncertain and endings:
        watermark = max(endings + ([] if watermark is None else [watermark]))
        return "rearmed", 1, watermark, False
    if not armed:
        return "suppressed", 0, watermark, False
    return "armed" if best else "suppressed", armed, watermark, False
