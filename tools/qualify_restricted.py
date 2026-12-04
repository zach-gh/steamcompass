"""Reviewable one-shot harness. Default/fixture mode cannot dispatch real network I/O.

Real execution additionally requires a fresh external approval record bound to the exact
reviewed Git commit. No such approval is created by preflight or inferred from this file.
"""

import argparse
import fcntl
import hashlib
import json
import os
import resource
import shutil
import signal
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from steamcompass.proton_cache import (
    Source,
    build_generation,
    disposable_area,
    memory,
    ordinary_cache_allowed,
)
from steamcompass.records import ValidationError
from steamcompass.restricted_outcomes import POLICY, TRANSFORM, build_restricted, validate
from steamcompass.restricted_reconciliation import CONTRACT as VALIDATION_CONTRACT
from tools.qualification_io import open_response
from tools.restricted_fixture import NOW, fixture, prior_archive

# Reviewed public immutable source commit, not a credential.
# pragma: allowlist nextline secret
COMMIT = "beb766004cd58e386e59e85e86f5212728f86a63"
ARCHIVE = "reports/reports_nov1_2026.tar.gz"
URL = "https://raw.githubusercontent.com/bdefore/protondb-data/" + COMMIT + "/" + ARCHIVE
# Public immutable source identities, not credentials.
# pragma: allowlist nextline secret
BLOB = "f7cc83789b70458f5bae84fbce59fa14099db918"
# pragma: allowlist nextline secret
SHA = "1b32ce9a5a2a6568549109b11625fa27bab840060b1623a68c3ee6ab593f4101"
SIZE, MEMBER_SIZE = 72586929, 536876505
EXPECTED = {
    "total": 400906,
    "materialized": 400903,
    "oversized": 3,
    "context_excluded": 237,
    "unsupported_contracts": 172,
    "conflicting": 65,
    "usable_context": 400666,
    "distinct_eligible_canonical": 400499,
    "appid_coverage": 34767,
}
SCOPE = "phase4-restricted-nov2026-one-acquisition"


@dataclass(frozen=True)
class Pin:
    source: Source
    compressed: int
    blob: str
    url: str = URL


class FixtureResponse:
    status = 200
    headers = {"Content-Encoding": "identity"}

    def __init__(self, path):
        self.file = path.open("rb")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.file.close()

    def geturl(self):
        return URL

    def read(self, size):
        return self.file.read(size)


class Reservation:
    """Exclusive durable inode; existing/corrupt/failed ledgers can never renew budget."""

    def __init__(self, path: Path, row: dict[str, Any], private_area: Path | None = None):
        parent = path.parent.stat()
        if (
            not stat.S_ISDIR(parent.st_mode)
            or parent.st_uid != os.geteuid()
            or parent.st_mode & 0o077
            or path.parent.resolve() != path.parent.absolute()
        ):
            raise ValidationError("protected durable ledger parent required")
        self.path, self.row, self.private_area = path, row, private_area
        self.fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.save()
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)

    def save(self):
        payload = dict(self.row)
        if self.private_area is not None:
            payload["owned_cleanup_directory"] = str(self.private_area)
        raw = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode()
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.ftruncate(self.fd, 0)
        view = memoryview(raw)
        while view:
            written = os.write(self.fd, view)
            if written <= 0:
                raise OSError("ledger write failed")
            view = view[written:]
        os.fsync(self.fd)

    def close(self):
        os.close(self.fd)


@contextmanager
def deadline(seconds):
    started = time.monotonic()
    previous = signal.getsignal(signal.SIGALRM)
    remaining, interval = signal.getitimer(signal.ITIMER_REAL)

    def expired(signum, frame):
        raise ValidationError("qualification deadline exceeded")

    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, min(seconds, remaining) if remaining else seconds)
    try:
        yield
    finally:
        signal.signal(signal.SIGALRM, previous)
        signal.setitimer(
            signal.ITIMER_REAL,
            max(0.000001, remaining - (time.monotonic() - started)) if remaining else 0,
            interval,
        )


def acquire(pin, path, opener):
    start = time.monotonic()
    sha = hashlib.sha256()
    blob = hashlib.sha1(b"blob " + str(pin.compressed).encode() + b"\0", usedforsecurity=False)
    count = 0
    with deadline(600), opener(pin.url, 30) as response, path.open("xb") as f:
        if (
            response.status != 200
            or response.geturl() != pin.url
            or response.headers.get("Content-Encoding", "identity") != "identity"
        ):
            raise ValidationError("unexpected acquisition response")
        while chunk := response.read(65536):
            count += len(chunk)
            if count > min(96 * 1024**2, pin.compressed) or memory()["VmRSS"] > 1024**3:
                raise ValidationError("acquisition resource ceiling exceeded")
            f.write(chunk)
            sha.update(chunk)
            blob.update(chunk)
        f.flush()
        os.fsync(f.fileno())
    if (
        count != pin.compressed
        or sha.hexdigest() != pin.source.sha256
        or blob.hexdigest() != pin.blob
    ):
        raise ValidationError("acquisition identity mismatch")
    return {
        "compressed_bytes": count,
        "sha256": sha.hexdigest(),
        "git_blob": blob.hexdigest(),
        "seconds": round(time.monotonic() - start, 3),
    }


def structural_check(m, expected):
    s = m["structural"]
    actual = {
        **s["counts"],
        "distinct_eligible_canonical": s["distinct_eligible_canonical"],
        "appid_coverage": s["appid_coverage"],
    }
    if any(actual.get(k) != value for k, value in expected.items()):
        raise ValidationError("structural reconciliation failed")
    return {k: actual[k] for k in expected}


def exercise(
    pin: Pin,
    opener,
    ledger: Path,
    *,
    expected=None,
    evidence=None,
    after_publication=None,
    after_prepare=None,
    reviewed_commit=None,
):
    """Same finite pipeline for authored or separately approved pinned real source."""
    result = {
        "scope": SCOPE,
        "transform": TRANSFORM,
        "policy": POLICY,
        "validation_contract": VALIDATION_CONTRACT,
        "reviewed_commit": reviewed_commit if reviewed_commit else "synthetic-only",
        "transport": "synthetic-file" if pin.source.synthetic else "fixed-https",
        "synthetic": pin.source.synthetic,
        "request_count": 0,
        "automatic_retries": 0,
        "ordinary_cache_activated": False,
        "status": "preflight",
    }
    reservation = None
    area_path = None
    old = None
    prior = None
    cleanup_free = None
    cleanup_allocated = None
    started = time.monotonic()
    try:
        with deadline(900), disposable_area() as area:
            area_path = area.path
            # Independent authored prior generation; never select a user's prior cache.
            prior_record = {
                "app": {"steam": {"appId": 3999999}},
                "timestamp": int(NOW) - 100,
                "responses": {"variant": "official"},
                "systemInfo": {"os": "Invented Linux", "gpu": "Invented AMD"},
            }
            # A small authored prior archive uses the same offline builder; no requests.
            prior_path, prior_source = prior_archive(area.path, prior_record)
            build_generation(prior_path, area, prior_source, now=NOW)
            prior_path.unlink()
            cache = area.path / "licensed-cache" / "reports.sqlite3"
            old = sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True)
            prior = old.execute("SELECT value FROM manifest").fetchone()[0]
            if after_prepare:
                after_prepare(area)
            if shutil.disk_usage(area.path).free < 2 * 1024**3:
                raise ValidationError("2 GiB free-space preflight failed")
            # Exclusive durable reservation before the one and only transport invocation.
            result.update(
                status="reserved",
                request_count=1,
                pin={
                    "sha256": pin.source.sha256,
                    "blob": pin.blob,
                    "compressed": pin.compressed,
                    "member_bytes": pin.source.member_bytes,
                },
            )
            reservation = Reservation(ledger, result, area.path)
            raw = area.path / "source.tar.gz"
            result["acquisition"] = acquire(pin, raw, opener)
            result["identity_verified"] = True
            diagnostics = {}
            manifest = build_restricted(
                raw,
                area,
                pin.source,
                now=NOW if pin.source.synthetic else time.time(),
                diagnostics=diagnostics,
            )
            result["published_at"] = datetime.now(UTC).isoformat()
            result["atomic_disposable_publication"] = True
            result["diagnostics"] = diagnostics
            if not manifest["structural"]["publication_eligible"]:
                raise ValidationError("context policy rejected publication")
            if expected:
                result["structural_reconciliation"] = structural_check(manifest, expected)
            with closing(sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True)) as new:
                validate(new, manifest, full=True)
                result["integrity_readback"] = True
                result["independent_population_reconciliation"] = True
                result["generation_canonical_report_complete"] = True
                result["resource_readback_verified"] = True
                result["ordinary_real_selection_refused"] = (
                    not ordinary_cache_allowed(new) if not pin.source.synthetic else None
                )
                # Exercise real-refusal even in fixture mode by changing only the source
                # metadata in a separate disposable copy; never activate actual data.
                if pin.source.synthetic:
                    clone = area.path / "refusal.sqlite3"
                    with closing(sqlite3.connect(clone)) as refused:
                        new.backup(refused)
                        real = {
                            **manifest,
                            "source": {**manifest["source"], "identity": "protondb:2026-11"},
                            "synthetic": False,
                        }
                        real["structural"] = {
                            **real["structural"],
                            "source": real["source"],
                            "synthetic": False,
                        }
                        refused.execute("UPDATE manifest SET value=?", (json.dumps(real),))
                        refused.commit()
                        if ordinary_cache_allowed(refused):
                            raise ValidationError("ordinary real selection refusal failed")
                        result["ordinary_real_selection_refused"] = True
                if not result["ordinary_real_selection_refused"]:
                    raise ValidationError("ordinary real selection refusal failed")
                if old.execute("SELECT value FROM manifest").fetchone()[0] != prior:
                    raise ValidationError("old reader preservation failed")
                result["old_reader_preserved"] = True
                result["manifest"] = manifest
                if after_publication:
                    after_publication(area, new, manifest, result)
            old.close()
            old = None
            # Restart an independent disposable reader, rather than treating the
            # still-open publication connection as restart evidence.
            with closing(sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True)) as restarted:
                saved = json.loads(restarted.execute("SELECT value FROM manifest").fetchone()[0])
                validate(restarted, saved, full=True)
                if saved != manifest:
                    raise ValidationError("restart manifest mismatch")
            result["restarted_reader_verified"] = True
            cleanup_allocated = sum(
                p.stat().st_blocks * 512 for p in area.path.rglob("*") if p.is_file()
            )
            cleanup_free = shutil.disk_usage(area.path).free
            result["status"] = "complete"
    except BaseException as exc:
        if reservation is None:
            result["request_count"] = 0
        result.update(status="stopped", failure=type(exc).__name__ + " (payload omitted)")
    finally:
        if old:
            result["old_reader_preserved"] = (
                prior is not None
                and old.execute("SELECT value FROM manifest").fetchone()[0] == prior
            )
            old.close()
        result.update(
            cleanup_verified=area_path is not None and not area_path.exists(),
            complete_seconds=round(time.monotonic() - started, 3),
            memory=memory(),
        )
        if cleanup_free is not None and area_path is not None:
            after = shutil.disk_usage(area_path.parent).free
            result["cleanup_storage"] = {
                "owned_allocated_bytes_before": cleanup_allocated,
                "free_bytes_before_removal": cleanup_free,
                "free_bytes_after_removal": after,
                "free_bytes_recovered": after - cleanup_free,
                "free_space_recovery_observed": after >= cleanup_free,
            }
            # Shared filesystem activity can cause a conservative false stop;
            # retain the signed observation, never claim an exact attribution.
            if after < cleanup_free:
                result.update(status="stopped", failure="free-space recovery not observed")
        if not result["cleanup_verified"]:
            result.update(
                status="stopped", failure="owned cleanup incomplete; inspect private ledger"
            )
        if reservation:
            try:
                reservation.save()
            finally:
                reservation.close()
        if evidence:
            evidence.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def process_limits():
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (256 * 1024**2, 256 * 1024**2))


def approval_matches(approval, head):
    return (
        type(approval) is dict
        and approval.get("approved") is True
        and type(approval.get("maximum_acquisitions")) is int
        and type(approval.get("retries")) is int
        and approval
        == {
            "approved": True,
            "scope": SCOPE,
            "reviewed_commit": head,
            "transform": TRANSFORM,
            "interpretation_policy": POLICY,
            "validation_contract": VALIDATION_CONTRACT,
            "source_sha256": SHA,
            "maximum_acquisitions": 1,
            "retries": 0,
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic-preflight", action="store_true")
    parser.add_argument("--count", type=int, default=400906)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--approval-file", type=Path)
    parser.add_argument("--ledger", type=Path)
    args = parser.parse_args()

    def terminate(signum, frame):
        raise ValidationError("qualification termination requested")

    signal.signal(signal.SIGTERM, terminate)
    if args.synthetic_preflight:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory(prefix="sc-restricted-source-") as temp:
            source_path, source, blob = fixture(Path(temp), args.count)
            process_limits()
            from tools.restricted_application import application_preflight

            result = exercise(
                Pin(source, source_path.stat().st_size, blob),
                lambda url, timeout: FixtureResponse(source_path),
                Path(temp) / "synthetic-ledger.json",
                expected=EXPECTED if args.count == 400906 else None,
                evidence=args.evidence,
                after_publication=application_preflight if args.count == 400906 else None,
            )
    else:
        # No approval file is supplied/generated by tests or ordinary application paths.
        # Required fresh approval must name the exact reviewed harness Git commit.
        import subprocess

        if args.approval_file is None or args.ledger is None:
            raise SystemExit(
                "Fresh external approval and exclusive durable ledger required; no dispatch"
            )
        approval = json.loads(args.approval_file.read_text())
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if not approval_matches(approval, head):
            raise SystemExit("Approval must match exact reviewed commit/source/budget; no dispatch")
        root = Path(__file__).resolve().parents[1]
        if subprocess.run(
            ["git", "diff", "--quiet", "HEAD", "--", "src", "tools", "uv.lock", "pyproject.toml"]
        ).returncode:
            raise SystemExit("Reviewed source differs from checkout; no dispatch")
        if any(
            subprocess.check_output(
                ["git", "ls-files", "--others", "--exclude-standard", "--", folder]
            ).strip()
            for folder in ("src", "tools")
        ):
            raise SystemExit("Unreviewed implementation files present; no dispatch")
        temporary = tuple(Path(p) for p in ("/tmp", "/var/tmp", "/run", "/dev/shm"))
        if (
            args.approval_file.resolve().is_relative_to(root)
            or any(args.ledger.resolve().is_relative_to(p) for p in temporary)
            or args.ledger.resolve().is_relative_to(root)
            or args.ledger.exists()
        ):
            raise SystemExit("Fresh durable ledger outside checkout required; no dispatch")
        if (
            args.ledger.name != "phase4-restricted-nov2026.json"
            or args.ledger.parent.resolve() == args.evidence.parent.resolve()
        ):
            raise SystemExit("Dedicated durable ledger required outside evidence/cleanup area")
        source = Source(
            "protondb:2026-11",
            SHA,
            "reports_piiremoved.json",
            MEMBER_SIZE,
            COMMIT,
            ARCHIVE,
            datetime.now(UTC).isoformat(),
        )
        process_limits()
        result = exercise(
            Pin(source, SIZE, BLOB),
            open_response,
            args.ledger,
            expected=EXPECTED,
            evidence=args.evidence,
            reviewed_commit=head,
        )
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "status",
                    "request_count",
                    "cleanup_verified",
                    "complete_seconds",
                    "memory",
                )
            }
        )
    )
    if result["status"] != "complete":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
