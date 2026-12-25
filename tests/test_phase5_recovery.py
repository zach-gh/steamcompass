"""Offline recovery failure boundaries with invented local records and no provider network."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth
from steamcompass.config import Settings
from steamcompass.database import Database, DatabaseError
from steamcompass.design_demo import seed
from steamcompass.maintenance import MaintenanceError, service_lock
from steamcompass.migrations import MIGRATIONS, Migration
from steamcompass.recovery import RecoveryError, backup, restore, verify
from steamcompass.web import create_app

SECRET = "synthetic recovery compass voyage"  # pragma: allowlist secret - invented fixture


@pytest.fixture
def ready(tmp_path):
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    copies = tmp_path / "backups"
    copies.mkdir(mode=0o700)
    db = Database(data / "app.sqlite3")
    seed(db, SECRET)
    return db, copies


def test_online_snapshot_sessions_sanitized_restore_maintenance(ready, tmp_path):
    db, copies = ready
    auth = Auth(db)
    session, _ = auth.login("explorer", SECRET, "invented")
    bundle = backup(db, copies)
    m = verify(bundle)
    assert m["schema"] == len(MIGRATIONS) and not m["keys_included"]
    snapshot = Database(bundle / "database.sqlite3")
    with snapshot.transaction() as c:
        assert not c.execute("SELECT 1 FROM sessions").fetchone()
        assert not c.execute("SELECT 1 FROM auth_tokens").fetchone()
        count = c.execute("SELECT count(*) FROM library").fetchone()[0]
    with db.transaction() as c:
        assert c.execute(
            "SELECT completed FROM backup_history WHERE origin='manual' AND outcome='successful'"
        ).fetchone()[0]
    # A fresh host-equivalent restore does not need a pre-existing live DB.
    fresh = tmp_path / "fresh"
    fresh.mkdir(mode=0o700)
    target = Database(fresh / "app.sqlite3")
    restore(target, bundle, copies)
    with target.transaction() as c:
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM library").fetchone()[0] == count
        assert not c.execute("SELECT 1 FROM profile_consent WHERE status='granted'").fetchone()
        assert not c.execute("SELECT 1 FROM sessions").fetchone()
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        assert not c.execute("SELECT 1 FROM delivery_outbox WHERE state='pending'").fetchone()
    with TestClient(
        create_app(Settings(database_path=target.path)), base_url="http://127.0.0.1:8000"
    ) as client:
        assert client.get("/login").status_code == 503
        assert client.get("/health").status_code == 200
    assert auth.resolve(session) is not None  # original service was not touched


@pytest.mark.parametrize("fault", ["checksum", "manifest", "newer", "mode", "symlink", "hardlink"])
def test_bad_snapshot_refused_without_touching_live(ready, tmp_path, fault):
    db, copies = ready
    bundle = backup(db, copies)
    source = bundle / "database.sqlite3"
    if fault == "checksum":
        with source.open("r+b") as stream:
            stream.write(b"broken")
    elif fault == "manifest":
        (bundle / "manifest.json").write_text("{}")
    elif fault == "newer":
        p = bundle / "manifest.json"
        obj = json.loads(p.read_text())
        obj["schema"] = len(MIGRATIONS) + 1
        p.write_text(json.dumps(obj))
    elif fault == "mode":
        source.chmod(0o644)
    elif fault == "symlink":
        moved = tmp_path / "substituted"
        source.rename(moved)
        source.symlink_to(moved)
    else:
        os.link(source, tmp_path / "linked")
    before = db.path.read_bytes()
    with pytest.raises(RecoveryError):
        restore(db, bundle, copies)
    assert db.path.read_bytes() == before


def test_running_service_blocks_restore(ready):
    db, copies = ready
    bundle = backup(db, copies)
    before = db.path.read_bytes()
    with service_lock(db.path), pytest.raises(RecoveryError):
        restore(db, bundle, copies)
    assert db.path.read_bytes() == before


def test_backup_refused_during_maintenance_does_not_record_health(ready, monkeypatch):
    db, copies = ready

    def unexpected_health_write(*args):
        pytest.fail("backup wrote health without the service lock")

    monkeypatch.setattr("steamcompass.recovery._backup_health", unexpected_health_write)
    monkeypatch.setattr("steamcompass.recovery._retention_health", unexpected_health_write)
    with service_lock(db.path, exclusive=True), pytest.raises(RecoveryError):
        backup(db, copies)
    assert not list(copies.iterdir())


def test_backup_failure_records_health_before_releasing_service_lock(ready, monkeypatch):
    import steamcompass.recovery as recovery

    db, copies = ready
    original = recovery._retention_health

    def fail_snapshot(source, target):
        raise OSError("synthetic snapshot failure")

    def check_lock(database, identifier, outcome):
        assert outcome == "failed"
        with pytest.raises(MaintenanceError), service_lock(database.path, exclusive=True):
            pytest.fail("restore could start before backup failure reporting completed")
        original(database, identifier, outcome)

    monkeypatch.setattr(recovery, "_snapshot", fail_snapshot)
    monkeypatch.setattr(recovery, "_retention_health", check_lock)
    with pytest.raises(RecoveryError):
        backup(db, copies)
    with db.transaction() as c:
        assert tuple(
            c.execute("SELECT outcome,retention_state FROM backup_history").fetchone()
        ) == (
            "failed",
            "failed",
        )


def test_failed_atomic_publication_rolls_back(ready, monkeypatch):
    db, copies = ready
    bundle = backup(db, copies)
    before = db.path.read_bytes()
    replace = os.replace
    failed = False

    def fail_once(source, dest, **kw):
        nonlocal failed
        if Path(source).name.startswith(".restore-") and not failed:
            failed = True
            raise OSError("invented local publication failure")
        return replace(source, dest, **kw)

    monkeypatch.setattr(os, "replace", fail_once)
    with pytest.raises(RecoveryError):
        restore(db, bundle, copies)
    assert failed and db.path.read_bytes() == before
    assert db.path.stat().st_nlink == 1
    assert not list(db.path.parent.glob(".rollback-*"))
    assert not list(db.path.parent.glob(".restore-*"))
    restore(db, bundle, copies)  # A failed publication must not poison the next restore.
    with db.transaction() as c:
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1


@pytest.mark.parametrize("fault", ["disk-full", "interrupt"])
def test_failed_backup_keeps_last_and_removes_staging(ready, monkeypatch, fault):
    import steamcompass.recovery as recovery

    db, copies = ready
    prior = backup(db, copies)

    def failed(*a, **kw):
        if fault == "interrupt":
            raise KeyboardInterrupt
        raise OSError(28, "invented disk full")

    monkeypatch.setattr(recovery, "_snapshot", failed)
    with pytest.raises(KeyboardInterrupt if fault == "interrupt" else RecoveryError):
        backup(db, copies)
    verify(prior)
    assert not list(copies.glob(".pending-*"))


def test_backup_during_active_writes_and_daily_retention(ready):
    db, copies = ready

    def write():
        for i in range(10):
            with db.transaction(write=True) as c:
                c.execute("UPDATE annotations SET note=?", ("invented-" + str(i),))

    with ThreadPoolExecutor(max_workers=1) as pool:
        writer = pool.submit(write)
        bundle = backup(db, copies, now=1800000000)
        writer.result()
    verify(bundle)
    for day in range(1, 4):
        backup(db, copies, retain=2, now=1800000000 + day * 86400)
    assert len(list(copies.glob("backup-*"))) == 2


def test_immutable19_upgrade_failed20_atomicity(tmp_path):
    frozen = json.loads(
        (Path(__file__).parent / "fixtures/phase4-final-migrations.json").read_text()
    )
    assert {str(m.version): m.checksum for m in MIGRATIONS[:19]} == frozen
    db = Database(tmp_path / "upgrade.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:19], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
    broken = Migration(20, (*MIGRATIONS[19].statements, "SELECT invented_failure()"))
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:19], broken))
    with db._connection() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 19
        assert c.execute("SELECT steamid FROM steam_profiles").fetchone()[0] == "10001"
    db.migrate()
    with db.transaction() as c:
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 0


def test_restore_ciphertext_with_correct_missing_and_recovered_key(ready, tmp_path):
    from steamcompass.credentials import CredentialError, ProtectedVault

    db, copies = ready
    auth = Auth(db)
    token, csrf = auth.login("explorer", SECRET, "invented")
    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    vault = ProtectedVault(db, auth, keys)
    vault.initialize(token, csrf)
    invented = "invented-vault-recovery-example-only"
    vault.replace(token, csrf, "steam", "api-key", invented)
    bundle = backup(db, copies)
    assert invented.encode() not in (bundle / "database.sqlite3").read_bytes()
    target_folder = tmp_path / "recovered"
    target_folder.mkdir(mode=0o700)
    target = Database(target_folder / "app.sqlite3")
    restore(target, bundle, copies)
    recovered = ProtectedVault(target, Auth(target), keys)
    assert recovered.dispatch_secret("steam", "api-key", mock=True).value == invented
    encoded = (keys / "keyring.json").read_bytes()
    (keys / "keyring.json").unlink()
    with pytest.raises(CredentialError):
        recovered.dispatch_secret("steam", "api-key", mock=True)
    assert not (keys / "keyring.json").exists()  # never silently regenerate
    (keys / "keyring.json").write_bytes(encoded)
    (keys / "keyring.json").chmod(0o600)
    assert recovered.dispatch_secret("steam", "api-key", mock=True).value == invented


def test_supported_schema19_snapshot_restore_migrates_under_hold(tmp_path):
    old_dir = tmp_path / "old"
    old_dir.mkdir(mode=0o700)
    db = Database(old_dir / "app.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:19], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
    copies = tmp_path / "copies"
    copies.mkdir(mode=0o700)
    bundle = backup(db, copies)
    assert verify(bundle)["schema"] == 19
    fresh = tmp_path / "fresh"
    fresh.mkdir(mode=0o700)
    restored = Database(fresh / "app.sqlite3")
    restore(restored, bundle, copies)
    with restored.transaction() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
        assert c.execute("SELECT steamid FROM steam_profiles").fetchone()[0] == "10001"
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1


def test_restore_migration_failure_never_replaces_current(ready, monkeypatch):
    from steamcompass.database import DatabaseState

    db, copies = ready
    bundle = backup(db, copies)
    before = db.path.read_bytes()

    def failed(self):
        raise DatabaseError(DatabaseState.INVALID)

    monkeypatch.setattr(Database, "migrate", failed)
    with pytest.raises(RecoveryError):
        restore(db, bundle, copies)
    assert db.path.read_bytes() == before
    assert not list(db.path.parent.glob(".restore-*"))


def test_offline_explicit_lost_key_discard_never_overwrites_material(ready, tmp_path):
    from steamcompass.credentials import CredentialError, ProtectedVault, discard_unrecoverable
    from steamcompass.maintenance import MaintenanceError

    db, _ = ready
    auth = Auth(db)
    token, csrf = auth.login("explorer", SECRET, "invented")
    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    vault = ProtectedVault(db, auth, keys)
    vault.initialize(token, csrf)
    vault.replace(token, csrf, "steam", "api-key", "invented-reentry-test")
    with pytest.raises(CredentialError):
        discard_unrecoverable(db, keys, "wrong")
    with pytest.raises((CredentialError, MaintenanceError)):
        discard_unrecoverable(db, keys, "DISCARD UNRECOVERABLE CREDENTIALS")
    (keys / "keyring.json").write_bytes(b"invented corrupt key material")
    before = (keys / "keyring.json").read_bytes()
    discard_unrecoverable(db, keys, "DISCARD UNRECOVERABLE CREDENTIALS")
    assert (keys / "keyring.json").read_bytes() == before
    with db.transaction() as c:
        assert not c.execute("SELECT 1 FROM credential_state").fetchone()
        assert not c.execute(
            "SELECT 1 FROM provider_credentials WHERE ciphertext IS NOT NULL"
        ).fetchone()


def test_same_timestamp_and_backward_clock_preserve_verified_copy(ready):
    db, copies = ready
    backup(db, copies, now=1800000000)
    current = backup(db, copies, now=1800000000)
    verify(current)
    assert len(list(copies.glob("backup-*"))) == 1
    backward = backup(db, copies, retain=1, now=1799000000)
    verify(backward)
    verify(current)
