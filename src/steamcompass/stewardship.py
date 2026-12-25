"""Scoped personal exports and explicit destructive stewardship. No licensed-cache export."""

import csv
import gzip
import hashlib
import io
import json
import sqlite3
import time
from collections import defaultdict
from collections.abc import Iterator
from typing import Any
from uuid import uuid4

from steamcompass.alerts import prune
from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.records import ValidationError, integer
from steamcompass.repository import AccessDenied, Actor, Store

NOTICE_VERSION = "privacy-v2"
MAX_ROWS = 250_000
MAX_EXPORT = 32 * 1024 * 1024
MAX_COMPRESSED_ROWS = 500_000
MAX_EXPANDED = 128 * 1024 * 1024
# Only personal data, never shared provider or licensed source/derivative tables.
EXPORT_TABLES = (
    "library",
    "snapshots",
    "memberships",
    "scope_heads",
    "library_evidence",
    "profile_games",
    "profile_game_evidence",
    "annotations",
    "backlog",
    "personal_tags",
    "saved_searches",
    "devices",
    "device_experience",
    "wishlist",
    "wishlist_sources",
    "tracking_periods",
    "tracking_lows",
    "wishlist_local_lows",
    "price_rules",
    "price_events",
    "compatibility_events",
    "compatibility_rules",
    "achievement_progress",
    "achievement_status",
    "achievement_attempts",
    "enrichment_health",
    "sync_health",
    "wishlist_heads",
    "target_context",
    "target_witnesses",
    "profile_consent",
)
CONSENT_SCOPES = (
    "local.profile",
    "steam.owned:free=0:appinfo=1",
    "steam.owned:free=1:appinfo=1",
    "steam.recent:count=100",
    "steam.reviews",
    "steam.achievements",
    "ntfy.delivery",
    "compatibility.alerts",
)


def cancel_steam(c: sqlite3.Connection, pid: int, operation: str, now: float) -> None:
    """Retire only this grant's schedules and outstanding work, never game records."""
    c.execute(
        "UPDATE provider_activations SET enabled=0,revision=revision+1 "
        "WHERE provider='steam' AND profile_id=? AND operation=? AND enabled=1",
        (pid, operation),
    )
    scope = operation.removeprefix("steam.")
    if scope in ("reviews", "achievements"):
        c.execute(
            "UPDATE enrichment_jobs SET state='cancelled',outcome='cancelled',"
            "payload=NULL,lease=NULL WHERE profile_id=? AND kind=? "
            "AND state IN ('pending','running')",
            (pid, scope),
        )
    else:
        c.execute(
            "UPDATE sync_health SET outcome='cancelled' WHERE profile_id=? AND scope=? "
            "AND outcome='running'",
            (pid, scope),
        )
        c.execute("DELETE FROM sync_schedules WHERE profile_id=? AND scope=?", (pid, scope))
        c.execute(
            "UPDATE sync_jobs SET state='cancelled',outcome='cancelled',fence=fence+1,"
            "lease=NULL,completed=? WHERE profile_id=? AND scope=? "
            "AND state IN ('pending','running')",
            (now, pid, scope),
        )


def csv_cell(value: str) -> str:
    return (
        "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else value
    )


def _datasets(
    c: sqlite3.Connection, pid: int, uid: int, limit: int
) -> Iterator[tuple[str, Iterator[dict[str, Any]]]]:
    """Use the same profile and caller allowlist in every export format."""
    private = {"principal", "authority", "authorization", "context_stamp", "digest"}
    for table in EXPORT_TABLES:
        cursor = c.execute(f'SELECT * FROM "{table}" WHERE profile_id=? LIMIT ?', (pid, limit))
        yield table, ({k: row[k] for k in row.keys() if k not in private} for row in cursor)
    # Never include notification destinations or another principal's settings.
    queries = {
        "notification_preferences": (
            "SELECT enabled FROM notification_configuration WHERE principal=? LIMIT ?",
            (uid,),
        ),
        "notification_reads": (
            "SELECT r.event_id,r.read_at FROM notification_reads r "
            "JOIN notification_events e ON e.id=r.event_id "
            "WHERE e.profile_id=? AND r.user_id=? LIMIT ?",
            (pid, uid),
        ),
        "sync_schedules": (
            "SELECT scope,cadence,due FROM sync_schedules "
            "WHERE profile_id=? AND principal=? LIMIT ?",
            (pid, uid),
        ),
        "price_schedules": (
            "SELECT kind,cadence,due FROM price_schedules "
            "WHERE profile_id=? AND principal=? LIMIT ?",
            (pid, uid),
        ),
        "snapshot_items": (
            "SELECT i.* FROM snapshot_items i JOIN snapshots s "
            "ON s.id=i.snapshot_id WHERE s.profile_id=? LIMIT ?",
            (pid,),
        ),
        "private_metadata_quarantine": (
            "SELECT q.* FROM private_metadata_quarantine q JOIN snapshots s "
            "ON s.id=q.reference WHERE s.profile_id=? LIMIT ?",
            (pid,),
        ),
    }

    for table, (query, parameters) in queries.items():
        yield table, map(dict, c.execute(query, (*parameters, limit)))


# A successful import or sync contains at most 20,000 games. Keep each part
# below the compressed row ceiling and independently enforce all byte limits.
HISTORY_BATCH = 20
MAX_SNAPSHOTS = 25_000


def _parts(c: sqlite3.Connection, pid: int) -> tuple[str, list[str]]:
    # Membership rows are immutable within each completed snapshot. Order by
    # identity rather than timestamp (including equal and backdated imports).
    ids = [
        row[0]
        for row in c.execute(
            "SELECT id FROM snapshots WHERE profile_id=? ORDER BY id LIMIT ?",
            (pid, MAX_SNAPSHOTS + 1),
        )
    ]
    if len(ids) > MAX_SNAPSHOTS:
        return "", ids
    if not ids:
        return "", []
    binding = json.dumps([pid, HISTORY_BATCH, ids]).encode()
    return hashlib.sha256(binding).hexdigest(), ids


def _history(c: sqlite3.Connection, pid: int, ids: list[str]) -> Iterator[dict[str, Any]]:
    for key in ids:
        for row in c.execute(
            "SELECT i.* FROM snapshot_items i JOIN snapshots s ON s.id=i.snapshot_id "
            "WHERE s.profile_id=? AND i.snapshot_id=? ORDER BY i.appid LIMIT ?",
            (pid, key, MAX_COMPRESSED_ROWS + 1),
        ):
            yield dict(row)


def _compressed(
    manifest: dict[str, Any], datasets: Iterator[tuple[str, Iterator[dict[str, Any]]]]
) -> bytes:
    """Stream one bounded SQLite snapshot into memory. Never serve a partial archive."""
    output = io.BytesIO()
    size = total = 0
    with gzip.GzipFile(fileobj=output, mode="wb", compresslevel=1, mtime=0) as archive:

        def emit(part: bytes) -> None:
            nonlocal size
            size += len(part)
            if size > MAX_EXPANDED or output.tell() > MAX_EXPORT:
                raise ValidationError("compressed export exceeds limit")
            archive.write(part)

        header = json.dumps({k: v for k, v in manifest.items() if k != "records"}).encode()
        emit(header[:-1] + b',"records":{')
        for index, (table, records) in enumerate(datasets):
            emit((b"," if index else b"") + json.dumps(table).encode() + b":[")
            for number, record in enumerate(records):
                total += 1
                if total > MAX_COMPRESSED_ROWS:
                    raise ValidationError("compressed export exceeds row limit")
                emit((b"," if number else b"") + json.dumps(record, separators=(",", ":")).encode())
            emit(b"]")
        emit(b"}}")
    if output.tell() > MAX_EXPORT:
        raise ValidationError("compressed export exceeds limit")
    return output.getvalue()


class Stewardship:
    def __init__(self, store: Store, auth: Auth) -> None:
        self.store, self.auth = store, auth

    def parts(self, token: str, pid: int) -> tuple[str, int]:
        with self.store.database.transaction() as c:
            session = self.auth._session(c, token)
            self.store._authorize(c, Actor(session.user_id, self.store._authority), pid)
            plan, ids = _parts(c, pid)
            return plan, (len(ids) + HISTORY_BATCH - 1) // HISTORY_BATCH

    def export(
        self, token: str, pid: int, kind: str, *, plan: str = "", part: int | None = None
    ) -> bytes:
        integer(pid)
        if kind not in ("json", "csv", "json.gz"):
            raise ValidationError("unsupported export format")
        with self.store.database.transaction() as c:
            session = self.auth._session(c, token, recent=True)
            self.store._authorize(c, Actor(session.user_id, self.store._authority), pid)
            profile = dict(
                c.execute("SELECT id,steamid FROM steam_profiles WHERE id=?", (pid,)).fetchone()
            )
            result: dict[str, Any] = {
                "format": "steamcompass-personal-export-v1",
                "created": self.auth.clock(),
                "notice": NOTICE_VERSION,
                "profile": profile,
                "account": {
                    "username": c.execute(
                        "SELECT username FROM app_users WHERE id=?", (session.user_id,)
                    ).fetchone()[0]
                },
                "scope": "personal records; excludes credentials and licensed community records",
                "records": {},
            }
            if part is not None or plan:
                if kind != "json.gz" or part is None or not plan:
                    raise ValidationError("invalid split download")
                expected, ids = _parts(c, pid)
                count = (len(ids) + HISTORY_BATCH - 1) // HISTORY_BATCH
                integer(part, count, minimum=0)
                if plan != expected:
                    raise ValidationError("history changed")
                result.update(
                    format="steamcompass-personal-part-v1",
                    history_set=plan,
                    history_parts=count,
                    part=part,
                    contents="snapshot_items" if part else "all except snapshot_items",
                )
                if part:
                    batch = ids[(part - 1) * HISTORY_BATCH : part * HISTORY_BATCH]
                    result["snapshot_ids"] = batch
                    return _compressed(result, iter([("snapshot_items", _history(c, pid, batch))]))
                return _compressed(
                    result,
                    (
                        (name, rows)
                        for name, rows in _datasets(
                            c, pid, session.user_id, MAX_COMPRESSED_ROWS + 1
                        )
                        if name != "snapshot_items"
                    ),
                )
            if kind == "json.gz":
                return _compressed(
                    result, _datasets(c, pid, session.user_id, MAX_COMPRESSED_ROWS + 1)
                )
            total = estimated = 0
            for table, rows in _datasets(c, pid, session.user_id, MAX_ROWS + 1):
                records = []
                for record in rows:
                    total += 1
                    estimated += len(json.dumps(record, ensure_ascii=True)) + 1024
                    if total > MAX_ROWS or estimated > 128 * 1024 * 1024:
                        raise ValidationError("export exceeds bounded personal-data limit")
                    records.append(record)
                result["records"][table] = records
            encoded = json.dumps(result, ensure_ascii=True, sort_keys=True).encode()
            if len(encoded) > MAX_EXPORT:
                raise ValidationError("export exceeds bounded personal-data limit")
            if kind == "json":
                return encoded
            # Versioned tall CSV: JSON record cells preserve nullable typed fields and
            # nested saved searches without spreadsheet interpretation of personal text.
            output = io.StringIO(newline="")
            writer = csv.writer(output)
            writer.writerow(("dataset", "record_json"))
            writer.writerow(
                ("manifest", json.dumps({k: v for k, v in result.items() if k != "records"}))
            )
            for dataset, records in result["records"].items():
                for record in records:
                    writer.writerow(
                        (csv_cell(dataset), csv_cell(json.dumps(record, ensure_ascii=True)))
                    )
            body = output.getvalue().encode("utf-8")
            if len(body) > MAX_EXPORT:
                raise ValidationError("export exceeds bounded personal-data limit")
            return body

    def delete(self, token: str, kind: str, target: int, confirmation: str) -> None:
        integer(target)
        if confirmation != "DELETE" or kind not in ("profile", "user"):
            raise AccessDenied()
        with self.store.database.transaction(write=True) as c:
            self.auth._session(c, token, recent=True, admin=True)
            purge(c, kind, target, self.auth.clock())

    def consent(self, token: str, pid: int, scope: str, grant: bool, owner: bool) -> None:
        retiring = scope == "itad.pricing" and not grant
        if (scope not in CONSENT_SCOPES and not retiring) or (grant and not owner):
            raise AccessDenied()
        with self.store.database.transaction(write=True) as c:
            s = self.auth._session(c, token, recent=True, admin=True)
            self.store._authorize(c, Actor(s.user_id, self.store._authority), pid)
            if (
                retiring
                and not c.execute(
                    "SELECT 1 FROM profile_consent WHERE profile_id=? "
                    "AND scope=? AND status='granted'",
                    (pid, scope),
                ).fetchone()
            ):
                raise AccessDenied()
            # Existing per-scope revision triggers fence all pre-change job authority,
            # including revoke-then-regrant. Installation activation is invalidated too.
            c.execute(
                "INSERT INTO profile_consent VALUES(?,?,?,?,?,?) ON CONFLICT(profile_id,scope) "
                "DO UPDATE SET status=excluded.status,changed_at=excluded.changed_at,"
                "notice_version=excluded.notice_version,confirmation=excluded.confirmation",
                (
                    pid,
                    scope,
                    "granted" if grant else "revoked",
                    time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(self.auth.clock())),
                    NOTICE_VERSION,
                    "owner-confirmed" if grant else "operator-revoked",
                ),
            )
            for row in c.execute(
                "SELECT operation FROM provider_activations WHERE profile_id=? "
                "AND provider='steam' AND enabled=1",
                (pid,),
            ).fetchall():
                cancel_steam(c, pid, row[0], self.auth.clock())
            c.execute(
                "UPDATE provider_activations SET enabled=0,revision=revision+1 "
                "WHERE profile_id=? AND enabled=1",
                (pid,),
            )
            if not grant:
                c.execute(
                    "UPDATE delivery_outbox SET state='cancelled',fence=fence+1,lease=NULL "
                    "WHERE event_id IN (SELECT id FROM notification_events WHERE profile_id=?)",
                    (pid,),
                )


def _cascade(
    c: sqlite3.Connection,
    table: str,
    predicate: str,
    parameters: tuple[int, ...],
    stack: tuple[str, ...] = (),
) -> None:
    """Honor every reviewed FK, including legacy noncascading private children.

    Names come only from the validated immutable schema catalog. No request can
    choose an identifier or predicate. Self-referential device FKs use SET NULL.
    """
    tables = [
        r[0]
        for r in c.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'"
        )
    ]
    for child in tables:
        if child == table or child in stack:
            continue
        groups: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for fk in c.execute(f'PRAGMA foreign_key_list("{child}")'):
            if fk["table"] == table:
                groups[fk["id"]].append(fk)
        for group in groups.values():
            columns = ",".join('"' + r["from"] + '"' for r in group)
            parent_columns = ",".join('"' + r["to"] + '"' for r in group)
            match = f'({columns}) IN (SELECT {parent_columns} FROM "{table}" WHERE {predicate})'
            _cascade(c, child, match, parameters, (*stack, table))
    c.execute(f'DELETE FROM "{table}" WHERE {predicate}', parameters)


def purge(c: sqlite3.Connection, kind: str, target: int, now: float) -> None:
    """Trusted transaction primitive, also used in offline restore reconciliation."""
    integer(target)
    if kind not in ("profile", "user"):
        raise AccessDenied()
    table = "steam_profiles" if kind == "profile" else "app_users"
    row = c.execute(f'SELECT * FROM "{table}" WHERE id=?', (target,)).fetchone()
    if not row:
        raise AccessDenied()
    if kind == "user":
        if (
            row["enabled"]
            and row["role"] == "admin"
            and c.execute(
                "SELECT count(*) FROM app_users WHERE role='admin' AND enabled=1"
            ).fetchone()[0]
            <= 1
        ):
            raise AccessDenied()
        c.execute("UPDATE app_users SET enabled=0 WHERE id=?", (target,))
        predicate = "principal=?"
    else:
        # Legacy private recovery values have no ownership FK. Never silently leave
        # known deleted content or erase another profile's unattributed legacy value.
        ambiguous = c.execute(
            "SELECT 1 FROM private_metadata_quarantine q WHERE q.appid IN "
            "(SELECT appid FROM library WHERE profile_id=?) AND NOT EXISTS "
            "(SELECT 1 FROM snapshots s WHERE s.id=q.reference) LIMIT 1",
            (target,),
        ).fetchone()
        if ambiguous:
            raise ValidationError("legacy private recovery records require operator review")
        c.execute(
            "DELETE FROM private_metadata_quarantine WHERE reference IN "
            "(SELECT id FROM snapshots WHERE profile_id=?)",
            (target,),
        )
        c.execute("UPDATE profile_consent SET status='revoked' WHERE profile_id=?", (target,))
        predicate = "profile_id=?"
    # A shared job contains private cohort/signature state. Cancel/remove the whole
    # job; unrelated members can resubmit under their still-valid authority.
    c.execute(
        "DELETE FROM price_jobs WHERE id IN (SELECT job_id FROM price_job_members WHERE "
        + predicate
        + ")",
        (target,),
    )
    c.execute("PRAGMA secure_delete=ON")
    _cascade(c, table, "id=?", (target,))
    c.execute("INSERT INTO deletion_events VALUES(?,?,?)", (uuid4().hex, now, kind))
    # Installation credentials may still be needed by another authorized profile.
    # No file-supplied secret is unlinked or presumed externally revoked.
    for provider in ("steam", "itad", "ntfy", "igdb"):
        remaining = c.execute(
            "SELECT 1 FROM profile_consent WHERE scope LIKE ? AND status='granted' LIMIT 1",
            (provider + ".%",),
        ).fetchone()
        if not remaining:
            c.execute(
                "UPDATE provider_credentials SET ciphertext=NULL,revision=revision+1,changed=? "
                "WHERE provider=? AND ciphertext IS NOT NULL",
                (now, provider),
            )


def retain(database: Database, now: float) -> None:
    with database.transaction(write=True) as c:
        if c.execute("SELECT maintenance FROM operation_state").fetchone()[0]:
            raise AccessDenied()
        c.execute("DELETE FROM backup_history WHERE attempted<?", (now - 30 * 86400,))
        prune(c, now)  # preserves target witnesses, lifetime minima and current references
        c.execute("DELETE FROM security_events WHERE occurred<?", (now - 30 * 86400,))
        c.execute(
            "DELETE FROM sync_jobs WHERE state NOT IN ('pending','running') AND completed<?",
            (now - 30 * 86400,),
        )
        c.execute(
            "DELETE FROM enrichment_jobs WHERE state NOT IN ('pending','running') AND observed<?",
            (now - 30 * 86400,),
        )
        c.execute("DELETE FROM auth_throttle WHERE window<?", (now - 30 * 86400,))
