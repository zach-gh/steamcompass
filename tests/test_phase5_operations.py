"""Time-controlled synthetic authority, budgets, maintenance/restart and worker isolation."""

import pytest

from steamcompass.activation import ActivationRefused, Activations
from steamcompass.auth import Auth
from steamcompass.credentials import Vault
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.maintenance import MaintenanceError
from steamcompass.operations import Operations, worker_lock
from steamcompass.repository import Store
from tests.engine_support import Clock

SECRET = "synthetic operations compass voyage"  # pragma: allowlist secret - invented fixture


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "operations.sqlite3")
    seed(db, SECRET)
    clock = Clock()
    auth = Auth(db, clock=clock)
    token, csrf = auth.login("explorer", SECRET, "invented")
    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    vault = Vault(db, auth, keys)
    vault.initialize(token, csrf)
    vault.replace(token, csrf, "itad", "api-key", "synthetic-invented-value")
    with db.transaction(write=True) as c:
        pid = c.execute("SELECT min(id) FROM steam_profiles").fetchone()[0]
        c.execute(
            "INSERT INTO profile_consent VALUES(?,'itad.pricing','granted',"
            "'2026-12-04T00:00:00+00:00','privacy-v2','owner-confirmed')",
            (pid,),
        )
        c.execute(
            "INSERT INTO provider_contracts VALUES('itad','itad.pricing',1,"
            "'authored:test-only',?,1,1,1,2,3600)",
            (clock() + 86400,),
        )
    return db, auth, token, vault, pid, clock


def test_credential_does_not_activate_and_actual_always_refused(ready):
    db, auth, token, vault, pid, clock = ready
    activations = Activations(Store(db), auth, vault, clock)
    with pytest.raises(ActivationRefused):
        activations.enable(token, "itad", "itad.pricing", pid, "api-key", "yes")
    permit = activations.enable(token, "itad", "itad.pricing", pid, "api-key", "ACTIVATE SYNTHETIC")
    with db.transaction() as c, pytest.raises(ActivationRefused, match="actual transport closed"):
        activations.check(c, permit, "api-key", synthetic_transport=False)
    with db.transaction(write=True) as c:
        activations.check(c, permit, "api-key", synthetic_transport=True, reserve=True)
    with db.transaction(write=True) as c, pytest.raises(ActivationRefused, match="cooldown"):
        activations.check(c, permit, "api-key", synthetic_transport=True, reserve=True)
    clock.advance(1)
    with db.transaction(write=True) as c:
        activations.check(c, permit, "api-key", synthetic_transport=True, reserve=True)
    clock.advance(1)
    with db.transaction(write=True) as c, pytest.raises(ActivationRefused, match="quota exhausted"):
        activations.check(c, permit, "api-key", synthetic_transport=True, reserve=True)


@pytest.mark.parametrize(
    "change",
    [
        "revoke-regrant",
        "credential",
        "contract",
        "rights",
        "epoch",
        "disable",
        "old-notice",
        "key-loss",
    ],
)
def test_active_commit_revalidates_every_permission_generation(ready, change):
    db, auth, token, vault, pid, clock = ready
    activations = Activations(Store(db), auth, vault, clock)
    permit = activations.enable(token, "itad", "itad.pricing", pid, "api-key", "ACTIVATE SYNTHETIC")
    with db.transaction(write=True) as c:
        if change == "revoke-regrant":
            c.execute("UPDATE profile_consent SET status='revoked' WHERE scope='itad.pricing'")
            c.execute("UPDATE profile_consent SET status='granted' WHERE scope='itad.pricing'")
        elif change == "credential":
            c.execute("UPDATE provider_credentials SET revision=revision+1")
        elif change == "contract":
            c.execute("UPDATE provider_contracts SET revision=revision+1")
        elif change == "rights":
            c.execute("UPDATE provider_contracts SET retention=0")
        elif change == "epoch":
            c.execute("UPDATE operation_state SET epoch=epoch+1")
        elif change == "key-loss":
            (vault.path / "keyring.json").unlink()
        elif change == "old-notice":
            c.execute(
                "UPDATE profile_consent SET notice_version='privacy-v1' WHERE scope='itad.pricing'"
            )
        else:
            c.execute("UPDATE provider_activations SET enabled=0")
    with db.transaction() as c, pytest.raises(ActivationRefused):
        activations.check(c, permit, "api-key", synthetic_transport=True)


def test_worker_single_flight_persistent_due_and_outage_coalescing(ready):
    db, _, _, _, _, clock = ready
    op = Operations(db, clock=clock)
    with worker_lock(db.path):
        with pytest.raises(MaintenanceError):
            with worker_lock(db.path):
                pytest.fail("second worker acquired exclusive process lock")
        assert op.tick() == 2
        assert Operations(db, clock=clock).tick() == 0
        with db.transaction() as c:
            assert (
                c.execute(
                    "SELECT outcome FROM maintenance_schedules WHERE kind='backup'"
                ).fetchone()[0]
                == "unconfigured"
            )
        clock.advance(10 * 86400)
        assert op.tick() == 2
        assert op.tick() == 0
        clock.advance(-86400)
        assert op.tick() == 0


def test_expired_maintenance_waits_bounded_cooldown_and_maintenance_blocks(ready):
    db, _, _, _, _, clock = ready
    op = Operations(db, clock=clock)
    with db.transaction(write=True) as c:
        c.execute("UPDATE maintenance_schedules SET lease=?,due=?", (clock() - 1, clock() + 86400))
    assert op.tick() == 0
    clock.advance(60)
    assert op.tick() == 2
    with db.transaction(write=True) as c:
        c.execute("UPDATE operation_state SET maintenance=1")
        c.execute("UPDATE maintenance_schedules SET due=0")
    assert op.tick() == 0


@pytest.mark.parametrize("revoke_during_response", [False, True])
def test_injected_worker_dispatch_and_commit_both_require_activation(ready, revoke_during_response):
    import httpx2 as httpx

    from steamcompass.engine_models import Scope, iso
    from steamcompass.jobs import Gate
    from steamcompass.orchestration import ActivatedLibraryJobs, guarded_mock, library_pump
    from steamcompass.steam import SteamAdapter
    from tests.engine_support import Credentials, body

    db, auth, token, vault, pid, clock = ready
    scope = Scope()
    local_token, local_csrf = auth.login("explorer", SECRET, "invented-worker-setup")
    vault.replace(local_token, local_csrf, "steam", "api-key", "synthetic-steam-worker")
    with db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO profile_consent VALUES(?,?,'granted',?,'privacy-v2','owner-confirmed')",
            (pid, scope.consent, iso(clock())),
        )
        c.execute(
            "INSERT INTO provider_contracts VALUES('steam',?,1,'authored:library',?,1,1,1,2,3600)",
            (scope.consent, clock() + 86400),
        )
    store = Store(db)
    coordinator = Activations(store, auth, vault, clock)
    permit = coordinator.enable(token, "steam", scope.consent, pid, "api-key", "ACTIVATE SYNTHETIC")

    def response(request):
        if revoke_during_response:
            with db.transaction(write=True) as c:
                c.execute("UPDATE provider_contracts SET permission=0 WHERE provider='steam'")
        return httpx.Response(200, content=body(), headers={"content-type": "application/json"})

    adapter = SteamAdapter(guarded_mock(coordinator, permit, "api-key", response), clock=clock)
    jobs = ActivatedLibraryJobs(store, adapter, Gate(True, True, Credentials()), clock=clock)
    jobs.bind_activation(coordinator, permit)
    job = jobs.submit(store.trusted_actor(1), pid)
    worker = Operations(db, clock=clock, synthetic_pumps=(library_pump(jobs),))
    assert worker.tick() >= 1
    with db.transaction() as c:
        assert (
            bool(
                c.execute("SELECT 1 FROM library WHERE profile_id=? AND appid=1", (pid,)).fetchone()
            )
            is not revoke_during_response
        )
        assert c.execute("SELECT state FROM sync_jobs WHERE id=?", (job,)).fetchone()[0] == (
            "cancelled" if revoke_during_response else "successful"
        )
