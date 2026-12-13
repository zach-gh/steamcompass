"""Use the real direct HTTP transport against one disposable loopback server."""

import hashlib
import json
import socket
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from steamcompass.alerts import Alerts
from steamcompass.auth import Auth
from steamcompass.config import Settings
from steamcompass.credentials import Vault
from steamcompass.database import Database
from steamcompass.engine_models import iso
from steamcompass.enrichment import authorization_stamp
from steamcompass.price_jobs import PriceJobs
from steamcompass.pricing import FRESH_SECONDS, ITAD, MAX_BODY
from steamcompass.private_itad import PrivateBinding, PrivateITAD
from steamcompass.records import Consent, ValidationError
from steamcompass.repository import AccessDenied, Store
from steamcompass.web import create_app
from steamcompass.wishlist import Wishlist
from tests.test_price_alerts import PASSPHRASE
from tests.test_pricing import GID, deal
from tests.test_pricing_application import usd
from tests.test_web_security import ORIGIN, post

CONNECT = socket.socket.connect
RESOLVE = socket.getaddrinfo
SECOND = "00000000-0000-0000-0000-000000000002"


@pytest.fixture
def local_api(monkeypatch):
    requests = []
    answers = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self):
            length = int(self.headers.get("Content-Length", "0"))
            requests.append(
                (self.command, self.path, self.rfile.read(length), "ITAD-API-Key" in self.headers)
            )
            body = answers.pop(0)
            if body == "redirect":
                self.send_response(302)
                self.send_header("Location", "/unexpected")
                self.end_headers()
                return
            if isinstance(body, bytes):
                # Over-limit declared sizes exercise refusal before materialization.
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(MAX_BODY + 1))
                self.end_headers()
                return
            payload = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = respond
        do_POST = respond

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        port = server.server_port

        def connect(sock, address):
            assert address == ("127.0.0.1", port)
            return CONNECT(sock, address)

        def resolve(host, requested_port, *args, **kwargs):
            assert host == "127.0.0.1" and requested_port == port
            return RESOLVE(host, requested_port, *args, **kwargs)

        monkeypatch.setattr(socket.socket, "connect", connect)
        monkeypatch.setattr(socket, "getaddrinfo", resolve)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield port, requests, answers
        finally:
            server.shutdown()
            thread.join(timeout=3)


@pytest.fixture
def prepared(tmp_path):
    root = tmp_path / "disposable"
    root.mkdir(mode=0o700)
    keydir = root / "keys"
    keydir.mkdir(mode=0o700)
    db = Database(root / "app.sqlite3")
    db.initialize()
    auth = Auth(db)
    auth.bootstrap(auth.issue_bootstrap(), "explorer", PASSPHRASE, "synthetic")
    token, csrf = auth.login("explorer", PASSPHRASE, "synthetic")
    store = Store(db)
    profile = store.host_operator().create_profile(
        "90000000000000001",
        Consent("local.profile", "granted", iso(time.time()), "synthetic-v1", "fixture profile"),
    )
    store.host_operator().set_consent(
        profile.id,
        Consent(
            "itad.pricing", "granted", iso(time.time()), "synthetic-v1", "fixture owner opt-in"
        ),
    )
    for aid in (620, 440):
        wishlist = Wishlist(store, auth)
        wishlist.add(
            token, profile.id, aid, {"tracking": True, "alerts": True, "target_minor": 1000}
        )
        revision = wishlist.detail(token, str(profile.id), aid)["w"]["revision"]
        alerts = Alerts(store, auth)
        for kind in ("target", "local_low"):
            alerts.configure(token, profile.id, aid, kind, True, revision)
    vault = Vault(db, auth, keydir)
    vault.initialize(token, csrf)
    vault.replace(token, csrf, "itad", "api-key", "synthetic-local-transport")
    actor = store.trusted_actor(1)
    with db.transaction() as c:
        authority = json.dumps(authorization_stamp(c, actor.user_id, profile.id, "itad.pricing"))
        credential_stamp = vault.stamp(c, "itad", "api-key")
    info = db.path.stat()
    binding = PrivateBinding(
        db.path,
        info.st_dev,
        info.st_ino,
        actor.user_id,
        profile.id,
        authority,
        credential_stamp,
        hashlib.sha256(b"authored fixture quota, no real allowance").hexdigest(),
        5,
        time.time() + 300,
        (GID, SECOND),
    )
    return db, store, vault, actor, binding


def retailer_replies():
    return [
        [{"id": 61, "title": "Steam", "deals": 1, "games": 2, "update": None}],
        [{"id": 61, "title": "Steam"}],
    ]


def offer(minor, aid, observed, *, expiry=None):
    return deal(
        shop={"id": 61, "name": "Steam"},
        url=f"https://store.steampowered.com/app/{aid}/",
        timestamp=iso(observed),
        expiry=expiry,
        price=usd(minor),
        regular=usd(2000),
    )


@pytest.mark.parametrize("free_offer", [False, True])
def test_private_real_transport_uses_exact_queue_and_renders_wishlist(
    prepared, local_api, free_offer, monkeypatch
):
    db, store, vault, actor, binding = prepared
    port, requests, answers = local_api
    now = time.time()
    paid_expiry = now + 300

    def reject_alert_evaluation(*args, **kwargs):
        pytest.fail("private refresh or Wishlist read evaluated alerts")

    monkeypatch.setattr("steamcompass.price_jobs.evaluate", reject_alert_evaluation)
    # Recreate the retained public examples with authored provider responses and an
    # explicit empty alternative. Both provider timestamps predate the freshness gate.
    answers.extend(
        retailer_replies()
        + [
            {"found": True, "game": {"id": GID, "type": "game"}},
            {"found": True, "game": {"id": SECOND, "type": "game"}},
            [
                {
                    "id": GID,
                    "deals": [offer(999, 620, now - 65 * 86400, expiry=iso(paid_expiry))],
                    "historyLow": {"all": None, "y1": None, "m3": None},
                },
                {
                    "id": SECOND,
                    "deals": [offer(0, 440, now - 359 * 86400)] if free_offer else [],
                    "historyLow": {"all": None, "y1": None, "m3": None},
                },
            ],
        ]
    )
    with db.transaction() as c:
        before = [tuple(r) for r in c.execute("SELECT * FROM price_rules ORDER BY appid,kind")]
    assert len(before) == 4
    transport = PrivateITAD(binding, loopback_port=port)
    jobs = PriceJobs(store, vault, ITAD(private=transport))
    started = time.monotonic()
    assert jobs.run_private_validation(actor, binding.profile) == ("available",) * 5
    assert time.monotonic() - started >= 8
    assert len(requests) == transport.attempts == 5
    assert [r[1] for r in requests][:4] == [
        "/service/shops/v1?country=US",
        "/service/shops/map/v1",
        "/games/lookup/v1?appid=620",
        "/games/lookup/v1?appid=440",
    ]
    assert requests[-1] == (
        "POST",
        "/games/prices/v3?country=US&shops=61&deals=false&vouchers=false&capacity=0",
        json.dumps([GID, SECOND], separators=(",", ":")).encode(),
        True,
    )
    assert [r[3] for r in requests] == [False, False, True, True, True]
    assert transport.closed
    with pytest.raises(AccessDenied):
        jobs.run_private_validation(actor, binding.profile)
    assert len(requests) == 5
    with db.transaction() as c:
        assert (
            c.execute("SELECT count(*) FROM price_jobs WHERE state='complete'").fetchone()[0] == 5
        )
        fetched = c.execute(
            "SELECT retrieved FROM price_retrieval_scope WHERE appid=620"
        ).fetchone()[0]
    fetch_label = datetime.fromtimestamp(fetched, UTC).strftime("%d %b %Y · %H:%M UTC")
    reported = "Latest price reported by ITAD:"
    warning = "Current Steam price could not be verified."
    app = create_app(Settings(database_path=db.path))
    with TestClient(app, base_url=ORIGIN) as client:
        client.get("/login")
        assert post(client, "/login", username="explorer", password=PASSPHRASE).status_code == 303
        assert post(client, "/onboarding", privacy="yes").status_code == 303
        listed = client.get(f"/wishlist?profile={binding.profile}")
        paid = client.get(f"/wishlist/620?profile={binding.profile}")
        free = client.get(f"/wishlist/440?profile={binding.profile}")
        assert listed.status_code == paid.status_code == free.status_code == 200
        assert "0 fresh comparable offers · 0 targets reached" in listed.text
        for page in (listed, paid):
            assert f"{reported} <strong>USD 9.99</strong> · fetched {fetch_label}" in page.text
            assert warning in page.text
        assert "No current qualifying comparable offer." in paid.text
        assert "More comparable observations are needed for a chart." in paid.text
        assert "USD 9.99" not in paid.text.split("Comparable history during active tracking", 1)[1]
        if free_offer:
            for page in (listed, free):
                assert f"{reported} <strong>USD 0.00</strong> · fetched {fetch_label}" in page.text
                assert warning in page.text
        else:
            for page in (listed, free):
                assert f"{reported} Unavailable." in page.text
                assert "USD 0.00" not in page.text

        app.state.auth.clock = lambda: paid_expiry + 1
        for path in ("/wishlist", "/wishlist/620"):
            page = client.get(f"{path}?profile={binding.profile}")
            assert page.status_code == 200
            assert f"{reported} Unavailable." in page.text
            assert "USD 9.99" not in page.text

        app.state.auth.clock = lambda: fetched + FRESH_SECONDS + 1
        for path in ("/wishlist", "/wishlist/440"):
            page = client.get(f"{path}?profile={binding.profile}")
            assert page.status_code == 200
            assert f"{reported} Unavailable · stale refresh." in page.text
            assert f"{reported} <strong>" not in page.text
            assert "USD 0.00" not in page.text

        app.state.auth.clock = lambda: fetched + FRESH_SECONDS + 2
        store.host_operator().set_consent(
            binding.profile,
            Consent(
                "itad.pricing",
                "revoked",
                iso(fetched + FRESH_SECONDS + 2),
                "synthetic-v1",
                "fixture owner opt-out",
            ),
        )
        for path in ("/wishlist", "/wishlist/620"):
            page = client.get(f"{path}?profile={binding.profile}")
            assert page.status_code == 200
            assert reported not in page.text
            assert "USD 9.99" not in page.text

    with db.transaction() as c:
        for table in (
            "price_events",
            "price_lows",
            "tracking_lows",
            "target_witnesses",
            "pricing_history",
            "delivery_outbox",
        ):
            assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        assert [
            tuple(r) for r in c.execute("SELECT * FROM price_rules ORDER BY appid,kind")
        ] == before


def test_no_dispatch_without_binding_and_quota(prepared, local_api):
    _, store, vault, actor, binding = prepared
    port, requests, _ = local_api
    with pytest.raises(ValidationError, match="provider dispatch closed"):
        PrivateITAD(binding)
    with pytest.raises(ValidationError, match="quota evidence unavailable"):
        PrivateITAD(replace(binding, quota_remaining=4), loopback_port=port)
    transport = PrivateITAD(replace(binding, authority="wrong"), loopback_port=port)
    adapter = ITAD(private=transport)
    assert adapter.fetch("shops", secret=lambda: None).state == "disabled"
    with pytest.raises(AccessDenied):
        PriceJobs(store, vault, adapter).run_private_validation(actor, binding.profile)
    assert transport.closed
    assert requests == []


@pytest.mark.parametrize(
    "mismatch", ["shop", "map", "appid", "body", "redirect", "budget", "deadline", "ledger"]
)
def test_private_transport_stops_before_extra_attempts(prepared, local_api, mismatch):
    db, store, vault, actor, binding = prepared
    port, requests, answers = local_api
    transport = PrivateITAD(binding, loopback_port=port)
    jobs = PriceJobs(store, vault, ITAD(private=transport))
    if mismatch == "shop":
        answers.append([{"id": 99, "title": "Steam", "deals": 1, "games": 2, "update": None}])
    elif mismatch == "map":
        answers.extend([retailer_replies()[0], [{"id": 99, "title": "Steam"}]])
    elif mismatch == "appid":
        answers.extend(
            retailer_replies() + [{"found": True, "game": {"id": SECOND, "type": "game"}}]
        )
    elif mismatch == "body":
        answers.append(b"")
    elif mismatch == "redirect":
        answers.append("redirect")
    elif mismatch in ("budget", "deadline"):
        transport.begin()
        if mismatch == "budget":
            transport.attempts = 5
        else:
            transport.started = time.monotonic() - 75
        assert (
            jobs.adapter.fetch("shops", secret=lambda: None, private_check=lambda: None).state
            == "private-stopped"
        )
        assert transport.closed
        assert requests == []
        return
    else:
        answers.extend(retailer_replies())
        (db.path.parent / "private-itad.once").touch(mode=0o600)
    assert jobs.run_private_validation(actor, binding.profile) != ("available",) * 5
    assert transport.closed
    assert (
        len(requests)
        == {"shop": 1, "map": 2, "appid": 3, "body": 1, "redirect": 1, "ledger": 0}[mismatch]
    )
