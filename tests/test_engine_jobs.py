import select
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import httpx2 as httpx
import pytest

from steamcompass.engine_models import Outcome, Scope, iso
from steamcompass.jobs import LEASE_SECONDS, Gate, GuardDenied, Jobs
from steamcompass.records import Consent
from steamcompass.repository import AccessDenied
from steamcompass.snapshots import Snapshots
from tests.engine_support import Credentials, body, build


def set_consent(host, profile, scope, clock, status="granted"):
    host.set_consent(
        profile.id, Consent(scope.consent, status, iso(clock()), "synthetic-v1", "synthetic owner")
    )


def test_atomic_success_health_and_idempotent_attempts(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    job = jobs.submit(actor, profile.id)
    assert jobs.submit(actor, profile.id) == job
    jobs.run(job)
    assert jobs.inspect(actor, profile.id)[0]["state"] == "successful"
    assert store.personal(actor).count(profile.id) == 1
    assert jobs.health(actor, profile.id)["state"] == "healthy"
    clock.advance(2)
    next_job = jobs.submit(actor, profile.id)
    jobs.run(next_job)
    assert next_job != job
    assert store.personal(actor).count(profile.id) == 1
    with db.transaction() as c:
        assert (
            c.execute("SELECT count(*) FROM sync_jobs WHERE state='successful'").fetchone()[0] == 2
        )
    assert jobs.health(actor, profile.id)["last_success"] == clock()
    clock.advance(86401)
    assert jobs.health(actor, profile.id)["state"] == "stale"


@pytest.mark.parametrize(
    "mutation", ["assignment", "disabled", "consent", "missing_consent", "foreign_profile"]
)
def test_unauthorized_submission_and_discard_during_request(tmp_path, mutation):
    state = {}

    def handle(request):
        host, user, profile, clock = state["context"]
        if mutation == "assignment":
            host.revoke_assignment(user.id, profile.id)
        elif mutation == "disabled":
            host.set_enabled(user.id, False)
        elif mutation == "missing_consent":
            with state["db"].transaction(write=True) as c:
                c.execute("DELETE FROM profile_consent")
        else:
            set_consent(host, profile, Scope(), clock, "revoked")
        return httpx.Response(200, content=body(), headers={"content-type": "application/json"})

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, handle)
    state.update(context=(host, user, profile, clock), db=db)
    with pytest.raises(AccessDenied):
        jobs.submit(actor, 99999)
    job = jobs.submit(actor, profile.id)
    jobs.run(job)
    assert host.game(1) is None
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM library").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 0
        assert c.execute("SELECT state FROM sync_jobs").fetchone()[0] == "cancelled"


@pytest.mark.parametrize(
    "gate,expected",
    [
        (Gate(), Outcome.DISABLED),
        (Gate(True, False, Credentials()), Outcome.DISABLED),
        (Gate(False, True, Credentials()), Outcome.UNCONFIGURED),
        (Gate(True, True, None), Outcome.UNCONFIGURED),
    ],
)
def test_prerequisite_gates(tmp_path, gate, expected):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    jobs.gate = gate
    with pytest.raises(GuardDenied) as error:
        jobs.submit(actor, profile.id)
    assert error.value.outcome == expected
    assert Jobs(store).health(actor, profile.id)["state"] == "disabled"
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM sync_jobs").fetchone()[0] == 0


def test_cross_profile_disabled_unknown_and_scope_checks(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    other = host.create_user("synthetic-other")
    foreign = store.trusted_actor(other.id)
    for action in (
        lambda: jobs.submit(foreign, profile.id),
        lambda: jobs.inspect(foreign, profile.id),
        lambda: jobs.health(foreign, profile.id),
    ):
        with pytest.raises(AccessDenied):
            action()
    with pytest.raises(GuardDenied):
        jobs.submit(actor, profile.id, Scope(include_free=True))
    host.set_enabled(user.id, False)
    with pytest.raises(AccessDenied):
        jobs.submit(actor, profile.id)
    with pytest.raises(AccessDenied):
        store.trusted_actor(99999)


def test_singleflight_claim_and_persistent_provider_throttle(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: jobs.submit(actor, profile.id), range(2)))
    assert ids[0] == ids[1]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fences = list(pool.map(lambda _: jobs.claim(ids[0]), range(2)))
    assert sum(value is not None for value in fences) == 1
    assert jobs.recover() == 0
    clock.advance(LEASE_SECONDS + 1)
    assert jobs.recover() == 1
    job = jobs.submit(actor, profile.id)
    jobs.run(job)
    recent = Scope("recent")
    set_consent(host, profile, recent, clock)
    second = jobs.submit(actor, profile.id, recent)
    jobs.run(second)
    states = {row["id"]: row for row in jobs.inspect(actor, profile.id)}
    assert states[second]["state"] == "pending" and states[second]["attempts"] == 0
    assert states[second]["eligible"] > clock()


def test_expired_claim_cannot_commit_or_finish_replacement(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    job = jobs.submit(actor, profile.id)
    fence = jobs.claim(job)
    assert fence is not None and jobs.recover() == 0
    clock.advance(61)
    assert jobs.recover() == 1
    replacement = jobs.submit(actor, profile.id)
    new_fence = jobs.claim(replacement)
    with pytest.raises(GuardDenied), db.transaction(write=True) as c:
        jobs._finish(c, job, fence, Outcome.COMPLETE)
    with db.transaction() as c:
        assert (
            c.execute("SELECT state FROM sync_jobs WHERE id=?", (replacement,)).fetchone()[0]
            == "running"
        )
        assert (
            c.execute("SELECT state FROM sync_jobs WHERE id=?", (job,)).fetchone()[0]
            == "interrupted"
        )
    assert new_fence is not None


def test_retries_retry_after_restart_and_revocation(tmp_path):
    count = []

    def handle(request):
        count.append(1)
        return httpx.Response(429, headers={"retry-after": "3600"})

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, handle)
    job = jobs.submit(actor, profile.id)
    jobs.run(job)
    row = jobs.inspect(actor, profile.id)[0]
    assert row["state"] == "pending" and row["attempts"] == 1 and row["eligible"] == clock() + 3600
    restarted = Jobs(store, jobs.adapter, jobs.gate, clock=clock)
    restarted.run(job)
    assert len(count) == 1
    clock.advance(3600)
    set_consent(host, profile, Scope(), clock, "revoked")
    restarted.run(job)
    assert len(count) == 1
    assert restarted.inspect(actor, profile.id)[0]["state"] == "cancelled"


@pytest.mark.parametrize("status,expected_calls", [(503, 3), (401, 1), (403, 1), (400, 1)])
def test_retry_attempt_bounds_and_health_failure(tmp_path, status, expected_calls):
    calls = []
    db, store, host, user, profile, actor, clock, jobs = build(
        tmp_path, lambda req: calls.append(1) or httpx.Response(status)
    )
    job = jobs.submit(actor, profile.id)
    for _ in range(5):
        jobs.run(job)
        clock.advance(61)
    assert len(calls) == expected_calls
    assert jobs.inspect(actor, profile.id)[0]["state"] == "failed"
    assert jobs.health(actor, profile.id)["last_success"] is None
    assert jobs.health(actor, profile.id)["state"] == "failed"


def test_schedule_manual_collisions_and_restart(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    jobs.schedule(actor, profile.id, Scope(), 3600)
    assert jobs.tick() == 0
    clock.advance(3600)
    job = jobs.submit(actor, profile.id)
    assert Jobs(store, jobs.adapter, jobs.gate, clock=clock).tick() == 1
    assert len(jobs.inspect(actor, profile.id)) == 1
    jobs.run(job)
    assert jobs.tick() == 0
    with db.transaction() as c:
        assert c.execute("SELECT due FROM sync_schedules").fetchone()[0] == clock() + 3600


def test_failure_before_job_completion_rolls_back_data(tmp_path, monkeypatch):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    original = Snapshots.apply

    def fail(self, *args, **kwargs):
        def checkpoint(stage):
            if stage == "complete":
                raise RuntimeError("synthetic completion fault")

        return original(self, *args, **kwargs, _checkpoint=checkpoint)

    monkeypatch.setattr(Snapshots, "apply", fail)
    job = jobs.submit(actor, profile.id)
    with pytest.raises(RuntimeError):
        jobs.run(job)
    with db.transaction() as c:
        assert c.execute("SELECT state FROM sync_jobs").fetchone()[0] != "successful"
        assert c.execute("SELECT count(*) FROM games").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 0


def test_actual_worker_process_kill_and_expired_recovery(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    job = jobs.submit(actor, profile.id)
    script = """
import signal,sys
from pathlib import Path
import httpx2 as httpx
from steamcompass.database import Database
from steamcompass.repository import Store
from steamcompass.jobs import Jobs,Gate
from steamcompass.steam import SteamAdapter
class Credentials:
 def key(self):return "synthetic-only"
worker=Jobs(Store(Database(Path(sys.argv[1]))),
 SteamAdapter(httpx.MockTransport(lambda r:httpx.Response(500))),
 Gate(True,True,Credentials()),clock=lambda:1800000000.)
assert worker.claim(sys.argv[2]) is not None
print("claimed",flush=True)
signal.pause()
"""
    child = subprocess.Popen(
        [sys.executable, "-c", script, str(db.path), job], stdout=subprocess.PIPE, text=True
    )
    try:
        assert select.select([child.stdout], [], [], 10)[0]
        assert child.stdout.readline().strip() == "claimed"
        assert jobs.recover() == 0
        child.kill()
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        child.stdout.close()
    clock.advance(61)
    assert jobs.recover() == 1
    assert jobs.inspect(actor, profile.id)[0]["state"] == "interrupted"


def test_total_attempt_time_budget_and_late_claim_discard(tmp_path):
    state = {}

    def handle(request):
        state["clock"].advance(10)
        return httpx.Response(503)

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, handle)
    state["clock"] = clock
    job = jobs.submit(actor, profile.id)
    for _ in range(5):
        jobs.run(job)
        clock.advance(61)
    row = jobs.inspect(actor, profile.id)[0]
    assert row["state"] == "failed" and row["attempts"] == 3
    with db.transaction() as c:
        assert c.execute("SELECT execution_seconds FROM sync_jobs").fetchone()[0] == 30
    assert host.game(1) is None


def test_configured_cadences_and_consent_commit_recheck(tmp_path):
    from steamcompass.config import Settings
    from steamcompass.steam import normalize

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    jobs.settings = Settings(owned_hours=24, recent_hours=6)
    jobs.schedule(actor, profile.id, Scope())
    with db.transaction() as c:
        assert c.execute("SELECT cadence FROM sync_schedules").fetchone()[0] == 86400
    result = normalize(body(), Scope(), clock())
    set_consent(host, profile, Scope(), clock, "revoked")
    with pytest.raises(AccessDenied):
        Snapshots(store).apply(actor, profile.id, result)
    assert jobs.health(actor, profile.id)["state"] == "failed"
    assert host.game(1) is None
