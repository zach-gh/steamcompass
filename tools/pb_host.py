"""Offline service start guard. Fixed native paths and mount, no root or provider access."""

import os
import re
import stat
import sys
from pathlib import Path

from steamcompass.config import Settings, load_config
from steamcompass.credentials import directory, regular
from steamcompass.database import Database, DatabaseState
from steamcompass.maintenance import service_lock
from steamcompass.owner_https import reviewed_policy

ROOT = Path("/var/lib/steamcompass")
CONFIG = Path("/etc/steamcompass/beta.toml")


def require(condition):
    if not condition:
        raise ValueError()


def check_mapping(name, uuid, options, swaps, backing, resume):
    require(name == "steamcompass")
    require(re.fullmatch(r"CRYPT-LUKS2-[a-fA-F0-9]{32}-steamcompass", uuid))
    require({"nosuid", "nodev", "noexec"} <= set(options.split(",")))
    require(resume == "0:0")
    lines = swaps.splitlines()
    require(lines and lines[0].startswith("Filename"))
    for row in lines[1:]:
        device = row.split()[0]
        require(re.fullmatch(r"/dev/zram[0-9]+", device))
        require(backing(Path(device).name) == "none")


def storage():
    require(ROOT.resolve(strict=True) == ROOT and ROOT.is_mount())
    info = ROOT.stat()
    require(info.st_uid == 0 and not info.st_mode & 0o022)
    dev = f"{os.major(info.st_dev)}:{os.minor(info.st_dev)}"
    table = Path("/proc/self/mountinfo").read_text().splitlines()
    mounts = [line for line in table if line.split()[4] == str(ROOT)]
    require(len(mounts) == 1)
    fields = mounts[0].split()
    require(fields[2:4] == [dev, "/"] and mounts[0].split(" - ")[1].startswith("ext4 "))
    dm = Path("/sys/dev/block") / dev / "dm"
    check_mapping(
        (dm / "name").read_text().strip(),
        (dm / "uuid").read_text().strip(),
        fields[5],
        Path("/proc/swaps").read_text(),
        lambda disk: (Path("/sys/block") / disk / "backing_dev").read_text().strip(),
        Path("/sys/power/resume").read_text().strip(),
    )
    for name in ("data", "keys", "tls", "snapshots"):
        with directory(ROOT / name) as fd:
            require(os.fstat(fd).st_dev == info.st_dev)
    return info.st_dev


def offline(settings):
    require(
        settings
        == Settings(
            runtime_mode="production",
            port=8443,
            canonical_origin="https://steamcompass.localhost:8443",
            native_tls_directory=ROOT / "tls",
            database_path=ROOT / "data/library.sqlite3",
            backup_directory=ROOT / "snapshots",
            credential_directory=ROOT / "keys",
            storage_countries="United States",
        )
    )
    require(reviewed_policy() is None)


def resume_interrupted(path):
    # Explicit offline operation only. Let SQLite roll back a hot DELETE journal.
    # Never delete or replace a sidecar, create a DB, or run a schema upgrade.
    with service_lock(path, exclusive=True), directory(path.parent) as parent:
        for suffix in ("-wal", "-shm"):
            require(not os.path.lexists(path.with_name(path.name + suffix)))
        for name in (path.name, path.name + "-journal"):
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            try:
                regular(fd)
                require(os.fstat(fd).st_dev == os.fstat(parent).st_dev)
            finally:
                os.close(fd)
        database = Database(path)
        with database.transaction(write=True) as c:
            require([row[0] for row in c.execute("PRAGMA integrity_check")] == ["ok"])
            require(c.execute("PRAGMA foreign_key_check").fetchone() is None)
        require(database.status() == DatabaseState.INITIALIZED)


def main():
    try:
        require(
            os.geteuid() != 0
            and sys.argv[1:] in (["prepare"], ["serve"], ["worker"], ["recover-journal"])
        )
        for path in (CONFIG.parent, CONFIG):
            info = path.lstat()
            require(info.st_uid == 0 and not info.st_mode & 0o022)
            require(stat.S_ISREG(info.st_mode) if path == CONFIG else stat.S_ISDIR(info.st_mode))
        offline(load_config(CONFIG).settings)
        device = storage()
        if sys.argv[1] != "prepare":
            db = ROOT / "data/library.sqlite3"
            with directory(db.parent) as parent:
                fd = os.open(db.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                try:
                    regular(fd)
                    require(os.fstat(fd).st_dev == device)
                finally:
                    os.close(fd)
            if sys.argv[1] == "recover-journal":
                resume_interrupted(db)
            require(Database(db).status() == DatabaseState.INITIALIZED)
    except Exception:
        print(
            "Startup refused. Check encrypted mount, swap, permissions, DB and offline policy.",
            file=sys.stderr,
        )
        return 1
    print("Offline native prerequisites passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
