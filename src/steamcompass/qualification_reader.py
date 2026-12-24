"""Ephemeral host-owned reader capability. No ordinary activation or configuration input."""

import hashlib
import json
import os
import re
import sqlite3
import stat
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, suppress
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class ReaderRefused(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Finite licensed reader unavailable; no cache selected")


_KEY = object()
_LIVE: set["QualificationReader"] = set()


def _require(value: object) -> None:
    if not value:
        raise ReaderRefused()


def _stamp(s: os.stat_result) -> tuple[int, ...]:
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode, s.st_uid


def _digest(fd: int) -> str:
    h = hashlib.sha256()
    offset = 0
    while chunk := os.pread(fd, 1024 * 1024, offset):
        offset += len(chunk)
        h.update(chunk)
    return h.hexdigest()


def _catalog(c: sqlite3.Connection) -> list[tuple[str, ...]]:
    return [
        (kind, name, table, re.sub(r"\s+", "", sql).lower())
        for kind, name, table, sql in c.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_schema "
            "WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name"
        )
    ]


def _expected_catalog() -> list[tuple[str, ...]]:
    from steamcompass.restricted_outcomes import FIELDS

    integers = {"appid", "stamp", "supported", "conflict", "structural_conflict", "adverse"}
    columns = ",".join(k + (" INTEGER" if k in integers else " TEXT") + " NOT NULL" for k in FIELDS)
    with closing(sqlite3.connect(":memory:")) as c:
        c.execute(
            f"CREATE TABLE observations({columns},n INTEGER NOT NULL,d INTEGER NOT NULL,"
            f"PRIMARY KEY({','.join(FIELDS)})) WITHOUT ROWID"
        )
        c.execute(
            "CREATE TABLE source_context(appid INTEGER PRIMARY KEY,n INTEGER NOT NULL,"
            "d INTEGER NOT NULL,first INTEGER NOT NULL,last INTEGER NOT NULL)"
        )
        c.execute(
            "CREATE TABLE app_summary(appid INT,total,latest,earliest,distinct_content,"
            "works,problems,fails)"
        )
        c.execute("CREATE TABLE manifest(value TEXT NOT NULL)")
        c.execute("CREATE UNIQUE INDEX summary_app ON app_summary(appid)")
        c.execute(
            "CREATE INDEX contextual ON observations(os,gpu,execution,variant,version,appid,stamp)"
        )
        return _catalog(c)


class QualificationReader:
    """Unserializable live lease, restricted to one freshly authored application inode."""

    def __init__(self, key: object) -> None:
        _require(key is _KEY)
        self._key = key
        self._fds: dict[Path, tuple[int, tuple[int, ...]]] = {}
        self._connections: dict[sqlite3.Connection, str] = {}
        self._lock = threading.RLock()
        self._failure = False
        self._reads = 0
        self._requests = 0
        self._generation_identity: tuple[int, int]
        self._generation: Path
        self._application: Path
        self._app_identity: tuple[int, int]
        self._guard: Callable[[], None]
        self._permission: Callable[[], None]
        self._deadline: float
        self._max_reads: int
        self._max_requests: int
        self._build_commit: str
        self._manifest: dict[str, Any] = {}
        self.validation: dict[str, Any] = {}

    @property
    def manifest(self) -> dict[str, Any]:
        """Reports may inspect the manifest but cannot rewrite later attribution."""
        self.check()
        return deepcopy(self._manifest)

    def _fast(self) -> None:
        from steamcompass.proton_cache import memory

        _require(self._key is _KEY and self in _LIVE and not self._failure)
        _require(time.monotonic() < self._deadline and memory()["VmRSS"] < 512 * 1024**2)
        self._permission()
        _require(self._generation.resolve() == self._generation)
        g = self._generation.lstat()
        _require(
            stat.S_ISDIR(g.st_mode)
            and g.st_uid == os.getuid()
            and not g.st_mode & 0o077
            and (g.st_dev, g.st_ino) == self._generation_identity
        )
        for path, (fd, expected) in self._fds.items():
            _require(not path.is_symlink() and _stamp(path.stat()) == expected)
            _require(_stamp(os.fstat(fd)) == expected)
            _require(not expected[5] & 0o222 or os.fstatvfs(fd).f_flag & os.ST_RDONLY)
        s = self._application.lstat()
        _require(
            stat.S_ISREG(s.st_mode)
            and not s.st_mode & 0o077
            and s.st_uid == os.getuid()
            and (s.st_dev, s.st_ino) == self._app_identity
        )

    def check(self, application: Path | None = None) -> None:
        try:
            self._fast()
            _require(application is None or application == self._application)
            self._guard()
        except BaseException:
            self._failure = True
            raise ReaderRefused() from None

    def _progress(self) -> int:
        try:
            self._fast()
            return 0
        except BaseException:
            self._failure = True
            return 1

    @contextmanager
    def read(self, application: Path) -> Iterator[None]:
        self.check(application)
        with self._lock:
            self._reads += 1
            if self._reads > self._max_reads:
                self._failure = True
                raise ReaderRefused()
        try:
            yield
        finally:
            self.check(application)

    @contextmanager
    def request(self) -> Iterator[None]:
        self.check()
        with self._lock:
            self._requests += 1
            if self._requests > self._max_requests:
                self._failure = True
                raise ReaderRefused()
        try:
            yield
        finally:
            self.check()

    def _uri(self) -> str:
        fd = self._fds[self._generation / "reports.sqlite3"][0]
        return f"file:/proc/self/fd/{fd}?mode=ro&immutable=1&cache=private"

    def attach(self, c: sqlite3.Connection, application: Path) -> None:
        self.check(application)
        with self._lock:
            if c in self._connections:
                self.allow(c, "report_cache.")
                return
            _require("report_cache" not in {r[1] for r in c.execute("PRAGMA database_list")})
            c.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("ATTACH DATABASE ? AS report_cache", (self._uri(),))
            c.set_progress_handler(self._progress, 10000)
            self._connections[c] = "report_cache."
            self.allow(c, "report_cache.")

    def allow(self, c: sqlite3.Connection, prefix: str) -> bool:
        self.check()
        _require(self._connections.get(c) == prefix)
        return True

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        self.check()
        c = sqlite3.connect(self._uri(), uri=True)
        c.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
        c.execute("PRAGMA trusted_schema=OFF")
        c.set_progress_handler(self._progress, 10000)
        with self._lock:
            self._connections[c] = ""
        try:
            yield c
        finally:
            c.close()
            self.check()

    def notice(self) -> dict[str, Any]:
        from steamcompass.proton_cache import DBCL, ODBL, SOURCE
        from steamcompass.restricted_outcomes import METHOD

        self.check()
        source = self._manifest["source"]
        commit = self._build_commit
        start, end = self._manifest["interval"]
        revision = source["commit"]
        return {
            "authored": source["identity"].startswith(("synthetic:", "authored:")),
            "identity": source["identity"],
            "source": SOURCE,
            "source_commit": revision,
            "source_revision": f"{SOURCE}/tree/{revision}" if revision != "synthetic" else None,
            "source_archive": source["archive"],
            "source_sha256": source["sha256"],
            "source_member": source["member"],
            "retrieved": source["retrieved"],
            "imported": self._manifest["imported"],
            "database_license": ODBL,
            "contents_license": DBCL,
            "method": METHOD,
            "implementation": f"https://github.com/zach-gh/steamcompass/tree/{commit}",
            "lock": f"https://github.com/zach-gh/steamcompass/blob/{commit}/uv.lock",
            "report_from": datetime.fromtimestamp(start, UTC).isoformat(),
            "report_before": datetime.fromtimestamp(end, UTC).isoformat(),
        }


@contextmanager
def qualification_read(reader: QualificationReader | None, application: Path) -> Iterator[None]:
    if reader is None:
        yield
    else:
        _require(type(reader) is QualificationReader)
        with reader.read(application):
            yield


@contextmanager
def _open_reader(
    generation: Path,
    binding: dict[str, Any],
    application: Path,
    *,
    guard: Callable[[], None],
    permission: Callable[[], None],
    seconds: float,
    max_reads: int,
    max_requests: int,
) -> Iterator[QualificationReader]:
    """Trusted finite entry only, after durable authority consumption and authored app creation."""
    from steamcompass.proton_cache import DBCL, ODBL
    from steamcompass.restricted_outcomes import METHOD, validate

    _require(0 < seconds <= 600 and 1 <= max_reads <= 1024 and 1 <= max_requests <= 512)
    reader = QualificationReader(_KEY)
    reader._application = application
    s = application.lstat()
    reader._app_identity = s.st_dev, s.st_ino
    reader._guard, reader._permission = guard, permission
    reader._deadline = time.monotonic() + seconds
    reader._max_reads, reader._max_requests = max_reads, max_requests
    binding = deepcopy(binding)
    reader._generation = generation
    try:
        reader._build_commit = binding["build_commit"]
        _require(re.fullmatch(r"[0-9a-f]{40}", reader._build_commit))
        _require(generation.is_absolute() and generation.resolve() == generation)
        s = generation.lstat()
        _require(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077)
        reader._generation_identity = s.st_dev, s.st_ino
        for name, limit, expected in (
            ("reports.sqlite3", 256 * 1024**2, binding["database_sha256"]),
            ("receipt.json", 65536, binding["receipt_sha256"]),
        ):
            path = generation / name
            _require(not path.is_symlink())
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            before = _stamp(os.fstat(fd))
            reader._fds[path] = fd, before
            s = os.fstat(fd)
            _require(
                stat.S_ISREG(s.st_mode)
                and s.st_uid == os.getuid()
                and not s.st_mode & 0o077
                and s.st_nlink == 1
                and 0 < s.st_size <= limit
                and (not s.st_mode & 0o222 or os.fstatvfs(fd).f_flag & os.ST_RDONLY)
            )
            _require(_digest(fd) == expected and _stamp(os.fstat(fd)) == before)
        _LIVE.add(reader)
        reader.check(application)
        fd = reader._fds[generation / "receipt.json"][0]
        from steamcompass.engine_models import bounded_json

        receipt = bounded_json(os.pread(fd, 65537, 0))
        _require(
            isinstance(receipt, dict)
            and set(receipt)
            == {
                "source",
                "recipient",
                "selection_enabled",
                "schema",
                "reproduction_commit",
                "method_access",
                "verified",
            }
            and receipt["verified"] is True
            and type(receipt["schema"]) is int
            and receipt["schema"] == 5
            and receipt["selection_enabled"] is False
            and receipt["source"] == binding["source"]
            and receipt["reproduction_commit"] == binding["build_commit"]
            and receipt["method_access"]
            == (
                "Public complete transformation/source method; "
                "no private approval needed for recipient reproduction"
            )
        )
        r = receipt["recipient"]
        _require(
            isinstance(r, dict)
            and set(r)
            == {
                "database_license",
                "contents_license",
                "method_url",
                "free_source_and_method_access",
                "attribution_visible",
                "no_extra_restrictions",
                "recipient_process_reviewed",
            }
            and r["database_license"] == ODBL
            and r["contents_license"] == DBCL
            and r["method_url"] == METHOD
            and all(
                r[k] is True
                for k in (
                    "free_source_and_method_access",
                    "attribution_visible",
                    "no_extra_restrictions",
                    "recipient_process_reviewed",
                )
            )
        )
        with reader.connection() as c:
            _require(_catalog(c) == _expected_catalog())
            _require(c.execute("PRAGMA user_version").fetchone()[0] == 5)
            values = c.execute("SELECT value FROM manifest").fetchall()
            _require(len(values) == 1)
            _require(
                hashlib.sha256(values[0][0].encode()).hexdigest() == binding["manifest_sha256"]
            )
            m = json.loads(values[0][0])
            _require(m["source"] == binding["source"])
            _require(reader._fds[generation / "reports.sqlite3"][1][2] == binding["database_bytes"])
            validate(c, m, full=True)
            reader.validation = {
                "catalog_exact": True,
                "schema": 5,
                "complete_manifest_verified": True,
                "full_domain_coverage_reconciliation_integrity": True,
                "source_binding_verified": True,
            }
            reader.validation["catalog"] = _catalog(c)
            reader.validation["table_rows"] = {
                name: c.execute("SELECT count(*) FROM " + name).fetchone()[0]
                for name in ("observations", "app_summary", "source_context", "manifest")
            }
            reader.validation["integrity_check"] = "ok"  # full validate() succeeded above
            reader.validation["manifest_value_sha256"] = hashlib.sha256(
                values[0][0].encode()
            ).hexdigest()
            reader._manifest = m
        yield reader
        reader.check(application)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise ReaderRefused() from None
    finally:
        try:
            for path, (fd, expected) in reader._fds.items():
                _require(
                    _stamp(os.fstat(fd)) == expected
                    and _digest(fd)
                    == binding[
                        "database_sha256" if path.name == "reports.sqlite3" else "receipt_sha256"
                    ]
                )
        finally:
            _LIVE.discard(reader)
            for connection in reader._connections:
                with suppress(sqlite3.Error):
                    connection.close()
            reader._connections.clear()
            for fd, _ in reader._fds.values():
                os.close(fd)
