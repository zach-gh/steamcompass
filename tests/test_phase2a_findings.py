"""Independent continuation findings: released checkpoint reproductions and regressions."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth, AuthError
from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.repository import Store
from steamcompass.web import create_app

SYNTHETIC = "synthetic violet compass continuation"


@pytest.fixture
def ready(tmp_path):
    database = Database(tmp_path / "findings.sqlite3")
    database.initialize()
    auth = Auth(database, lambda: 1000000.0)
    auth.bootstrap(auth.issue_bootstrap(), "pilot", SYNTHETIC, "bootstrap")
    token, csrf = auth.login("pilot", SYNTHETIC, "login")
    return database, auth, token, csrf


def test_sc01_browser_consent_is_repository_valid(ready):
    db, auth, token, csrf = ready
    app = create_app(Settings(database_path=db.path))
    app.state.auth.clock = auth.clock
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        result = client.post(
            "/onboarding",
            headers={"origin": "http://127.0.0.1:8000"},
            data={"csrf": csrf, "privacy": "yes", "steamid": "90000000000000001", "owner": "yes"},
            follow_redirects=False,
        )
        assert result.status_code == 303
    store = Store(db)
    consent = store.personal(store.trusted_actor(1)).consent(1, "local.profile")
    assert consent.changed_at == "1970-01-12T13:46:40+00:00"
    assert not store.personal(store.trusted_actor(1)).sync_prerequisites(
        1, "steam.owned", configured=True
    )


@pytest.mark.parametrize("change", ["withdrawal", "promotion", "demotion"])
def test_sc02_old_invitation_invalid_after_authority_change(ready, change):
    db, auth, admin, _ = ready
    invitation = auth.invite(admin, "crew", "admin" if change == "demotion" else "standard")
    if change == "withdrawal":
        auth.manage(admin, 2, "standard", False)
        auth.manage(admin, 2, "standard", True)
    else:
        auth.manage(admin, 2, "standard" if change == "demotion" else "admin", True)
    with pytest.raises(AuthError):
        auth.activate(invitation, SYNTHETIC, "activation")


@pytest.mark.parametrize("change", ["withdrawal", "promotion"])
def test_sc03_intervening_identity_revision_rejects_login(ready, monkeypatch, change):
    db, auth, admin, _ = ready
    auth.activate(auth.invite(admin, "crew", "standard"), SYNTHETIC, "activate")
    entered, release = Event(), Event()
    verify = auth._verify

    def paused(encoded, value):
        result = verify(encoded, value)
        entered.set()
        assert release.wait(5)
        return result

    monkeypatch.setattr(auth, "_verify", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(auth.login, "crew", SYNTHETIC, "racing-login")
        assert entered.wait(5)
        try:
            if change == "withdrawal":
                auth.manage(admin, 2, "standard", False)
                auth.manage(admin, 2, "standard", True)
            else:
                auth.manage(admin, 2, "admin", True)
        finally:
            release.set()
        with pytest.raises(AuthError):
            result.result()


def test_activation_reissue_expiry_replay_and_concurrent_change(ready, monkeypatch):
    db, auth, admin, _ = ready
    old = auth.invite(admin, "crew", "standard")
    replacement = auth.reissue(admin, 2)
    with pytest.raises(AuthError):
        auth.activate(old, SYNTHETIC, "old-invitation")
    encode = auth.encode
    entered, release = Event(), Event()

    def pause(value):
        encoded = encode(value)
        entered.set()
        assert release.wait(5)
        return encoded

    monkeypatch.setattr(auth, "encode", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(auth.activate, replacement, SYNTHETIC, "activation")
        assert entered.wait(5)
        auth.manage(admin, 2, "admin", True)
        release.set()
        with pytest.raises(AuthError):
            pending.result()
    monkeypatch.setattr(auth, "encode", encode)
    fresh = auth.reissue(admin, 2)
    auth.activate(fresh, SYNTHETIC, "fresh")
    with pytest.raises(AuthError):
        auth.activate(fresh, SYNTHETIC, "replay")
    assert auth.resolve(auth.login("crew", SYNTHETIC, "crew")[0]).role == "admin"


def test_concurrent_activation_consumed_once(ready):
    db, auth, admin, _ = ready
    invitation = auth.invite(admin, "crew", "standard")

    def activate(i):
        try:
            Auth(Database(db.path), auth.clock).activate(invitation, SYNTHETIC, str(i))
            return True
        except AuthError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(activate, [1, 2])) == 1


def test_v4_upgrade_repairs_only_known_browser_consent_and_withdraws_pending(tmp_path):
    from steamcompass.migrations import MIGRATIONS

    db = Database(tmp_path / "released-v4.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:4], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO app_users(username,role,enabled) VALUES('legacy','standard',1)")
        c.execute("INSERT INTO steam_profiles(steamid) VALUES('90000000000000001')")
        c.execute(
            "INSERT INTO profile_consent VALUES(1,'local.profile','granted',"
            "'1000000.0','privacy-v1','owner-confirmed-browser')"
        )
        c.execute("INSERT INTO auth_tokens VALUES('synthetic-digest','activation',1,2000000)")
    db.migrate()
    store = Store(db)
    host = store.host_operator()
    host.assign(1, 1)
    consent = store.personal(store.trusted_actor(1)).consent(1, "local.profile")
    assert consent.changed_at == "1970-01-12T13:46:40.000+00:00"
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM auth_tokens").fetchone()[0] == 0


def test_normal_and_demo_cookie_names_are_separate(ready, tmp_path):
    from steamcompass.design_demo import seed

    db, _, _, _ = ready
    demo = Database(tmp_path / "demo.sqlite3")
    seed(demo, SYNTHETIC)
    normal = create_app(Settings(database_path=db.path))
    concept = create_app(Settings(port=8765, database_path=demo.path), _concept=True)
    assert normal.state.session_cookie != concept.state.session_cookie
    assert normal.state.csrf_cookie != concept.state.csrf_cookie
    with TestClient(concept, base_url="http://127.0.0.1:8765") as client:
        page = client.get("/login")
        assert page.status_code == 200
        csrf = client.cookies[concept.state.csrf_cookie]
        response = client.post(
            "/login",
            headers={"origin": "http://127.0.0.1:8765"},
            data={"username": "explorer", "password": SYNTHETIC, "csrf": csrf},
            follow_redirects=False,
        )
        assert response.status_code == 303 and concept.state.session_cookie in client.cookies
        assert normal.state.session_cookie not in client.cookies


def web_client(ready):
    db, auth, token, csrf = ready
    app = create_app(Settings(database_path=db.path))
    app.state.auth.clock = auth.clock
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    return client, app


def test_session_states_recent_confirmation_and_self_revocation(ready):
    db, auth, token, csrf = ready
    client, app = web_client(ready)
    with db.transaction(write=True) as c:
        c.execute("UPDATE auth_state SET onboarding=1")
    app.state.auth.clock = lambda: 1000600.0
    response = client.post(
        "/account",
        data={"csrf": csrf, "action": "password", "password": SYNTHETIC},
        headers={"origin": "http://127.0.0.1:8000", "hx-request": "true"},
        follow_redirects=False,
    )
    assert response.status_code == 200 and response.headers["hx-redirect"] == "/reauth"
    assert "Confirm it’s you." in client.get("/reauth").text
    result = client.post(
        "/reauth",
        data={"csrf": csrf, "password": SYNTHETIC},
        headers={"origin": "http://127.0.0.1:8000"},
        follow_redirects=False,
    )
    assert result.status_code == 303
    result = client.post(
        "/account",
        data={"csrf": csrf, "action": "revoke"},
        headers={"origin": "http://127.0.0.1:8000"},
        follow_redirects=False,
    )
    assert result.status_code == 303 and result.headers["location"] == "/login?state=changed"
    assert "Your account changed" in client.get(result.headers["location"]).text
    client.cookies.set("sc_session", token)
    assert "Your session was revoked" in client.get("/").text
    client.close()


def test_expired_htmx_invalid_csrf_and_capacity_are_distinct(ready):
    _, auth, _, csrf = ready
    client, app = web_client(ready)
    app.state.auth.clock = lambda: 1000000.0 + 86400
    response = client.get("/account", headers={"hx-request": "true"}, follow_redirects=False)
    assert response.status_code == 200 and response.headers["hx-redirect"] == "/login?state=expired"
    denied = client.post(
        "/account",
        data={"csrf": "foreign", "action": "revoke"},
        headers={"origin": "http://127.0.0.1:8000", "hx-request": "true"},
    )
    assert denied.status_code == 403 and "Request could not be verified" in denied.text
    assert "hx-redirect" not in denied.headers and denied.headers["hx-retarget"] == "body"
    app.state.auth.clock = auth.clock
    client.cookies.clear()
    client.get("/login")
    for _ in range(5):
        limited = client.post(
            "/login",
            headers={"origin": "http://127.0.0.1:8000"},
            data={"csrf": client.cookies["sc_csrf"], "username": "unknown", "password": SYNTHETIC},
        )
    limited = client.post(
        "/login",
        headers={"origin": "http://127.0.0.1:8000", "hx-request": "true"},
        data={"csrf": client.cookies["sc_csrf"], "username": "unknown", "password": SYNTHETIC},
    )
    assert limited.status_code == 429 and "Please try again shortly" in limited.text
    assert "unknown" not in limited.text
    client.close()


@pytest.mark.parametrize("route", ["/", "/profiles", "/settings", "/account", "/admin", "/reauth"])
def test_shell_private_routes_no_anonymous_fragments(ready, route):
    db, _, _, _ = ready
    with TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    ) as client:
        response = client.get(route, headers={"hx-request": "true"}, follow_redirects=False)
        assert response.status_code in (200, 303) and response.headers.get(
            "hx-redirect", ""
        ).startswith("/login")
        assert "No profiles are available" not in response.text


def test_profile_onboarding_rollback_exact_consent_and_normal_states(ready):
    db, auth, token, csrf = ready
    client, app = web_client(ready)
    headers = {"origin": "http://127.0.0.1:8000"}
    assert (
        client.post(
            "/onboarding",
            headers=headers,
            data={"csrf": csrf, "privacy": "yes", "steamid": "90000000000000001"},
        ).status_code
        == 403
    )
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM steam_profiles").fetchone()[0] == 0
        assert c.execute("SELECT onboarding FROM auth_state").fetchone()[0] == 0
    assert (
        client.post(
            "/onboarding", headers=headers, data={"csrf": csrf, "privacy": "yes"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/profiles",
            headers=headers,
            data={"csrf": csrf, "steamid": "90000000000000001", "owner": "yes"},
        ).status_code
        == 200
    )
    settings = client.get("/profiles?profile=1")
    assert "Local profile 1" in settings.text and "consent: granted" in settings.text
    assert "Synthetic" not in settings.text
    assert "No local games recorded" in client.get("/?profile=1").text
    with db.transaction() as c:
        assert [r[0] for r in c.execute("SELECT scope FROM profile_consent")] == ["local.profile"]
    client.close()


def test_cookies_are_sent_across_ports_on_the_same_hostname(ready):
    db, _, _, _ = ready
    with TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    ) as client:
        client.cookies.set("sc_session", "synthetic-cookie-only", domain="127.0.0.1", path="/")
        response = client.get("http://127.0.0.1:8765/health")
        assert "sc_session=synthetic-cookie-only" in response.request.headers["cookie"]
        assert response.status_code == 400  # Strict Host still rejects the wrong port.


def test_v5_failure_rolls_back_invitation_and_consent_changes(tmp_path):
    from steamcompass.database import DatabaseError
    from steamcompass.migrations import MIGRATIONS, Migration

    db = Database(tmp_path / "rollback-v4.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:4], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO app_users(username,role,enabled) VALUES('pending','standard',1)")
        c.execute("INSERT INTO auth_tokens VALUES('synthetic-digest','activation',1,2000000)")
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:4], Migration(5, (*MIGRATIONS[4].statements, "INVALID SQL"))))
    assert db.status(migrations=MIGRATIONS[:4]).value == "initialized"
    with db._transaction() as c:
        assert c.execute("SELECT count(*) FROM auth_tokens").fetchone()[0] == 1


def test_record_unknown_zero_and_cross_profile_settings_remain_distinct(ready):
    from steamcompass.records import Consent, Game, LibraryObservation

    db, auth, admin, csrf = ready
    store = Store(db)
    host = store.host_operator()
    for sid in ("90000000000000001", "90000000000000002"):
        host.create_profile(
            sid,
            Consent(
                "local.profile", "granted", "2020-01-01T00:00:00+00:00", "v1", "synthetic-owner"
            ),
        )
    host.put_games([Game(3000000, "synthetic", "2020-01-01T00:00:00+00:00", "Synthetic zero")])
    store.personal(store.trusted_actor(1)).put_library(
        1,
        [
            LibraryObservation(
                3000000, "manual", "2020-01-01T00:00:00+00:00", "synthetic", total_minutes=0
            )
        ],
    )
    auth.activate(auth.invite(admin, "reader", "standard"), SYNTHETIC, "activation")
    auth.assign(admin, 2, 1, True)
    token, csrf = auth.login("reader", SYNTHETIC, "reader")
    client, app = web_client(ready)
    app.state.auth.clock = lambda: 1800000000.0
    # Keep a deterministic session alive at the later observation clock.
    with db.transaction(write=True) as c:
        c.execute("UPDATE auth_state SET onboarding=1")
        c.execute("UPDATE sessions SET activity=1800000000,expires=1800100000")
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    own = client.get("/?profile=1")
    assert "Recent playtime unknown" in own.text and "0.0h recorded" in own.text
    assert "Stale local records" in own.text and "completed" not in own.text.lower()
    for route in ("/settings?profile=2", "/profiles?profile=2"):
        response = client.get(route, headers={"hx-request": "true"})
        assert response.status_code == 403 and "Synthetic zero" not in response.text
    client.close()
