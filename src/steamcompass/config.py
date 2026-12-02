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
    steam_enabled: bool = False
    owned_hours: int = 12
    recent_hours: int = 12
    credential_directory: Path | None = None
    steam_key_file: Path | None = None
    itad_key_file: Path | None = None
    ntfy_token_file: Path | None = None

    def __post_init__(self) -> None:
        if type(self.steam_enabled) is not bool:
            raise ConfigError("steam.enabled must be a boolean")
        for cadence in (self.owned_hours, self.recent_hours):
            if type(cadence) is not int or not 1 <= cadence <= 168:
                raise ConfigError("Steam cadences must be integer hours between 1 and 168")
        if self.database_path is not None:
            if not isinstance(self.database_path, Path) or not self.database_path.is_absolute():
                raise ConfigError("database.path must be an absolute file path")
            if "\x00" in str(self.database_path):
                raise ConfigError("database.path must be an absolute file path")
        for path in (
            self.credential_directory,
            self.steam_key_file,
            self.itad_key_file,
            self.ntfy_token_file,
        ):
            if path is not None and (
                not isinstance(path, Path)
                or not path.is_absolute()
                or ".." in path.parts
                or "\x00" in str(path)
            ):
                raise ConfigError("credential references must be absolute protected paths")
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
    if set(data) - {"server", "database", "steam", "credentials"}:
        raise ConfigError("unsupported configuration field; unsupported section")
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
    steam = data.get("steam", {})
    if not isinstance(steam, dict) or set(steam) - {"enabled", "owned_hours", "recent_hours"}:
        raise ConfigError("unsupported Steam configuration")
    credentials = data.get("credentials", {})
    if not isinstance(credentials, dict) or set(credentials) - {
        "directory",
        "steam_key_file",
        "itad_key_file",
        "ntfy_token_file",
    }:
        raise ConfigError("unsupported credential reference configuration")
    references = {}
    for k, v in credentials.items():
        if not isinstance(v, str) or not v:
            raise ConfigError("invalid protected credential reference")
        references["credential_directory" if k == "directory" else k] = Path(v)
    return LoadedConfig(
        Settings(
            port=server.get("port", 8000),
            database_path=selected,
            steam_enabled=steam.get("enabled", False),
            owned_hours=steam.get("owned_hours", 12),
            recent_hours=steam.get("recent_hours", 12),
            **references,
        ),
        source,
    )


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
