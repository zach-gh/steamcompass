"""Online SQLite snapshots and offline atomic restore; never provider or key acquisition.

Bundles are private local directories, not user exports. Master keys and licensed
cache files are never included. A restored snapshot stays inaccessible pending review.
"""

import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from steamcompass import __version__
from steamcompass.credentials import CredentialError, directory, regular
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.filesystem import local_filesystem
from steamcompass.maintenance import MaintenanceError, service_lock
from steamcompass.migrations import MIGRATIONS

MAX_DATABASE = 2 * 1024**3
MAX_SECONDS = 120
# This reader supports this reviewed lineage only. New releases must extend it
# deliberately, including fixture migration/restore verification.
BACKUP_WRITERS = {"0.1.0.dev0": (4, 21)}
SANITIZED_TABLES = ("sessions", "browser_csrf", "auth_tokens", "hash_slots")


class RecoveryError(Exception):
    def __init__(self) -> None:
        super().__init__("Recovery operation refused; inspect protected local state")


@contextmanager
def protected_file(path: Path) -> Iterator[int]:
    fd = -1
    try:
        with directory(path.parent) as parent:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            regular(fd)
            if not 0 < os.fstat(fd).st_size <= MAX_DATABASE:
                raise RecoveryError()
            yield fd
    finally:
        if fd >= 0:
            os.close(fd)


def checksum(fd: int) -> str:
    digest = hashlib.sha256()
    os.lseek(fd, 0, os.SEEK_SET)
    while chunk := os.read(fd, 1024 * 1024):
        digest.update(chunk)
    return digest.hexdigest()


def integrity(c: sqlite3.Connection) -> None:
    if c.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise RecoveryError()
    if c.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise RecoveryError()
    # SQLite validates existing rows, but cannot detect removal of required ones.
    # Every supported snapshot has auth state. Local schedules arrived in v20.
    if c.execute("SELECT 1 FROM auth_state WHERE id=1").fetchone() is None:
        raise RecoveryError()
    if c.execute("PRAGMA user_version").fetchone()[0] >= 20:
        if c.execute("SELECT 1 FROM operation_state WHERE id=1").fetchone() is None:
            raise RecoveryError()
        if {r[0] for r in c.execute("SELECT kind FROM maintenance_schedules")} != {
            "backup",
            "retention",
        }:
            raise RecoveryError()


def _snapshot(source: Database, target: Path) -> None:
    start = time.monotonic()
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    try:
        with source._connection(readonly=True) as src:
            if source._version(src, MIGRATIONS) < 1:
                raise RecoveryError()
            size = (
                src.execute("PRAGMA page_count").fetchone()[0]
                * src.execute("PRAGMA page_size").fetchone()[0]
            )
            if size > MAX_DATABASE or shutil.disk_usage(target.parent).free < size * 2 + 1048576:
                raise RecoveryError()
            dest = sqlite3.connect(target, autocommit=True)
            try:
                dest.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
                dest.execute("PRAGMA trusted_schema=OFF")

                def progress(status: int, remaining: int, total: int) -> None:
                    if time.monotonic() - start > MAX_SECONDS:
                        raise RecoveryError()

                src.backup(dest, pages=128, progress=progress, sleep=0.01)
                dest.execute("PRAGMA secure_delete=ON")
                # Do not retain session/activation/CSRF digests in portable snapshots.
                for table in SANITIZED_TABLES:
                    dest.execute(f"DELETE FROM {table}")
                integrity(dest)
            finally:
                dest.close()
        with protected_file(target) as out:
            os.fsync(out)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def _backup(database: Database, destination: Path, *, now: float) -> Path:
    """Caller holds the service or maintenance lock. Atomically publish one bundle."""
    staging = destination / (".pending-" + uuid4().hex)
    published = destination / ("backup-" + uuid4().hex)
    local_filesystem(destination)
    local_filesystem(database.path)
    with directory(destination) as parent, protected_file(database.path):
        if destination.is_relative_to(database.path.parent) or database.path.parent.is_relative_to(
            destination
        ):
            raise RecoveryError()
        staging.mkdir(mode=0o700)
        try:
            snapshot = staging / "database.sqlite3"
            _snapshot(database, snapshot)
            with protected_file(snapshot) as fd:
                st = os.fstat(fd)
                with Database(snapshot)._connection(readonly=True) as c:
                    version = c.execute("PRAGMA user_version").fetchone()[0]
                manifest = {
                    "format": "steamcompass-private-backup-v1",
                    "app_version": __version__,
                    "schema": version,
                    "created": now,
                    "size": st.st_size,
                    "sha256": checksum(fd),
                    "keys_included": False,
                    "sessions_sanitized": True,
                }
            descriptor = os.open(
                staging / "manifest.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
            with os.fdopen(descriptor, "w") as stream:
                stream.write(json.dumps(manifest, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            with directory(staging) as staged:
                os.fsync(staged)
            os.rename(staging, published)
            os.fsync(parent)
            return published
        finally:
            if staging.exists():
                shutil.rmtree(staging)


def _manifest_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise RecoveryError()
    return fields


def _check_bundle_files(bundle: Path) -> None:
    # An unexpected SQLite sidecar can affect reads independently of the checksum.
    # Other operator files must never become eligible for recursive retention cleanup.
    with directory(bundle) as parent:
        if set(os.listdir(parent)) != {"manifest.json", "database.sqlite3"}:
            raise RecoveryError()


def verify(bundle: Path) -> dict[str, Any]:
    try:
        _check_bundle_files(bundle)
        with protected_file(bundle / "manifest.json") as fd:
            if os.fstat(fd).st_size > 4096:
                raise RecoveryError()
            manifest = json.loads(os.read(fd, 4097), object_pairs_hook=_manifest_fields)
        if (
            not isinstance(manifest, dict)
            or set(manifest)
            != {
                "format",
                "app_version",
                "schema",
                "created",
                "size",
                "sha256",
                "keys_included",
                "sessions_sanitized",
            }
            or manifest["format"] != "steamcompass-private-backup-v1"
            or not isinstance(manifest["app_version"], str)
            or manifest["app_version"] not in BACKUP_WRITERS
            or type(manifest["schema"]) is not int
            or not BACKUP_WRITERS[manifest["app_version"]][0]
            <= manifest["schema"]
            <= min(BACKUP_WRITERS[manifest["app_version"]][1], len(MIGRATIONS))
            or manifest["keys_included"] is not False
            or manifest["sessions_sanitized"] is not True
            or type(manifest["created"]) not in (int, float)
            or not 0 <= manifest["created"] <= 253402300799
            or not isinstance(manifest["sha256"], str)
            or re.fullmatch(r"[0-9a-f]{64}", manifest["sha256"]) is None
            or type(manifest["size"]) is not int
        ):
            raise RecoveryError()
        with protected_file(bundle / "database.sqlite3") as fd:
            if os.fstat(fd).st_size != manifest["size"] or checksum(fd) != manifest["sha256"]:
                raise RecoveryError()
            db = Database(bundle / "database.sqlite3")
            with db._connection(readonly=True) as c:
                if db._version(c, MIGRATIONS) != manifest["schema"]:
                    raise RecoveryError()
                for table in SANITIZED_TABLES:
                    if c.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None:
                        raise RecoveryError()
                # Row factory would make equality with tuples misleading.
                c.row_factory = None
                integrity(c)
        return manifest
    except (OSError, ValueError, TypeError, RecursionError, CredentialError, DatabaseError):
        raise RecoveryError() from None


@contextmanager
def backup_lock(destination: Path) -> Iterator[None]:
    """Stable protected destination inode shared across manual/worker/container paths.

    Never unlink/replace this file. Acquisition is bounded; ordinary DB writers do
    not use it. Restore retains its separate exclusive service boundary.
    """
    fd = -1
    try:
        local_filesystem(destination)
        with directory(destination) as parent:
            fd = os.open(
                ".backup-operation.lock",
                os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent,
            )
            regular(fd)
            deadline = time.monotonic() + MAX_SECONDS + 30
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise RecoveryError() from None
                    time.sleep(0.02)
            current = os.stat(".backup-operation.lock", dir_fd=parent, follow_symlinks=False)
            held = os.fstat(fd)
            if (current.st_dev, current.st_ino) != (held.st_dev, held.st_ino):
                raise RecoveryError()
            yield
    finally:
        if fd >= 0:
            os.close(fd)


def bind_destination(database: Database, destination: Path) -> None:
    """Caller holds destination lock. Refuse accidental cross-install retention.

    A protected opaque local identity survives DB replacement and all container
    mount aliases. It is not an authority/credential and is never exported.
    """

    def identity(path: Path, value: bytes | None = None) -> bytes:
        fd = -1
        try:
            with directory(path.parent) as parent:
                fd = os.open(
                    path.name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=parent
                )
                regular(fd)
                fcntl.flock(fd, fcntl.LOCK_EX)
                data = os.read(fd, 34)
                if not data:
                    data = value if value is not None else uuid4().hex.encode()
                    os.write(fd, data)
                    os.fsync(fd)
                    os.fsync(parent)
                if re.fullmatch(b"[0-9a-f]{32}", data) is None:
                    raise RecoveryError()
                return data
        finally:
            if fd >= 0:
                os.close(fd)

    marker = destination / ".backup-owner"
    if (not marker.exists() or marker.stat().st_size == 0) and any(destination.glob("backup-*")):
        raise RecoveryError()  # legacy/mixed provenance needs a new dedicated destination
    owner = identity(database.path.with_name(database.path.name + ".backup-identity"))
    if identity(destination / ".backup-owner", owner) != owner:
        raise RecoveryError()


def _backup_health(
    database: Database, identifier: str, now: float, outcome: str, schedule_fence: int | None
) -> None:
    if database.status() != DatabaseState.INITIALIZED:
        return
    with database.transaction(write=True) as c:
        if outcome == "running":
            c.execute(
                "INSERT INTO backup_history(id,origin,schedule_fence,attempted,completed,outcome) "
                "VALUES(?,?,?,?,NULL,'running')",
                (
                    identifier,
                    "manual" if schedule_fence is None else "scheduled",
                    schedule_fence,
                    now,
                ),
            )
        else:
            c.execute(
                "UPDATE backup_history SET completed=?,outcome=? WHERE id=? AND outcome='running'",
                (now, outcome, identifier),
            )


def _retention_health(database: Database, identifier: str, state: str) -> None:
    if database.status() == DatabaseState.INITIALIZED:
        with database.transaction(write=True) as c:
            c.execute("UPDATE backup_history SET retention_state=? WHERE id=?", (state, identifier))


def backup(
    database: Database,
    destination: Path,
    *,
    retain: int = 14,
    now: float | None = None,
    schedule_fence: int | None = None,
) -> Path:
    if type(retain) is not int or not 1 <= retain <= 365:
        raise RecoveryError()
    identifier = uuid4().hex
    try:
        with service_lock(database.path):
            try:
                # Even an unavailable destination must be visible in Settings.
                attempted = time.time() if now is None else now
                _backup_health(database, identifier, attempted, "running", schedule_fence)
                with backup_lock(destination):
                    bind_destination(database, destination)
                    snapshot_time = time.time() if now is None else now
                    result = _backup(database, destination, now=snapshot_time)
                    verify(result)  # prune only after publication and independent verification
                    completed = time.time() if now is None else now
                    _backup_health(database, identifier, completed, "successful", schedule_fence)
                    # Multiple backups today do not evict yesterday's copy.
                    daily: dict[int, list[tuple[float, Path]]] = {}
                    for candidate in destination.glob("backup-*"):
                        if not re.fullmatch(r"backup-[0-9a-f]{32}", candidate.name):
                            continue
                        try:
                            m = verify(candidate)
                        except (RecoveryError, CredentialError):
                            continue  # never remove an unrecognized or corrupt directory
                        daily.setdefault(int(m["created"] // 86400), []).append(
                            (m["created"], candidate)
                        )
                    # Keep the new copy and defer pruning if the clock moved backwards.
                    if any(
                        created > snapshot_time
                        for copies in daily.values()
                        for created, _ in copies
                    ):
                        _retention_health(database, identifier, "held")
                        return result
                    keep_days = sorted(daily, reverse=True)[:retain]
                    for day, copies in daily.items():
                        newest = (
                            result
                            if any(path == result for _, path in copies)
                            else max(copies, key=lambda item: (item[0], item[1].name))[1]
                        )
                        for _, candidate in copies:
                            if day not in keep_days or candidate != newest:
                                _check_bundle_files(candidate)
                                shutil.rmtree(candidate)
                    _retention_health(database, identifier, "successful")
                    return result
            except BaseException:
                # Keep replacement fenced until failure reporting is finished.
                try:
                    _retention_health(database, identifier, "failed")
                    _backup_health(
                        database,
                        identifier,
                        time.time() if now is None else now,
                        "failed",
                        schedule_fence,
                    )
                except DatabaseError:
                    pass  # An unavailable database cannot promise durable health reporting.
                raise
    except (OSError, sqlite3.Error, CredentialError, DatabaseError, MaintenanceError):
        raise RecoveryError() from None


def quarantine(c: sqlite3.Connection, now: float) -> None:
    c.execute(
        "UPDATE operation_state SET maintenance=1,epoch=epoch+1,restored=?,reconciled=NULL", (now,)
    )
    for table in (*SANITIZED_TABLES, "sync_schedules", "price_schedules"):
        c.execute(f"DELETE FROM {table}")
    # A snapshot may predate the last debit. Preserve longer recorded cooldowns.
    # Later/unknown restrictions still require operator reconciliation offline.
    c.execute(
        "INSERT INTO provider_budget VALUES('steam',?) ON CONFLICT(provider) "
        "DO UPDATE SET next_attempt=max(next_attempt,excluded.next_attempt)",
        (now + 86400,),
    )
    c.execute("UPDATE provider_activations SET enabled=0,revision=revision+1")
    c.execute("UPDATE profile_consent SET status='revoked'")
    c.execute("UPDATE app_users SET enabled=enabled")  # identity and pending-job fences
    c.execute("UPDATE notification_configuration SET enabled=0,revision=revision+1")
    c.execute("UPDATE delivery_outbox SET state='cancelled',lease=NULL,outcome='restored'")
    c.execute("UPDATE sync_jobs SET state='cancelled',lease=NULL,fence=fence+1,outcome='cancelled'")
    c.execute("UPDATE sync_health SET outcome='cancelled' WHERE outcome='running'")
    c.execute(
        "UPDATE enrichment_jobs SET state='cancelled',lease=NULL,payload=NULL,outcome='cancelled'"
    )
    c.execute(
        "UPDATE price_jobs SET state='cancelled',lease=NULL,fence=fence+1,outcome='cancelled'"
    )
    c.execute(
        "UPDATE maintenance_schedules SET lease=NULL,fence=fence+1,"
        "due=?+cadence,outcome='restored'",
        (now,),
    )


def restore(database: Database, bundle: Path, rollback_directory: Path) -> None:
    """Offline only. Existing current state must be valid and is snapshotted first."""
    staged = database.path.with_name(".restore-" + uuid4().hex)
    prior = database.path.with_name(".rollback-" + uuid4().hex)
    published = False
    try:
        local_filesystem(database.path)
        local_filesystem(bundle)
        with service_lock(database.path, exclusive=True), directory(database.path.parent) as parent:
            verify(bundle)
            # A fresh isolated host may have no current DB; invalid existing state needs
            # separate operator salvage, not silent overwrite.
            state = database.status()
            if state != DatabaseState.ABSENT:
                if state not in (DatabaseState.INITIALIZED, DatabaseState.OUTDATED):
                    raise RecoveryError()
                with backup_lock(rollback_directory):
                    bind_destination(database, rollback_directory)
                    verify(_backup(database, rollback_directory, now=time.time()))
            _snapshot(Database(bundle / "database.sqlite3"), staged)
            candidate = Database(staged)
            candidate.migrate()  # migration failure cannot touch the current file
            with candidate.transaction(write=True) as c:
                quarantine(c, time.time())
            if candidate.status() != DatabaseState.INITIALIZED:
                raise RecoveryError()
            with protected_file(staged) as fd:
                os.fsync(fd)
            # Reject outstanding SQLite sidecars; service/worker lock is already exclusive.
            if any(
                database.path.with_name(database.path.name + suffix).exists(follow_symlinks=False)
                for suffix in ("-wal", "-shm", "-journal")
            ):
                raise RecoveryError()
            if state != DatabaseState.ABSENT:
                os.link(database.path, prior)  # same filesystem rollback inode
            try:
                os.replace(staged, database.path)
                published = True
                os.fsync(parent)
                if database.status() != DatabaseState.INITIALIZED:
                    raise RecoveryError()
            except BaseException:
                if prior.exists():
                    # rename(a,b) is a no-op when both names already refer to the
                    # same inode (failure before publication). Remove that extra
                    # link explicitly, or protected-file checks reject the retry.
                    if database.path.exists() and os.path.samefile(prior, database.path):
                        prior.unlink()
                    else:
                        os.replace(prior, database.path)
                    os.fsync(parent)
                elif published:
                    database.path.unlink()
                    os.fsync(parent)
                raise
            prior.unlink(missing_ok=True)
            os.fsync(parent)
    except (OSError, sqlite3.Error, CredentialError, DatabaseError, MaintenanceError):
        raise RecoveryError() from None
    finally:
        staged.unlink(missing_ok=True)
        # Preserve prior if rollback itself failed: never remove last recoverable state.
