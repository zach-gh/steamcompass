"""One single-threaded S-2 worker, no filesystem database, journal or personal handoff."""

import ctypes
import os
import re
import resource
import sqlite3
import struct
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from steamcompass.database import APPLICATION_ID, Database
from steamcompass.migrations import HISTORY_SQL, MIGRATIONS
from tools.s2_window import require

# 20k normalized entries plus evidence and indexes. Refuse oversized snapshots.
MAX_DB = 256 * 1024 * 1024
HEADER = struct.Struct("!4sIQQ32s")
MAX_PACKET = MAX_DB + HEADER.size + 12 + 16


def protect(parent=None):
    """Only the dedicated operator process and its worker, never a server."""
    import signal

    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    libc = ctypes.CDLL(None)
    require(libc.prctl(4, 0, 0, 0, 0) == 0)  # PR_SET_DUMPABLE
    require(libc.prctl(3, 0, 0, 0, 0) == 0)  # PR_GET_DUMPABLE
    if parent is not None:
        require(libc.prctl(1, signal.SIGKILL, 0, 0, 0) == 0)  # PR_SET_PDEATHSIG
        require(parent > 1 and os.getppid() == parent)


def check_spill():
    swaps = Path("/proc/swaps").read_text().splitlines()
    require(swaps and swaps[0].startswith("Filename"))
    for row in swaps[1:]:
        match = re.fullmatch(r"/dev/(zram[0-9]+)", row.split()[0])
        require(match and Path("/sys/block", match[1], "backing_dev").read_text().strip() == "none")
    require(Path("/sys/power/resume").read_text().strip() == "0:0")
    mem = Path("/proc/meminfo").read_text()
    require(int(re.search(r"^MemAvailable:\s+(\d+) kB", mem, re.M)[1]) >= 2 * 1024 * 1024)


def boot():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class SessionClock:
    """Abort across suspension, wall-clock steps or expiry. Never extend either window."""

    def __init__(self, origin, expires, *, shift=0):
        self.wall, self.elapsed, self.awake = origin
        self.expires, self.shift = expires, shift
        self.last = self.wall

    def __call__(self):
        now = time.time()
        elapsed = boot() - self.elapsed
        require(0 <= elapsed <= 86400 and abs(elapsed - (now - self.wall)) < 3)
        require(abs(elapsed - (time.monotonic() - self.awake)) < 1)
        require(self.last <= now and now + self.shift < self.expires)
        self.last = now
        return now + self.shift


class MemoryStore(Database):
    """Use the application migrations/catalog, transactions and version checks in RAM."""

    def __init__(self):
        # No path is opened. This marker is never used as a SQLite URI.
        super().__init__(Path("/proc/self/steamcompass-s2-memory-only"))
        self.conn = sqlite3.connect(":memory:", autocommit=True)
        self.conn.row_factory = sqlite3.Row
        self.handoff = None
        self._configure()

    def _configure(self):
        c = self.conn
        c.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
        c.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        c.execute("PRAGMA trusted_schema=OFF")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA temp_store=MEMORY")
        c.execute("PRAGMA journal_mode=MEMORY")
        c.execute(f"PRAGMA max_page_count={MAX_DB // c.execute('PRAGMA page_size').fetchone()[0]}")
        self._check()

    def _check(self):
        c = self.conn
        require(c.execute("PRAGMA journal_mode").fetchone()[0] == "memory")
        require(c.execute("PRAGMA temp_store").fetchone()[0] == 2)
        require(c.execute("PRAGMA foreign_keys").fetchone()[0] == 1)
        require(all(not row[2] for row in c.execute("PRAGMA database_list")))

    @contextmanager
    def _connection(self, *, readonly=False):
        self._check()
        require(not self.conn.in_transaction)
        self.conn.execute("PRAGMA query_only=" + ("ON" if readonly else "OFF"))
        try:
            yield self.conn
        finally:
            self.conn.execute("PRAGMA query_only=OFF")

    def initialize(self):
        # File-backed Database._migrate requires a DELETE journal by design.
        with self._transaction(write=True) as c:
            require(not c.execute("SELECT 1 FROM sqlite_schema").fetchone())
            c.execute(f"PRAGMA application_id={APPLICATION_ID}")
            c.execute(HISTORY_SQL)
            for migration in MIGRATIONS:
                for statement in migration.statements:
                    c.execute(statement)
                c.execute(
                    "INSERT INTO schema_history(version,checksum,applied_at) VALUES(?,?,?)",
                    (migration.version, migration.checksum, datetime.now(UTC).isoformat()),
                )
                c.execute(f"PRAGMA user_version={migration.version}")
            self._version(c, MIGRATIONS)

    @contextmanager
    def transaction(self, *, write=False):
        with self._transaction(write=write) as c:
            require(self._version(c, MIGRATIONS) == len(MIGRATIONS))
            yield c
            self._check()

    def seal(self, key, context):
        self._check()
        require(self.handoff and len(self.handoff) == HEADER.size and not self.conn.in_transaction)
        data = self.conn.serialize()
        require(0 < len(data) <= MAX_DB)
        nonce = os.urandom(12)
        return nonce + AESGCM(key).encrypt(nonce, self.handoff + data, context)

    def reopen(self, key, context, packet):
        require(HEADER.size + 28 < len(packet) <= MAX_PACKET and self.handoff is None)
        body = AESGCM(key).decrypt(packet[:12], packet[12:], context)
        self.conn.deserialize(body[HEADER.size :])
        self._configure()
        with self.transaction() as c:
            require(c.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
            require(not c.execute("PRAGMA foreign_key_check").fetchone())
        self.handoff = body[: HEADER.size]

    def close(self):
        self.handoff = None
        self.conn.close()
