"""Multi-request file previews and atomic application, with invented libraries only."""

import base64
import math
import sqlite3

import pytest
from fastapi.testclient import TestClient

from steamcompass.backlog import Backlog, personal
from steamcompass.config import Settings
from steamcompass.file_import import CHUNK, MAX_FILE
from steamcompass.repository import Store
from steamcompass.snapshots import Snapshots
from steamcompass.stewardship import Stewardship
from steamcompass.web import create_app
from tests.test_browser_library_import import stored
from tests.test_web_security import ORIGIN, SECRET, login, post
from tests.test_web_security import browser as browser
from tools.measure_offline import preview, step

PATH = "/library/import/file?profile=2"
HEADER = b"schema_version,appid,name,total_minutes\n"
DATA = HEADER + b"1,7000000,Lighthouse,50\n1,7000001,Cosmos,100\n"


@pytest.fixture
def admin(browser):
    client, auth = browser
    login(client)
    return client, auth


def apply(client, key, choice="keep", pid=2):
    return step(client, pid, "commit", draft=key, resolve=choice, confirm="yes")["processed"]


def test_multichunk_review_repeat_and_personal_edits(admin):
    client, auth = admin
    data = HEADER + b"".join(f"1,{7000000 + i},Title {i},{i}\n".encode() for i in range(1000))
    key, review = preview(client, 2, data)
    assert not stored(auth) and review["counts"]["added"] == 1000
    assert apply(client, key) == apply(client, key) == 1000
    assert preview(client, 2, data)[1]["counts"]["unchanged"] == 1000
    assert stored(auth) == [(2, "manual:v1", "complete", 1000)]
    key, review = preview(client, 2, data.replace(b"Title 0,0", b"New Title,120"))
    assert review["counts"]["updated"] == 1 and review["counts"]["unchanged"] == 999
    token = client.cookies["sc_session"]
    values = {
        "priority": 3,
        "tags": ["portable"],
        "excluded": True,
        "status": "in-progress",
        "session_minutes": 30,
        "note": "A private edit",
    }
    Backlog(Store(auth.db), auth).edit(token, 2, 7000000, 0, values)
    assert apply(client, key) == 1
    with auth.db.transaction() as c:
        item = personal(c, 2, 7000000)
        assert all(item[k] == v for k, v in values.items())
        assert c.execute("SELECT count(*) FROM library WHERE profile_id=2").fetchone()[0] == 1000
        assert c.execute("SELECT count(*) FROM library WHERE profile_id=1").fetchone()[0] == 12


@pytest.mark.parametrize("choice,processed,minutes", [("keep", 2, 50), ("replace", 3, 4)])
def test_conflict_resolution_preserves_omissions_and_scopes(admin, choice, processed, minutes):
    client, auth = admin
    apply(client, preview(client, 2, DATA)[0])
    apply(client, preview(client, 1, DATA)[0], pid=1)
    key, review = preview(
        client, 2, DATA.replace(b"50", b"4").replace(b"100", b"101") + b"1,7000009,New,0\n"
    )
    assert review["counts"] == dict(
        added=1, updated=1, unchanged=0, conflicts=1, rejected=0, duplicates=0
    )
    assert review["lower"] == 1 and "50 → 4" in review["rows"][0][-1]
    assert apply(client, key, choice) == processed
    with auth.db.transaction() as c:
        assert [
            r[0]
            for r in c.execute(
                "SELECT total_minutes FROM library WHERE appid=7000000 ORDER BY profile_id"
            )
        ] == [50, minutes]
    key, review = preview(
        client, 2, b'{"schema_version":1,"games":[{"appid":7000001,"name":"Nova"}]}', "json"
    )
    assert apply(client, key) == 1
    with auth.db.transaction() as c:
        assert [
            r[0]
            for r in c.execute(
                "SELECT total_minutes FROM library WHERE profile_id=2 ORDER BY appid"
            )
        ] == [minutes, 101, 0]


def test_existing_observation_still_needs_local_membership(admin):
    client, auth = admin
    data = b"schema_version,appid\n1,3000000\n"
    key, report = preview(client, 1, data)
    assert report["counts"]["updated"] == 1
    assert report["rows"][0][2] == "Signal Frontier"
    assert "local membership" in report["rows"][0][3]
    assert apply(client, key, pid=1) == 1
    assert preview(client, 1, data)[1]["counts"]["unchanged"] == 1


def test_preview_detects_equal_writer_precision(admin):
    client, auth = admin
    t = float(int(auth.clock()) + 1)
    auth.clock = lambda: t
    apply(client, preview(client, 2, DATA)[0])
    auth.clock = lambda: math.nextafter(t, math.inf)
    key, review = preview(client, 2, DATA.replace(b"50", b"60"))
    assert review["counts"]["conflicts"] == 1 and not review["lower"]
    assert "Protected" in review["rows"][0][-1]
    assert (
        post(client, PATH, intent="commit", confirm="yes", resolve="replace", draft=key).status_code
        == 409
    )
    assert len(stored(auth)) == 1


@pytest.mark.parametrize(
    "fmt,data",
    [
        ("csv", DATA + b"1,7000001,Again,0\n1,7000002,PrivateRejected,-1\n1,5,Bad width\n"),
        (
            "json",
            b'{"schema_version":1,"games":[{"appid":2},{"appid":2},'
            b'{"appid":false,"name":"PrivateRejected"},{"appid":9,"name":"\\ud800"}]}',
        ),
    ],
)
def test_invalid_records_and_duplicates_block_entire_file(admin, fmt, data):
    client, auth = admin
    key, review = preview(client, 2, data, fmt)
    assert review["counts"]["duplicates"] == 1 and review["counts"]["rejected"] == 2
    assert len(review["issues"]) == 3 and "PrivateRejected" not in str(review)
    assert (
        post(client, PATH, intent="commit", confirm="yes", resolve="replace", draft=key).status_code
        == 409
    )
    assert not stored(auth)


def test_cancel_incomplete_restart_and_expiry(admin):
    client, auth = admin
    key = step(client, 2, "begin", size=CHUNK + 1, format="csv")["draft"]
    part = base64.urlsafe_b64encode(b"a" * CHUNK).decode()
    assert post(client, PATH, intent="append", draft=key, offset=1, data=part).status_code == 400
    step(client, 2, "append", draft=key, offset=0, data=part)
    assert post(client, PATH, intent="append", draft=key, offset=0, data=part).status_code == 400
    assert post(client, PATH, intent="preview", draft=key).status_code == 400
    step(client, 2, "cancel", draft=key)
    assert post(client, PATH, intent="preview", draft=key).status_code == 409
    key = preview(client, 2, DATA)[0]
    with TestClient(create_app(Settings(database_path=auth.db.path)), base_url=ORIGIN) as other:
        other.cookies.update(client.cookies)
        assert (
            post(other, PATH, intent="commit", draft=key, confirm="yes", resolve="keep").status_code
            == 409
        )
    stamp = auth.clock()
    auth.clock = lambda: stamp + 601
    auth.reauthenticate(client.cookies["sc_session"], SECRET, "synthetic")
    assert (
        post(client, PATH, intent="commit", draft=key, confirm="yes", resolve="keep").status_code
        == 409
    )
    assert not stored(auth)


def test_file_scope_csrf_consent_and_explicit_confirmation(admin):
    client, auth = admin
    key = preview(client, 2, DATA)[0]
    fields = dict(draft=key, intent="commit", resolve="keep", confirm="yes")
    assert post(client, PATH, **fields, csrf="bad").status_code == 403
    assert post(client, PATH + "&profile=1", **fields).status_code == 403
    assert post(client, PATH[:-1] + "1", **fields).status_code == 409
    assert post(client, PATH, **(fields | {"confirm": "no"})).status_code == 400
    token = client.cookies["sc_session"]
    service = Stewardship(Store(auth.db), auth)
    service.consent(token, 2, "local.profile", False, False)
    assert post(client, PATH, **fields).status_code == 403
    service.consent(token, 2, "local.profile", True, True)
    assert post(client, PATH, **fields).status_code == 409
    assert not stored(auth)


def test_limits_and_standard_user_rejection(admin):
    client, auth = admin
    for size in (0, -1, MAX_FILE + 1):
        assert post(client, PATH, intent="begin", size=size, format="csv").status_code == 400
    assert post(client, PATH, intent="append", data="x" * 16384).status_code == 413
    token = client.cookies["sc_session"]
    auth.activate(auth.invite(token, "reader", "standard"), SECRET, "synthetic")
    auth.assign(token, 2, 2, True)
    client.cookies.clear()
    client.get("/login")
    assert post(client, "/login", username="reader", password=SECRET).status_code == 303
    assert post(client, PATH, intent="begin", size=1, format="csv").status_code == 403
    assert not stored(auth)


def test_changed_library_at_write_boundary_requires_fresh_preview(admin, monkeypatch):
    client, auth = admin
    key = preview(client, 2, DATA)[0]
    original = Snapshots.apply

    def interleave(self, actor, pid, result, **kwargs):
        from steamcompass.imports import parse_import

        original(self, actor, pid, parse_import(DATA.replace(b"50", b"91"), "csv", auth.clock()))
        return original(self, actor, pid, result, **kwargs)

    monkeypatch.setattr(Snapshots, "apply", interleave)
    response = post(client, PATH, intent="commit", draft=key, confirm="yes", resolve="replace")
    assert response.status_code == 409 and response.json() == {"error": "changed"}
    with auth.db.transaction() as c:
        assert (
            c.execute("SELECT total_minutes FROM library WHERE appid=7000000").fetchone()[0] == 91
        )


@pytest.mark.parametrize("stage", ["metadata", "membership", "complete"])
def test_interrupted_import_rolls_back_and_can_retry(admin, monkeypatch, stage):
    client, auth = admin
    key = preview(client, 2, DATA)[0]
    original = Snapshots.apply

    def interrupt(point):
        if point == stage:
            raise sqlite3.OperationalError("simulated disk full")

    with monkeypatch.context() as patch:
        patch.setattr(
            Snapshots, "apply", lambda *a, **kw: original(*a, **kw, _checkpoint=interrupt)
        )
        response = post(client, PATH, intent="commit", draft=key, confirm="yes", resolve="keep")
        assert response.status_code == 503
    assert not stored(auth)
    with auth.db.transaction() as c:
        assert not c.execute("SELECT 1 FROM games WHERE appid=7000000").fetchone()
        assert not c.execute("SELECT 1 FROM library WHERE profile_id=2").fetchone()
    assert apply(client, key) == 2 and len(stored(auth)) == 1


def test_bulk_interruption_after_first_update_rolls_back(admin, monkeypatch):
    client, auth = admin
    selected = [(3000000, 0), (3000001, 0)]
    backlog = Backlog(Store(auth.db), auth)
    token = client.cookies["sc_session"]
    now = auth.clock()
    calls = iter([now, now])

    def interrupted():
        try:
            return next(calls)
        except StopIteration:
            raise InterruptedError() from None

    with monkeypatch.context() as patch:
        patch.setattr(auth, "clock", interrupted)
        from steamcompass.database import DatabaseError

        with pytest.raises(DatabaseError):
            backlog.bulk(token, 1, selected, {"status": "completed"})
    with auth.db.transaction() as c:
        assert not c.execute("SELECT 1 FROM backlog").fetchone()
    backlog.bulk(token, 1, selected, {"status": "completed"})
    with auth.db.transaction() as c:
        assert c.execute("SELECT count(*) FROM backlog WHERE status='completed'").fetchone()[0] == 2


def test_service_shutdown_discards_drafts_even_if_app_object_reused(admin):
    client, auth = admin
    app = create_app(Settings(database_path=auth.db.path))
    with TestClient(app, base_url=ORIGIN) as first:
        first.cookies.update(client.cookies)
        key, _ = preview(first, 2, DATA)
    with TestClient(app, base_url=ORIGIN) as restarted:
        restarted.cookies.update(client.cookies)
        response = post(restarted, PATH, intent="commit", draft=key, resolve="keep", confirm="yes")
        assert response.status_code == 409
    assert not stored(auth)
