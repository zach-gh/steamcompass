"""SC-5-01/02/03: deterministic adverse interleavings and reviewed upgrade boundaries."""

import json
import multiprocessing
import os
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from steamcompass.auth import Auth
from steamcompass.database import Database, DatabaseError
from steamcompass.design_demo import seed
from steamcompass.operations import Operations
from steamcompass.recovery import RecoveryError, backup, backup_lock, restore, verify
from steamcompass.repository import Store
from steamcompass.stewardship import Stewardship

SECRET = "invented closure compass voyage"  # pragma: allowlist secret - authored fixture


@pytest.fixture
def ready(tmp_path):
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    copies = tmp_path / "copies"
    copies.mkdir(mode=0o700)
    db = Database(data / "app.sqlite3")
    seed(db, SECRET)
    auth = Auth(db)
    token, _ = auth.login("explorer", SECRET, "invented-closure")
    return db, copies, auth, token


def test_simultaneous_backups_serialize_snapshot_through_retention(ready, monkeypatch):
    import steamcompass.recovery as r

    db, copies, _, _ = ready
    entered, release, second_started = threading.Event(), threading.Event(), threading.Event()
    original = r._snapshot
    calls = []

    def blocked(source, target):
        calls.append(target)
        if len(calls) == 1:
            entered.set()
            assert release.wait(10)
        original(source, target)

    monkeypatch.setattr(r, "_snapshot", blocked)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(backup, db, copies, now=1800000000)
        assert entered.wait(10)

        def competing():
            second_started.set()
            return backup(db, copies, now=1800000000)

        second = pool.submit(competing)
        assert second_started.wait(10)
        # An independent ordinary write succeeds while the snapshot operation waits.
        with db.transaction(write=True) as c:
            c.execute("UPDATE annotations SET note='invented concurrent write'")
        assert len(calls) == 1
        release.set()
        first.result(timeout=10)
        current = second.result(timeout=10)
    verify(current)
    assert len(calls) == 2 and len(list(copies.glob("backup-*"))) == 1
    with db.transaction() as c:
        assert (
            c.execute("SELECT count(*) FROM backup_history WHERE outcome='successful'").fetchone()[
                0
            ]
            == 2
        )
        assert (
            c.execute(
                "SELECT last_success FROM maintenance_schedules WHERE kind='backup'"
            ).fetchone()[0]
            is None
        )


def _hold_lock(path, entered, release):
    with backup_lock(Path(path)):
        entered.set()
        release.wait(20)


def test_cross_process_interruption_restart_keeps_lock_inode(ready):
    db, copies, _, _ = ready
    ctx = multiprocessing.get_context("fork")
    entered, release = ctx.Event(), ctx.Event()
    child = ctx.Process(target=_hold_lock, args=(str(copies), entered, release))
    child.start()
    try:
        assert entered.wait(10)
        identity = (copies / ".backup-operation.lock").stat().st_ino
        child.terminate()
        child.join(10)
        first = backup(db, copies, now=1800000000)
        verify(first)
        second = backup(db, copies, now=1800086400, retain=1)
        verify(second)
        assert not first.exists()
        assert (copies / ".backup-operation.lock").stat().st_ino == identity
    finally:
        if child.is_alive():
            child.terminate()
            child.join(10)


@pytest.mark.parametrize("unsafe", ["symlink", "hardlink", "mode"])
def test_unsafe_backup_lock_refused_without_publication(ready, tmp_path, unsafe):
    db, copies, _, _ = ready
    lock = copies / ".backup-operation.lock"
    target = tmp_path / "invented-lock"
    target.touch(mode=0o600)
    if unsafe == "symlink":
        lock.symlink_to(target)
    elif unsafe == "hardlink":
        os.link(target, lock)
    else:
        lock.touch(mode=0o644)
    with pytest.raises(RecoveryError):
        backup(db, copies)
    assert not list(copies.glob("backup-*"))


@pytest.mark.parametrize("change", ["disable", "reconfigure", "expire", "failure"])
def test_worker_health_fence_and_independent_artifact_history(ready, monkeypatch, change):
    import steamcompass.recovery as r

    db, copies, auth, token = ready
    entered, release = threading.Event(), threading.Event()
    original = r._snapshot
    now = [1800000000.0]
    op = Operations(db, copies, clock=lambda: now[0])

    def blocked(source, target):
        entered.set()
        assert release.wait(10)
        if change == "failure":
            raise OSError("invented snapshot failure")
        original(source, target)

    monkeypatch.setattr(r, "_snapshot", blocked)
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(op.tick)
        assert entered.wait(10)
        if change in ("disable", "reconfigure"):
            op.configure(token, "backup", change != "disable", 3)
        elif change == "expire":
            now[0] += 301
            # Recover the expired lease without starting another backup now.
            with db.transaction(write=True) as c:
                c.execute("UPDATE maintenance_schedules SET due=?", (now[0] + 86400,))
            assert Operations(db, copies, clock=lambda: now[0]).tick() == 0
        release.set()
        job.result(timeout=10)
    with db.transaction() as c:
        schedule = c.execute("SELECT * FROM maintenance_schedules WHERE kind='backup'").fetchone()
        history = c.execute("SELECT * FROM backup_history").fetchone()
        assert schedule["last_success"] is None
        assert (
            schedule["outcome"]
            == {
                "disable": "configured",
                "reconfigure": "configured",
                "expire": "interrupted",
                "failure": "failed",
            }[change]
        )
        assert history["origin"] == "scheduled"
        assert history["outcome"] == ("failed" if change == "failure" else "successful")
    if change != "failure":
        verify(next(copies.glob("backup-*")))


def test_manual_worker_overlap_preserves_schedule_status(ready, monkeypatch):
    import steamcompass.recovery as r

    db, copies, _, _ = ready
    entered, release = threading.Event(), threading.Event()
    original = r._snapshot
    calls = []

    def blocked(source, target):
        calls.append(target)
        if len(calls) == 1:
            entered.set()
            assert release.wait(10)
        original(source, target)

    monkeypatch.setattr(r, "_snapshot", blocked)
    with ThreadPoolExecutor(2) as pool:
        worker = pool.submit(Operations(db, copies).tick)
        assert entered.wait(10)
        manual = pool.submit(backup, db, copies)
        release.set()
        worker.result(timeout=10)
        verify(manual.result(timeout=10))
    with db.transaction() as c:
        assert (
            c.execute("SELECT outcome FROM maintenance_schedules WHERE kind='backup'").fetchone()[0]
            == "successful"
        )
        assert {
            r[0] for r in c.execute("SELECT origin FROM backup_history WHERE outcome='successful'")
        } == {"manual", "scheduled"}


@pytest.mark.parametrize("version", ["9.0.0", "0.0.0", "0.1.0.dev1", "malformed"])
def test_unreviewed_backup_writer_rejected(ready, version):
    db, copies, _, _ = ready
    bundle = backup(db, copies)
    manifest = bundle / "manifest.json"
    data = json.loads(manifest.read_text())
    data["app_version"] = version
    manifest.write_text(json.dumps(data))
    with pytest.raises(RecoveryError):
        verify(bundle)


def test_compatible_old_writer_not_tied_to_reader_version(ready, monkeypatch, tmp_path):
    import steamcompass.recovery as r
    from steamcompass.migrations import MIGRATIONS, Migration

    _, copies, _, _ = ready
    old = tmp_path / "old20"
    old.mkdir(mode=0o700)
    db = Database(old / "app.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:20], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
    broken = Migration(21, (*MIGRATIONS[20].statements, "SELECT invented_failure()"))
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:20], broken))
    with db._connection() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 20
        assert c.execute("SELECT steamid FROM steam_profiles").fetchone()[0] == "10001"
    bundle = backup(db, copies)
    assert verify(bundle)["schema"] == 20
    monkeypatch.setattr(r, "__version__", "0.1.0.dev1")
    assert verify(bundle)["app_version"] == "0.1.0.dev0"
    fresh = tmp_path / "fresh"
    fresh.mkdir(mode=0o700)
    restored = Database(fresh / "app.sqlite3")
    restore(restored, bundle, copies)
    with restored.transaction() as c:
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1


def test_sqlite_extension_and_catalog_boundaries(ready):
    db, copies, _, _ = ready
    with db._connection() as c:
        assert c.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        assert not c.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION)
    bundle = backup(db, copies)
    snapshot = Database(bundle / "database.sqlite3")
    with snapshot._connection() as c:
        c.execute("CREATE VIRTUAL TABLE injected USING fts5(value)")
    from steamcompass.recovery import checksum, protected_file

    manifest = bundle / "manifest.json"
    data = json.loads(manifest.read_text())
    with protected_file(snapshot.path) as fd:
        data.update(size=os.fstat(fd).st_size, sha256=checksum(fd))
    manifest.write_text(json.dumps(data))
    with pytest.raises((RecoveryError, DatabaseError)):
        verify(bundle)


def test_populated_phase4_phase5_export_and_purge(ready):
    db, _, auth, token = ready
    service = Stewardship(Store(db), auth)
    with db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO devices(profile_id,name,kind,characteristics,revision,context_revision) "
            "SELECT id,'invented device','linux-desktop','{}',1,1 FROM steam_profiles"
        )
        c.execute(
            "INSERT INTO compatibility_rules SELECT l.profile_id,l.appid,d.id,1,"
            "'invented-authority','invented-context',1,1,1,'unknown','invented-contract',1,0 "
            "FROM library l JOIN devices d ON d.profile_id=l.profile_id "
            "WHERE l.appid=(SELECT min(x.appid) FROM library x WHERE x.profile_id=l.profile_id)"
        )
        rule = c.execute("SELECT profile_id,appid,device_id FROM compatibility_rules").fetchone()
        assert rule
        pid = rule[0]
        c.execute(
            "INSERT INTO notification_configuration "
            "VALUES(1,'invented-protected-destination',1,1,1,1)"
        )
        c.execute(
            "INSERT INTO sync_schedules VALUES(1,?,'invented-scope',3600,1,'invented-authz')",
            (pid,),
        )
    result = json.loads(service.export(token, pid, "json"))["records"]
    assert result["compatibility_rules"] and result["notification_preferences"] == [{"enabled": 1}]
    assert all(row["profile_id"] == pid for row in result["compatibility_rules"])
    assert result["sync_schedules"] == [{"scope": "invented-scope", "cadence": 3600.0, "due": 1.0}]
    body = json.dumps(result)
    assert "invented-authority" not in body and "invented-context" not in body
    assert "invented-protected-destination" not in body and "invented-authz" not in body
    with db.transaction() as c:
        other = c.execute("SELECT id FROM steam_profiles WHERE id!=? LIMIT 1", (pid,)).fetchone()[0]
        retained = [
            tuple(r) for r in c.execute("SELECT * FROM library WHERE profile_id=?", (other,))
        ]
    service.delete(token, "profile", pid, "DELETE")
    with db.transaction() as c:
        assert not c.execute(
            "SELECT 1 FROM compatibility_rules WHERE profile_id=?", (pid,)
        ).fetchone()
        assert [
            tuple(r) for r in c.execute("SELECT * FROM library WHERE profile_id=?", (other,))
        ] == retained
        assert not c.execute("PRAGMA foreign_key_check").fetchone()
        assert c.execute(
            "SELECT 1 FROM authorization_revisions WHERE profile_id=?", (pid,)
        ).fetchone()


def test_backup_directory_cannot_mix_databases_or_unattributed_legacy(ready, tmp_path):
    db, copies, _, _ = ready
    prior = backup(db, copies)
    other = tmp_path / "other"
    other.mkdir(mode=0o700)
    other_db = Database(other / "app.sqlite3")
    seed(other_db, SECRET)
    with pytest.raises(RecoveryError):
        backup(other_db, copies, retain=1)
    verify(prior)
    (copies / ".backup-owner").unlink()
    with pytest.raises(RecoveryError):
        backup(db, copies)
    verify(prior)


def test_verified_artifact_survives_retention_failure_with_truthful_history(ready, monkeypatch):
    import steamcompass.recovery as r

    db, copies, _, _ = ready
    prior = backup(db, copies, now=1800000000)
    original = r.shutil.rmtree

    def failed(path, *args, **kwargs):
        if Path(path).name.startswith("backup-"):
            raise OSError("invented retention refusal")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(r.shutil, "rmtree", failed)
    with pytest.raises(RecoveryError):
        backup(db, copies, now=1800086400, retain=1)
    verify(prior)
    assert len(list(copies.glob("backup-*"))) == 2
    with db.transaction() as c:
        row = c.execute("SELECT * FROM backup_history ORDER BY attempted DESC LIMIT 1").fetchone()
        assert row["outcome"] == "successful" and row["retention_state"] == "failed"
