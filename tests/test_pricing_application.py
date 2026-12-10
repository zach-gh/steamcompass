"""Synthetic offer qualification through the worker, wishlist and in-app alerts."""

from dataclasses import replace

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from steamcompass import price_jobs
from steamcompass.config import Settings
from steamcompass.engine_models import iso
from steamcompass.pricing import prices
from steamcompass.web import create_app
from steamcompass.wishlist import Wishlist
from tests.test_price_alerts import PASSPHRASE
from tests.test_price_evidence import discovered, run_kind
from tests.test_price_jobs import ready as ready
from tests.test_pricing import GID, deal
from tests.test_web_security import ORIGIN, post

WISH = "/wishlist/220?profile=1"
ALERTS = "/alerts?profile=1"
PRODUCT = "https://store.steampowered.com/app/220/?fixture=retained"
SHOP = 777


@pytest.fixture
def browser(ready):
    db, auth, token, _, store, _, _, _, _, clock = ready
    wishes = Wishlist(store, auth)
    revision = wishes.detail(token, "1", 220)["w"]["revision"]
    app = create_app(Settings(database_path=db.path))
    app.state.auth.clock = lambda: clock[0]
    with TestClient(app, base_url=ORIGIN) as client:
        client.get("/login")
        assert post(client, "/login", username="explorer", password=PASSPHRASE).status_code == 303
        for kind in ("target", "local_low"):
            response = post(
                client,
                "/wishlist/220/rules?profile=1",
                kind=kind,
                revision=str(revision),
                enabled="on",
            )
            assert response.status_code == 303
        yield client


def usd(minor):
    return {"amount": minor / 100, "amountInt": minor, "currency": "USD"}


def current(ready, minor, *, include_cheaper_unknown=False, **changes):
    row = deal(
        shop={"id": SHOP, "name": "Steam"},
        url=PRODUCT,
        price=usd(minor),
        regular=usd(2000),
        timestamp=iso(ready[-1][0]),
    )
    row.update(changes)
    rows = [row]
    if include_cheaper_unknown:
        rows.append({**row, "url": "https://itad.link/synthetic-other", "price": usd(100)})
    return run_kind(
        ready,
        "prices",
        lambda _: httpx.Response(
            200,
            json=[
                {"id": GID, "deals": rows, "historyLow": {"all": usd(50), "y1": None, "m3": None}}
            ],
        ),
    )


def authored_qualification(monkeypatch, **exception):
    """Inject only the independently authored product proof at normalization.

    The real wire parser runs first. Fixtures are limited to one exact invented
    UUID, shop and product URL. No wire field, title or discovery result grants
    this evidence, and production parsing never calls this function.
    """

    def normalize(requested, raw, retrieved):
        return tuple(
            replace(
                result,
                offers=tuple(
                    replace(
                        offer,
                        **{
                            "edition": "base-game",
                            "activation": "direct-steam",
                            "eligible_retailer": True,
                            "evidence": "authored exact AppID 220 base-game direct sale",
                            **exception,
                        },
                    )
                    if (offer.uuid, offer.shop, offer.url) == (GID, SHOP, PRODUCT)
                    else offer
                    for offer in result.offers
                ),
            )
            for result in prices(requested, raw, retrieved)
        )

    monkeypatch.setattr(price_jobs, "prices", normalize)


def test_exact_direct_offer_drives_target_and_local_low(browser, ready, monkeypatch):
    def lookup(request):
        assert request.url.params["appid"] == "220"
        return httpx.Response(200, json={"found": True, "game": {"id": GID, "type": "game"}})

    assert run_kind(ready, "lookup", lookup) == "available"
    discovered(ready)
    authored_qualification(monkeypatch)
    assert current(ready, 1500) == "available"
    assert "0 events" in browser.get(ALERTS).text

    assert current(ready, 1000, include_cheaper_unknown=True) == "available"
    detail = browser.get(WISH)
    assert detail.status_code == 200
    assert "Direct Steam: USD 10.00" in detail.text
    assert "Your recorded direct Steam low: USD 10.00" in detail.text
    assert "Edition unverified" in detail.text  # the cheaper unrelated offer
    alerts = browser.get(ALERTS)
    assert alerts.status_code == 200
    assert "2 events" in alerts.text
    assert "Target reached" in alerts.text and "New local comparable low" in alerts.text
    assert alerts.text.count("USD 10.00") == 2
    assert alerts.text.count(PRODUCT) == 2
    with ready[0].transaction() as c:
        assert c.execute(
            "SELECT count(DISTINCT observation_id),count(*) FROM price_events "
            "WHERE appid=220 AND minor=1000 AND retailer='Steam'"
        ).fetchone()[:] == (1, 2)
        assert c.execute("SELECT count(*) FROM delivery_outbox").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("missing", "value", "message"),
    [
        ("edition", "unknown", "Edition unverified"),
        ("eligible_retailer", False, "Retailer eligibility unverified"),
        ("activation", "unknown", "Steam activation unverified"),
    ],
)
def test_each_unverified_offer_dimension_blocks_strict_alerts(
    browser, ready, monkeypatch, missing, value, message
):
    discovered(ready)
    authored_qualification(monkeypatch)
    assert current(ready, 1500) == "available"

    authored_qualification(monkeypatch, **{missing: value})
    assert current(ready, 500) == "available"
    detail = browser.get(WISH)
    assert detail.status_code == 200
    assert message in detail.text
    assert "This offer cannot trigger a strict price alert." in detail.text
    assert "No current qualifying comparable offer" in detail.text
    assert "Your recorded direct Steam low: USD 15.00" in detail.text
    assert "0 events" in browser.get(ALERTS).text
    with ready[0].transaction() as c:
        assert dict(c.execute("SELECT kind,state FROM price_rules")) == {
            "target": "suppressed",
            "local_low": "suppressed",
        }


def test_wire_only_claims_and_steam_filtered_history_remain_unverified(browser, ready, monkeypatch):
    discovered(ready)
    assert (
        current(
            ready,
            500,
            edition="base-game",
            activation="direct-steam",
            eligible_retailer=True,
            evidence="untrusted response claim",
        )
        == "available"
    )
    for kind in ("history_low", "store_low", "history"):
        assert run_kind(ready, kind) == "available"
    detail = browser.get(WISH)
    assert detail.status_code == 200
    assert "Edition unverified" in detail.text
    assert "Retailer eligibility unverified" in detail.text
    assert "Steam activation unverified" in detail.text
    assert "provider all" in detail.text and "provider retailer" in detail.text
    assert "No-offer gap" in detail.text
    assert "These records cannot trigger strict historical-low alerts." in detail.text
    assert "Your recorded direct Steam low" not in detail.text
    assert "0 events" in browser.get(ALERTS).text
    with ready[0].transaction() as c:
        assert (
            c.execute("SELECT baseline FROM price_rules WHERE kind='local_low'").fetchone()[0]
            is None
        )
        assert c.execute("SELECT count(*) FROM tracking_lows").fetchone()[0] == 0

    # The same provider lows remain informational when the profile has a real
    # comparison baseline from the independently authored current fixture.
    authored_qualification(monkeypatch)
    assert current(ready, 1500) == "available"
    assert run_kind(ready, "store_low") == "available"
    detail = browser.get(WISH)
    assert "provider retailer" in detail.text
    assert "Your recorded direct Steam low: USD 15.00" in detail.text
    assert "0 events" in browser.get(ALERTS).text
    with ready[0].transaction() as c:
        assert (
            c.execute("SELECT baseline FROM price_rules WHERE kind='local_low'").fetchone()[0]
            == 1500
        )
