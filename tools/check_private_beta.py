"""Read-only Linux preflight for an empty, offline single-owner installation."""

import argparse
import os
import stat
from contextlib import ExitStack
from pathlib import Path

from steamcompass.config import ConfigError, Settings, load_config


def check(settings: Settings) -> None:
    db = settings.database_path
    keys = settings.credential_directory
    copies = settings.backup_directory
    if (
        settings.runtime_mode != "production"
        or settings.backend_bind != "127.0.0.1"
        or (settings.native_tls_directory is None and settings.trusted_proxy != "127.0.0.1")
        or not settings.canonical_origin
        or settings.canonical_origin.endswith(".invalid")
        or settings.storage_countries in ("", "Replace Me")
        or settings.steam_enabled
        or settings.steam_key_file
        or settings.itad_key_file
        or settings.ntfy_token_file
        or db is None
        or db.name in ("", "..")
        or keys is None
        or copies is None
    ):
        raise ConfigError("check offline production settings and declarations")

    roots = [db.parent, keys, copies]
    if settings.native_tls_directory is not None:
        roots.append(settings.native_tls_directory)
    seen: set[tuple[int, int]] = set()
    uid = os.geteuid()
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    with ExitStack() as stack:
        for root in roots:
            if not root.is_absolute() or ".." in root.parts or root == Path("/"):
                raise ConfigError("use absolute private directories")
            fd = os.open("/", flags)
            stack.callback(os.close, fd)
            for part in root.parts[1:]:
                fd = os.open(part, flags, dir_fd=fd)
                stack.callback(os.close, fd)
                info = os.fstat(fd)
                sticky = info.st_uid == 0 and info.st_mode & stat.S_ISVTX
                if info.st_uid not in (0, uid) or (info.st_mode & 0o022 and not sticky):
                    raise ConfigError("unsafe directory ancestry")
            info = os.fstat(fd)
            identity = (info.st_dev, info.st_ino)
            if (
                identity in seen
                or info.st_uid != uid
                or stat.S_IMODE(info.st_mode) != 0o700
                or os.fstatvfs(fd).f_flag & os.ST_RDONLY
                or os.listdir(fd)
            ):
                raise ConfigError("use distinct empty private writable directories")
            seen.add(identity)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        if os.geteuid() == 0:
            raise ConfigError("use the unprivileged service account")
        check(load_config(args.config).settings)
    except (ConfigError, OSError, ValueError):
        print("HOLD: check the offline configuration and empty private storage layout.")
        return 1
    print("Offline layout passed. Encryption, HTTPS, recovery and authorization remain unproven.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
