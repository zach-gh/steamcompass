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

MIGRATIONS = (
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
