"""One authorized November application-normalization qualification; never ordinary activation."""

import hashlib
import os
import shutil
import signal
import time
from pathlib import Path

from steamcompass.proton_cache import Source, build_generation, disposable_area
from steamcompass.records import ValidationError
from tools import qualify_protondb as base
from tools.continue_protondb import durable_save, limits
from tools.continue_protondb import safe_label as historical_label
from tools.qualification_io import QualificationStop, deadline, open_response, utc

OUTPUT = Path("docs/phase-2b-qualification/semantic.json")
PIN = tuple(base.ARCHIVES[1])
OLD = tuple(
    Path("docs/phase-2b-qualification") / (n + ".json")
    for n in ("reviews", "protondb", "continuation", "quarantine")
)


def safe_label(exc):
    labels = {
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
        "authorization": "november-semantic-disposable-2026-12-01",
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
        raise SystemExit("Semantic ledger exists; request authority cannot be renewed") from None
    area = None
    old_signal = signal.getsignal(signal.SIGTERM)

    def terminate(signum, frame):
        raise QualificationStop("termination requested")

    signal.signal(signal.SIGTERM, terminate)
    try:
        report["enforced_process_limits"] = limits()
        with disposable_area() as area:
            row = {"label": PIN[0], "acquisition_attempts": [], "state": "pending"}
            report["archives"].append(row)
            path = acquire_once(area.path, PIN, row, report, output)
            member = base.member_pin(path)
            if member != {
                "name": "reports_piiremoved.json",
                "bytes": 536876505,
                "type": "regular JSON",
            }:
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
            row["stage"] = "application normalization and disposable cache"
            print("November pins verified; application pipeline starting", flush=True)
            with deadline(900):
                manifest = build_generation(path, area, source, diagnostics=row)
            # Manifest contains only safe aggregate/typed source facts; no game-level data.
            row["result"] = manifest
            row["state"] = "complete"
            report["status"] = "complete" if manifest["publication_eligible"] else "semantic_hold"
            report["disposable_cache_published"] = manifest["publication_eligible"]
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
            "Semantic qualification",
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

    if sys.argv[1:] != ["--authorized-november-semantic-2026-12-01"]:
        raise SystemExit("Distinct November semantic qualification authorization required")
    raise SystemExit(0 if run()["status"] == "complete" else 2)
