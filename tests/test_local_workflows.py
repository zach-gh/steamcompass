"""Provider-disabled Discover, account, wishlist and alert workflows."""

import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

from steamcompass.alerts import Alerts
from steamcompass.demo_facts import seed_facts
from steamcompass.demo_personal import seed_personal
from steamcompass.demo_prices import seed_prices
from steamcompass.repository import Store
from steamcompass.wishlist import Query, Wishlist
from tests.test_web_security import SECRET, login, post
from tests.test_web_security import browser as browser


def test_discover_accounting_device_reasons_and_manual_overrides(browser):
    client, auth = browser
    seed_facts(auth.db)
    seed_personal(auth.db, SECRET)
    login(client)
    response = client.get("/discover?profile=1&device=1&retained=yes&session=30")
    assert response.status_code == 200
    assert "1 eligible match" in response.text
    assert "25 min · Fits your 30 min window" in response.text
    assert "80h · Your estimate" in response.text
    assert "Your device experience</dt><dd>+40" in response.text
    assert "Current ownership uncertain" in response.text
    assert "69 ranking points" in response.text
    assert "Moss &amp; Meridian" not in response.text
    page = client.get("/discover?profile=1&device=1&retained=yes")
    assert "1 ruled out by device evidence" in page.text
    assert "7 without favorable device evidence" in page.text
    detail = client.get("/library/3000000?profile=1").text
    assert 'href="#experience"' in detail and 'id="experience"' in detail
    assert "In progress · High priority" in detail
    assert "Stale" in detail.split("Valve Steam Deck assessment")[1].split("Community evidence")[0]


def test_discover_explicit_unknown_choices_preserve_constraints(browser):
    client, auth = browser
    seed_personal(auth.db, SECRET)
    login(client)
    response = client.get("/discover?profile=1&tag=evening&session=30&page=2")
    assert "No eligible games" in response.text
    assert "Signal Frontier" not in response.text
    links = dict(
        (label.split()[1], unescape(url))
        for url, label in re.findall(r'href="([^"]+)">(Include [^<]+)</a>', response.text)
    )
    params = parse_qs(urlsplit(links["unknown"]).query)
    assert params["tag"] == ["evening"] and params["page"] == ["1"]
    assert params["session"] == ["30"] and "retained" not in params
    assert "unknown_type=yes" in links["unknown"] and "uncertainty=explore" in links["unknown"]
    assert "uncertainty=confirmed" in links["retained"]
    assert "Signal Frontier" not in client.get(links["unknown"]).text
    result = client.get(links["unknown"].replace("retained=", "retained=yes"))
    assert "Signal Frontier" in result.text and "Unknown application type" in result.text
    assert "Moss &amp; Meridian" not in result.text
    assert "Your library is empty" in client.get("/discover?profile=2").text


def test_rule_filters_distinguish_preferences_and_current_revisions(browser):
    client, auth = browser
    token, _ = auth.login("explorer", SECRET, "rule-fixture")
    store = Store(auth.db)
    wishes, alerts = Wishlist(store, auth), Alerts(store, auth)
    login(client)
    for pid in (1, 2):
        wishes.add(
            token,
            pid,
            4001001,
            {"name": "Winter & Sky", "tracking": True, "alerts": True, "target_minor": 0},
        )

    def count(value, pid="1"):
        return wishes.browse(token, pid, Query(rules=value))["count"]

    def revision():
        return wishes.detail(token, "1", 4001001)["w"]["revision"]

    assert count("none") == 1 and count("configured") == 0
    alerts.configure(token, 1, 4001001, "target", True, revision())
    assert count("configured") == 1 and count("configured", "2") == 0
    assert count("reset") == 0
    link = "/wishlist/4001001?profile=1&q=Winter+%26+Sky&rules=configured"
    page = client.get("/wishlist?profile=1&q=Winter+%26+Sky&rules=configured")
    assert link in unescape(page.text) and "Rule configured" in page.text
    detail = client.get(link)
    assert 'name="enabled" checked' in detail.text and "USD 0.00" in detail.text
    response = post(
        client,
        link,
        name="Winter & Sky",
        revision=str(revision()),
        target="2.50",
        tracking="on",
        alerts="on",
    )
    assert response.headers["location"] == link
    assert count("reset") == count("none") == 1 and count("configured") == 0
    assert "Rule needs reset" in client.get("/wishlist?profile=1&rules=reset").text
    assert "Needs reset" in client.get(link).text
    assert "No games match" in client.get("/wishlist?profile=1&rules=configured").text
    assert client.get("/wishlist?rules=unknown").status_code == 400
    assert post(client, link + "&rules=none", revision=str(revision())).status_code == 400
    alerts.configure(token, 1, 4001001, "target", True, revision(), 1)
    assert count("reset") == 0 and count("configured") == 1


def test_read_action_retains_unread_view_and_page(browser):
    client, auth = browser
    seed_prices(auth.db)
    login(client)
    page = client.get("/alerts?profile=1&unread=yes")
    assert "/alerts/read?profile=1&amp;unread=yes" in page.text
    response = post(client, "/alerts/read?profile=1&unread=yes&page=2", read="yes")
    assert response.headers["location"] == "/alerts?profile=1&unread=yes&page=2"
    assert "You’re caught up" in client.get(response.headers["location"]).text


@pytest.mark.parametrize("action,field", [("manage", "enabled"), ("assign", "grant")])
def test_administrator_must_choose_access_change(browser, action, field):
    client, auth = browser
    token, _ = auth.login("explorer", SECRET, "admin-fixture")
    auth.activate(auth.invite(token, "reader", "standard"), SECRET, "reader-fixture")
    auth.assign(token, 2, 1, True)
    login(client)
    assert f'name="{field}" required' in client.get("/admin").text
    data = {"action": action, "user": "2", "role": "standard", "profile": "1"}
    for value in ({}, {field: "maybe"}):
        assert post(client, "/admin", **data, **value).status_code == 400
    with auth.db.transaction() as c:
        assert c.execute("SELECT enabled FROM app_users WHERE id=2").fetchone()[0]
        assert c.execute("SELECT 1 FROM profile_assignments WHERE user_id=2").fetchone()
    assert post(client, "/admin", **data, **{field: "no"}).status_code == 303


def test_unassigned_account_has_no_broken_profile_links(browser):
    client, auth = browser
    token, _ = auth.login("explorer", SECRET, "admin-fixture")
    auth.activate(auth.invite(token, "reader", "standard"), SECRET, "reader-fixture")
    client.get("/login")
    post(client, "/login", username="reader", password=SECRET)
    for route in ("alerts", "wishlist", "devices", "discover", "backlog"):
        page = client.get("/" + route)
        assert page.status_code == 200
        assert "?profile=" not in page.text
        assert "assigned" in page.text
