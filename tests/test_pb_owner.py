"""PB-2, LIB-01 and OPS-01. Terminate only a disposable, networkless test worker."""

import multiprocessing
from unittest.mock import patch

import httpx2 as httpx

from steamcompass import owner_https, owner_steam
from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.jobs import LEASE_SECONDS
from steamcompass.operations import worker_lock
from tests.test_owner_steam import KEY, connect, restart
from tests.test_owner_steam import owner as owner
from tests.test_owner_steam import ready as ready
from tests.test_owner_steam import transport as transport


def _block_after_reservation(settings, clock, policy, arrived):
    async def resolve():
        return "192.0.2.1"

    class Offline:
        def __init__(self, **options):
            assert not options["trust_env"] and not options["retries"]

        async def handle_async_request(self, request):
            assert request.url.host == "192.0.2.1"
            assert request.headers["x-webapi-key"] == KEY
            arrived.send("reserved")
            arrived.recv()  # Parent interrupts this worker with an uncommitted response.
            raise AssertionError("unexpected continuation")

        async def aclose(self):
            pass

    with (
        patch.object(owner_https, "_address", resolve),
        patch.object(httpx, "AsyncHTTPTransport", Offline),
        patch.object(owner_https, "reviewed_policy", lambda: policy),
        patch.object(owner_steam, "Auth", lambda db: Auth(db, clock=clock)),
        worker_lock(settings.database_path),
    ):
        flow = owner_steam.owner_worker(Database(settings.database_path), settings)
        assert flow is not None
        flow.tick()


def test_owner_process_death_charged_once_manual_recovery(owner, transport, monkeypatch):
    flow, token, _, clock = owner
    policy = owner_https.OwnerPolicy("manual", clock() + 86400)
    monkeypatch.setattr(owner_https, "reviewed_policy", lambda: policy)
    connect(owner)
    settings = flow.coordinator.settings
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=_block_after_reservation, args=(settings, clock, policy, child))
    with parent, child:
        worker.start()
        child.close()
        try:
            assert parent.poll(20) and parent.recv() == "reserved"
        finally:
            if worker.is_alive():
                worker.kill()
            worker.join(5)
        assert worker.exitcode is not None and worker.exitcode < 0
        worker.close()

    db = flow.store.database
    with worker_lock(settings.database_path):
        with db.transaction() as c:
            assert tuple(c.execute("SELECT state, attempts FROM sync_jobs").fetchone()) == (
                "running",
                1,
            )
            assert (
                c.execute("SELECT used FROM activation_budgets WHERE provider='steam'").fetchone()[
                    0
                ]
                == 1
            )
        assert restart(flow).tick() == 0
        clock.advance(LEASE_SECONDS + 1)
        recovered = restart(flow)
        assert recovered.tick() == 0
        status = recovered.status(token, 1)["services"][0]
        assert status["active"] and status["result"] == "Interrupted. Request a new refresh."
        assert not transport
        recovered.request(token, 1, "owned")
        assert restart(flow).tick() == 1
        clock.advance(5)
        assert restart(flow).tick() == 0
        assert len(transport) == 1
        with db.transaction() as c:
            assert sorted(tuple(r) for r in c.execute("SELECT state, attempts FROM sync_jobs")) == [
                ("interrupted", 1),
                ("successful", 1),
            ]
            assert (
                c.execute(
                    "SELECT count(*) FROM provider_budget WHERE provider GLOB 'steam:owner:*' "
                    "AND next_attempt>0"
                ).fetchone()[0]
                == 2
            )
            assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
