"""REV-01, LIB-03, META-01, COMP-01 and WISH-01. Disposable mock contracts only."""

import httpx2 as httpx
import pytest

from steamcompass.activation import ActivationRefused, Activations
from steamcompass.enrichment import Enrichment, PublicObservation
from steamcompass.enrichment_jobs import EnrichmentJobs
from steamcompass.enrichment_provider import EnrichmentAdapter, review_summary
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Store
from steamcompass.stewardship import Stewardship
from steamcompass.wishlist import Snapshot, Wishlist, apply_snapshot
from tests.test_phase2b_providers import summary
from tests.test_phase5_operations import SECRET
from tests.test_phase5_operations import ready as ready

APP = 3000000
SCHEMA = {
    "game": {"availableGameStats": {"achievements": [{"name": "one", "displayName": "First"}]}}
}
ZERO = {"playerstats": {"success": True, "achievements": [{"apiname": "one", "achieved": 0}]}}
EMPTY = {"playerstats": {"success": True, "achievements": []}}


def authorized(ready, *kinds):
    db, auth, token, vault, pid, clock = ready
    store = Store(db)
    coordinator = Activations(store, auth, vault, clock)
    if "achievements" in kinds:
        local, csrf = auth.login("explorer", SECRET, "invented-local")
        vault.replace(local, csrf, "steam", "api-key", "synthetic-authored")
    for kind in kinds:
        scope = "steam." + kind
        Stewardship(store, auth).consent(token, pid, scope, True, True)
        with db.transaction(write=True) as c:
            c.execute(
                "INSERT INTO provider_contracts VALUES('steam',?,1,"
                "'authored:enrichment',?,1,1,1,2,3600)",
                (scope, clock() + 7 * 86400),
            )
    permits = {
        kind: coordinator.enable(
            token,
            "steam",
            "steam." + kind,
            pid,
            "" if kind == "reviews" else "api-key",
            "ACTIVATE SYNTHETIC",
        )
        for kind in kinds
    }
    return coordinator, permits


def worker(coordinator, permits, kind, handler):
    adapter = EnrichmentAdapter(httpx.MockTransport(handler), clock=coordinator.clock)
    jobs = EnrichmentJobs(coordinator.store, adapter, clock=coordinator.clock)
    jobs.bind_activation(coordinator, permits[kind])
    return jobs


def submit(jobs, kind, appid=APP):
    return jobs.submit(jobs.store.trusted_actor(1), 1, appid, kind)


def test_anonymous_review_and_achievement_stages_share_allowance_across_restart(ready):
    db, _, _, _, _, clock = ready
    coordinator, permits = authorized(ready, "reviews", "achievements")
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json=[summary(), SCHEMA, ZERO][len(calls) - 1])

    reviews = worker(coordinator, permits, "reviews", handle)
    ach = worker(coordinator, permits, "achievements", handle)
    review = submit(reviews, "reviews")
    progress = submit(ach, "achievements")
    assert submit(ach, "achievements") == progress
    with pytest.raises(AccessDenied):
        submit(ach, "reviews")
    with pytest.raises(AccessDenied):
        submit(reviews, "reviews", 42)
    with pytest.raises(ActivationRefused):
        EnrichmentJobs(coordinator.store).bind_activation(coordinator, permits["reviews"])
    # No unbound worker can dispatch work queued under a permit.
    EnrichmentJobs(coordinator.store, reviews.adapter, clock=clock).run(review)
    ach.run(review)
    assert not calls
    assert reviews.pump() == 1
    assert ach.pump() == 1 and len(calls) == 1
    assert "x-webapi-key" not in calls[0].headers and "steamid" not in str(calls[0].url)
    clock.advance(1)
    ach.pump()
    assert len(calls) == 2 and "steamid" not in calls[1].url.params
    clock.advance(1)
    resumed = worker(coordinator, permits, "achievements", handle)
    assert resumed.pump() == 1 and resumed.pump() == 0
    with db.transaction() as c:
        assert (
            c.execute("SELECT used FROM activation_budgets WHERE provider='steam'").fetchone()[0]
            == 2
        )
        row = c.execute("SELECT * FROM enrichment_jobs WHERE id=?", (progress,)).fetchone()
        assert row["attempts"] == 1 and row["stage"] == "achievements" and row["payload"]
        assert "synthetic-authored" not in row["payload"]
    clock.advance(3600)
    assert resumed.pump() == 1 and len(calls) == 3
    assert "steamid" in calls[2].url.params
    for call in calls[1:]:
        assert call.headers["x-webapi-key"] == "synthetic-authored"
        assert "synthetic-authored" not in str(call.url) and "synthetic-authored" not in repr(call)
    with db.transaction() as c:
        assert c.execute("SELECT state,total,unlocked FROM achievement_status").fetchone()[:] == (
            "supported",
            1,
            0,
        )
        assert not c.execute("SELECT 1 FROM enrichment_jobs WHERE payload IS NOT NULL").fetchone()
        assert (
            c.execute("SELECT used FROM activation_budgets WHERE provider='steam'").fetchone()[0]
            == 1
        )


def test_retry_after_survives_permission_loss_during_mock_dispatch(ready):
    db, _, _, _, _, clock = ready
    coordinator, permits = authorized(ready, "reviews", "achievements")

    def revoke(request):
        with db.transaction(write=True) as c:
            c.execute("UPDATE provider_contracts SET permission=0 WHERE operation='steam.reviews'")
        return httpx.Response(429, headers={"retry-after": "2592000"})

    jobs = worker(coordinator, permits, "reviews", revoke)
    submit(jobs, "reviews")
    jobs.pump()
    with db.transaction() as c:
        assert c.execute("SELECT state FROM enrichment_jobs").fetchone()[0] == "cancelled"
        assert coordinator.next_eligible(c, permits["achievements"]) == clock() + 2592000
        assert not c.execute("SELECT 1 FROM enrichment_health").fetchone()


def test_deactivated_schema_cannot_be_inherited_by_a_new_permit(ready):
    db, _, token, _, pid, clock = ready
    coordinator, permits = authorized(ready, "achievements")
    calls = []

    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=SCHEMA)

    old = worker(coordinator, permits, "achievements", handle)
    first = submit(old, "achievements")
    old.pump()
    permits["achievements"] = coordinator.enable(
        token, "steam", "steam.achievements", pid, "api-key", "ACTIVATE SYNTHETIC"
    )
    resumed = worker(coordinator, permits, "achievements", handle)
    clock.advance(1)
    assert resumed.pump() == 0
    second = submit(resumed, "achievements")
    assert first != second
    assert old.pump() == 0 and resumed.pump() == 1
    assert len(calls) == 2 and calls[0] == calls[1]
    with db.transaction() as c:
        assert c.execute(
            "SELECT state,payload FROM enrichment_jobs WHERE id=?", (first,)
        ).fetchone()[:] == ("cancelled", None)


@pytest.mark.parametrize(
    "schema,progress,expected",
    [
        ({"game": {}}, None, "unsupported_or_unavailable"),
        ({"game": {"appid": 42, "availableGameStats": {}}}, None, "invalid"),
        (SCHEMA, {"playerstats": {"success": False}}, "private_or_unavailable"),
        (SCHEMA, {"playerstats": {"gameID": 42, **ZERO["playerstats"]}}, "invalid"),
        (SCHEMA, {"playerstats": {"steamID": "other", **ZERO["playerstats"]}}, "invalid"),
        (SCHEMA, EMPTY, "invalid"),
        (
            SCHEMA,
            {
                "playerstats": {
                    "success": True,
                    "achievements": [{"apiname": "one", "achieved": 0, "unlocktime": 100}],
                }
            },
            "invalid",
        ),
        ({"game": {"availableGameStats": {}}}, EMPTY, "no_achievements"),
    ],
)
def test_achievement_denominator_and_failed_refresh_preserve_prior_state(
    ready, schema, progress, expected
):
    db, _, _, _, _, clock = ready
    coordinator, permits = authorized(ready, "achievements")
    results = iter([SCHEMA, ZERO, schema, progress])
    jobs = worker(
        coordinator, permits, "achievements", lambda req: httpx.Response(200, json=next(results))
    )
    submit(jobs, "achievements")
    jobs.pump()
    clock.advance(1)
    jobs.pump()
    success = clock()
    clock.advance(86400)
    submit(jobs, "achievements")
    jobs.pump()
    clock.advance(1)
    jobs.pump()
    with db.transaction() as c:
        row = c.execute("SELECT state,total,unlocked,observed FROM achievement_status").fetchone()
        health = c.execute("SELECT outcome,last_success FROM enrichment_health").fetchone()
        assert health["outcome"] == expected
        if expected == "no_achievements":
            assert row[:] == ("none", 0, 0, clock()) and health["last_success"] == clock()
        else:
            assert row[:] == ("supported", 1, 0, success) and health["last_success"] == success
            assert c.execute("SELECT state FROM achievement_attempts").fetchone()[0] == expected
        assert not c.execute("SELECT 1 FROM enrichment_jobs WHERE payload IS NOT NULL").fetchone()


def test_expired_progress_attempt_clears_schema_and_preserves_last_success(ready):
    db, _, _, _, _, clock = ready
    coordinator, permits = authorized(ready, "achievements")
    jobs = worker(
        coordinator, permits, "achievements", lambda req: httpx.Response(200, json=SCHEMA)
    )
    job = submit(jobs, "achievements")
    jobs.pump()
    success = clock() - 86400
    with db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO enrichment_health VALUES(1,?,'achievements','available',?,?)",
            (APP, success, success),
        )
        c.execute(
            "UPDATE enrichment_jobs SET state='running', lease=? WHERE id=?", (clock() + 30, job)
        )
    clock.advance(31)
    assert jobs.pump() == 1 and jobs.pump() == 0
    with db.transaction() as c:
        assert c.execute("SELECT state,payload FROM enrichment_jobs").fetchone()[:] == (
            "interrupted",
            None,
        )
        assert c.execute(
            "SELECT outcome,last_attempt,last_success FROM enrichment_health"
        ).fetchone()[:] == ("interrupted", clock(), success)


@pytest.mark.parametrize("fault", ["conflict", "stale", "projection", "source", "missing"])
def test_reviews_reject_incoherent_public_cache(ready, fault):
    db, _, _, _, _, clock = ready
    coordinator, permits = authorized(ready, "reviews")
    Enrichment(coordinator.store).public(review_summary(APP, summary(), clock() - 10))
    with db.transaction(write=True) as c:
        if fault == "projection":
            c.execute("UPDATE game_enrichment SET review_positive=77 WHERE appid=?", (APP,))
        else:
            statement = {
                "conflict": "UPDATE public_fields SET conflicted=1",
                "stale": "UPDATE public_fields SET observed=observed-1",
                "source": "UPDATE public_fields SET source='synthetic'",
                "missing": "DELETE FROM public_fields",
            }[fault]
            c.execute(statement + " WHERE field='review_negative' AND appid=?", (APP,))
    jobs = worker(
        coordinator, permits, "reviews", lambda req: httpx.Response(200, json=summary(52, 21))
    )
    submit(jobs, "reviews")
    jobs.pump()
    with db.transaction() as c:
        assert c.execute("SELECT outcome FROM enrichment_health").fetchone()[0] == "available"
        assert (
            c.execute("SELECT review_total FROM game_enrichment WHERE appid=?", (APP,)).fetchone()[
                0
            ]
            == 73
        )


@pytest.mark.parametrize(
    "payload,expected",
    [
        ({"response": {"appid": 42, **summary()["response"]}}, "invalid"),
        (
            {
                "response": {
                    "query_summary": {
                        "total_positive": None,
                        "total_negative": None,
                        "total_reviews": None,
                    }
                }
            },
            "invalid",
        ),
        ({"response": {"reviews": []}}, "unavailable"),
    ],
)
def test_invalid_review_identity_or_denominator_retains_previous_counts(ready, payload, expected):
    db, _, _, _, _, clock = ready
    coordinator, permits = authorized(ready, "reviews")
    Enrichment(coordinator.store).public(review_summary(APP, summary(), clock() - 86401))
    jobs = worker(coordinator, permits, "reviews", lambda req: httpx.Response(200, json=payload))
    submit(jobs, "reviews")
    jobs.pump()
    with db.transaction() as c:
        assert c.execute("SELECT outcome FROM enrichment_health").fetchone()[0] == expected
        assert (
            c.execute("SELECT review_total FROM game_enrichment WHERE appid=?", (APP,)).fetchone()[
                0
            ]
            == 100
        )


@pytest.mark.parametrize(
    "source,fields",
    [
        ("qualified-public", {"review_scope": "unrelated"}),
        ("qualified-public", {"deck": "verified"}),
        ("qualified-public", {"artwork": "https://invalid.example/art"}),
        ("steam.reviews", {"native_linux": True}),
        ("synthetic.valve-deck", {"native_linux": True, "deck": "verified"}),
    ],
)
def test_metadata_cannot_supply_other_providers_claims(source, fields):
    with pytest.raises(ValidationError):
        PublicObservation(APP, fields, 2000, source=source)


def test_deck_unknown_and_unsupported_separate_from_native_platform(ready):
    db, _, _, _, _, clock = ready
    enrich = Enrichment(Store(db))
    enrich.public(
        PublicObservation(
            APP,
            {"native_linux": False, "controller": "partial"},
            clock(),
            source="qualified-public",
        )
    )
    for value in ("unknown", "unsupported"):
        clock.advance(1)
        enrich.public(
            PublicObservation(APP, {"deck": value}, clock(), source="synthetic.valve-deck")
        )
        with db.transaction() as c:
            assert c.execute(
                "SELECT deck,native_linux,controller FROM game_enrichment WHERE appid=?", (APP,)
            ).fetchone()[:] == (value, 0, "partial")
            assert (
                c.execute(
                    "SELECT source FROM public_fields WHERE appid=? AND field='deck'", (APP,)
                ).fetchone()[0]
                == "synthetic.valve-deck"
            )


def test_sparse_wishlist_replay_preserves_source_attributes_and_manual_data(ready):
    db, auth, token, *_ = ready
    wishes = Wishlist(Store(db), auth)
    wishes.add(token, 1, APP, {"note": "Private plan", "target_minor": 900, "tracking": True})
    saved = wishes.detail(token, "1", APP)["w"]
    with db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((APP, 7, 40),), 100, "complete", authoritative=True))
        for _ in range(2):
            apply_snapshot(c, 1, Snapshot(((APP, None, None),), 110, "partial"))
        apply_snapshot(c, 1, Snapshot(((APP, 1, 5),), 105, "partial"))
        assert c.execute("SELECT priority,added,observed FROM wishlist_sources").fetchone()[:] == (
            7,
            40,
            110,
        )
        apply_snapshot(c, 1, Snapshot((), 120, "valid_empty", authoritative=True))
        apply_snapshot(c, 1, Snapshot(((APP, None, None),), 130, "partial"))
        assert c.execute("SELECT priority,added,observed FROM wishlist_sources").fetchone()[:] == (
            None,
            None,
            130,
        )
        assert (
            c.execute("SELECT count(*) FROM tracking_periods WHERE ended IS NULL").fetchone()[0]
            == 1
        )
    assert wishes.detail(token, "1", APP)["w"] == saved
