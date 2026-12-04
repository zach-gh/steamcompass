"""Synthetic-only completion contracts, relevant outcomes and durable alert integration."""

import hashlib
import io
import json
import tarfile

import httpx2 as httpx
import pytest

from steamcompass.alerts import Alerts
from steamcompass.auth import Auth
from steamcompass.backlog import Backlog
from steamcompass.community import Archive, cache_path, import_archive
from steamcompass.compatibility_alerts import CompatibilityAlerts
from steamcompass.credentials import Secret
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.devices import Devices, execution, get_device, stamp
from steamcompass.enrichment import Enrichment, PublicObservation
from steamcompass.estimates import IGDB
from steamcompass.library import GameMissing
from steamcompass.recommendations import Query, Recommendations
from steamcompass.records import Consent
from steamcompass.repository import Store

AID = 3000000
PASSWORD = "synthetic evidence compass journey"  # pragma: allowlist secret - authored fixture
CLIENT = Secret("synthetic-client-identity")
SECRET = Secret("synthetic-client-secret")


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "evidence.sqlite3")
    seed(db, PASSWORD)
    store, auth = Store(db), Auth(db)
    token, csrf = auth.login("explorer", PASSWORD, "synthetic")
    devices = Devices(store, auth)
    did = devices.put(
        token,
        1,
        "Invented host",
        "linux-desktop",
        {"os": "linux", "gpu": "amd", "execution": "proton", "variant": "official"},
    )
    Enrichment(store).public(PublicObservation(AID, {"app_type": "game"}, auth.clock()))
    return db, store, auth, token, csrf, devices, did


def publish(ready, outcomes, *, age=0, gpu="amd", proton="stable", os="linux"):
    db, _, auth, *_ = ready
    records = [
        {
            "schema": "sc-synthetic-v1",
            "appid": AID,
            "timestamp": int(auth.clock()) - 100 - age + i,
            "outcome": outcome,
            "os": os,
            "gpu": gpu,
            "proton": proton,
        }
        for i, outcome in enumerate(outcomes)
    ]
    raw = json.dumps(records).encode()
    p = db.path.parent / "fixture.tar.gz"
    with tarfile.open(p, "w:gz", format=tarfile.USTAR_FORMAT) as t:
        member = tarfile.TarInfo("synthetic.json")
        member.size = len(raw)
        t.addfile(member, io.BytesIO(raw))
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    import_archive(p, cache_path(db.path), Archive("synthetic:phase4", digest))
    p.unlink()


def enable(ready):
    db, store, auth, token, _, _, did = ready
    with db.transaction() as c:
        d = get_device(c, 1, did)
        current = stamp(d, execution(c, 1, d))
    rules = CompatibilityAlerts(store, auth)
    rules.configure(token, 1, AID, did, True, 0, 0, current)
    return rules


@pytest.mark.parametrize(
    "outcomes,age,gpu,proton,expected",
    [
        (["works"] * 3, 0, "amd", "stable", 1),
        (["works"] * 2, 0, "amd", "stable", 0),
        (["works"] * 3, 366 * 86400, "amd", "stable", 0),
        (["works"] * 3, 0, "unknown", "stable", 0),
        (["works"] * 3, 0, "nvidia", "stable", 0),
        (["works"] * 3, 0, "amd", "experimental", 0),
        (["works", "problems", "works"], 0, "amd", "stable", 0),
        (["fails"] * 3, 0, "amd", "stable", 0),
    ],
)
def test_qualitative_strength_relevance_and_recency(ready, outcomes, age, gpu, proton, expected):
    db, store, auth, token, _, _, did = ready
    publish(ready, outcomes, age=age, gpu=gpu, proton=proton)
    result = Recommendations(store, auth).browse(token, "1", Query(device=did, retained=True))
    assert result["count"] == expected
    if expected:
        assert result["games"][0]["components"]["community"] == 25
        assert result["games"][0]["evidence"]["distinct_support"] == 3


def test_handheld_context_never_implied_by_desktop_or_gpu(ready):
    db, store, auth, token, _, devices, did = ready
    publish(ready, ["works"] * 4)
    hand = devices.put(
        token,
        1,
        "Invented Deck",
        "handheld",
        {"os": "linux", "gpu": "amd", "execution": "proton", "variant": "official"},
    )
    assert (
        Recommendations(store, auth).browse(token, "1", Query(device=hand, retained=True))["count"]
        == 0
    )


def test_alert_initial_baseline_real_observation_change_dedup_and_read_isolation(ready):
    db, store, auth, token, _, _, did = ready
    publish(ready, ["works"] * 3, age=200)
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    publish(ready, ["works", "works", "problems"])
    assert rules.evaluate(token, 1) == 1
    assert CompatibilityAlerts(store, Auth(db)).evaluate(token, 1) == 0
    alerts = Alerts(store, auth)
    result = alerts.page(token, 1)
    assert result["count"] == result["unread_count"] == 1
    event = result["events"][0]
    assert event["kind"] == "compatibility" and event["minor"] is None
    alerts.mark(token, 1, event["id"], True)
    assert alerts.page(token, 1)["unread_count"] == 0
    user = store.host_operator().create_user("second-reader")
    store.host_operator().assign(user.id, 1)
    auth.recover("second-reader", PASSWORD)
    second, _ = auth.login("second-reader", PASSWORD, "synthetic-two")
    assert alerts.page(second, 1)["unread_count"] == 1
    with pytest.raises(GameMissing):
        alerts.mark(token, 2, event["id"], True)


def test_alert_atomic_failure_rollback_and_transform_rebaseline(ready):
    db, store, auth, token, _, _, _ = ready
    publish(ready, ["works"] * 3, age=200)
    rules = enable(ready)
    rules.evaluate(token, 1)
    publish(ready, ["fails"] * 3)

    def fail(c, eid):
        assert c.execute("SELECT 1 FROM compatibility_events WHERE id=?", (eid,)).fetchone()
        raise RuntimeError("synthetic event hook failure")

    with pytest.raises(RuntimeError):
        rules.evaluate(token, 1, on_event=fail)
    assert Alerts(store, auth).page(token, 1)["count"] == 0
    with db.transaction(write=True) as c:
        assert c.execute("SELECT baseline FROM compatibility_rules").fetchone()[0] == "favorable"
        c.execute("UPDATE compatibility_rules SET contract='older-transform'")
    assert rules.evaluate(token, 1) == 0
    assert Alerts(store, auth).page(token, 1)["count"] == 0


@pytest.mark.parametrize("mutation", ["excluded", "device", "consent", "personal"])
def test_alert_rule_fences(ready, mutation):
    db, store, auth, token, _, devices, did = ready
    publish(ready, ["works"] * 3, age=200)
    rules = enable(ready)
    rules.evaluate(token, 1)
    publish(ready, ["fails"] * 3)
    if mutation == "excluded":
        Backlog(store, auth).edit(token, 1, AID, 0, {"excluded": True})
    elif mutation == "personal":
        Backlog(store, auth).edit(token, 1, AID, 0, {"priority": 3})
    elif mutation == "device":
        devices.put(token, 1, "Changed", "linux-desktop", {"gpu": "nvidia"}, None, did, 1, 1)
    else:
        store.host_operator().set_consent(
            1,
            Consent(
                "local.profile", "revoked", "2026-12-02T00:00:00+00:00", "synthetic", "withdrawn"
            ),
        )
        store.host_operator().set_consent(
            1,
            Consent(
                "local.profile", "granted", "2026-12-02T00:00:01+00:00", "synthetic", "regranted"
            ),
        )
    assert rules.evaluate(token, 1) == 0


def test_missing_stale_or_context_cache_cannot_create_or_erase_alerts(ready, tmp_path):
    from steamcompass.proton_cache import build_generation
    from tests.test_proton_normalization import archive, report

    db, store, auth, token, _, _, did = ready
    publish(ready, ["works"] * 3, age=200)
    rules = enable(ready)
    rules.evaluate(token, 1)
    path, source = archive(tmp_path, [report()] * 3)
    result = build_generation(path, cache_path(db.path), source, now=auth.clock())
    assert result["publication_eligible"]
    assert rules.evaluate(token, 1) == 0
    assert (
        Recommendations(store, auth).browse(token, "1", Query(device=did, retained=True))["count"]
        == 0
    )
    with db.transaction() as c:
        assert c.execute("SELECT baseline FROM compatibility_rules").fetchone()[0] == "favorable"
    publish(ready, ["fails"] * 3, age=366 * 86400)
    assert rules.evaluate(token, 1) == 0


def handler(calls, override=None):
    def respond(request):
        calls.append((request.url.path, bytes(request.content)))
        path = request.url.path.rsplit("/", 1)[-1]
        if override:
            special = override(path)
            if special is not None:
                return (
                    special
                    if isinstance(special, httpx.Response)
                    else httpx.Response(200, json=special)
                )
        values = {
            "token": {
                "access_token": "synthetic-access-token",
                "expires_in": 3600,
                "token_type": "bearer",
            },
            "external_game_sources": [{"id": 80, "name": "Steam"}],
            "external_games": [{"uid": str(AID), "game": 55, "external_game_source": 80}],
            "game_time_to_beats": [
                {
                    "game_id": 55,
                    "hastily": 3600,
                    "normally": 7200,
                    "completely": 18000,
                    "count": 10,
                    "updated_at": 1000,
                }
            ],
        }
        return httpx.Response(200, json=values[path])

    return respond


def test_mock_estimates_exact_source_units_redaction_and_token_expiry():
    calls = []
    clock = [2000.0]
    adapter = IGDB(httpx.MockTransport(handler(calls)), clock=lambda: clock[0])
    result = adapter.fetch(AID, CLIENT, SECRET)
    assert result.state == "available"
    assert result.estimate.normal_seconds == 7200 and result.estimate.samples == 10
    assert [c[0] for c in calls] == [
        "/oauth2/token",
        "/v4/external_game_sources",
        "/v4/external_games",
        "/v4/game_time_to_beats",
    ]
    assert b'uid="3000000"' in calls[2][1] and b"external_game_source=80" in calls[2][1]
    assert "synthetic-access-token" not in repr(adapter)
    adapter.fetch(AID, CLIENT, SECRET)
    assert sum(p == "/oauth2/token" for p, _ in calls) == 1
    clock[0] += 3600
    adapter.fetch(AID, CLIENT, SECRET)
    assert sum(p == "/oauth2/token" for p, _ in calls) == 2
    assert IGDB().fetch(AID, CLIENT, SECRET).state == "disabled"


@pytest.mark.parametrize(
    "endpoint,value,state",
    [
        ("external_game_sources", [], "ambiguous_mapping"),
        ("external_game_sources", [{"id": 1, "name": "Other"}], "ambiguous_mapping"),
        ("external_games", [], "not_found"),
        (
            "external_games",
            [{"uid": "03000000", "game": 55, "external_game_source": 80}],
            "ambiguous_mapping",
        ),
        (
            "external_games",
            [{"uid": str(AID), "game": 55, "external_game_source": 1}],
            "ambiguous_mapping",
        ),
        ("external_games", [{"name": "Signal Frontier", "game": 55}], "ambiguous_mapping"),
        (
            "external_games",
            [
                {"uid": str(AID), "game": 55, "external_game_source": 80},
                {"uid": str(AID), "game": 56, "external_game_source": 80},
            ],
            "ambiguous_mapping",
        ),
        ("game_time_to_beats", [], "unknown"),
        ("game_time_to_beats", [{"game_id": 55, "count": 0, "normally": 0}], "unknown"),
        (
            "game_time_to_beats",
            [{"game_id": 55, "count": 1, "normally": 0, "updated_at": 1000}],
            "unknown",
        ),
        ("game_time_to_beats", [{"game_id": 66, "count": 3, "normally": 100}], "unknown"),
        (
            "game_time_to_beats",
            [{"game_id": 55, "count": 2, "normally": True, "updated_at": 1000}],
            "invalid",
        ),
        (
            "game_time_to_beats",
            [{"game_id": 55, "count": 2, "normally": 100, "updated_at": 3000}],
            "invalid",
        ),
    ],
)
def test_mock_estimate_missing_ambiguous_and_invalid(endpoint, value, state):
    calls = []
    adapter = IGDB(
        httpx.MockTransport(handler(calls, lambda p: value if p == endpoint else None)),
        clock=lambda: 2000.0,
    )
    assert adapter.fetch(AID, CLIENT, SECRET).state == state


@pytest.mark.parametrize(
    "status,state",
    [
        (401, "denied"),
        (403, "denied"),
        (429, "rate_limited"),
        (503, "rate_limited"),
        (302, "unavailable"),
        (500, "unavailable"),
    ],
)
def test_mock_estimate_errors_no_retry(status, state):
    calls = []

    def override(p):
        if p == "external_game_sources":
            return httpx.Response(status, headers={"retry-after": "7200"})

    adapter = IGDB(httpx.MockTransport(handler(calls, override)), clock=lambda: 2000.0)
    result = adapter.fetch(AID, CLIENT, SECRET)
    assert result.state == state and len(calls) == 2
    if state == "rate_limited":
        assert result.retry >= 7200


def test_igdb_uses_protected_synthetic_vault_slots(ready, tmp_path):
    from steamcompass.credentials import CredentialError, Vault

    db, store, auth, token, csrf, _, _ = ready
    folder = tmp_path / "keys"
    folder.mkdir(mode=0o700)
    vault = Vault(db, auth, folder)
    vault.initialize(token, csrf)
    for identity, value in [("client-id", CLIENT.value), ("client-secret", SECRET.value)]:
        vault.replace(token, csrf, "igdb", identity, value)
    assert len(vault.status(token, include_conditional=True)) == 6
    cid = vault.dispatch_secret("igdb", "client-id", mock=True)
    secret = vault.dispatch_secret("igdb", "client-secret", mock=True)
    adapter = IGDB(httpx.MockTransport(handler([])), clock=lambda: 2000.0)
    assert adapter.fetch(AID, cid, secret).state == "available"
    with db.transaction() as c:
        assert CLIENT.value not in str(
            [tuple(r) for r in c.execute("SELECT * FROM provider_credentials")]
        )
    with pytest.raises(CredentialError):
        vault.dispatch_secret("igdb", "client-secret", mock=False)


def test_compatibility_event_device_deletion_removes_registry_and_read_state(ready):
    db, store, auth, token, _, devices, did = ready
    publish(ready, ["works"] * 3, age=200)
    rules = enable(ready)
    rules.evaluate(token, 1)
    publish(ready, ["fails"] * 3)
    assert rules.evaluate(token, 1) == 1
    alerts = Alerts(store, auth)
    alerts.mark(token, 1, None, True)
    devices.delete(token, 1, did, 1, 1)
    assert alerts.page(token, 1)["count"] == 0
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM notification_reads").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM notification_events").fetchone()[0] == 0
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("revoke", ["none", "device", "experience", "consent", "rule"])
def test_compatibility_optional_generic_outbox_and_revalidation(ready, tmp_path, revoke):
    from steamcompass.credentials import Vault
    from steamcompass.delivery import DeliveryQueue
    from steamcompass.engine_models import iso
    from steamcompass.ntfy import Destination, Ntfy

    db, store, auth, token, csrf, devices, did = ready
    folder = tmp_path / "notification-keys"
    folder.mkdir(mode=0o700)
    vault = Vault(db, auth, folder)
    vault.initialize(token, csrf)
    vault.replace(token, csrf, "ntfy", "bearer", "synthetic-notification-token")
    store.host_operator().set_consent(
        1, Consent("ntfy.delivery", "granted", iso(auth.clock()), "synthetic", "owner confirmed")
    )
    calls = []

    def send(request):
        calls.append(bytes(request.content))
        return httpx.Response(200)

    queue = DeliveryQueue(
        store,
        auth,
        vault,
        Destination("https://notifications.example/synthetic", ("93.184.216.34",), restricted=True),
        Ntfy(httpx.MockTransport(send)),
        resolver=lambda host: ("93.184.216.34",),
    )
    queue.configure(token, csrf, True)
    publish(ready, ["works"] * 3, age=200)
    rules = enable(ready)
    rules.evaluate(token, 1)
    publish(ready, ["fails"] * 3)
    if revoke == "none":
        assert rules.evaluate(token, 1) == 1
        assert queue.enqueue() == 1  # later opt-in/recovery shares the generic path
        assert queue.enqueue() == 0
    else:
        assert rules.evaluate(token, 1, on_event=queue.enqueue_event) == 1
    with db.transaction() as c:
        oid = c.execute("SELECT id FROM delivery_outbox").fetchone()[0]
        d = get_device(c, 1, did)
        current = stamp(d, execution(c, 1, d))
    if revoke == "device":
        devices.put(
            token, 1, "New GPU", "linux-desktop", {"os": "linux", "gpu": "nvidia"}, None, did, 1, 1
        )
    elif revoke == "experience":
        devices.observe(token, 1, AID, did, 1, 1, 0, "avoid", "Personal avoidance", None, current)
    elif revoke == "consent":
        store.host_operator().set_consent(
            1, Consent("ntfy.delivery", "revoked", iso(auth.clock()), "synthetic", "withdrawn")
        )
    elif revoke == "rule":
        rules.configure(token, 1, AID, did, False, 1, 0, current)
    result = queue.run(oid)
    assert result == ("delivered" if revoke == "none" else "cancelled")
    assert bool(calls) == (revoke == "none")
    assert all(b"3000000" not in body and b"Invented host" not in body for body in calls)
