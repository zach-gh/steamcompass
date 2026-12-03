"""SC-3-01/02: exact profile periods, independent rule epochs and proof-based latch closure."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import UUID

import pytest

from steamcompass.alerts import evaluate, prune
from steamcompass.price_store import detail, persist_prices, write_mapping
from steamcompass.pricing import Mapping, Money, Prices, offer
from steamcompass.wishlist import Snapshot, apply_snapshot
from tests.test_price_alerts import ready as ready
from tests.test_pricing import GID, NOW, deal


def scoped(minor, stamp, *, shop=17, expiry=None, activation="direct-steam", strict=True, uuid=GID):
    return replace(
        offer(uuid, deal(), NOW),
        price=Money(minor),
        observed=stamp,
        retrieved=stamp,
        shop=shop,
        expiry=expiry,
        activation=activation if strict else "unknown",
        edition="base-game" if strict else "unknown",
        eligible_retailer=strict,
        evidence="synthetic exact-series evidence" if strict else None,
    )


def frame(
    ready,
    offers,
    now,
    *,
    coverage="observed-series",
    population="US:USD:observed-qualified-series-v1",
    as_of=None,
    state="complete",
    profiles=(1,),
):
    db, auth, token, store, wishes, alerts = ready
    auth.clock = lambda: now
    normalized = tuple(replace(o, retrieved=now) for o in offers)
    with db.transaction(write=True) as c:
        persist_prices(
            c,
            220,
            Prices(
                GID,
                normalized,
                None,
                None,
                None,
                coverage=coverage,
                population=population,
                as_of=as_of,
            ),
            now,
        )
        if state != "complete":
            c.execute("UPDATE price_health SET state=?", (state,))
        for pid in profiles:
            evaluate(c, pid, 220, now)


def rule(ready, *, pid=1, kind="target", expected=0):
    db, auth, token, store, wishes, alerts = ready
    alerts.configure(
        token, pid, 220, kind, True, wishes.detail(token, str(pid), 220)["w"]["revision"], expected
    )


def latch(ready):
    with ready[0].transaction() as c:
        return dict(
            c.execute(
                "SELECT * FROM price_rules WHERE profile_id=1 AND appid=220 AND kind='target'"
            ).fetchone()
        )


def edit(ready, **values):
    db, auth, token, store, wishes, alerts = ready
    wishes.edit(token, 1, 220, wishes.detail(token, "1", 220)["w"]["revision"], values)


def test_different_profile_starts_exclude_preexisting_and_paused_shared_history(ready):
    db, auth, token, store, wishes, alerts = ready
    frame(ready, [scoped(500, NOW)], NOW)
    auth.clock = lambda: NOW + 10
    wishes.add(token, 2, 220, {"tracking": True, "alerts": True, "note": "preserved"})
    frame(ready, [scoped(500, NOW)], NOW + 11, profiles=(1, 2))
    later = detail(store, auth, token, 2, 220)
    assert later["tracking_start"] == NOW + 10 and later["observations"] == []
    assert later["lifetime_low"] is None and later["tracking_best"] is None
    frame(ready, [scoped(900, NOW + 12)], NOW + 12, profiles=(1, 2))
    assert detail(store, auth, token, 1, 220)["lifetime_low"]["minor"] == 500
    assert detail(store, auth, token, 2, 220)["lifetime_low"]["minor"] == 900
    auth.clock = lambda: NOW + 13
    edit(ready, tracking=False)
    frame(ready, [scoped(100, NOW + 14)], NOW + 14, profiles=(2,))
    auth.clock = lambda: NOW + 15
    edit(ready, tracking=True)
    frame(ready, [scoped(100, NOW + 14)], NOW + 16)
    one = detail(store, auth, token, 1, 220)
    assert one["lifetime_low"]["minor"] == 500
    assert all(r["offer"].observed != NOW + 14 for r in one["observations"])
    assert one["periods"][0]["ended"] == NOW + 13 and one["periods"][1]["started"] == NOW + 15


def test_removal_readdition_rule_reset_retention_and_mapping_do_not_rewrite_start(ready):
    db, auth, token, store, wishes, alerts = ready
    rule(ready, kind="local_low")
    frame(ready, [scoped(999, NOW)], NOW)
    auth.clock = lambda: NOW + 1
    wishes.remove(token, 1, 220, wishes.detail(token, "1", 220)["w"]["revision"])
    auth.clock = lambda: NOW + 2
    wishes.add(token, 1, 220, {"tracking": True, "alerts": True})
    rule(ready, kind="local_low", expected=1)
    frame(ready, [scoped(1200, NOW + 3, activation="steam-key")], NOW + 3)
    p = detail(store, auth, token, 1, 220)
    assert p["lifetime_low"]["minor"] == 999 and p["direct_lifetime_low"]["minor"] == 999
    assert p["tracking_start"] == NOW
    assert alerts.page(token, 1)["count"] == 0  # rule reset establishes its own new baseline
    with db.transaction(write=True) as c:
        prune(c, NOW + 100 * 86400)
    assert detail(store, auth, token, 1, 220)["lifetime_low"]["minor"] == 999
    new = str(UUID(int=99))
    with db.transaction(write=True) as c:
        write_mapping(c, Mapping(220, "found", new, NOW + 4, "game"))
    p = detail(store, auth, token, 1, 220)
    assert p["lifetime_low"] is None and p["tracking_start"] == NOW
    with db.transaction(write=True) as c:
        assert c.execute("SELECT count(*) FROM tracking_lows").fetchone()[0] == 2
        c.execute(
            "UPDATE price_mappings SET uuid=?,state='found',revision=revision+1 WHERE appid=220",
            (new,),
        )
        persist_prices(
            c, 220, Prices(new, (scoped(200, NOW + 5, uuid=new),), None, None, None), NOW + 5
        )
        evaluate(c, 1, 220, NOW + 5)
    assert detail(store, auth, token, 1, 220)["lifetime_low"]["minor"] == 200
    assert alerts.page(token, 1)["count"] == 0


def test_source_membership_intervals_only_change_on_effective_membership(ready):
    db, auth, token, store, wishes, alerts = ready
    with db.transaction(write=True) as c:
        apply_snapshot(c, 2, Snapshot(((220, None, None),), NOW, "complete", authoritative=True))
        apply_snapshot(
            c, 2, Snapshot(((220, None, None),), NOW + 1, "complete", authoritative=True)
        )
        assert (
            c.execute("SELECT count(*) FROM tracking_periods WHERE profile_id=2").fetchone()[0] == 1
        )
        apply_snapshot(c, 2, Snapshot((), NOW + 2, "valid_empty", authoritative=True))
        apply_snapshot(c, 2, Snapshot(((220, None, None),), NOW + 3, "partial"))
        rows = c.execute(
            "SELECT started,ended FROM tracking_periods WHERE profile_id=2 ORDER BY id"
        ).fetchall()
        assert [tuple(r) for r in rows] == [(NOW, NOW + 2), (NOW + 3, None)]
        apply_snapshot(c, 1, Snapshot(((220, None, None),), NOW, "complete", authoritative=True))
        apply_snapshot(c, 1, Snapshot((), NOW + 4, "valid_empty", authoritative=True))
        assert (
            c.execute("SELECT count(*) FROM tracking_periods WHERE profile_id=1").fetchone()[0] == 1
        )


def test_stale_lower_with_fresh_higher_and_unchanged_reappearance_never_rearms(ready):
    edit(ready, target_minor=1500)
    rule(ready)
    low = scoped(999, NOW, shop=17)
    frame(ready, [low, scoped(1999, NOW, shop=18)], NOW)
    frame(ready, [low, scoped(1999, NOW + 15000, shop=18)], NOW + 15000)
    assert latch(ready)["armed"] == 0 and ready[-1].page(ready[2], 1)["count"] == 1
    # Unchanged observation retrieved again never creates a new episode.
    frame(ready, [low, scoped(1999, NOW + 15001, shop=18)], NOW + 15001)
    assert latch(ready)["armed"] == 0 and ready[-1].page(ready[2], 1)["count"] == 1
    frame(
        ready, [scoped(1999, NOW + 15002, shop=17), scoped(1999, NOW + 15002, shop=18)], NOW + 15002
    )
    assert latch(ready)["armed"] == 1
    frame(ready, [scoped(999, NOW + 15003, shop=17)], NOW + 15003)
    assert ready[-1].page(ready[2], 1)["count"] == 2


@pytest.mark.parametrize("state", ["partial", "failed", "missing"])
def test_uncertain_results_cannot_reset_latch(ready, state):
    rule(ready)
    frame(ready, [scoped(999, NOW)], NOW)
    frame(ready, [scoped(1999, NOW + 1)], NOW + 1, state=state)
    frame(ready, [scoped(999, NOW + 2)], NOW + 2)
    assert latch(ready)["armed"] == 0 and ready[-1].page(ready[2], 1)["count"] == 1


def test_valid_empty_needs_same_qualified_population_and_new_observation_cutoff(ready):
    rule(ready)
    scope = "synthetic-direct-base-population-v1"
    frame(
        ready, [scoped(999, NOW)], NOW, coverage="complete-population", population=scope, as_of=NOW
    )
    frame(
        ready, [], NOW + 1, population=scope
    )  # partial/observed-series emptiness is not absence proof
    assert latch(ready)["armed"] == 0
    frame(ready, [], NOW + 2, coverage="complete-population", population=scope, as_of=NOW)
    assert latch(ready)["armed"] == 0
    frame(ready, [], NOW + 3, coverage="complete-population", population=scope, as_of=NOW + 3)
    assert latch(ready)["armed"] == 1
    frame(
        ready,
        [scoped(999, NOW)],
        NOW + 4,
        coverage="complete-population",
        population=scope,
        as_of=NOW + 4,
    )
    assert ready[-1].page(ready[2], 1)["count"] == 1
    frame(
        ready,
        [scoped(999, NOW + 5)],
        NOW + 5,
        coverage="complete-population",
        population=scope,
        as_of=NOW + 5,
    )
    assert ready[-1].page(ready[2], 1)["count"] == 2


def test_all_lower_series_require_independent_end_proof_and_scope_changes_suppress(ready):
    rule(ready)
    frame(ready, [scoped(900, NOW, shop=17), scoped(999, NOW, shop=18)], NOW)
    frame(ready, [scoped(1999, NOW + 1, shop=17), scoped(999, NOW, shop=18)], NOW + 1)
    assert latch(ready)["armed"] == 0
    frame(
        ready,
        [scoped(1999, NOW + 2, shop=17), scoped(1999, NOW + 2, shop=18, strict=False)],
        NOW + 2,
    )
    assert latch(ready)["armed"] == 0
    frame(
        ready,
        [scoped(1999, NOW + 3, shop=17), scoped(1999, NOW + 3, shop=18)],
        NOW + 3,
        population="synthetic-changed-scope",
    )
    assert latch(ready)["armed"] == 0
    frame(ready, [scoped(1999, NOW + 4, shop=17), scoped(1999, NOW + 4, shop=18)], NOW + 4)
    assert latch(ready)["armed"] == 1


def test_explicit_expiry_restart_concurrent_evaluation_and_rule_reset(ready):
    rule(ready)
    frame(ready, [scoped(999, NOW, expiry=NOW + 1)], NOW)
    frame(ready, [], NOW + 2)
    assert latch(ready)["armed"] == 1
    frame(ready, [scoped(999, NOW + 3)], NOW + 3)
    db = ready[0]

    def again(_):
        with db.transaction(write=True) as c:
            evaluate(c, 1, 220, NOW + 3)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(again, range(8)))
    assert ready[-1].page(ready[2], 1)["count"] == 2
    rule(ready, expected=1)
    frame(ready, [scoped(999, NOW + 4)], NOW + 4)
    assert (
        ready[-1].page(ready[2], 1)["count"] == 3
    )  # explicit reset is a new revision, not an automatic replay


def test_rule_reset_does_not_reset_profile_lifetime_and_direct_scope_is_separate(ready):
    db, auth, token, store, wishes, alerts = ready
    rule(ready, kind="local_low")
    frame(ready, [scoped(999, NOW), scoped(500, NOW, shop=18, activation="steam-key")], NOW)
    p = detail(store, auth, token, 1, 220)
    assert p["lifetime_low"]["minor"] == 500 and p["direct_lifetime_low"]["minor"] == 999
    rule(ready, kind="local_low", expected=1)
    frame(ready, [scoped(1200, NOW + 1)], NOW + 1)
    assert detail(store, auth, token, 1, 220)["lifetime_low"]["minor"] == 500
    assert alerts.page(token, 1)["count"] == 0


def test_unknown_offer_and_older_other_retailer_observation_cannot_reverse_condition(ready):
    rule(ready)
    frame(ready, [scoped(999, NOW)], NOW)
    frame(ready, [scoped(1999, NOW - 1, shop=18)], NOW + 1)
    assert latch(ready)["armed"] == 0
    frame(ready, [scoped(1999, NOW + 2), scoped(500, NOW + 2, shop=18, strict=False)], NOW + 2)
    assert latch(ready)["armed"] == 0
    frame(ready, [scoped(1999, NOW + 3)], NOW + 3)
    assert latch(ready)["armed"] == 1
    frame(ready, [scoped(999, NOW)], NOW + 4)
    assert ready[-1].page(ready[2], 1)["count"] == 1


def test_same_time_population_conflict_and_future_asof_rejected(ready):
    from steamcompass.records import ValidationError

    frame(ready, [scoped(999, NOW)], NOW)
    with pytest.raises(ValidationError):
        frame(ready, [scoped(999, NOW)], NOW, population="synthetic-other")
    with pytest.raises(ValidationError):
        frame(
            ready,
            [],
            NOW + 1,
            coverage="complete-population",
            population="synthetic-scope",
            as_of=NOW + 2,
        )


def test_fresh_same_price_reappearance_after_missing_lower_does_not_duplicate(ready):
    edit(ready, target_minor=1500)
    rule(ready)
    frame(ready, [scoped(999, NOW), scoped(1999, NOW, shop=18)], NOW)
    frame(ready, [scoped(1999, NOW + 15000, shop=18)], NOW + 15000)
    frame(ready, [scoped(999, NOW + 15001), scoped(1999, NOW + 15001, shop=18)], NOW + 15001)
    assert latch(ready)["armed"] == 0
    assert ready[-1].page(ready[2], 1)["count"] == 1
    frame(ready, [scoped(1999, NOW + 15002)], NOW + 15002)
    frame(ready, [scoped(999, NOW + 15003)], NOW + 15003)
    assert ready[-1].page(ready[2], 1)["count"] == 2


def test_series_chronology_is_independent_but_retrieval_cannot_replay_old_condition(ready):
    rule(ready)
    frame(ready, [scoped(900, NOW + 10), scoped(999, NOW + 5, shop=18)], NOW + 10)
    frame(ready, [scoped(1999, NOW + 11), scoped(1999, NOW + 6, shop=18)], NOW + 11)
    assert latch(ready)["armed"] == 1 and latch(ready)["last_observed"] == NOW + 11
    frame(ready, [scoped(999, NOW + 7, shop=18)], NOW + 12)
    assert ready[-1].page(ready[2], 1)["count"] == 1
    frame(ready, [scoped(999, NOW + 13, shop=18)], NOW + 13)
    assert ready[-1].page(ready[2], 1)["count"] == 2


def test_late_old_lower_observation_cannot_erase_recorded_newer_end_proof(ready):
    rule(ready)
    frame(ready, [scoped(999, NOW)], NOW)
    frame(ready, [scoped(1999, NOW + 1), scoped(500, NOW + 1, shop=18, strict=False)], NOW + 1)
    assert latch(ready)["armed"] == 0
    frame(ready, [scoped(999, NOW), scoped(500, NOW + 1, shop=18, strict=False)], NOW + 2)
    with ready[0].transaction() as c:
        assert c.execute("SELECT ended FROM target_witnesses").fetchone()[0] == NOW + 1
    frame(ready, [scoped(1999, NOW + 3)], NOW + 3)
    assert latch(ready)["armed"] == 1


def test_resume_and_explicit_reset_require_evidence_from_current_active_interval(ready):
    frame(ready, [scoped(999, NOW)], NOW)
    ready[1].clock = lambda: NOW + 1
    edit(ready, tracking=False)
    ready[1].clock = lambda: NOW + 2
    edit(ready, tracking=True)
    rule(ready)
    frame(ready, [scoped(999, NOW)], NOW + 3)
    assert ready[-1].page(ready[2], 1)["count"] == 0
    assert detail(ready[3], ready[1], ready[2], 1, 220)["tracking_best"] is None
    frame(ready, [scoped(999, NOW + 4)], NOW + 4)
    assert ready[-1].page(ready[2], 1)["count"] == 1


def test_initially_paused_add_has_no_fabricated_tracking_interval(ready):
    db, auth, token, store, wishes, alerts = ready
    wishes.add(token, 2, 220, {"tracking": False})
    assert detail(store, auth, token, 2, 220)["tracking_start"] is None
    auth.clock = lambda: NOW + 10
    wishes.edit(token, 2, 220, wishes.detail(token, "2", 220)["w"]["revision"], {"tracking": True})
    assert detail(store, auth, token, 2, 220)["tracking_start"] == NOW + 10
