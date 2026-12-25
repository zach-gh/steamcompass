"""Daily-use acceptance using the real app and CLI with disposable, offline state."""

import errno
import json
import os
import pty
import select
import shutil
import subprocess
import sys

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth
from steamcompass.cli import main
from steamcompass.config import Settings
from steamcompass.credentials import CredentialError, ProtectedVault
from steamcompass.database import Database
from steamcompass.engine_models import Scope, iso
from steamcompass.jobs import LEASE_SECONDS, Gate, GuardDenied, Jobs
from steamcompass.records import Consent
from steamcompass.repository import Store
from steamcompass.steam import SteamAdapter
from steamcompass.web import create_app
from tests.engine_support import Clock, Credentials, body
from tests.test_web_security import ORIGIN, SECRET, login, post

NOTE = "Synthetic daily-use note"
LIBRARY = "/library?profile=1"
GAME = "/library/1?profile=1"
BACKLOG = "/backlog?profile=1&status=in-progress&tag=weekend&excluded=yes"
WORKER = """
import signal
import sys
from pathlib import Path
from tests.test_daily_use_readiness import worker
from steamcompass.database import Database
from steamcompass.snapshots import Snapshots

apply = Snapshots.apply

def pause_before_commit(self, *args, **kwargs):
    def checkpoint(stage):
        if stage == 'complete':
            print('staged', flush=True)
            signal.pause()
    return apply(self, *args, **kwargs, _checkpoint=checkpoint)

Snapshots.apply = pause_before_commit
worker(Database(Path(sys.argv[1])), lambda: float(sys.argv[3]), minutes=75).run(sys.argv[2])
"""


def worker(db, clock, *, minutes=10, status=200):
    def respond(request):
        return httpx.Response(
            status,
            content=body([{"appid": 1, "name": "Synthetic one", "playtime_forever": minutes}]),
            headers={"content-type": "application/json"},
        )

    return Jobs(
        Store(db),
        SteamAdapter(httpx.MockTransport(respond), clock=clock),
        Gate(True, True, Credentials()),
        clock=clock,
    )


def successful_sync(jobs):
    job = jobs.submit(jobs.store.trusted_actor(1), 1)
    jobs.run(job)
    return job


def browser(db):
    return TestClient(create_app(Settings(database_path=db.path)), base_url=ORIGIN)


def assert_local_edits(client):
    library = client.get(LIBRARY)
    assert library.status_code == 200 and "Synthetic one" in library.text
    detail = client.get(GAME)
    assert detail.status_code == 200 and NOTE in detail.text
    filtered = client.get(BACKLOG)
    assert filtered.status_code == 200 and "Synthetic one" in filtered.text


@pytest.fixture
def populated(tmp_path):
    state = tmp_path / "original"
    state.mkdir(mode=0o700)
    db = Database(state / "app.sqlite3")
    db.initialize()
    auth = Auth(db)
    auth.bootstrap(auth.issue_bootstrap(), "explorer", SECRET, "synthetic-host")
    clock = Clock()
    store = Store(db)
    scope = Scope()
    store.host_operator().create_profile(
        "10001", Consent(scope.consent, "granted", iso(clock()), "synthetic-v1", "fixture owner")
    )
    successful_sync(worker(db, clock))
    with browser(db) as client:
        login(client)
        assert post(client, "/onboarding", privacy="yes").status_code == 303
        assert (
            post(
                client,
                "/backlog/1?profile=1",
                revision="0",
                status="in-progress",
                tags="weekend",
                excluded="yes",
            ).status_code
            == 303
        )
        assert (
            post(client, "/library/1/notes?profile=1", revision="1", note=NOTE).status_code == 303
        )
    clock.advance(10)
    return db, clock


def committed_effects(db):
    with db.transaction() as connection:
        return tuple(
            tuple(tuple(row) for row in connection.execute(query))
            for query in (
                "SELECT appid,total_minutes,snapshot_reference FROM library ORDER BY appid",
                "SELECT id,outcome FROM snapshots ORDER BY id",
                "SELECT appid,state FROM memberships ORDER BY appid",
            )
        )


def test_restart_after_sync_is_killed_at_commit(populated):
    db, clock = populated
    before = committed_effects(db)
    jobs = worker(db, clock)
    job = jobs.submit(jobs.store.trusted_actor(1), 1)
    with browser(db) as client:
        login(client)
        assert_local_edits(client)
        with subprocess.Popen(
            [sys.executable, "-c", WORKER, str(db.path), job, str(clock())],
            stdout=subprocess.PIPE,
            text=True,
        ) as child:
            try:
                assert select.select([child.stdout], [], [], 10)[0]
                assert child.stdout.readline().strip() == "staged"
                child.kill()
                assert child.wait(timeout=5) == -9
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)

    reopened = Database(db.path)
    restarted = worker(reopened, clock, minutes=75)
    with browser(reopened) as client:
        login(client)
        assert_local_edits(client)
        assert committed_effects(reopened) == before
        assert restarted.recover() == 0
        clock.advance(LEASE_SECONDS + 1)
        assert restarted.recover() == 1
        restarted.run(job)
        assert committed_effects(reopened) == before
        replacement = successful_sync(restarted)
        restarted.run(replacement)
        library, snapshots, membership = committed_effects(reopened)
        assert len(library) == len(membership) == 1
        assert library[0][1] == 75
        assert len(snapshots) == len(before[1]) + 1
        assert {
            row["id"]: row["state"]
            for row in restarted.inspect(restarted.store.trusted_actor(1), 1)
        }[job] == "interrupted"
        assert_local_edits(client)


def test_failed_sync_preserves_local_state_and_health_recovers(populated):
    db, clock = populated
    before = committed_effects(db)
    initial = worker(db, clock)
    first_success = initial.health(initial.store.trusted_actor(1), 1)["last_success"]
    failed = worker(db, clock, status=503)
    actor = failed.store.trusted_actor(1)
    job = failed.submit(actor, 1)
    with browser(db) as client:
        login(client)
        for _ in range(3):
            failed.run(job)
            clock.advance(61)
        assert {row["id"]: row["state"] for row in failed.inspect(actor, 1)}[job] == "failed"
        assert failed.health(actor, 1)["state"] == "degraded"
        assert failed.health(actor, 1)["last_success"] == first_success
        overview = client.get("/")
        assert "Degraded" in overview.text and "transient failure" in overview.text
        assert "Showing retained observations" in overview.text
        assert committed_effects(db) == before
        assert_local_edits(client)

        recovered = worker(db, clock, minutes=27)
        successful_sync(recovered)
        actor = recovered.store.trusted_actor(1)
        assert recovered.health(actor, 1)["state"] == "healthy"
        assert recovered.health(actor, 1)["last_success"] == clock()
        assert "Last sync succeeded" in client.get("/").text
        assert "Showing retained observations" not in client.get("/").text
        assert committed_effects(db)[0][0][1] == 27
        assert_local_edits(client)


def config(tmp_path, db, keys):
    path = tmp_path / "config.toml"
    path.write_text(
        f"[database]\npath = {json.dumps(str(db.path))}\n"
        f"[credentials]\ndirectory = {json.dumps(str(keys))}\n"
    )
    return ["--config", str(path)]


def confirm_cli(arguments, phrase):
    """Exercise the actual protected-terminal branch with a synthetic confirmation."""
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(
            [sys.executable, "-m", "steamcompass", *arguments],
            stdin=slave,
            stdout=slave,
            stderr=slave,
        ) as child:
            os.close(slave)
            slave = -1
            os.write(master, phrase.encode() + b"\n")
            try:
                assert child.wait(timeout=15) == 0
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)
            chunks = []
            while select.select([master], [], [], 0)[0]:
                try:
                    chunk = os.read(master, 4096)
                except OSError as exc:
                    if exc.errno == errno.EIO:  # Closed Linux PTY.
                        break
                    raise
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks).decode()
    finally:
        if slave >= 0:
            os.close(slave)
        os.close(master)


def test_cli_restore_with_separate_key_and_fresh_local_login(populated, tmp_path):
    db, clock = populated
    source_keys = db.path.parent / "keys"
    recovery_keys = tmp_path / "independent-key"
    target_folder = tmp_path / "restored"
    copies = tmp_path / "backups"
    for folder in (source_keys, recovery_keys, target_folder, copies):
        folder.mkdir(mode=0o700)
    auth = Auth(db)
    token, csrf = auth.login("explorer", SECRET, "synthetic-host")
    vault = ProtectedVault(db, auth, source_keys)
    vault.initialize(token, csrf)
    invented = "invented-daily-use-test-credential"  # pragma: allowlist secret
    vault.replace(token, csrf, "steam", "api-key", invented)
    shutil.copy2(source_keys / "keyring.json", recovery_keys / "keyring.json")

    source_config = config(db.path.parent, db, source_keys)
    with browser(db):
        assert main([*source_config, "backup", "create", "--destination", str(copies)]) == 0
    (bundle,) = (entry for entry in copies.iterdir() if entry.is_dir())
    assert {entry.name for entry in bundle.iterdir()} == {"database.sqlite3", "manifest.json"}
    assert main([*source_config, "backup", "verify", "--bundle", str(bundle)]) == 0

    target = Database(target_folder / "app.sqlite3")
    target_config = config(target_folder, target, recovery_keys)
    assert "Restored under HOLD" in confirm_cli(
        [*target_config, "restore", "--bundle", str(bundle), "--rollback-directory", str(copies)],
        "RESTORE",
    )
    with browser(target) as client:
        assert client.get("/login").status_code == 503

    recovered = ProtectedVault(target, Auth(target), recovery_keys)
    assert recovered.dispatch_secret("steam", "api-key", mock=True).value == invented
    with pytest.raises(CredentialError, match="live dispatch disabled"):
        recovered.dispatch_secret("steam", "api-key")

    assert "activation remains disabled" in confirm_cli(
        [*target_config, "maintenance", "review"], "RECONCILED"
    )
    with browser(target) as client:
        client.cookies.set("sc_session", token)
        denied = client.get(LIBRARY, follow_redirects=False)
        assert denied.status_code in (302, 303, 307)
        assert denied.headers["location"].startswith("/login")
        client.cookies.clear()
        login(client)
        assert_local_edits(client)
    target_jobs = worker(target, clock)
    with pytest.raises(GuardDenied):
        target_jobs.submit(target_jobs.store.trusted_actor(1), 1)
    with target.transaction() as connection:
        for table in ("provider_activations", "notification_configuration"):
            assert not connection.execute(f"SELECT 1 FROM {table} WHERE enabled=1").fetchone()
        assert not connection.execute(
            "SELECT 1 FROM profile_consent WHERE status='granted'"
        ).fetchone()
    assert auth.resolve(token) is not None
