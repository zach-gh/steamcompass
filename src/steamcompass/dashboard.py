"""Bounded browser projections under one persisted session/profile authorization snapshot."""

import sqlite3
from dataclasses import astuple
from datetime import UTC, datetime
from typing import Any

from steamcompass.alerts import unread_total
from steamcompass.auth import Auth
from steamcompass.library import NAME
from steamcompass.records import Consent, steamid
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.wishlist import MEMBER


def create_local_profile(c: sqlite3.Connection, sid: str, confirmed: bool, now: float) -> int:
    steamid(sid)
    if not confirmed:
        raise AccessDenied()
    consent = Consent(
        "local.profile",
        "granted",
        datetime.fromtimestamp(now, UTC).isoformat(),
        "privacy-v1",
        "owner-confirmed-browser",
    )
    cursor = c.execute("INSERT INTO steam_profiles(steamid) VALUES(?)", (sid,))
    assert cursor.lastrowid is not None
    c.execute(
        "INSERT INTO profile_consent VALUES(?,?,?,?,?,?)", (cursor.lastrowid, *astuple(consent))
    )
    return cursor.lastrowid


def observation(value: str | None, now: float) -> tuple[str, str]:
    if not value:
        return "Unknown", "No observation recorded"
    try:
        stamp = datetime.fromisoformat(value)
        age = now - stamp.timestamp()
        if stamp.tzinfo is None or stamp.year <= 1970 or age < 0:
            return "Unknown", "Observation time uncertain"
        return ("Stale" if age > 7 * 86400 else "Available"), stamp.strftime("%d %b %Y · %H:%M UTC")
    except (ValueError, OverflowError, OSError):
        return "Unknown", "Observation time uncertain"


def overview_data(store: Store, auth: Auth, token: str, selected: str | None) -> dict[str, Any]:
    with store.database.transaction() as c:
        session = auth._session(c, token)
        actor = Actor(session.user_id, store._authority)
        profiles = [
            r[0]
            for r in c.execute(
                "SELECT p.id FROM steam_profiles p WHERE ?='admin' OR EXISTS(SELECT 1 FROM "
                "profile_assignments a WHERE a.profile_id=p.id AND a.user_id=?) "
                "ORDER BY p.id LIMIT 100",
                (session.role, session.user_id),
            )
        ]
        if selected is not None and (
            not selected.isascii() or not selected.isdecimal() or len(selected) > 10
        ):
            raise AccessDenied()
        pid = int(selected) if selected else (profiles[0] if profiles else None)
        data: dict[str, Any] = {
            "s": session,
            "profiles": profiles,
            "pid": pid,
            "games": [],
            "count": 0,
            "known": 0,
            "recorded": 0,
            "recent_known": 0,
            "confirmed": 0,
            "freshness": "Empty",
            "observed": "No observation recorded",
            "retrieval": "Never recorded",
            "complete_inventory": "Not established",
            "provider_outcome": "Unavailable",
            "scopes": [],
            "enrichment_health": [],
            "community_health": None,
            "local_consent": "Not recorded",
        }
        data["onboarding"] = bool(c.execute("SELECT onboarding FROM auth_state").fetchone()[0])
        if pid is None:
            return data
        store._authorize(c, actor, pid)
        from steamcompass.backlog import statistics

        data["backlog_stats"] = statistics(c, pid)
        # This is the user's queue order, independent of Discover compatibility scoring.
        next_game = c.execute(
            "SELECT b.appid,b.status,b.priority," + NAME + " AS name FROM backlog b "
            "JOIN library l USING(profile_id,appid) JOIN games g ON g.appid=l.appid "
            "LEFT JOIN profile_games pg ON pg.profile_id=l.profile_id AND pg.appid=l.appid "
            "WHERE b.profile_id=? AND b.excluded=0 AND b.status IN ('in-progress','unstarted') "
            "ORDER BY b.priority DESC,(b.status='in-progress') DESC,b.appid LIMIT 1",
            (pid,),
        ).fetchone()
        data["signals"] = {
            "next_game": dict(next_game) if next_game else None,
            "unread": unread_total(c, session.user_id, pid),
            "wishlist": c.execute(
                "SELECT count(*) FROM wishlist w WHERE w.profile_id=? AND " + MEMBER, (pid,)
            ).fetchone()[0],
        }
        from steamcompass.community import cache_path
        from steamcompass.proton_cache import dataset_health

        data["community_health"] = dataset_health(cache_path(store.database.path))
        consent = c.execute(
            "SELECT status FROM profile_consent WHERE profile_id=? AND scope='local.profile'",
            (pid,),
        ).fetchone()
        data["local_consent"] = str(consent[0]) if consent else "Not recorded"
        row = c.execute(
            "SELECT count(*),count(total_minutes),count(recent_minutes),"
            "coalesce(sum(CASE WHEN recent_minutes>0 THEN 1 ELSE 0 END),0),"
            "max(observed_at) FROM library WHERE profile_id=?",
            (pid,),
        ).fetchone()
        data.update(count=row[0], known=row[1], recent_known=row[2], recorded=row[3])
        if row[0]:
            data["freshness"], data["observed"] = observation(row[4], auth.clock())
        data["confirmed"] = c.execute(
            "SELECT count(DISTINCT appid) FROM memberships WHERE profile_id=? "
            "AND scope LIKE 'owned:%' AND state='present' AND conflicted=0",
            (pid,),
        ).fetchone()[0]
        data["games"] = [
            dict(r)
            for r in c.execute(
                "SELECT l.appid," + NAME + " AS name,"
                "l.total_minutes,l.recent_minutes,l.source,l.observed_at FROM library l "
                "JOIN games g USING(appid) LEFT JOIN profile_games pg "
                "ON pg.profile_id=l.profile_id AND pg.appid=l.appid "
                "WHERE l.profile_id=? ORDER BY coalesce(l.recent_minutes,-1) DESC,l.appid LIMIT 4",
                (pid,),
            )
        ]
        for game in data["games"]:
            game["source_label"] = {
                "manual": "Manual import",
                "steam": "Steam observation",
                "synthetic": "Synthetic local record",
            }.get(game["source"], "Local record")
            game["freshness"], game["observed"] = observation(game["observed_at"], auth.clock())
        data["scopes"] = [
            dict(r)
            for r in c.execute(
                "SELECT h.scope,h.outcome,h.last_attempt,h.last_success,h.last_complete,"
                "sh.observed AS inventory_observed,sh.conflicted,"
                "(SELECT count(*) FROM memberships m WHERE m.profile_id=h.profile_id AND "
                "m.scope=h.scope AND m.state='present' AND m.conflicted=0) retained_present "
                "FROM sync_health h LEFT JOIN scope_heads sh ON sh.profile_id=h.profile_id "
                "AND sh.scope=h.scope WHERE h.profile_id=? ORDER BY h.scope LIMIT 20",
                (pid,),
            )
        ]
        # These legacy summary labels must not equate a maximum observation with library currency.
        data["freshness"] = (
            "Stale"
            if row[0] and observation(row[4], auth.clock())[0] == "Stale"
            else "Mixed observations"
            if data["count"]
            else "Empty"
        )
        data["observed"] = "Per-record observation times; no whole-library freshness established"
        data["confirmed"] = 0
        data["retrieval"] = "See exact provider scope below"
        data["complete_inventory"] = "See exact owned-game scope below"
        data["enrichment_health"] = [
            dict(r)
            for r in c.execute(
                "SELECT kind,outcome,count(*) AS count,max(last_attempt) AS last_attempt "
                "FROM enrichment_health WHERE profile_id=? GROUP BY kind,outcome "
                "ORDER BY kind,outcome LIMIT 20",
                (pid,),
            )
        ]
        return data
