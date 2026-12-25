"""WISH-01 isolation, imports, stale edits, reconciliation and browser perimeter."""

import json

import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth
from steamcompass.config import Settings
from steamcompass.database import Database, DatabaseError
from steamcompass.design_demo import seed
from steamcompass.library import GameMissing
from steamcompass.migrations import MIGRATIONS, Migration
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Store
from steamcompass.web import create_app
from steamcompass.wishlist import (
    Query,
    Snapshot,
    Wishlist,
    app_id,
    apply_snapshot,
    parse_import,
    target,
)

PASSWORD = (
    "synthetic wishlist voyage only"  # pragma: allowlist secret — invented authentication fixture
)


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "wishlist.sqlite3")
    seed(db, PASSWORD)
    auth = Auth(db)
    token, csrf = auth.login("explorer", PASSWORD, "synthetic")
    store = Store(db)
    return db, store, auth, token, csrf, Wishlist(store, auth)


@pytest.mark.parametrize(
    "value",
    [
        "220",
        "https://store.steampowered.com/app/220/",
        "https://store.steampowered.com/app/220/Example/",
    ],
)
def test_official_identity(value):
    assert app_id(value) == 220


@pytest.mark.parametrize(
    "value",
    [
        "0",
        "01",
        "+220",
        "4294967296",
        "http://store.steampowered.com/app/220",
        "https://store.steampowered.com.evil/app/220",
        "https://user@store.steampowered.com/app/220/",
        "https://store.steampowered.com:443/app/220",
        "https://store.steampowered.com/app/220/?key=secret",
        "/app/220/",
        "https://store.steampowered.com/app/%32%32%30/",
    ],
)
def test_unsafe_identity(value):
    with pytest.raises(ValidationError):
        app_id(value)


@pytest.mark.parametrize("raw,amount", [("", None), ("0", 0), ("19.99", 1999), ("1.2", 120)])
def test_integer_usd(raw, amount):
    assert target(raw) == amount


@pytest.mark.parametrize("raw", ["-1", "1.001", "1e2", "NaN", " 1", "01", "1,00"])
def test_invalid_usd(raw):
    with pytest.raises(ValidationError):
        target(raw)


def test_unowned_private_identity_and_annotations(ready):
    db, store, auth, token, csrf, wishes = ready
    wishes.add(
        token,
        1,
        2999000,
        {
            "name": "Private wishlist invention",
            "note": "<script>inert</script>",
            "target_minor": 1250,
        },
    )
    assert wishes.detail(token, "1", 2999000)["owned"] is False
    assert wishes.browse(token, "1", Query())["count"] == 1
    with pytest.raises(GameMissing):
        wishes.detail(token, "2", 2999000)
    with db.transaction() as c:
        assert c.execute("SELECT 1 FROM games WHERE appid=2999000").fetchone() is None
        assert c.execute("SELECT 1 FROM profile_games WHERE appid=2999000").fetchone() is None
    row = wishes.detail(token, "1", 2999000)["w"]
    wishes.edit(token, 1, 2999000, row["revision"], {"note": "new note"})
    with pytest.raises(ValidationError):
        wishes.edit(token, 1, 2999000, row["revision"], {"note": "stale"})
    row = wishes.detail(token, "1", 2999000)["w"]
    wishes.remove(token, 1, 2999000, row["revision"])
    assert wishes.browse(token, "1", Query())["count"] == 0
    wishes.add(token, 1, 2999000, {})
    row = wishes.detail(token, "1", 2999000)["w"]
    assert row["note"] == "new note" and row["target_minor"] == 1250
    assert not row["tracking"]


def test_import_idempotent_omission_and_rejection(ready):
    db, store, auth, token, csrf, wishes = ready
    body = json.dumps(
        {"schema_version": 1, "wishlist": [{"appid": 220, "note": "keep", "target_minor": 1000}]}
    ).encode()
    rows = parse_import(body, "json")
    assert wishes.browse(token, "1", Query())["count"] == 0  # preview is read-only
    wishes.commit(token, 1, rows)
    a = wishes.detail(token, "1", 220)["w"]
    wishes.commit(token, 1, rows)
    assert wishes.detail(token, "1", 220)["w"] == a
    wishes.commit(token, 1, parse_import(b"schema_version,appid,name\n1,220,Invented\n", "csv"))
    b = wishes.detail(token, "1", 220)["w"]
    assert b["note"] == "keep" and b["target_minor"] == 1000
    wishes.commit(token, 1, ())
    assert wishes.browse(token, "1", Query())["count"] == 1
    for rows in [
        [{"appid": 620}, {"appid": 620}],
        [{"appid": 620}, {"appid": True}],
        [{"appid": 620, "currency": "JPY"}],
        [{"appid": 620, "tracking": 1}],
        [{"appid": 620, "unknown": "field"}],
    ]:
        with pytest.raises(ValidationError):
            parse_import(json.dumps({"schema_version": 1, "wishlist": rows}).encode(), "json")
    assert wishes.browse(token, "1", Query())["count"] == 1


def test_import_transaction_rollback_and_current_authority(ready):
    db, store, auth, token, csrf, wishes = ready
    rows = parse_import(b'{"schema_version":1,"wishlist":[{"appid":220},{"appid":620}]}', "json")
    original = wishes._put

    def fail(c, pid, aid, values):
        original(c, pid, aid, values)
        if aid == 620:
            raise RuntimeError("synthetic interruption")

    wishes._put = fail
    with pytest.raises(RuntimeError):
        wishes.commit(token, 1, rows)
    assert wishes.browse(token, "1", Query())["count"] == 0
    wishes._put = original
    with db.transaction(write=True) as c:
        c.execute("UPDATE sessions SET revoked=1")
    with pytest.raises(AccessDenied):
        wishes.commit(token, 1, rows)


def test_partial_filtered_failure_and_authoritative_empty(ready):
    db, store, auth, token, csrf, wishes = ready
    wishes.add(token, 1, 220, {"note": "manual", "target_minor": 999})
    with db.transaction(write=True) as c:
        apply_snapshot(
            c, 1, Snapshot(((220, 0, None), (620, None, None)), 100, "complete", authoritative=True)
        )
        apply_snapshot(c, 1, Snapshot((), 101, "private"))
        apply_snapshot(c, 1, Snapshot((), 102, "partial"))
        apply_snapshot(c, 1, Snapshot((), 103, "filtered", "shared-filtered"))
    assert wishes.browse(token, "1", Query())["count"] == 2
    with db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot((), 104, "valid_empty", authoritative=True))
    assert wishes.browse(token, "1", Query())["count"] == 1
    assert wishes.detail(token, "1", 220)["w"]["note"] == "manual"
    with pytest.raises(GameMissing):
        wishes.detail(token, "1", 620)
    with db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((620, 1, None),), 100, "partial"))
    assert wishes.browse(token, "1", Query())["count"] == 1


def test_equal_time_conflict_and_duplicate(ready):
    db, store, auth, token, csrf, wishes = ready
    with pytest.raises(ValidationError):
        Snapshot(((220, 0, None), (220, 1, None)), 100, "complete")
    with db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((220, 0, None),), 100, "complete", authoritative=True))
    with pytest.raises(ValidationError), db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot((), 100, "valid_empty", authoritative=True))
    assert wishes.browse(token, "1", Query())["count"] == 1


def test_bounded_search_sort_and_pages(ready):
    db, store, auth, token, csrf, wishes = ready
    rows = parse_import(
        json.dumps(
            {
                "schema_version": 1,
                "wishlist": [
                    {"appid": i, "name": "Invented", "tracking": i % 2 == 0} for i in range(1, 102)
                ],
            }
        ).encode(),
        "json",
    )
    wishes.commit(token, 1, rows)
    assert len(wishes.browse(token, "1", Query())["wishes"]) == 50
    assert wishes.browse(token, "1", Query(tracking="yes"))["count"] == 50
    assert wishes.browse(token, "1", Query(q="%"))["count"] == 0
    assert wishes.browse(token, "1", Query(page=3))["wishes"][0]["appid"] == 101
    for p in [{"size": "101"}, {"page": "-1"}, {"sort": "name; DELETE"}, {"tracking": "maybe"}]:
        with pytest.raises(ValidationError):
            Query.parse(p)


def test_v6_upgrade_and_migration_rollback(tmp_path):
    db = Database(tmp_path / "upgrade.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:6], fresh=True)
    with pytest.raises(DatabaseError):
        db._migrate(
            (
                *MIGRATIONS[:6],
                Migration(7, (*MIGRATIONS[6].statements, "SELECT synthetic_failure()")),
            )
        )
    with db._connection() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 6
        assert c.execute("SELECT 1 FROM sqlite_schema WHERE name='wishlist'").fetchone() is None
    db.migrate()
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM wishlist").fetchone()[0] == 0


def test_http_auth_csrf_and_escaped_private_name(ready):
    db, store, auth, token, csrf, wishes = ready
    wishes.add(token, 1, 2999000, {"name": "<script>private</script>"})
    app = create_app(Settings(database_path=db.path))
    with TestClient(app, base_url="http://127.0.0.1:8000", follow_redirects=False) as client:
        assert client.get("/wishlist").status_code == 303
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        response = client.get("/wishlist?profile=1")
        assert response.status_code == 200 and "&lt;script&gt;private" in response.text
        assert "<script>private" not in response.text
        assert client.get("/wishlist/2999000?profile=2").status_code == 404
        assert client.get("/wishlist/2999001?profile=2").status_code == 404
        assert client.post("/wishlist?profile=1", data={"appid": "620"}).status_code == 403
        assert (
            client.post(
                "/wishlist?profile=1",
                data={"appid": "620", "csrf": csrf},
                headers={"Origin": "http://127.0.0.1:8000"},
            ).status_code
            == 303
        )
        assert client.get("/wishlist/import?profile=1").status_code == 200


def test_trusted_cli_import_preview_commit_and_nonregular_rejection(ready, tmp_path, capsys):
    from steamcompass.cli import main

    db, store, auth, token, csrf, wishes = ready
    config = tmp_path / "settings.toml"
    config.write_text("[database]\npath = " + json.dumps(str(db.path)) + "\n")
    source = tmp_path / "wishlist.json"
    source.write_text('{"schema_version":1,"wishlist":[{"appid":220,"note":"invented CLI note"}]}')
    args = [
        "--config",
        str(config),
        "wishlist",
        "import",
        "--operator-user",
        "1",
        "--profile",
        "1",
        "--file",
        str(source),
    ]
    assert main(args) == 0
    assert wishes.browse(token, "1", Query())["count"] == 0
    assert main([*args, "--commit"]) == 0
    assert main([*args, "--commit"]) == 0
    assert wishes.detail(token, "1", 220)["w"]["note"] == "invented CLI note"
    source.unlink()
    source.symlink_to(config)
    assert main([*args, "--commit"]) == 2
    captured = capsys.readouterr()
    assert str(source) not in captured.out and str(config) not in captured.err


def test_equal_time_partial_source_conflicts_fail_before_mutation(ready):
    db, store, auth, token, csrf, wishes = ready
    with db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((220, 1, None),), 100, "partial"))
        apply_snapshot(c, 1, Snapshot(((220, 1, None),), 100, "partial"))
    with pytest.raises(ValidationError), db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((620, 1, None), (220, 2, None)), 100, "partial"))
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM wishlist_sources").fetchone()[0] == 1
        assert c.execute("SELECT priority FROM wishlist_sources").fetchone()[0] == 1
    with db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((220, 1, None),), 101, "complete", authoritative=True))
    with pytest.raises(ValidationError), db.transaction(write=True) as c:
        apply_snapshot(c, 1, Snapshot(((620, 1, None),), 101, "partial"))


def test_local_wishlist_excludes_pricing(ready):
    from steamcompass.wishlist import parse_notes

    db, store, auth, token, csrf, wishes = ready
    rows = parse_notes(
        b'{"schema_version":1,"wishlist":[{"appid":222,"name":"Local","note":"Private"}]}',
        "json",
    )
    wishes.commit(token, 1, rows)
    result = wishes.local_list(token, "1", Query(q="Loc"))
    assert result["wishes"] == [{"appid": 222, "display_name": "Local"}]
    row = wishes.detail(token, "1", 222)["w"]
    assert row["note"] == "Private" and not row["tracking"] and not row["alerts"]
    with pytest.raises(ValidationError):
        parse_notes(b'{"schema_version":1,"wishlist":[{"appid":222,"tracking":true}]}', "json")
    with pytest.raises(ValidationError):
        wishes.local_list(token, "1", Query(sort="price"))
