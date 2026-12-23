"""Disposable backup, restore and interrupted-operation regressions."""

import hashlib
import json
import os

import pytest

from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.operations import Operations
from steamcompass.recovery import RecoveryError, backup, restore, verify


@pytest.fixture
def storage(tmp_path):
    db = Database(tmp_path / "data" / "app.sqlite3")
    db.initialize()
    copies = tmp_path / "copies"
    copies.mkdir(mode=0o700)
    return db, copies


def test_database_refuses_hard_link_aliases_with_independent_service_locks(storage):
    db, _ = storage
    alias = db.path.with_name("second.sqlite3")
    os.link(db.path, alias)
    before = db.path.read_bytes()
    for path in (alias, db.path):
        assert Database(path).status() == DatabaseState.UNAVAILABLE
        with pytest.raises(DatabaseError):
            Database(path).migrate()
    assert db.path.read_bytes() == before


@pytest.mark.parametrize("suffix", ["", "-journal", "-shm", "-wal"])
def test_fresh_restore_refuses_dangling_database_or_sidecar_link(storage, tmp_path, suffix):
    db, copies = storage
    bundle = backup(db, copies)
    target = Database(tmp_path / "fresh" / "app.sqlite3")
    target.path.parent.mkdir(mode=0o700)
    link = target.path.with_name(target.path.name + suffix)
    link.symlink_to("missing")
    with pytest.raises(RecoveryError):
        restore(target, bundle, copies)
    assert link.is_symlink()
    assert not target.path.exists()
    verify(bundle)


@pytest.mark.parametrize("extra", ["operator-notes.txt", "database.sqlite3-journal"])
def test_unexpected_file_excludes_bundle_from_restore_and_pruning(storage, extra):
    db, copies = storage
    prior = backup(db, copies, now=1000)
    (prior / extra).write_text("preserve me")
    before = db.path.read_bytes()
    with pytest.raises(RecoveryError):
        restore(db, prior, copies)
    assert db.path.read_bytes() == before
    verify(backup(db, copies, now=90000, retain=1))
    assert (prior / extra).read_text() == "preserve me"


def test_operator_renamed_bundle_stays_verifiable_outside_automatic_pruning(storage):
    db, copies = storage
    prior = backup(db, copies, now=1000)
    renamed = prior.rename(copies / "backup-before-upgrade")
    verify(backup(db, copies, now=90000, retain=1))
    assert verify(renamed)["created"] == 1000


@pytest.mark.parametrize("fault", ["duplicate", "huge", "nested"])
def test_broken_manifest_does_not_interrupt_scheduled_backups(storage, fault):
    db, copies = storage
    prior = backup(db, copies, now=1000)
    manifest = prior / "manifest.json"
    body = manifest.read_text()
    if fault == "duplicate":
        body = '{"keys_included":true,' + body[1:]
    elif fault == "huge":
        body = body.replace("1000", "9" * 500, 1)
    else:
        body = "[" * 1800 + "]" * 1800
    manifest.write_text(body)
    with pytest.raises(RecoveryError):
        verify(prior)
    op = Operations(db, copies, clock=lambda: 90000, backup_copies=1)
    assert op.tick() == 2
    assert manifest.read_text() == body
    (current,) = (p for p in copies.glob("backup-*") if p != prior)
    assert verify(current)["created"] == 90000
    with db.transaction() as c:
        assert (
            c.execute("SELECT outcome FROM maintenance_schedules WHERE kind='backup'").fetchone()[0]
            == "successful"
        )


def test_verify_checks_actual_session_sanitization(storage):
    db, copies = storage
    bundle = backup(db, copies)
    snapshot = Database(bundle / "database.sqlite3")
    with snapshot.transaction(write=True) as c:
        c.execute("INSERT INTO browser_csrf VALUES('synthetic',123)")
    manifest = bundle / "manifest.json"
    obj = json.loads(manifest.read_text())
    obj.update(
        size=snapshot.path.stat().st_size,
        sha256=hashlib.sha256(snapshot.path.read_bytes()).hexdigest(),
    )
    manifest.write_text(json.dumps(obj))
    with pytest.raises(RecoveryError):
        verify(bundle)


def test_restore_preserves_distinct_maintenance_intervals_and_holds_worker(storage):
    db, copies = storage
    with db.transaction(write=True) as c:
        c.execute("UPDATE maintenance_schedules SET cadence=3600,lease=42 WHERE kind='backup'")
        c.execute(
            "UPDATE maintenance_schedules SET cadence=604800,enabled=0 WHERE kind='retention'"
        )
    restore(db, backup(db, copies), copies)
    with Database(db.path).transaction() as c:
        restored = c.execute("SELECT restored FROM operation_state").fetchone()[0]
        rows = c.execute(
            "SELECT kind,enabled,cadence,due,lease,outcome FROM maintenance_schedules ORDER BY kind"
        ).fetchall()
        assert [tuple(r) for r in rows] == [
            ("backup", 1, 3600, restored + 3600, None, "restored"),
            ("retention", 0, 604800, restored + 604800, None, "restored"),
        ]
    assert Operations(db, copies, clock=lambda: restored + 7200).tick() == 0
