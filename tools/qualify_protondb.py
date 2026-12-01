"""Authorized private A+B qualification only: aggregate characterization, no cache activation.

Exact content HMACs exist only in protected transient SQLite, with a memory-only random
key destroyed at exit. No reporter identity, hardware string or free text is retained.
"""

import gzip
import hashlib
import hmac
import json
import os
import re
import resource
import shutil
import sqlite3
import tarfile
import time
from collections import Counter
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

import ijson

from steamcompass.community import Bounded, Slice, UniqueObject, exact
from steamcompass.records import ValidationError
from tools.protondb_fields import field_types
from tools.qualification_io import QualificationStop, deadline, open_response, save, spacing, utc

# Public immutable identity/digest, not a credential.
# pragma: allowlist nextline secret
COMMIT = "beb766004cd58e386e59e85e86f5212728f86a63"
ORIGIN = "https://raw.githubusercontent.com/bdefore/protondb-data/" + COMMIT + "/reports/"
ARCHIVES = [
    (
        "october",
        "reports_oct1_2026.tar.gz",
        71531147,
        # Public immutable identity/digest, not a credential.
        # pragma: allowlist nextline secret
        "7464b5d6d382ca525b80bcbd20cefc16bb35f4ba",
        # Established public archive digest from the accepted failed-run evidence.
        # pragma: allowlist nextline secret
        "6f08003de88ede39f30c5040849072f59cb723ef9768851645edb34e4e45dbd6",
        1,
    ),
    (
        "november",
        "reports_nov1_2026.tar.gz",
        72586929,
        # Public immutable identity/digest, not a credential.
        # pragma: allowlist nextline secret
        "f7cc83789b70458f5bae84fbce59fa14099db918",
        # Public immutable identity/digest, not a credential.
        # pragma: allowlist nextline secret
        "1b32ce9a5a2a6568549109b11625fa27bab840060b1623a68c3ee6ab593f4101",
        2,
    ),
]
OUTPUT = Path("docs/phase-2b-qualification/protondb.json")
STORAGE = 256 * 1024**2


def memory():
    lines = Path("/proc/self/status").read_text().splitlines()
    return {
        key: int(next(s.split()[1] for s in lines if s.startswith(key + ":"))) * 1024
        for key in ("VmRSS", "VmHWM")
    }


def enforce(directory):
    if memory()["VmRSS"] > 1024**3:
        raise QualificationStop("RSS ceiling exceeded")
    databases = sum(p.stat().st_size for p in directory.glob("*.sqlite3"))
    journals = sum(p.stat().st_size for p in directory.glob("*.sqlite3-journal"))
    if databases > STORAGE or journals > 16 * 1024**2:
        raise QualificationStop("analysis staging budget exceeded")
    return databases, journals


def acquire(directory, pin, row, report):
    label, name, size, blob, sha, mask = pin
    path = directory / name
    if shutil.disk_usage(directory).free < 2 * 1024**3:
        raise QualificationStop("2 GiB free-space preflight failed")
    last = None
    for attempt in range(2):
        spacing(last)
        row["acquisition_attempts"].append({"started": utc(), "state": "intent"})
        save(OUTPUT, report)
        last = time.monotonic()
        try:
            digest = hashlib.sha256()
            git = hashlib.sha1(b"blob " + str(size).encode() + b"\0", usedforsecurity=False)
            count = 0
            with deadline(600), open_response(ORIGIN + name, 30) as response, path.open("wb") as f:
                if (
                    response.status != 200
                    or response.geturl() != ORIGIN + name
                    or response.headers.get("Content-Encoding", "identity") != "identity"
                ):
                    raise QualificationStop("unexpected archive response")
                for chunk in iter(lambda: response.read(65536), b""):
                    count += len(chunk)
                    if count > 96 * 1024**2 or count > size:
                        raise QualificationStop("compressed-byte limit exceeded")
                    digest.update(chunk)
                    git.update(chunk)
                    f.write(chunk)
                    enforce(directory)
                f.flush()
                os.fsync(f.fileno())
            if (
                count != size
                or git.hexdigest() != blob
                or (sha is not None and digest.hexdigest() != sha)
            ):
                raise QualificationStop("archive size or digest identity mismatch")
            row.update(
                compressed_bytes=count,
                git_blob=git.hexdigest(),
                sha256=digest.hexdigest(),
                download_seconds=round(time.monotonic() - last, 3),
            )
            row["acquisition_attempts"][-1]["state"] = "verified"
            save(OUTPUT, report)
            return path
        except Exception as exc:
            path.unlink(missing_ok=True)
            reason = str(exc) if isinstance(exc, QualificationStop) else "transport failure"
            row["acquisition_attempts"][-1].update(state="stopped", reason=reason)
            save(OUTPUT, report)
            if attempt or reason not in (
                "transport failure",
                "HTTP 408",
                "HTTP 500",
                "HTTP 502",
                "HTTP 503",
                "HTTP 504",
            ):
                raise QualificationStop(reason) from None
    raise QualificationStop("acquisition budget exhausted")


def header(expanded):
    info = tarfile.TarInfo.frombuf(exact(expanded, 512), "utf-8", "strict")
    name = PurePosixPath(info.name)
    if (
        not info.isreg()
        or info.issparse()
        or name.is_absolute()
        or ".." in name.parts
        or not re.fullmatch(r"[A-Za-z0-9_./-]{1,128}\.json", info.name)
    ):
        raise QualificationStop("unexpected or unsafe archive header")
    if not 2 <= info.size <= 550 * 1024**2:
        raise QualificationStop("JSON member byte ceiling exceeded")
    return info


def member_pin(path):
    with gzip.open(path, "rb") as gz:
        info = header(Bounded(gz, 600 * 1024**2))
        return {"name": info.name, "bytes": info.size, "type": "regular JSON"}


def typename(v):
    return (
        "null"
        if v is None
        else "boolean"
        if type(v) is bool
        else "integer"
        if type(v) is int
        else "number"
        if isinstance(v, float)
        else "string"
        if isinstance(v, str)
        else "object"
        if isinstance(v, dict)
        else "array"
        if isinstance(v, list)
        else "other"
    )


def appid_of(record):
    app = record.get("app")
    if not isinstance(app, dict):
        return None
    candidates = [app.get(k) for k in ("appid", "appId", "steam", "steamAppId", "steamAppID")]
    for value in list(candidates):
        if isinstance(value, dict):
            candidates.extend(value.get(k) for k in ("appid", "appId", "id"))
    ids = set()
    for value in candidates:
        if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 10:
            value = int(value)
        if type(value) is int and 1 <= value <= 2**32 - 1:
            ids.add(value)
    return next(iter(ids)) if len(ids) == 1 else None


def bucket(value, options):
    return (
        value
        if isinstance(value, str) and value in options
        else "missing"
        if value is None
        else "other"
    )


def hardware(value):
    if not isinstance(value, str) or not value:
        return "missing"
    value = value.lower()
    return next((s for s in ("nvidia", "amd", "intel", "apple", "mesa") if s in value), "other")


def analyze(
    path,
    pinned,
    c,
    key,
    mask,
    row,
    directory,
    *,
    digests=None,
    manage_deadline=True,
    quarantine=False,
):
    start = time.monotonic()
    counts = Counter(
        total=0, structurally_valid=0, invalid=0, semantic_normalized=0, semantic_unqualified=0
    )
    row["partial_counts"] = counts
    fields = Counter()
    outcomes = Counter()
    generations = Counter()
    units = Counter()
    dates = {}
    shapes = Counter()
    context = {
        k: Counter() for k in ("os", "gpu", "cpu", "driver", "proton_variant", "proton_major")
    }
    now = time.time()
    max_db = max_journal = 0
    expanded = sliced = bounded = gz = None
    stage = "header"
    parser = None

    def capture():
        # Positions include compressed/JSON parser read-ahead, never an exact record index.
        prior = row.get("diagnostics", {})
        try:
            disk = sum(p.stat().st_size for p in directory.glob("*.sqlite3"))
            logical = (
                c.execute("PRAGMA page_count").fetchone()[0]
                * c.execute("PRAGMA page_size").fetchone()[0]
            )
        except (OSError, sqlite3.Error):
            disk = logical = None
        compressed = (
            gz.fileobj.tell()
            if gz is not None and gz.fileobj is not None
            else prior.get("compressed_position")
        )
        row["diagnostics"] = {
            "stage": stage,
            "parse_elapsed_seconds": round(time.monotonic() - start, 3),
            "compressed_position": compressed,
            "expanded_position": expanded.count if expanded else 0,
            "json_member_position": bounded.count if bounded else 0,
            "nesting_depth": parser.depth if parser else bounded.depth if bounded else 0,
            "record_bytes": parser.record_bytes
            if parser
            else bounded.record_bytes
            if bounded
            else 0,
            "emitted_record_lower_bound": counts["total"],
            "database_file_bytes": disk,
            "database_logical_bytes": logical,
            "database_observed_high_water": max(
                prior.get("database_observed_high_water", 0), disk or 0, logical or 0
            ),
            **memory(),
        }

    try:
        with deadline(900) if manage_deadline else nullcontext(), gzip.open(path, "rb") as gz:
            try:
                expanded = Bounded(gz, 600 * 1024**2)
                info = header(expanded)
                if info.name != pinned["name"] or info.size != pinned["bytes"]:
                    raise QualificationStop("member pin changed")
                sliced = Slice(expanded, info.size)
                bounded = Bounded(
                    sliced, 550 * 1024**2, record=0 if quarantine else 128 * 1024, depth=16
                )
                if quarantine:
                    from tools.quarantine_json import Reports

                    parser = Reports(bounded, monitor=lambda: enforce(directory))
                    row["quarantine"] = parser.stats
                stage = "records"
                c.execute("BEGIN")
                records = (
                    parser
                    if parser is not None
                    else ijson.items(bounded, "item", use_float=True, map_type=UniqueObject)
                )
                for record in records:
                    counts["total"] += 1
                    if parser is not None and record is None:
                        enforce(directory)
                        continue
                    counts["semantic_unqualified"] += 1
                    if counts["total"] > 5_000_000:
                        raise QualificationStop("record count limit exceeded")
                    canonical = json.dumps(
                        record, sort_keys=True, separators=(",", ":"), ensure_ascii=True
                    ).encode()
                    exact_hash = hmac.digest(key, canonical, "sha256")
                    del canonical
                    (
                        digests.add(0, exact_hash, mask)
                        if digests is not None
                        else add_hash(c, 0, exact_hash, mask)
                    )
                    if not isinstance(record, dict):
                        counts["invalid"] += 1
                        continue
                    fields.update(field_types(record))
                    appid = appid_of(record)
                    stamp = record.get("timestamp")
                    unit = (
                        "seconds"
                        if type(stamp) in (int, float) and 1262304000 <= stamp <= now + 86400
                        else "milliseconds"
                        if type(stamp) in (int, float)
                        and 1262304000000 <= stamp <= (now + 86400) * 1000
                        else "unqualified"
                    )
                    units[unit] += 1
                    if unit != "unqualified":
                        seconds = stamp / (1000 if unit == "milliseconds" else 1)
                        dates[unit] = (
                            min(dates.get(unit, (seconds, seconds))[0], seconds),
                            max(dates.get(unit, (seconds, seconds))[1], seconds),
                        )
                    responses = record.get("responses")
                    system = record.get("systemInfo")
                    if (
                        appid is None
                        or unit == "unqualified"
                        or not isinstance(responses, dict)
                        or not isinstance(system, dict)
                    ):
                        counts["invalid"] += 1
                        generations["unqualified_structure"] += 1
                    else:
                        counts["structurally_valid"] += 1
                        c.execute(
                            "INSERT INTO apps VALUES(?,?) ON CONFLICT(appid) DO UPDATE SET "
                            "mask=mask|excluded.mask",
                            (appid, mask),
                        )
                        variant = bucket(
                            responses.get("variant"),
                            ("experimental", "ge", "native", "notListed", "official", "older"),
                        )
                        generation = (
                            "variant_2022_candidate"
                            if variant not in ("missing", "other")
                            else "questionnaire_2019_candidate"
                            if "type" in responses or "protonVersion" in responses
                            else "questionnaire_unresolved"
                        )
                        generations[generation] += 1
                        era = (
                            "pre_2019_change"
                            if seconds < 1572220800
                            else "2019_to_2022_change"
                            if seconds < 1645142400
                            else "post_2022_change"
                        )
                        shapes[(generation, era)] += 1
                        verdict = bucket(responses.get("verdict"), ("yes", "no", "unspecified"))
                        outcomes[verdict] += 1
                        os_value = system.get("os")
                        os_kind = (
                            "missing"
                            if not isinstance(os_value, str) or not os_value
                            else "linux_family"
                            if any(
                                s in os_value.lower()
                                for s in (
                                    "linux",
                                    "ubuntu",
                                    "arch",
                                    "steamos",
                                    "fedora",
                                    "debian",
                                    "manjaro",
                                    "pop!",
                                    "nixos",
                                    "gentoo",
                                    "suse",
                                )
                            )
                            else "other"
                        )
                        values = {
                            "os": os_kind,
                            "gpu": hardware(system.get("gpu")),
                            "cpu": hardware(system.get("cpu")),
                            "driver": hardware(system.get("gpuDriver")),
                            "proton_variant": variant,
                        }
                        version = responses.get("protonVersion")
                        match = (
                            re.match(r"^(\d{1,2})[.-]", version)
                            if isinstance(version, str)
                            else None
                        )
                        values["proton_major"] = match[1] if match else "unqualified"
                        for k, v in values.items():
                            context[k][v] += 1
                        coarse = (appid, stamp, unit, generation, verdict, *values.values())
                        add_observation(
                            c,
                            digests,
                            1,
                            hmac.digest(
                                key, json.dumps(coarse, separators=(",", ":")).encode(), "sha256"
                            ),
                            mask,
                        )
                        (
                            digests.add(2, exact_hash, mask)
                            if digests is not None
                            else add_hash(c, 2, exact_hash, mask)
                        )
                    if counts["total"] % 1000 == 0:
                        capture()
                        c.execute("COMMIT")
                        db, journal = enforce(directory)
                        row["observed_resources"] = {
                            "database_bytes": db,
                            "journal_bytes": journal,
                            **memory(),
                        }
                        max_db = max(max_db, db)
                        max_journal = max(max_journal, journal)
                        c.execute("BEGIN")
                c.execute("COMMIT")
                stage = "trailer"
                if sliced.remaining or any(exact(expanded, (-info.size) % 512)):
                    raise QualificationStop("truncated member or invalid padding")
                trailer = 0
                while chunk := expanded.read(65536):
                    trailer += len(chunk)
                    if any(chunk):
                        raise QualificationStop("unexpected additional TAR content")
                if trailer < 1024 or trailer % 512:
                    raise QualificationStop("invalid TAR trailer")
                row["expanded_bytes"] = expanded.count
            finally:
                capture()
    finally:
        capture()
    db, journal = enforce(directory)
    row.update(
        counts=dict(counts),
        timestamp_units=dict(units),
        timestamp_ranges={
            unit: {
                "min_utc": datetime.fromtimestamp(v[0], UTC).isoformat(),
                "max_utc": datetime.fromtimestamp(v[1], UTC).isoformat(),
            }
            for unit, v in dates.items()
        },
        field_type_coverage=[
            {"field": f, "type": t, "count": n} for (f, t), n in sorted(fields.items())
        ],
        context_coverage={k: dict(v) for k, v in context.items()},
        qualitative_verdict_coverage=dict(outcomes),
        structural_generations=dict(generations),
        transition_cross_tab=[
            {"shape": g, "timestamp_era": era, "count": n} for (g, era), n in sorted(shapes.items())
        ],
        parse_seconds=round(time.monotonic() - start, 3),
        peak_rss_bytes=memory()["VmHWM"],
        staging_bytes=max(max_db, db),
        journal_observed_bytes=max(max_journal, journal),
        appid_coverage=c.execute("SELECT count(*) FROM apps WHERE mask & ?", (mask,)).fetchone()[0],
    )
    if parser is not None:
        row["quarantine_policy_passed"] = parser.accepted()
        row["quarantine"]["exclusion_percent"] = (
            100 * parser.stats["oversized"] / counts["total"] if counts["total"] else 0
        )
        row["accounting"] = {
            "total_encountered": parser.stats["encountered"],
            "fully_materialized": parser.stats["materialized"],
            "oversized_quarantined": parser.stats["oversized"],
            "json_syntax_failures": parser.stats["syntax_failures"],
            "structurally_accepted": counts["structurally_valid"],
            "structurally_rejected": counts["invalid"],
            "structurally_unassessed_oversized": parser.stats["oversized"],
            "semantically_normalized": counts["semantic_normalized"],
            "semantically_unqualified_materialized": counts["semantic_unqualified"],
            "semantically_unassessed_oversized": parser.stats["oversized"],
        }
        assert (
            counts["total"]
            == parser.stats["encountered"]
            == (parser.stats["materialized"] + parser.stats["oversized"])
        )
        assert counts["structurally_valid"] + counts["invalid"] == parser.stats["materialized"]
        row["analysis_population"] = {
            "exact_content": parser.stats["materialized"],
            "coarse_and_eligible_exact_content": counts["structurally_valid"],
            "excluded_oversized_unknown_attributes": parser.stats["oversized"],
        }
    col = "oct" if mask == 1 else "nov"
    if digests is not None:
        row["duplicates"] = digests.duplicates(mask)
        row["characterization_complete"] = True
        return
    row["duplicates"] = {
        kind: {
            "distinct": c.execute(
                f"SELECT count(*) FROM hashes WHERE kind=? AND {col}>0", (i,)
            ).fetchone()[0],
            "duplicate_occurrences": c.execute(
                f"SELECT coalesce(sum({col}-1),0) FROM hashes WHERE kind=? AND {col}>0", (i,)
            ).fetchone()[0],
        }
        for i, kind in enumerate(("exact_content", "coarse_equivalent", "eligible_exact_content"))
    }


def add_observation(c, digests, kind, digest, mask):
    if digests is not None:
        digests.add(kind, digest, mask)
    else:
        add_hash(c, kind, digest, mask)


def add_hash(c, kind, digest, mask):
    c.execute(
        "INSERT INTO hashes VALUES(?,?,?,?,?) ON CONFLICT(kind,digest) DO UPDATE SET "
        "mask=mask|excluded.mask,oct=oct+excluded.oct,nov=nov+excluded.nov",
        (kind, digest, mask, int(mask == 1), int(mask == 2)),
    )


def main():
    if OUTPUT.exists():
        raise SystemExit("Existing B ledger: acquisition budget must not be reset/repeated")
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))  # actively stricter than RSS ceiling
    resource.setrlimit(resource.RLIMIT_FSIZE, (STORAGE, STORAGE))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    report = {
        "authorization": "maintainer A+B, 2026-12-01; private aggregate characterization only",
        "commit": COMMIT,
        "archives": [],
        "status": "running",
        "normalizer_called": False,
        "cache_activated": False,
        "resource_enforcement": {
            "address_space_bytes": 1024**3,
            "sqlite_bytes": STORAGE,
            "journal_mode": "memory; included in address-space/RSS ceiling; no disk journal",
            "journal_allowance_bytes": 16 * 1024**2,
            "parse_wall_seconds_per_archive": 900,
            "download_wall_seconds_per_archive": 600,
            "compressed_bytes_per_archive": 96 * 1024**2,
            "expanded_bytes_per_archive": 600 * 1024**2,
            "member_bytes": 550 * 1024**2,
            "record_bytes": 128 * 1024,
            "nesting": 16,
            "record_count": 5_000_000,
        },
    }
    save(OUTPUT, report)
    directory = None
    try:
        with TemporaryDirectory(prefix="steamcompass-qualified-private-") as temp:
            directory = Path(temp)
            key = os.urandom(32)
            c = sqlite3.connect(directory / "analysis.sqlite3", autocommit=True)
            try:
                c.execute("PRAGMA page_size=4096")
                c.execute("PRAGMA max_page_count=65536")
                c.execute("PRAGMA journal_mode=MEMORY")
                c.execute("PRAGMA cache_size=-8192")
                c.execute("PRAGMA temp_store=FILE")
                c.execute(
                    "CREATE TABLE hashes(kind INTEGER,digest BLOB,mask INTEGER,oct INTEGER,nov "
                    "INTEGER,PRIMARY KEY(kind,digest)) WITHOUT ROWID"
                )
                c.execute("CREATE TABLE apps(appid INTEGER PRIMARY KEY,mask INTEGER)")
                for pin in ARCHIVES:
                    row = {
                        "label": pin[0],
                        "path": "reports/" + pin[1],
                        "source_url": ORIGIN + pin[1],
                        "acquisition_attempts": [],
                    }
                    report["archives"].append(row)
                    save(OUTPUT, report)
                    path = acquire(directory, pin, row, report)
                    row["member"] = member_pin(path)
                    if pin[0] == "november" and row["member"]["bytes"] != 536876505:
                        raise QualificationStop("November member size differs from prior evidence")
                    save(OUTPUT, report)
                    print("B", pin[0], "verified identity and member", row["member"], flush=True)
                    analyze(path, row["member"], c, key, pin[-1], row, directory)
                    path.unlink()
                    row["raw_archive_removed"] = True
                    save(OUTPUT, report)
                    print("B", pin[0], "full aggregate characterization complete", flush=True)
                    if pin[0] == "october":
                        time.sleep(5)
                report["overlap"] = {
                    kind: {
                        "both_exports": c.execute(
                            "SELECT count(*) FROM hashes WHERE kind=? AND mask=3", (i,)
                        ).fetchone()[0],
                        "only_october": c.execute(
                            "SELECT count(*) FROM hashes WHERE kind=? AND mask=1", (i,)
                        ).fetchone()[0],
                        "only_november": c.execute(
                            "SELECT count(*) FROM hashes WHERE kind=? AND mask=2", (i,)
                        ).fetchone()[0],
                    }
                    for i, kind in enumerate(
                        ("exact_content", "coarse_equivalent", "eligible_exact_content")
                    )
                }
                report["appid_overlap"] = {
                    str(mask): c.execute(
                        "SELECT count(*) FROM apps WHERE mask=?", (mask,)
                    ).fetchone()[0]
                    for mask in (1, 2, 3)
                }
                report["status"] = "complete"
            finally:
                c.close()
    except BaseException as exc:
        report.update(
            status="stopped",
            reason=str(exc)
            if isinstance(exc, (QualificationStop, ValidationError))
            else type(exc).__name__ + " (payload omitted)",
        )
    finally:
        report["measured_process_memory"] = memory()
        report["temporary_directory_removed"] = directory is not None and not directory.exists()
        report["finished"] = utc()
        save(OUTPUT, report)
        print(
            "B",
            report["status"],
            "temporary data removed:",
            report["temporary_directory_removed"],
            flush=True,
        )


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["--authorized-a-b-2026-12-01"]:
        raise SystemExit("Explicit bounded A+B qualification authorization argument required")
    main()
    if json.loads(OUTPUT.read_text())["status"] != "complete":
        raise SystemExit(2)
