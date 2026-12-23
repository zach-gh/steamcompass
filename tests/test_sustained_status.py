"""Current schema without its required controls cannot pass preflight or upgrade."""

import pytest

from steamcompass.cli import main
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.migrations import MIGRATIONS


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM auth_state",
        "DELETE FROM operation_state",
        "DELETE FROM maintenance_schedules WHERE kind='backup'",
        "DELETE FROM maintenance_schedules WHERE kind='retention'",
    ],
)
def test_missing_controls_refuse_normal_use_without_traceback(tmp_path, capsys, statement):
    db = Database(tmp_path / "private-fixture.sqlite3")
    db.initialize()
    config = tmp_path / "fixture.toml"
    config.write_text(f'[database]\npath="{db.path}"')
    with db.transaction(write=True) as c:
        c.execute(statement)
    original = db.path.read_bytes()
    assert db.status() == DatabaseState.INVALID
    for command in (["status"], ["db", "status"]):
        assert main(["--config", str(config), *command]) == 3
        result = capsys.readouterr()
        assert "Preserve the original" in result.out
        assert "private-fixture" not in result.out + result.err
    with pytest.raises(DatabaseError), db.transaction(write=True):
        pytest.fail("invalid controls accepted")
    with pytest.raises(DatabaseError):
        db.migrate()
    assert db.path.read_bytes() == original


def test_upgrade_preflight_preserves_original_if_required_controls_missing(tmp_path, capsys):
    db = Database(tmp_path / "upgrade.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:20], fresh=True)
    args = ["db", "--path", str(db.path), "status"]
    assert main(args) == 3
    assert "before db migrate" in capsys.readouterr().out
    with db._connection() as c:
        c.execute("DELETE FROM operation_state")
    before = db.path.read_bytes()
    with pytest.raises(DatabaseError):
        db.migrate()
    assert db.path.read_bytes() == before


def test_maintenance_and_failure_guidance(tmp_path, capsys):
    db = Database(tmp_path / "fixture.sqlite3")
    db.initialize()
    config = tmp_path / "fixture.toml"
    config.write_text(f'[database]\npath="{db.path}"')
    with db.transaction(write=True) as c:
        c.execute("UPDATE operation_state SET maintenance=1")
        c.execute("UPDATE maintenance_schedules SET outcome='failed' WHERE kind='backup'")
    assert main(["--config", str(config), "status"]) == 0
    out = capsys.readouterr().out
    assert "maintenance status" in out and "Keep prior copies" in out


def test_status_bad_data_location_is_a_redacted_configuration_error(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", "private-relative")
    config = tmp_path / "blank.toml"
    config.write_text("")
    assert main(["--config", str(config), "status"]) == 2
    result = capsys.readouterr()
    assert "XDG_DATA_HOME" in result.err and "private-relative" not in result.out + result.err


def test_status_does_not_echo_unknown_schedule_text(tmp_path, capsys):
    db = Database(tmp_path / "fixture.sqlite3")
    db.initialize()
    config = tmp_path / "fixture.toml"
    config.write_text(f'[database]\npath="{db.path}"')
    with db.transaction(write=True) as c:
        c.execute("UPDATE maintenance_schedules SET outcome='synthetic-extra-message'")
    assert main(["--config", str(config), "status"]) == 0
    result = capsys.readouterr()
    assert "unknown" in result.out and "synthetic-extra-message" not in result.out + result.err
