"""Long personal histories remain retrievable without raising any one-download budget."""

import gzip
import json
import re

import pytest

from steamcompass import stewardship
from tests.test_compressed_export import assert_blocked, download
from tests.test_compressed_export import browser as browser
from tests.test_compressed_export import reader as reader


def populate(auth):
    with auth.db.transaction(write=True) as c:
        for pid, name in ((1, "aaa"), (1, "b"), (2, "excluded"), (1, "c")):
            c.execute(
                "INSERT INTO snapshots VALUES(?,?,'local','manual',10,'ok',?,3)",
                (name, pid, name + "-digest"),
            )
            c.executemany(
                "INSERT INTO snapshot_items VALUES(?,?)", [(name, 3000000 + i) for i in range(3)]
            )


def plan(client):
    page = client.get("/privacy?profile=1")
    assert page.status_code == 200
    return re.search(r'name="plan" value="([a-f0-9]{64})"', page.text)[1]


def test_split_download_preserves_every_record_at_lower_row_limit(reader, monkeypatch):
    client, auth, _ = reader
    populate(auth)
    monkeypatch.setattr(stewardship, "HISTORY_BATCH", 2)
    key = plan(client)
    whole = json.loads(gzip.decompress(download(client).content))["records"]
    items = whole.pop("snapshot_items")
    monkeypatch.setattr(stewardship, "MAX_COMPRESSED_ROWS", sum(map(len, whole.values())))
    assert_blocked(download(client), 400)
    parts = []
    for index in range(3):
        response = download(client, plan=key, part=str(index))
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert f"{key[:10]}-part-{index}.json.gz" in response.headers["content-disposition"]
        result = json.loads(gzip.decompress(response.content))
        assert result["part"] == index and result["history_parts"] == 2
        assert result["history_set"] == key and result["format"] == "steamcompass-personal-part-v1"
        assert "excluded" not in str(result)
        parts.append(result)
    assert parts[0]["records"] == whole
    assert parts[1]["snapshot_ids"] == ["aaa", "b"] and parts[2]["snapshot_ids"] == ["c"]
    merged = [r for part in parts[1:] for r in part["records"]["snapshot_items"]]
    assert sorted(merged, key=str) == sorted(items, key=str) and len(merged) == 9
    monkeypatch.setattr(stewardship, "MAX_COMPRESSED_ROWS", 5)
    assert_blocked(download(client, plan=key, part="1"), 400)


@pytest.mark.parametrize(
    "override",
    [
        {"format": "json"},
        {"plan": ""},
        {"part": "-1"},
        {"part": "2"},
        {"part": "0.0"},
        {"part": "1" * 50},
        {"plan": "unrelated"},
        {"profile": "2"},
        {"csrf": "invalid"},
    ],
)
def test_invalid_part_requests_fail_closed(reader, override):
    client, auth, _ = reader
    populate(auth)
    values = {"plan": plan(client), "part": "1", **override}
    assert_blocked(
        download(client, **values), 403 if {"profile", "csrf"} & override.keys() else 400
    )


def test_split_download_rechecks_history_and_session(reader):
    client, auth, admin = reader
    populate(auth)
    key = plan(client)
    with auth.db.transaction(write=True) as c:
        c.execute("INSERT INTO snapshots VALUES('backdated',1,'local','manual',1,'ok','new',0)")
    for part in ("0", "1"):
        assert_blocked(download(client, plan=key, part=part), 400)
    fresh = plan(client)
    assert fresh != key and download(client, plan=fresh, part="1").status_code == 200
    auth.assign(admin, 2, 1, False)
    assert_blocked(download(client, plan=fresh, part="1"), 303)


def test_excessive_snapshot_count_shows_guidance_and_rejects_old_plan(reader, monkeypatch):
    client, auth, _ = reader
    populate(auth)
    monkeypatch.setattr(stewardship, "MAX_SNAPSHOTS", 3)
    key = plan(client)
    with auth.db.transaction(write=True) as c:
        c.execute("INSERT INTO snapshots VALUES('fourth',1,'local','manual',1,'ok','fourth',0)")
    page = client.get("/privacy?profile=1")
    assert "Separate downloads are unavailable" in page.text and 'name="plan"' not in page.text
    assert_blocked(download(client, plan=key, part="0"), 400)
