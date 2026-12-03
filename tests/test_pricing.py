"""PRICE-01 invented provider contracts, exact money, conservative eligibility and wire privacy."""

import json
from dataclasses import replace
from decimal import Decimal
from uuid import UUID

import httpx2 as httpx
import pytest

from steamcompass.credentials import Secret
from steamcompass.pricing import (
    ITAD,
    Money,
    batch,
    batches,
    mapping,
    offer,
    prices,
    retailers,
    safe_link,
)
from steamcompass.records import ValidationError

NOW = 2000000000.0
GID = str(UUID(int=1))


def money(minor=999):
    return {"amount": Decimal(minor) / 100, "amountInt": minor, "currency": "USD"}


def deal(**changes):
    return {
        "shop": {"id": 17, "name": "Invented retailer"},
        "price": money(),
        "regular": money(1999),
        "cut": 50,
        "voucher": None,
        "storeLow": None,
        "flag": None,
        "drm": [],
        "platforms": [],
        "timestamp": "2033-05-18T03:33:20+00:00",
        "expiry": None,
        "url": "https://itad.link/synthetic?affiliate=retained",
        **changes,
    }


def test_usd_exact_decimal_and_other_currency_rejection():
    assert Money.parse(money()).minor == 999
    assert Money.parse(money(0)).display() == "USD 0.00"
    for value in [
        dict(money(), amount=9.99),
        dict(money(), amount=Decimal("9.999")),
        dict(money(), amountInt=True),
        dict(money(), currency="JPY"),
        dict(money(), amount=Decimal("NaN")),
        dict(money(), amountInt=-1),
    ]:
        with pytest.raises(ValidationError):
            Money.parse(value)


@pytest.mark.parametrize("count", [1, 200])
def test_documented_batch_boundary(count):
    ids = tuple(str(UUID(int=i + 1)) for i in range(count))
    assert batch(ids) == ids


def test_201_splits_and_deduplicates():
    ids = tuple(str(UUID(int=i + 1)) for i in range(201))
    with pytest.raises(ValidationError):
        batch(ids)
    assert list(map(len, batches([*ids, *ids]))) == [200, 1]
    assert batches(()) == ()


def test_mapping_identity_and_dynamic_retailer_discovery():
    m = mapping(220, {"found": True, "game": {"id": GID, "type": "game"}}, NOW)
    assert m.uuid == GID and m.state == "found"
    assert mapping(220, {"found": False}, NOW).state == "not_found"
    assert (
        mapping(220, {"found": True, "game": {"id": GID, "type": "dlc"}}, NOW).state
        == "unsupported"
    )
    for raw in [
        {"found": 1},
        {"found": True, "game": {"id": "bad", "type": "game"}},
        {"found": False, "game": {"id": GID}},
    ]:
        with pytest.raises(ValidationError):
            mapping(220, raw, NOW)
    discovered = retailers([{"id": 777, "title": "Steam", "deals": 1, "games": 1, "update": None}])
    assert discovered[0].id == 777  # no hardcoded globally assumed ID61
    assert discovered[0].classification == "provider-listed"


def test_unknown_activation_edition_is_never_strict():
    o = offer(GID, deal(), NOW)
    assert o.drm == () and o.activation == "unknown"
    assert not o.qualifies(NOW)
    # Supplemental independently authored qualification evidence, never inferred from mapping/title.
    strict = replace(
        o,
        activation="steam-key",
        edition="base-game",
        eligible_retailer=True,
        evidence="synthetic comparable base-game retailer evidence",
    )
    assert strict.qualifies(NOW)
    for altered in [
        replace(strict, activation="unknown"),
        replace(strict, edition="deluxe"),
        replace(strict, eligible_retailer=False),
        replace(strict, evidence=None),
        replace(strict, observed=NOW - 14401),
        replace(strict, retrieved=NOW - 14401, observed=NOW - 14402),
        replace(strict, expiry=NOW),
        replace(strict, voucher="synthetic voucher"),
        replace(strict, country="GB"),
    ]:
        assert not altered.qualifies(NOW)
    assert replace(strict, voucher="synthetic voucher").qualifies(NOW, vouchers=True)


def test_missing_empty_null_and_historical_scope():
    assert prices((GID,), [], NOW) == ()  # missing identity, never price zero
    p = prices(
        (GID,),
        [{"id": GID, "deals": [], "historyLow": {"all": money(100), "y1": None, "m3": None}}],
        NOW,
    )[0]
    assert p.offers == () and p.year_low is None and p.all_low.minor == 100
    assert "unqualified" in p.historical_scope
    with pytest.raises(ValidationError):
        prices(
            (GID,),
            [
                {
                    "id": str(UUID(int=2)),
                    "deals": [],
                    "historyLow": {"all": None, "y1": None, "m3": None},
                }
            ],
            NOW,
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://itad.link/synthetic",
        "https://user:pass@itad.link/x",  # pragma: allowlist secret - invented rejected userinfo
        "https://127.0.0.1/x",
        "https://169.254.169.254/x",
        "https://localhost/x",
        "https://internal.local/x",
        "javascript:alert(1)",
        "https://itad.link:123/x",
        "https://itad.link/x\nHost: injected",
    ],
)
def test_unsafe_offer_links(url):
    with pytest.raises(ValidationError):
        safe_link(url)


def test_original_affiliate_link_preserved():
    url = "https://itad.link/synthetic?a=one%2Ftwo&affiliate=unchanged"
    assert safe_link(url) == url


def test_closed_gate_precedes_credential_read():
    def forbidden():
        raise AssertionError("must not read credentials")

    assert ITAD().fetch("prices", secret=forbidden, ids=(GID,)).state == "disabled"


def test_wire_shape_redaction_and_decimal_parse(caplog):
    marker = "synthetic-invented-itad-header"
    seen = []

    async def handle(request):
        assert request.method == "POST"
        assert request.url.host == "api.isthereanydeal.com"
        assert request.url.path == "/games/prices/v3"
        assert request.headers["ITAD-API-Key"] == marker
        assert marker not in str(request.url) and marker not in repr(request)
        assert set(request.url.params) == {"country", "deals", "vouchers", "capacity"}
        assert json.loads(request.content) == [GID]
        seen.append(1)
        return httpx.Response(
            200, headers={"content-type": "application/json"}, content=b'[{"amount":9.99}]'
        )

    result = ITAD(httpx.MockTransport(handle)).fetch(
        "prices", secret=lambda: Secret(marker), ids=(GID,)
    )
    assert result.state == "available" and result.data[0]["amount"] == Decimal("9.99")
    assert seen == [1] and marker not in caplog.text and marker not in repr(result)


@pytest.mark.parametrize(
    "status,state",
    [
        (401, "denied"),
        (403, "denied"),
        (429, "rate_limited"),
        (503, "transient"),
        (500, "transient"),
        (302, "invalid"),
        (404, "unsupported"),
    ],
)
def test_failure_classification_and_uncapped_retry_after(status, state):
    async def handle(request):
        return httpx.Response(status, headers={"retry-after": "999999"})

    result = ITAD(httpx.MockTransport(handle)).fetch(
        "lookup", appid=220, secret=lambda: Secret("synthetic-itad-value")
    )
    assert result.state == state
    if status in (429, 503):
        assert result.retry == 999999


@pytest.mark.parametrize("body", [b'{"x":1,"x":2}', b"NaN", b"[1e999]", b"{broken"])
def test_malformed_provider_body(body):
    async def handle(request):
        return httpx.Response(200, headers={"content-type": "application/json"}, content=body)

    assert (
        ITAD(httpx.MockTransport(handle))
        .fetch("lookup", appid=220, secret=lambda: Secret("synthetic-itad-value"))
        .state
        == "invalid"
    )


def test_provider_low_and_history_gap_remain_unqualified():
    from steamcompass.pricing import historical

    low = dict(
        shop={"id": 777, "name": "Invented direct shop"},
        price=money(199),
        regular=money(1999),
        cut=90,
        timestamp="2033-05-18T03:33:20+00:00",
    )
    general = historical("history_low", (GID,), [dict(id=GID, low=low)])[0]
    assert general.scope == "provider-all" and general.activation == "unqualified"
    store = historical("store_low", (GID,), [dict(id=GID, lows=[low])])[0]
    assert store.scope == "provider-retailer" and store.edition == "unqualified"
    gap = historical(
        "history", (GID,), [dict(timestamp=low["timestamp"], shop=low["shop"], deal=None)]
    )[0]
    assert gap.price is None and gap.scope == "provider-history"
    assert historical("history_low", (GID,), [dict(id=GID, low=None)])[0].price is None
    with pytest.raises(ValidationError):
        historical("store_low", (GID,), [dict(id=GID, lows=[low, low])])
