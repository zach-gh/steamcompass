"""Synthetic local setup, organization, discovery and recovery navigation."""

from steamcompass.demo_facts import seed_facts
from steamcompass.demo_personal import seed_personal
from steamcompass.demo_prices import seed_prices
from tests.test_web_security import SECRET, login, post
from tests.test_web_security import browser as browser


def test_new_profile_handoff_uses_created_profile_and_consent(browser):
    client, auth = browser
    login(client)
    owner_id = "90000000000000003"
    response = post(client, "/profiles", steamid=owner_id, owner="yes")
    assert response.status_code == 303
    assert response.headers["location"] == "/profiles?profile=3"
    page = client.get(response.headers["location"]).text
    assert owner_id not in page
    assert "Local profile 3" in page and "0 library entries" in page
    assert 'href="/library/import?profile=3"' in page
    assert 'href="/library/import?profile=1"' not in page
    with auth.db.transaction(write=True) as c:
        c.execute(
            "UPDATE profile_consent SET status='revoked' "
            "WHERE profile_id=3 AND scope='local.profile'"
        )
    for route in ["/profiles", "/", "/library"]:
        page = client.get(route + "?profile=3").text
        assert 'href="/library/import?' not in page
        assert 'href="/privacy?profile=3"' in page


def test_local_profile_and_recovery_actions_are_role_aware(browser):
    client, auth = browser
    admin, _ = auth.login("explorer", SECRET, "host-admin")
    auth.activate(auth.invite(admin, "crew", "standard"), SECRET, "host-activation")
    auth.assign(admin, 2, 1, True)
    client.get("/login")
    assert post(client, "/login", username="crew", password=SECRET).status_code == 303
    for route in ["/", "/profiles", "/settings"]:
        response = client.get(route + "?profile=1")
        assert response.status_code == 200
        assert 'href="/library/import?' not in response.text
        assert "Create local profile" not in response.text
        assert 'href="#recovery"' not in response.text
        assert 'id="backups"' not in response.text


def test_return_to_stale_library_and_admin_recovery(browser):
    client, auth = browser
    login(client)
    with auth.db.transaction(write=True) as c:
        c.execute("UPDATE library SET observed_at='2001-02-03T12:00:00+00:00' WHERE profile_id=1")
    page = client.get("/?profile=1").text
    assert "Library records are over a week old" in page
    assert "03 Feb 2001" in page
    assert 'href="/library/import?profile=1"' in page
    assert "Library records are over a week old" not in client.get("/?profile=2").text
    settings = client.get("/settings?profile=1").text
    assert 'href="#recovery"' in settings and 'id="recovery"' in settings
    assert "keep the last good copy" in settings
    assert "review later deletions and consent" in settings


def test_backlog_page_scope_and_non_script_fallback(browser):
    client, _ = browser
    login(client)
    page = client.get("/backlog?profile=1&size=5&page=2").text
    assert "12 matching applications · page 2 of 3" in page
    assert "<option selected>5</option>" in page
    assert page.count('class="backlog-select"') == 5
    assert 'id="toggle-selection" hidden' in page
    assert '<button class="primary">Apply to selected games' in page
    assert "Selections apply only to this page" in page
    assert "size=5" in page and "#browse" in page
    empty = client.get("/backlog?profile=2").text
    assert "Your library is empty" in empty and "Save current search" in empty
    assert 'id="toggle-selection"' not in empty


def test_discovery_explains_device_and_preserves_it_in_actions(browser):
    client, auth = browser
    login(client)
    blank = client.get("/discover?profile=1").text
    assert "Add a device" in blank and "Without a device, compatibility is unknown." in blank
    seed_facts(auth.db)
    seed_personal(auth.db, SECRET)
    page = client.get("/discover?profile=1&device=1&retained=yes&session=30").text
    assert "1 eligible match" in page
    assert "Fits your 30 min window" in page and "Your device experience" in page
    assert "Current ownership uncertain" in page
    for anchor in ["preferences", "experience"]:
        assert f'href="/library/3000000?profile=1&amp;device=1#{anchor}"' in page


def test_wishlist_preferences_precede_rules_and_evidence(browser):
    client, auth = browser
    login(client)
    seed_prices(auth.db)
    path = "/wishlist/3100000?profile=1"
    page = client.get(path).text
    assert page.index('id="tracking"') < page.index('id="rules"') < page.index('id="offers"')
    assert "A target alone does not create an alert" in page
    assert "Configured · Requires qualifying evidence" in page
    assert "Automatic price checks are off" in page
    response = post(
        client,
        path,
        name="Starfall",
        target="8.35",
        currency="USD",
        revision="1",
        tracking="on",
        alerts="on",
        note="",
    )
    assert response.status_code == 303
    page = client.get(path).text
    assert "Needs reset" in page and "Review this rule" in page
    assert "USD 8.35" in page
