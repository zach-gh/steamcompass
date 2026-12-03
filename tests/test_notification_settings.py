"""Protected synthetic destination staging, atomic pointer recovery and redacted diagnostics."""

import os

import pytest
from fastapi.testclient import TestClient

from steamcompass.config import Settings
from steamcompass.credentials import CredentialError
from steamcompass.notification_settings import NotificationSettings
from steamcompass.ntfy import Destination
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied
from steamcompass.web import create_app
from tests.test_delivery import ready as ready


def test_protected_staging_restart_redaction_and_no_implicit_enable(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    settings = NotificationSettings(store, auth, vault)
    queue.configure(token, csrf, True)
    queue.enqueue()
    settings.stage(token, csrf, queue.destination, 0)
    restarted = NotificationSettings(store, auth, vault)
    assert restarted.load() == queue.destination
    status = restarted.status(token)
    assert status["configured"] and status["revision"] == 1
    assert "notifications.example" not in str(status) and "93.184" not in str(status)
    assert "digest" not in str(status)
    paths = list(vault.path.glob("notification-*.json"))
    assert len(paths) == 1 and paths[0].stat().st_mode & 0o777 == 0o600
    assert b"notifications.example" not in db.path.read_bytes()
    with db.transaction() as c:
        assert c.execute("SELECT enabled FROM notification_configuration").fetchone()[0] == 0
        assert c.execute("SELECT state FROM delivery_outbox").fetchone()[0] == "cancelled"
    assert alerts.page(token, 1)["count"] == 1


def test_destination_pointer_rolls_back_on_disk_failure_and_old_generation_survives(
    ready, monkeypatch
):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    settings = NotificationSettings(store, auth, vault)
    settings.stage(token, csrf, queue.destination, 0)

    def full(*args, **kwargs):
        raise OSError(28, "invented disk full")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", full)
        with pytest.raises(CredentialError):
            settings.stage(
                token,
                csrf,
                Destination("https://other.example/synthetic", ("93.184.216.34",), restricted=True),
                1,
            )
    assert settings.load() == queue.destination
    assert settings.status(token)["revision"] == 1


def test_stale_authority_csrf_revision_actual_destination_and_tampering_fail_closed(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    settings = NotificationSettings(store, auth, vault)
    with pytest.raises(AccessDenied):
        settings.stage(token, "invented-invalid-csrf", queue.destination, 0)
    with pytest.raises(ValidationError):
        settings.stage(
            token,
            csrf,
            Destination("https://ntfy.sh/synthetic", ("93.184.216.34",), restricted=True),
            0,
        )
    settings.stage(token, csrf, queue.destination, 0)
    with pytest.raises(ValidationError):
        settings.stage(token, csrf, queue.destination, 0)
    path = next(vault.path.glob("notification-*.json"))
    path.write_text("{}")
    with pytest.raises(CredentialError):
        settings.load()
    with db.transaction(write=True) as c:
        c.execute("UPDATE app_users SET role='standard' WHERE id=1")
    with pytest.raises(AccessDenied):
        settings.status(token)


def test_normal_http_entry_closed_and_status_never_reflects_protected_destination(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    NotificationSettings(store, auth, vault).stage(token, csrf, queue.destination, 0)
    app = create_app(Settings(database_path=db.path, credential_directory=vault.path))
    with TestClient(app, base_url="http://127.0.0.1:8000", follow_redirects=False) as client:
        assert client.get("/notifications").status_code == 303
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        response = client.get("/notifications")
        assert response.status_code == 200 and "staged synthetic destination" in response.text
        assert queue.destination.url not in response.text and "93.184.216.34" not in response.text
        assert (
            client.post(
                "/notifications", data={"csrf": csrf}, headers={"Origin": "http://127.0.0.1:8000"}
            ).status_code
            == 400
        )


def test_interruption_after_file_publish_keeps_old_database_pointer_and_disables_nothing(
    ready, monkeypatch
):
    import steamcompass.notification_settings as module

    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    settings = NotificationSettings(store, auth, vault)
    settings.stage(token, csrf, queue.destination, 0)
    original = module.publish

    def interrupted(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("invented interruption after durable generation")

    monkeypatch.setattr(module, "publish", interrupted)
    replacement = Destination(
        "https://replacement.example/invented", ("93.184.216.34",), restricted=True
    )
    with pytest.raises(RuntimeError):
        settings.stage(token, csrf, replacement, 1)
    assert settings.status(token)["revision"] == 1
    assert settings.load() == queue.destination
    assert len(list(vault.path.glob("notification-*.json"))) == 2


def test_destination_change_requires_recent_authentication(ready):
    from steamcompass.auth import ReauthenticationRequired

    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    with db.transaction(write=True) as c:
        c.execute("UPDATE sessions SET reauthenticated=0")
    with pytest.raises(ReauthenticationRequired):
        NotificationSettings(store, auth, vault).stage(token, csrf, queue.destination, 0)
    assert not list(vault.path.glob("notification-*.json"))
