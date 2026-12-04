"""Focused authored v3, ownership and browser ambiguity regressions; zero providers."""

import json
import sqlite3
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from steamcompass.community import cache_path, evidence
from steamcompass.compatibility_alerts import observation
from steamcompass.config import Settings
from steamcompass.outcomes import Outcome, classify
from steamcompass.proton_cache import ordinary_cache_allowed
from steamcompass.proton_outcomes import Answer, SyntheticObservation, build_synthetic, summarize
from steamcompass.recommendations import Query, Recommendations, assess
from steamcompass.records import ValidationError
from steamcompass.web import create_app
from tests.test_phase4_evidence import AID, enable, publish

pytest_plugins = ["tests.test_phase4_evidence"]


@pytest.mark.parametrize(
    "yes,no,support,state",
    [
        (3, 0, 3, "favorable"),
        (0, 3, 3, "unfavorable"),
        (1, 2, 3, "mixed"),
        (0, 0, 4, "insufficient"),
        (2, 0, 2, "insufficient"),
    ],
)
def test_shared_states_and_personal_precedence(yes, no, support, state):
    ev = dict(favorable=yes, unfavorable=no, distinct_support=support)
    assert classify(ev).value == state
    assert observation(ev) == (state if state in ("favorable", "unfavorable", "mixed") else None)
    for personal, expected in [
        ("works", True),
        ("issues", False),
        ("fails", False),
        ("avoid", False),
    ]:
        assert (
            assess({"assessment": personal, "context_stamp": "current"}, ev, "current")[1]
            == expected
        )
    assert (
        not assess({"assessment": "works", "context_stamp": "old"}, ev, "current")[1]
        or state == "favorable"
    )
    assert classify({**ev, "obsolete": True}) == Outcome.OBSOLETE
    assert classify({**ev, "context_only": True}) == Outcome.CONTEXT_ONLY
    assert classify(None) == Outcome.MISSING


@pytest.mark.parametrize(
    "values,state",
    [
        (["fails"] * 3, "unfavorable"),
        (["problems"] * 3, "unfavorable"),
        (["works", "fails", "works"], "mixed"),
    ],
)
def test_detail_rank_alert_pure_negative_distinction(ready, values, state):
    db, store, auth, token, _, _, did = ready
    publish(ready, values)
    assert evidence(cache_path(db.path), AID, auth.clock())["outcome"] == state
    result = Recommendations(store, auth).browse(
        token, "1", Query(device=did, retained=True, uncertainty="explore")
    )
    assert result["count"] == 0
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        assert c.execute("SELECT baseline FROM compatibility_rules").fetchone()[0] == state


def records(ready, answer=Answer.YES, **changes):
    now = int(ready[2].clock())
    prerequisites = {"install": Answer.YES, "menu": Answer.YES, "start": Answer.YES}
    prerequisites.update(changes)
    return [
        SyntheticObservation(AID, now - 100 + i, configured=answer, **prerequisites)
        for i in range(3)
    ]


@pytest.mark.parametrize(
    "answer,state,count",
    [
        (Answer.YES, "favorable", 1),
        (Answer.NO, "unfavorable", 0),
        (Answer.UNKNOWN, "insufficient", 0),
        (Answer.CONFLICT, "insufficient", 0),
        (Answer.INAPPLICABLE, "insufficient", 0),
    ],
)
def test_v3_selected_detail_rank_and_alerts(ready, answer, state, count):
    db, store, auth, token, csrf, _, did = ready
    build_synthetic(records(ready, answer), cache_path(db.path))
    result = Recommendations(store, auth).browse(token, "1", Query(device=did, retained=True))
    assert result["count"] == count
    if count:
        ev = result["games"][0]["evidence"]
        assert ev["questions"]["configured"]["state"] == state
        assert ev["questions"]["untinkered"]["qualified"] == 0
        assert ev["questions"]["untinkered"]["answers"]["unknown"] == 3
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    response = client.get(f"/library/{AID}?profile=1&device={did}")
    assert response.status_code == 200
    assert f"configured: {state}" in response.text
    assert "untinkered: insufficient" in response.text
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        baseline = c.execute("SELECT baseline FROM compatibility_rules").fetchone()[0]
        assert baseline == (state if state in ("favorable", "unfavorable") else None)


def test_v3_occurrences_canonical_unknowns_recency_and_context(ready):
    rows = records(ready)
    now = ready[2].clock()
    ev = summarize([(vars(rows[0]), 9)], now)
    assert ev["total"] == 9 and ev["distinct_content"] == 1
    assert classify(ev) == Outcome.INSUFFICIENT
    ev = summarize([(vars(replace(r, configured=Answer.UNKNOWN)), 1) for r in rows], now)
    assert classify(ev) == Outcome.INSUFFICIENT and ev["questions"]["configured"]["qualified"] == 0
    ev = summarize([(vars(replace(r, relevance=Answer.UNKNOWN)), 1) for r in rows], now)
    assert classify(ev) == Outcome.CONTEXT_ONLY
    ev = summarize([(vars(replace(r, stamp=r.stamp - 366 * 86400)), 1) for r in rows], now)
    assert classify(ev) == Outcome.OBSOLETE
    ev = summarize(
        [(vars(r), 1) for r in rows]
        + [(vars(replace(rows[0], configured=Answer.NO, stamp=rows[0].stamp - 366 * 86400)), 1)],
        now,
    )
    assert classify(ev) == Outcome.FAVORABLE
    mixed = [replace(rows[0], configured=Answer.NO), *rows[1:]]
    assert classify(summarize([(vars(r), 1) for r in mixed], now)) == Outcome.MIXED
    # No inference of later answers from an early failure; contradictory explicit
    # question answers remain separate; adverse prerequisites withhold favorable suitability.
    early = [
        replace(r, install=Answer.NO, menu=Answer.UNKNOWN, start=Answer.UNKNOWN)
        for r in records(ready, Answer.UNKNOWN)
    ]
    ev = summarize([(vars(r), 1) for r in early], now)
    assert ev["questions"]["install"]["state"] == "unfavorable"
    assert ev["questions"]["start"]["answers"]["unknown"] == 3
    assert classify(ev) == Outcome.UNFAVORABLE
    assert ev["unfavorable"] == 0 and ev["adverse_prerequisites"] == 3


def test_v3_atomic_replacement_reader_failure_and_real_refusal(ready):
    db = ready[0]
    cache = cache_path(db.path)
    rows = records(ready)
    build_synthetic(rows, cache)
    old = sqlite3.connect((cache / "reports.sqlite3").as_uri() + "?mode=ro", uri=True)
    try:
        assert ordinary_cache_allowed(old)
        with pytest.raises(ValidationError):
            build_synthetic([*rows, {"responses": {"verdict": "yes"}}], cache)
        build_synthetic([replace(r, configured=Answer.NO) for r in rows], cache)
        assert (
            '"configured":"yes"'
            in old.execute("SELECT content FROM outcomes LIMIT 1").fetchone()[0]
        )
        with sqlite3.connect(cache / "reports.sqlite3") as c:
            m = json.loads(c.execute("SELECT value FROM manifest").fetchone()[0])
            m["synthetic"] = False
            c.execute("UPDATE manifest SET value=?", (json.dumps(m),))
            assert not ordinary_cache_allowed(c)
        assert evidence(cache, AID, ready[2].clock()) is None
        assert not list(cache.glob("outcome-stage-*"))
    finally:
        old.close()


@pytest.mark.parametrize("conflict", [True, False])
def test_retained_positive_never_hides_conflict_and_picker_matches(ready, conflict):
    db, store, auth, token, _, _, did = ready
    publish(ready, ["works"] * 3)
    with db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO snapshots VALUES('synthetic-own',1,'manual:v1','manual',1,'complete',"
            "'synthetic-own',1)"
        )
        c.execute(
            "INSERT INTO memberships VALUES(1,?,'manual:v1','local',1,'synthetic-own',0)", (AID,)
        )
        if conflict:
            c.execute(
                "INSERT INTO snapshots VALUES('synthetic-neg',1,'steam.library',"
                "'steam',1,'complete',"
                "'synthetic-neg',1)"
            )
            c.execute(
                "INSERT INTO memberships VALUES(1,?,'steam.library','not_observed',1,"
                "'synthetic-neg',0)",
                (AID,),
            )
        # Same AppID on another profile must not contaminate the selected owner.
        c.execute(
            "INSERT INTO snapshots VALUES('synthetic-other',2,'manual:v1','manual',1,'complete',"
            "'synthetic-other',1)"
        )
        c.execute(
            "INSERT OR IGNORE INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
            "VALUES(2,?,'synthetic','2026-12-03T00:00:00+00:00','synthetic-other')",
            (AID,),
        )
        c.execute(
            "INSERT INTO memberships VALUES(2,?,'manual:v1','local',1,'synthetic-other',1)", (AID,)
        )
    service = Recommendations(store, auth)
    assert service.browse(token, "1", Query(device=did))["count"] == int(not conflict)
    result = service.browse(token, "1", Query(device=did, retained=True), pick=True)
    game = result["games"][0]
    assert result["picked"] == game
    assert game["positive_membership"]
    assert game["ownership"] == ("conflict" if conflict else "current affirmative")
    assert any("conflicting ownership" in r for r in game["reasons"]) == conflict


PROOF = {
    "origin": "null",
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "navigate",
    "sec-fetch-dest": "document",
}


@pytest.mark.parametrize("key", ["sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest"])
@pytest.mark.parametrize("style", ["duplicate", "conflicting", "combined", "unexpected"])
def test_fetch_metadata_ambiguity_rejected_before_handler(ready, key, style):
    db, _, _, token, csrf, _, _ = ready
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    h = list(PROOF.items())
    if style in ("duplicate", "conflicting"):
        h += [(key, PROOF[key] if style == "duplicate" else "cross-site")]
    else:
        h = [
            (k, v if k != key else (v + ", " + v if style == "combined" else "unrecognized"))
            for k, v in h
        ]
    for path in (f"/library/{AID}/notes?profile=1", "/credentials"):
        assert client.post(path, headers=h, data={"csrf": csrf, "revision": "0"}).status_code == 400


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-site",
        "missing-mode",
        "missing-dest",
        "cross-site",
        "same-site",
        "iframe",
        "empty",
        "cors",
        "none",
        "foreign-origin",
        "wrong-host",
        "missing-csrf",
        "bad-csrf",
        "missing-session",
    ],
)
def test_opaque_navigation_and_csrf_fences(ready, mutation):
    db, _, _, token, csrf, _, _ = ready
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    if mutation != "missing-session":
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
    h = dict(PROOF)
    if mutation.startswith("missing-") and mutation.split("-", 1)[1] in ("site", "mode", "dest"):
        del h["sec-fetch-" + mutation.split("-", 1)[1]]
    if mutation in ("same-site", "cross-site", "none"):
        h["sec-fetch-site"] = mutation
    if mutation in ("iframe", "empty"):
        h["sec-fetch-dest"] = mutation
    if mutation == "cors":
        h["sec-fetch-mode"] = "cors"
    if mutation == "foreign-origin":
        h["origin"] = "https://foreign.invalid"
    if mutation == "wrong-host":
        h["host"] = "127.0.0.1:9000"
    data = {"csrf": csrf, "revision": "0", "note": "must not save"}
    if mutation == "missing-csrf":
        del data["csrf"]
    if mutation == "bad-csrf":
        data["csrf"] = "invalid"
    assert client.post(
        f"/library/{AID}/notes?profile=1", headers=h, data=data, follow_redirects=False
    ).status_code in (400, 403)


def test_v3_alert_transition_contract_change_and_insufficient_no_baseline_erasure(ready):
    db, store, auth, token, _, _, did = ready
    cache = cache_path(db.path)
    old = [replace(r, stamp=r.stamp - 300) for r in records(ready)]
    build_synthetic(old, cache)
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    build_synthetic(records(ready, Answer.NO), cache)
    assert rules.evaluate(token, 1) == 1
    assert rules.evaluate(token, 1) == 0
    build_synthetic(records(ready, Answer.UNKNOWN), cache)
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        assert c.execute("SELECT baseline FROM compatibility_rules").fetchone()[0] == "unfavorable"
    # Source/contract changes rebaseline quietly, never invent a source-change alert.
    publish(ready, ["works"] * 3)
    assert rules.evaluate(token, 1) == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"os": "unknown"},
        {"gpu": "unknown"},
        {"gpu": "nvidia"},
        {"execution": "native", "variant": "native"},
        {"variant": "experimental"},
        {"relevance": Answer.UNKNOWN},
        {"relevance": Answer.CONFLICT},
        {"install": Answer.NO, "start": Answer.YES},
    ],
)
def test_v3_unmatched_unknown_or_contradictory_context_never_positive(ready, changes):
    db, store, auth, token, _, _, did = ready
    build_synthetic(records(ready, **changes), cache_path(db.path))
    assert (
        Recommendations(store, auth).browse(token, "1", Query(device=did, retained=True))["count"]
        == 0
    )


def test_v3_fixture_bound_and_unsupported_generation_preserve_prior(ready):
    db = ready[0]
    cache = cache_path(db.path)
    rows = records(ready)
    build_synthetic(rows, cache)
    before = (cache / "reports.sqlite3").read_bytes()
    for values in ([replace(rows[0], generation="historical-2022")], [rows[0]] * 10001):
        with pytest.raises(ValidationError):
            build_synthetic(values, cache)
        assert (cache / "reports.sqlite3").read_bytes() == before
    assert not list(cache.glob("outcome-stage-*"))


@pytest.mark.parametrize("path", ["/credentials", "/admin"])
@pytest.mark.parametrize("csrf_state", ["missing", "bad"])
def test_sensitive_null_navigation_never_replaces_csrf(ready, path, csrf_state):
    db, _, _, token, csrf, _, _ = ready
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    response = client.post(
        path,
        headers=PROOF,
        data={"action": "unchanged"} if csrf_state == "missing" else {"csrf": "wrong"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("native", [False, True])
def test_v3_execution_and_explicit_version_matching(ready, native):
    db, store, auth, token, _, devices, _ = ready
    spec = {"os": "linux", "gpu": "amd", "execution": "native" if native else "proton"}
    changes = (
        {"execution": "native", "variant": "native"}
        if native
        else {"version": "9.0", "variant": "older"}
    )
    if not native:
        spec.update(variant="older", proton_version="9.0")
    did = devices.put(token, 1, "Explicit execution", "linux-desktop", spec)
    build_synthetic(records(ready, **changes), cache_path(db.path))
    service = Recommendations(store, auth)
    assert service.browse(token, "1", Query(device=did, retained=True))["count"] == 1
    if not native:
        build_synthetic(records(ready, version="unknown", variant="older"), cache_path(db.path))
        assert service.browse(token, "1", Query(device=did, retained=True))["count"] == 0
