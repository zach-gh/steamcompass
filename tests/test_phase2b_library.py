"""Synthetic Library retrieval, isolation, evidence and mutation acceptance."""

import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth
from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.enrichment import Enrichment, PublicObservation, authorization_stamp
from steamcompass.library import Browse, GameMissing, browse_data, detail_data
from steamcompass.records import Consent, ValidationError
from steamcompass.repository import AccessDenied, Store
from steamcompass.web import create_app

SYNTHETIC = "synthetic library compass voyage"


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "library.sqlite3")
    seed(db, SYNTHETIC)
    auth = Auth(db)
    token, csrf = auth.login("explorer", SYNTHETIC, "synthetic")
    store = Store(db)
    enrich = Enrichment(store)
    for i in range(6):
        enrich.public(
            PublicObservation(
                3000000 + i,
                {
                    "genres": ("Adventure", "Strategy") if i % 2 == 0 else ("Puzzle",),
                    "single_player": i % 2 == 0,
                    "native_linux": i % 2 == 0,
                    "review_positive": 0 if i == 0 else 80,
                    "review_negative": 0 if i == 0 else 20,
                    "review_total": 0 if i == 0 else 100,
                    "deck": "verified" if i % 2 == 0 else "unsupported",
                },
                1000.0,
            )
        )
    return db, store, auth, token, csrf


def test_grid_table_and_combined_counts(ready):
    db, store, auth, token, csrf = ready
    a = browse_data(
        store, auth, token, "1", Browse(filters={"native_linux": "yes"}, genre="Strategy")
    )
    b = browse_data(
        store,
        auth,
        token,
        "1",
        Browse(view="table", filters={"native_linux": "yes"}, genre="Strategy"),
    )
    assert a["count"] == b["count"] == 3
    assert [r["appid"] for r in a["games"]] == [r["appid"] for r in b["games"]]
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"native_linux": "no"}))["count"] == 3
    )
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"native_linux": "unknown"}))["count"]
        == 6
    )
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"reviews": "unrated"}))["count"] == 1
    )
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"reviews": "unknown"}))["count"] == 6
    )
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"reviews": "positive"}))["count"] == 5
    )


@pytest.mark.parametrize("query", ["%' OR 1=1 --", "_", "%", "<script>"])
def test_hostile_search_is_literal(ready, query):
    _, store, auth, token, _ = ready
    assert browse_data(store, auth, token, "1", Browse(q=query))["count"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {"size": "101"},
        {"size": "0"},
        {"page": "-1"},
        {"page": "9999999"},
        {"sort": "l.appid; DELETE FROM games"},
        {"native_linux": "maybe"},
        {"q": "x" * 129},
        {"view": "future"},
    ],
)
def test_bounded_query(params):
    with pytest.raises(ValidationError):
        Browse.parse(params)


def test_pages_null_order_ties_and_context(ready):
    _, store, auth, token, _ = ready
    first = browse_data(store, auth, token, "1", Browse(sort="review_count", size=3))
    second = browse_data(store, auth, token, "1", Browse(sort="review_count", size=3, page=2))
    assert [g["appid"] for g in first["games"]] == [3000001, 3000002, 3000003]
    assert [g["appid"] for g in second["games"]] == [3000004, 3000005, 3000000]
    assert not browse_data(store, auth, token, "1", Browse(page=99999))["games"]
    b = Browse(q="Moss & Meridian", view="table", sort="recent", page=2, size=1)
    assert "q=Moss+%26+Meridian" in b.query(1)
    assert "view=table" in b.query(1)


def test_profile_isolation_every_path(ready):
    db, store, auth, admin, csrf = ready
    invitation = auth.invite(admin, "crew", "standard")
    auth.activate(invitation, SYNTHETIC, "synthetic")
    auth.assign(admin, 2, 2, True)
    token, csrf = auth.login("crew", SYNTHETIC, "synthetic-crew")
    assert browse_data(store, auth, token, "2", Browse())["count"] == 0
    with pytest.raises(AccessDenied):
        browse_data(store, auth, token, "1", Browse())
    for appid in (3000000, 4000000):
        with pytest.raises(GameMissing):
            detail_data(store, auth, token, "2", appid, Browse())
    app = create_app(Settings(database_path=db.path))
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        a = client.get("/library/3000000?profile=2")
        b = client.get("/library/4000000?profile=2")
        assert a.status_code == b.status_code == 404
        assert a.content == b.content
        assert "Adventure" not in client.get("/library?profile=2").text
        assert (
            client.post(
                "/library/3000000/notes?profile=1",
                headers={"origin": "http://127.0.0.1:8000"},
                data={"csrf": csrf, "note": "denied"},
            ).status_code
            == 403
        )


def test_http_views_context_and_notes_csrf(ready):
    db, store, auth, token, csrf = ready
    app = create_app(Settings(database_path=db.path))
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert client.get("/library", follow_redirects=False).status_code == 303
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        for route in (
            "/library?profile=1",
            "/library?profile=1&view=table",
            "/library/3000000?profile=1&view=table&q=Signal",
        ):
            r = client.get(route)
            assert r.status_code == 200
            assert "Signal Frontier" in r.text
            assert "unsafe-inline" not in r.headers["content-security-policy"]
        detail = client.get("/library/3000000?profile=1&view=table&q=Signal").text
        assert "view=table" in detail and "q=Signal" in detail
        assert (
            client.post("/library/3000000/notes?profile=1", data={"note": "forged"}).status_code
            == 403
        )
        r = client.post(
            "/library/3000000/notes?profile=1",
            headers={"origin": "http://127.0.0.1:8000"},
            data={"csrf": csrf, "note": "<script>safe note</script>"},
        )
        assert r.status_code == 200
        assert "&lt;script&gt;safe note&lt;/script&gt;" in r.text
        assert client.get("/library?size=101").status_code == 400
        assert client.get("/library?q=a&q=b").status_code == 400
    Enrichment(store).public(PublicObservation(3000000, {"native_linux": False}, 2000))
    assert (
        detail_data(store, auth, token, "1", 3000000, Browse())["g"]["note"]
        == "<script>safe note</script>"
    )


def test_public_freshness_conflicts_missing_and_denominator(ready):
    db, store, *_ = ready
    e = Enrichment(store)
    e.public(PublicObservation(3000000, {"native_linux": False}, 999))
    e.public(PublicObservation(3000000, {"native_linux": False}, 1000))
    e.public(PublicObservation(3000000, {"native_linux": None}, 1001))
    with db.transaction() as c:
        row = c.execute(
            "SELECT * FROM public_fields WHERE appid=3000000 AND field='native_linux'"
        ).fetchone()
        assert row["conflicted"] == 1 and row["value"] == "true" and row["observed"] == 1000
    with pytest.raises(ValidationError):
        PublicObservation(
            3000000, {"review_positive": 5, "review_negative": 6, "review_total": 9}, 2000
        )
    e.public(PublicObservation(3000000, {"native_linux": False}, 1002))
    with db.transaction() as c:
        assert (
            c.execute(
                "SELECT conflicted FROM public_fields WHERE appid=3000000 AND field='native_linux'"
            ).fetchone()[0]
            == 0
        )


def test_achievements_consent_fence_and_failure_retention(ready):
    db, store, auth, token, _ = ready
    actor = store.trusted_actor(1)
    host = store.host_operator()
    consent = Consent(
        "steam.achievements", "granted", "2026-11-30T12:00:00+00:00", "synthetic", "owner confirmed"
    )
    host.set_consent(1, consent)
    with db.transaction() as c:
        revision = authorization_stamp(c, 1, 1, "steam.achievements")
    e = Enrichment(store)
    e.achievements(
        actor, 1, 3000000, "supported", {"one": "First"}, {"one": (True, None)}, 1000, revision
    )
    e.achievements(actor, 1, 3000000, "private", {}, {}, 1001, revision)
    with db.transaction() as c:
        assert c.execute("SELECT unlocked FROM achievement_status").fetchone()[0] == 1
        assert c.execute("SELECT state FROM achievement_attempts").fetchone()[0] == "private"
    host.set_consent(
        1, Consent("steam.achievements", "revoked", consent.changed_at, "synthetic", "withdrawn")
    )
    host.set_consent(1, consent)
    with pytest.raises(AccessDenied):
        e.achievements(actor, 1, 3000000, "none", {}, {}, 1002, revision)


def test_long_title_unknown_type_and_unassigned_view_context(ready):
    db, store, auth, token, _ = ready
    title = "Synthetic horizon · " + ("Long " * 45)
    with db.transaction(write=True) as c:
        c.execute("UPDATE games SET name=? WHERE appid=3000008", (title,))
    Enrichment(store).public(PublicObservation(3000008, {"app_type": "future_app_kind"}, 2000))
    detail = detail_data(store, auth, token, "1", 3000008, Browse())
    assert detail["g"]["name"] == title and detail["g"]["app_type"] == "future_app_kind"
    assert "profile=" not in Browse(view="table").query(0)
    assert len(browse_data(store, auth, token, "1", Browse(size=1))["games"]) == 1
