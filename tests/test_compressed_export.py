"""Private download parity, access changes and whole-archive bounds with invented data."""

import csv
import gzip
import io
import json
from collections import defaultdict

import pytest

from steamcompass import stewardship
from steamcompass.demo_personal import seed_personal
from steamcompass.demo_prices import seed_prices
from tests.test_web_security import SECRET, post
from tests.test_web_security import browser as browser

NOTE = '=Private voyage, "Møss"\n🎮'
PATH = "/privacy/export"


@pytest.fixture
def reader(browser, monkeypatch):
    client, auth = browser
    admin, _ = auth.login("explorer", SECRET, "synthetic-admin")
    auth.activate(auth.invite(admin, "voyager", "standard"), SECRET, "synthetic-invite")
    auth.assign(admin, 2, 1, True)
    token, csrf = auth.login("voyager", SECRET, "synthetic-reader")
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    # Keep the manifest timestamp identical when comparing formats and exact byte limits.
    now = auth.clock()
    monkeypatch.setattr(auth, "clock", lambda: now)
    with auth.db.transaction(write=True) as c:
        c.execute("INSERT INTO annotations(profile_id,appid,note) VALUES(1,3000000,?)", (NOTE,))
    return client, auth, admin


def download(client, **values):
    return post(client, PATH, **{"format": "json.gz", "profile": "1", **values})


def assert_blocked(response, status):
    assert response.status_code == status
    assert "content-disposition" not in response.headers
    assert not response.content.startswith(b"\x1f\x8b")
    assert b"Private voyage" not in response.content
    assert b"steamcompass-personal-export" not in response.content


def test_authenticated_download_matches_plain_json_and_csv_across_shared_profile(reader):
    client, auth, _ = reader
    seed_personal(auth.db, SECRET)
    seed_prices(auth.db)
    with auth.db.transaction(write=True) as c:
        c.execute("INSERT INTO notification_configuration VALUES(1,'excluded-destination',2,1,1,1)")
        for uid, pid, label in (
            (2, 1, "mine"),
            (1, 1, "excluded-user"),
            (2, 2, "excluded-profile"),
        ):
            c.execute(
                "INSERT INTO sync_schedules VALUES(?,?,?,3600,10,'excluded-auth')",
                (uid, pid, label),
            )
            c.execute(
                "INSERT INTO price_schedules VALUES(?,?,?,'excluded-auth',7200,20)",
                (uid, pid, label),
            )
            c.execute(
                "INSERT INTO notification_events VALUES(?,?,3000000,'target',10)", (label, pid)
            )
            c.execute("INSERT INTO notification_reads VALUES(?,?,11)", (label, uid))
        for pid, label in ((1, "mine"), (2, "excluded-profile")):
            c.execute(
                "INSERT INTO snapshots VALUES(?,?,'local','manual',10,'ok','excluded-digest',1)",
                (label, pid),
            )
            c.execute("INSERT INTO snapshot_items VALUES(?,?)", (label, 3000000 + pid))
            c.execute(
                "INSERT INTO private_metadata_quarantine VALUES(?, 'name', ?, 10,"
                "'manual','local',?,0,0)",
                (3000000 + pid, label, label),
            )

    assert 'value="json.gz"' in client.get("/privacy?profile=1").text
    archive = download(client)
    assert archive.status_code == 200
    assert archive.headers["content-disposition"] == 'attachment; filename="personal-data.json.gz"'
    assert archive.headers["content-type"] == "application/gzip"
    assert "content-encoding" not in archive.headers
    assert archive.headers["cache-control"] == "no-store"
    assert int(archive.headers["content-length"]) == len(archive.content)
    expanded = gzip.decompress(archive.content)
    assert b"excluded-" not in expanded and SECRET.encode() not in expanded
    manifest = json.loads(expanded)
    assert manifest == download(client, format="json").json()
    assert manifest["account"] == {"username": "voyager"}
    assert manifest["profile"]["id"] == 1
    records = manifest.pop("records")
    assert records["annotations"][0]["note"] == NOTE
    assert records["wishlist"] and records["backlog"] and records["device_experience"]
    assert records["notification_preferences"] == [{"enabled": 1}]
    assert records["notification_reads"] == [{"event_id": "mine", "read_at": 11}]
    assert records["sync_schedules"] == [{"scope": "mine", "cadence": 3600, "due": 10}]
    assert records["price_schedules"] == [{"kind": "mine", "cadence": 7200, "due": 20}]
    assert records["snapshot_items"] == [{"snapshot_id": "mine", "appid": 3000001}]
    assert [row["value"] for row in records["private_metadata_quarantine"]] == ["mine"]
    assert (
        not {
            "auth_tokens",
            "passwords",
            "sessions",
            "provider_credentials",
            "notification_destination",
        }
        & records.keys()
    )
    for dataset in records.values():
        for row in dataset:
            assert row.get("profile_id", 1) == 1
            assert (
                not {"principal", "authority", "authorization", "context_stamp", "digest"}
                & row.keys()
            )

    rows = csv.DictReader(io.StringIO(download(client, format="csv").text))
    metadata = next(rows)
    assert metadata["dataset"] == "manifest" and json.loads(metadata["record_json"]) == manifest
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["dataset"]].append(json.loads(row["record_json"]))
    assert grouped == {key: values for key, values in records.items() if values}
    with auth.db.transaction(write=True) as c:
        c.execute("UPDATE notification_configuration SET principal=1")
    refreshed = json.loads(gzip.decompress(download(client).content))
    assert refreshed["records"]["notification_preferences"] == []


@pytest.mark.parametrize("change", ["assignment", "session", "recent", "csrf", "profile", "format"])
def test_denied_export_never_reads_datasets_or_sends_private_bytes(reader, monkeypatch, change):
    client, auth, admin = reader
    assert download(client).status_code == 200

    def unexpected(*args):
        pytest.fail("blocked download accessed private datasets")

    monkeypatch.setattr(stewardship, "_datasets", unexpected)
    values = {}
    if change == "assignment":
        auth.assign(admin, 2, 1, False)
    elif change == "session":
        auth.revoke(admin, 2)
    elif change == "recent":
        with auth.db.transaction(write=True) as c:
            c.execute("UPDATE sessions SET reauthenticated=0 WHERE user_id=2")
    elif change == "csrf":
        values["csrf"] = "unrelated"
    elif change == "profile":
        values["profile"] = "2"
    else:
        values["format"] = "json.zip"
    response = download(client, **values)
    if change in ("assignment", "session", "recent"):
        assert_blocked(response, 303)
        assert response.headers["location"] == (
            "/reauth" if change == "recent" else "/login?state=revoked"
        )
        if change == "assignment":
            client.cookies.clear()
            token, csrf = auth.login("voyager", SECRET, "synthetic-reader")
            client.cookies.set("sc_session", token)
            client.cookies.set("sc_csrf", csrf)
            assert_blocked(download(client), 403)
    else:
        assert_blocked(response, 400 if change == "format" else 403)


@pytest.mark.parametrize("limit", ["MAX_EXPORT", "MAX_EXPANDED", "MAX_COMPRESSED_ROWS"])
def test_complete_archive_at_exact_boundary_or_no_download(reader, monkeypatch, limit):
    client, _, _ = reader
    archive = download(client).content
    expanded = gzip.decompress(archive)
    records = json.loads(expanded)["records"]
    threshold = {
        "MAX_EXPORT": len(archive),
        "MAX_EXPANDED": len(expanded),
        "MAX_COMPRESSED_ROWS": sum(map(len, records.values())),
    }[limit]
    monkeypatch.setattr(stewardship, limit, threshold)
    assert download(client).content == archive
    monkeypatch.setattr(stewardship, limit, threshold - 1)
    assert_blocked(download(client), 400)


def test_compressed_option_recovers_all_records_when_plain_download_exceeds_budget(
    reader, monkeypatch
):
    client, _, _ = reader
    expected = download(client, format="json").json()
    # Model a download limit between the compressed and ordinary representations.
    monkeypatch.setattr(stewardship, "MAX_EXPORT", len(download(client).content))
    for kind in ("json", "csv"):
        failed = download(client, format=kind)
        assert_blocked(failed, 400)
        assert "compressed JSON" in failed.text
    assert json.loads(gzip.decompress(download(client).content)) == expected
