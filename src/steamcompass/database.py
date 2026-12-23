"""Explicit, local SQLite lifecycle. Errors deliberately omit paths and SQL data."""

import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from steamcompass.migrations import HISTORY_SQL, MIGRATIONS, Migration

APPLICATION_ID = 0x53434D50  # SCMP, private file-format marker, not a security boundary
BUSY_TIMEOUT_MS = 1000


class DatabaseState(StrEnum):
    ABSENT = "absent"
    INITIALIZED = "initialized"
    OUTDATED = "outdated"
    NEWER = "newer unsupported"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"
    BUSY = "busy"
    CONSTRAINT = "constraint rejected"


class DatabaseError(Exception):
    def __init__(self, state: DatabaseState) -> None:
        self.state = state
        super().__init__(f"Database {state.value}")


def _translate(exc: sqlite3.Error) -> DatabaseError:
    code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
    if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return DatabaseError(DatabaseState.BUSY)
    if isinstance(exc, sqlite3.IntegrityError):
        return DatabaseError(DatabaseState.CONSTRAINT)
    if code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_SCHEMA):
        return DatabaseError(DatabaseState.INVALID)
    return DatabaseError(DatabaseState.UNAVAILABLE)


def _catalog(connection: sqlite3.Connection) -> list[tuple[str, str, str, str]]:
    return [
        tuple(row)
        for row in connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_schema "
            "WHERE name NOT GLOB 'sqlite_*' ORDER BY type, name"
        )
    ]


@lru_cache(maxsize=16)
def _expected_catalog(migrations: tuple[Migration, ...]) -> list[tuple[str, str, str, str]]:
    connection = sqlite3.connect(":memory:", autocommit=True)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(HISTORY_SQL)
        for migration in migrations:
            for statement in migration.statements:
                connection.execute(statement)
        return _catalog(connection)
    except sqlite3.Error:
        raise DatabaseError(DatabaseState.INVALID) from None
    finally:
        connection.close()


class Database:
    """One connection per transaction, owned and closed by its calling thread."""

    def __init__(self, path: Path, *, busy_timeout_ms: int = BUSY_TIMEOUT_MS) -> None:
        if (
            not isinstance(path, Path)
            or not path.is_absolute()
            or "\x00" in str(path)
            or type(busy_timeout_ms) is not int
            or not 0 <= busy_timeout_ms <= 5000
        ):
            raise DatabaseError(DatabaseState.UNAVAILABLE)
        self.path = path
        self.busy_timeout_ms = busy_timeout_ms

    @contextmanager
    def _connection(self, *, readonly: bool = False) -> Iterator[sqlite3.Connection]:
        connection = None
        try:
            try:
                file_stat = self.path.lstat()
            except FileNotFoundError:
                raise DatabaseError(DatabaseState.ABSENT) from None
            # Hard-link aliases would use distinct service locks and SQLite journals.
            if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_nlink != 1:
                raise DatabaseError(DatabaseState.UNAVAILABLE)
            if sqlite3.sqlite_version_info < (3, 37, 0):
                raise DatabaseError(DatabaseState.UNAVAILABLE)
            # mode=rw/ro never creates a file; only initialize() may create one.
            uri = self.path.as_uri() + ("?mode=ro" if readonly else "?mode=rw")
            connection = sqlite3.connect(
                uri, uri=True, timeout=self.busy_timeout_ms / 1000, autocommit=True
            )
            connection.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("PRAGMA trusted_schema=OFF")
            if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                raise DatabaseError(DatabaseState.UNAVAILABLE)
            yield connection
        except sqlite3.Error as exc:
            raise _translate(exc) from None
        except OSError:
            raise DatabaseError(DatabaseState.UNAVAILABLE) from None
        finally:
            if connection is not None:
                connection.close()  # rollback uncommitted work even on BaseException

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with self._connection(readonly=not write) as connection:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield connection
                connection.execute("COMMIT")
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise

    def _version(self, connection: sqlite3.Connection, migrations: tuple[Migration, ...]) -> int:
        if connection.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise DatabaseError(DatabaseState.INVALID)
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(migrations):
            raise DatabaseError(DatabaseState.NEWER)
        if version < 1:
            raise DatabaseError(DatabaseState.INVALID)
        if _catalog(connection) != _expected_catalog(migrations[:version]):
            raise DatabaseError(DatabaseState.INVALID)
        try:
            history = connection.execute(
                "SELECT version, checksum FROM schema_history ORDER BY version"
            ).fetchall()
        except sqlite3.Error:
            raise DatabaseError(DatabaseState.INVALID) from None
        if [(row[0], row[1]) for row in history] != [
            (migration.version, migration.checksum) for migration in migrations[:version]
        ]:
            raise DatabaseError(DatabaseState.INVALID)
        # Catalog checks, SQLite integrity and foreign keys all allow the loss
        # of singleton controls. Refuse that state before normal use or upgrade.
        if (
            version >= 4
            and not connection.execute("SELECT 1 FROM auth_state WHERE id=1").fetchone()
        ):
            raise DatabaseError(DatabaseState.INVALID)
        if version >= 20:
            if not connection.execute("SELECT 1 FROM operation_state WHERE id=1").fetchone():
                raise DatabaseError(DatabaseState.INVALID)
            if {r[0] for r in connection.execute("SELECT kind FROM maintenance_schedules")} != {
                "backup",
                "retention",
            }:
                raise DatabaseError(DatabaseState.INVALID)
        return int(version)

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        """Trusted persistence primitive; never expose the connection through a web API."""
        with self._transaction(write=write) as connection:
            if self._version(connection, MIGRATIONS) != len(MIGRATIONS):
                raise DatabaseError(DatabaseState.OUTDATED)
            if connection.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                raise DatabaseError(DatabaseState.INVALID)
            yield connection

    def status(self, *, migrations: tuple[Migration, ...] = MIGRATIONS) -> DatabaseState:
        try:
            with self._transaction() as connection:
                version = self._version(connection, migrations)
                if connection.execute("PRAGMA quick_check").fetchall()[0][0] != "ok":
                    return DatabaseState.INVALID
                if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    return DatabaseState.INVALID
                if connection.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                    return DatabaseState.INVALID
                return (
                    DatabaseState.INITIALIZED
                    if version == len(migrations)
                    else DatabaseState.OUTDATED
                )
        except DatabaseError as exc:
            return exc.state
        except OSError:
            return DatabaseState.UNAVAILABLE

    def initialize(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(descriptor)
        except FileExistsError:
            state = self.status()
            if state != DatabaseState.INITIALIZED:
                raise DatabaseError(state) from None
            return
        except OSError:
            raise DatabaseError(DatabaseState.UNAVAILABLE) from None
        self._migrate(MIGRATIONS, fresh=True)

    def migrate(self) -> None:
        self._migrate(MIGRATIONS)

    def _migrate(self, migrations: tuple[Migration, ...], *, fresh: bool = False) -> None:
        if [m.version for m in migrations] != list(range(1, len(migrations) + 1)):
            raise DatabaseError(DatabaseState.INVALID)
        with self._transaction(write=True) as connection:
            if fresh:
                if (
                    _catalog(connection)
                    or connection.execute("PRAGMA application_id").fetchone()[0]
                ):
                    raise DatabaseError(DatabaseState.INVALID)
                connection.execute(f"PRAGMA application_id={APPLICATION_ID}")
                connection.execute(HISTORY_SQL)
                version = 0
            else:
                version = self._version(connection, migrations)
                if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise DatabaseError(DatabaseState.INVALID)
            if connection.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                raise DatabaseError(DatabaseState.INVALID)
            for migration in migrations[version:]:
                # execute() each statement: executescript() can commit an open transaction.
                for statement in migration.statements:
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_history(version, checksum, applied_at) VALUES (?, ?, ?)",
                    (migration.version, migration.checksum, datetime.now(UTC).isoformat()),
                )
                connection.execute(f"PRAGMA user_version={migration.version}")
            self._version(connection, migrations)
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise DatabaseError(DatabaseState.INVALID)
