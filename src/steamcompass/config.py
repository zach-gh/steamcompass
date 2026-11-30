"""Non-secret TOML settings. No provider or credential configuration."""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

MAX_CONFIG_BYTES = 65_536


class ConfigError(ValueError):
    """Safe to display: messages never contain input values, keys or paths."""


@dataclass(frozen=True)
class Settings:
    port: int = 8000
    database_path: Path | None = None

    def __post_init__(self) -> None:
        if self.database_path is not None:
            if not isinstance(self.database_path, Path) or not self.database_path.is_absolute():
                raise ConfigError("database.path must be an absolute file path")
            if "\x00" in str(self.database_path):
                raise ConfigError("database.path must be an absolute file path")
        if type(self.port) is not int or not 1024 <= self.port <= 65535:
            raise ConfigError("server.port must be an integer between 1024 and 65535")


@dataclass(frozen=True)
class LoadedConfig:
    settings: Settings
    source: str


def load_config(path: Path | None = None) -> LoadedConfig:
    """Select CLI path > STEAMCOMPASS_CONFIG > XDG config > defaults; never merge."""
    source = "explicit"
    required = True
    if path is None:
        env_path = os.environ.get("STEAMCOMPASS_CONFIG")
        if env_path is not None:
            if not env_path:
                raise ConfigError("STEAMCOMPASS_CONFIG must select a file")
            path = Path(env_path)
            source = "environment"
        else:
            root = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
            if not root.is_absolute():
                raise ConfigError("XDG_CONFIG_HOME must be absolute")
            path = root / "steamcompass" / "config.toml"
            source = "user"
            required = False
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_CONFIG_BYTES + 1)
    except FileNotFoundError:
        if required:
            raise ConfigError("selected configuration file is missing") from None
        return LoadedConfig(Settings(), "defaults")
    except (OSError, ValueError):
        raise ConfigError("configuration file cannot be read") from None
    if len(raw) > MAX_CONFIG_BYTES:
        raise ConfigError("configuration file exceeds 64 KiB")
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        raise ConfigError("configuration must be valid UTF-8 TOML") from None
    if set(data) - {"server", "database"}:
        raise ConfigError(
            "unsupported configuration field; only [server] and [database] are supported"
        )
    server = data.get("server", {})
    if not isinstance(server, dict) or set(server) - {"port"}:
        raise ConfigError("server must be a table containing only port")
    database = data.get("database", {})
    if not isinstance(database, dict) or set(database) - {"path"}:
        raise ConfigError("database must be a table containing only path")
    value = database.get("path")
    if value is not None and (not isinstance(value, str) or not value):
        raise ConfigError("database.path must be an absolute file path")
    selected = Path(value) if value is not None else None
    return LoadedConfig(Settings(port=server.get("port", 8000), database_path=selected), source)


def database_path(settings: Settings, override: Path | None = None) -> Path:
    """Resolve without I/O. Explicit paths override TOML, then XDG data default."""
    selected = override if override is not None else settings.database_path
    if selected is not None:
        Settings(database_path=selected)
        return selected
    root = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    if not root.is_absolute():
        raise ConfigError("XDG_DATA_HOME must be absolute")
    return root / "steamcompass" / "steamcompass.sqlite3"
