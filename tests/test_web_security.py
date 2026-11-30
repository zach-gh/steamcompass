"Browser boundary and scoped rendering regressions, entirely in-process/synthetic."

import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth
from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.records import Consent
from steamcompass.repository import Store
from steamcompass.web import create_app

SECRET = "synthetic violet compass voyage"  # pragma: allowlist secret - synthetic-only fixture
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def browser(tmp_path):
    db = Database(tmp_path / "browser.sqlite3")
    seed(db, SECRET)
    app = create_app(Settings(database_path=db.path), _concept=False)
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, app.state.auth


def post(client, path, **data):
    return client.post(
        path,
        data={"csrf": client.cookies.get("sc_csrf", ""), **data},
        headers={"origin": ORIGIN},
        follow_redirects=False,
    )


def login(client):
    client.get("/login")
    response = post(client, "/login", username="explorer", password=SECRET)
    assert response.status_code == 303
    return response


def test_bootstrap_browser_flow_no_implicit_database(tmp_path):
    db = Database(tmp_path / "fresh.sqlite3")
    settings = Settings(database_path=db.path)
    with TestClient(create_app(settings), base_url=ORIGIN) as c:
        assert c.get("/").status_code == 404
        assert c.get("/setup").status_code == 503
        assert not db.path.exists()
        db.initialize()
        assert c.get("/").url.path == "/setup"
        assert (
            post(c, "/setup", token="invalid", username="pilot", password=SECRET).status_code == 400
        )
        token = Auth(db).issue_bootstrap()
        assert post(c, "/setup", token=token, username="pilot", password=SECRET).status_code == 303
        c.get("/login")
        assert post(c, "/login", username="pilot", password=SECRET).status_code == 303
        assert c.get("/").url.path == "/onboarding"
        assert post(c, "/onboarding", privacy="yes").status_code == 303
        assert "Your library, in sight." in c.get("/").text
        assert Auth(db).initialized()
        assert c.get("/setup", follow_redirects=False).headers["location"] == "/login"


@pytest.mark.parametrize("path", ["/", "/account", "/admin", "/onboarding"])
def test_private_routes_require_authentication(browser, path):
    c, _ = browser
    assert c.get(path, follow_redirects=False).status_code in (303, 403)
    assert "Signal Frontier" not in c.get(path).text


def test_cookie_security_logout_rotation_headers(browser):
    c, a = browser
    response = login(c)
    cookies = response.headers.get_list("set-cookie")
    assert all(
        "HttpOnly" in value and "SameSite=lax" in value and "Path=/" in value for value in cookies
    )
    assert all("Domain=" not in value and "Secure" not in value for value in cookies)
    old = c.cookies["sc_session"]
    page = c.get("/")
    assert page.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "unsafe-eval" not in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" not in page.headers
    assert post(c, "/logout").status_code == 303
    c.cookies.set("sc_session", old)
    assert "Your session was revoked" in c.get("/").text
    with a.db.transaction() as connection:
        assert connection.execute("SELECT revoked FROM sessions").fetchone()[0] == 1


@pytest.mark.parametrize(
    "path", ["/setup", "/activate", "/login", "/logout", "/onboarding", "/account", "/admin"]
)
def test_unsafe_browser_methods_csrf_and_origin(browser, path):
    c, _ = browser
    login(c)
    for headers, data in [
        ({"origin": ORIGIN}, {}),
        ({"origin": "http://evil.invalid"}, {"csrf": c.cookies["sc_csrf"]}),
        ({}, {"csrf": c.cookies["sc_csrf"]}),
        ({"origin": ORIGIN, "hx-request": "true"}, {"csrf": "foreign"}),
    ]:
        assert c.post(path, data=data, headers=headers).status_code in (403, 415)


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "evil.invalid"},
        {"host": "127.0.0.1:9000"},
        {"origin": "http://evil.invalid"},
        {"x-forwarded-for": "127.0.0.1"},
        {"x-forwarded-host": "127.0.0.1"},
        {"x-forwarded-proto": "https"},
        {"forwarded": "host=127.0.0.1"},
        {"sec-fetch-site": "cross-site"},
    ],
)
def test_malformed_untrusted_headers(browser, headers):
    c, _ = browser
    assert c.get("/login", headers=headers).status_code in (400, 403)


def test_generic_errors_no_redirects_oversize_and_local_assets(browser):
    c, _ = browser
    c.get("/login")
    messages = []
    for name in ("explorer", "absent"):
        messages.append(post(c, "/login", username=name, password=SECRET + "incorrect").text)
    assert messages[0] == messages[1]
    response = post(c, "/login", username="explorer", password=SECRET, next="https://evil.invalid")
    assert response.headers["location"] == "/"
    assert (
        c.post(
            "/account",
            content="a" * 16385,
            headers={"origin": ORIGIN, "content-type": "application/x-www-form-urlencoded"},
        ).status_code
        == 413
    )
    assert (
        c.post(
            "/account", content="{}", headers={"origin": ORIGIN, "content-type": "application/json"}
        ).status_code
        == 415
    )
    assert (
        c.post(
            "/account",
            content="x=y",
            headers={
                "origin": ORIGIN,
                "content-type": "application/x-www-form-urlencoded",
                "content-length": "-1",
            },
        ).status_code
        == 413
    )
    page = c.get("/")
    assert "https://" not in page.text and "http://" not in page.text
    for path in (
        "/static/app.css",
        "/static/app.js",
        "/static/vendor/htmx-2.0.10.min.js",
        "/static/steamcompass.svg",
    ):
        assert c.get(path).status_code == 200


def test_profile_scoping_hostile_text_substitution_and_private_appid_probe(browser):
    c, auth = browser
    admin = auth.login("explorer", SECRET, "host-admin")[0]
    host = Store(auth.db).host_operator()
    third = host.create_profile(
        "90000000000000003",
        Consent("local.profile", "granted", "2026-11-30T00:00:00+00:00", "v1", "synthetic-owner"),
    )
    invitation = auth.invite(admin, "crew", "standard")
    auth.activate(invitation, SECRET, "host-activation")
    auth.assign(admin, 2, 1, True)
    with auth.db.transaction(write=True) as connection:
        connection.execute(
            "UPDATE games SET name=? WHERE appid=3000000", ("<script>synthetic hostile</script>",)
        )
        connection.execute(
            "INSERT INTO games VALUES(4000000,NULL,NULL,'identity','1970-01-01T00:00:00+00:00')"
        )
        connection.execute(
            (
                "INSERT INTO "
                "library(profile_id,appid,source,observed_at,snapshot_reference) "
                "VALUES(?,4000000,'manual','2026-11-30T00:00:00+00:00','private-sentinel')"
            ),
            (third.id,),
        )
    c.get("/login")
    assert post(c, "/login", username="crew", password=SECRET).status_code == 303
    assert c.get("/admin").status_code == 403
    assert post(c, "/admin", action="invite", username="forged", role="admin").status_code == 403
    own = c.get("/?profile=1")
    assert own.status_code == 200 and "&lt;script&gt;synthetic hostile&lt;/script&gt;" in own.text
    assert "<script>synthetic hostile</script>" not in own.text
    for pid in ("2", str(third.id), "999999", "-1", "1 OR 1=1"):
        response = c.get(
            "/",
            params={"profile": pid},
            headers={"hx-request": "true", "hx-current-url": ORIGIN + "/?profile=1"},
        )
        assert response.status_code == 403
        assert "private-sentinel" not in response.text
    # No unrestricted catalog endpoint exists: private-only and absent IDs identical.
    responses = [c.get(f"/games/{appid}") for appid in (4000000, 4000001)]
    assert [r.status_code for r in responses] == [404, 404] and responses[0].text == responses[
        1
    ].text
    auth.assign(admin, 2, 1, False)
    assert "Your session was revoked" in c.get("/?profile=1").text


def test_no_get_business_mutations_or_cross_user_cache(browser):
    c, a = browser
    login(c)
    with a.db.transaction() as connection:
        before = [tuple(r) for r in connection.execute("SELECT * FROM app_users")]
    for path in ("/", "/account", "/admin", "/login", "/onboarding"):
        response = c.get(path)
        assert response.headers["cache-control"] == "no-store"
    assert c.get("/logout").status_code == 405
    with a.db.transaction() as connection:
        assert [tuple(r) for r in connection.execute("SELECT * FROM app_users")] == before


def test_htmx_redirect_and_hostile_duplicate_inputs(browser):
    c, _ = browser
    c.get("/login")
    response = c.post(
        "/login",
        data={"csrf": c.cookies["sc_csrf"], "username": "explorer", "password": SECRET},
        headers={"origin": ORIGIN, "hx-request": "true"},
    )
    assert response.status_code == 200 and response.headers["hx-redirect"] == "/"
    csrf = c.cookies["sc_csrf"]
    assert (
        c.post(
            "/account",
            content=f"csrf={csrf}&action=revoke&action=invite",
            headers={"origin": ORIGIN, "content-type": "application/x-www-form-urlencoded"},
        ).status_code
        == 403
    )
    assert (
        post(c, "/admin", action="manage", user="9" * 200, role="admin", enabled="yes").status_code
        == 400
    )
    assert (
        c.get(
            "/account", headers=[("host", "127.0.0.1:8000"), ("host", "evil.invalid")]
        ).status_code
        == 400
    )
    assert (
        c.get(
            "/account", headers=[("origin", ORIGIN), ("origin", "http://evil.invalid")]
        ).status_code
        == 400
    )


def test_accounts_disjoint_overlapping_profiles_no_cache_leak(browser):
    c, auth = browser
    admin = auth.login("explorer", SECRET, "host")[0]
    for name in ("crew-a", "crew-b"):
        auth.activate(auth.invite(admin, name, "standard"), SECRET, name)
    auth.assign(admin, 2, 1, True)
    auth.assign(admin, 3, 2, True)
    auth.assign(admin, 2, 2, True)
    c.get("/login")
    assert post(c, "/login", username="crew-a", password=SECRET).status_code == 303
    assert c.get("/?profile=1").status_code == 200
    assert c.get("/?profile=2").status_code == 200
    post(c, "/logout")
    c.get("/login")
    assert post(c, "/login", username="crew-b", password=SECRET).status_code == 303
    assert c.get("/?profile=1").status_code == 403
    empty = c.get("/?profile=2")
    assert empty.status_code == 200 and "Signal Frontier" not in empty.text
    assert empty.headers["cache-control"] == "no-store"


def test_outdated_invalid_db_http_and_cli_terminal_requirement(tmp_path, monkeypatch, capsys):
    from steamcompass.cli import main
    from steamcompass.migrations import MIGRATIONS

    db = Database(tmp_path / "old.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:3], fresh=True)
    with TestClient(create_app(Settings(database_path=db.path)), base_url=ORIGIN) as c:
        assert "outdated" in c.get("/").text
        assert db.status(migrations=MIGRATIONS[:3]).value == "initialized"
    db.path.write_bytes(b"invalid synthetic database")
    with TestClient(create_app(Settings(database_path=db.path)), base_url=ORIGIN) as c:
        assert "invalid" in c.get("/").text
        assert c.get("/health").json() == {"status": "ok"}
    assert main(["auth", "bootstrap"]) == 2
    assert "Protected interactive terminal required" in capsys.readouterr().err


def test_signed_in_auth_pages_do_not_replace_session_csrf(browser):
    c, _ = browser
    login(c)
    csrf = c.cookies["sc_csrf"]
    for path in ("/login", "/activate", "/setup"):
        assert c.get(path, follow_redirects=False).status_code == 303
        assert c.cookies["sc_csrf"] == csrf
    assert post(c, "/logout").status_code == 303
