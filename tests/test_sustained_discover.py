"""REC-01 / UI-01. Explicit whole-profile and group boundaries for large libraries."""

import html
import re
import secrets
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from steamcompass import recommendations
from steamcompass.auth import Auth
from steamcompass.backlog import Backlog
from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.recommendations import MAX_CANDIDATES, Query, Recommendations
from steamcompass.records import ValidationError
from steamcompass.repository import Store
from steamcompass.web import create_app

EXPLORE = Query(uncertainty="explore", unknown_type=True, retained=True)


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "discover.sqlite3")
    password = secrets.token_urlsafe(32) + " synthetic"
    seed(db, password)
    auth = Auth(db)
    token, csrf = auth.login("explorer", password, "synthetic")
    return Recommendations(Store(db), auth), token, csrf


class Draw:
    def __init__(self, index, expected):
        self.index, self.expected = index, expected

    def randrange(self, stop):
        assert self.expected == stop
        return self.index


def test_exact_limit_sparse_groups_and_last_page(ready):
    service, token, _ = ready
    assert MAX_CANDIDATES == 20000
    with service.store.database.transaction(write=True) as c:
        c.executemany(
            "INSERT INTO games VALUES(?,'Invented',NULL,'synthetic','2026-12-02T00:00:00+00:00')",
            ((4000000 + 2 * i,) for i in range(MAX_CANDIDATES + 1)),
        )
        c.execute(
            "INSERT INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
            "SELECT 2,appid,'synthetic','2026-12-02T00:00:00+00:00','test' FROM games "
            "WHERE appid>=4000000"
        )
    broad = service.browse(token, "2", EXPLORE, pick=True, rng=Draw(0, None))
    assert broad["over_limit"] and broad["games"] == [] and broad["picked"] is None
    assert broad["pool"] is broad["count"] is None
    first = service.browse(
        token, "2", replace(EXPLORE, group=1, page=20000, size=1), pick=True, rng=Draw(0, 20000)
    )
    assert first["count"] == 20000 and first["picked"]["appid"] == 4000000
    assert [r["appid"] for r in first["games"]] == [4039998]
    second = service.browse(token, "2", replace(EXPLORE, group=2), pick=True)
    assert second["scope_total"] == second["count"] == 1
    assert second["picked"]["appid"] == 4040000
    assert service.browse(token, "1", replace(EXPLORE, group=2))["games"] == []
    b = Backlog(service.store, service.auth)
    b.edit(token, 2, 4040000, 0, {"priority": 3, "status": "in-progress"})
    narrow = service.browse(token, "2", replace(EXPLORE, status="in-progress"))
    assert narrow["count"] == 1 and narrow["games"][0]["appid"] == 4040000


def test_bucket_order_and_every_draw_across_pages(ready):
    service, token, _ = ready
    b = Backlog(service.store, service.auth)
    b.edit(token, 1, 3000008, 0, {"priority": 3, "note": "Invented note"})
    b.edit(token, 1, 3000007, 0, {"priority": 3, "status": "unstarted"})
    b.edit(token, 1, 3000006, 0, {"excluded": True})
    expected = [3000007, 3000008] + [3000000 + i for i in range(12) if i not in (6, 7, 8)]
    for index, aid in enumerate(expected):
        result = service.browse(
            token, "1", replace(EXPLORE, size=2, page=2), pick=True, rng=Draw(index, len(expected))
        )
        assert [row["appid"] for row in result["games"]] == expected[2:4]
        picked = result["picked"]
        assert picked["appid"] == aid and picked["score"] == sum(picked["components"].values())
        if aid == 3000008:
            assert picked["note"] == "Invented note" and picked["score"] == 15


def test_group_recovery_keeps_filters_and_explicit_scope(ready, monkeypatch):
    service, token, csrf = ready
    monkeypatch.setattr(recommendations, "MAX_CANDIDATES", 2)
    with TestClient(
        create_app(Settings(database_path=service.store.database.path)),
        base_url="http://127.0.0.1:8000",
        headers={"origin": "http://127.0.0.1:8000"},
    ) as client:
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        url = replace(EXPLORE, session=40, without_tag="skip & hold").url(1, 2)
        page = client.get(url + "&pick=yes")
        assert page.status_code == 200
        assert "No ranking or random pick was made" in page.text
        assert "No eligible games" not in page.text
        links = re.findall(r'href="([^"]+)">Group (\d+)</a>', page.text)
        assert [number for _, number in links] == ["1", "2", "6"]
        response = client.get(html.unescape(links[1][0]))
        assert "Group 2 of 6" in response.text
        assert re.search(
            r'class="button primary" href="[^"]+" aria-current="true">Group 2', response.text
        )
        assert 'name="group" type="hidden" value="2"' in response.text
        assert 'value="skip &amp; hold"' in response.text and 'value="40"' in response.text
        assert "2 eligible matches" in response.text and "RANK 1" in response.text
        assert "Lunar Echoes" in response.text and "Signal Frontier" not in response.text
        assert "This group is unavailable" in client.get(url + "&group=7").text
        assert client.get(url + "&group=1&group=2").status_code == 400


@pytest.mark.parametrize("group", [False, -1, 0, 2**32])
def test_invalid_group_refused(group):
    with pytest.raises(ValidationError):
        Query(group=group)
