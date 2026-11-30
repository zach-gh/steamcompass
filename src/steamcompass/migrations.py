"""Append-only schema history: never edit statements after an applied release."""

import hashlib
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    version: int
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return hashlib.sha256(
            json.dumps(self.statements, separators=(",", ":")).encode()
        ).hexdigest()


HISTORY_SQL = """CREATE TABLE schema_history (
    version INTEGER PRIMARY KEY CHECK(version > 0),
    checksum TEXT NOT NULL CHECK(length(checksum) = 64),
    applied_at TEXT NOT NULL
) STRICT"""

MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        1,
        (
            """CREATE TABLE app_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE CHECK(length(username) BETWEEN 1 AND 64
                    AND username=lower(username) AND username NOT GLOB '*[^a-z0-9_.-]*'
                    AND substr(username,1,1) GLOB '[a-z0-9]'),
            role TEXT NOT NULL CHECK(role IN ('admin', 'standard')),
            enabled INTEGER NOT NULL CHECK(enabled IN (0, 1))
        ) STRICT""",
            """CREATE TABLE steam_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            steamid TEXT NOT NULL UNIQUE CHECK(
                length(steamid) BETWEEN 1 AND 20 AND steamid NOT GLOB '*[^0-9]*'
                AND substr(steamid, 1, 1) != '0'
                AND (length(steamid) < 20 OR steamid <= '18446744073709551615'))
        ) STRICT""",
            """CREATE TABLE profile_assignments (
            user_id INTEGER NOT NULL REFERENCES app_users(id),
            profile_id INTEGER NOT NULL REFERENCES steam_profiles(id),
            PRIMARY KEY(user_id, profile_id)
        ) STRICT""",
            """CREATE TABLE profile_consent (
            profile_id INTEGER NOT NULL REFERENCES steam_profiles(id),
            scope TEXT NOT NULL CHECK(length(scope) BETWEEN 1 AND 64),
            status TEXT NOT NULL CHECK(status IN ('granted', 'revoked')),
            changed_at TEXT NOT NULL,
            notice_version TEXT NOT NULL CHECK(length(notice_version) BETWEEN 1 AND 64),
            confirmation TEXT NOT NULL CHECK(length(confirmation) BETWEEN 1 AND 256),
            PRIMARY KEY(profile_id, scope)
        ) STRICT""",
            """CREATE TABLE games (
            appid INTEGER PRIMARY KEY CHECK(appid BETWEEN 1 AND 4294967295),
            name TEXT CHECK(name IS NULL OR length(name) BETWEEN 1 AND 256),
            icon_reference TEXT CHECK(icon_reference IS NULL OR length(icon_reference) <= 512),
            source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 64),
            observed_at TEXT NOT NULL
        ) STRICT""",
            """CREATE TABLE library (
            profile_id INTEGER NOT NULL REFERENCES steam_profiles(id),
            appid INTEGER NOT NULL REFERENCES games(appid),
            total_minutes INTEGER CHECK(total_minutes >= 0),
            recent_minutes INTEGER CHECK(recent_minutes >= 0),
            windows_minutes INTEGER CHECK(windows_minutes >= 0),
            linux_minutes INTEGER CHECK(linux_minutes >= 0),
            macos_minutes INTEGER CHECK(macos_minutes >= 0),
            deck_minutes INTEGER CHECK(deck_minutes >= 0),
            disconnected_minutes INTEGER CHECK(disconnected_minutes >= 0),
            last_played_raw INTEGER CHECK(last_played_raw >= 0),
            source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 64),
            observed_at TEXT NOT NULL,
            snapshot_reference TEXT NOT NULL CHECK(length(snapshot_reference) BETWEEN 1 AND 128),
            PRIMARY KEY(profile_id, appid)
        ) STRICT""",
            """CREATE TABLE annotations (
            profile_id INTEGER NOT NULL,
            appid INTEGER NOT NULL,
            note TEXT NOT NULL CHECK(length(note) <= 4096),
            PRIMARY KEY(profile_id, appid),
            FOREIGN KEY(profile_id, appid) REFERENCES library(profile_id, appid)
        ) STRICT""",
        ),
    ),
)

# v1 above is immutable. v2 backfills uncertain legacy provenance without inventing dates.
_METRICS = (
    "total_minutes",
    "recent_minutes",
    "windows_minutes",
    "linux_minutes",
    "macos_minutes",
    "deck_minutes",
    "disconnected_minutes",
    "last_played_raw",
)
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        2,
        (
            """CREATE TABLE game_evidence (
        appid INTEGER NOT NULL REFERENCES games(appid), field TEXT NOT NULL,
        observed REAL, source TEXT NOT NULL, scope TEXT NOT NULL, reference TEXT NOT NULL,
        uncertain INTEGER NOT NULL CHECK(uncertain IN (0,1)),
        conflicted INTEGER NOT NULL DEFAULT 0 CHECK(conflicted IN (0,1)),
        PRIMARY KEY(appid,field)
    ) STRICT""",
            """CREATE TABLE library_evidence (
        profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, field TEXT NOT NULL,
        observed REAL, source TEXT NOT NULL, scope TEXT NOT NULL, reference TEXT NOT NULL,
        uncertain INTEGER NOT NULL CHECK(uncertain IN (0,1)),
        conflicted INTEGER NOT NULL DEFAULT 0 CHECK(conflicted IN (0,1)),
        PRIMARY KEY(profile_id,appid,field),
        FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
    ) STRICT""",
            """CREATE TABLE snapshots (
        id TEXT PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES steam_profiles(id),
        scope TEXT NOT NULL, source TEXT NOT NULL, observed REAL NOT NULL,
        outcome TEXT NOT NULL, digest TEXT NOT NULL, record_count INTEGER NOT NULL,
        UNIQUE(profile_id,digest)
    ) STRICT""",
            """CREATE TABLE memberships (
        profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, scope TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('present','not_observed','local')),
        observed REAL NOT NULL, snapshot_id TEXT NOT NULL REFERENCES snapshots(id),
        PRIMARY KEY(profile_id,appid,scope),
        FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
    ) STRICT""",
            """CREATE TABLE sync_jobs (
        id TEXT PRIMARY KEY, principal INTEGER NOT NULL REFERENCES app_users(id),
        profile_id INTEGER NOT NULL REFERENCES steam_profiles(id),
        provider TEXT NOT NULL CHECK(provider='steam'),
        scope TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN
          ('pending','running','successful','partial','failed','cancelled','interrupted')),
        created REAL NOT NULL, started REAL, completed REAL, eligible REAL NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 3),
        fence INTEGER NOT NULL DEFAULT 0, lease REAL, outcome TEXT NOT NULL DEFAULT 'pending',
        execution_seconds REAL NOT NULL DEFAULT 0 CHECK(execution_seconds>=0)
    ) STRICT""",
            "CREATE UNIQUE INDEX active_sync_scope ON sync_jobs(provider,profile_id,scope) "
            "WHERE state IN ('pending','running')",
            """CREATE TABLE sync_health (
        profile_id INTEGER NOT NULL REFERENCES steam_profiles(id), scope TEXT NOT NULL,
        last_attempt REAL, last_success REAL, outcome TEXT NOT NULL,
        PRIMARY KEY(profile_id,scope)
    ) STRICT""",
            """CREATE TABLE sync_schedules (
        principal INTEGER NOT NULL REFERENCES app_users(id),
        profile_id INTEGER NOT NULL REFERENCES steam_profiles(id), scope TEXT NOT NULL,
        cadence REAL NOT NULL CHECK(cadence BETWEEN 3600 AND 604800), due REAL NOT NULL,
        PRIMARY KEY(principal,profile_id,scope)
    ) STRICT""",
            "CREATE TABLE provider_budget (provider TEXT PRIMARY KEY, "
            "next_attempt REAL NOT NULL) STRICT",
            *(
                f"INSERT INTO game_evidence(appid,field,observed,source,scope,reference,uncertain) "
                f"SELECT appid,'{field}',NULL,source,'legacy','legacy',1 "
                f"FROM games WHERE {field} IS NOT NULL"
                for field in ("name", "icon_reference")
            ),
            *(
                f"INSERT INTO library_evidence(profile_id,appid,field,observed,"
                "source,scope,reference,uncertain) "
                f"SELECT profile_id,appid,'{field}',NULL,source,'legacy',snapshot_reference,1 "
                f"FROM library WHERE {field} IS NOT NULL"
                for field in _METRICS
            ),
        ),
    ),
)
