"""One authorized November application-normalization qualification; never ordinary activation."""

import hashlib
import os
import shutil
import signal
import sqlite3
import time
from pathlib import Path

from steamcompass.proton_cache import (
    Source,
    build_generation,
    disposable_area,
    ordinary_cache_allowed,
    validate_manifest,
)
from steamcompass.records import ValidationError
from tools import qualify_protondb as base
from tools.continue_protondb import durable_save, limits
from tools.continue_protondb import safe_label as historical_label
from tools.proton_synthetic import fixture
from tools.qualification_io import QualificationStop, deadline, open_response, utc

OUTPUT = Path("docs/phase-2b-final-evidence/context-final.json")
PIN = tuple(base.ARCHIVES[1])
OLD = tuple(
    Path("docs/phase-2b-qualification") / (n + ".json")
    for n in ("reviews", "protondb", "continuation", "quarantine", "semantic")
)

MEMBER = {"name": "reports_piiremoved.json", "bytes": 536876505, "type": "regular JSON"}


def safe_label(exc):
    labels = {
        "context exclusion count exceeded",
        "invalid cache manifest",
        "unsafe materialized numeric value",
        "invalid quarantine JSON",
        "report nesting exceeded",
        "duplicate report field",
        "report object required",
        "report storage exceeds budget",
        "report RSS ceiling exceeded",
        "report deadline exceeded",
        "unexpected report archive member",
        "invalid report padding",
        "truncated report archive trailer",
        "report archive checksum mismatch",
        "invalid cache readback",
        "invalid or resource-limited report generation",
        "insufficient report staging disk space",
        "invalid source manifest",
        "inactive disposable qualification area",
        "operational real-cache activation remains gated",
    }
    return (
        str(exc)
        if isinstance(exc, ValidationError) and str(exc) in labels
        else historical_label(exc)
    )


def acquire_once(directory, pin, row, report, output):
    if row["acquisition_attempts"] or report["request_count"] >= 1:
        raise QualificationStop("acquisition authority exhausted")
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
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in OLD}
    report = {
        "authorization": "november-context-final-2026-12-01",
        "request_count": 0,
        "maximum_requests": 1,
        "automatic_retries": 0,
        "original_ledger_sha256": hashes,
        "status": "running",
        "archives": [],
        "ordinary_cache_activated": False,
    }
    try:
        durable_save(output, report, exclusive=True)
    except FileExistsError:
        raise SystemExit(
            "Final context ledger exists; request authority cannot be renewed"
        ) from None
    area = None
    old_signal = signal.getsignal(signal.SIGTERM)

    def terminate(signum, frame):
        raise QualificationStop("termination requested")

    signal.signal(signal.SIGTERM, terminate)
    try:
        report["enforced_process_limits"] = limits()
        with disposable_area() as area:
            # Prior generation contains only authored data, never personal records.
            prior_path, prior_source = fixture(area.path, 12000)
            prior = build_generation(prior_path, area, prior_source)
            if not prior["publication_eligible"]:
                raise QualificationStop("prior synthetic generation failed")
            cache = area.path / "licensed-cache" / "reports.sqlite3"
            prior_inode = cache.stat().st_ino
            with sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True) as reader:
                reader.execute("BEGIN")
                prior_count = reader.execute("SELECT sum(n) FROM groups").fetchone()[0]
                row = {"label": PIN[0], "acquisition_attempts": [], "state": "pending"}
                report["archives"].append(row)
                path = acquire_once(area.path, PIN, row, report, output)
                member = base.member_pin(path)
                if member != MEMBER:
                    raise QualificationStop("November member size mismatch")
                row["member"] = member
                durable_save(output, report)
                source = Source(
                    "protondb:2026-11",
                    PIN[4],
                    member["name"],
                    member["bytes"],
                    base.COMMIT,
                    "reports/" + PIN[1],
                    utc(),
                )
                row["stage"] = "final context generation and isolated publication"
                print("Final November pins verified; bounded context pipeline starting", flush=True)
                with deadline(900):
                    manifest = build_generation(path, area, source, diagnostics=row)
                    report["disposable_cache_published"] = manifest["publication_eligible"]
                    if manifest["publication_eligible"]:
                        current = sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True)
                        try:
                            validate_manifest(current, manifest, full=True)
                            readback = {
                                "actual_replacement": cache.stat().st_ino != prior_inode,
                                "old_reader_preserved": reader.execute(
                                    "SELECT sum(n) FROM groups"
                                ).fetchone()[0]
                                == prior_count,
                                "ordinary_selection_refused": not ordinary_cache_allowed(current),
                                "published_usable_population": current.execute(
                                    "SELECT sum(total) FROM app_summary"
                                ).fetchone()[0],
                                "manifest_source_matches": source.sha256
                                == manifest["source"]["sha256"],
                                "representative_public_queries": 0,
                            }
                            for (appid,) in current.execute(
                                "SELECT appid FROM app_summary ORDER BY appid LIMIT 3"
                            ):
                                n = current.execute(
                                    "SELECT sum(n) FROM groups WHERE appid=? AND conflict=0 "
                                    "AND outcome='unknown'",
                                    (appid,),
                                ).fetchone()[0]
                                if not n:
                                    raise QualificationStop("published context readback failed")
                                readback["representative_public_queries"] += 1
                            if not all(readback.values()):
                                raise QualificationStop("published context readback failed")
                            report["publication_readback"] = readback
                        finally:
                            current.close()
                    elif cache.stat().st_ino != prior_inode:
                        raise QualificationStop("failed generation replaced prior")
                row["result"] = manifest
                row["state"] = "complete"
                report["status"] = (
                    "complete" if manifest["publication_eligible"] else "context_hold"
                )
                report["readback"] = manifest["readback"]
    except BaseException as exc:
        report["status"] = "stopped"
        # No error body/raw input or arbitrary provider field is ever emitted.
        report["failure_label"] = safe_label(exc)
        if report["archives"]:
            report["archives"][-1]["state"] = "stopped"
    finally:
        signal.signal(signal.SIGTERM, old_signal)
        report["finished"] = utc()
        report["memory"] = base.memory()
        report["temporary_directory_removed"] = area is None or not area.path.exists()
        report["original_ledgers_unchanged"] = all(
            hashlib.sha256(Path(p).read_bytes()).hexdigest() == h for p, h in hashes.items()
        )
        durable_save(output, report)
        print(
            "Final context qualification",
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

    if sys.argv[1:] != ["--authorized-context-final-2026-12-01"]:
        raise SystemExit("Distinct final context qualification authorization required")
    raise SystemExit(0 if run()["status"] == "complete" else 2)
