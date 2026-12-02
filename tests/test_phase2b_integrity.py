"""Immutable release history, v5 upgrade, cache isolation and revocation fences."""

import json
import sqlite3
from pathlib import Path

import pytest

from steamcompass.community import cache_path, import_archive
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.enrichment import PublicObservation
from steamcompass.library import Browse, browse_data, detail_data, save_note
from steamcompass.migrations import MIGRATIONS, Migration
from tests import test_phase2b_library as library_cases
from tests.test_phase2b_community import archive, report


@pytest.fixture
def ready(tmp_path):
    return library_cases.ready.__wrapped__(tmp_path)


def test_released_checksums_unchanged_and_v5_upgrade(tmp_path):
    released = json.loads((Path(__file__).parent / "fixtures/phase2a-migrations.json").read_text())
    assert {str(m.version): m.checksum for m in MIGRATIONS[:5]} == released
    db = Database(tmp_path / "upgrade.sqlite3")
    # Construct supported v5 through the released migration sequence, never edit its DDL.
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:5], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO app_users VALUES(1,'synthetic','standard',1)")
        c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
        c.execute("INSERT INTO games VALUES(1,NULL,NULL,'identity','1970-01-01T00:00:00+00:00')")
        c.execute(
            "INSERT INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
            "VALUES(1,1,'manual','2026-11-30T12:00:00+00:00','synthetic')"
        )
        c.execute("INSERT INTO annotations VALUES(1,1,'preserved')")
    assert db.status() == DatabaseState.OUTDATED
    db.migrate()
    db.migrate()
    with db.transaction() as c:
        assert c.execute("SELECT note FROM annotations").fetchone()[0] == "preserved"
        assert c.execute("SELECT total_minutes FROM library").fetchone()[0] is None
        assert c.execute("SELECT count(*) FROM public_fields").fetchone()[0] == 0
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []


def test_failed_v6_upgrade_atomic_and_restart(tmp_path):
    db = Database(tmp_path / "rollback.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:5], fresh=True)
    broken = Migration(6, (*MIGRATIONS[5].statements, "SELECT synthetic_nonexistent()"))
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:5], broken))
    with sqlite3.connect(db.path) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 5
        assert (
            c.execute("SELECT count(*) FROM sqlite_schema WHERE name='public_fields'").fetchone()[0]
            == 0
        )
    Database(db.path).migrate()
    assert db.status() == DatabaseState.INITIALIZED


def test_cache_filter_scoping_and_independent_evidence(ready, tmp_path):
    db, store, auth, token, _ = ready
    path, pinned = archive(
        tmp_path, [dict(report(), appid=3000000, timestamp=1796000000 + i) for i in range(3)]
    )
    import_archive(path, cache_path(db.path), pinned)
    # Timestamp is recent relative to fixed browser evidence time.
    auth.clock = lambda: 1796100000.0
    with db.transaction(write=True) as c:
        c.execute("UPDATE sessions SET activity=1796100000,expires=1796200000")
    result = browse_data(store, auth, token, "1", Browse(filters={"community": "compatible"}))
    assert result["count"] == 1 and result["games"][0]["appid"] == 3000000
    detail = detail_data(store, auth, token, "1", 3000000, Browse())
    assert detail["g"]["deck"] == "verified" and detail["community"]["total"] == 3
    assert (
        browse_data(store, auth, token, "2", Browse(filters={"community": "compatible"}))["count"]
        == 0
    )
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"community": "unknown"}))["count"]
        == 11
    )


def test_mutable_inputs_frozen_and_notes_recheck_session(ready):
    db, store, auth, token, _ = ready
    fields = {"native_linux": False}
    observation = PublicObservation(3000000, fields, 1000)
    fields["unsafe_column"] = True
    assert "unsafe_column" not in observation.fields
    filters = {"native_linux": "yes"}
    b = Browse(filters=filters)
    filters["native_linux"] = "no"
    assert b.filters["native_linux"] == "yes"
    auth.logout(token)
    from steamcompass.auth import SessionRequired

    with pytest.raises(SessionRequired):
        save_note(store, auth, token, 1, 3000000, "must not commit")
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM annotations").fetchone()[0] == 0


def test_overview_exact_scopes_partial_conflict_and_replay(ready):
    from steamcompass.dashboard import overview_data
    from steamcompass.engine_models import Scope
    from steamcompass.records import Consent
    from steamcompass.snapshots import Snapshots
    from steamcompass.steam import normalize
    from tests.engine_support import body

    db, store, auth, token, _ = ready
    actor = store.trusted_actor(1)
    first, second = Scope(), Scope(include_free=True)
    for scope in (first, second):
        store.host_operator().set_consent(
            1,
            Consent(
                scope.consent, "granted", "2026-11-30T12:00:00+00:00", "synthetic", "confirmed"
            ),
        )
    snapshots = Snapshots(store)
    old = normalize(body([{"appid": 3000000}], 1), first, 1000.0)
    snapshots.apply(actor, 1, old)
    snapshots.apply(actor, 1, normalize(body([{"appid": 3000001}], 2), first, 1001.0))  # partial
    snapshots.apply(actor, 1, old)  # replay does not replace the complete barrier
    snapshots.apply(actor, 1, normalize(body([{"appid": 3000001}], 1), first, 1000.0))  # conflict
    snapshots.apply(actor, 1, normalize(body([{"appid": 3000002}], 1), second, 2000.0))
    with db.transaction(write=True) as c:
        c.execute(
            "INSERT INTO "
            "sync_health(profile_id,scope,last_attempt,last_success,outcome,last_complete) "
            "VALUES(1,?,3000,3000,'partial',1000)",
            (first.key,),
        )
        c.execute(
            "INSERT INTO "
            "sync_health(profile_id,scope,last_attempt,last_success,outcome,last_complete) "
            "VALUES(1,?,4000,4000,'complete',2000)",
            (second.key,),
        )
    data = overview_data(store, auth, token, "1")
    scopes = {r["scope"]: r for r in data["scopes"]}
    assert len(scopes) == 2
    assert scopes[first.key]["inventory_observed"] == 1000 and scopes[first.key]["conflicted"] == 1
    assert scopes[first.key]["last_success"] == 3000 and scopes[first.key]["last_complete"] == 1000
    assert (
        scopes[second.key]["inventory_observed"] == 2000 and scopes[second.key]["conflicted"] == 0
    )
    assert data["retrieval"] == "See exact provider scope below"
    assert "whole-library freshness" in data["observed"]
