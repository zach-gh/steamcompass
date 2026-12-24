"""LIB-01 and SEC-03/05/08. No real identifier, DNS, TLS peer, key or activation."""

import asyncio
import socket
from dataclasses import replace

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from steamcompass import owner_https
from steamcompass.activation import ActivationRefused
from steamcompass.auth import Auth
from steamcompass.config import ConfigError, Settings, load_config
from steamcompass.credentials import ProtectedVault
from steamcompass.demo_steam import respond
from steamcompass.engine_models import Scope
from steamcompass.owner_steam import OwnerWorkflow, owner_worker
from steamcompass.records import ValidationError
from steamcompass.recovery import quarantine
from steamcompass.repository import AccessDenied, Store
from steamcompass.steam import library_request
from steamcompass.web import create_app
from tests.test_phase5_operations import SECRET
from tests.test_phase5_operations import ready as ready
from tests.test_phase5_security import FORWARD, ORIGIN

SID = str((0x01100001 << 32) + 0xFFFFFFFE)
KEY = "syntheticOwnerExample"  # pragma: allowlist secret - invented input


@pytest.fixture
def owner(ready):
    db, auth, _, old, _, clock = ready
    settings = Settings(
        database_path=db.path,
        credential_directory=old.path,
        runtime_mode="production",
        canonical_origin=ORIGIN,
        trusted_proxy="127.0.0.1",
        steam_enabled=True,
        storage_countries="Canada, United States",
    )
    with db.transaction(write=True) as c:
        c.execute("UPDATE steam_profiles SET steamid=? WHERE id=1", (SID,))
    token, csrf = auth.login("explorer", SECRET, "invented")
    vault = ProtectedVault(db, auth, old.path)
    vault.replace(token, csrf, "steam", "api-key", KEY)
    return OwnerWorkflow(Store(db), auth, vault, settings), token, csrf, clock


@pytest.fixture
def transport(owner, monkeypatch):
    calls = []
    policy = owner_https.OwnerPolicy("authored", owner[-1]() + 172800, True)

    async def resolve():
        return "192.0.2.1"

    class Backend:
        def __init__(self, **kwargs):
            assert kwargs["verify"] and not kwargs["trust_env"] and not kwargs["retries"]

        async def handle_async_request(self, request):
            calls.append(request)
            r = respond(request)
            return httpx.Response(
                r.status_code, headers=r.headers, stream=httpx.ByteStream(r.content)
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(owner_https, "_address", resolve)
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", Backend)
    monkeypatch.setattr(owner_https, "reviewed_policy", lambda: policy)
    return calls


def connect(context, kind="owned", **changes):
    flow, token, _, _ = context
    kwargs = dict(owner=True, registered=True, identity=SID, confirmation="CONNECT OWNER")
    flow.authorize(token, 1, kind, True, **(kwargs | changes))


def restart(flow, **changes):
    return OwnerWorkflow(
        flow.store, flow.auth, flow.coordinator.vault, replace(flow.coordinator.settings, **changes)
    )


def test_storage_country_disclosure(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('[steam]\nstorage_countries="Canada, United States"')
    assert load_config(p).settings.storage_countries == "Canada, United States"
    with pytest.raises(ConfigError):
        Settings(storage_countries="<script>")


def test_owner_build_closed_before_even_dns_or_consent(owner):
    flow, token, _, _ = owner
    assert owner_worker(flow.store.database, flow.coordinator.settings) is None
    with pytest.raises(AccessDenied):
        connect(owner)
    with pytest.raises(ValidationError):
        asyncio.run(
            owner_https.OwnerHTTPS(Scope(), lambda _: pytest.fail()).handle_async_request(
                library_request(Scope(), SID, KEY)
            )
        )
    assert not flow.status(token, 1)["owner_ready"]
    assert flow.tick() == 0


@pytest.mark.parametrize(
    "changes",
    [
        dict(owner=False),
        dict(registered=False),
        dict(identity=str(int(SID) - 1)),
        dict(identity="90000000000000001"),
        dict(confirmation="ACTIVATE SYNTHETIC"),
        dict(kind="reviews"),
        dict(kind="achievements"),
    ],
)
def test_owner_proof_scope_atomic(owner, transport, changes):
    with pytest.raises((AccessDenied, ActivationRefused)):
        connect(owner, **changes)
    with owner[0].store.database.transaction() as c:
        assert not c.execute("SELECT 1 FROM provider_contracts WHERE provider='steam'").fetchone()
        assert not c.execute("SELECT 1 FROM sync_jobs").fetchone()
    assert not transport


def test_owner_restart_schedule_headers_rotation_and_cancellation(owner, transport):
    flow, token, csrf, clock = owner
    for kind in ("owned", "recent"):
        connect(owner, kind)
        flow.request(token, 1, kind, hours=12)
    for _ in range(2):
        assert restart(flow).tick() == 1
        clock.advance(3)
    for req in transport:
        assert req.url.host == "192.0.2.1" and req.headers["host"] == owner_https.HOST
        assert req.extensions["sni_hostname"] == owner_https.HOST
        assert req.headers["x-webapi-key"] == KEY and KEY not in str(req.url)
        assert KEY not in repr(req) and SID not in repr(req)
    assert len(transport) == 2
    assert all(s["result"] == "Complete" for s in flow.status(token, 1)["services"][:2])
    clock.advance(43200)
    assert restart(flow).tick() == 1
    token, csrf = flow.auth.login("explorer", SECRET, "invented")
    flow.coordinator.vault.replace(token, csrf, "steam", "api-key", KEY + "changed")
    with flow.store.database.transaction() as c:
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        assert not c.execute("SELECT 1 FROM provider_activations WHERE enabled=1").fetchone()
        assert (
            c.execute("SELECT used FROM activation_budgets WHERE provider='steam'").fetchone()[0]
            == 3
        )
        assert c.execute("SELECT count(*) FROM library WHERE appid=4200001").fetchone()[0] == 1


@pytest.mark.parametrize(
    "change",
    ["country", "policy", "profile", "additional-user", "expiry", "revoke", "quota", "key"],
)
def test_recheck_on_restart_and_before_dispatch(owner, transport, change, monkeypatch):
    flow, token, csrf, clock = owner
    connect(owner)
    if change == "country":
        flow = restart(flow, storage_countries="France")
    elif change == "policy":
        monkeypatch.setattr(owner_https, "reviewed_policy", lambda: None)
    elif change == "profile":
        with flow.store.database.transaction(write=True) as c:
            c.execute("UPDATE steam_profiles SET steamid='10001' WHERE id=1")
    elif change == "additional-user":
        with flow.store.database.transaction(write=True) as c:
            c.execute("INSERT INTO app_users(username,role,enabled) VALUES('guest','standard',1)")
    elif change == "expiry":
        clock.advance(172801)
    elif change == "revoke":
        flow.authorize(token, 1, "owned", False, False, "")
    elif change == "quota":
        with flow.store.database.transaction(write=True) as c:
            c.execute("INSERT INTO activation_budgets VALUES('steam',?,60,0)", (clock(),))
    else:
        flow.coordinator.vault.revoke(token, csrf, "steam", "api-key")
    assert restart(flow).tick() == 0
    assert not transport


def test_manual_policy_disallows_schedule_and_honors_cooldown(owner, transport, monkeypatch):
    flow, token, _, clock = owner
    policy = owner_https.OwnerPolicy("manual", clock() + 172800)
    monkeypatch.setattr(owner_https, "reviewed_policy", lambda: policy)

    async def throttle(self, request):
        transport.append(request)
        return httpx.Response(429, headers={"Retry-After": "7300"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", throttle)
    connect(owner)
    with pytest.raises(AccessDenied):
        flow.request(token, 1, "owned", hours=1)
    assert flow.tick() == 1
    item = flow.status(token, 1)["services"][0]
    assert not item["pending"] and item["available"] == clock() + 7300
    flow.request(token, 1, "owned")
    clock.advance(7299)
    assert restart(flow).tick() == 0
    assert len(transport) == 1


@pytest.mark.parametrize("prior", [0, 180000])
def test_restore_conservative_request_hold_and_consent(owner, transport, prior):
    flow, token, _, clock = owner
    connect(owner)
    flow.request(token, 1, "owned", hours=1)
    with flow.store.database.transaction(write=True) as c:
        c.execute("INSERT INTO provider_budget VALUES('steam',?)", (clock() + prior,))
        quarantine(c, clock())
        assert c.execute(
            "SELECT next_attempt FROM provider_budget WHERE provider='steam'"
        ).fetchone()[0] == clock() + max(86400, prior)
        assert not c.execute("SELECT 1 FROM provider_activations WHERE enabled=1").fetchone()
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        assert not c.execute("SELECT 1 FROM profile_consent WHERE status='granted'").fetchone()
    assert not restart(flow).tick() and not transport


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "169.254.1.2",
        "10.0.0.1",
        "224.0.0.1",
        "::1",
        "::ffff:127.0.0.1",
        "fd00::1",
        "64:ff9b::1",
    ],
)
def test_forbid_mixed_dns_destinations(address, monkeypatch):
    async def run():
        def resolve(*args, **kwargs):
            return [
                (socket.AF_INET, 1, 6, "", ("8.8.8.8", 443)),
                (socket.AF_INET6, 1, 6, "", (address, 443, 0, 0))
                if ":" in address
                else (socket.AF_INET, 1, 6, "", (address, 443)),
            ]

        monkeypatch.setattr(socket, "getaddrinfo", resolve)
        await owner_https._address()

    with pytest.raises(ValidationError):
        asyncio.run(run())


@pytest.mark.parametrize(
    "change", ["key-url", "header", "redirect", "method", "count", "duplicate"]
)
def test_closed_wire_contract(owner, transport, change):
    req = library_request(Scope(), SID, KEY)
    if change == "key-url":
        req.url = req.url.copy_add_param("key", KEY)
    elif change == "header":
        req.headers["cookie"] = "invented"
    elif change == "redirect":
        req.url = req.url.copy_with(host="other.invalid")
    elif change == "method":
        req.method = "POST"
    elif change == "count":
        req = library_request(Scope("recent", recent_count=1), SID, KEY)
    else:
        req.headers["x-webapi-key"] = KEY + ", " + KEY
    with pytest.raises(ValidationError):
        asyncio.run(
            owner_https.OwnerHTTPS(Scope(), lambda _: pytest.fail()).handle_async_request(req)
        )
    assert not transport


@pytest.mark.parametrize("late_replacement", [True, False])
def test_denial_retires_only_current_key(owner, transport, monkeypatch, late_replacement):
    flow, token, csrf, clock = owner
    for kind in ("owned", "recent"):
        connect(owner, kind)
        flow.request(token, 1, kind, hours=1)

    async def deny(self, request):
        transport.append(request)
        if late_replacement:
            flow.coordinator.vault.replace(token, csrf, "steam", "api-key", KEY + "2")
            connect(owner)
        return httpx.Response(403)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", deny)
    assert flow.tick() == 1
    assert len(transport) == 1
    with flow.store.database.transaction() as c:
        assert c.execute("SELECT count(*) FROM provider_activations WHERE enabled=1").fetchone()[
            0
        ] == int(late_replacement)
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        if not late_replacement:
            assert not c.execute("SELECT 1 FROM sync_jobs WHERE state='pending'").fetchone()
            assert (
                c.execute("SELECT outcome FROM sync_health").fetchone()[0]
                == "auth_or_permission_denied"
            )
            clock.advance(7200)
            assert restart(flow).tick() == 0


def test_protected_owner_form_no_real_network(owner, transport, monkeypatch):
    flow, _, _, _ = owner
    settings = flow.coordinator.settings
    monkeypatch.setattr("steamcompass.web.Auth", lambda db: Auth(db, clock=flow.auth.clock))
    token, csrf = owner[1:3]
    headers = {
        **FORWARD,
        "origin": ORIGIN,
        "cookie": f"__Host-sc_session={token}; __Host-sc_csrf={csrf}",
    }
    with TestClient(
        create_app(settings),
        base_url="http://compass.example.test",
        client=("127.0.0.1", 1),
        headers=headers,
        follow_redirects=False,
    ) as client:
        path = "/steam?profile=1"
        page = client.get(path)
        assert page.status_code == 200 and "Connect & sync" in page.text
        assert SID not in page.text and KEY not in page.text and "Enable demo" not in page.text
        assert 'href="https://store.steampowered.com/"' in page.text and "nofollow" not in page.text
        assert "Canada, United States" in client.get("/privacy?profile=1").text
        assert 'value="steam" selected' in client.get("/credentials?profile=1").text
        data = dict(
            csrf=csrf,
            kind="owned",
            intent="grant",
            confirmation="CONNECT OWNER",
            owner="yes",
            registered="yes",
            identity=SID,
        )
        assert client.post(path, data=data | {"csrf": "wrong"}).status_code == 403
        assert client.post(path, data=data | {"registered": "no"}).status_code == 403
        assert client.post(path, data=data | {"identity": "10001"}).status_code == 409
        assert client.post(path, data=data).status_code == 303
        assert "Refresh owned games" in client.get(path).text
        assert (
            client.post(path, data={"csrf": csrf, "kind": "owned", "intent": "revoke"}).status_code
            == 303
        )
        assert "Refresh owned games" not in client.get(path).text
        assert not transport
