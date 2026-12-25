"""Offline backup reliability and a complete synthetic restore through the protected UI."""

import errno
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from steamcompass import recovery
from steamcompass.alerts import Alerts
from steamcompass.auth import Auth
from steamcompass.config import load_config
from steamcompass.database import Database
from steamcompass.demo_personal import seed_personal
from steamcompass.demo_prices import seed_prices
from steamcompass.operations import LEASE, Operations
from steamcompass.recovery import RecoveryError, backup, restore, verify
from steamcompass.repository import Store
from steamcompass.web import create_app
from tests.test_daily_use_readiness import browser, confirm_cli
from tests.test_phase5_recovery import SECRET
from tests.test_phase5_recovery import ready as ready
from tests.test_web_security import ORIGIN, post


@pytest.fixture
def guarded_subprocess(monkeypatch, isolated_environment):
    # Keep the subprocess network guard first and run the app under test.
    monkeypatch.setenv(
        "PYTHONPATH",
        os.pathsep.join(
            (os.environ["PYTHONPATH"], str(Path(recovery.__file__).resolve().parents[1]))
        ),
    )


@pytest.mark.parametrize("scheduled", [True, False])
def test_unavailable_destination_reports_failure_without_losing_last_copy(ready, scheduled):
    db, copies = ready
    operations = Operations(db, copies, clock=lambda: 1800000000)
    assert operations.tick() == 2
    (prior,) = copies.glob("backup-*")
    missing = copies / "unavailable"
    if scheduled:
        assert Operations(db, missing, clock=lambda: 1800086400).tick() == 2
    else:
        with pytest.raises(RecoveryError):
            backup(db, missing, now=1800086400)
    assert not missing.exists()
    verify(prior)
    with db.transaction() as c:
        latest = c.execute(
            "SELECT origin,outcome,retention_state FROM backup_history "
            "ORDER BY attempted DESC LIMIT 1"
        ).fetchone()
        assert tuple(latest) == ("scheduled" if scheduled else "manual", "failed", "failed")
        assert tuple(
            c.execute(
                "SELECT outcome,last_success FROM maintenance_schedules WHERE kind='backup'"
            ).fetchone()
        ) == ("failed" if scheduled else "successful", 1800000000)
    with browser(db) as client:
        sign_in(client)
        settings = client.get("/settings")
        assert settings.status_code == 200
        assert ("Scheduled" if scheduled else "Manual") + " · failed" in settings.text
        assert str(missing) not in settings.text


@pytest.mark.parametrize("failure", ["interrupted", "no-space"])
def test_completed_staging_publication_failure_preserves_prior_copy(ready, monkeypatch, failure):
    db, copies = ready
    prior = backup(db, copies, now=1800000000)

    def refuse_publication(staging, published):
        assert staging.name.startswith(".pending-") and published.name.startswith("backup-")
        verify(staging)
        if failure == "interrupted":
            raise KeyboardInterrupt
        raise OSError(errno.ENOSPC, "synthetic storage failure")

    with monkeypatch.context() as patch:
        patch.setattr(recovery.os, "rename", refuse_publication)
        with pytest.raises(KeyboardInterrupt if failure == "interrupted" else RecoveryError):
            backup(db, copies, now=1800086400, retain=1)
    assert list(copies.glob("backup-*")) == [prior]
    assert not list(copies.glob(".pending-*"))
    verify(prior)
    verify(backup(db, copies, now=1800086500, retain=1))
    assert not prior.exists()


def test_missing_local_controls_refuse_backup_before_publication(ready):
    db, copies = ready
    prior = backup(db, copies, now=1800000000)
    with db.transaction(write=True) as c:
        c.execute("DELETE FROM operation_state")
    with pytest.raises(RecoveryError):
        backup(db, copies, now=1800086400, retain=1)
    assert list(copies.glob("backup-*")) == [prior]
    assert not list(copies.glob(".pending-*"))
    verify(prior)


def test_worker_exit_between_snapshot_and_manifest_recovers_after_lease(ready, guarded_subprocess):
    db, copies = ready
    prior = backup(db, copies, now=1800000000)
    script = """
import os, sys
from pathlib import Path
from steamcompass import recovery
from steamcompass.database import Database
from steamcompass.operations import Operations
snapshot = recovery._snapshot
def interrupt(source, target):
    snapshot(source, target)
    os._exit(73)
recovery._snapshot = interrupt
Operations(Database(Path(sys.argv[1])), Path(sys.argv[2]), clock=lambda: 1800086400).tick()
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(db.path), str(copies)],
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 73 and not result.stdout and not result.stderr
    assert list(copies.glob("backup-*")) == [prior]
    (incomplete,) = copies.glob(".pending-*")
    assert (incomplete / "database.sqlite3").is_file()
    with pytest.raises(RecoveryError):
        verify(incomplete)
    verify(prior)
    now = 1800086400 + LEASE + 1
    worker = Operations(db, copies, clock=lambda: now)
    assert worker.tick() == 0
    with db.transaction() as c:
        assert tuple(
            c.execute(
                "SELECT outcome,last_success,lease FROM maintenance_schedules WHERE kind='backup'"
            ).fetchone()
        ) == ("interrupted", None, None)
    now += 60
    assert worker.tick() == 2
    (current,) = (path for path in copies.glob("backup-*") if path != prior)
    assert verify(current)["created"] == now
    verify(prior)
    assert incomplete.exists()  # No automatic pruning of unpublished artifacts.


@pytest.mark.parametrize("existing", [False, True])
def test_insufficient_restore_space_preserves_target_and_allows_retry(
    ready, monkeypatch, tmp_path, existing
):
    db, copies = ready
    bundle = backup(db, copies)
    target = db if existing else Database(tmp_path / "clean" / "app.sqlite3")
    target.path.parent.mkdir(mode=0o700, exist_ok=True)
    before = target.path.read_bytes() if existing else None
    capacity = recovery.shutil.disk_usage

    def no_room(path):
        usage = capacity(path)
        return usage._replace(free=0) if path == target.path.parent else usage

    with monkeypatch.context() as patch:
        patch.setattr(recovery.shutil, "disk_usage", no_room)
        with pytest.raises(RecoveryError):
            restore(target, bundle, copies)
    assert (target.path.read_bytes() if existing else None) == before
    assert target.path.exists() == existing
    assert not list(target.path.parent.glob(".restore-*"))
    verify(bundle)
    restore(target, bundle, copies)
    with target.transaction() as c:
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1


@pytest.mark.parametrize(
    "fault",
    [
        "missing-manifest",
        "truncated-database",
        "auth-state",
        "operation-state",
        "backup-schedule",
        "retention-schedule",
        "foreign-application",
        "incompatible-writer",
    ],
)
def test_incomplete_or_incompatible_bundle_never_replaces_good_state(ready, fault):
    db, copies = ready
    bundle = backup(db, copies)
    snapshot = bundle / "database.sqlite3"
    manifest = bundle / "manifest.json"
    if fault == "missing-manifest":
        manifest.unlink()
    else:
        fields = json.loads(manifest.read_text())
        if fault == "truncated-database":
            snapshot.write_bytes(snapshot.read_bytes()[:4096])
        elif fault == "incompatible-writer":
            fields["app_version"] = "unsupported"
        else:
            statements = {
                "auth-state": "DELETE FROM auth_state",
                "operation-state": "DELETE FROM operation_state",
                "backup-schedule": "DELETE FROM maintenance_schedules WHERE kind='backup'",
                "retention-schedule": "DELETE FROM maintenance_schedules WHERE kind='retention'",
                "foreign-application": "PRAGMA application_id=999",
            }
            with Database(snapshot)._connection() as c:
                c.execute(statements[fault])
                assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                assert not c.execute("PRAGMA foreign_key_check").fetchone()
        # Exercise structural checks independently of the file checksum.
        fields.update(
            size=snapshot.stat().st_size, sha256=hashlib.sha256(snapshot.read_bytes()).hexdigest()
        )
        manifest.write_text(json.dumps(fields))
    before = db.path.read_bytes()
    with pytest.raises(RecoveryError):
        restore(db, bundle, copies)
    assert db.path.read_bytes() == before
    assert list(copies.glob("backup-*")) == [bundle]
    with pytest.raises(RecoveryError):
        verify(bundle)


def sign_in(client):
    client.get("/login")
    assert post(client, "/login", username="explorer", password=SECRET).status_code == 303


def personal_state(db):
    with db.transaction() as c:
        return {
            table: sorted(tuple(r) for r in c.execute(f"SELECT * FROM {table}"))
            for table in (
                "steam_profiles",
                "auth_state",
                "app_users",
                "profile_assignments",
                "library",
                "annotations",
                "backlog",
                "personal_tags",
                "saved_searches",
                "devices",
                "device_experience",
                "wishlist",
                "price_rules",
                "notification_reads",
            )
        }


def test_clean_restore_reconciles_then_recovers_personal_workflows(
    ready, tmp_path, guarded_subprocess
):
    db, copies = ready
    seed_personal(db, SECRET)
    seed_prices(db)
    auth = Auth(db)
    admin, _ = auth.login("explorer", SECRET, "synthetic")
    auth.activate(auth.invite(admin, "ranger", "standard"), SECRET, "secondary")
    auth.assign(admin, 2, 2, True)
    alerts = Alerts(Store(db), auth, include_archived=True)
    alerts.mark(admin, 1, alerts.page(admin, 1)["events"][0]["id"], True)
    with browser(db) as client:
        sign_in(client)
        assert (
            post(
                client, "/library/3000000/notes?profile=1", revision="1", note="Offline voyage"
            ).status_code
            == 303
        )
        assert (
            post(client, "/operations", kind="backup", enabled="yes", hours="7").status_code == 303
        )
        assert post(client, "/operations", kind="retention", hours="29").status_code == 303
        original_session = client.cookies["sc_session"]
        expected = personal_state(db)
        bundle = backup(db, copies)
    db.path.parent.rename(tmp_path / "source-offline")
    assert not db.path.exists()
    fresh = tmp_path / "clean"
    fresh.mkdir(mode=0o700)
    target = Database(fresh / "library.sqlite3")
    # TOML is independently supplied by the operator. It is outside the DB backup.
    config = fresh / "config.toml"
    config.write_text(
        f"[database]\npath = {json.dumps(str(target.path))}\n[operations]\nbackup_copies = 9\n"
    )
    settings = load_config(config).settings
    restore(target, bundle, copies)
    assert expected == personal_state(target)
    with target.transaction() as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not c.execute("PRAGMA foreign_key_check").fetchone()
        assert not c.execute("SELECT 1 FROM sessions").fetchone()
        assert not c.execute("SELECT 1 FROM profile_consent WHERE status='granted'").fetchone()
        assert [
            tuple(r)
            for r in c.execute(
                "SELECT kind,enabled,cadence FROM maintenance_schedules ORDER BY kind"
            )
        ] == [("backup", 1, 7 * 3600), ("retention", 0, 29 * 3600)]
    with TestClient(create_app(settings), base_url=ORIGIN) as held:
        assert held.get("/library").status_code == 503
    assert "Local review completed" in confirm_cli(
        ["--config", str(config), "maintenance", "review"], "RECONCILED"
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        client.cookies.set("sc_session", original_session)
        assert client.get("/library", follow_redirects=False).status_code == 303
        client.cookies.clear()
        sign_in(client)
        for url, text in (
            ("/library/3000000?profile=1&device=1", "Offline voyage"),
            ("/devices?profile=1", "Aurora"),
            ("/backlog?profile=1&tag=evening", "Evening adventures"),
            ("/wishlist/3100000?profile=1", "Starfall Caravan"),
            ("/settings?profile=1", "9 daily copies"),
        ):
            page = client.get(url)
            assert page.status_code == 200 and text in page.text
        assert (
            post(
                client, "/library/3000000/notes?profile=1", revision="2", note="Resumed voyage"
            ).status_code
            == 303
        )
        assert "Resumed voyage" in client.get("/library/3000000?profile=1").text
        assert post(client, "/logout").status_code == 303
        client.get("/login")
        assert post(client, "/login", username="ranger", password=SECRET).status_code == 303
        assert client.get("/library?profile=1").status_code == 403
        assert client.get("/library?profile=2").status_code == 200
    assert not db.path.exists()
