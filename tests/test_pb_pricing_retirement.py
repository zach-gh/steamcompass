"""D-067. Retire active pricing while preserving personal data and prior records."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from steamcompass.alerts import Alerts
from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, ProtectedVault, Secret
from steamcompass.database import Database
from steamcompass.delivery import DeliveryQueue
from steamcompass.demo_prices import seed_prices
from steamcompass.design_demo import seed_compatibility_alert, seed_wishlist
from steamcompass.operations import Operations
from steamcompass.records import ValidationError
from steamcompass.recovery import backup, restore
from steamcompass.repository import Store
from steamcompass.web import create_app
from steamcompass.wishlist import Wishlist, parse_notes
from tests.test_delivery import ready as old_delivery
from tests.test_owner_steam import KEY
from tests.test_owner_steam import owner as owner
from tests.test_phase5_operations import ready as ready
from tests.test_phase5_security import FORWARD, ORIGIN
from tests.test_web_security import browser as browser
from tests.test_web_security import login, post
from tools import qualify_itad
from tools.pb_recovery import _matching_key


def test_legacy_wishes_never_expose_commercial_controls_or_overwrite_notes(browser):
    client, auth = browser
    seed_prices(auth.db)
    login(client)
    path = "/wishlist/3100000?profile=1"
    detail = Wishlist(Store(auth.db), auth).detail(
        client.cookies["sc_session"], "1", 3100000, local=True
    )
    assert set(detail["w"]) == {"name", "note", "manual", "revision", "appid", "display_name"}
    for url in (
        "/",
        "/settings",
        "/privacy",
        "/onboarding",
        "/wishlist",
        path,
        "/wishlist/import",
        "/alerts",
        "/credentials",
    ):
        response = client.get(url)
        assert response.status_code == 200
        markup = response.text.replace(client.cookies["sc_csrf"], "").lower()
        for term in ("price", "pricing", "isthereanydeal", "itad", "targets", "tracking"):
            assert term not in markup, (url, term)
    assert post(client, path, revision="1", target="12.50").status_code == 400
    assert post(client, "/wishlist?profile=1", appid="99", tracking="yes").status_code == 400
    with pytest.raises(ValidationError):
        parse_notes(b"schema_version,appid,target_minor\n1,99,\n", "csv")
    assert "Authored synthetic demo record" in client.get(path).text
    assert post(client, path, revision="1", name="Local", note="Remember").status_code == 303
    with auth.db.transaction() as c:
        assert tuple(
            c.execute(
                "SELECT name,note,target_minor,tracking,alerts FROM wishlist "
                "WHERE appid=3100000 AND profile_id=1"
            ).fetchone()
        ) == ("Local", "Remember", 999, 0, 0)
        assert not c.execute("SELECT 1 FROM wishlist WHERE appid=99").fetchone()


def test_manual_demo_wishes_do_not_create_tracking_or_events(browser):
    _, auth = browser
    seed_wishlist(auth.db)
    with auth.db.transaction() as c:
        assert (
            c.execute("SELECT count(*) FROM wishlist WHERE tracking=0 AND alerts=0").fetchone()[0]
            == 6
        )
        for table in ("tracking_periods", "price_rules", "notification_events", "price_jobs"):
            assert not c.execute("SELECT 1 FROM " + table).fetchone()


def test_only_compatibility_is_counted_or_marked_even_by_bulk_action(browser):
    client, auth = browser
    seed_prices(auth.db)
    seed_compatibility_alert(auth.db)
    login(client)
    with pytest.raises(ValidationError):
        Alerts(Store(auth.db), auth).configure(
            client.cookies["sc_session"], 1, 3100000, "target", True, 1
        )
    with auth.db.transaction() as c:
        old = c.execute("SELECT id FROM price_events").fetchone()[0]
        current = c.execute("SELECT id FROM compatibility_events").fetchone()[0]
    assert "<strong>1</strong><span>Unread alerts" in client.get("/").text
    inbox = client.get("/alerts?profile=1&unread=yes").text
    assert "Compatibility changed" in inbox and current in inbox and old not in inbox
    assert post(client, "/alerts/read?profile=1", read="yes", event=old).status_code == 404
    assert post(client, "/alerts/read?profile=1", read="yes").status_code == 303
    assert "<strong>0</strong><span>Unread alerts" in client.get("/").text
    with auth.db.transaction() as c:
        assert [r[0] for r in c.execute("SELECT event_id FROM notification_reads")] == [current]
        assert c.execute("SELECT 1 FROM price_events WHERE id=?", (old,)).fetchone()


def test_old_alerts_never_enter_the_active_delivery_queue(tmp_path):
    db, auth, token, csrf, store, vault, _, _, _, old = old_delivery.__wrapped__(tmp_path)
    current = DeliveryQueue(
        store, auth, vault, old.destination, old.adapter, clock=old.clock, resolver=old.resolver
    )
    current.configure(token, csrf, True)
    assert current.enqueue() == 0
    with db.transaction(write=True) as c:
        event = c.execute("SELECT id FROM price_events").fetchone()[0]
        assert current.enqueue_event(c, event) == 0
    # Prove this fixture was otherwise eligible in the historical mock.
    assert old.enqueue() == 1


def test_worker_retires_old_work_only_once_and_respects_recovery_hold(browser):
    _, auth = browser
    db = auth.db
    seed_prices(db)
    seed_compatibility_alert(db)
    with db.transaction(write=True) as c:
        c.execute("UPDATE operation_state SET maintenance=1")
        c.execute("INSERT INTO price_schedules VALUES(1,1,'prices','old',3600,1)")
        c.execute(
            "INSERT INTO provider_activations VALUES('itad','itad.pricing',1,1,1,"
            "'obsolete','old',1,1,1,0)"
        )
        c.execute(
            "INSERT INTO price_jobs VALUES('old','prices','obsolete','[]','fixture',"
            "'running',1,0,3,99,'active',?)",
            (auth.clock(),),
        )
        c.execute(
            "INSERT INTO delivery_outbox(id,event_id,configuration_revision,"
            "credential_revision,state,eligible,outcome) "
            "SELECT id,id,1,1,'running',1,'running' FROM notification_events"
        )
    ops = Operations(db)
    assert ops.tick() == 0
    with db.transaction(write=True) as c:
        assert c.execute("SELECT state FROM price_jobs").fetchone()[0] == "running"
        c.execute("UPDATE operation_state SET maintenance=0")
    ops.tick()
    Operations(db).tick()
    with db.transaction() as c:
        assert tuple(c.execute("SELECT enabled,revision FROM provider_activations").fetchone()) == (
            0,
            2,
        )
        assert tuple(c.execute("SELECT authorization,cadence FROM price_schedules").fetchone()) == (
            "retired",
            3600,
        )
        assert tuple(c.execute("SELECT state,fence,lease FROM price_jobs").fetchone()) == (
            "cancelled",
            4,
            None,
        )
        states = dict(
            c.execute(
                "SELECT e.kind,o.state FROM delivery_outbox o "
                "JOIN notification_events e ON e.id=o.event_id"
            )
        )
        assert states == {"compatibility": "running", "target": "ambiguous"}
        assert c.execute("SELECT 1 FROM price_rules").fetchone()


def test_mixed_keyring_remains_recoverable_but_legacy_credentials_are_revoke_only(
    owner, tmp_path_factory
):
    tmp_path = tmp_path_factory.mktemp("separate")
    flow, token, csrf, clock = owner
    vault = flow.coordinator.vault
    db = flow.store.database
    with pytest.raises(CredentialError):
        ProtectedVault(db, flow.auth, vault.path, {("itad", "api-key"): tmp_path / "never-opened"})
    with pytest.raises(CredentialError):
        vault.replace(token, csrf, "itad", "api-key", "synthetic-old")
    with pytest.raises(CredentialError):
        vault.dispatch_secret("itad", "api-key", mock=True)
    vault.rotate(token, csrf)
    ring = _matching_key(db, vault.path)
    for root in (tmp_path / "snapshots", tmp_path / "rollback", tmp_path / "restored"):
        root.mkdir(mode=0o700)
    bundle = backup(db, tmp_path / "snapshots")
    recovered = Database(tmp_path / "restored" / "snapshot.sqlite3")
    restore(recovered, bundle, tmp_path / "rollback")
    assert _matching_key(recovered, vault.path) == ring
    assert (
        ProtectedVault(recovered, Auth(recovered), vault.path)
        .dispatch_secret("steam", "api-key", mock=True)
        .value
        == KEY
    )

    app = create_app(flow.coordinator.settings)
    app.state.auth.clock = clock
    headers = {
        **FORWARD,
        "origin": ORIGIN,
        "cookie": f"__Host-sc_session={token}; __Host-sc_csrf={csrf}",
    }
    with TestClient(
        app,
        base_url="http://compass.example.test",
        client=("127.0.0.1", 1),
        headers=headers,
        follow_redirects=False,
    ) as client:
        for url in ("/privacy?profile=1", "/credentials"):
            text = client.get(url).text
            assert "itad" not in text.replace(csrf, "").lower() and "Revoke unused" in text
        assert (
            client.post(
                "/privacy/consent",
                data={
                    "profile": "1",
                    "scope": "itad.pricing",
                    "owner": "yes",
                    "grant": "yes",
                    "csrf": csrf,
                },
            ).status_code
            == 403
        )
        for url in ("/privacy/consent", "/credentials"):
            assert (
                client.post(
                    url, data={"profile": "1", "intent": "revoke-retired", "csrf": csrf}
                ).status_code
                == 303
            )
        for url in ("/privacy?profile=1", "/credentials"):
            assert "Revoke unused" not in client.get(url).text
    with db.transaction() as c:
        assert (
            c.execute("SELECT status FROM profile_consent WHERE scope='itad.pricing'").fetchone()[0]
            == "revoked"
        )
        assert (
            c.execute(
                "SELECT ciphertext FROM provider_credentials WHERE provider='itad'"
            ).fetchone()[0]
            is None
        )
    assert vault.dispatch_secret("steam", "api-key", mock=True).value == KEY


def test_retired_qualification_refuses_nonmock_before_input_or_ledger():
    with pytest.raises(qualify_itad.Stop, match="retired"):
        qualify_itad.run_fixture(-1, lambda **_: object())
    with pytest.raises(qualify_itad.Stop, match="retired"):
        asyncio.run(qualify_itad.fetch(object(), Secret("synthetic-only"), None, "shops"))
