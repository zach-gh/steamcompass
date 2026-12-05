"""Authored production proxy topology; no DNS, TLS peer or provider is contacted."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth, SessionRequired
from steamcompass.config import ConfigError, Settings
from steamcompass.database import Database
from steamcompass.web import create_app

ORIGIN = "https://compass.example.test"
SECRET = "synthetic violet compass voyage"  # pragma: allowlist secret - synthetic fixture
FORWARD = {
    "x-forwarded-host": "compass.example.test",
    "x-forwarded-proto": "https",
    "x-forwarded-for": "192.0.2.9",
}


@pytest.fixture
def production(tmp_path):
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    db = Database(private / "app.sqlite3")
    db.initialize()
    settings = Settings(
        database_path=db.path,
        credential_directory=keys,
        runtime_mode="production",
        canonical_origin=ORIGIN,
        trusted_proxy="127.0.0.1",
    )
    return db, settings


def test_https_setup_cookies_restart_recovery(production):
    db, settings = production
    token = Auth(db).issue_bootstrap()
    with TestClient(create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 1)) as c:
        # Backend always receives HTTP; proxy middleware validates and restores HTTPS.
        def request(method, path, **kwargs):
            return c.request(
                method,
                "http://compass.example.test" + path,
                headers=FORWARD,
                follow_redirects=False,
                **kwargs,
            )

        assert request("GET", "/health").status_code == 200
        assert request("GET", "/setup").status_code == 200
        csrf = c.cookies["__Host-sc_csrf"]
        # TestClient does not send Secure cookies over backend HTTP, so model proxy cookie relay.
        headers = {**FORWARD, "origin": ORIGIN, "cookie": "__Host-sc_csrf=" + csrf}
        result = c.post(
            "http://compass.example.test/setup",
            headers=headers,
            data={
                "csrf": csrf,
                "token": token,
                "username": "pilot",
                "password": SECRET,
            },
            follow_redirects=False,
        )
        assert result.status_code == 303
        result = c.post(
            "http://compass.example.test/login",
            headers=headers,
            data={
                "csrf": csrf,
                "username": "pilot",
                "password": SECRET,
            },
            follow_redirects=False,
        )
        assert result.status_code == 303
        cookies = result.headers.get_list("set-cookie")
        assert all(
            "Secure" in x
            and "HttpOnly" in x
            and "SameSite=lax" in x
            and "Path=/" in x
            and "Domain=" not in x
            for x in cookies
        )
        assert all(x.startswith("__Host-") for x in cookies)
        assert result.headers["strict-transport-security"] == "max-age=31536000"
        old = c.cookies["__Host-sc_session"]
    Auth(db).recover("pilot", SECRET + " renewed")
    with pytest.raises(SessionRequired) as exc:
        Auth(db).resolve(old)
    assert exc.value.reason == "revoked"
    with db.transaction() as con:
        assert not con.execute("SELECT 1 FROM auth_tokens").fetchone()
        assert con.execute("SELECT initialized FROM auth_state").fetchone()[0] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"x-forwarded-proto": "http"},
        {"x-forwarded-proto": "https,http"},
        {"x-forwarded-host": "evil.test"},
        {"x-forwarded-for": "192.0.2.1, 192.0.2.9"},
        {"x-forwarded-for": "unknown"},
        {"forwarded": "proto=https"},
        {"x-forwarded-user": "pilot"},
        {"x-auth-request-user": "pilot"},
        {"x-real-ip": "192.0.2.9"},
        {"x-forwarded-port": "443"},
    ],
)
def test_spoofed_proxy_rejected(production, change):
    _, settings = production
    with TestClient(create_app(settings), client=("127.0.0.1", 1)) as c:
        r = c.get("http://compass.example.test/health", headers={**FORWARD, **change})
        assert r.status_code == 400
        assert "strict-transport-security" not in r.headers


@pytest.mark.parametrize(
    "headers",
    [
        [],
        list(FORWARD.items()) + [("x-forwarded-proto", "https")],
        list(FORWARD.items()) + [("host", "evil.test")],
    ],
)
def test_missing_duplicate_proxy_headers(production, headers):
    _, settings = production
    with TestClient(create_app(settings), client=("127.0.0.1", 1)) as c:
        assert c.get("http://compass.example.test/health", headers=headers).status_code == 400


def test_direct_backend_and_demo_refused(production):
    _, settings = production
    with TestClient(create_app(settings), client=("192.0.2.10", 1)) as c:
        assert c.get("http://compass.example.test/health", headers=FORWARD).status_code == 400
    with pytest.raises(ConfigError):
        create_app(settings, _concept=True)
    settings.credential_directory.chmod(0o755)
    with pytest.raises(ConfigError):
        create_app(settings)


@pytest.mark.parametrize(
    "changes",
    [
        {"canonical_origin": "http://compass.example.test"},
        {"canonical_origin": "https://compass.example.test/"},
        {"canonical_origin": "https://compass.example.test:443"},
        {"canonical_origin": "https://user@compass.example.test"},
        {"canonical_origin": "https://compass.example.test?"},
        {"canonical_origin": "https://127.0.0.1"},
        {"canonical_origin": "https://" + "a." * 128 + "test"},
        {"trusted_proxy": "fe80::1%eth0"},
        {"trusted_proxy": "0.0.0.0"},
        {"trusted_proxy": "127.0.0.0/8"},
        {"backup_copies": 0},
        {"backup_copies": True},
        {"credential_directory": None},
        {"database_path": None},
        {"runtime_mode": "development"},
    ],
)
def test_invalid_production_config(production, changes):
    _, settings = production
    with pytest.raises(ConfigError):
        replace(settings, **changes)
