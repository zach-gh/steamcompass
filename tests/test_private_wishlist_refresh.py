"""Direct Steam-only preparation stays inside the synthetic job path."""

import httpx2 as httpx
import pytest

from steamcompass.engine_models import iso
from steamcompass.pricing import FRESH_SECONDS, ITAD
from steamcompass.records import Consent, ValidationError
from steamcompass.repository import AccessDenied
from tests.test_price_alerts import PASSPHRASE
from tests.test_price_evidence import discovered
from tests.test_price_jobs import ready as ready
from tests.test_pricing import GID, deal
from tests.test_pricing_application import PRODUCT, SHOP, WISH, authored_qualification, usd
from tests.test_pricing_application import browser as browser
from tests.test_web_security import post


def private_job(ready, reply):
    _, _, _, _, _, _, jobs, actor, _, clock = ready

    def serve(request):
        assert request.url.path == "/games/prices/v3"
        assert request.url.params["country"] == "US"
        assert request.url.params["shops"] == str(SHOP)
        assert request.url.params["vouchers"] == "false"
        assert request.content == b'["00000000-0000-0000-0000-000000000001"]'
        return reply

    jobs.adapter = ITAD(httpx.MockTransport(serve), clock=lambda: clock[0])
    job = jobs.submit(((actor, 1, 220),), steam_only=True)
    return job, jobs.run(job)


def current(ready, shop=SHOP):
    row = deal(
        shop={"id": shop, "name": "Steam"},
        url=PRODUCT,
        price=usd(900),
        regular=usd(2000),
        timestamp=iso(ready[-1][0]),
    )
    return httpx.Response(
        200,
        json=[{"id": GID, "deals": [row], "historyLow": {"all": usd(25), "y1": None, "m3": None}}],
    )


def test_private_refresh_requires_opt_in_and_fresh_discovery(ready):
    _, _, _, _, _, _, jobs, actor, host, clock = ready
    with pytest.raises(ValidationError, match="fresh direct Steam identity"):
        jobs.submit(((actor, 1, 220),), steam_only=True)
    discovered(ready)
    host.set_consent(
        1, Consent("itad.pricing", "revoked", iso(clock[0]), "synthetic-v1", "fixture revoke")
    )
    with pytest.raises(AccessDenied):
        jobs.submit(((actor, 1, 220),), steam_only=True)


def test_private_refresh_shows_unavailable_and_stale_without_alerts(browser, ready, monkeypatch):
    db, _, _, _, _, _, jobs, _, _, clock = ready
    assert "Prices are unavailable." in browser.get(WISH).text
    discovered(ready)
    authored_qualification(monkeypatch)
    assert private_job(ready, current(ready))[1] == "available"
    assert "Direct Steam: USD 9.00" in browser.get(WISH).text
    with db.transaction() as c:
        assert tuple(
            c.execute("SELECT coverage,population,as_of FROM price_retrieval_scope").fetchone()
        ) == ("observed-series", f"US:USD:observed-direct-steam:{SHOP}", None)
        assert c.execute("SELECT count(*) FROM price_lows").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM price_events").fetchone()[0] == 0
        assert (
            c.execute("SELECT count(*) FROM price_rules WHERE baseline IS NOT NULL").fetchone()[0]
            == 0
        )

    clock[0] += 2
    failed, outcome = private_job(ready, httpx.Response(503))
    assert outcome == "transient"
    assert jobs.run(failed) == "inactive"
    detail = browser.get(WISH).text
    assert "Prices are stale." in detail
    assert "Last direct Steam observation: USD 9.00" in detail
    assert "Fresh eligible offer" not in detail
    assert "0 events" in browser.get("/alerts?profile=1").text

    clock[0] += FRESH_SECONDS + 1
    browser.cookies.clear()
    browser.get("/login")
    assert post(browser, "/login", username="explorer", password=PASSPHRASE).status_code == 303
    detail = browser.get(WISH).text
    assert "Prices are stale." in detail and "Prices are unavailable." in detail
    assert "Last direct Steam observation: USD 9.00" not in detail


def test_private_refresh_rejects_undiscovered_retailer(ready):
    discovered(ready)
    assert private_job(ready, current(ready, shop=999))[1] == "invalid"
    with ready[0].transaction() as c:
        assert c.execute("SELECT count(*) FROM price_observations").fetchone()[0] == 0


def test_broad_job_cannot_reuse_private_filtered_result(ready):
    _, _, _, _, _, _, jobs, actor, _, clock = ready
    discovered(ready)
    broad = jobs.submit(((actor, 1, 220),))
    clock[0] += 2
    assert private_job(ready, current(ready))[1] == "available"
    clock[0] += 2
    requests = []

    def serve(request):
        requests.append(request)
        assert "shops" not in request.url.params
        return current(ready)

    jobs.adapter = ITAD(httpx.MockTransport(serve), clock=lambda: clock[0])
    assert jobs.run(broad) == "available"
    assert len(requests) == 1
