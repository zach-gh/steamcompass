"""Large result navigation and offline price alert guidance."""

import pytest

from steamcompass.alerts import Alerts
from steamcompass.demo_prices import seed_prices
from steamcompass.repository import Store
from steamcompass.wishlist import Wishlist
from tests.test_web_security import SECRET, login
from tests.test_web_security import browser as browser


@pytest.mark.parametrize("area", ["library", "backlog", "wishlist"])
def test_skip_long_results_only_when_more_pages_exist(browser, area):
    client, auth = browser
    seed_prices(auth.db)
    login(client)
    path = f"/{area}?profile=1"
    first = client.get(path + "&size=2", headers={"HX-Request": "true"}).text
    assert first.count('href="#pages"') == first.count('id="pages" tabindex="-1"') == 1
    if area == "backlog":
        assert first.count('href="#bulk-status"') == 2
    assert 'href="#pages"' not in client.get(path + "&size=100").text
    assert 'href="#pages"' not in client.get(path + "&size=2&page=100").text


def test_empty_alerts_offer_the_current_profiles_next_step(browser):
    client, auth = browser
    login(client)
    store = Store(auth.db)
    wishes = Wishlist(store, auth)
    token = auth.login("explorer", SECRET, "synthetic")[0]
    wishes.add(token, 1, 3100000, {"target_minor": 600, "tracking": True, "alerts": True})
    revision = wishes.detail(token, "1", 3100000)["w"]["revision"]
    Alerts(store, auth).configure(token, 1, 3100000, "target", True, revision)
    configured = client.get("/alerts?profile=1").text
    assert "Automatic price checks and external delivery are off" in configured
    assert "disabled>Mark all read" in configured
    assert 'href="/wishlist?profile=1&amp;rules=configured"' in configured
    assert 'href="/settings?profile=1#pricing"' in configured
    empty = client.get("/alerts?profile=2").text
    assert "enable its target rule" in empty
    assert "Review configured rules" not in empty
    assert 'href="/settings?profile=2#pricing"' in empty
    unread = client.get("/alerts?profile=1&unread=yes").text
    assert "caught up" in unread and "Review configured rules" not in unread
