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

# v3 preserves both published migrations. Authorization tombstones survive revocation.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        3,
        (
            """CREATE TABLE authorization_revisions (
        kind TEXT NOT NULL, principal INTEGER NOT NULL, profile_id INTEGER NOT NULL,
        scope TEXT NOT NULL, revision INTEGER NOT NULL,
        PRIMARY KEY(kind,principal,profile_id,scope)
    ) STRICT""",
            *(
                f"""CREATE TRIGGER revision_{table}_{event.lower()} AFTER {event} ON {table}
        BEGIN INSERT INTO authorization_revisions VALUES
        ('{kind}',{principal},{profile},{scope},1)
        ON CONFLICT(kind,principal,profile_id,scope)
        DO UPDATE SET revision=revision+1; END"""
                for table, kind, principal_column, profile_column, scope_column in (
                    ("app_users", "identity", "id", None, None),
                    ("profile_assignments", "assignment", "user_id", "profile_id", None),
                    ("profile_consent", "consent", None, "profile_id", "scope"),
                )
                for event in ("INSERT", "UPDATE", "DELETE")
                for prefix in ("OLD" if event == "DELETE" else "NEW",)
                for principal in (f"{prefix}.{principal_column}" if principal_column else "0",)
                for profile in (f"{prefix}.{profile_column}" if profile_column else "0",)
                for scope in (f"{prefix}.{scope_column}" if scope_column else "''",)
            ),
            "ALTER TABLE sync_jobs ADD COLUMN authorization TEXT",
            "ALTER TABLE sync_schedules ADD COLUMN authorization TEXT",
            "UPDATE sync_jobs SET state='cancelled',outcome='cancelled',lease=NULL "
            "WHERE state IN ('pending','running')",
            # Old schedules have no reconstructable authorization history. Explicitly recreate.
            "DELETE FROM sync_schedules",
            "ALTER TABLE sync_health ADD COLUMN last_complete REAL",
            "ALTER TABLE memberships ADD COLUMN conflicted INTEGER NOT NULL "
            "DEFAULT 0 CHECK(conflicted IN (0,1))",
            """CREATE TABLE snapshot_items (
        snapshot_id TEXT NOT NULL REFERENCES snapshots(id),
        appid INTEGER NOT NULL REFERENCES games(appid),
        PRIMARY KEY(snapshot_id,appid)
    ) STRICT""",
            """CREATE TABLE scope_heads (
        profile_id INTEGER NOT NULL REFERENCES steam_profiles(id), scope TEXT NOT NULL,
        observed REAL NOT NULL, snapshot_id TEXT NOT NULL REFERENCES snapshots(id),
        conflicted INTEGER NOT NULL CHECK(conflicted IN (0,1)),
        PRIMARY KEY(profile_id,scope)
    ) STRICT""",
            "INSERT INTO snapshot_items SELECT snapshot_id,appid FROM "
            "memberships WHERE state='present'",
            # v2 did not retain complete item sets: preserve the time barrier, label uncertainty.
            "INSERT INTO scope_heads SELECT profile_id,scope,observed,id,1 FROM snapshots s "
            "WHERE scope LIKE 'owned:%' AND outcome IN ('complete','valid_empty') AND id="
            "(SELECT id FROM snapshots s2 WHERE s2.profile_id=s.profile_id AND s2.scope=s.scope "
            "AND s2.outcome IN ('complete','valid_empty') ORDER BY observed DESC,id LIMIT 1)",
            "UPDATE memberships SET conflicted=1 WHERE scope LIKE 'owned:%'",
            """CREATE TABLE profile_games (
        profile_id INTEGER NOT NULL REFERENCES steam_profiles(id),
        appid INTEGER NOT NULL REFERENCES games(appid),
        name TEXT, icon_reference TEXT, source TEXT NOT NULL, observed_at TEXT NOT NULL,
        PRIMARY KEY(profile_id,appid)
    ) STRICT""",
            """CREATE TABLE profile_game_evidence (
        profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, field TEXT NOT NULL,
        observed REAL, source TEXT NOT NULL, scope TEXT NOT NULL, reference TEXT NOT NULL,
        uncertain INTEGER NOT NULL CHECK(uncertain IN (0,1)),
        conflicted INTEGER NOT NULL CHECK(conflicted IN (0,1)), PRIMARY KEY(profile_id,appid,field),
        FOREIGN KEY(profile_id,appid) REFERENCES profile_games(profile_id,appid)
    ) STRICT""",
            "INSERT INTO profile_games(profile_id,appid,source,observed_at) "
            "SELECT DISTINCT s.profile_id,g.appid,'legacy-private',g.observed_at "
            "FROM game_evidence e "
            "JOIN games g USING(appid) JOIN snapshots s ON s.id=e.reference "
            "WHERE e.scope NOT IN ('local-api','legacy')",
            *(
                f"UPDATE profile_games SET {field}=(SELECT g.{field} FROM games g "
                "JOIN game_evidence e USING(appid) "
                "JOIN snapshots s ON s.id=e.reference WHERE g.appid=profile_games.appid "
                f"AND s.profile_id=profile_games.profile_id AND e.field='{field}')"
                for field in ("name", "icon_reference")
            ),
            "INSERT INTO profile_game_evidence SELECT s.profile_id,e.* FROM game_evidence e "
            "JOIN snapshots s ON s.id=e.reference WHERE e.scope NOT IN ('local-api','legacy')",
            # Retain legacy private observations for trusted local recovery, with no reader API.
            """CREATE TABLE private_metadata_quarantine (
        appid INTEGER NOT NULL REFERENCES games(appid), field TEXT NOT NULL, value TEXT,
        observed REAL, source TEXT NOT NULL, scope TEXT NOT NULL, reference TEXT NOT NULL,
        uncertain INTEGER NOT NULL, conflicted INTEGER NOT NULL, PRIMARY KEY(appid,field)
    ) STRICT""",
            *(
                f"INSERT INTO private_metadata_quarantine SELECT e.appid,e.field,g.{field},"
                "e.observed,e.source,e.scope,e.reference,e.uncertain,e.conflicted "
                "FROM game_evidence e JOIN games g USING(appid) "
                f"WHERE e.field='{field}' AND (e.scope NOT IN ('local-api','legacy') "
                "OR e.source IN ('manual','steam'))"
                for field in ("name", "icon_reference")
            ),
            # Unattributable private legacy values cannot safely be assigned to another profile.
            *(
                f"UPDATE games SET {field}=NULL WHERE appid IN (SELECT appid FROM game_evidence "
                f"WHERE field='{field}' AND (scope NOT IN ('local-api','legacy') "
                "OR source IN ('manual','steam')))"
                for field in ("name", "icon_reference")
            ),
            "DELETE FROM game_evidence WHERE scope NOT IN ('local-api','legacy') "
            "OR source IN ('manual','steam')",
            "UPDATE games SET source='identity',observed_at='1970-01-01T00:00:00+00:00' "
            "WHERE source IN ('manual','steam')",
        ),
    ),
)

# v1–v3 are immutable. Credentials are absent for legacy identities: fail closed.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        4,
        (
            (
                "CREATE TABLE auth_state (id INTEGER PRIMARY KEY CHECK(id=1), initialized "
                "INTEGER NOT NULL CHECK(initialized IN (0,1)), onboarding INTEGER NOT NULL "
                "CHECK(onboarding IN (0,1))) STRICT"
            ),
            "INSERT INTO auth_state VALUES(1,0,0)",
            (
                "CREATE TABLE passwords (user_id INTEGER PRIMARY KEY REFERENCES "
                "app_users(id) ON DELETE CASCADE, encoded TEXT NOT NULL) STRICT"
            ),
            (
                "CREATE TABLE auth_tokens (digest TEXT PRIMARY KEY, purpose TEXT NOT NULL "
                "CHECK(purpose IN ('bootstrap','activation')), user_id INTEGER REFERENCES "
                "app_users(id) ON DELETE CASCADE, expires REAL NOT NULL) STRICT"
            ),
            (
                "CREATE TABLE sessions (digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL "
                "REFERENCES app_users(id) ON DELETE CASCADE, created REAL NOT NULL, "
                "activity REAL NOT NULL, expires REAL NOT NULL, reauthenticated REAL NOT "
                "NULL, revoked INTEGER NOT NULL CHECK(revoked IN (0,1)), csrf_digest TEXT "
                "NOT NULL) STRICT"
            ),
            ("CREATE TABLE browser_csrf (digest TEXT PRIMARY KEY, expires REAL NOT NULL) STRICT"),
            (
                "CREATE TABLE auth_throttle (bucket TEXT PRIMARY KEY, failures INTEGER NOT "
                "NULL, window REAL NOT NULL, eligible REAL NOT NULL) STRICT"
            ),
            (
                "CREATE TABLE hash_slots (slot INTEGER PRIMARY KEY CHECK(slot BETWEEN 1 AND "
                "2), lease TEXT NOT NULL, expires REAL NOT NULL) STRICT"
            ),
            (
                "CREATE TABLE security_events (id INTEGER PRIMARY KEY, occurred REAL NOT "
                "NULL, event TEXT NOT NULL CHECK(event IN "
                "('login_ok','login_failed','setup','recovery','account','password','logout'"
                "))) STRICT"
            ),
            (
                "CREATE TRIGGER session_identity_update AFTER UPDATE ON app_users BEGIN "
                "UPDATE sessions SET revoked=1 WHERE user_id=NEW.id; END"
            ),
            (
                "CREATE TRIGGER session_assignment_insert AFTER INSERT ON "
                "profile_assignments BEGIN UPDATE sessions SET revoked=1 WHERE "
                "user_id=NEW.user_id; END"
            ),
            (
                "CREATE TRIGGER session_assignment_delete AFTER DELETE ON "
                "profile_assignments BEGIN UPDATE sessions SET revoked=1 WHERE "
                "user_id=OLD.user_id; END"
            ),
            (
                "CREATE TRIGGER session_assignment_update AFTER UPDATE ON "
                "profile_assignments BEGIN UPDATE sessions SET revoked=1 WHERE user_id IN "
                "(NEW.user_id,OLD.user_id); END"
            ),
            (
                "CREATE TRIGGER session_password_update AFTER UPDATE ON passwords BEGIN "
                "UPDATE sessions SET revoked=1 WHERE user_id=NEW.user_id; END"
            ),
            (
                "CREATE TRIGGER session_password_delete AFTER DELETE ON passwords BEGIN "
                "UPDATE sessions SET revoked=1 WHERE user_id=OLD.user_id; END"
            ),
        ),
    ),
)


# Published v1–v4 remain immutable. Old pending invitations cannot prove current authority.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        5,
        (
            "UPDATE profile_consent SET changed_at=strftime('%Y-%m-%dT%H:%M:%f+00:00',"
            "CAST(changed_at AS REAL),'unixepoch') WHERE scope='local.profile' "
            "AND confirmation='owner-confirmed-browser' AND changed_at NOT GLOB '*[^0-9.]*' "
            "AND length(changed_at)-length(replace(changed_at,'.',''))=1 "
            "AND substr(changed_at,1,1)!='.' AND substr(changed_at,-1)!='.' "
            "AND CAST(changed_at AS REAL)>=0 "
            "AND strftime('%Y',CAST(changed_at AS REAL),'unixepoch') IS NOT NULL",
            "DELETE FROM auth_tokens WHERE purpose='activation'",
            "CREATE TRIGGER activation_identity_update AFTER UPDATE ON app_users "
            "BEGIN DELETE FROM auth_tokens WHERE user_id=NEW.id AND purpose='activation'; END",
        ),
    ),
)

# Released v1–v5 remain immutable. Public enrichment is separate from private progress.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        6,
        (
            """CREATE TABLE public_fields (
        appid INTEGER NOT NULL REFERENCES games(appid), scope TEXT NOT NULL,
        field TEXT NOT NULL, value TEXT NOT NULL, source TEXT NOT NULL,
        observed REAL NOT NULL, conflicted INTEGER NOT NULL CHECK(conflicted IN (0,1)),
        PRIMARY KEY(appid,scope,field)
    ) STRICT""",
            """CREATE TABLE game_enrichment (
        appid INTEGER NOT NULL REFERENCES games(appid), scope TEXT NOT NULL,
        app_type TEXT, genres TEXT, single_player INTEGER, local_multiplayer INTEGER,
        online_multiplayer INTEGER, local_coop INTEGER, online_coop INTEGER,
        controller TEXT, native_linux INTEGER, deck TEXT,
        review_positive INTEGER, review_negative INTEGER, review_total INTEGER,
                    review_scope TEXT, artwork TEXT,
        PRIMARY KEY(appid,scope)
    ) STRICT""",
            "CREATE INDEX enrichment_review ON game_enrichment(scope,review_total,appid)",
            "CREATE INDEX profile_names ON profile_games(profile_id,name COLLATE NOCASE,appid)",
            """CREATE TABLE achievement_definitions (
        appid INTEGER NOT NULL REFERENCES games(appid), name TEXT NOT NULL,
        title TEXT NOT NULL, observed REAL NOT NULL, PRIMARY KEY(appid,name)
    ) STRICT""",
            """CREATE TABLE achievement_progress (
        profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, name TEXT NOT NULL,
        unlocked INTEGER NOT NULL CHECK(unlocked IN (0,1)), unlocked_at INTEGER,
        observed REAL NOT NULL, scope TEXT NOT NULL,
        PRIMARY KEY(profile_id,appid,name),
        FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
    ) STRICT""",
            """CREATE TABLE achievement_status (
        profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, state TEXT NOT NULL,
        observed REAL NOT NULL, total INTEGER, unlocked INTEGER,
        PRIMARY KEY(profile_id,appid),
        FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
    ) STRICT""",
            """CREATE TABLE achievement_attempts (
        profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, state TEXT NOT NULL,
        observed REAL NOT NULL, PRIMARY KEY(profile_id,appid),
        FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
    ) STRICT""",
            """CREATE TABLE enrichment_jobs (
                id TEXT PRIMARY KEY, principal INTEGER NOT NULL REFERENCES app_users(id),
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, kind TEXT NOT NULL,
                authorization TEXT NOT NULL, state TEXT NOT NULL, observed REAL NOT NULL,
                eligible REAL NOT NULL, lease REAL, attempts INTEGER NOT NULL DEFAULT 0,
                outcome TEXT NOT NULL, stage TEXT NOT NULL, payload TEXT,
                FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
            ) STRICT""",
            "CREATE UNIQUE INDEX enrichment_active ON enrichment_jobs(profile_id,appid,kind) "
            "WHERE state IN ('pending','running')",
            """CREATE TABLE enrichment_health (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, kind TEXT NOT NULL,
                outcome TEXT NOT NULL, last_attempt REAL NOT NULL, last_success REAL,
                PRIMARY KEY(profile_id,appid,kind),
                FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
            ) STRICT""",
        ),
    ),
)

# Phase 3A. Released v1–v6 statements remain byte-for-byte unchanged.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        7,
        (
            """CREATE TABLE wishlist (
                profile_id INTEGER NOT NULL REFERENCES steam_profiles(id) ON DELETE CASCADE,
                appid INTEGER NOT NULL CHECK(appid BETWEEN 1 AND 4294967295),
                name TEXT CHECK(length(name) BETWEEN 1 AND 256),
                note TEXT NOT NULL DEFAULT '' CHECK(length(note)<=4096),
                target_minor INTEGER CHECK(target_minor BETWEEN 0 AND 999999999),
                currency TEXT NOT NULL DEFAULT 'USD' CHECK(currency='USD'),
                tracking INTEGER NOT NULL DEFAULT 1 CHECK(tracking IN (0,1)),
                alerts INTEGER NOT NULL DEFAULT 0 CHECK(alerts IN (0,1)),
                manual INTEGER NOT NULL DEFAULT 1 CHECK(manual IN (0,1)),
                revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
                changed REAL NOT NULL, PRIMARY KEY(profile_id,appid)
            ) STRICT""",
            "CREATE INDEX wishlist_names ON wishlist(profile_id,name COLLATE NOCASE,appid)",
            """CREATE TABLE wishlist_sources (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                source TEXT NOT NULL CHECK(source='steam'), scope TEXT NOT NULL,
                present INTEGER NOT NULL CHECK(present IN (0,1)),
                priority INTEGER CHECK(priority>=0), added REAL,
                observed REAL NOT NULL, PRIMARY KEY(profile_id,appid,source,scope),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            """CREATE TABLE wishlist_heads (
                profile_id INTEGER NOT NULL REFERENCES steam_profiles(id) ON DELETE CASCADE,
                source TEXT NOT NULL CHECK(source='steam'), scope TEXT NOT NULL,
                observed REAL NOT NULL, digest TEXT NOT NULL,
                PRIMARY KEY(profile_id,source,scope)
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        8,
        (
            """CREATE TABLE credential_state (
                id INTEGER PRIMARY KEY CHECK(id=1), key_id TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK(revision>0), installation TEXT NOT NULL,
                key_check TEXT NOT NULL
            ) STRICT""",
            """CREATE TABLE provider_credentials (
                provider TEXT NOT NULL CHECK(provider IN ('steam','itad','ntfy')),
                identity TEXT NOT NULL CHECK(identity IN ('api-key','share-token','bearer')),
                ciphertext TEXT, key_id TEXT NOT NULL, version INTEGER NOT NULL CHECK(version=1),
                revision INTEGER NOT NULL CHECK(revision>0), changed REAL NOT NULL,
                PRIMARY KEY(provider,identity)
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        9,
        (
            """CREATE TABLE price_mappings (
                appid INTEGER PRIMARY KEY CHECK(appid BETWEEN 1 AND 4294967295),
                uuid TEXT, state TEXT NOT NULL, app_type TEXT, source TEXT NOT NULL,
                observed REAL NOT NULL, revision INTEGER NOT NULL CHECK(revision>0)
            ) STRICT""",
            """CREATE TABLE price_observations (
                id TEXT PRIMARY KEY, appid INTEGER NOT NULL,
                mapping_revision INTEGER NOT NULL, uuid TEXT NOT NULL,
                shop INTEGER NOT NULL, retailer TEXT NOT NULL, country TEXT NOT NULL,
                currency TEXT NOT NULL, minor INTEGER NOT NULL CHECK(minor>=0),
                regular INTEGER NOT NULL CHECK(regular>=0), discount INTEGER NOT NULL,
                observed REAL NOT NULL, retrieved REAL NOT NULL, expiry REAL,
                url TEXT NOT NULL, drm TEXT NOT NULL, voucher TEXT,
                edition TEXT NOT NULL, activation TEXT NOT NULL,
                eligible INTEGER NOT NULL CHECK(eligible IN (0,1)), evidence TEXT,
                UNIQUE(appid,mapping_revision,shop,observed,url,minor,voucher)
            ) STRICT""",
            """CREATE TABLE price_current (
                appid INTEGER NOT NULL, mapping_revision INTEGER NOT NULL,
                observation_id TEXT NOT NULL REFERENCES price_observations(id) ON DELETE CASCADE,
                retrieved REAL NOT NULL, PRIMARY KEY(appid,mapping_revision,observation_id)
            ) STRICT""",
            "CREATE INDEX price_history ON price_observations(appid,mapping_revision,observed,id)",
            """CREATE TABLE price_health (
                appid INTEGER PRIMARY KEY, state TEXT NOT NULL,
                last_attempt REAL NOT NULL, last_success REAL,
                complete_observed REAL
            ) STRICT""",
            """CREATE TABLE price_lows (
                appid INTEGER NOT NULL, mapping_revision INTEGER NOT NULL,
                scope TEXT NOT NULL, minor INTEGER, currency TEXT NOT NULL,
                country TEXT NOT NULL, shop INTEGER, observed REAL NOT NULL,
                PRIMARY KEY(appid,mapping_revision,scope)
            ) STRICT""",
            """CREATE TABLE price_rules (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('target','local_low')),
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                revision INTEGER NOT NULL CHECK(revision>0),
                state TEXT NOT NULL, armed INTEGER NOT NULL CHECK(armed IN (0,1)),
                baseline INTEGER, last_observed REAL, episode INTEGER NOT NULL DEFAULT 0,
                mapping_revision INTEGER, wish_revision INTEGER NOT NULL,
                PRIMARY KEY(profile_id,appid,kind),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            """CREATE TABLE price_events (
                id TEXT PRIMARY KEY, profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                kind TEXT NOT NULL, rule_revision INTEGER NOT NULL, episode INTEGER NOT NULL,
                observation_id TEXT NOT NULL, minor INTEGER NOT NULL, currency TEXT NOT NULL,
                retailer TEXT NOT NULL, url TEXT NOT NULL,
                observed REAL NOT NULL, created REAL NOT NULL,
                UNIQUE(profile_id,appid,kind,rule_revision,episode),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            "CREATE INDEX price_events_profile ON price_events(profile_id,created DESC,id)",
            """CREATE TABLE notification_reads (
                event_id TEXT NOT NULL REFERENCES price_events(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
                read_at REAL NOT NULL, PRIMARY KEY(event_id,user_id)
            ) STRICT""",
            """CREATE TABLE delivery_outbox (
                id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES price_events(id)
                    ON DELETE CASCADE,
                configuration_revision INTEGER NOT NULL, credential_revision INTEGER NOT NULL,
                state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                eligible REAL NOT NULL, fence INTEGER NOT NULL DEFAULT 0,
                lease REAL, outcome TEXT NOT NULL,
                UNIQUE(event_id,configuration_revision)
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        10,
        (
            """CREATE TABLE price_jobs (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, signature TEXT NOT NULL,
                payload TEXT NOT NULL, credential_stamp TEXT NOT NULL,
                state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                eligible REAL NOT NULL, fence INTEGER NOT NULL DEFAULT 0,
                lease REAL, outcome TEXT NOT NULL, created REAL NOT NULL
            ) STRICT""",
            "CREATE UNIQUE INDEX price_job_singleflight ON price_jobs(signature) "
            "WHERE state IN ('pending','running')",
            """CREATE TABLE price_job_members (
                job_id TEXT NOT NULL REFERENCES price_jobs(id) ON DELETE CASCADE,
                principal INTEGER NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                authorization TEXT NOT NULL, wish_revision INTEGER NOT NULL,
                PRIMARY KEY(job_id,principal,profile_id,appid),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            """CREATE TABLE price_schedules (
                principal INTEGER NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
                profile_id INTEGER NOT NULL REFERENCES steam_profiles(id) ON DELETE CASCADE,
                kind TEXT NOT NULL, authorization TEXT NOT NULL,
                cadence REAL NOT NULL CHECK(cadence BETWEEN 3600 AND 604800),
                due REAL NOT NULL, PRIMARY KEY(principal,profile_id,kind)
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        11,
        (
            """CREATE TABLE notification_configuration (
                id INTEGER PRIMARY KEY CHECK(id=1), destination_digest TEXT NOT NULL,
                principal INTEGER NOT NULL REFERENCES app_users(id),
                identity_revision INTEGER NOT NULL, revision INTEGER NOT NULL,
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1))
            ) STRICT""",
            "ALTER TABLE delivery_outbox ADD COLUMN authorization TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE delivery_outbox ADD COLUMN credential_stamp TEXT NOT NULL DEFAULT ''",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        12,
        (
            """CREATE TABLE wishlist_local_lows (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                mapping_revision INTEGER NOT NULL, scope TEXT NOT NULL,
                minor INTEGER NOT NULL CHECK(minor>=0),
                currency TEXT NOT NULL CHECK(currency='USD'),
                first_retrieved REAL NOT NULL, observed REAL NOT NULL,
                PRIMARY KEY(profile_id,appid,mapping_revision,scope),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        13,
        (
            """CREATE TABLE pricing_retailers (
                country TEXT NOT NULL CHECK(country='US'), shop INTEGER NOT NULL,
                name TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1)),
                classification TEXT NOT NULL, observed REAL NOT NULL,
                PRIMARY KEY(country,shop)
            ) STRICT""",
            """CREATE TABLE pricing_retailer_heads (
                kind TEXT PRIMARY KEY, observed REAL NOT NULL, digest TEXT NOT NULL,
                state TEXT NOT NULL, last_attempt REAL NOT NULL
            ) STRICT""",
            """CREATE TABLE pricing_shop_map (
                shop INTEGER PRIMARY KEY, name TEXT NOT NULL, observed REAL NOT NULL
            ) STRICT""",
            """CREATE TABLE pricing_history (
                id TEXT PRIMARY KEY, appid INTEGER NOT NULL, mapping_revision INTEGER NOT NULL,
                kind TEXT NOT NULL, shop INTEGER, observed REAL, minor INTEGER,
                currency TEXT NOT NULL CHECK(currency='USD'),
                country TEXT NOT NULL CHECK(country='US'),
                retrieved REAL NOT NULL, scope TEXT NOT NULL
            ) STRICT""",
            "CREATE INDEX pricing_history_scope "
            "ON pricing_history(appid,mapping_revision,kind,observed)",
            """CREATE TABLE pricing_history_current (
                appid INTEGER NOT NULL, mapping_revision INTEGER NOT NULL, kind TEXT NOT NULL,
                record_id TEXT NOT NULL REFERENCES pricing_history(id) ON DELETE CASCADE,
                retrieved REAL NOT NULL,
                PRIMARY KEY(appid,mapping_revision,kind,record_id)
            ) STRICT""",
            """CREATE TABLE pricing_refresh_health (
                appid INTEGER NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
                last_attempt REAL NOT NULL, last_success REAL, records INTEGER,
                PRIMARY KEY(appid,kind)
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        14,
        (
            """CREATE TABLE notification_destination (
                id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK(revision>0), changed REAL NOT NULL
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        15,
        (
            """CREATE TABLE pricing_refresh_generations (
                identity TEXT PRIMARY KEY, generation INTEGER NOT NULL CHECK(generation>0),
                completed REAL NOT NULL, credential_stamp TEXT NOT NULL
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        16,
        (
            """CREATE TABLE tracking_periods (
                id INTEGER PRIMARY KEY, profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                started REAL NOT NULL, ended REAL CHECK(ended IS NULL OR ended>=started),
                origin TEXT NOT NULL CHECK(origin IN ('local','migration-boundary')),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            "CREATE UNIQUE INDEX tracking_open ON tracking_periods(profile_id,appid) "
            "WHERE ended IS NULL",
            "CREATE INDEX tracking_observed ON tracking_periods(profile_id,appid,started,ended)",
            """INSERT INTO tracking_periods(profile_id,appid,started,origin)
                SELECT profile_id,appid,CAST(strftime('%s','now') AS REAL),'migration-boundary'
                FROM wishlist w WHERE tracking=1 AND (manual=1 OR EXISTS(
                    SELECT 1 FROM wishlist_sources s WHERE s.profile_id=w.profile_id
                    AND s.appid=w.appid AND s.present=1))""",
            """CREATE TRIGGER tracking_insert AFTER INSERT ON wishlist
                WHEN NEW.manual=1 AND NEW.tracking=1 BEGIN
                INSERT INTO tracking_periods(profile_id,appid,started,origin)
                VALUES(NEW.profile_id,NEW.appid,NEW.changed,'local'); END""",
            """CREATE TABLE tracking_lows (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                mapping_revision INTEGER NOT NULL,
                scope TEXT NOT NULL, minor INTEGER NOT NULL CHECK(minor>=0),
                currency TEXT NOT NULL CHECK(currency='USD'), first_retrieved REAL NOT NULL,
                observed REAL NOT NULL, PRIMARY KEY(profile_id,appid,mapping_revision,scope),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            """CREATE TABLE price_retrieval_scope (
                appid INTEGER PRIMARY KEY, mapping_revision INTEGER NOT NULL,
                retrieved REAL NOT NULL, coverage TEXT NOT NULL,
                population TEXT NOT NULL, as_of REAL
            ) STRICT""",
            """CREATE TABLE target_context (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, rule_revision INTEGER NOT NULL,
                population TEXT NOT NULL, PRIMARY KEY(profile_id,appid),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            """CREATE TABLE target_witnesses (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, rule_revision INTEGER NOT NULL,
                identity TEXT NOT NULL, observed REAL NOT NULL, expiry REAL, ended REAL,
                PRIMARY KEY(profile_id,appid,rule_revision,identity),
                FOREIGN KEY(profile_id,appid) REFERENCES wishlist(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
        ),
    ),
)

# Phase 4: private preferences never enter public metadata or the licensed cache.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        17,
        (
            """CREATE TABLE backlog (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'unclassified'
                    CHECK(status IN ('unclassified','unstarted','in-progress',
                        'completed','abandoned')),
                priority INTEGER NOT NULL DEFAULT 0 CHECK(priority BETWEEN 0 AND 3),
                excluded INTEGER NOT NULL DEFAULT 0 CHECK(excluded IN (0,1)),
                session_minutes INTEGER CHECK(session_minutes BETWEEN 1 AND 1440),
                quick_minutes INTEGER CHECK(quick_minutes BETWEEN 1 AND 600000),
                normal_minutes INTEGER CHECK(normal_minutes BETWEEN 1 AND 600000),
                full_minutes INTEGER CHECK(full_minutes BETWEEN 1 AND 600000),
                revision INTEGER NOT NULL CHECK(revision>0), changed REAL NOT NULL,
                PRIMARY KEY(profile_id,appid),
                FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            "CREATE INDEX backlog_status ON backlog(profile_id,status,priority,appid)",
            """CREATE TABLE personal_tags (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL,
                tag TEXT NOT NULL CHECK(length(tag) BETWEEN 1 AND 32),
                PRIMARY KEY(profile_id,appid,tag),
                FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
                    ON DELETE CASCADE
            ) STRICT""",
            "CREATE INDEX tags_vocabulary ON personal_tags(profile_id,tag,appid)",
            """CREATE TABLE saved_searches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL REFERENCES steam_profiles(id) ON DELETE CASCADE,
                name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 64), definition TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK(revision>0), UNIQUE(profile_id,name)
            ) STRICT""",
            """CREATE TABLE devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL REFERENCES steam_profiles(id) ON DELETE CASCADE,
                name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 64),
                kind TEXT NOT NULL CHECK(kind IN ('linux-desktop','handheld',
                    'streaming','desktop')),
                characteristics TEXT NOT NULL,
                host_id INTEGER REFERENCES devices(id) ON DELETE SET NULL,
                revision INTEGER NOT NULL CHECK(revision>0),
                context_revision INTEGER NOT NULL CHECK(context_revision>0),
                UNIQUE(profile_id,id)
            ) STRICT""",
            """CREATE TRIGGER device_host_insert BEFORE INSERT ON devices
                WHEN NEW.host_id IS NOT NULL AND (NEW.kind!='streaming' OR NOT EXISTS(
                    SELECT 1 FROM devices h WHERE h.id=NEW.host_id
                    AND h.profile_id=NEW.profile_id AND h.kind!='streaming'))
                BEGIN SELECT RAISE(ABORT,'invalid execution host'); END""",
            """CREATE TRIGGER device_host_update BEFORE UPDATE ON devices
                WHEN (NEW.host_id IS NOT NULL AND (NEW.kind!='streaming'
                    OR NEW.id=NEW.host_id OR NOT EXISTS(SELECT 1 FROM devices h
                        WHERE h.id=NEW.host_id AND h.profile_id=NEW.profile_id
                        AND h.kind!='streaming')))
                    OR (NEW.kind='streaming' AND EXISTS(
                        SELECT 1 FROM devices d WHERE d.host_id=NEW.id))
                BEGIN SELECT RAISE(ABORT,'invalid execution host'); END""",
            "CREATE INDEX devices_profile ON devices(profile_id,id)",
            """CREATE TABLE device_experience (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, device_id INTEGER NOT NULL,
                assessment TEXT NOT NULL CHECK(assessment IN
                    ('unknown','works','issues','fails','avoid')),
                note TEXT NOT NULL CHECK(length(note)<=2048), observed TEXT,
                context_stamp TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
                PRIMARY KEY(profile_id,appid,device_id),
                FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
                    ON DELETE CASCADE,
                FOREIGN KEY(profile_id,device_id) REFERENCES devices(profile_id,id)
                    ON DELETE CASCADE
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        18,
        (
            """CREATE TABLE notification_events (
                id TEXT PRIMARY KEY, profile_id INTEGER NOT NULL
                    REFERENCES steam_profiles(id) ON DELETE CASCADE,
                appid INTEGER NOT NULL, kind TEXT NOT NULL, created REAL NOT NULL
            ) STRICT""",
            """INSERT INTO notification_events SELECT id,profile_id,appid,kind,created
                FROM price_events""",
            """CREATE TRIGGER price_event_register AFTER INSERT ON price_events BEGIN
                INSERT INTO notification_events VALUES(
                    NEW.id,NEW.profile_id,NEW.appid,NEW.kind,NEW.created); END""",
            """CREATE TRIGGER price_event_unregister AFTER DELETE ON price_events BEGIN
                DELETE FROM notification_events WHERE id=OLD.id; END""",
            "ALTER TABLE notification_reads RENAME TO price_reads_v17",
            """CREATE TABLE notification_reads (
                event_id TEXT NOT NULL REFERENCES notification_events(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
                read_at REAL NOT NULL, PRIMARY KEY(event_id,user_id)
            ) STRICT""",
            "INSERT INTO notification_reads SELECT * FROM price_reads_v17",
            "DROP TABLE price_reads_v17",
            "ALTER TABLE delivery_outbox RENAME TO price_outbox_v17",
            """CREATE TABLE delivery_outbox (
                id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL REFERENCES notification_events(id) ON DELETE CASCADE,
                configuration_revision INTEGER NOT NULL, credential_revision INTEGER NOT NULL,
                state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                eligible REAL NOT NULL, fence INTEGER NOT NULL DEFAULT 0,
                lease REAL, outcome TEXT NOT NULL,
                authorization TEXT NOT NULL DEFAULT '', credential_stamp TEXT NOT NULL DEFAULT '',
                UNIQUE(event_id,configuration_revision)
            ) STRICT""",
            "INSERT INTO delivery_outbox SELECT * FROM price_outbox_v17",
            "DROP TABLE price_outbox_v17",
            """CREATE TABLE compatibility_rules (
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, device_id INTEGER NOT NULL,
                principal INTEGER NOT NULL REFERENCES app_users(id), authority TEXT NOT NULL,
                context_stamp TEXT NOT NULL, personal_revision INTEGER NOT NULL,
                revision INTEGER NOT NULL, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                baseline TEXT, contract TEXT, last_observed REAL, episode INTEGER NOT NULL
                    DEFAULT 0,
                PRIMARY KEY(profile_id,appid,device_id),
                FOREIGN KEY(profile_id,appid) REFERENCES library(profile_id,appid)
                    ON DELETE CASCADE,
                FOREIGN KEY(profile_id,device_id) REFERENCES devices(profile_id,id)
                    ON DELETE CASCADE
            ) STRICT""",
            """CREATE TABLE compatibility_events (
                id TEXT PRIMARY KEY REFERENCES notification_events(id) ON DELETE CASCADE,
                profile_id INTEGER NOT NULL, appid INTEGER NOT NULL, device_id INTEGER NOT NULL,
                rule_revision INTEGER NOT NULL, episode INTEGER NOT NULL,
                assessment TEXT NOT NULL, previous TEXT NOT NULL, contract TEXT NOT NULL,
                observed REAL NOT NULL, created REAL NOT NULL,
                UNIQUE(profile_id,appid,device_id,rule_revision,episode),
                FOREIGN KEY(profile_id,appid,device_id)
                    REFERENCES compatibility_rules(profile_id,appid,device_id) ON DELETE CASCADE
            ) STRICT""",
            """CREATE TRIGGER compatibility_event_unregister AFTER DELETE ON compatibility_events
                BEGIN DELETE FROM notification_events WHERE id=OLD.id; END""",
            """CREATE VIEW notification_details AS
                SELECT p.*,NULL device_id,NULL assessment,NULL previous FROM price_events p
                UNION ALL
                SELECT id,profile_id,appid,'compatibility',rule_revision,episode,
                    contract,NULL,NULL,NULL,NULL,observed,created,device_id,assessment,previous
                FROM compatibility_events""",
            "CREATE INDEX notification_profile ON notification_events(profile_id,created DESC,id)",
            """CREATE TABLE completion_estimates (
                appid INTEGER PRIMARY KEY REFERENCES games(appid), game_id INTEGER NOT NULL,
                source_id INTEGER NOT NULL, quick_seconds INTEGER, normal_seconds INTEGER,
                full_seconds INTEGER, samples INTEGER NOT NULL CHECK(samples>0),
                observed REAL NOT NULL, retrieved REAL NOT NULL, source TEXT NOT NULL,
                matching TEXT NOT NULL CHECK(matching='exact-external-id')
            ) STRICT""",
        ),
    ),
)

MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        19,
        (
            "ALTER TABLE provider_credentials RENAME TO provider_credentials_v18",
            """CREATE TABLE provider_credentials (
                provider TEXT NOT NULL CHECK(provider IN ('steam','itad','ntfy','igdb')),
                identity TEXT NOT NULL CHECK(identity IN
                    ('api-key','share-token','bearer','client-id','client-secret')),
                ciphertext TEXT, key_id TEXT NOT NULL, version INTEGER NOT NULL CHECK(version=1),
                revision INTEGER NOT NULL CHECK(revision>0), changed REAL NOT NULL,
                PRIMARY KEY(provider,identity)
            ) STRICT""",
            "INSERT INTO provider_credentials SELECT * FROM provider_credentials_v18",
            "DROP TABLE provider_credentials_v18",
        ),
    ),
)

# Phase 5: immutable v1-v19 are preserved. Upgrades never grant provider permission.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        20,
        (
            """CREATE TABLE operation_state (
                id INTEGER PRIMARY KEY CHECK(id=1), maintenance INTEGER NOT NULL
                    CHECK(maintenance IN (0,1)), epoch INTEGER NOT NULL CHECK(epoch>0),
                restored REAL, reconciled REAL
            ) STRICT""",
            "INSERT INTO operation_state VALUES(1,0,1,NULL,NULL)",
            """CREATE TABLE maintenance_schedules (
                kind TEXT PRIMARY KEY CHECK(kind IN ('backup','retention')),
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                cadence INTEGER NOT NULL CHECK(cadence BETWEEN 3600 AND 604800),
                due REAL NOT NULL, lease REAL, fence INTEGER NOT NULL DEFAULT 0,
                last_attempt REAL, last_success REAL, outcome TEXT NOT NULL
            ) STRICT""",
            "INSERT INTO maintenance_schedules "
            "VALUES('backup',1,86400,0,NULL,0,NULL,NULL,'unconfigured')",
            "INSERT INTO maintenance_schedules "
            "VALUES('retention',1,86400,0,NULL,0,NULL,NULL,'pending')",
            """CREATE TABLE provider_contracts (
                provider TEXT NOT NULL, operation TEXT NOT NULL, revision INTEGER NOT NULL,
                evidence TEXT NOT NULL, expires REAL NOT NULL,
                synthetic INTEGER NOT NULL CHECK(synthetic IN (0,1)),
                permission INTEGER NOT NULL CHECK(permission IN (0,1)),
                retention INTEGER NOT NULL CHECK(retention IN (0,1)),
                quota INTEGER NOT NULL CHECK(quota>0), window INTEGER NOT NULL CHECK(window>0),
                PRIMARY KEY(provider,operation)
            ) STRICT""",
            """CREATE TABLE provider_activations (
                provider TEXT NOT NULL, operation TEXT NOT NULL,
                principal INTEGER NOT NULL REFERENCES app_users(id),
                profile_id INTEGER NOT NULL REFERENCES steam_profiles(id),
                contract_revision INTEGER NOT NULL, credential_stamp TEXT NOT NULL,
                authority TEXT NOT NULL, epoch INTEGER NOT NULL, revision INTEGER NOT NULL,
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), changed REAL NOT NULL,
                PRIMARY KEY(provider,operation,profile_id)
            ) STRICT""",
            """CREATE TABLE deletion_events (
                id TEXT PRIMARY KEY, occurred REAL NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('profile','user'))
            ) STRICT""",
            """CREATE TABLE activation_budgets (
                provider TEXT PRIMARY KEY, window_started REAL NOT NULL,
                used INTEGER NOT NULL CHECK(used>=0), next_attempt REAL NOT NULL
            ) STRICT""",
            """CREATE TRIGGER provider_contract_revision AFTER UPDATE ON provider_contracts
                WHEN NEW.revision<=OLD.revision
                BEGIN UPDATE provider_contracts SET revision=OLD.revision+1
                WHERE provider=NEW.provider AND operation=NEW.operation; END""",
        ),
    ),
)

# Focused Phase 5 closure: reviewed v1-v20 stay immutable.
MIGRATIONS = (
    *MIGRATIONS,
    Migration(
        21,
        (
            """CREATE TABLE backup_history (
                id TEXT PRIMARY KEY, origin TEXT NOT NULL CHECK(origin IN ('manual','scheduled')),
                schedule_fence INTEGER, attempted REAL NOT NULL, completed REAL,
                outcome TEXT NOT NULL CHECK(outcome IN ('running','successful','failed')),
                retention_state TEXT NOT NULL DEFAULT 'pending'
                    CHECK(retention_state IN ('pending','successful','held','failed'))
            ) STRICT""",
            "CREATE INDEX backup_history_time ON backup_history(attempted DESC,id)",
        ),
    ),
)
