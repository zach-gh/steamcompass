import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from steamcompass.database import APPLICATION_ID, Database, DatabaseError, DatabaseState
from steamcompass.engine_models import Outcome, Scope
from steamcompass.imports import commit, parse_import, preview
from steamcompass.migrations import MIGRATIONS
from steamcompass.records import Consent, ValidationError
from steamcompass.snapshots import Snapshots
from steamcompass.steam import normalize
from tests.engine_support import body, build


def test_released_v1_upgrade_uncertainty_and_immutable_checksum(tmp_path):
    # Frozen released schema, direct SQLite construction: no tested migration runner.
    fixture = json.loads((Path(__file__).parent / "fixtures/phase1b-schema.json").read_text())
    assert MIGRATIONS[0].checksum == fixture["checksum"]
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as c:
        c.execute(f"PRAGMA application_id={APPLICATION_ID}")
        c.execute("PRAGMA user_version=1")
        c.execute(fixture["history"])
        for statement in fixture["statements"]:
            c.execute(statement)
        c.execute("INSERT INTO schema_history VALUES (1,?,'2026-01-01')", (fixture["checksum"],))
        c.execute("INSERT INTO app_users VALUES (1,'synthetic','standard',1)")
        c.execute("INSERT INTO steam_profiles VALUES (1,'10001')")
        c.execute("INSERT INTO profile_assignments VALUES (1,1)")
        c.execute(
            "INSERT INTO profile_consent VALUES (1,'steam.library','granted',"
            "'2026-01-01T00:00:00+00:00','v1','synthetic owner')"
        )
        c.execute(
            "INSERT INTO games VALUES (1,'Synthetic',NULL,'synthetic','2026-01-01T00:00:00+00:00')"
        )
        c.execute(
            "INSERT INTO library(profile_id,appid,total_minutes,linux_minutes,source,"
            "observed_at,snapshot_reference) VALUES (1,1,0,8,'synthetic',"
            "'2026-01-01T00:00:00+00:00','old')"
        )
        c.execute("INSERT INTO annotations VALUES (1,1,'synthetic note')")
    db = Database(path)
    assert db.status() == DatabaseState.OUTDATED
    broken = replace(
        MIGRATIONS[1],
        statements=(*MIGRATIONS[1].statements, "INSERT INTO missing_synthetic_table VALUES (1)"),
    )
    with pytest.raises(DatabaseError):
        db._migrate((MIGRATIONS[0], broken))
    assert db.status() == DatabaseState.OUTDATED
    with sqlite3.connect(path) as c:
        assert (
            c.execute("SELECT count(*) FROM sqlite_schema WHERE name='game_evidence'").fetchone()[0]
            == 0
        )
        assert c.execute("SELECT note FROM annotations").fetchone()[0] == "synthetic note"
    db.migrate()
    assert db.status() == DatabaseState.INITIALIZED
    with db.transaction() as c:
        assert c.execute("SELECT note FROM annotations").fetchone()[0] == "synthetic note"
        assert c.execute("SELECT count(*) FROM profile_assignments").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM profile_consent").fetchone()[0] == 1
        row = c.execute(
            "SELECT observed,uncertain FROM library_evidence WHERE field='linux_minutes'"
        ).fetchone()
        assert tuple(row) == (None, 1)
        assert c.execute("SELECT total_minutes FROM library").fetchone()[0] == 0


@pytest.mark.parametrize("stage", ["metadata", "membership", "complete"])
def test_atomic_snapshot_failure(tmp_path, stage):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    result = normalize(body(), Scope(), clock())

    def fail(checkpoint):
        if checkpoint == stage:
            raise RuntimeError("synthetic fault")

    with pytest.raises(RuntimeError):
        Snapshots(store).apply(actor, profile.id, result, _checkpoint=fail)
    assert store.personal(actor).count(profile.id) == 0
    assert host.game(1) is None
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM memberships").fetchone()[0] == 0


def test_freshness_zero_conflict_and_out_of_order(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    service = Snapshots(store)
    original = normalize(body(), Scope(), clock())
    service.apply(actor, profile.id, original)
    store.personal(actor).annotate(profile.id, 1, "synthetic local note")
    initial = service.evidence(actor, profile.id, 1)
    clock.advance(10)
    newer = normalize(body([{"appid": 1, "playtime_forever": 0}]), Scope(), clock())
    service.apply(actor, profile.id, newer)
    item = store.personal(actor).library(profile.id)[0]
    assert item.observation.total_minutes == 0
    assert item.observation.linux_minutes == 8
    assert store.personal(actor).game(profile.id, 1).name == "Synthetic one"
    assert host.game(1).name is None
    evidence = service.evidence(actor, profile.id, 1)
    linux = next(row for row in evidence["library"] if row["field"] == "linux_minutes")
    assert linux == next(row for row in initial["library"] if row["field"] == "linux_minutes")
    assert (
        next(row for row in evidence["game"] if row["field"] == "name")["observed"]
        == original.observed
    )
    service.apply(
        actor,
        profile.id,
        normalize(body([{"appid": 1, "playtime_forever": 999}]), Scope(), original.observed - 5),
    )
    assert store.personal(actor).library(profile.id)[0].observation.total_minutes == 0
    conflict = normalize(body([{"appid": 1, "playtime_forever": 5}]), Scope(), clock())
    assert service.apply(actor, profile.id, conflict) == Outcome.PARTIAL
    assert store.personal(actor).library(profile.id)[0].note == "synthetic local note"
    assert store.personal(actor).library(profile.id)[0].observation.total_minutes == 0
    assert (
        next(
            row
            for row in service.evidence(actor, profile.id, 1)["library"]
            if row["field"] == "total_minutes"
        )["conflicted"]
        == 1
    )


def test_scope_comparability_no_deletion_and_recent_not_ownership(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    for requested in (Scope(include_free=True), Scope("recent")):
        host.set_consent(
            profile.id,
            Consent(
                requested.consent, "granted", "2027-01-15T08:00:00+00:00", "v1", "synthetic owner"
            ),
        )
    service = Snapshots(store)
    initial = normalize(body(), Scope(), clock())
    service.apply(actor, profile.id, initial)
    service.apply(actor, profile.id, initial)
    clock.advance(10)
    service.apply(actor, profile.id, normalize(body([], 0), Scope(include_free=True), clock()))
    with db.transaction() as c:
        assert c.execute("SELECT state FROM memberships WHERE appid=1").fetchone()[0] == "present"
    service.apply(actor, profile.id, normalize(body([{"appid": 2}], count=2), Scope(), clock()))
    with db.transaction() as c:
        assert c.execute("SELECT state FROM memberships WHERE appid=1").fetchone()[0] == "present"
    clock.advance(10)
    service.apply(actor, profile.id, normalize(body([], 0), Scope(), clock()))
    with db.transaction() as c:
        assert (
            c.execute("SELECT state FROM memberships WHERE appid=1").fetchone()[0] == "not_observed"
        )
    assert store.personal(actor).count(profile.id) == 2
    for outcome in (Outcome.INVALID, Outcome.AMBIGUOUS, Outcome.DENIED):
        with pytest.raises(ValidationError):
            service.apply(actor, profile.id, replace(initial, outcome=outcome, entries=()))
    clock.advance(10)
    service.apply(
        actor, profile.id, normalize(body([{"appid": 99}], kind="recent"), Scope("recent"), clock())
    )
    assert store.personal(actor).count(profile.id) == 2


@pytest.mark.parametrize("format", ["csv", "json"])
def test_manual_preview_commit_repeat_zero_notes_and_hostile_text(tmp_path, format):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    payload = (
        b"schema_version,appid,name,total_minutes,linux_minutes\n1,1,=synthetic(),0,\n"
        if format == "csv"
        else b'{"schema_version":1,"games":[{"appid":1,"name":"=synthetic()","total_minutes":0}]}'
    )
    result = parse_import(payload, format, clock())
    before = db.path.read_bytes()
    assert preview(store, actor, profile.id, result) == {"valid_records": 1}
    assert db.path.read_bytes() == before
    commit(store, actor, profile.id, result)
    store.personal(actor).annotate(profile.id, 1, "synthetic note")
    commit(store, actor, profile.id, result)
    item = store.personal(actor).library(profile.id)[0]
    assert (
        item.note == "synthetic note"
        and item.observation.total_minutes == 0
        and item.observation.linux_minutes is None
    )
    assert store.personal(actor).game(profile.id, 1).source == "manual"
    assert store.personal(actor).game(profile.id, 1).name == "=synthetic()"
    assert host.game(1).name is None
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 1
        assert c.execute("SELECT state FROM memberships").fetchone()[0] == "local"


@pytest.mark.parametrize(
    "format,payload",
    [
        ("json", b'{"schema_version":2,"games":[]}'),
        ("json", b"{"),
        ("json", b'{"schema_version":true,"games":[]}'),
        ("json", b'{"schema_version":1,"user_id":1,"games":[]}'),
        ("json", b'{"schema_version":1,"games":[{"appid":1},{"appid":1}]}'),
        ("json", b'{"schema_version":1,"games":[{"appid":true}]}'),
        ("json", b'{"schema_version":1,"games":[{"appid":1,"total_minutes":-1}]}'),
        ("csv", b"schema_version,appid,total_minutes\n1,1,true\n"),
        ("csv", b"schema_version,appid\n2,1\n"),
        ("csv", b"schema_version,appid\n1,1,extra\n"),
        ("csv", b"schema_version,appid,appid\n1,1,2\n"),
        ("csv", b"schema_version,appid\n1,1\n1,1\n"),
        ("csv", b"schema_version,appid\n1,-1\n"),
        ("zip", b"bad"),
    ],
)
def test_manual_invalid(format, payload):
    with pytest.raises(ValidationError):
        parse_import(payload, format, 1_800_000_000)
