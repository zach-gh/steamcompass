"""Optional synthetic outbox persistence, independent in-app history and conservative ambiguity."""

import httpx2 as httpx
import pytest

from steamcompass.alerts import Alerts
from steamcompass.delivery import DeliveryQueue
from steamcompass.engine_models import iso
from steamcompass.ntfy import Destination, Ntfy
from steamcompass.records import Consent
from tests.test_price_alerts import observe
from tests.test_price_jobs import ready as jobs_ready


@pytest.fixture
def ready(tmp_path):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = jobs_ready.__wrapped__(tmp_path)
    alerts = Alerts(store, auth, include_archived=True)
    with db.transaction() as c:
        revision = c.execute(
            "SELECT revision FROM wishlist WHERE profile_id=1 AND appid=220"
        ).fetchone()[0]
    alerts.configure(token, 1, 220, "target", True, revision)
    observe(db, 999)
    host.set_consent(
        1, Consent("ntfy.delivery", "granted", iso(clock[0]), "synthetic-v1", "synthetic owner")
    )
    vault.replace(token, csrf, "ntfy", "bearer", "synthetic-notification-token")
    destination = Destination(
        "https://notifications.example/synthetic", ("93.184.216.34",), restricted=True
    )
    queue = DeliveryQueue(
        store,
        auth,
        vault,
        destination,
        Ntfy(httpx.MockTransport(lambda r: httpx.Response(200))),
        clock=lambda: clock[0],
        include_archived=True,
        resolver=lambda host: ("93.184.216.34",),
    )
    return db, auth, token, csrf, store, vault, host, clock, alerts, queue


def item(db):
    with db.transaction() as c:
        return dict(c.execute("SELECT * FROM delivery_outbox ORDER BY id LIMIT 1").fetchone())


def test_in_app_independent_and_durable_delivery(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    assert alerts.page(token, 1)["count"] == 1
    assert queue.enqueue() == 0
    queue.configure(token, csrf, True)
    assert queue.enqueue() == 1
    assert queue.enqueue() == 0
    row = item(db)
    assert queue.run(row["id"]) == "delivered"
    assert queue.run(row["id"]) == "inactive"
    assert alerts.page(token, 1)["unread_count"] == 1


def test_configuration_revocation_cancels_pending(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    queue.configure(token, csrf, True)
    queue.enqueue()
    row = item(db)
    queue.configure(token, csrf, False, 1)
    assert queue.run(row["id"]) == "inactive"
    assert item(db)["state"] == "cancelled"
    assert alerts.page(token, 1)["count"] == 1


@pytest.mark.parametrize("change", ["consent", "credential", "rule", "tracking"])
def test_revoked_jobs_do_not_send(ready, change):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    queue.configure(token, csrf, True)
    queue.enqueue()
    if change == "consent":
        host.set_consent(
            1, Consent("ntfy.delivery", "revoked", iso(clock[0]), "synthetic-v1", "synthetic owner")
        )
        host.set_consent(
            1, Consent("ntfy.delivery", "granted", iso(clock[0]), "synthetic-v1", "synthetic owner")
        )
    elif change == "credential":
        vault.replace(token, csrf, "ntfy", "bearer", "synthetic-replacement-token")
    else:
        with db.transaction(write=True) as c:
            if change == "rule":
                c.execute("UPDATE price_rules SET revision=revision+1")
            else:
                c.execute("UPDATE wishlist SET tracking=0,revision=revision+1")
    calls = []
    queue.adapter = Ntfy(httpx.MockTransport(lambda r: calls.append(r)))
    assert queue.run(item(db)["id"]) == "cancelled"
    assert calls == []


def test_timeout_is_not_automatically_replayed(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready

    def timeout(request):
        raise httpx.ReadTimeout("synthetic timeout")

    queue.adapter = Ntfy(httpx.MockTransport(timeout))
    queue.configure(token, csrf, True)
    queue.enqueue()
    row = item(db)
    assert queue.run(row["id"]) == "ambiguous"
    assert queue.run(row["id"]) == "inactive"
    assert alerts.page(token, 1)["count"] == 1


def test_restart_after_intent_preserves_ambiguity(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    queue.configure(token, csrf, True)
    queue.enqueue()
    with db.transaction(write=True) as c:
        c.execute("UPDATE delivery_outbox SET state='running',lease=?", (clock[0] + 30,))
    assert queue.recover() == 0
    clock[0] += 31
    assert queue.recover() == 1
    assert item(db)["state"] == "ambiguous"


def test_event_state_and_optional_intent_share_one_transaction(ready):
    from dataclasses import replace

    from steamcompass.alerts import evaluate
    from steamcompass.price_store import persist_prices
    from steamcompass.pricing import Money, Prices, offer
    from tests.test_pricing import GID, NOW, deal

    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    queue.configure(token, csrf, True)
    # Reset the already triggered fixture rule explicitly, then simulate a new observation.
    with db.transaction(write=True) as c:
        c.execute("UPDATE price_rules SET armed=1,last_observed=NULL,episode=episode+1")
    o = replace(
        offer(GID, deal(), NOW),
        observed=NOW + 1,
        retrieved=NOW + 1,
        price=Money(800),
        activation="direct-steam",
        edition="base-game",
        eligible_retailer=True,
        evidence="synthetic comparable scope",
    )
    with pytest.raises(RuntimeError), db.transaction(write=True) as c:
        persist_prices(c, 220, Prices(GID, (o,), None, None, None), NOW + 1)
        evaluate(c, 1, 220, NOW + 1, on_event=queue.enqueue_event)
        assert c.execute("SELECT count(*) FROM delivery_outbox").fetchone()[0] == 1
        raise RuntimeError("synthetic interruption after outbox intent")
    assert alerts.page(token, 1)["count"] == 1
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM delivery_outbox").fetchone()[0] == 0
    with db.transaction(write=True) as c:
        persist_prices(c, 220, Prices(GID, (o,), None, None, None), NOW + 1)
        evaluate(c, 1, 220, NOW + 1, on_event=queue.enqueue_event)
    assert alerts.page(token, 1)["count"] == 2
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM delivery_outbox").fetchone()[0] == 1


def test_consent_change_during_dns_check_stops_before_send(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    queue.configure(token, csrf, True)
    queue.enqueue()
    calls = []

    def resolve(hostname):
        host.set_consent(
            1, Consent("ntfy.delivery", "revoked", iso(clock[0]), "synthetic-v1", "synthetic owner")
        )
        return ("93.184.216.34",)

    queue.resolver = resolve
    queue.adapter = Ntfy(httpx.MockTransport(lambda r: calls.append(r)))
    assert queue.run(item(db)["id"]) == "cancelled"
    assert calls == []


def test_successful_send_invalidated_inflight_is_recorded_ambiguous(ready):
    db, auth, token, csrf, store, vault, host, clock, alerts, queue = ready
    queue.configure(token, csrf, True)
    queue.enqueue()

    def handler(request):
        host.set_consent(
            1, Consent("ntfy.delivery", "revoked", iso(clock[0]), "synthetic-v1", "synthetic owner")
        )
        return httpx.Response(200)

    queue.adapter = Ntfy(httpx.MockTransport(handler))
    assert queue.run(item(db)["id"]) == "ambiguous"
    assert item(db)["outcome"] == "accepted"
