"""LIB-02 / BACK-01 synthetic browse and explicit bulk-selection regressions."""

from urllib.parse import parse_qs

import pytest
from fastapi.testclient import TestClient

from steamcompass.backlog import Backlog, personal
from steamcompass.config import Settings
from steamcompass.enrichment import Enrichment, PublicObservation
from steamcompass.library import Browse, browse_data
from steamcompass.records import ValidationError
from steamcompass.web import create_app
from tests import test_phase2b_library as library_cases

ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def ready(tmp_path):
    return library_cases.ready.__wrapped__(tmp_path)


@pytest.fixture
def client(ready):
    db, _, _, token, csrf = ready
    with TestClient(create_app(Settings(database_path=db.path)), base_url=ORIGIN) as browser:
        browser.cookies.set("sc_session", token)
        browser.cookies.set("sc_csrf", csrf)
        browser.headers["origin"] = ORIGIN
        yield browser


def test_appid_and_backlog_filters_scope_overlap(ready):
    db, store, auth, token, _ = ready
    backlog = Backlog(store, auth)
    with db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
            "VALUES(2,3000000,'manual','2026-11-30T12:00:00+00:00','synthetic')"
        )
    for aid in (3000000, 3000002, 3000004):
        backlog.edit(
            token,
            1,
            aid,
            0,
            {
                "status": "in-progress",
                "excluded": aid == 3000002,
                "priority": 1 if aid == 3000000 else 3,
            },
        )
    query = Browse(
        sort="priority", filters={"status": "in-progress", "excluded": "no", "deck": "verified"}
    )
    result = browse_data(store, auth, token, "1", query)
    assert result["count"] == 2
    assert [g["appid"] for g in result["games"]] == [3000004, 3000000]
    assert not browse_data(store, auth, token, "2", query)["games"]
    unassigned = Browse(q="3000000", filters={"status": "unclassified", "excluded": "no"})
    assert not browse_data(store, auth, token, "1", unassigned)["games"]
    other = browse_data(store, auth, token, "2", unassigned)["games"]
    assert len(other) == 1 and other[0]["priority"] == 0
    assert browse_data(store, auth, token, "1", Browse(q="30000"))["count"] == 0


@pytest.mark.parametrize("params", [{"status": "playing"}, {"excluded": "unknown"}])
def test_reject_unrecognized_personal_filter(params):
    with pytest.raises(ValidationError):
        Browse.parse(params)


def test_remove_one_filter_resets_page_only():
    query = Browse(
        q="Sky & sea",
        view="table",
        size=12,
        page=3,
        genre="Puzzle",
        filters={"status": "unstarted", "native_linux": "yes"},
    )
    params = parse_qs(query.without(1, "status"))
    assert params == {
        "profile": ["1"],
        "q": ["Sky & sea"],
        "view": ["table"],
        "page": ["1"],
        "size": ["12"],
        "sort": ["name"],
        "genre": ["Puzzle"],
        "native_linux": ["yes"],
    }
    assert "q" not in parse_qs(query.without(1, "q"))
    assert "genre" not in parse_qs(query.without(1, "genre"))


def test_sort_direction_nulls_last_and_ties(ready):
    _, store, auth, token, _ = ready

    def games(sort):
        return browse_data(store, auth, token, "1", Browse(sort=sort))["games"]

    assert [g["name"] for g in games("name_desc")] == [g["name"] for g in reversed(games("name"))]
    by_time = games("least_played")
    minutes = [g["total_minutes"] for g in by_time if g["total_minutes"] is not None]
    assert minutes == sorted(minutes) and by_time[-1]["total_minutes"] is None
    assert [g["appid"] for g in games("lowest_reviews")[:5]] == list(range(3000001, 3000006))


@pytest.mark.parametrize("view", ["grid", "table"])
def test_render_private_facts_and_public_warnings(client, ready, view):
    _, store, auth, token, _ = ready
    Backlog(store, auth).edit(token, 1, 3000000, 0, {"status": "completed", "priority": 2})
    enrich = Enrichment(store)
    enrich.public(PublicObservation(3000000, {"native_linux": False}, 1000))
    page = client.get(f"/library?profile=1&view={view}&status=completed&sort=name_desc")
    assert page.status_code == 200
    assert "Completed · Priority 2" in page.text
    assert "Deck · Verified (Stale)" in page.text
    assert "Native Linux · Yes (Conflicting)" in page.text
    assert "Unrated (Stale)" in page.text
    assert "Remove " in page.text
    if view == "table":
        assert 'aria-sort="descending"' in page.text
        assert "sort=name&amp;page=1" in page.text
    enrich.public(PublicObservation(3000000, {"deck": "playable"}, auth.clock()))
    assert "Deck · Playable (Stale)" not in client.get(f"/library?view={view}").text


def test_page_navigation_escaping_and_recovery(client):
    page = client.get("/library?profile=1&size=2&page=3")
    assert "Page 3 of 6" in page.text
    assert "page=6&amp;size=2" in page.text
    assert "Show the first page" in client.get("/library?size=2&page=7").text
    page = client.get("/library", params={"q": "<script>untrusted()</script>"})
    assert "No matching games." in page.text and "<script>untrusted" not in page.text
    assert "&lt;script&gt;untrusted" in page.text


def test_bulk_checkboxes_and_legacy_selection_are_explicit(client, ready):
    db, _, _, _, csrf = ready
    body = client.get("/backlog?profile=1").text
    assert 'name="select_3000000" value="0"' in body
    assert "Select Signal Frontier (AppID 3000000)" in body
    response = client.post(
        "/backlog-bulk?profile=1&sort=priority&size=12",
        data={"csrf": csrf, "select_3000000": "0", "select_3000002": "0", "status": "completed"},
    )
    assert response.status_code == 200 and "sort=priority" in str(response.url)
    assert 'name="select_3000000" value="1"' in response.text
    with db.transaction() as c:
        assert [personal(c, 1, aid)["status"] for aid in range(3000000, 3000003)] == [
            "completed",
            "unclassified",
            "completed",
        ]
    assert (
        client.post(
            "/backlog-bulk?profile=1",
            data={"csrf": csrf, "selected": "3000000:1,3000001:0", "status": "abandoned"},
        ).status_code
        == 200
    )
    with db.transaction() as c:
        assert personal(c, 1, 3000001)["status"] == "abandoned"


def test_bulk_invalid_stale_or_missing_selection_never_partially_writes(client, ready):
    db, _, _, _, csrf = ready
    for extra, code in [
        ({}, 400),
        ({"select_3000001": "0", "select_3000000": "1"}, 400),
        ({"select_3000001": "0", "select_9999999": "0"}, 404),
        ({"select_3000001": "0", "selected": "3000000:0"}, 400),
        ({"select_3000001": "0", "select_03000001": "0"}, 400),
        ({"select_3000001": "0", "csrf": "wrong"}, 403),
    ]:
        response = client.post(
            "/backlog-bulk?profile=1", data={"csrf": csrf, "status": "completed", **extra}
        )
        assert response.status_code == code
    with db.transaction() as c:
        assert personal(c, 1, 3000001)["revision"] == 0

    duplicate = client.post(
        "/backlog-bulk?profile=1",
        headers={"content-type": "application/x-www-form-urlencoded"},
        content=f"csrf={csrf}&status=completed&select_3000001=0&select_3000001=0",
    )
    assert duplicate.status_code == 403


def test_bulk_page_limit_matches_explicit_selection_limit(client, ready):
    db, _, _, _, csrf = ready
    appids = range(4000000, 4000101)
    with db.transaction(write=True) as c:
        c.executemany(
            "INSERT INTO games VALUES(?,NULL,NULL,'identity','1970-01-01T00:00:00+00:00')",
            [(aid,) for aid in appids],
        )
        c.executemany(
            "INSERT INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
            "VALUES(1,?,'manual','2026-11-30T12:00:00+00:00','synthetic')",
            [(aid,) for aid in appids],
        )
    assert client.get("/backlog?profile=1&size=100").text.count('name="select_') == 100
    data = {"csrf": csrf, "status": "in-progress", **{f"select_{aid}": "0" for aid in appids}}
    path = "/backlog-bulk?profile=1&size=100"
    assert client.post(path, data=data).status_code == 400
    data.pop("select_4000100")
    assert client.post(path, data=data).status_code == 200
    with db.transaction() as c:
        assert (
            c.execute(
                "SELECT count(*) FROM backlog WHERE profile_id=1 AND status='in-progress'"
            ).fetchone()[0]
            == 100
        )
        assert personal(c, 1, 4000100)["revision"] == 0
