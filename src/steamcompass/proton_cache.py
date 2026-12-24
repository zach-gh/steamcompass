"""Isolated licensed derivative staging; no network, profile or authentication database I/O."""

import fcntl
import gzip
import hmac
import json
import os
import re
import shutil
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Protocol

from steamcompass.community import ATTRIBUTION, Bounded, Limits, Slice, exact
from steamcompass.proton_normalize import TRANSFORM, Observation, conflict_labels, normalize
from steamcompass.records import ValidationError
from steamcompass.report_json import QualificationStop, Reports

SOURCE = "https://github.com/bdefore/protondb-data"
ODBL = "https://opendatacommons.org/licenses/odbl/1-0/"
DBCL = "https://opendatacommons.org/licenses/dbcl/1-0/"
COLUMNS = tuple(Observation.__dataclass_fields__)
GROUP = tuple(k for k in COLUMNS if k != "stamp")
DEFAULT_LIMITS = Limits()
_ACTIVE_AREAS: set[Path] = set()
METHOD_URL = (
    "https://github.com/zach-gh/steamcompass/blob/da2afc782212e4b908258be20a973aba64085994/"
    "docs/PROTONDB-LICENSED-CACHE.md"
)


def context_policy(materialized: int, excluded: int) -> bool:
    return 0 <= excluded <= 1000 and excluded * 1000 <= materialized


@dataclass(frozen=True)
class Source:
    identity: str
    sha256: str
    member: str
    member_bytes: int
    commit: str = "synthetic"
    archive: str = "synthetic"
    retrieved: str = "synthetic"

    @property
    def synthetic(self) -> bool:
        return self.identity.startswith("synthetic:")

    def validate(self) -> None:
        if (
            not isinstance(self.identity, str)
            or not re.fullmatch(r"[A-Za-z0-9:._-]{1,160}", self.identity)
            or not isinstance(self.sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", self.sha256)
            or type(self.member_bytes) is not int
            or not 2 <= self.member_bytes <= 550 * 1024**2
        ):
            raise ValidationError("invalid source manifest")
        if self.member not in ("synthetic.json", "reports_piiremoved.json"):
            raise ValidationError("unexpected report archive member")
        if self.commit != "synthetic":
            try:
                retrieved = datetime.fromisoformat(self.retrieved)
                if (
                    not re.fullmatch(r"[0-9a-f]{40}", self.commit)
                    or not re.fullmatch(
                        r"reports/reports_[A-Za-z0-9_]{1,80}\.tar\.gz", self.archive
                    )
                    or retrieved.tzinfo is None
                    or retrieved.utcoffset() != UTC.utcoffset(retrieved)
                ):
                    raise ValueError
            except (TypeError, ValueError):
                raise ValidationError("invalid source manifest") from None


@dataclass(frozen=True)
class QualificationArea:
    """Opaque host-owned disposable destination, never a user-selected application cache."""

    path: Path


@contextmanager
def disposable_area() -> Iterator[QualificationArea]:
    with TemporaryDirectory(prefix="steamcompass-semantic-") as p:
        path = Path(p)
        _ACTIVE_AREAS.add(path)
        try:
            yield QualificationArea(path)
        finally:
            _ACTIVE_AREAS.discard(path)


def memory() -> dict[str, int]:
    rows = Path("/proc/self/status").read_text().splitlines()
    return {
        k: int(next(x.split()[1] for x in rows if x.startswith(k + ":"))) * 1024
        for k in ("VmRSS", "VmHWM")
    }


class GenerationExtension(Protocol):
    """Private isolated derivative extension; ordinary callers do not construct one."""

    def observe(
        self, record: dict[str, Any], observation: Observation | None, distinct: int, reason: str
    ) -> None: ...
    def storage(self) -> int: ...
    def finish(self, context: Path, manifest: dict[str, Any]) -> Path: ...


def build_generation(
    path: Path,
    destination: Path | QualificationArea,
    source: Source,
    *,
    now: float | None = None,
    limits: Limits = DEFAULT_LIMITS,
    checkpoint: Callable[[int], None] = lambda n: None,
    diagnostics: dict[str, Any] | None = None,
    _extension: GenerationExtension | None = None,
) -> dict[str, Any]:
    """Whole-generation replacement; real sources can target only a private qualification area.

    Partial field evidence is not suitability evidence. Independent bounded context and
    oversized exclusion policies must both pass before publication.
    """
    import tarfile

    source.validate()
    if isinstance(destination, QualificationArea) and destination.path not in _ACTIVE_AREAS:
        raise ValidationError("inactive disposable qualification area")
    if not source.synthetic and not isinstance(destination, QualificationArea):
        raise ValidationError("operational real-cache activation remains gated")
    cache = (
        destination.path / "licensed-cache"
        if isinstance(destination, QualificationArea)
        else destination
    )
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    start = time.monotonic()
    now = time.time() if now is None else now
    key = os.urandom(32)
    counts: Counter[str] = Counter()
    diagnostics = {} if diagnostics is None else diagnostics
    diagnostics["partial_counts"] = counts
    candidates: Counter[str] = Counter()
    fields: Counter[str] = Counter()
    generations: Counter[str] = Counter()
    conflicts: Counter[str] = Counter()
    usable_generations: Counter[str] = Counter()
    usable_fields: Counter[str] = Counter()
    with (cache / "import.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValidationError("report import already running") from None
        for abandoned in cache.glob(".stage-*"):
            if abandoned.is_dir() and not abandoned.is_symlink():
                shutil.rmtree(abandoned)
        if shutil.disk_usage(cache).free < 2 * 1024**3:
            raise ValidationError("insufficient report staging disk space")
        if path.stat().st_size > limits.compressed:
            raise ValidationError("compressed archive exceeds budget")
        with TemporaryDirectory(prefix=".stage-", dir=cache) as temp:
            staging = Path(temp) / "reports.sqlite3"
            c = sqlite3.connect(staging, autocommit=True)
            c.execute("PRAGMA page_size=4096")
            c.execute(f"PRAGMA max_page_count={max(1, (limits.storage * 3 // 4) // 4096)}")
            c.execute("PRAGMA journal_mode=MEMORY")
            c.execute("PRAGMA temp_store=MEMORY")
            c.execute("PRAGMA cache_size=-8192")
            high_water = 0
            c.set_progress_handler(lambda: int(time.monotonic() - start > 900), 10000)

            def monitor() -> None:
                nonlocal high_water
                size = c.execute("PRAGMA page_count").fetchone()[0] * 4096
                if _extension is not None:
                    size += _extension.storage()
                    if size > limits.storage * 3 // 4:
                        raise ValidationError("report storage exceeds budget")
                if c.execute(
                    "SELECT 1 FROM pragma_database_list WHERE name='ephemeral'"
                ).fetchone():
                    size += c.execute("PRAGMA ephemeral.page_count").fetchone()[0] * 4096
                high_water = max(high_water, size)
                if size > limits.storage:
                    raise ValidationError("report storage exceeds budget")
                if memory()["VmRSS"] > 1024**3:
                    raise ValidationError("report RSS ceiling exceeded")
                diagnostics.update(
                    elapsed_seconds=round(time.monotonic() - start, 3),
                    staging_high_water_bytes=high_water,
                    memory=memory(),
                )
                if time.monotonic() - start > 900:
                    raise ValidationError("report deadline exceeded")

            parser = None
            compressed = expanded = None
            try:
                columns = ",".join(
                    k + (" INTEGER" if k in ("appid", "conflict") else " TEXT") for k in GROUP
                )
                c.execute(
                    f"CREATE TABLE groups({columns},first INTEGER,last INTEGER,n INTEGER,"
                    f"distinct_n INTEGER, PRIMARY KEY({','.join(GROUP)})) WITHOUT ROWID"
                )
                c.execute("ATTACH DATABASE ? AS ephemeral", (str(Path(temp) / "digests.sqlite3"),))
                c.execute("PRAGMA ephemeral.journal_mode=MEMORY")
                c.execute(
                    f"PRAGMA ephemeral.max_page_count={max(1, (limits.storage // 4) // 4096)}"
                )
                c.execute("CREATE TABLE ephemeral.seen(digest BLOB PRIMARY KEY) WITHOUT ROWID")
                c.execute("CREATE TABLE ephemeral.coarse(digest BLOB PRIMARY KEY) WITHOUT ROWID")
                c.execute("CREATE TABLE manifest(value TEXT NOT NULL)")
                with path.open("rb") as raw:
                    compressed = Bounded(raw, limits.compressed, digest=True)
                    with gzip.GzipFile(fileobj=compressed) as gz:
                        expanded = Bounded(gz, limits.expanded)
                        member = tarfile.TarInfo.frombuf(exact(expanded, 512), "utf-8", "strict")
                        if (
                            not member.isreg()
                            or member.issparse()
                            or member.name != source.member
                            or member.size != source.member_bytes
                            or not 2 <= member.size <= limits.member
                        ):
                            raise ValidationError("unexpected report archive member")
                        sliced = Slice(expanded, member.size)
                        parser = Reports(
                            Bounded(sliced, limits.member),
                            limit=limits.record,
                            maximum=limits.records,
                            depth=limits.depth,
                            monitor=monitor,
                        )
                        diagnostics["quarantine"] = parser.stats
                        c.execute("BEGIN")
                        for record in parser:
                            counts["total"] += 1
                            if record is None:
                                continue
                            counts["materialized"] += 1
                            response = record.get("responses")
                            candidate = "unresolved"
                            if isinstance(response, dict):
                                candidate = (
                                    "variant_candidate"
                                    if "variant" in response
                                    else "legacy_candidate"
                                    if "type" in response or "protonVersion" in response
                                    else "unresolved"
                                )
                            candidates[candidate] += 1
                            canonical = json.dumps(
                                record, sort_keys=True, separators=(",", ":"), ensure_ascii=True
                            ).encode()
                            distinct = c.execute(
                                "INSERT OR IGNORE INTO ephemeral.seen VALUES(?)",
                                (hmac.digest(key, canonical, "sha256"),),
                            ).rowcount
                            del canonical
                            counts["distinct_content"] += distinct
                            counts["repeated_content"] += 1 - distinct
                            observation, reason = normalize(record, now)
                            counts[reason] += 1
                            if _extension is not None:
                                _extension.observe(record, observation, distinct, reason)
                            if observation is None:
                                counts["context_excluded"] += 1
                            if observation is not None:
                                generations[observation.generation] += 1
                                values = asdict(observation)
                                for k, v in values.items():
                                    if v == "unknown":
                                        fields[k] += 1
                                counts["conflicting"] += int(observation.conflict)
                                if observation.conflict:
                                    conflicts.update(conflict_labels(record, observation))
                                    counts["context_excluded"] += 1
                                else:
                                    counts["usable_context"] += 1
                                    usable_generations[observation.generation] += 1
                                    usable_fields.update(
                                        k for k, v in values.items() if v == "unknown"
                                    )
                                counts["semantically_usable_outcome"] += (
                                    0  # outcome semantics not qualified
                                )
                                if not observation.conflict:
                                    coarse = json.dumps(
                                        observation.values(), separators=(",", ":")
                                    ).encode()
                                    counts["coarse_distinct"] += c.execute(
                                        "INSERT OR IGNORE INTO ephemeral.coarse VALUES(?)",
                                        (hmac.digest(key, coarse, "sha256"),),
                                    ).rowcount
                                    params = tuple(values[k] for k in GROUP) + (
                                        observation.stamp,
                                        observation.stamp,
                                        1,
                                        distinct,
                                    )
                                    c.execute(
                                        "INSERT INTO groups VALUES("
                                        + ",".join("?" for _ in params)
                                        + ") ON CONFLICT("
                                        + ",".join(GROUP)
                                        + ") DO UPDATE SET first=min(first,excluded.first),"
                                        "last=max(last,excluded.last),n=n+1,"
                                        "distinct_n=distinct_n+excluded.distinct_n",
                                        params,
                                    )
                            if counts["context_excluded"] > 1000:
                                raise ValidationError("context exclusion count exceeded")
                            if counts["total"] % 1000 == 0:
                                c.execute("COMMIT")
                                monitor()
                                checkpoint(counts["total"])
                                c.execute("BEGIN")
                        c.execute("COMMIT")
                        if sliced.remaining or any(exact(expanded, (-member.size) % 512)):
                            raise ValidationError("invalid report padding")
                        trailer = 0
                        while data := expanded.read(65536):
                            trailer += len(data)
                            if any(data):
                                raise ValidationError("unexpected report archive member")
                        if trailer < 1024 or trailer % 512:
                            raise ValidationError("truncated report archive trailer")
                    while compressed.read(65536):
                        pass
                    if compressed.digest is None or compressed.digest.hexdigest() != source.sha256:
                        raise ValidationError("report archive checksum mismatch")
                monitor()
                counts["oversized"] = parser.stats["oversized"]
                counts["base_structure_rejected"] = (
                    counts["structural_rejection"] + counts["timestamp_unqualified"]
                )
                counts["unsupported_contracts"] = counts["generation_unqualified"]
                counts["semantic_unqualified"] = counts["materialized"] - counts["partial_fields"]
                assert counts["total"] == counts["materialized"] + counts["oversized"]
                grouped = c.execute(
                    "SELECT coalesce(sum(n),0),coalesce(sum(distinct_n),0) FROM groups"
                ).fetchone()
                assert grouped[0] == counts["usable_context"]
                assert (
                    counts["materialized"] == counts["usable_context"] + counts["context_excluded"]
                )
                assert (
                    counts["context_excluded"]
                    == counts["semantic_unqualified"] + counts["conflicting"]
                )
                # Independently approved context-only policy; never an outcome assertion.
                publication = bool(
                    parser.accepted()
                    and counts["usable_context"]
                    and context_policy(counts["materialized"], counts["context_excluded"])
                )
                manifest = {
                    "schema": 2,
                    "transform": TRANSFORM,
                    "method_url": METHOD_URL,
                    "context_policy": {
                        "maximum_excluded": 1000,
                        "fraction_denominator": 1000,
                        "passed": context_policy(
                            counts["materialized"], counts["context_excluded"]
                        ),
                    },
                    "conflict_reasons": dict(conflicts),
                    "source": asdict(source),
                    "synthetic": source.synthetic,
                    "attribution": ATTRIBUTION,
                    "source_url": SOURCE,
                    "database_license": ODBL,
                    "contents_license": DBCL,
                    "imported": datetime.fromtimestamp(now, UTC).isoformat(),
                    "counts": dict(counts),
                    "quarantine": parser.stats,
                    "candidate_generations": dict(candidates),
                    "supported_generations": dict(generations),
                    "field_unknown_counts": dict(usable_fields),
                    "partial_field_unknown_counts": dict(fields),
                    "usable_generations": dict(usable_generations),
                    "unknown_outcomes": counts["usable_context"],
                    "publication_eligible": publication,
                    "outcome_semantics_qualified": False,
                    "coarse_repeated": counts["usable_context"] - counts["coarse_distinct"],
                    "group_population": grouped[0],
                    "group_distinct_population": grouped[1],
                    "distinct_eligible_canonical": grouped[1],
                }
                c.execute(
                    "CREATE TABLE app_summary AS SELECT appid,sum(n) total,max(last) latest,"
                    "min(first) earliest,"
                    "NULL works,NULL problems,NULL fails,sum(distinct_n) distinct_content "
                    "FROM groups GROUP BY appid"
                )
                c.execute("CREATE UNIQUE INDEX summary_app ON app_summary(appid)")
                # Digests have never occupied the derivative's pages or freelist.
                monitor()
                c.execute("DETACH DATABASE ephemeral")
                monitor()
                manifest["cache_bytes"] = staging.stat().st_size
                manifest["staging_high_water_bytes"] = high_water
                manifest["memory"] = memory()
                c.execute("INSERT INTO manifest VALUES(?)", (json.dumps(manifest, sort_keys=True),))
                c.execute("PRAGMA user_version=2")
                assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                assert (
                    c.execute("SELECT count(*) FROM app_summary").fetchone()[0] > 0
                    or not counts["usable_context"]
                )
                manifest["appid_coverage"] = c.execute(
                    "SELECT count(*) FROM app_summary"
                ).fetchone()[0]
                manifest["complete_seconds"] = round(time.monotonic() - start, 3)
                c.execute("UPDATE manifest SET value=?", (json.dumps(manifest, sort_keys=True),))
                monitor()
                manifest["readback"] = {
                    "integrity_ok": True,
                    "group_population_reconciles": grouped[0] == counts["usable_context"],
                    "app_population_reconciles": c.execute(
                        "SELECT coalesce(sum(total),0) FROM app_summary"
                    ).fetchone()[0]
                    == grouped[0],
                    "license_manifest_present": bool(source.sha256 and ODBL and DBCL),
                    "private_tables_absent": c.execute(
                        "SELECT count(*) FROM sqlite_master WHERE type='table'"
                    ).fetchone()[0]
                    == 3,
                }
                samples = c.execute(
                    "SELECT appid FROM app_summary ORDER BY appid LIMIT 3"
                ).fetchall()
                for (sample_appid,) in samples:
                    sample = c.execute(
                        "SELECT sum(n),min(first),max(last) FROM groups WHERE appid=?",
                        (sample_appid,),
                    ).fetchone()
                    if (
                        not sample
                        or not sample[0]
                        or not 1262304000 <= sample[1] <= sample[2] <= now + 86400
                    ):
                        raise ValidationError("invalid cache readback")
                manifest["readback"]["representative_app_queries"] = len(samples)
                manifest["cache_bytes"] = staging.stat().st_size
                c.execute("UPDATE manifest SET value=?", (json.dumps(manifest, sort_keys=True),))
                validate_manifest(c, manifest, full=True)
                monitor()
                c.close()
                if _extension is not None:
                    staging = _extension.finish(staging, manifest)
                checkpoint(counts["total"])
                if publication:
                    _publish(staging, cache)
                return manifest
            except (sqlite3.Error, tarfile.TarError, EOFError, gzip.BadGzipFile, QualificationStop):
                raise ValidationError("invalid or resource-limited report generation") from None
            finally:
                diagnostics.update(
                    processing_stage="records" if parser and parser.depth else "archive_or_summary",
                    compressed_position=compressed.count if compressed else 0,
                    expanded_position=expanded.count if expanded else 0,
                    json_member_position=getattr(parser.source, "count", 0) if parser else 0,
                    nesting_depth=parser.depth if parser else 0,
                    record_bytes=parser.record_bytes if parser else 0,
                    emitted_record_lower_bound=counts["materialized"] + counts["oversized"],
                    read_ahead="Positions include read-ahead, not exact failure indexes.",
                )
                c.close()


def _publish(staging: Path, cache: Path) -> None:
    with staging.open("rb") as saved:
        os.fsync(saved.fileno())
        staged_identity = os.fstat(saved.fileno())
    current = cache / "reports.sqlite3"
    previous = staging.parent / "previous.sqlite3"
    if current.exists():
        os.link(current, previous)
    fd = os.open(cache, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.replace(staging, current)
        os.fsync(fd)
    except BaseException:
        # Cancellation may arrive after rename(2) commits but before Python
        # returns from replace(). Roll back only this writer's published inode.
        if current.exists() and os.path.samestat(staged_identity, current.lstat()):
            if previous.exists():
                os.replace(previous, current)
            else:
                current.unlink(missing_ok=True)
            os.fsync(fd)
        raise
    finally:
        os.close(fd)


def ordinary_cache_allowed(c: sqlite3.Connection, prefix: str = "") -> bool:
    """Fail closed on real qualification generations in ordinary instances."""
    try:
        if prefix not in ("", "report_cache."):
            return False
        rows = c.execute(f"SELECT value FROM {prefix}manifest LIMIT 2").fetchall()
        if len(rows) != 1:
            return False
        m = json.loads(rows[0][0])
        if not isinstance(m, dict):
            return False
        version = c.execute(f"PRAGMA {prefix}user_version").fetchone()[0]
        expected = {1: "sc-synthetic-v1", 2: 2, 3: "sc-proton-outcomes-v3", 5: 5}
        if version not in expected or m.get("schema") != expected[version]:
            return False
        if m.get("schema") == 5:
            from steamcompass.restricted_outcomes import validate

            # Qualified real derivatives are never selectable by ordinary instances.
            validate(c, m)
            return m.get("synthetic") is True
        if m.get("schema") == "sc-proton-outcomes-v3":
            from steamcompass.proton_outcomes import manifest_allowed

            return manifest_allowed(m)
        if m.get("schema") == 2:
            validate_manifest(c, m, prefix=prefix)
            return m.get("synthetic") is True
        c.execute(f"SELECT appid,stamp,outcome,n FROM {prefix}reports LIMIT 0")
        return bool(
            m.get("schema") == "sc-synthetic-v1"
            and str(m.get("identity", "")).startswith("synthetic:")
        )
    except (
        sqlite3.Error,
        TypeError,
        ValueError,
        IndexError,
        KeyError,
        RecursionError,
        AttributeError,
    ):
        return False


def evidence(cache: Path, appid: int, now: float) -> dict[str, Any] | None:
    path = cache / "reports.sqlite3"
    try:
        c = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        if not ordinary_cache_allowed(c):
            return None
        return field_evidence(c, appid, now, attached=False)
    finally:
        c.close()


def field_evidence(
    c: sqlite3.Connection, appid: int, now: float, *, attached: bool
) -> dict[str, Any] | None:
    prefix = "report_cache." if attached else ""
    try:
        m = json.loads(c.execute(f"SELECT value FROM {prefix}manifest").fetchone()[0])
        r = c.execute(
            f"SELECT total,latest,distinct_content,earliest FROM {prefix}app_summary WHERE appid=?",
            (appid,),
        ).fetchone()
        if not r:
            return None
        variants = [
            v[0]
            for v in c.execute(
                'SELECT DISTINCT execution||" / "||variant||" / "||version '
                f"FROM {prefix}groups WHERE appid=? ORDER BY 1 LIMIT 12",
                (appid,),
            )
        ]
        return {
            "generation": m["source"]["identity"],
            "date": datetime.fromtimestamp(r[1], UTC).strftime("%d %b %Y · %H:%M UTC"),
            "state": "Obsolete context evidence"
            if now - r[1] > 365 * 86400
            else "Context evidence · outcome unqualified",
            "total": r[0],
            "distinct_content": r[2],
            "versions": variants,
            "earliest": datetime.fromtimestamp(r[3], UTC).strftime("%d %b %Y · %H:%M UTC"),
            "contexts": [
                dict(
                    zip(
                        ("execution", "variant", "version", "os", "gpu", "occurrences"),
                        row,
                        strict=True,
                    )
                )
                for row in c.execute(
                    f"SELECT execution,variant,version,os,gpu,sum(n) FROM {prefix}groups "
                    "WHERE appid=? "
                    "GROUP BY execution,variant,version,os,gpu "
                    "ORDER BY sum(n) DESC,execution,variant,version,os,gpu LIMIT 12",
                    (appid,),
                )
            ],
            "method_url": m["method_url"],
            "dataset_conflicted": m["counts"]["conflicting"],
            "dataset_usable": m["counts"]["usable_context"],
            "dataset_base_rejected": m["counts"]["base_structure_rejected"],
            "attribution": ATTRIBUTION,
            "counts": {"works": None, "problems": None, "fails": None},
            "field_only": True,
            "dataset_total": m["counts"]["total"],
            "dataset_oversized": m["counts"]["oversized"],
            "dataset_unqualified": m["counts"]["semantic_unqualified"],
            "transform": m["transform"],
            "source_url": SOURCE,
            "licenses": (ODBL, DBCL),
            "retrieved": m["source"]["retrieved"],
            "imported": datetime.fromisoformat(m["imported"]).strftime("%d %b %Y · %H:%M UTC"),
        }
    except (sqlite3.Error, KeyError, TypeError, ValueError, OverflowError):
        return None


def validate_manifest(
    c: sqlite3.Connection, m: dict[str, Any], *, prefix: str = "", full: bool = False
) -> None:
    """Versioned metadata checks on reads; complete table/accounting checks before publication."""
    if prefix not in ("", "report_cache."):
        raise ValidationError("invalid cache manifest")
    try:
        if type(m["schema"]) is not int or m["schema"] != 2 or m["transform"] != TRANSFORM:
            raise ValueError
        source = Source(**m["source"])
        source.validate()
        if type(m["synthetic"]) is not bool or m["synthetic"] != source.synthetic:
            raise ValueError
        if (
            m["attribution"] != ATTRIBUTION
            or m["database_license"] != ODBL
            or m["contents_license"] != DBCL
            or m["source_url"] != SOURCE
            or m["method_url"] != METHOD_URL
        ):
            raise ValueError
        imported = datetime.fromisoformat(m["imported"])
        if imported.tzinfo is None or imported.utcoffset() != UTC.utcoffset(imported):
            raise ValueError
        for name in (
            "group_population",
            "group_distinct_population",
            "distinct_eligible_canonical",
            "unknown_outcomes",
            "coarse_repeated",
        ):
            if type(m[name]) is not int or m[name] < 0:
                raise ValueError
        counts = m["counts"]
        names = (
            "total",
            "materialized",
            "oversized",
            "partial_fields",
            "usable_context",
            "context_excluded",
            "semantic_unqualified",
            "conflicting",
            "distinct_content",
            "repeated_content",
            "coarse_distinct",
            "base_structure_rejected",
            "unsupported_contracts",
        )
        n = {k: counts.get(k, 0) for k in names}
        if any(type(v) is not int or v < 0 for v in n.values()):
            raise ValueError
        if (
            n["total"] != n["materialized"] + n["oversized"]
            or n["materialized"] != n["partial_fields"] + n["semantic_unqualified"]
            or n["partial_fields"] != n["usable_context"] + n["conflicting"]
            or n["context_excluded"] != n["semantic_unqualified"] + n["conflicting"]
            or n["semantic_unqualified"]
            != n["base_structure_rejected"] + n["unsupported_contracts"]
            or n["distinct_content"] + n["repeated_content"] != n["materialized"]
            or n["usable_context"] != m["group_population"]
            or not 0 <= m["group_distinct_population"] <= n["usable_context"]
            or m["distinct_eligible_canonical"] != m["group_distinct_population"]
            or n["coarse_distinct"] + m["coarse_repeated"] != n["usable_context"]
            or m["unknown_outcomes"] != n["usable_context"]
            or m["outcome_semantics_qualified"] is not False
        ):
            raise ValueError
        q = m["quarantine"]
        if (
            q["encountered"] != n["total"]
            or q["materialized"] != n["materialized"]
            or q["oversized"] != n["oversized"]
            or q["syntax_failures"]
            or q.get("numeric_failures", 0)
        ):
            raise ValueError
        oversized_pass = n["oversized"] <= 1000 and n["oversized"] * 1000 <= n["total"]
        context_pass = context_policy(n["materialized"], n["context_excluded"])
        if m["context_policy"] != {
            "maximum_excluded": 1000,
            "fraction_denominator": 1000,
            "passed": context_pass,
        }:
            raise ValueError
        expected = bool(oversized_pass and context_pass and n["usable_context"])
        if type(m["publication_eligible"]) is not bool or m["publication_eligible"] != expected:
            raise ValueError
        for name, denominator in (
            ("field_unknown_counts", n["usable_context"]),
            ("partial_field_unknown_counts", n["partial_fields"]),
        ):
            if any(
                k not in COLUMNS or type(v) is not int or not 0 <= v <= denominator
                for k, v in m[name].items()
            ):
                raise ValueError
        if full:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables != {"groups", "app_summary", "manifest"}:
                raise ValueError
            population = c.execute(
                "SELECT coalesce(sum(n),0),coalesce(sum(distinct_n),0) FROM groups"
            ).fetchone()
            summary = c.execute(
                "SELECT coalesce(sum(total),0),coalesce(sum(distinct_content),0) FROM app_summary"
            ).fetchone()
            if (
                population != (n["usable_context"], m["group_distinct_population"])
                or summary != population
            ):
                raise ValueError
            if c.execute(
                'SELECT count(*) FROM groups WHERE conflict<>0 OR outcome<>"unknown" '
                "OR n<1 OR distinct_n<0 OR distinct_n>n"
            ).fetchone()[0]:
                raise ValueError
            saved = json.loads(c.execute("SELECT value FROM manifest").fetchone()[0])
            if saved != m:
                raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, sqlite3.Error):
        raise ValidationError("invalid cache manifest") from None


def dataset_health(cache: Path) -> dict[str, Any] | None:
    """Global public-dataset provenance only; never personal membership or game IDs."""
    try:
        c = sqlite3.connect((cache / "reports.sqlite3").as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        if not ordinary_cache_allowed(c):
            return None
        m = json.loads(c.execute("SELECT value FROM manifest").fetchone()[0])
        if m.get("schema") != 2:
            return None
        return {
            k: m[k]
            for k in ("source", "counts", "transform", "method_url", "conflict_reasons", "imported")
        }
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        return None
    finally:
        c.close()
