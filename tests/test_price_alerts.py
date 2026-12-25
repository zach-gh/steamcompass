"""Transactional synthetic prices, mapping conflicts, durable rearm and notification isolation."""

from dataclasses import replace

import pytest

from steamcompass.alerts import Alerts, evaluate
from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.price_store import detail, persist_prices, write_mapping
from steamcompass.pricing import Mapping, Money, Prices, offer
from steamcompass.records import ValidationError
from steamcompass.repository import Store
from steamcompass.wishlist import Wishlist
from tests.test_pricing import GID, NOW, deal

PASSPHRASE = "synthetic pricing voyage fixture"  # pragma: allowlist secret


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "alerts.sqlite3")
    seed(db, PASSPHRASE)
    auth = Auth(db)
    auth.clock = lambda: NOW
    # Login uses wall-clock seed session throttles but synthetic NOW is later.
    token, csrf = auth.login("explorer", PASSPHRASE, "synthetic")
    store = Store(db)
    wishes = Wishlist(store, auth)
    wishes.add(
        token,
        1,
        220,
        {"name": "Invented game", "tracking": True, "alerts": True, "target_minor": 1000},
    )
    with db.transaction(write=True) as c:
        write_mapping(c, Mapping(220, "found", GID, NOW, "game"))
    return db, auth, token, store, wishes, Alerts(store, auth, include_archived=True)


def observe(db, amount, stamp=NOW, *, strict=True, state="complete"):
    o = replace(offer(GID, deal(), NOW), price=Money(amount), observed=stamp, retrieved=stamp)
    if strict:
        o = replace(
            o,
            activation="direct-steam",
            edition="base-game",
            eligible_retailer=True,
            evidence="invented exact app/base-game direct storefront qualification",
        )
    with db.transaction(write=True) as c:
        persist_prices(c, 220, Prices(GID, (o,), None, None, None), stamp)
        if state != "complete":
            c.execute("UPDATE price_health SET state=?", (state,))
        evaluate(c, 1, 220, stamp)


def test_target_equal_trigger_continuing_rearm_and_restart(ready):
    db, auth, token, store, wishes, alerts = ready
    alerts.configure(token, 1, 220, "target", True, wishes.detail(token, "1", 220)["w"]["revision"])
    observe(db, 1000)
    assert alerts.page(token, 1)["count"] == 1
    observe(db, 999, NOW + 1)
    observe(db, 999, NOW + 2)
    assert Alerts(Store(db), auth, include_archived=True).page(token, 1)["count"] == 1
    observe(db, 1500, NOW + 3, state="failed")  # cannot rearm on failed or stale retained evidence
    observe(db, 999, NOW + 4)
    assert alerts.page(token, 1)["count"] == 1
    observe(db, 1500, NOW + 5)
    observe(db, 999, NOW + 6)
    assert alerts.page(token, 1)["count"] == 2
    observe(db, 999, NOW + 6)
    assert alerts.page(token, 1)["count"] == 2


def test_unknown_edition_drm_and_empty_never_trigger(ready):
    db, auth, token, store, wishes, alerts = ready
    alerts.configure(token, 1, 220, "target", True, wishes.detail(token, "1", 220)["w"]["revision"])
    observe(db, 500, strict=False)
    assert alerts.page(token, 1)["count"] == 0
    with db.transaction(write=True) as c:
        persist_prices(c, 220, Prices(GID, (), Money(1), None, None), NOW + 1)
        evaluate(c, 1, 220, NOW + 1)
    assert alerts.page(token, 1)["count"] == 0


def test_new_low_first_only_baseline_then_strict_improvement(ready):
    db, auth, token, store, wishes, alerts = ready
    alerts.configure(
        token, 1, 220, "local_low", True, wishes.detail(token, "1", 220)["w"]["revision"]
    )
    observe(db, 1500)
    assert alerts.page(token, 1)["count"] == 0
    observe(db, 1500, NOW + 1)
    observe(db, 1200, NOW + 2)
    observe(db, 1200, NOW + 3)
    observe(db, 1000, NOW + 4)
    assert alerts.page(token, 1)["count"] == 2


def test_incomplete_price_result_preserves_last_good(ready):
    db, auth, token, store, wishes, alerts = ready
    observe(db, 999)
    with db.transaction(write=True) as c:
        c.execute("UPDATE price_health SET state='failed',last_attempt=?", (NOW + 1,))
    data = detail(store, auth, token, 1, 220)
    assert data["best"]["offer"].price.minor == 999
    assert data["health"]["state"] == "failed"
    assert data["health"]["last_success"] == NOW


def test_mapping_conflict_stops_reuse_of_old_history(ready):
    from uuid import UUID

    db, auth, token, store, wishes, alerts = ready
    observe(db, 999)
    with db.transaction(write=True) as c:
        write_mapping(c, Mapping(220, "found", str(UUID(int=2)), NOW + 1, "game"))
    assert detail(store, auth, token, 1, 220)["best"] is None
    with db.transaction(write=True) as c:
        with pytest.raises(ValidationError):
            persist_prices(c, 220, Prices(GID, (), None, None, None), NOW + 2)


def test_event_state_and_read_mutation_rollback(ready):
    db, auth, token, store, wishes, alerts = ready
    alerts.configure(token, 1, 220, "target", True, wishes.detail(token, "1", 220)["w"]["revision"])
    with pytest.raises(RuntimeError), db.transaction(write=True) as c:
        o = replace(
            offer(GID, deal(), NOW),
            activation="direct-steam",
            edition="base-game",
            eligible_retailer=True,
            evidence="synthetic direct evidence",
        )
        persist_prices(c, 220, Prices(GID, (o,), None, None, None), NOW)
        evaluate(c, 1, 220, NOW)
        raise RuntimeError("invented transaction interruption")
    assert alerts.page(token, 1)["count"] == 0
    observe(db, 999)
    event = alerts.page(token, 1)["events"][0]["id"]
    alerts.mark(token, 1, event, True)
    assert alerts.page(token, 1)["unread_count"] == 0
    alerts.mark(token, 1, event, False)
    assert alerts.page(token, 1)["unread_count"] == 1
    from steamcompass.library import GameMissing

    with pytest.raises(GameMissing):
        alerts.mark(token, 2, event, True)


def test_wishlist_revision_change_suppresses_obsolete_rule(ready):
    db, auth, token, store, wishes, alerts = ready
    alerts.configure(token, 1, 220, "target", True, wishes.detail(token, "1", 220)["w"]["revision"])
    wishes.edit(
        token, 1, 220, wishes.detail(token, "1", 220)["w"]["revision"], {"target_minor": 500}
    )
    observe(db, 100)
    assert alerts.page(token, 1)["count"] == 0
    with db.transaction() as c:
        assert c.execute("SELECT state FROM price_rules").fetchone()[0] == "suppressed"


def test_typed_wishlist_price_filters_and_lifetime_summary(ready):
    from steamcompass.wishlist import Query

    db, auth, token, store, wishes, alerts = ready
    wishes.add(token, 1, 620, {"name": "Unpriced invention"})
    observe(db, 999)
    assert (
        wishes.browse(token, "1", Query(offer="comparable", reached="yes", sale="yes"))["count"]
        == 1
    )
    assert wishes.browse(token, "1", Query(offer="direct"))["count"] == 1
    assert wishes.browse(token, "1", Query(offer="third-party"))["count"] == 0
    assert wishes.browse(token, "1", Query(offer="unavailable"))["count"] == 1
    assert [r["appid"] for r in wishes.browse(token, "1", Query(sort="price"))["wishes"]] == [
        220,
        620,
    ]
    lifetime = detail(store, auth, token, 1, 220)["lifetime_low"]
    assert lifetime["minor"] == 999
    with db.transaction(write=True) as c:
        c.execute("DELETE FROM price_observations")
    assert detail(store, auth, token, 1, 220)["lifetime_low"]["minor"] == 999


def test_equal_time_conflicting_retrieval_rejected(ready):
    db, auth, token, store, wishes, alerts = ready
    observe(db, 999)
    with pytest.raises(ValidationError):
        observe(db, 800)
    assert detail(store, auth, token, 1, 220)["best"]["offer"].price.minor == 999


def test_read_state_is_per_user_and_revoked_assignment_is_rejected(ready):
    from steamcompass.repository import AccessDenied

    db, auth, token, store, wishes, alerts = ready
    revision = wishes.detail(token, "1", 220)["w"]["revision"]
    alerts.configure(token, 1, 220, "target", True, revision)
    observe(db, 999)
    invitation = auth.invite(token, "reader", "standard")
    auth.activate(invitation, PASSPHRASE, "synthetic")
    auth.assign(token, 2, 1, True)
    reader, _ = auth.login("reader", PASSPHRASE, "synthetic-reader")
    event = alerts.page(reader, 1)["events"][0]["id"]
    alerts.mark(reader, 1, event, True)
    assert alerts.page(reader, 1)["unread_count"] == 0
    assert alerts.page(token, 1)["unread_count"] == 1
    with pytest.raises(AccessDenied):
        alerts.page(reader, 2)
    auth.assign(token, 2, 1, False)
    auth.assign(token, 2, 1, True)
    with pytest.raises(AccessDenied):
        alerts.mark(reader, 1, event, False)
