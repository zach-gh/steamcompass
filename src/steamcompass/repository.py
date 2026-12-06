"""Trusted operator provisioning and deny-by-default personal repository boundaries.

There is no authentication here. Only future verified authentication or trusted host
code may mint actors. Never bind trusted_actor/host_operator to a network endpoint.
"""

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import astuple, dataclass
from typing import Protocol

from steamcompass.database import Database
from steamcompass.evidence import write_game, write_library
from steamcompass.qualification_reader import QualificationReader
from steamcompass.records import (
    Consent,
    Game,
    LibraryEntry,
    LibraryObservation,
    Profile,
    Role,
    User,
    ValidationError,
    integer,
    steamid,
    text,
)


class AccessDenied(Exception):
    def __init__(self) -> None:
        super().__init__("profile access denied")


class CredentialAvailability(Protocol):
    """Local presence check only; no discovery, secret material or provider traffic."""

    def available(self, profile_id: int, scope: str) -> bool: ...


@dataclass(frozen=True)
class Actor:
    user_id: int
    _authority: object


def _user(row: sqlite3.Row) -> User:
    return User(int(row["id"]), str(row["username"]), Role(row["role"]), bool(row["enabled"]))


class Store:
    def __init__(
        self, database: Database, *, _qualification: QualificationReader | None = None
    ) -> None:
        if _qualification is not None:
            _qualification.check(database.path)
        self._qualification = _qualification
        self.database = database
        self._authority = object()

    def trusted_actor(self, user_id: int) -> Actor:
        """Internal identity resolution, NOT login or proof supplied by a caller."""
        integer(user_id)
        actor = Actor(user_id, self._authority)
        with self.database.transaction() as connection:
            self._identity(connection, actor)
        return actor

    def host_operator(self) -> "HostRepository":
        return HostRepository(self.database)

    def personal(self, actor: Actor) -> "ProfileRepository":
        return ProfileRepository(self, actor)

    def _identity(self, connection: sqlite3.Connection, actor: Actor) -> User:
        if not isinstance(actor, Actor) or actor._authority is not self._authority:
            raise AccessDenied()
        if connection.execute("SELECT maintenance FROM operation_state").fetchone()[0]:
            raise AccessDenied()
        row = connection.execute(
            "SELECT * FROM app_users WHERE id=? AND enabled=1", (actor.user_id,)
        ).fetchone()
        if row is None:
            raise AccessDenied()
        return _user(row)

    def _authorize(self, connection: sqlite3.Connection, actor: Actor, profile_id: int) -> None:
        integer(profile_id)
        user = self._identity(connection, actor)
        if (
            connection.execute("SELECT id FROM steam_profiles WHERE id=?", (profile_id,)).fetchone()
            is None
        ):
            raise AccessDenied()
        if (
            user.role != Role.ADMIN
            and connection.execute(
                "SELECT 1 FROM profile_assignments WHERE user_id=? AND profile_id=?",
                (user.id, profile_id),
            ).fetchone()
            is None
        ):
            raise AccessDenied()


class HostRepository:
    """Trusted host provisioning only. Future admin web services must check roles first."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def create_user(self, username: str, role: Role = Role.STANDARD) -> User:
        text(username, 64)
        username = username.casefold()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", username) or not isinstance(role, Role):
            raise ValidationError("invalid user identity or role")
        with self._database.transaction(write=True) as connection:
            cursor = connection.execute(
                "INSERT INTO app_users(username, role, enabled) VALUES (?, ?, 1)",
                (username, role.value),
            )
            assert cursor.lastrowid is not None
            return User(cursor.lastrowid, username, role, True)

    def user(self, user_id: int) -> User | None:
        integer(user_id)
        with self._database.transaction() as connection:
            row = connection.execute("SELECT * FROM app_users WHERE id=?", (user_id,)).fetchone()
            return _user(row) if row is not None else None

    def set_enabled(self, user_id: int, enabled: bool) -> None:
        integer(user_id)
        if type(enabled) is not bool:
            raise ValidationError("invalid enabled state")
        with self._database.transaction(write=True) as connection:
            connection.execute("UPDATE app_users SET enabled=? WHERE id=?", (int(enabled), user_id))

    def create_profile(self, steam_id: str, consent: Consent) -> Profile:
        steamid(steam_id)
        if consent.status != "granted":
            raise ValidationError("initial owner consent required")
        with self._database.transaction(write=True) as connection:
            cursor = connection.execute(
                "INSERT INTO steam_profiles(steamid) VALUES (?)", (steam_id,)
            )
            assert cursor.lastrowid is not None
            profile = Profile(cursor.lastrowid, steam_id)
            self._consent(connection, profile.id, consent)
            return profile

    def assign(self, user_id: int, profile_id: int) -> None:
        integer(user_id)
        integer(profile_id)
        with self._database.transaction(write=True) as connection:
            connection.execute(
                "INSERT INTO profile_assignments VALUES (?, ?) ON CONFLICT DO NOTHING",
                (user_id, profile_id),
            )

    def revoke_assignment(self, user_id: int, profile_id: int) -> None:
        integer(user_id)
        integer(profile_id)
        with self._database.transaction(write=True) as connection:
            connection.execute(
                "DELETE FROM profile_assignments WHERE user_id=? AND profile_id=?",
                (user_id, profile_id),
            )

    @staticmethod
    def _consent(connection: sqlite3.Connection, profile_id: int, consent: Consent) -> None:
        connection.execute(
            "INSERT INTO profile_consent VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(profile_id, scope) DO UPDATE SET status=excluded.status, "
            "changed_at=excluded.changed_at, notice_version=excluded.notice_version, "
            "confirmation=excluded.confirmation",
            (profile_id, *astuple(consent)),
        )

    def set_consent(self, profile_id: int, consent: Consent) -> None:
        integer(profile_id)
        with self._database.transaction(write=True) as connection:
            self._consent(connection, profile_id, consent)

    def put_games(self, games: Iterable[Game]) -> None:
        with self._database.transaction(write=True) as connection:
            for game in games:
                write_game(connection, game, "local-api", "local-api")

    def game(self, appid: int) -> Game | None:
        integer(appid, 2**32 - 1)
        with self._database.transaction() as connection:
            row = connection.execute("SELECT * FROM games WHERE appid=?", (appid,)).fetchone()
            return Game(**dict(row)) if row is not None else None


class ProfileRepository:
    def __init__(self, store: Store, actor: Actor) -> None:
        self._store = store
        self._actor = actor

    def profile(self, profile_id: int) -> Profile:
        with self._store.database.transaction() as connection:
            self._store._authorize(connection, self._actor, profile_id)
            row = connection.execute(
                "SELECT id, steamid FROM steam_profiles WHERE id=?", (profile_id,)
            ).fetchone()
            assert row is not None
            return Profile(int(row[0]), str(row[1]))

    def game(self, profile_id: int, appid: int) -> Game | None:
        """Authorized display metadata: local fields override independent public facts."""
        integer(appid, 2**32 - 1)
        with self._store.database.transaction() as c:
            self._store._authorize(c, self._actor, profile_id)
            row = c.execute(
                "SELECT g.appid,COALESCE(p.name,g.name) AS "
                "name,COALESCE(p.icon_reference,g.icon_reference) AS "
                "icon_reference,COALESCE(p.source,g.source) AS "
                "source,COALESCE(p.observed_at,g.observed_at) AS observed_at "
                "FROM games g LEFT JOIN profile_games p ON p.appid=g.appid AND "
                "p.profile_id=? WHERE g.appid=?",
                (profile_id, appid),
            ).fetchone()
            return Game(**dict(row)) if row else None

    def consent(self, profile_id: int, scope: str) -> Consent | None:
        text(scope, 64)
        with self._store.database.transaction() as connection:
            self._store._authorize(connection, self._actor, profile_id)
            row = connection.execute(
                "SELECT scope, status, changed_at, notice_version, confirmation FROM "
                "profile_consent "
                "WHERE profile_id=? AND scope=?",
                (profile_id, scope),
            ).fetchone()
            return Consent(**dict(row)) if row is not None else None

    def sync_prerequisites(
        self,
        profile_id: int,
        scope: str,
        *,
        configured: bool = False,
        credentials: CredentialAvailability | None = None,
    ) -> bool:
        """Foundation check, never a reusable sync permission or provider enablement grant."""
        text(scope, 64)
        with self._store.database.transaction() as connection:
            self._store._authorize(connection, self._actor, profile_id)
            row = connection.execute(
                "SELECT scope, status, changed_at, notice_version, confirmation "
                "FROM profile_consent WHERE profile_id=? AND scope=?",
                (profile_id, scope),
            ).fetchone()
            consent = Consent(**dict(row)) if row is not None else None
            return (
                configured is True
                and consent is not None
                and consent.status == "granted"
                and credentials is not None
                and credentials.available(profile_id, scope) is True
            )

    def count(self, profile_id: int) -> int:
        with self._store.database.transaction() as connection:
            self._store._authorize(connection, self._actor, profile_id)
            return int(
                connection.execute(
                    "SELECT count(*) FROM library WHERE profile_id=?", (profile_id,)
                ).fetchone()[0]
            )

    def library(
        self, profile_id: int, *, after_appid: int = 0, limit: int = 50
    ) -> list[LibraryEntry]:
        integer(after_appid, 2**32 - 1, minimum=0)
        integer(limit, 100)
        with self._store.database.transaction() as connection:
            self._store._authorize(connection, self._actor, profile_id)
            rows = connection.execute(
                "SELECT l.*, a.note FROM library l LEFT JOIN annotations a "
                "ON a.profile_id=l.profile_id AND a.appid=l.appid "
                "WHERE l.profile_id=? AND l.appid>? ORDER BY l.appid LIMIT ?",
                (profile_id, after_appid, limit),
            ).fetchall()
            results = []
            for row in rows:
                values = dict(row)
                values.pop("profile_id")
                note = values.pop("note")
                results.append(LibraryEntry(LibraryObservation(**values), note))
            return results

    def put_library(self, profile_id: int, observations: Iterable[LibraryObservation]) -> None:
        with self._store.database.transaction(write=True) as connection:
            self._store._authorize(connection, self._actor, profile_id)
            for observation in observations:
                write_library(
                    connection, profile_id, observation, "local-api", observation.snapshot_reference
                )

    def annotate(self, profile_id: int, appid: int, note: str) -> None:
        integer(appid, 2**32 - 1)
        text(note, 4096, allow_empty=True)
        with self._store.database.transaction(write=True) as connection:
            self._store._authorize(connection, self._actor, profile_id)
            connection.execute(
                "INSERT INTO annotations VALUES (?, ?, ?) ON CONFLICT(profile_id, "
                "appid) DO UPDATE SET note=excluded.note",
                (profile_id, appid, note),
            )
