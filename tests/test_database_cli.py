from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from steamcompass.cli import main
from steamcompass.config import ConfigError, Settings, database_path, load_config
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
