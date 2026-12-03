"""OPS-01 deterministic pricing leases, consent/credential fences, cooldown and restart."""

import httpx2 as httpx
import pytest

from steamcompass.credentials import Vault
from steamcompass.engine_models import iso
from steamcompass.price_jobs import PriceJobs
from steamcompass.pricing import ITAD
from steamcompass.records import Consent
from steamcompass.repository import AccessDenied
from tests.test_price_alerts import ready as alert_ready
from tests.test_pricing import GID, NOW


@pytest.fixture
def ready(tmp_path):
    db, auth, token, store, wishes, alerts = alert_ready.__wrapped__(tmp_path)
    _, csrf = auth.login("explorer", "synthetic pricing voyage fixture", "synthetic")
    # Keep a token/CSRF from the same session for credential administration.
    token, csrf = auth.login("explorer", "synthetic pricing voyage fixture", "synthetic")
    folder = tmp_path / "keys"
    folder.mkdir(mode=0o700)
    vault = Vault(db, auth, folder)
    vault.initialize(token, csrf)
    vault.replace(token, csrf, "itad", "api-key", "synthetic-job-itad")
    host = store.host_operator()
    host.set_consent(
        1, Consent("itad.pricing", "granted", iso(NOW), "synthetic-v1", "synthetic owner")
    )
    actor = store.trusted_actor(1)
    clock = [NOW]
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json=[{"id": GID, "deals": [], "historyLow": {"all": None, "y1": None, "m3": None}}],
        )
    )
    jobs = PriceJobs(store, vault, ITAD(transport, clock=lambda: clock[0]), clock=lambda: clock[0])
    return db, auth, token, csrf, store, vault, jobs, actor, host, clock


def test_singleflight_complete_and_restart(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    participants = ((actor, 1, 220),)
    job = jobs.submit(participants)
    assert jobs.submit(participants) == job
    assert jobs.run(job) == "available"
    assert jobs.run(job) == "inactive"
    assert jobs.status(actor, 1)[0]["state"] == "complete"
    assert not any("payload" in r or "signature" in r for r in jobs.status(actor, 1))
    restarted = PriceJobs(store, vault, jobs.adapter, clock=lambda: clock[0])
    assert restarted.recover() == 0
    with db.transaction() as c:
        assert c.execute("SELECT state FROM price_health").fetchone()[0] == "complete"


@pytest.mark.parametrize("revoke", ["consent", "credential", "tracking", "identity"])
def test_inflight_revision_change_discards_results(ready, revoke):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready

    def handler(request):
        if revoke == "consent":
            host.set_consent(
                1, Consent("itad.pricing", "revoked", iso(NOW), "synthetic-v1", "synthetic owner")
            )
            host.set_consent(
                1, Consent("itad.pricing", "granted", iso(NOW), "synthetic-v1", "synthetic owner")
            )
        elif revoke == "credential":
            vault.replace(token, csrf, "itad", "api-key", "synthetic-replaced-itad")
        elif revoke == "tracking":
            with db.transaction(write=True) as c:
                c.execute("UPDATE wishlist SET tracking=0,revision=revision+1")
        else:
            host.set_enabled(1, False)
            host.set_enabled(1, True)
        return httpx.Response(
            200,
            json=[{"id": GID, "deals": [], "historyLow": {"all": None, "y1": None, "m3": None}}],
        )

    jobs.adapter = ITAD(httpx.MockTransport(handler), clock=lambda: clock[0])
    job = jobs.submit(((actor, 1, 220),))
    assert jobs.run(job) == "cancelled"
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM price_health").fetchone()[0] == 0


def test_queued_file_replacement_invalidates_even_without_db_write(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    source = vault.path / "itad.secret"
    source.write_text("synthetic-job-file-source")
    source.chmod(0o600)
    vault.files["itad", "api-key"] = source
    job = jobs.submit(((actor, 1, 220),))
    replacement = vault.path / "replacement"
    replacement.write_text("synthetic-new-file-source")
    replacement.chmod(0o600)
    replacement.replace(source)
    assert jobs.run(job) == "cancelled"


def test_global_retry_after_and_new_job_restart(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "999999"})

    jobs.adapter = ITAD(httpx.MockTransport(handler), clock=lambda: clock[0])
    job = jobs.submit(((actor, 1, 220),))
    assert jobs.run(job) == "rate_limited"
    clock[0] += 100
    restarted = PriceJobs(store, vault, jobs.adapter, clock=lambda: clock[0])
    assert restarted.run(job) == "deferred"
    assert calls == [1]
    with db.transaction() as c:
        assert (
            c.execute("SELECT next_attempt FROM provider_budget WHERE provider='itad'").fetchone()[
                0
            ]
            == NOW + 999999
        )


def test_expired_worker_cannot_commit_and_recover_fences(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready

    def handler(request):
        clock[0] += 31
        return httpx.Response(200, json=[])

    jobs.adapter = ITAD(httpx.MockTransport(handler), clock=lambda: clock[0])
    job = jobs.submit(((actor, 1, 220),))
    assert jobs.run(job) == "expired"
    assert jobs.recover() == 1
    assert jobs.run(job) == "inactive"


def test_no_consent_or_closed_transport_cannot_submit(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    jobs.adapter = ITAD()
    with pytest.raises(AccessDenied):
        jobs.submit(((actor, 1, 220),))


def test_lookup_job_explicit_appid_not_title(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    seen = []

    def handler(request):
        assert request.method == "GET"
        assert dict(request.url.params) == {"appid": "220"}
        seen.append(1)
        return httpx.Response(200, json={"found": True, "game": {"id": GID, "type": "game"}})

    jobs.adapter = ITAD(httpx.MockTransport(handler), clock=lambda: clock[0])
    assert jobs.run(jobs.submit(((actor, 1, 220),), "lookup")) == "available"
    assert seen == [1]


def test_partial_missing_does_not_zero_previous_observation(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    from tests.test_price_alerts import observe

    observe(db, 999)
    jobs.adapter = ITAD(
        httpx.MockTransport(lambda r: httpx.Response(200, json=[])), clock=lambda: clock[0]
    )
    assert jobs.run(jobs.submit(((actor, 1, 220),))) == "partial"
    with db.transaction() as c:
        row = c.execute("SELECT * FROM price_health").fetchone()
        assert row["state"] == "missing" and row["last_success"] == NOW
        assert c.execute("SELECT minor FROM price_observations").fetchone()[0] == 999


def test_explicit_schedule_coalesces_and_does_not_renew_revoked_scope(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    jobs.schedule(actor, 1, "prices")
    assert jobs.tick() == 1
    assert jobs.tick() == 0
    with db.transaction() as c:
        assert c.execute("SELECT due FROM price_schedules").fetchone()[0] == NOW + 14400
    host.set_consent(
        1, Consent("itad.pricing", "revoked", iso(clock[0]), "synthetic-v1", "synthetic owner")
    )
    host.set_consent(
        1, Consent("itad.pricing", "granted", iso(clock[0]), "synthetic-v1", "synthetic owner")
    )
    clock[0] += 14401
    assert jobs.tick() == 0


def test_authorized_overlapping_profiles_reuse_completed_batch(ready):
    from steamcompass.wishlist import Wishlist

    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    Wishlist(store, auth).add(token, 2, 220, {})
    host.set_consent(
        2, Consent("itad.pricing", "granted", iso(clock[0]), "synthetic-v1", "synthetic owner")
    )
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(
            200,
            json=[{"id": GID, "deals": [], "historyLow": {"all": None, "y1": None, "m3": None}}],
        )

    jobs.adapter = ITAD(httpx.MockTransport(handler), clock=lambda: clock[0])
    first = jobs.submit(((actor, 1, 220),))
    second = jobs.submit(((actor, 2, 220),))
    assert jobs.run(first) == "available"
    clock[0] += 2
    assert jobs.run(second) == "available"
    assert calls == [1]


def test_progress_is_scoped_to_requesting_principal_and_authorized_profile(ready):
    db, auth, token, csrf, store, vault, jobs, actor, host, clock = ready
    jobs.submit(((actor, 1, 220),))
    reader = host.create_user("synthetic-reader")
    host.assign(reader.id, 1)
    assert jobs.status(store.trusted_actor(reader.id), 1) == []
    status = jobs.status(actor, 1)[0]
    assert status["requested_games"] == 1
    assert "attempts" not in status
    assert not {"payload", "signature", "credential_stamp", "id"} & set(status)
