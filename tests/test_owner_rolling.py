"""OPS-01 and SEC-06. Owner-only rolling Steam capacity, no external requests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx2 as httpx
import pytest

from steamcompass import owner_https
from steamcompass.activation import ActivationRefused
from steamcompass.owner_steam import QUOTA, WINDOW
from steamcompass.repository import AccessDenied
from steamcompass.steam_workflow import OPERATIONS, _permit
from tests.test_owner_steam import KEY, connect, restart
from tests.test_owner_steam import owner as owner
from tests.test_owner_steam import ready as ready
from tests.test_owner_steam import transport as transport


@pytest.fixture
def manual(owner, transport, monkeypatch):
    policy = owner_https.OwnerPolicy("manual-only", owner[-1]() + 3 * WINDOW)
    monkeypatch.setattr(owner_https, "reviewed_policy", lambda: policy)
    connect(owner)
    connect(owner, "recent")
    return owner


def permit(flow, kind):
    with flow.store.database.transaction() as c:
        return _permit(flow._row(c, 1, OPERATIONS[kind]))


def reserve(flow, grant):
    with flow.store.database.transaction(write=True) as c:
        flow.coordinator.check(c, grant, "api-key", synthetic_transport=False, reserve=True)


def eligible(flow, grant):
    with flow.store.database.transaction() as c:
        return flow.coordinator.next_eligible(c, grant)


def test_rolling_across_fixed_reset_and_key_replacement(manual, transport):
    flow, token, csrf, clock = manual
    assert (QUOTA, WINDOW) == (60, 86400)
    start = clock()
    first = permit(flow, "owned")
    reserve(flow, first)
    # A cluster near the end of a fixed interval must remain charged across it.
    clock.advance(WINDOW - 120)
    for _ in range(59):
        reserve(flow, first)
        clock.advance(1)
    with pytest.raises(ActivationRefused, match="rolling"):
        reserve(flow, first)
    assert eligible(restart(flow), first) == start + WINDOW
    clock.advance(61)
    assert restart(flow).tick() == 1
    assert len(transport) == 1
    clock.advance(2)
    # Fixed counter is now just one. The rolling pool has no room until the
    # first clustered attempt ages out, across operations and worker restarts.
    recent = permit(flow, "recent")
    expected = start + 2 * WINDOW - 120
    assert eligible(restart(flow), recent) == expected
    with pytest.raises(ActivationRefused, match="rolling"):
        reserve(flow, recent)
    assert not restart(flow).tick()
    clock.advance(-120)
    assert eligible(restart(flow), recent) == expected
    clock.advance(120)
    # Reauthentication, a new key and a new scope grant buy no new credits.
    from tests.test_phase5_operations import SECRET

    token, csrf = flow.auth.login("explorer", SECRET, "invented")
    flow.coordinator.vault.replace(token, csrf, "steam", "api-key", KEY + "New")
    connect((flow, token, csrf, clock), "recent")
    current = permit(flow, "recent")
    assert eligible(flow, current) == expected
    clock.advance(expected - clock())
    assert restart(flow).tick() == 1
    assert len(transport) == 2
    assert eligible(flow, current) == expected + 1
    with flow.store.database.transaction() as c:
        assert (
            c.execute(
                "SELECT count(*) FROM provider_budget WHERE provider GLOB 'steam:owner:*'"
            ).fetchone()[0]
            == QUOTA
        )


def test_last_slot_contended_by_two_scopes(manual):
    flow, _, _, clock = manual
    first, second = permit(flow, "owned"), permit(flow, "recent")
    for _ in range(59):
        reserve(flow, first)
        clock.advance(1)
    ready_to_send = Barrier(2, timeout=5)

    def contend(grant):
        other = restart(flow)
        assert eligible(other, grant) == clock()
        ready_to_send.wait()
        try:
            reserve(other, grant)
            return "reserved"
        except ActivationRefused as exc:
            return exc.reason

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(contend, (first, second))) == [
            "reserved",
            "rolling Steam allowance exhausted",
        ]


def test_failed_send_still_debited_and_manual_requests_do_not_retry(manual, transport, monkeypatch):
    flow, token, _, clock = manual
    first = permit(flow, "owned")
    for _ in range(59):
        reserve(flow, first)
        clock.advance(1)

    async def offline(self, request):
        transport.append(request)
        raise httpx.ConnectError("synthetic outage")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
    with pytest.raises(AccessDenied):
        flow.request(token, 1, "owned", hours=12)
    assert flow.tick() == 1
    clock.advance(10)
    assert restart(flow).tick() == 0
    assert len(transport) == 1
    with flow.store.database.transaction() as c:
        assert (
            c.execute(
                "SELECT count(*) FROM sync_jobs WHERE attempts=1 AND state='failed'"
            ).fetchone()[0]
            == 1
        )
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()


def test_legacy_fixed_budget_never_regrants_prematurely(manual):
    flow, _, _, clock = manual
    grant = permit(flow, "owned")
    with flow.store.database.transaction(write=True) as c:
        c.execute(
            "INSERT INTO activation_budgets VALUES('steam',?,2,?)",
            (clock() - WINDOW + 10, clock() - 1),
        )
    assert eligible(flow, grant) == clock() + WINDOW - 1
    clock.advance(11)
    with pytest.raises(ActivationRefused):
        reserve(flow, grant)
    clock.advance(WINDOW - 12)
    reserve(restart(flow), grant)


def test_rollback_never_publishes_partial_accounting(manual):
    flow, _, _, clock = manual
    grant = permit(flow, "owned")
    with pytest.raises(RuntimeError), flow.store.database.transaction(write=True) as c:
        flow.coordinator.check(c, grant, "api-key", synthetic_transport=False, reserve=True)
        raise RuntimeError("interrupted before dispatch")
    assert eligible(flow, grant) == clock()
    with flow.store.database.transaction() as c:
        assert not c.execute("SELECT 1 FROM activation_budgets").fetchone()
        assert not c.execute("SELECT 1 FROM provider_budget").fetchone()


@pytest.mark.parametrize("damage", ["lost", "unknown"])
def test_slot_pool_integrity(manual, damage):
    flow, _, _, clock = manual
    grant = permit(flow, "owned")
    reserve(flow, grant)
    clock.advance(5)
    with flow.store.database.transaction(write=True) as c:
        if damage == "lost":
            c.execute("DELETE FROM provider_budget WHERE provider='steam:owner:0'")
        else:
            c.execute("INSERT INTO provider_budget VALUES('steam:owner:unknown',0)")
    with pytest.raises(ActivationRefused, match="accounting"):
        reserve(restart(flow), grant)
