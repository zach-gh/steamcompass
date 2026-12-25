"""Non-secret TOML settings. No provider or credential configuration."""

import ipaddress
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

MAX_CONFIG_BYTES = 65_536


class ConfigError(ValueError):
    """Safe to display: messages never contain input values, keys or paths."""


@dataclass(frozen=True)
class Settings:
    port: int = 8000
    database_path: Path | None = None
    steam_enabled: bool = False
    storage_countries: str = ""
    owned_hours: int = 12
    recent_hours: int = 12
    credential_directory: Path | None = None
    steam_key_file: Path | None = None
    itad_key_file: Path | None = None
    ntfy_token_file: Path | None = None
    backup_directory: Path | None = None
    backup_copies: int = 14
    runtime_mode: str = "development"
    canonical_origin: str | None = None
    trusted_proxy: str | None = None
    backend_bind: str = "127.0.0.1"
    native_tls_directory: Path | None = None

    def __post_init__(self) -> None:
        if type(self.backup_copies) is not int or not 1 <= self.backup_copies <= 365:
            raise ConfigError("backup copies must be an integer between 1 and 365")
        if self.runtime_mode not in ("development", "production"):
            raise ConfigError("unsupported runtime mode")
        if self.runtime_mode == "production" and (
            self.database_path is None or self.credential_directory is None
        ):
            raise ConfigError("production requires explicit database and protected storage")
        if self.native_tls_directory is not None:
            if (
                self.runtime_mode != "production"
                or self.canonical_origin != f"https://steamcompass.localhost:{self.port}"
                or self.backend_bind != "127.0.0.1"
                or self.trusted_proxy is not None
                or any(
                    p is not None
                    for p in (self.steam_key_file, self.itad_key_file, self.ntfy_token_file)
                )
            ):
                raise ConfigError("native TLS requires the dedicated loopback origin and vault")
        elif self.runtime_mode == "development":
            if self.canonical_origin is not None or self.trusted_proxy is not None:
                raise ConfigError("proxy settings require explicit production mode")
            if self.backend_bind != "127.0.0.1":
                raise ConfigError("development requires loopback binding")
        else:
            if not isinstance(self.canonical_origin, str):
                raise ConfigError("production requires a canonical HTTPS origin")
            try:
                origin = urlsplit(self.canonical_origin)
            except ValueError:
                raise ConfigError("invalid canonical HTTPS origin") from None
            try:
                ipaddress.ip_address(origin.netloc)
            except ValueError:
                pass
            else:
                raise ConfigError("production requires a dedicated hostname, not an address")
            if (
                len(origin.netloc) > 253
                or origin.scheme != "https"
                or not re.fullmatch(
                    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
                    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+",
                    origin.netloc,
                )
                or origin.path
                or origin.query
                or origin.fragment
                or self.canonical_origin != "https://" + origin.netloc
            ):
                raise ConfigError("production requires an exact dedicated HTTPS hostname")
            try:
                peer = ipaddress.ip_address(self.trusted_proxy or "")
                if (
                    peer.is_unspecified
                    or peer.is_multicast
                    or "%" in str(peer)
                    or str(peer) != self.trusted_proxy
                ):
                    raise ValueError
            except ValueError:
                raise ConfigError("production requires one exact trusted proxy address") from None
            if self.backend_bind not in ("127.0.0.1", "0.0.0.0"):
                raise ConfigError("unsupported backend bind")
        if not isinstance(self.storage_countries, str) or (
            self.storage_countries
            and (
                len(self.storage_countries) > 160
                or not re.fullmatch(
                    r"[A-Za-z][A-Za-z .'-]{1,54}(?:, [A-Za-z][A-Za-z .'-]{1,54})*",
                    self.storage_countries,
                )
            )
        ):
            raise ConfigError("use comma-separated storage country names")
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
            self.native_tls_directory,
            self.credential_directory,
            self.backup_directory,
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
    if set(data) - {"server", "database", "steam", "credentials", "operations"}:
        raise ConfigError("unsupported configuration field; unsupported section")
    server = data.get("server", {})
    if not isinstance(server, dict) or set(server) - {
        "port",
        "runtime_mode",
        "canonical_origin",
        "trusted_proxy",
        "backend_bind",
        "native_tls_directory",
    }:
        raise ConfigError("unsupported server configuration")
    database = data.get("database", {})
    if not isinstance(database, dict) or set(database) - {"path"}:
        raise ConfigError("database must be a table containing only path")
    value = database.get("path")
    if value is not None and (not isinstance(value, str) or not value):
        raise ConfigError("database.path must be an absolute file path")
    selected = Path(value) if value is not None else None
    steam = data.get("steam", {})
    if not isinstance(steam, dict) or set(steam) - {
        "enabled",
        "owned_hours",
        "recent_hours",
        "storage_countries",
    }:
        raise ConfigError("unsupported Steam configuration")
    credentials = data.get("credentials", {})
    if not isinstance(credentials, dict) or set(credentials) - {
        "directory",
        "steam_key_file",
        "ntfy_token_file",
    }:
        raise ConfigError("unsupported credential reference configuration")
    tls = server.get("native_tls_directory")
    if tls is not None and (not isinstance(tls, str) or not tls):
        raise ConfigError("invalid TLS directory")
    references = {}
    for k, v in credentials.items():
        if not isinstance(v, str) or not v:
            raise ConfigError("invalid protected credential reference")
        references["credential_directory" if k == "directory" else k] = Path(v)
    operations = data.get("operations", {})
    if not isinstance(operations, dict) or set(operations) - {"backup_directory", "backup_copies"}:
        raise ConfigError("unsupported operations configuration")
    backup_path = operations.get("backup_directory")
    if backup_path is not None and (not isinstance(backup_path, str) or not backup_path):
        raise ConfigError("invalid protected backup destination")
    return LoadedConfig(
        Settings(
            port=server.get("port", 8000),
            runtime_mode=server.get("runtime_mode", "development"),
            canonical_origin=server.get("canonical_origin"),
            trusted_proxy=server.get("trusted_proxy"),
            native_tls_directory=Path(tls) if tls else None,
            backend_bind=server.get("backend_bind", "127.0.0.1"),
            database_path=selected,
            backup_directory=Path(backup_path) if backup_path else None,
            backup_copies=operations.get("backup_copies", 14),
            storage_countries=steam.get("storage_countries", ""),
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
