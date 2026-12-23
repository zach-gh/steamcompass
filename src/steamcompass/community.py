"""Offline, bounded report staging. Real archives remain gated; no acquisition code.

Cache is separate from the personal database. Only completed generations are published.
Unknown real questionnaire generations are quarantined, never guessed from dates.
"""

import gzip
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Protocol

import ijson  # type: ignore[import-untyped]

from steamcompass.enrichment import moment
from steamcompass.qualification_reader import QualificationReader
from steamcompass.records import ValidationError, integer
from steamcompass.report_json import QualificationStop, Reports

ATTRIBUTION = "ProtonDB reports: bdefore/protondb-data; database ODbL 1.0; contents DbCL 1.0"


@dataclass(frozen=True)
class Limits:
    compressed: int = 96 * 1024**2
    expanded: int = 600 * 1024**2
    member: int = 550 * 1024**2
    record: int = 128 * 1024
    depth: int = 16
    records: int = 5_000_000
    storage: int = 256 * 1024**2


@dataclass(frozen=True)
class Archive:
    identity: str
    sha256: str
    member: str = "synthetic.json"

    def __post_init__(self) -> None:
        # No arbitrary real archive is accepted while qualification is pending.
        if not self.identity.startswith("synthetic:") or not 1 <= len(self.identity) <= 128:
            raise ValidationError("real archive qualification remains gated")
        if len(self.sha256) != 64 or any(c not in "0123456789abcdef" for c in self.sha256):
            raise ValidationError("invalid pinned digest")
        if self.member != "synthetic.json":
            raise ValidationError("unqualified archive member")


class Reader(Protocol):
    def read(self, size: int = -1) -> bytes: ...


class Bounded(io.RawIOBase):
    def __init__(
        self,
        source: Reader,
        maximum: int,
        *,
        digest: bool = False,
        record: int = 0,
        depth: int = 16,
    ) -> None:
        self.source = source
        self.maximum = maximum
        self.count = 0
        self.digest = hashlib.sha256() if digest else None
        self.record = record
        self.max_depth = depth
        self.depth = 0
        self.string = False
        self.escape = False
        self.record_bytes = 0
        self.started = False

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        # Never honor unbounded reads, including a parser/backend change.
        data = self.source.read(
            min(65536, size if size >= 0 else 65536, self.maximum - self.count + 1)
        )
        self.count += len(data)
        if self.count > self.maximum:
            raise ValidationError("archive byte budget exceeded")
        if self.digest is not None:
            self.digest.update(data)
        if self.record:
            for b in data:
                if not self.started and b not in b" \t\r\n":
                    if b != 91:
                        raise ValidationError("report array required")
                    self.started = True
                if self.depth >= 2:
                    self.record_bytes += 1
                    if self.record_bytes > self.record:
                        raise ValidationError("report size exceeded")
                if self.string:
                    if self.escape:
                        self.escape = False
                    elif b == 92:
                        self.escape = True
                    elif b == 34:
                        self.string = False
                elif self.depth == 1 and b not in b" \t\r\n,{]":
                    raise ValidationError("report object required")
                elif b == 34:
                    self.string = True
                elif b in (91, 123):
                    self.depth += 1
                    if self.depth > self.max_depth:
                        raise ValidationError("report nesting exceeded")
                    if self.depth == 2:
                        self.record_bytes = 1
                elif b in (93, 125):
                    self.depth -= 1
                    if self.depth < 0:
                        raise ValidationError("invalid report nesting")
        return data

    def readinto(self, buffer: Any) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


def exact(source: Reader, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = source.read(size - len(data))
        if not chunk:
            raise ValidationError("truncated report archive")
        data.extend(chunk)
    return bytes(data)


class Slice:
    def __init__(self, source: Reader, size: int) -> None:
        self.source = source
        self.remaining = size

    def read(self, size: int = -1) -> bytes:
        data = self.source.read(min(self.remaining, 65536 if size < 0 else size))
        self.remaining -= len(data)
        return data


class UniqueObject(dict[str, Any]):
    def __setitem__(self, key: str, value: Any) -> None:
        if key in self:
            raise ValidationError("duplicate report field")
        super().__setitem__(key, value)


def normalize(record: Any) -> tuple[int, int, str, str, str, str] | None:
    """Only an explicit invented generation is qualified in this synthetic checkpoint.

    Timestamp alone is not a schema discriminator. Historical real generations are HOLD.
    No raw strings, identities, exact hardware, notes or commands survive this boundary.
    """
    if not isinstance(record, dict) or record.get("schema") != "sc-synthetic-v1":
        return None
    try:
        appid = integer(record["appid"], 2**32 - 1)
        stamp = integer(record["timestamp"], 253402300799, minimum=0)
        outcome = record.get("outcome")
        os_family = record.get("os")
        gpu = record.get("gpu")
        proton = record.get("proton")
        if outcome not in ("works", "problems", "fails") or os_family not in (
            "linux",
            "other",
            "unknown",
        ):
            return None
        if gpu not in ("amd", "intel", "nvidia", "other", "unknown"):
            return None
        if proton not in ("native", "stable", "experimental", "custom", "unknown"):
            return None
        return appid, stamp, outcome, os_family, gpu, proton
    except (ValidationError, KeyError):
        return None


def _connect(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path, autocommit=True)
    c.execute("PRAGMA journal_mode=DELETE")
    c.execute("PRAGMA synchronous=FULL")
    c.execute("PRAGMA cache_size=-8192")
    return c


def import_archive(
    path: Path,
    cache: Path,
    pinned: Archive,
    *,
    limits: Limits = Limits(),
    checkpoint: Callable[[int], None] = lambda count: None,
) -> dict[str, Any]:
    """One host-controlled offline writer, short staging transactions, atomic replace.

    Caller serializes imports (exclusive lock), not browsing. BaseException cleanup includes
    interrupts. Temporary generations left by SIGKILL are removed on the next import.
    """
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = cache / "import.lock"
    # flock releases automatically even after a killed importer; never unlink the lock inode.
    import fcntl

    with lock.open("a+b") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValidationError("report import already running") from None
        for abandoned in cache.glob(".stage-*"):
            if abandoned.is_dir() and not abandoned.is_symlink():
                shutil.rmtree(abandoned)
        if shutil.disk_usage(cache).free < limits.storage + 16 * 1024**2:
            raise ValidationError("insufficient report staging disk space")
        if path.stat().st_size > limits.compressed:
            raise ValidationError("compressed archive exceeds budget")
        with TemporaryDirectory(prefix=".stage-", dir=cache) as stage:
            staging = Path(stage) / "reports.sqlite3"
            c = _connect(staging)
            try:
                c.execute(f"PRAGMA max_page_count={max(1, limits.storage // 4096)}")
                c.execute("CREATE TABLE seen(digest BLOB PRIMARY KEY) WITHOUT ROWID")
                c.execute(
                    "CREATE TABLE reports(appid INTEGER,stamp INTEGER,outcome TEXT,os TEXT,"
                    "gpu TEXT,proton TEXT,n INTEGER,"
                    "PRIMARY KEY(appid,stamp,outcome,os,gpu,proton)) WITHOUT ROWID"
                )
                c.execute("CREATE TABLE manifest(value TEXT NOT NULL)")
                stats = {"records": 0, "accepted": 0, "quarantined": 0, "duplicates": 0}
                with path.open("rb") as raw:
                    compressed = Bounded(raw, limits.compressed, digest=True)
                    with gzip.GzipFile(fileobj=compressed) as gz:
                        expanded = Bounded(gz, limits.expanded)
                        header = exact(expanded, 512)
                        member = tarfile.TarInfo.frombuf(header, "utf-8", "strict")
                        # Reject PAX/GNU extension headers before their payload can allocate memory.
                        if not member.isreg() or member.name != pinned.member or member.issparse():
                            raise ValidationError("unexpected report archive member")
                        if member.size < 2 or member.size > limits.member:
                            raise ValidationError("report member size exceeds budget")
                        extracted = Slice(expanded, member.size)
                        bounded = Bounded(extracted, limits.member, record=0, depth=limits.depth)
                        c.execute("BEGIN")
                        parser = Reports(
                            bounded, limit=limits.record, maximum=limits.records, depth=limits.depth
                        )
                        for record in parser:
                            stats["records"] += 1
                            if stats["records"] > limits.records:
                                raise ValidationError("report count exceeds budget")
                            normalized = normalize(record)
                            if normalized is None:
                                stats["quarantined"] += 1
                            else:
                                digest = hashlib.sha256(
                                    json.dumps(normalized, separators=(",", ":")).encode()
                                ).digest()
                                if (
                                    c.execute(
                                        "INSERT OR IGNORE INTO seen VALUES(?)",
                                        (digest,),
                                    ).rowcount
                                    == 0
                                ):
                                    stats["duplicates"] += 1
                                else:
                                    stats["accepted"] += 1
                                    c.execute(
                                        "INSERT INTO reports VALUES(?,?,?,?,?,?,1) "
                                        "ON "
                                        "CONFLICT(appid,stamp,outcome,os,gpu,proton"
                                        ") "
                                        "DO UPDATE SET n=n+1",
                                        normalized,
                                    )
                            if stats["records"] % 1000 == 0:
                                c.execute("COMMIT")
                                if staging.stat().st_size > limits.storage:
                                    raise ValidationError("report storage exceeds budget")
                                checkpoint(stats["records"])
                                c.execute("BEGIN")
                        c.execute("COMMIT")
                        if extracted.remaining:
                            raise ValidationError("truncated report member")
                        padding = exact(expanded, (-member.size) % 512)
                        if any(padding):
                            raise ValidationError("invalid report padding")
                        trailer = 0
                        while chunk := expanded.read(65536):
                            trailer += len(chunk)
                            if any(chunk):
                                raise ValidationError("unexpected report archive member")
                        if trailer < 1024 or trailer % 512:
                            raise ValidationError("truncated report archive trailer")
                    while compressed.read(65536):
                        pass
                    assert compressed.digest is not None
                    if compressed.digest.hexdigest() != pinned.sha256:
                        raise ValidationError("report archive checksum mismatch")
                if staging.stat().st_size > limits.storage:
                    raise ValidationError("report storage exceeds budget")
                # Unknown generations must never replace a usable prior cache with emptiness.
                if not stats["accepted"]:
                    raise ValidationError("no qualified report generation")
                manifest = {
                    **stats,
                    "identity": pinned.identity,
                    "sha256": pinned.sha256,
                    "attribution": ATTRIBUTION,
                    "schema": "sc-synthetic-v1",
                    "compressed_bytes": compressed.count,
                    "expanded_bytes": expanded.count,
                }
                c.execute(
                    "CREATE TABLE app_summary AS SELECT appid,sum(n) total,max(stamp) latest,"
                    "sum(CASE WHEN outcome='works' THEN n ELSE 0 END) works,"
                    "sum(CASE WHEN outcome='problems' THEN n ELSE 0 END) problems,"
                    "sum(CASE WHEN outcome='fails' THEN n ELSE 0 END) fails "
                    "FROM reports GROUP BY appid"
                )
                c.execute("CREATE UNIQUE INDEX summary_app ON app_summary(appid)")
                c.execute("PRAGMA user_version=1")
                c.execute("DROP TABLE seen")
                c.execute("INSERT INTO manifest VALUES(?)", (json.dumps(manifest, sort_keys=True),))
                c.close()
                checkpoint(stats["records"])
                with staging.open("rb") as saved:
                    os.fsync(saved.fileno())
                current = cache / "reports.sqlite3"
                previous = Path(stage) / "previous.sqlite3"
                if current.exists():
                    os.link(current, previous)
                published = False
                try:
                    os.replace(staging, current)
                    published = True
                    fd = os.open(cache, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
                except BaseException:
                    if published:
                        if previous.exists():
                            os.replace(previous, current)
                        else:
                            current.unlink(missing_ok=True)
                    raise
                return manifest
            except (
                QualificationStop,
                ijson.JSONError,
                EOFError,
                tarfile.TarError,
                gzip.BadGzipFile,
                sqlite3.Error,
                UnicodeError,
            ):
                raise ValidationError("invalid report archive") from None
            finally:
                c.close()


def evidence(
    cache: Path, appid: int, now: float, *, _qualification: QualificationReader | None = None
) -> dict[str, Any] | None:
    """Caller must authorize library membership first. Not an arbitrary catalog API."""
    integer(appid, 2**32 - 1)
    moment(now)
    if _qualification is not None:
        from steamcompass.restricted_outcomes import evidence as restricted_evidence

        with _qualification.connection() as c:
            return restricted_evidence(c, appid)
    path = cache / "reports.sqlite3"
    try:
        if not path.is_file():
            return None
        c = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    except (sqlite3.Error, OSError):
        return None
    try:
        return read_evidence(c, appid, now, attached=False)
    finally:
        c.close()


def read_evidence(
    c: sqlite3.Connection, appid: int, now: float, *, attached: bool
) -> dict[str, Any] | None:
    """Only ordinary synthetic generations, never reopen a path mid-read."""
    prefix = "report_cache." if attached else ""
    try:
        from steamcompass.proton_cache import field_evidence, ordinary_cache_allowed

        if not ordinary_cache_allowed(c, prefix):
            return None
        version = c.execute(f"PRAGMA {prefix}user_version").fetchone()[0]
        if version == 2:
            return field_evidence(c, appid, now, attached=attached)
        if version == 5:
            from steamcompass.restricted_outcomes import evidence as restricted_evidence

            return restricted_evidence(c, appid, attached=attached)
        if version == 3:
            from steamcompass.proton_outcomes import evidence as outcome_evidence

            return outcome_evidence(c, appid, now, attached=attached)
        rows = c.execute(
            f"SELECT outcome,sum(n),max(stamp),proton FROM {prefix}reports WHERE appid=? "
            "GROUP BY outcome,proton ORDER BY outcome,proton LIMIT 15",
            (appid,),
        ).fetchall()
        if not rows:
            return None
        counts = {
            key: sum(r[1] for r in rows if r[0] == key) for key in ("works", "problems", "fails")
        }
        latest = max(r[2] for r in rows)
        total = sum(counts.values())
        from steamcompass.outcomes import Outcome, classify

        recent = c.execute(
            "SELECT count(*),coalesce(sum(n),0),"
            "coalesce(sum(CASE WHEN outcome='works' THEN n ELSE 0 END),0),"
            "coalesce(sum(CASE WHEN outcome IN ('problems','fails') THEN n ELSE 0 END),0) "
            f"FROM {prefix}reports WHERE appid=? AND stamp BETWEEN ? AND ?",
            (appid, now - 365 * 86400, now),
        ).fetchone()
        typed = classify(
            {
                "distinct_support": recent[0],
                "retained_count": recent[1],
                "favorable": recent[2],
                "unfavorable": recent[3],
                "obsolete": latest < now - 365 * 86400,
            }
        )
        state = (
            "Obsolete evidence"
            if now - latest > 365 * 86400
            else "Insufficient evidence"
            if typed == Outcome.INSUFFICIENT
            else "Unfavorable local observations"
            if typed == Outcome.UNFAVORABLE
            else "Mixed local observations"
            if typed == Outcome.MIXED
            else "Compatible local observations"
        )
        manifest = json.loads(c.execute(f"SELECT value FROM {prefix}manifest").fetchone()[0])
        return {
            "generation": manifest["identity"],
            "date": datetime.fromtimestamp(latest, UTC).strftime("%d %b %Y · %H:%M UTC"),
            "state": state,
            "outcome": typed.value,
            "counts": counts,
            "total": total,
            "latest": latest,
            "versions": sorted({r[3] for r in rows}),
            "attribution": ATTRIBUTION,
        }
    except (sqlite3.Error, ValueError, TypeError, KeyError, OverflowError, OSError):
        return None


def cache_path(database: Path) -> Path:
    return database.parent / (database.stem + ".licensed-cache")
