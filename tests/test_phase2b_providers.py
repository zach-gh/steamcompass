"""Synthetic documented contracts, no raw review content, durable refresh fences."""

import json

import httpx2 as httpx
import pytest

from steamcompass.enrichment_jobs import EnrichmentJobs
from steamcompass.enrichment_provider import EnrichmentAdapter, review_summary
from steamcompass.records import Consent, ValidationError
from steamcompass.repository import AccessDenied
from tests import test_phase2b_library as library_cases


@pytest.fixture
def ready(tmp_path):
    return library_cases.ready.__wrapped__(tmp_path)


def summary(positive=80, negative=20):
    return {
        "response": {
            "query_summary": {
                "total_positive": positive,
                "total_negative": negative,
                "total_reviews": positive + negative,
            },
            "num_reviews": 1,
            "reviews": [{"author": "discard me", "review": "never persist"}],
        }
    }


def test_review_contract_and_no_raw_records():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=summary())

    adapter = EnrichmentAdapter(httpx.MockTransport(handler), clock=lambda: 1000.0)
    reply = adapter.fetch("reviews", 3000000)
    assert reply.state == "available" and reply.data["review_total"] == 100
    assert "discard me" not in repr(reply.data) and "reviews" not in reply.data
    request = requests[0]
    assert request.url.path == "/IUserReviewsService/GetAppReviews/v1/"
    assert "key" not in request.url.params
    params = json.loads(request.url.params["input_json"])
    assert params == dict(
        appid=3000000,
        languages=["all"],
        filter=0,
        display_language="english",
        review_type=0,
        purchase_type=0,
        num_per_page=1,
        filter_offtopic_activity=True,
    )
    assert EnrichmentAdapter().fetch("reviews", 3000000).state == "disabled"
    assert review_summary(1, summary(0, 0), 1000).fields["review_total"] == 0
    for payload in (
        {"response": {}},
        {
            "response": {
                "query_summary": {"total_positive": 4, "total_negative": 2, "total_reviews": 5}
            }
        },
    ):
        with pytest.raises(ValidationError):
            review_summary(1, payload, 1000)


@pytest.mark.parametrize(
    "status,state",
    [
        (401, "denied"),
        (403, "denied"),
        (404, "unsupported"),
        (429, "rate_limited"),
        (503, "transient"),
        (302, "unavailable"),
    ],
)
def test_http_failures(status, state):
    adapter = EnrichmentAdapter(
        httpx.MockTransport(lambda r: httpx.Response(status, headers={"retry-after": "999999"}))
    )
    reply = adapter.fetch("reviews", 3000000)
    assert reply.state == state
    assert reply.retry == (999999 if status in (429, 503) else 0)


def test_timeout_malformed_body_and_content_type():
    def timeout(request):
        raise httpx.ReadTimeout("never echo provider details")

    assert EnrichmentAdapter(httpx.MockTransport(timeout)).fetch("reviews", 1).state == "timeout"
    for response in (
        httpx.Response(200, json={}),
        httpx.Response(200, content=b"bad"),
        httpx.Response(
            200,
            content=__import__("gzip").compress(json.dumps(summary()).encode()),
            headers={"content-encoding": "gzip", "content-type": "application/json"},
        ),
        httpx.Response(
            200, content=b"x" * (1024**2 + 1), headers={"content-type": "application/json"}
        ),
    ):
        assert EnrichmentAdapter(httpx.MockTransport(lambda r, response=response: response)).fetch(
            "reviews", 1
        ).state in ("invalid", "unavailable")


def grant(store, scope):
    store.host_operator().set_consent(
        1, Consent(scope, "granted", "2026-11-30T12:00:00+00:00", "synthetic", "confirmed")
    )


def test_single_flight_durable_cooldown_and_restart(ready):
    db, store, *_ = ready
    actor = store.trusted_actor(1)
    grant(store, "steam.reviews")
    now = [2000.0]
    calls = []

    def handler(request):
        calls.append(request)
        return (
            httpx.Response(429, headers={"retry-after": "120"})
            if len(calls) == 1
            else httpx.Response(200, json=summary())
        )

    adapter = EnrichmentAdapter(httpx.MockTransport(handler), clock=lambda: now[0])
    worker = EnrichmentJobs(store, adapter, clock=lambda: now[0])
    job = worker.submit(actor, 1, 3000000, "reviews")
    assert worker.submit(actor, 1, 3000000, "reviews") == job
    worker.run(job)
    restarted = EnrichmentJobs(store, adapter, clock=lambda: now[0])
    restarted.run(job)
    assert len(calls) == 1
    now[0] += 121
    restarted.run(job)
    assert len(calls) == 2
    with db.transaction() as c:
        assert (
            c.execute("SELECT state FROM enrichment_jobs WHERE id=?", (job,)).fetchone()[0]
            == "successful"
        )
        assert (
            c.execute("SELECT review_total FROM game_enrichment WHERE appid=3000000").fetchone()[0]
            == 100
        )
    next_job = restarted.submit(actor, 1, 3000000, "reviews")
    restarted.run(next_job)
    assert len(calls) == 2


def test_revocation_during_request_prevents_commit(ready):
    db, store, *_ = ready
    actor = store.trusted_actor(1)
    grant(store, "steam.reviews")

    def handler(request):
        store.host_operator().set_consent(
            1,
            Consent(
                "steam.reviews", "revoked", "2026-11-30T12:00:00+00:00", "synthetic", "withdrawn"
            ),
        )
        grant(store, "steam.reviews")
        return httpx.Response(200, json=summary(3, 2))

    worker = EnrichmentJobs(store, EnrichmentAdapter(httpx.MockTransport(handler)))
    job = worker.submit(actor, 1, 3000000, "reviews")
    worker.run(job)
    with db.transaction() as c:
        assert (
            c.execute("SELECT review_total FROM game_enrichment WHERE appid=3000000").fetchone()[0]
            == 0
        )
        assert (
            c.execute("SELECT state FROM enrichment_jobs WHERE id=?", (job,)).fetchone()[0]
            == "cancelled"
        )
    with pytest.raises(AccessDenied):
        EnrichmentJobs(store).submit(actor, 1, 3000000, "reviews")


def test_achievement_two_stage_bounded_refresh(ready):
    db, store, *_ = ready
    actor = store.trusted_actor(1)
    grant(store, "steam.achievements")
    now = [2000.0]
    calls = []

    def handler(request):
        calls.append(request)
        if "GetSchemaForGame" in request.url.path:
            assert request.url.path.endswith("/v2/")
            return httpx.Response(
                200,
                json={
                    "game": {
                        "availableGameStats": {
                            "achievements": [{"name": "one", "displayName": "First"}]
                        }
                    }
                },
            )
        assert request.url.path.endswith("/GetPlayerAchievements/v1/")
        return httpx.Response(
            200,
            json={
                "playerstats": {
                    "success": True,
                    "gameID": 3000000,
                    "achievements": [{"apiname": "one", "achieved": 1, "unlocktime": 0}],
                }
            },
        )

    worker = EnrichmentJobs(
        store,
        EnrichmentAdapter(httpx.MockTransport(handler), clock=lambda: now[0]),
        clock=lambda: now[0],
        synthetic_key="invented-fixture-only",
    )
    job = worker.submit(actor, 1, 3000000, "achievements")
    worker.run(job)
    assert len(calls) == 1
    worker.run(job)
    assert len(calls) == 1
    now[0] += 2
    worker.run(job)
    assert len(calls) == 2
    with db.transaction() as c:
        assert c.execute("SELECT total,unlocked FROM achievement_status").fetchone()[:] == (1, 1)


def test_documented_achievement_shape_without_gameid():
    from steamcompass.enrichment_provider import achievement_progress

    data = {
        "playerstats": {
            "success": True,
            "gameName": "Synthetic title",
            "achievements": [{"apiname": "one", "achieved": 0}],
        }
    }
    assert achievement_progress(3000000, data, {"one": "First"}) == {"one": (False, None)}


def test_shared_public_cache_deduplicates_after_each_profiles_consent(ready):
    from steamcompass.records import LibraryObservation

    db, store, *_ = ready
    actor = store.trusted_actor(1)
    grant(store, "steam.reviews")
    store.host_operator().set_consent(
        2,
        Consent("steam.reviews", "granted", "2026-11-30T12:00:00+00:00", "synthetic", "confirmed"),
    )
    store.personal(actor).put_library(
        2, [LibraryObservation(3000000, "synthetic", "2026-11-30T12:00:00+00:00", "synthetic")]
    )
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=summary())

    worker = EnrichmentJobs(
        store,
        EnrichmentAdapter(httpx.MockTransport(handler), clock=lambda: 2000.0),
        clock=lambda: 2000.0,
    )
    worker.run(worker.submit(actor, 1, 3000000, "reviews"))
    worker.run(worker.submit(actor, 2, 3000000, "reviews"))
    assert len(calls) == 1
    with db.transaction() as c:
        assert (
            c.execute("SELECT outcome FROM enrichment_health WHERE profile_id=2").fetchone()[0]
            == "cached"
        )
        assert (
            c.execute(
                "SELECT observed FROM public_fields WHERE appid=3000000 AND field='review_total'"
            ).fetchone()[0]
            == 2000
        )


@pytest.mark.parametrize("change", ["consent", "assignment", "identity"])
def test_exact_authority_revision_regrant_race(ready, change):
    db, store, *_ = ready
    from steamcompass.records import Role

    user = store.host_operator().create_user("worker", Role.STANDARD)
    store.host_operator().assign(user.id, 1)
    actor = store.trusted_actor(user.id)
    grant(store, "steam.reviews")

    def handler(request):
        with db.transaction(write=True) as c:
            if change == "consent":
                c.execute(
                    "UPDATE profile_consent SET status='revoked' "
                    "WHERE profile_id=1 AND scope='steam.reviews'"
                )
                c.execute(
                    "UPDATE profile_consent SET status='granted' "
                    "WHERE profile_id=1 AND scope='steam.reviews'"
                )
            elif change == "assignment":
                c.execute("DELETE FROM profile_assignments WHERE user_id=?", (user.id,))
                c.execute("INSERT INTO profile_assignments VALUES(?,1)", (user.id,))
            else:
                c.execute("UPDATE app_users SET enabled=0 WHERE id=?", (user.id,))
                c.execute("UPDATE app_users SET enabled=1 WHERE id=?", (user.id,))
        return httpx.Response(200, json=summary())

    worker = EnrichmentJobs(
        store,
        EnrichmentAdapter(httpx.MockTransport(handler), clock=lambda: 2000.0),
        clock=lambda: 2000.0,
    )
    job = worker.submit(actor, 1, 3000000, "reviews")
    worker.run(job)
    with db.transaction() as c:
        assert (
            c.execute("SELECT state FROM enrichment_jobs WHERE id=?", (job,)).fetchone()[0]
            == "cancelled"
        )
        assert (
            c.execute("SELECT review_total FROM game_enrichment WHERE appid=3000000").fetchone()[0]
            == 0
        )


def test_competing_worker_and_expired_lease_cannot_commit(ready):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    db, store, *_ = ready
    actor = store.trusted_actor(1)
    grant(store, "steam.reviews")
    entered, release = Event(), Event()
    now = [2000.0]
    calls = []

    def handler(request):
        calls.append(request)
        entered.set()
        assert release.wait(5)
        return httpx.Response(200, json=summary())

    adapter = EnrichmentAdapter(httpx.MockTransport(handler), clock=lambda: now[0])
    worker = EnrichmentJobs(store, adapter, clock=lambda: now[0])
    second = EnrichmentJobs(store, adapter, clock=lambda: now[0])
    job = worker.submit(actor, 1, 3000000, "reviews")
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(worker.run, job)
        assert entered.wait(5)
        try:
            second.run(job)
            assert len(calls) == 1
            now[0] += 31
            assert second.recover() == 1
        finally:
            release.set()
        running.result()
    with db.transaction() as c:
        assert (
            c.execute("SELECT state FROM enrichment_jobs WHERE id=?", (job,)).fetchone()[0]
            == "interrupted"
        )
        assert (
            c.execute("SELECT review_total FROM game_enrichment WHERE appid=3000000").fetchone()[0]
            == 0
        )
