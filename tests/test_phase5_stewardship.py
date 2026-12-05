"""Private exports, shared-profile deletion and historical restore review boundaries."""

import csv
import io
import json

import pytest

from steamcompass.auth import Auth, ReauthenticationRequired
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.repository import AccessDenied, Store
from steamcompass.stewardship import EXPORT_TABLES, Stewardship, csv_cell, purge

SECRET = "synthetic private compass voyage"  # pragma: allowlist secret - invented fixture


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "private.sqlite3")
    seed(db, SECRET)
    auth = Auth(db)
    token, _ = auth.login("explorer", SECRET, "invented")
    store = Store(db)
    return db, auth, token, Stewardship(store, auth)


def test_versioned_bounded_exports_no_secrets_or_foreign_rows(ready):
    db, auth, token, service = ready
    with db.transaction() as c:
        pid = c.execute("SELECT min(id) FROM steam_profiles").fetchone()[0]
    body = service.export(token, pid, "json")
    obj = json.loads(body)
    assert obj["format"] == "steamcompass-personal-export-v1"
    assert set(EXPORT_TABLES) <= set(obj["records"])
    for rows in obj["records"].values():
        for row in rows:
            if "profile_id" in row:
                assert row["profile_id"] == pid
    for forbidden in ("passwords", "sessions", "auth_tokens", "provider_credentials", "keyring"):
        assert forbidden not in obj["records"]
    rows = list(csv.DictReader(io.StringIO(service.export(token, pid, "csv").decode())))
    assert rows and all(set(r) == {"dataset", "record_json"} for r in rows)
    assert all(not r["record_json"].startswith(("=", "+", "-", "@")) for r in rows)
    assert csv_cell("  =SUM(A1)") == "'  =SUM(A1)"
    # Username/profile lookup failure must reveal no private metadata.
    with pytest.raises(AccessDenied):
        service.export(token, 999999, "json")
    with db.transaction(write=True) as c:
        c.execute("UPDATE sessions SET reauthenticated=0")
    with pytest.raises(ReauthenticationRequired):
        service.export(token, pid, "json")


def test_profile_purge_leaves_other_profiles_and_public_metadata(ready):
    db, auth, token, service = ready
    with db.transaction() as c:
        profiles = [r[0] for r in c.execute("SELECT id FROM steam_profiles ORDER BY id")]
        assert len(profiles) >= 2
        retained = [
            tuple(r) for r in c.execute("SELECT * FROM library WHERE profile_id=?", (profiles[1],))
        ]
        games = c.execute("SELECT count(*) FROM games").fetchone()[0]
    with pytest.raises(AccessDenied):
        service.delete(token, "profile", profiles[0], "wrong")
    service.delete(token, "profile", profiles[0], "DELETE")
    with db.transaction() as c:
        assert not c.execute("SELECT 1 FROM steam_profiles WHERE id=?", (profiles[0],)).fetchone()
        for table in EXPORT_TABLES:
            assert not c.execute(
                f'SELECT 1 FROM "{table}" WHERE profile_id=?', (profiles[0],)
            ).fetchone()
        assert [
            tuple(r) for r in c.execute("SELECT * FROM library WHERE profile_id=?", (profiles[1],))
        ] == retained
        assert c.execute("SELECT count(*) FROM games").fetchone()[0] == games
        assert not c.execute("PRAGMA foreign_key_check").fetchone()
        assert set(dict(c.execute("SELECT * FROM deletion_events").fetchone())) == {
            "id",
            "occurred",
            "kind",
        }


def test_delete_user_preserves_shared_profiles_and_last_admin(ready):
    db, auth, token, service = ready
    with db.transaction() as c:
        admin = c.execute("SELECT id FROM app_users WHERE username='explorer'").fetchone()[0]
        prior = [tuple(r) for r in c.execute("SELECT * FROM steam_profiles")]
    with pytest.raises(AccessDenied):
        service.delete(token, "user", admin, "DELETE")
    with db.transaction(write=True) as c:
        cursor = c.execute(
            "INSERT INTO app_users(username,role,enabled) VALUES('other','standard',1)"
        )
        uid = cursor.lastrowid
        c.execute("INSERT INTO profile_assignments SELECT ?,id FROM steam_profiles", (uid,))
    service.delete(token, "user", uid, "DELETE")
    with db.transaction() as c:
        assert [tuple(r) for r in c.execute("SELECT * FROM steam_profiles")] == prior
        assert not c.execute("SELECT 1 FROM app_users WHERE id=?", (uid,)).fetchone()
        assert not c.execute("PRAGMA foreign_key_check").fetchone()


def test_offline_purge_can_reconcile_restored_deleted_profile(ready):
    db, _, _, _ = ready
    with db.transaction(write=True) as c:
        pid = c.execute("SELECT min(id) FROM steam_profiles").fetchone()[0]
        c.execute("UPDATE operation_state SET maintenance=1")
        purge(c, "profile", pid, 1800000000)
        assert not c.execute("SELECT 1 FROM steam_profiles WHERE id=?", (pid,)).fetchone()
        assert not c.execute("PRAGMA foreign_key_check").fetchone()


def test_privacy_http_export_scope_csrf_and_recent_auth(ready):
    from fastapi.testclient import TestClient

    from steamcompass.config import Settings
    from steamcompass.web import create_app

    db, auth, admin, service = ready
    auth.activate(auth.invite(admin, "reader", "standard"), SECRET, "invented-invite")
    with db.transaction() as c:
        uid = c.execute("SELECT id FROM app_users WHERE username='reader'").fetchone()[0]
    auth.assign(admin, uid, 1, True)
    token, csrf = auth.login("reader", SECRET, "invented-reader")
    with TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    ) as client:
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        response = client.get("/privacy?profile=1")
        assert response.status_code == 200 and "Privacy & your records" in response.text
        assert "Permanently purge profile" not in response.text
        assert client.get("/privacy?profile=2").status_code == 403
        for pid, expected in ((1, 200), (2, 403), (99999, 403)):
            response = client.post(
                "/privacy/export",
                headers={"origin": "http://127.0.0.1:8000"},
                data={"csrf": csrf, "profile": str(pid), "format": "json"},
            )
            assert response.status_code == expected
            if expected == 200:
                assert (
                    response.headers["content-disposition"]
                    == 'attachment; filename="personal-data.json"'
                )
                assert response.headers["cache-control"] == "no-store"
        assert client.post("/privacy/export", data={"profile": "1"}).status_code == 403
        assert (
            client.post(
                "/privacy/delete",
                headers={"origin": "http://127.0.0.1:8000"},
                data={"csrf": csrf, "kind": "profile", "target": "1", "confirmation": "DELETE"},
            ).status_code
            == 403
        )


def test_profile_deleted_during_steam_response_cannot_reappear(ready):
    import httpx2 as httpx

    from steamcompass.engine_models import Scope, iso
    from steamcompass.jobs import Gate, Jobs
    from steamcompass.records import Consent
    from steamcompass.steam import SteamAdapter
    from tests.engine_support import Credentials, body

    db, auth, token, service = ready
    store = service.store
    scope = Scope()
    store.host_operator().set_consent(
        1, Consent(scope.consent, "granted", iso(auth.clock()), "privacy-v2", "owner-confirmed")
    )

    def response(request):
        service.delete(token, "profile", 1, "DELETE")
        return httpx.Response(200, content=body(), headers={"content-type": "application/json"})

    jobs = Jobs(store, SteamAdapter(httpx.MockTransport(response)), Gate(True, True, Credentials()))
    job = jobs.submit(store.trusted_actor(1), 1)
    jobs.run(job)
    with db.transaction() as c:
        assert not c.execute("SELECT 1 FROM steam_profiles WHERE id=1").fetchone()
        assert not c.execute("SELECT 1 FROM library WHERE profile_id=1").fetchone()
        assert c.execute("SELECT 1 FROM steam_profiles WHERE id=2").fetchone()
        assert not c.execute("PRAGMA foreign_key_check").fetchone()


def test_legacy_unassigned_private_recovery_blocks_purge_without_partial_changes(ready):
    from steamcompass.records import ValidationError

    db, _, token, service = ready
    with db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO private_metadata_quarantine VALUES(3000000,'name',"
            "'invented private recovery',1,'manual','legacy','unassigned',1,0)"
        )
    with pytest.raises(ValidationError):
        service.delete(token, "profile", 1, "DELETE")
    with db.transaction() as c:
        assert c.execute("SELECT 1 FROM steam_profiles WHERE id=1").fetchone()
        assert c.execute("SELECT 1 FROM private_metadata_quarantine").fetchone()
        assert not c.execute("SELECT 1 FROM deletion_events").fetchone()


def test_schedule_form_persists_interval_and_requires_recent_admin(ready):
    from fastapi.testclient import TestClient

    from steamcompass.config import Settings
    from steamcompass.web import create_app

    db, auth, _, _ = ready
    token, csrf = auth.login("explorer", SECRET, "invented-schedule")
    with TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    ) as c:
        c.cookies.set("sc_session", token)
        c.cookies.set("sc_csrf", csrf)
        r = c.post(
            "/operations",
            data={"csrf": csrf, "kind": "backup", "hours": "6", "enabled": "yes"},
            headers={"origin": "http://127.0.0.1:8000"},
            follow_redirects=False,
        )
        assert r.status_code == 303
        assert 'value="6" required' in c.get("/settings").text
        with db.transaction(write=True) as connection:
            assert (
                connection.execute(
                    "SELECT cadence FROM maintenance_schedules WHERE kind='backup'"
                ).fetchone()[0]
                == 21600
            )
            connection.execute("UPDATE sessions SET reauthenticated=0")
        r = c.post(
            "/operations",
            data={"csrf": csrf, "kind": "backup", "hours": "2"},
            headers={"origin": "http://127.0.0.1:8000"},
            follow_redirects=False,
        )
        assert r.status_code == 303 and r.headers["location"] == "/reauth"
        with db.transaction() as connection:
            assert (
                connection.execute(
                    "SELECT cadence FROM maintenance_schedules WHERE kind='backup'"
                ).fetchone()[0]
                == 21600
            )
