"""Field-level updates within the caller's existing transaction; never commit here."""

import sqlite3
from datetime import datetime
from typing import Any

from steamcompass.engine_models import METRICS
from steamcompass.records import Game, LibraryObservation


def _field(
    connection: sqlite3.Connection,
    table: str,
    ids: tuple[int, ...],
    field: str,
    value: Any,
    observed: float,
    source: str,
    scope: str,
    reference: str,
) -> bool:
    # Identifiers are exclusively internal constants, never supplied by files/providers.
    evidence = {
        "games": "game_evidence",
        "library": "library_evidence",
        "profile_games": "profile_game_evidence",
    }[table]
    predicate = "appid=?" if table == "games" else "profile_id=? AND appid=?"
    columns = "appid" if table == "games" else "profile_id,appid"
    joined_predicate = predicate.replace("appid", "e.appid").replace("profile_id", "e.profile_id")
    old = connection.execute(
        f"SELECT e.observed, t.{field} FROM {evidence} e JOIN {table} t USING({columns}) "
        f"WHERE {joined_predicate} AND e.field=?",
        (*ids, field),
    ).fetchone()
    if old is not None and old[0] is not None:
        if old[0] > observed:
            return True  # stale observation ignored
        if old[0] == observed:
            if old[1] != value:
                connection.execute(
                    f"UPDATE {evidence} SET conflicted=1 WHERE {predicate} AND field=?",
                    (*ids, field),
                )
                return False  # same-time conflict: first accepted value wins, visible uncertainty
            return True
    connection.execute(f"UPDATE {table} SET {field}=? WHERE {predicate}", (value, *ids))
    placeholders = ",".join("?" for _ in ids)
    connection.execute(
        f"INSERT INTO "
        f"{evidence}({columns},field,observed,source,scope,reference,uncertain,conflicted) "
        f"VALUES ({placeholders},?,?,?,?,?,0,0) ON CONFLICT({columns},field) DO UPDATE SET "
        "observed=excluded.observed,source=excluded.source,scope=excluded.scope,reference=excluded.reference,uncertain=0,conflicted=0",
        (*ids, field, observed, source, scope, reference),
    )
    return True


def write_game(c: sqlite3.Connection, game: Game, scope: str, reference: str) -> bool:
    observed = datetime.fromisoformat(game.observed_at).timestamp()
    c.execute(
        "INSERT INTO games(appid,source,observed_at) VALUES (?,?,?) ON CONFLICT DO NOTHING",
        (game.appid, game.source, game.observed_at),
    )
    valid = True
    for name in ("name", "icon_reference"):
        value = getattr(game, name)
        if value is not None:
            valid = (
                _field(
                    c, "games", (game.appid,), name, value, observed, game.source, scope, reference
                )
                and valid
            )
    old = c.execute("SELECT observed_at FROM games WHERE appid=?", (game.appid,)).fetchone()[0]
    if datetime.fromisoformat(old).timestamp() <= observed:
        c.execute(
            "UPDATE games SET source=?,observed_at=? WHERE appid=?",
            (game.source, game.observed_at, game.appid),
        )
    return valid


def write_library(
    c: sqlite3.Connection, profile: int, item: LibraryObservation, scope: str, reference: str
) -> bool:
    observed = datetime.fromisoformat(item.observed_at).timestamp()
    c.execute(
        "INSERT INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
        "VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
        (profile, item.appid, item.source, item.observed_at, reference),
    )
    valid = True
    for name in METRICS:
        value = getattr(item, name)
        if value is not None:
            valid = (
                _field(
                    c,
                    "library",
                    (profile, item.appid),
                    name,
                    value,
                    observed,
                    item.source,
                    scope,
                    reference,
                )
                and valid
            )
    old = c.execute(
        "SELECT observed_at FROM library WHERE profile_id=? AND appid=?", (profile, item.appid)
    ).fetchone()[0]
    if datetime.fromisoformat(old).timestamp() <= observed:
        c.execute(
            "UPDATE library SET source=?,observed_at=?,snapshot_reference=? WHERE "
            "profile_id=? AND appid=?",
            (item.source, item.observed_at, reference, profile, item.appid),
        )
    return valid


def write_profile_game(
    c: sqlite3.Connection, profile: int, game: Game, scope: str, reference: str
) -> bool:
    """Profile responses establish identity only globally; metadata/provenance stays local."""
    c.execute(
        "INSERT INTO games(appid,source,observed_at) VALUES "
        "(?,'identity','1970-01-01T00:00:00+00:00') ON CONFLICT DO NOTHING",
        (game.appid,),
    )
    c.execute(
        "INSERT INTO profile_games(profile_id,appid,source,observed_at) VALUES "
        "(?,?,?,?) ON CONFLICT DO NOTHING",
        (profile, game.appid, game.source, game.observed_at),
    )
    observed = datetime.fromisoformat(game.observed_at).timestamp()
    valid = True
    for name in ("name", "icon_reference"):
        value = getattr(game, name)
        if value is not None:
            valid = (
                _field(
                    c,
                    "profile_games",
                    (profile, game.appid),
                    name,
                    value,
                    observed,
                    game.source,
                    scope,
                    reference,
                )
                and valid
            )
    old = c.execute(
        "SELECT observed_at FROM profile_games WHERE profile_id=? AND appid=?",
        (profile, game.appid),
    ).fetchone()[0]
    if datetime.fromisoformat(old).timestamp() <= observed:
        c.execute(
            "UPDATE profile_games SET source=?,observed_at=? WHERE profile_id=? AND appid=?",
            (game.source, game.observed_at, profile, game.appid),
        )
    return valid
