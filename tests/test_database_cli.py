import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from steamcompass.cli import main
from steamcompass.config import ConfigError, Settings, database_path, load_config
from steamcompass.database import Database, DatabaseState
from steamcompass.maintenance import MaintenanceError, service_lock
from steamcompass.migrations import MIGRATIONS
from steamcompass.web import create_app


def test_path_selection_no_implicit_database(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    default = tmp_path / "data" / "steamcompass" / "steamcompass.sqlite3"
    assert database_path(Settings()) == default
    explicit = tmp_path / "explicit.sqlite3"
    configured = tmp_path / "configured.sqlite3"
    assert database_path(Settings(database_path=configured), explicit) == explicit
    assert database_path(Settings(database_path=configured)) == configured
    monkeypatch.delenv("XDG_DATA_HOME")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert database_path(Settings()) == tmp_path / ".local/share/steamcompass/steamcompass.sqlite3"
    config = tmp_path / "settings.toml"
    config.write_text(f'[database]\npath="{configured}"')
    assert load_config(config).settings.database_path == configured
    assert main(["--config", str(config), "config-check"]) == 0
    assert main(["--config", str(config), "status"]) == 0
    with TestClient(
        create_app(load_config(config).settings), base_url="http://127.0.0.1"
    ) as client:
        assert client.get("/health").json() == {"status": "ok"}
    assert not configured.exists()
    assert not default.parent.exists()


@pytest.mark.parametrize(
    "contents",
    [
        'path="relative"',
        "path=123",
        "path=true",
        'path=""',
        'api_key="synthetic"',  # pragma: allowlist secret - synthetic unsupported-key fixture
    ],
)
def test_database_config_rejection(tmp_path, contents, capsys):
    config = tmp_path / "invalid.toml"
    config.write_text("[database]\n" + contents)
    assert main(["--config", str(config), "config-check"]) == 2
    assert "synthetic" not in capsys.readouterr().err


def test_default_data_directory_invalid(monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", "relative")
    with pytest.raises(ConfigError):
        database_path(Settings())


def test_db_cli_lifecycle_and_redaction(tmp_path, capsys):
    path = tmp_path / "private-marker" / "db.sqlite3"
    prefix = ["db", "--path", str(path)]
    assert main([*prefix, "status"]) == 3
    assert "absent" in capsys.readouterr().out
    assert not path.parent.exists()
    assert main([*prefix, "migrate"]) == 3
    assert str(path) not in capsys.readouterr().err
    for command in ("init", "init", "migrate", "status"):
        assert main([*prefix, command]) == 0
        output = capsys.readouterr()
        assert "initialized" in output.out
        assert "private-marker" not in output.out + output.err
    path.write_bytes(b"invalid")
    assert main([*prefix, "status"]) == 3
    assert "invalid" in capsys.readouterr().out
    assert main([*prefix, "migrate"]) == 3
    assert str(path) not in capsys.readouterr().err
    assert main(["db", "--path", str(tmp_path), "status"]) == 3


@pytest.mark.parametrize(
    "arguments",
    [
        ["db", "synthetic-secret"],
        ["db", "--api-key", "synthetic-secret", "init"],
        ["--config"],
        ["db", "--path"],
        ["db", "init", "synthetic-secret"],
        ["--api-key", "synthetic-secret"],
    ],
)
def test_argument_errors_never_echo_values(arguments, capsys):
    with pytest.raises(SystemExit) as error:
        main(arguments)
    assert error.value.code == 2
    assert "synthetic-secret" not in capsys.readouterr().err


def test_mutation_unavailable_and_invalid_path_exit_codes(tmp_path, capsys):
    assert main(["db", "--path", str(tmp_path), "migrate"]) == 4
    assert str(tmp_path) not in capsys.readouterr().err
    assert main(["db", "--path", "synthetic-relative", "init"]) == 2
    assert "synthetic-relative" not in capsys.readouterr().err


def test_cli_requires_stopped_services_and_explicit_migration(tmp_path, capsys):
    path = tmp_path / "prior.sqlite3"
    path.touch(mode=0o600)
    db = Database(path)
    db._migrate(MIGRATIONS[:-1], fresh=True)
    prefix = ["db", "--path", str(path)]
    before = path.read_bytes()

    with service_lock(path):
        for command in ("init", "migrate"):
            assert main([*prefix, command]) == 4
            assert "stopped services" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert main([*prefix, "init"]) == 3
    assert "Database outdated" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert db.status() == DatabaseState.OUTDATED
    assert main([*prefix, "migrate"]) == 0
    assert db.status() == DatabaseState.INITIALIZED


@pytest.mark.parametrize(
    "arguments",
    [
        ["auth", "bootstrap"],
        ["auth", "recover"],
        ["sync", "recover"],
        ["sync", "tick"],
        ["import", "--operator-user", "1", "--profile", "1", "--file", "unused.json", "--commit"],
        [
            "wishlist",
            "import",
            "--operator-user",
            "1",
            "--profile",
            "1",
            "--file",
            "unused.json",
            "--commit",
        ],
    ],
)
def test_cli_writes_cannot_run_during_exclusive_maintenance(
    tmp_path, monkeypatch, capsys, arguments
):
    path = tmp_path / "db.sqlite3"
    Database(path).initialize()
    config = tmp_path / "settings.toml"
    config.write_text(f'[database]\npath = "{path}"\n')
    before = path.read_bytes()
    if arguments[0] == "auth":
        monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
        monkeypatch.setattr("builtins.input", lambda prompt: "DISPLAY")
        monkeypatch.setattr("getpass.getpass", lambda prompt: "synthetic confirmation fixture")

    with service_lock(path, exclusive=True):
        assert main(["--config", str(config), *arguments]) == 4
    output = capsys.readouterr()
    assert output.out == ""
    assert "Maintenance refused" in output.err
    assert str(path) not in output.err
    assert path.read_bytes() == before


@pytest.mark.parametrize("filesystem", ["fuse.shfs", "nfs4"])
def test_service_lock_refuses_nonlocal_database_storage(tmp_path, monkeypatch, filesystem):
    path = tmp_path / "db.sqlite3"
    read_text = Path.read_text

    def mountinfo(file, *args, **kwargs):
        if file == Path("/proc/self/mountinfo"):
            return (
                "10 1 8:2 / / rw - ext4 /dev/synthetic rw\n"
                f"11 10 0:42 / {tmp_path} rw - {filesystem} synthetic rw\n"
            )
        return read_text(file, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", mountinfo)
    with pytest.raises(MaintenanceError), service_lock(path):
        pytest.fail("nonlocal SQLite service lock accepted")
    assert not path.with_suffix(".sqlite3.service.lock").exists()
