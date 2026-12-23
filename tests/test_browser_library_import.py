"""Small synthetic browser imports through the real preview, grant and snapshot boundaries."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from steamcompass.backlog import Backlog, personal
from steamcompass.config import Settings
from steamcompass.repository import Store
from steamcompass.snapshots import Snapshots
from steamcompass.stewardship import Stewardship
from steamcompass.web import create_app
from tests.test_web_security import ORIGIN, SECRET, login, post
from tests.test_web_security import browser as browser

IMPORT = "/library/import?profile=1"
OTHER = "/library/import?profile=2"
CSV = "schema_version,appid,name,total_minutes\n1,3300999,North <Harbor>,0\n"


@pytest.fixture
def admin(browser):
    client, auth = browser
    login(client)
    return client, auth


def preview(client, path=IMPORT, body=CSV, format="csv"):
    response = post(client, path, intent="preview", body=body, format=format)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    hidden = dict(re.findall(r'name="(receipt|stamp)" value="([^"]+)"', response.text))
    assert hidden.keys() == {"receipt", "stamp"}
    assert "North <Harbor>" not in response.text
    return dict(hidden, body=body, format=format, intent="commit", confirm="yes")


def stored(auth):
    with auth.db.transaction() as c:
        return [
            tuple(row)
            for row in c.execute(
                "SELECT profile_id,scope,outcome,record_count FROM snapshots ORDER BY profile_id"
            )
        ]


def test_review_commit_retry_and_profile_local_names(admin):
    client, auth = admin
    assert client.get(IMPORT).status_code == 200
    form = preview(client)
    assert not stored(auth)
    assert "North" not in client.get("/library?profile=1").text
    # Browsers normalize textarea line endings when submitting the reviewed copy.
    form["body"] = CSV.replace("\n", "\r\n")
    for _ in range(2):
        result = post(client, IMPORT, **form)
        assert result.status_code == 200 and "1 entry processed" in result.text
        assert form["receipt"] not in result.text
        assert stored(auth) == [(1, "manual:v1", "complete", 1)]
    second = preview(client, OTHER, CSV.replace("North", "South"))
    assert post(client, OTHER, **second).status_code == 200
    for pid, own, other in ((1, "North", "South"), (2, "South", "North")):
        detail = client.get(f"/library/3300999?profile={pid}")
        assert f"{own} &lt;Harbor&gt;" in detail.text
        assert other not in detail.text
    with auth.db.transaction() as c:
        assert c.execute("SELECT name FROM games WHERE appid=3300999").fetchone()[0] is None
        assert c.execute("SELECT count(*) FROM library WHERE total_minutes=0").fetchone()[0] == 2


def test_receipt_rejects_changed_fields_profile_and_session(admin):
    client, auth = admin
    form = preview(client)
    for changes in (
        {"stamp": str(int(form["stamp"]) - 1)},
        {"receipt": ""},
        {"body": CSV.replace("North", "South")},
        {"format": "json"},
        {"confirm": ""},
    ):
        result = post(client, IMPORT, **(form | changes))
        assert result.status_code == 400
        assert "North" not in result.text and "South" not in result.text
    assert post(client, OTHER, **form).status_code == 400
    assert post(client, IMPORT, **form, csrf="invalid").status_code == 403
    for path in (IMPORT + "&profile=2", IMPORT + "&extra=1", "/library/import"):
        assert post(client, path, **form).status_code == 403
    assert post(client, "/logout").status_code == 303
    login(client)
    assert post(client, IMPORT, **form).status_code == 400
    assert not stored(auth)


def test_preview_expires_even_after_fresh_reauthentication(admin):
    client, auth = admin
    now = auth.clock()
    form = preview(client)
    auth.clock = lambda: now + 601
    result = post(client, IMPORT, **form)
    assert result.status_code == 303 and result.headers["location"] == "/reauth"
    auth.reauthenticate(client.cookies["sc_session"], SECRET, "synthetic")
    assert post(client, IMPORT, **form).status_code == 400
    assert not stored(auth)


def test_consent_revoked_and_restored_same_second_requires_new_preview(admin):
    client, auth = admin
    now = auth.clock()
    auth.clock = lambda: now
    steward = Stewardship(Store(auth.db), auth)
    token = client.cookies["sc_session"]
    steward.consent(token, 1, "local.profile", True, True)
    form = preview(client)
    steward.consent(token, 1, "local.profile", False, False)
    assert post(client, IMPORT, **form).status_code == 403
    steward.consent(token, 1, "local.profile", True, True)
    assert post(client, IMPORT, **form).status_code == 400
    assert not stored(auth)


def test_snapshot_rechecks_consent_inside_commit(admin, monkeypatch):
    client, auth = admin
    form = preview(client)
    original = Snapshots.apply

    def revoke_before_write(*args, **kwargs):
        with auth.db.transaction(write=True) as c:
            c.execute(
                "UPDATE profile_consent SET status='revoked' "
                "WHERE profile_id=1 AND scope='local.profile'"
            )
        return original(*args, **kwargs)

    monkeypatch.setattr(Snapshots, "apply", revoke_before_write)
    assert post(client, IMPORT, **form).status_code == 403
    assert not stored(auth)


def test_assigned_standard_user_and_revoked_admin_cannot_import(admin):
    client, auth = admin
    token = client.cookies["sc_session"]
    auth.activate(auth.invite(token, "second", "admin"), SECRET, "synthetic")
    second = auth.login("second", SECRET, "synthetic")[0]
    auth.assign(second, 1, 1, True)
    client.cookies.clear()
    login(client)
    form = preview(client)
    auth.manage(second, 1, "standard", True)
    revoked = post(client, IMPORT, **form)
    assert revoked.status_code == 303 and revoked.headers["location"] == "/login?state=revoked"
    login(client)
    library = client.get("/library?profile=1")
    assert library.status_code == 200 and "/library/import" not in library.text
    assert client.get(IMPORT).status_code == 403
    assert post(client, IMPORT, intent="preview", body=CSV, format="csv").status_code == 403
    assert post(client, IMPORT, **form).status_code == 403
    assert not stored(auth)


def test_demo_and_new_app_instance_refuse_prior_receipt(admin):
    client, auth = admin
    form = preview(client)
    settings = Settings(database_path=auth.db.path)
    with TestClient(create_app(settings, _concept=True), base_url=ORIGIN) as demo:
        assert demo.get(IMPORT).status_code == 403
    with TestClient(create_app(settings), base_url=ORIGIN) as restarted:
        restarted.cookies.update(client.cookies)
        assert post(restarted, IMPORT, **form).status_code == 400
    assert not stored(auth)


def test_invalid_empty_and_bounded_batches_are_nonmutating(admin):
    client, auth = admin
    for body, format in (
        (CSV + "1,3300999,Duplicate,1", "csv"),
        (CSV + "1,3300998,Negative,-5", "csv"),
        (CSV, "xml"),
        (
            "schema_version,appid,name\n" + "".join(f"1,{i},{'~' * 250}\n" for i in range(20, 41)),
            "csv",
        ),
        (r'{"schema_version":1,"games":[{"appid":1,"name":"\ud800"}]}', "json"),
        ("schema_version,appid\n" + "".join(f"1,{i}\n" for i in range(1, 102)), "csv"),
        ("schema_version,appid\n1,3300999\n" + "\n" * 2500, "csv"),
    ):
        response = post(client, IMPORT, body=body, format=format, intent="preview")
        assert response.status_code == 400 and "North" not in response.text
    empty = post(client, IMPORT, body="schema_version,appid\n", format="csv", intent="preview")
    assert empty.status_code == 200 and "No games to import" in empty.text
    assert 'name="receipt"' not in empty.text and 'value="commit"' not in empty.text
    assert not stored(auth)
    batch = "schema_version,appid\n" + "".join(f"1,{i}\n" for i in range(1, 101))
    assert post(client, IMPORT, **preview(client, body=batch)).status_code == 200
    assert stored(auth) == [(1, "manual:v1", "complete", 100)]


def test_partial_conflict_keeps_personal_edits_and_omitted_games(admin):
    client, auth = admin
    # Both observations follow the fixture's original playtime, at exactly the same time.
    client.cookies.clear()
    auth.clock = lambda: 1_800_000_000.0
    login(client)
    token = client.cookies["sc_session"]
    backlog = Backlog(Store(auth.db), auth)
    backlog.edit(
        token, 1, 3000000, 0, {"tags": ["evening"], "status": "in-progress", "note": "Local edit"}
    )
    for index, minutes in enumerate((33, 66)):
        body = json.dumps(
            {"schema_version": 1, "games": [{"appid": 3000000, "total_minutes": minutes}]}
        )
        response = post(client, IMPORT, **preview(client, IMPORT, body, "json"))
        assert response.status_code == 200
        assert ("conflicted" in response.text) == bool(index)
    assert sorted(row[2] for row in stored(auth)) == ["complete", "partial"]
    with auth.db.transaction() as c:
        assert c.execute("SELECT count(*) FROM library WHERE profile_id=1").fetchone()[0] == 12
        assert tuple(
            c.execute(
                "SELECT total_minutes,recent_minutes FROM library "
                "WHERE profile_id=1 AND appid=3000000"
            ).fetchone()
        ) == (33, 120)
        row = personal(c, 1, 3000000)
        assert row["tags"] == ["evening"] and row["status"] == "in-progress"
        assert row["note"] == "Local edit"


def test_preview_floors_microseconds_even_when_float_product_rounds_up(browser):
    client, auth = browser
    now = 1_798_069_800.0000489
    assert int(now * 1_000_000) / 1_000_000 > now
    auth.clock = lambda: now
    login(client)
    receipt = preview(client)
    assert receipt["stamp"] == "1798069800000048"
    assert post(client, IMPORT, **receipt).status_code == 200
    auth.clock = lambda: now - 0.001
    assert post(client, IMPORT, **receipt).status_code == 400
