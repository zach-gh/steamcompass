from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from steamcompass import __version__
from steamcompass.cli import main
from steamcompass.config import ConfigError, Settings, load_config
from steamcompass.web import create_app


def write_config(tmp_path, content):
    path = tmp_path / "settings.toml"
    path.write_text(content)
    return path


def test_version():
    assert __version__ == "0.1.0.dev0"


@pytest.mark.parametrize("argument", ["--help", "--version"])
def test_cli_information(argument, capsys):
    with pytest.raises(SystemExit) as result:
        main([argument])
    assert result.value.code == 0
    assert "SteamCompass" in capsys.readouterr().out


def test_defaults_and_example():
    assert load_config().settings == Settings()
    assert load_config().source == "defaults"
    example = Path(__file__).resolve().parents[1] / "examples" / "config.toml"
    assert load_config(example).settings.port == 8000


@pytest.mark.parametrize("content", ["", "[server]", "[server]\nport=8181"])
def test_valid_toml(tmp_path, content):
    assert isinstance(load_config(write_config(tmp_path, content)).settings, Settings)


@pytest.mark.parametrize(
    "content",
    [
        "[server",
        "server='value'",
        "[server]\nport=true",
        "[server]\nport=1.2",
        "[server]\nport='8000'",
        "[server]\nport=1023",
        "[server]\nport=65536",
        "[server]\nhost='0.0.0.0'",
        "api_key='SYNTHETIC_SENTINEL'",  # pragma: allowlist secret - synthetic rejection fixture
        "[SYNTHETIC_SENTINEL]\nkey='SYNTHETIC_SENTINEL'",
        "[server]\nport='SYNTHETIC_SENTINEL'",
        "bad = 'SYNTHETIC_SENTINEL'\n[",
        "x" * 65537,
    ],
)
def test_invalid_config_is_safe(tmp_path, content, capsys):
    path = write_config(tmp_path, content)
    with pytest.raises(ConfigError) as result:
        load_config(path)
    assert "SYNTHETIC_SENTINEL" not in str(result.value)
    assert main(["--config", str(path), "config-check"]) == 2
    output = capsys.readouterr().err
    assert "SYNTHETIC_SENTINEL" not in output
    assert str(path) not in output


def test_invalid_utf8(tmp_path):
    path = tmp_path / "invalid.toml"
    path.write_bytes(b"\xff")
    with pytest.raises(ConfigError, match="UTF-8"):
        load_config(path)


def test_selection_precedence(tmp_path, monkeypatch):
    user_root = tmp_path / "steamcompass"
    user_root.mkdir()
    (user_root / "config.toml").write_text("[server]\nport=8001")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert load_config().settings.port == 8001
    assert load_config().source == "user"
    env = write_config(tmp_path, "[server]\nport=8002")
    monkeypatch.setenv("STEAMCOMPASS_CONFIG", str(env))
    assert load_config().settings.port == 8002
    assert load_config().source == "environment"
    explicit = tmp_path / "explicit.toml"
    explicit.write_text("")
    assert load_config(explicit).settings.port == 8000  # select, do not merge
    assert load_config(explicit).source == "explicit"


def test_missing_and_unreadable_config(tmp_path, monkeypatch):
    missing = tmp_path / "missing.toml"
    with pytest.raises(ConfigError, match="missing"):
        load_config(missing)
    monkeypatch.setenv("STEAMCOMPASS_CONFIG", str(missing))
    with pytest.raises(ConfigError, match="missing"):
        load_config()
    with pytest.raises(ConfigError, match="cannot be read"):
        load_config(tmp_path)


@pytest.mark.parametrize(
    "name,value", [("STEAMCOMPASS_CONFIG", ""), ("XDG_CONFIG_HOME", "relative")]
)
def test_invalid_discovery_environment(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError):
        load_config()


def test_cli_success_and_redacted_status(tmp_path, capsys):
    path = write_config(tmp_path, "[server]\nport=8182")
    for command in ["config-check", "status"]:
        assert main(["--config", str(path), command]) == 0
        output = capsys.readouterr().out
        assert str(path) not in output
        assert "8182" not in output
    assert "not probed" in output


@pytest.mark.parametrize(
    "arguments", [[], ["sync"], ["--api-key", "synthetic"], ["serve", "--host", "0.0.0.0"]]
)
def test_usage_exit_codes(arguments):
    with pytest.raises(SystemExit) as result:
        main(arguments)
    assert result.value.code == 2


def test_health_only():
    with TestClient(create_app(), base_url="http://127.0.0.1:8000") as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        for path in ["/", "/docs", "/openapi.json", "/redoc"]:
            assert client.get(path).status_code == 404
        assert client.post("/health").status_code == 405
        assert client.get("/health", headers={"host": "untrusted.invalid"}).status_code == 400


def test_serve_loopback_only(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr("steamcompass.cli.uvicorn.run", lambda app, **kwargs: calls.append(kwargs))
    path = write_config(tmp_path, "[server]\nport=8181")
    assert main(["--config", str(path), "serve"]) == 0
    assert calls == [
        {
            "host": "127.0.0.1",
            "port": 8181,
            "proxy_headers": False,
            "server_header": False,
            "access_log": False,
        }
    ]


def test_home_discovery(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    root = tmp_path / ".config" / "steamcompass"
    root.mkdir(parents=True)
    (root / "config.toml").write_text("[server]\nport=8082")
    assert load_config().source == "user"
    assert load_config().settings.port == 8082
    (root / "config.toml").write_text("invalid")
    with pytest.raises(ConfigError):
        load_config()  # never silently replace invalid user settings with defaults


@pytest.mark.parametrize("port", [1024, 65535])
def test_valid_port_boundaries(port):
    assert Settings(port=port).port == port
