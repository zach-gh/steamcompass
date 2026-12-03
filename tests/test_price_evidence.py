"""Independent retailer identity/history refreshes cannot promote strict eligibility."""

import json

import httpx2 as httpx
import pytest

from steamcompass.engine_models import iso
from steamcompass.price_evidence import persist_retailers, prune_history, steam_shop
from steamcompass.pricing import ITAD
from steamcompass.records import ValidationError
from tests.test_price_jobs import ready as ready
from tests.test_pricing import GID, NOW


def discovery():
    return [dict(id=777, title="Steam", deals=3, games=3, update=None)]


def low():
    return dict(
        shop=dict(id=777, name="Steam"),
        timestamp=iso(NOW - 10),
        price=dict(amount=5, amountInt=500, currency="USD"),
        regular=dict(amount=10, amountInt=1000, currency="USD"),
        cut=50,
    )


def handler(request):
    path = request.url.path
    if path == "/service/shops/v1":
        assert "ITAD-API-Key" not in request.headers
        data = discovery()
    elif path == "/service/shops/map/v1":
        assert "ITAD-API-Key" not in request.headers
        data = [dict(id=777, title="Steam")]
    elif path == "/games/historylow/v1":
        data = [dict(id=GID, low=low())]
    elif path == "/games/storelow/v2":
        assert request.url.params["shops"] == "777"
        data = [dict(id=GID, lows=[low()])]
    else:
        assert request.url.params["shops"] == "777"
        assert request.url.params["id"] == GID
        data = [dict(shop=low()["shop"], timestamp=iso(NOW - 5), deal=None)]
    return httpx.Response(200, json=data)


def run_kind(ready, kind, response=handler):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    jobs.adapter = ITAD(httpx.MockTransport(response), clock=lambda: clock[0])
    job = jobs.submit(((actor, 1, 220),), kind)
    outcome = jobs.run(job)
    clock[0] += 2
    return outcome


def discovered(ready):
    assert run_kind(ready, "shops") == "available"
    assert run_kind(ready, "shop_map") == "available"


def test_independent_refresh_jobs_preserve_low_scope_and_history_gaps(ready):
    discovered(ready)
    for kind in ("history_low", "store_low", "history"):
        assert run_kind(ready, kind) == "available"
    db = ready[0]
    with db.transaction() as c:
        assert steam_shop(c, ready[-1][0]) == 777
        assert (
            c.execute("SELECT classification FROM pricing_retailers").fetchone()[0]
            == "direct-steam"
        )
        rows = c.execute("SELECT * FROM pricing_history ORDER BY kind").fetchall()
        assert len(rows) == 3
        assert {r["scope"] for r in rows} == {
            "provider-all",
            "provider-retailer",
            "provider-history",
        }
        assert next(r for r in rows if r["kind"] == "history")["minor"] is None
        assert c.execute("SELECT count(*) FROM price_events").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM price_current").fetchone()[0] == 0


@pytest.mark.parametrize("kind", ["store_low", "history"])
def test_filtered_history_requires_fresh_unambiguous_direct_identity(ready, kind):
    with pytest.raises(ValidationError):
        run_kind(ready, kind)
    discovered(ready)
    db, _, _, _, _, _, jobs, actor, _, clock = ready
    job = jobs.submit(((actor, 1, 220),), kind)
    clock[0] += 7 * 86400 + 1
    assert jobs.run(job) == "cancelled"
    with db.transaction() as c:
        assert steam_shop(c, clock[0]) is None


def test_failed_or_missing_history_retains_last_success_and_current_records(ready):
    discovered(ready)
    assert run_kind(ready, "history_low") == "available"
    with ready[0].transaction() as c:
        success = c.execute("SELECT last_success FROM pricing_refresh_health").fetchone()[0]
    assert run_kind(ready, "history_low", lambda r: httpx.Response(200, json=[])) == "partial"
    with ready[0].transaction() as c:
        h = c.execute("SELECT * FROM pricing_refresh_health").fetchone()
        assert h["state"] == "missing" and h["last_success"] == success
        assert c.execute("SELECT count(*) FROM pricing_history_current").fetchone()[0] == 1
    assert run_kind(ready, "history_low", lambda r: httpx.Response(403)) == "denied"
    with ready[0].transaction() as c:
        assert c.execute("SELECT last_success FROM pricing_refresh_health").fetchone()[0] == success


def test_present_empty_replaces_current_history_without_erasing_retained_records(ready):
    discovered(ready)
    assert run_kind(ready, "history") == "available"
    assert run_kind(ready, "history", lambda r: httpx.Response(200, json=[])) == "available"
    with ready[0].transaction(write=True) as c:
        assert c.execute("SELECT count(*) FROM pricing_history_current").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM pricing_history").fetchone()[0] == 1
        assert c.execute("SELECT records FROM pricing_refresh_health").fetchone()[0] == 0
        assert prune_history(c, NOW + 31 * 86400) == 1


def test_retailer_disagreement_equal_time_and_failure_never_grant_offer_eligibility(ready):
    db = ready[0]
    with db.transaction(write=True) as c:
        persist_retailers(c, "shops", discovery(), NOW)
        persist_retailers(c, "shop_map", [dict(id=778, title="Steam")], NOW)
        assert steam_shop(c, NOW) is None
        with pytest.raises(ValidationError):
            persist_retailers(c, "shops", [], NOW)
        persist_retailers(c, "shop_map", [dict(id=777, title="Steam")], NOW + 1)
        assert steam_shop(c, NOW + 1) == 777
        duplicate = discovery() + [dict(id=778, title="Steam", deals=0, games=0, update=None)]
        persist_retailers(c, "shops", duplicate, NOW + 2)
        assert steam_shop(c, NOW + 2) is None
    assert run_kind(ready, "shops", lambda r: httpx.Response(403)) == "denied"
    with db.transaction() as c:
        assert steam_shop(c, NOW + 2) is None


def test_history_conflict_rolls_back_membership_and_records(ready):
    discovered(ready)
    assert run_kind(ready, "history_low") == "available"

    def conflict(request):
        raw = low()
        raw["price"] = dict(amount=4, amountInt=400, currency="USD")
        return httpx.Response(200, json=[dict(id=GID, low=raw)])

    assert run_kind(ready, "history_low", conflict) == "invalid"
    with ready[0].transaction() as c:
        assert c.execute("SELECT minor FROM pricing_history").fetchone()[0] == 500
        assert c.execute("SELECT count(*) FROM pricing_history_current").fetchone()[0] == 1


def test_source_cadences_are_independent_and_coalesced(ready):
    db, _, _, _, _, _, jobs, actor, _, clock = ready
    for kind in ("prices", "lookup", "shops", "shop_map", "history_low"):
        jobs.schedule(actor, 1, kind)
    assert jobs.tick() == 4  # existing fresh mapping does not need another lookup
    assert jobs.tick() == 0
    with db.transaction() as c:
        due = {r["kind"]: r["due"] - NOW for r in c.execute("SELECT * FROM price_schedules")}
        assert due == dict(
            prices=14400, lookup=604800, shops=604800, shop_map=604800, history_low=86400
        )
        assert c.execute("SELECT count(*) FROM price_jobs").fetchone()[0] == 4
        for r in c.execute("SELECT payload FROM price_jobs"):
            assert "synthetic owner" not in json.dumps(json.loads(r[0]))


def test_repeat_historical_observation_keeps_new_retrieval_and_survives_detail_prune(ready):
    discovered(ready)
    assert run_kind(ready, "history_low") == "available"
    ready[-1][0] += 31 * 86400
    assert run_kind(ready, "history_low") == "available"
    with ready[0].transaction(write=True) as c:
        assert c.execute("SELECT count(*) FROM pricing_history").fetchone()[0] == 1
        assert (
            c.execute("SELECT retrieved FROM pricing_history_current").fetchone()[0]
            > NOW + 30 * 86400
        )
        assert prune_history(c, ready[-1][0]) == 0


@pytest.mark.parametrize(
    "kind", ["lookup", "shops", "shop_map", "history_low", "store_low", "history"]
)
def test_overlapping_profiles_share_new_completed_refresh_without_cache_disclosure(ready, kind):
    from steamcompass.records import Consent
    from steamcompass.wishlist import Wishlist

    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    if kind in ("store_low", "history"):
        discovered(ready)
    Wishlist(store, auth).add(token, 2, 220, {})
    host.set_consent(
        2, Consent("itad.pricing", "granted", iso(clock[0]), "synthetic-v1", "authored owner")
    )
    calls = []

    def counted(request):
        calls.append(1)
        if kind == "lookup":
            return httpx.Response(200, json=dict(found=True, game=dict(id=GID, type="game")))
        return handler(request)

    jobs.adapter = ITAD(httpx.MockTransport(counted), clock=lambda: clock[0])
    first = jobs.submit(((actor, 1, 220),), kind)
    second = jobs.submit(((actor, 2, 220),), kind)
    assert jobs.run(first) == "available"
    clock[0] += 2
    assert jobs.run(second) == "available"
    assert calls == [1]
    first_status = [r for r in jobs.status(actor, 1) if r["kind"] == kind]
    second_status = [r for r in jobs.status(actor, 2) if r["kind"] == kind]
    assert first_status == second_status
    assert "attempts" not in first_status[0] and "cache" not in str(second_status)


def test_retention_preserves_current_repeat_prices_and_active_jobs(ready):
    from dataclasses import replace

    from steamcompass.alerts import prune
    from steamcompass.price_store import persist_prices
    from steamcompass.pricing import Prices, offer
    from tests.test_pricing import deal

    db = ready[0]
    observed = offer(GID, deal(), NOW)
    later = NOW + 31 * 86400
    with db.transaction(write=True) as c:
        persist_prices(c, 220, Prices(GID, (observed,), None, None, None), NOW)
        persist_prices(
            c, 220, Prices(GID, (replace(observed, retrieved=later),), None, None, None), later
        )
        for state in ("complete", "pending", "running"):
            c.execute(
                "INSERT INTO price_jobs(id,kind,signature,payload,credential_stamp,state,"
                "eligible,outcome,created) VALUES(?,'prices',?,'{}','synthetic',?,0,'synthetic',?)",
                (state, state, state, NOW),
            )
        prune(c, later)
        assert c.execute("SELECT count(*) FROM price_current").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM price_observations").fetchone()[0] == 1
        assert {r[0] for r in c.execute("SELECT state FROM price_jobs")} == {"pending", "running"}
