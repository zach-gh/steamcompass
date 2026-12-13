import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.migrations import MIGRATIONS, Migration


@pytest.fixture
def database(tmp_path):
    db = Database(tmp_path / "database.sqlite3")
    db.initialize()
    return db


def test_explicit_init_status_and_repeat(tmp_path):
    path = tmp_path / "new" / "database.sqlite3"
    db = Database(path)
    assert db.status() == DatabaseState.ABSENT
    assert not path.parent.exists()
    with pytest.raises(DatabaseError) as error:
        db.migrate()
    assert error.value.state == DatabaseState.ABSENT
    assert not path.exists()
    db.initialize()
    assert db.status() == DatabaseState.INITIALIZED
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    before = path.read_bytes()
    db.initialize()
    db.migrate()
    assert before == path.read_bytes()


@pytest.mark.parametrize("contents", [b"", b"not a database"])
def test_invalid_files_unchanged(tmp_path, contents):
    path = tmp_path / "invalid.sqlite3"
    path.write_bytes(contents)
    db = Database(path)
    assert db.status() == DatabaseState.INVALID
    with pytest.raises(DatabaseError):
        db.initialize()
    assert path.read_bytes() == contents


def test_unrelated_database_unchanged(tmp_path):
    path = tmp_path / "unrelated.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")
    before = path.read_bytes()
    db = Database(path)
    assert db.status() == DatabaseState.INVALID
    with pytest.raises(DatabaseError):
        db.migrate()
    assert path.read_bytes() == before


def test_database_does_not_follow_link_to_valid_database(database):
    linked = database.path.with_name("linked.sqlite3")
    linked.symlink_to(database.path)
    db = Database(linked)
    before = database.path.read_bytes()
    assert db.status() == DatabaseState.UNAVAILABLE
    with pytest.raises(DatabaseError, match="unavailable"):
        db.initialize()
    assert database.path.read_bytes() == before


def test_unavailable(tmp_path):
    assert Database(tmp_path).status() == DatabaseState.UNAVAILABLE
    with pytest.raises(DatabaseError):
        Database(tmp_path / "missing" / "db.sqlite3").migrate()


def test_foreign_keys_durability_and_cleanup(database):
    connections = []
    for write in (True, False, True):
        with database.transaction(write=write) as connection:
            connections.append(connection)
            assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
            assert connection.execute("PRAGMA synchronous").fetchone()[0] == 2
            assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
            assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 1000
    for connection in connections:
        with pytest.raises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")
    with pytest.raises(DatabaseError) as error, database.transaction(write=True) as connection:
        connection.execute("INSERT INTO profile_assignments VALUES (99,99)")
    assert error.value.state == DatabaseState.CONSTRAINT


def test_transaction_rollback_and_close(database):
    with pytest.raises(RuntimeError), database.transaction(write=True) as connection:
        connection.execute("INSERT INTO app_users VALUES (1,'synthetic','standard',1)")
        raise RuntimeError("synthetic failure")
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")
    with database.transaction() as other:
        assert other.execute("SELECT count(*) FROM app_users").fetchone()[0] == 0


def test_newer_and_inconsistent_history(database):
    with database.transaction(write=True) as connection:
        connection.execute("PRAGMA user_version=999")
    assert database.status() == DatabaseState.NEWER
    with pytest.raises(DatabaseError) as error:
        database.migrate()
    assert error.value.state == DatabaseState.NEWER
    with sqlite3.connect(database.path) as connection:
        connection.execute(f"PRAGMA user_version={len(MIGRATIONS)}")
        connection.execute("UPDATE schema_history SET checksum=?", ("0" * 64,))
    assert database.status() == DatabaseState.INVALID
    with pytest.raises(DatabaseError):
        database.migrate()


def test_schema_tampering_rejected(database):
    with database.transaction(write=True) as connection:
        connection.execute("DROP TABLE annotations")
    assert database.status() == DatabaseState.INVALID


def test_upgrade_order_idempotence_and_preservation(database):
    with database.transaction(write=True) as connection:
        connection.execute("INSERT INTO app_users VALUES (1,'synthetic','standard',1)")
    second = Migration(
        len(MIGRATIONS) + 1,
        (
            "CREATE TABLE synthetic_upgrade(value TEXT) STRICT",
            "INSERT INTO synthetic_upgrade VALUES ('preserved')",
        ),
    )
    third = Migration(
        len(MIGRATIONS) + 2, ("ALTER TABLE synthetic_upgrade ADD COLUMN extra INTEGER",)
    )
    sequence = (*MIGRATIONS, second, third)
    assert database.status(migrations=sequence) == DatabaseState.OUTDATED
    database._migrate(sequence)
    database._migrate(sequence)
    assert database.status(migrations=sequence) == DatabaseState.INITIALIZED
    with database._transaction() as connection:
        assert connection.execute("SELECT username FROM app_users").fetchone()[0] == "synthetic"
        assert connection.execute("SELECT * FROM synthetic_upgrade").fetchone()[0] == "preserved"
        assert [
            row[0]
            for row in connection.execute("SELECT version FROM schema_history ORDER BY version")
        ] == list(range(1, len(MIGRATIONS) + 3))
    with pytest.raises(DatabaseError):
        database._migrate((*MIGRATIONS, third, second))
    changed = replace(second, statements=("SELECT 1",))
    assert database.status(migrations=(*MIGRATIONS, changed, third)) == DatabaseState.INVALID


def test_failed_migration_rolls_back_ddl_data_and_version(database):
    with database.transaction(write=True) as connection:
        connection.execute("INSERT INTO app_users VALUES (1,'synthetic','standard',1)")
    failure = Migration(
        len(MIGRATIONS) + 1,
        (
            "CREATE TABLE synthetic_partial(value TEXT) STRICT",
            "UPDATE app_users SET username='changed' WHERE id=1",
            "INSERT INTO table_that_does_not_exist VALUES (1)",
        ),
    )
    with pytest.raises(DatabaseError):
        database._migrate((*MIGRATIONS, failure))
    assert database.status() == DatabaseState.INITIALIZED
    with database.transaction() as connection:
        assert connection.execute("SELECT username FROM app_users").fetchone()[0] == "synthetic"
        assert (
            connection.execute(
                "SELECT count(*) FROM sqlite_schema WHERE name='synthetic_partial'"
            ).fetchone()[0]
            == 0
        )
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
        assert connection.execute("SELECT count(*) FROM schema_history").fetchone()[0] == len(
            MIGRATIONS
        )


def test_busy_is_bounded_and_recoverable(database):
    contender = Database(database.path, busy_timeout_ms=30)
    with database.transaction(write=True):
        with pytest.raises(DatabaseError) as error:
            contender.migrate()
        assert error.value.state == DatabaseState.BUSY
    contender.migrate()
    assert contender.status() == DatabaseState.INITIALIZED


def test_concurrent_migration_serializes(database):
    sequence = (
        *MIGRATIONS,
        Migration(len(MIGRATIONS) + 1, ("CREATE TABLE synthetic_once(value INTEGER) STRICT",)),
    )

    def run():
        Database(database.path)._migrate(sequence)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: run(), range(2)))
    assert database.status(migrations=sequence) == DatabaseState.INITIALIZED
    with database._transaction() as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM schema_history WHERE version=?", (len(MIGRATIONS) + 1,)
            ).fetchone()[0]
            == 1
        )


def test_process_kill_rolls_back_uncommitted_write(database):
    # Actual subprocess interruption, separate from ordinary exception rollback tests.
    script = """
import signal, sys
from pathlib import Path
from steamcompass.database import Database
with Database(Path(sys.argv[1])).transaction(write=True) as connection:
    connection.execute("INSERT INTO app_users VALUES (1,'uncommitted','standard',1)")
    print('ready', flush=True)
    signal.pause()
"""
    child = subprocess.Popen(
        [sys.executable, "-c", script, str(database.path)], stdout=subprocess.PIPE, text=True
    )
    try:
        import select

        assert select.select([child.stdout], [], [], 10)[0], (
            "child failed to reach write checkpoint"
        )
        assert child.stdout.readline().strip() == "ready"
        child.kill()
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        child.stdout.close()
    assert database.status() == DatabaseState.INITIALIZED
    with database.transaction() as connection:
        assert connection.execute("SELECT count(*) FROM app_users").fetchone()[0] == 0
    assert not os.path.exists(str(database.path) + "-wal")


def test_concurrent_initialization_has_one_valid_result(tmp_path):
    path = tmp_path / "database.sqlite3"

    def run():
        try:
            Database(path).initialize()
            return "initialized"
        except DatabaseError as error:
            return error.state.value

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    assert "initialized" in results
    assert set(results) <= {"initialized", "invalid", "busy"}
    assert Database(path).status() == DatabaseState.INITIALIZED


def test_uri_path_characters_cannot_change_open_mode(tmp_path):
    path = tmp_path / "synthetic?mode=memory#marker.sqlite3"
    database = Database(path)
    database.initialize()
    assert database.status() == DatabaseState.INITIALIZED
    assert path.exists()


def test_noninternal_sqlite_prefix_table_is_not_ignored(database):
    with database.transaction(write=True) as connection:
        connection.execute("CREATE TABLE sqliteXunrelated(value TEXT)")
    assert database.status() == DatabaseState.INVALID


def test_nonregular_file_rejected_without_blocking(tmp_path):
    path = tmp_path / "synthetic-fifo"
    os.mkfifo(path)
    assert Database(path).status() == DatabaseState.UNAVAILABLE


def test_missing_history_and_ledger_gaps(database):
    with database.transaction(write=True) as connection:
        connection.execute("DELETE FROM schema_history")
    assert database.status() == DatabaseState.INVALID
    with pytest.raises(DatabaseError):
        database.migrate()


def test_commit_contention_rolls_back_without_partial_write(database):
    contender = Database(database.path, busy_timeout_ms=30)
    with database.transaction() as reader:
        assert reader.execute("SELECT count(*) FROM app_users").fetchone()[0] == 0
        with pytest.raises(DatabaseError) as error, contender.transaction(write=True) as writer:
            writer.execute("INSERT INTO app_users VALUES (1,'synthetic','standard',1)")
        assert error.value.state == DatabaseState.BUSY
    with database.transaction() as connection:
        assert connection.execute("SELECT count(*) FROM app_users").fetchone()[0] == 0
    database.migrate()


def test_status_does_not_write_and_detects_fk_corruption(database):
    before = database.path.read_bytes()
    assert database.status() == DatabaseState.INITIALIZED
    assert database.path.read_bytes() == before
    with sqlite3.connect(database.path) as connection:
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute("INSERT INTO profile_assignments VALUES (999,999)")
    assert database.status() == DatabaseState.INVALID
    with pytest.raises(DatabaseError):
        database.migrate()
