"""Preserve all reviewed v1-v12 definitions; transactional upgrades retain private rows."""

import json
from pathlib import Path

import pytest

from steamcompass.database import Database, DatabaseError
from steamcompass.migrations import MIGRATIONS, Migration


def test_reviewed_migrations_immutable_and_v12_upgrade_rollback(tmp_path):
    released = json.loads(
        (Path(__file__).parent / "fixtures/phase3-reviewed-migrations.json").read_text()
    )
    assert {str(m.version): m.checksum for m in MIGRATIONS[:12]} == released
    db = Database(tmp_path / "upgrade.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:12], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
        c.execute("INSERT INTO wishlist(profile_id,appid,note,changed) VALUES(1,220,'preserved',1)")
    broken = Migration(13, (*MIGRATIONS[12].statements, "SELECT invented_missing_function()"))
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:12], broken))
    with db._connection() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 12
        assert (
            c.execute("SELECT 1 FROM sqlite_schema WHERE name='pricing_history'").fetchone() is None
        )
    db.migrate()
    db.migrate()
    with db.transaction() as c:
        assert c.execute("SELECT note FROM wishlist").fetchone()[0] == "preserved"
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert c.execute("SELECT count(*) FROM pricing_history").fetchone()[0] == 0
