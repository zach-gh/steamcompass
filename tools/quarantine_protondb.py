"""One-shot authorized oversized-record qualification; never application import."""

import hashlib
import json
import os
import resource
import shutil
import signal
import sqlite3
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import ijson

from steamcompass.records import ValidationError
from tools import qualify_protondb as base
from tools.protondb_digests import Digests
from tools.qualification_io import QualificationStop, deadline, open_response, utc

OUTPUT = Path("docs/phase-2b-qualification/quarantine.json")
ORIGINAL = Path("docs/phase-2b-qualification/protondb.json")
DIAGNOSTIC_LEDGER = Path("docs/phase-2b-qualification/continuation.json")
REVIEW_LEDGER = Path("docs/phase-2b-qualification/reviews.json")
AUTHORIZATION = "category-b-oversized-quarantine-2026-12-01"
PINS = tuple(base.ARCHIVES)
OCTOBER_MEMBER = {"name": "reports_piiremoved.json", "bytes": 529417993, "type": "regular JSON"}
NOVEMBER_MEMBER_BYTES = 536876505


def durable_save(path, data, *, exclusive=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    target = path if exclusive else path.with_suffix(".continuation-pending")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC), 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    if not exclusive:
        os.replace(target, path)
    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def safe_label(exc):
    if isinstance(exc, ValidationError):
        labels = {
            "archive byte budget exceeded",
            "report array required",
            "report size exceeded",
            "invalid quarantine JSON",
            "report nesting exceeded",
            "report object required",
            "invalid report nesting",
            "truncated report archive",
            "duplicate report field",
        }
        return str(exc) if str(exc) in labels else "validation failure"
    if isinstance(exc, QualificationStop):
        labels = {
            "wall deadline exceeded",
            "termination requested",
            "RSS ceiling exceeded",
            "analysis staging budget exceeded",
            "2 GiB free-space preflight failed",
            "unexpected archive response",
            "compressed-byte limit exceeded",
            "archive size or digest identity mismatch",
            "unexpected or unsafe archive header",
            "JSON member byte ceiling exceeded",
            "member pin changed",
            "record count limit exceeded",
            "truncated member or invalid padding",
            "unexpected additional TAR content",
            "invalid TAR trailer",
            "established October member mismatch",
            "November member size mismatch",
            "acquisition authority exhausted",
            "duplicate-key tracking ceiling exceeded",
            "oversized exclusion count exceeded",
            "October not complete",
            "redirect forbidden",
        }
        text = str(exc)
        return (
            text
            if text in labels
            or text
            in {
                f"HTTP {n}"
                for n in (200, 301, 302, 307, 308, 400, 401, 403, 404, 408, 429, 500, 502, 503, 504)
            }
            else "qualification stopped"
        )
    if isinstance(exc, ijson.JSONError):
        return "invalid JSON stream"
    if isinstance(exc, sqlite3.Error):
        return (
            "SQLite storage ceiling reached"
            if getattr(exc, "sqlite_errorcode", 0) == sqlite3.SQLITE_FULL
            else "SQLite analysis failure"
        )
    if isinstance(exc, KeyboardInterrupt):
        return "intentional interruption"
    if isinstance(exc, MemoryError):
        return "address-space ceiling reached"
    if isinstance(exc, OSError):
        return "I/O or transport failure"
    return "unexpected " + type(exc).__name__ + "; payload omitted"


def limits():
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (base.STORAGE, base.STORAGE))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return {
        "address_space": resource.getrlimit(resource.RLIMIT_AS),
        "file_size": resource.getrlimit(resource.RLIMIT_FSIZE),
        "core_dump": resource.getrlimit(resource.RLIMIT_CORE),
    }


def acquire_once(directory, pin, row, report, output):
    if row["acquisition_attempts"] or report["request_count"] >= 2:
        raise QualificationStop("acquisition authority exhausted")
    if pin[0] == "november" and not (report["archives"][0].get("state") == "complete"):
        raise QualificationStop("October not complete")
    if shutil.disk_usage(directory).free < 2 * 1024**3:
        raise QualificationStop("2 GiB free-space preflight failed")
    path = directory / pin[1]
    start = time.monotonic()
    count = 0
    row["stage"] = "acquisition"
    row["acquisition_attempts"].append({"started": utc(), "state": "intent"})
    report["request_count"] += 1
    durable_save(output, report)  # Consumption is durable BEFORE any dispatch, even if it fails.
    digest = hashlib.sha256()
    git = hashlib.sha1(b"blob " + str(pin[2]).encode() + b"\0", usedforsecurity=False)
    try:
        with (
            deadline(600),
            open_response(base.ORIGIN + pin[1], 30) as response,
            path.open("wb") as f,
        ):
            if (
                response.status != 200
                or response.geturl() != base.ORIGIN + pin[1]
                or response.headers.get("Content-Encoding", "identity") != "identity"
            ):
                raise QualificationStop("unexpected archive response")
            for chunk in iter(lambda: response.read(65536), b""):
                count += len(chunk)
                if count > 96 * 1024**2 or count > pin[2]:
                    raise QualificationStop("compressed-byte limit exceeded")
                digest.update(chunk)
                git.update(chunk)
                f.write(chunk)
                base.enforce(directory)
            f.flush()
            os.fsync(f.fileno())
        if count != pin[2] or git.hexdigest() != pin[3] or digest.hexdigest() != pin[4]:
            raise QualificationStop("archive size or digest identity mismatch")
        row.update(compressed_bytes=count, git_blob=git.hexdigest(), sha256=digest.hexdigest())
        row["acquisition_attempts"][0]["state"] = "verified"
        return path
    except BaseException as exc:
        row["acquisition_attempts"][0].update(state="stopped", failure_label=safe_label(exc))
        raise
    finally:
        row["download_seconds"] = round(time.monotonic() - start, 3)
        row["download_diagnostics"] = {
            "stage": "acquisition",
            "compressed_position": count,
            "elapsed_seconds": row["download_seconds"],
            **base.memory(),
        }
        durable_save(output, report)


def run(output=OUTPUT):
    original = {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (ORIGINAL, REVIEW_LEDGER, DIAGNOSTIC_LEDGER)
    }
    report = {
        "authorization": AUTHORIZATION,
        # Reviewed public immutable identity, not a credential.
        # pragma: allowlist nextline secret
        "baseline": "ccf60011fc63f7e1b52a378d302322cd1a91a3e3",
        "request_count": 0,
        "maximum_additional_requests": 2,
        "automatic_retries": 0,
        "archives": [],
        "status": "running",
        "original_ledger_sha256": original,
        "normalizer_called": False,
        "cache_activated": False,
        "resource_enforcement": {
            "compressed_bytes": 96 * 1024**2,
            "expanded_bytes": 600 * 1024**2,
            "member_bytes": 550 * 1024**2,
            "record_bytes": 128 * 1024,
            "nesting": 16,
            "records": 5_000_000,
            "database_bytes": base.STORAGE,
            "journal": "memory within unchanged address-space ceiling",
            "address_space_bytes": 1024**3,
            "rss_bytes": 1024**3,
            "free_disk_bytes": 2 * 1024**3,
            "download_deadline_seconds": 600,
            "characterization_deadline_seconds": 900,
        },
        "read_ahead": (
            "Compressed/member positions include read-ahead. Emitted count is a lower bound, "
            "not exact failing-record index."
        ),
    }
    try:
        durable_save(output, report, exclusive=True)
    except FileExistsError:
        raise SystemExit(
            "Continuation ledger exists; request authority cannot be renewed"
        ) from None
    directory = None
    old_signal = signal.getsignal(signal.SIGTERM)

    def terminate(signum, frame):
        raise QualificationStop("termination requested")

    signal.signal(signal.SIGTERM, terminate)
    try:
        report["enforced_process_limits"] = limits()
        with TemporaryDirectory(prefix="steamcompass-b-quarantine-") as temporary:
            directory = Path(temporary)
            c = sqlite3.connect(directory / "analysis.sqlite3", autocommit=True)
            try:
                c.execute("PRAGMA page_size=4096")
                c.execute("PRAGMA max_page_count=65536")
                c.execute("PRAGMA cache_size=-8192")
                c.execute("PRAGMA journal_mode=MEMORY")
                c.execute(
                    "PRAGMA temp_store=MEMORY"
                )  # all transient allocation shares active 1 GiB cap
                digests = Digests(c)
                c.execute("CREATE TABLE apps(appid INTEGER PRIMARY KEY,mask INTEGER)")
                key = os.urandom(32)
                for pin in PINS:
                    if pin[0] == "november" and report["archives"][0]["state"] != "complete":
                        raise QualificationStop("October not complete")
                    row = {
                        "label": pin[0],
                        "source_commit": base.COMMIT,
                        "path": "reports/" + pin[1],
                        "expected_compressed_bytes": pin[2],
                        "expected_git_blob": pin[3],
                        "expected_sha256": pin[4],
                        "acquisition_attempts": [],
                        "state": "pending",
                    }
                    report["archives"].append(row)
                    path = acquire_once(directory, pin, row, report, output)
                    row["stage"] = "member verification"
                    row["member"] = base.member_pin(path)
                    if pin[0] == "october" and row["member"] != OCTOBER_MEMBER:
                        raise QualificationStop("established October member mismatch")
                    if pin[0] == "november" and row["member"]["bytes"] != NOVEMBER_MEMBER_BYTES:
                        raise QualificationStop("November member size mismatch")
                    durable_save(output, report)
                    print("B quarantine", pin[0], "identity/member verified", flush=True)
                    row["stage"] = "characterization"
                    if shutil.disk_usage(directory).free < 2 * 1024**3:
                        raise QualificationStop("2 GiB free-space preflight failed")
                    with deadline(900):
                        base.analyze(
                            path,
                            row["member"],
                            c,
                            key,
                            pin[-1],
                            row,
                            directory,
                            digests=digests,
                            manage_deadline=False,
                            quarantine=True,
                        )
                        if pin[0] == "november":
                            report["overlap"] = digests.overlap()
                            report["appid_overlap"] = {
                                str(mask): c.execute(
                                    "SELECT count(*) FROM apps WHERE mask=?", (mask,)
                                ).fetchone()[0]
                                for mask in (1, 2, 3)
                            }
                    if not row.get("characterization_complete"):
                        raise QualificationStop("validation failure")
                    if not row.get("quarantine_policy_passed"):
                        row["state"] = "hold"
                        report["status"] = "hold"
                        row["raw_archive_removed"] = False
                        path.unlink()
                        row["raw_archive_removed"] = True
                        durable_save(output, report)
                        break
                    row["state"] = "complete"
                    row["stage"] = "complete"
                    path.unlink()
                    row["raw_archive_removed"] = True
                    durable_save(output, report)
                    print("B quarantine", pin[0], "complete", flush=True)
                    if pin[0] == "october":
                        time.sleep(5)
                if report["status"] != "hold":
                    report["status"] = "complete"
            finally:
                c.close()
    except BaseException as exc:
        report["status"] = "stopped"
        report["failure_label"] = safe_label(exc)
        if report["archives"]:
            report["archives"][-1]["state"] = "stopped"
            report["archives"][-1]["failure_label"] = report["failure_label"]
    finally:
        signal.signal(signal.SIGTERM, old_signal)
        report["finished"] = utc()
        report["memory"] = base.memory()
        report["temporary_directory_removed"] = directory is None or not directory.exists()
        report["original_ledgers_unchanged"] = all(
            hashlib.sha256(Path(p).read_bytes()).hexdigest() == sha for p, sha in original.items()
        )
        durable_save(output, report)
        print(
            "B quarantine",
            report["status"],
            "requests",
            report["request_count"],
            "cleanup",
            report["temporary_directory_removed"],
            flush=True,
        )
    return report


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["--authorized-b-oversized-quarantine-2026-12-01"]:
        raise SystemExit("Distinct Category B oversized-record quarantine authorization required")
    raise SystemExit(0 if run()["status"] == "complete" else 2)
