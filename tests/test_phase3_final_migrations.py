"""Preserve reviewed v1-v15; scope legacy rows conservatively at a new migration boundary."""

import json
from pathlib import Path

import pytest

from steamcompass.database import Database, DatabaseError
from steamcompass.migrations import MIGRATIONS, Migration


def test_v15_integrity_legacy_summary_and_atomic_v16_upgrade(tmp_path):
    frozen = json.loads(
        (Path(__file__).parent / "fixtures/phase3-bounded-migrations.json").read_text()
    )
    assert {str(m.version): m.checksum for m in MIGRATIONS[:15]} == frozen
    db = Database(tmp_path / "upgrade.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:15], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
        c.execute("INSERT INTO wishlist(profile_id,appid,note,changed) VALUES(1,220,'preserved',1)")
        c.execute("INSERT INTO wishlist_local_lows VALUES(1,220,1,'legacy-scope',100,'USD',1,1)")
    broken = Migration(16, (*MIGRATIONS[15].statements, "SELECT invented_failure()"))
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:15], broken))
    with db._connection() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 15
        assert (
            c.execute("SELECT 1 FROM sqlite_schema WHERE name='tracking_periods'").fetchone()
            is None
        )
    db.migrate()
    with db.transaction() as c:
        assert c.execute("SELECT note FROM wishlist").fetchone()[0] == "preserved"
        assert c.execute("SELECT minor FROM wishlist_local_lows").fetchone()[0] == 100
        period = c.execute("SELECT started,origin FROM tracking_periods").fetchone()
        assert period["started"] > 1 and period["origin"] == "migration-boundary"
        assert c.execute("SELECT count(*) FROM tracking_lows").fetchone()[0] == 0
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
