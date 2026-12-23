"""Profile-scoped dashboard links, queue ordering and per-account read state."""

from html import unescape

import pytest

from steamcompass.alerts import Alerts
from steamcompass.backlog import Backlog
from steamcompass.dashboard import overview_data
from steamcompass.demo_prices import seed_prices
from steamcompass.design_demo import STAMP
from steamcompass.records import LibraryObservation
from steamcompass.repository import Store
from steamcompass.wishlist import Query, Snapshot, Wishlist, apply_snapshot
from tests.test_web_security import SECRET, login, post
from tests.test_web_security import browser as browser


@pytest.fixture
def dashboard(browser):
    client, auth = browser
    token, _ = auth.login("explorer", SECRET, "dashboard-fixture")
    return client, Store(auth.db), auth, token


def test_up_next_uses_manual_queue_then_stable_ties_and_reflects_edits(dashboard):
    client, store, auth, token = dashboard
    backlog = Backlog(store, auth)

    def next_game():
        return overview_data(store, auth, token, "1")["signals"]["next_game"]

    assert next_game() is None
    for offset, status, priority, excluded in [
        (0, "completed", 3, False),
        (1, "in-progress", 3, True),
        (2, "in-progress", 1, False),
        (3, "unstarted", 2, False),
        (4, "in-progress", 2, False),
        (5, "in-progress", 2, False),
    ]:
        backlog.edit(
            token,
            1,
            3000000 + offset,
            0,
            {"status": status, "priority": priority, "excluded": excluded},
        )
    assert next_game()["appid"] == 3000004
    login(client)
    assert 'href="/library/3000004?profile=1"' in client.get("/").text
    response = post(
        client,
        "/backlog-bulk?profile=1",
        select_3000004="1",
        select_3000005="1",
        status="completed",
    )
    assert response.status_code == 303
    assert next_game()["appid"] == 3000003
    backlog.edit(token, 1, 3000003, 1, {"excluded": True})
    assert next_game()["appid"] == 3000002


def test_overlapping_appids_keep_names_status_and_destinations_profile_local(dashboard):
    client, store, auth, token = dashboard
    aid = 3000000
    store.personal(store.trusted_actor(1)).put_library(
        2, [LibraryObservation(aid, "synthetic", STAMP, "second-library")]
    )
    with auth.db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO profile_games(profile_id,appid,name,source,observed_at) "
            "VALUES(2,?,?,'synthetic',?)",
            (aid, "Glacier <Pilot>", STAMP),
        )
    backlog = Backlog(store, auth)
    backlog.edit(token, 1, aid, 0, {"status": "completed"})
    backlog.edit(token, 2, aid, 0, {"status": "unstarted", "priority": 3})
    login(client)
    first = client.get("/?profile=1")
    assert "Glacier" not in first.text
    assert overview_data(store, auth, token, "1")["signals"]["next_game"] is None
    second = client.get("/?profile=2", headers={"hx-request": "true"})
    assert second.status_code == 200 and second.headers["cache-control"] == "no-store"
    assert "Glacier &lt;Pilot&gt;" in second.text and "Signal Frontier" not in second.text
    assert 'href="/library/3000000?profile=2"' in second.text
    assert "profile=1" not in second.text
    for section in ("library", "discover", "backlog", "wishlist", "alerts", "settings"):
        assert f'href="/{section}?profile=2"' in second.text
    assert (
        overview_data(store, auth, token, "2")["signals"]["next_game"]["name"] == "Glacier <Pilot>"
    )


def test_dashboard_counts_current_wishlist_memberships_once_including_paused(dashboard):
    _, store, auth, token = dashboard
    wishes = Wishlist(store, auth)
    for aid in (3500000, 3500001):
        wishes.add(token, 1, aid, {"tracking": False})
    wishes.add(token, 2, 3500001, {})
    with auth.db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((3500000, 1, None), (3500002, 2, None)), 123, "complete"))
    assert overview_data(store, auth, token, "1")["signals"]["wishlist"] == 3
    for aid in (3500000, 3500001):
        wishes.remove(token, 1, aid, wishes.detail(token, "1", aid)["w"]["revision"])
    assert wishes.browse(token, "1", Query())["count"] == 2
    assert overview_data(store, auth, token, "1")["signals"]["wishlist"] == 2
    assert overview_data(store, auth, token, "2")["signals"]["wishlist"] == 1


def test_dashboard_unread_is_per_account_and_limited_to_authorized_profile(dashboard):
    client, store, auth, admin = dashboard
    seed_prices(auth.db)
    alerts = Alerts(store, auth)
    events = alerts.page(admin, 1)["events"]
    assert events
    alerts.mark(admin, 1, None, True)
    auth.activate(auth.invite(admin, "co-pilot", "standard"), SECRET, "second-account")
    auth.assign(admin, 2, 1, True)
    client.get("/login")
    assert post(client, "/login", username="co-pilot", password=SECRET).status_code == 303
    page = client.get("/?profile=1")
    assert f"<strong>{len(events)}</strong><span>Unread alerts</span>" in page.text
    assert 'href="/alerts?profile=1&unread=yes"' in unescape(page.text)
    assert overview_data(store, auth, admin, "1")["signals"]["unread"] == 0
    denied = client.get("/?profile=2", headers={"hx-request": "true"})
    assert denied.status_code == 403 and "Unread alerts" not in denied.text
    assert post(client, "/alerts/read?profile=1", read="yes").status_code == 303
    assert "<strong>0</strong><span>Unread alerts</span>" in client.get("/").text
    alerts.mark(admin, 1, events[0]["id"], False)
    assert overview_data(store, auth, admin, "1")["signals"]["unread"] == 1
    assert overview_data(store, auth, admin, "2")["signals"]["unread"] == 0
    assert "<strong>0</strong><span>Unread alerts</span>" in client.get("/").text
