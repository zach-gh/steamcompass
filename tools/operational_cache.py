"""Offline purpose-authorized licensed build/retention. No acquisition or application selection."""

import fcntl
import json
import lzma  # noqa: F401 -- load native runtime before identity attestation
import math
import os
import re
import shutil
import sqlite3
import tarfile  # noqa: F401 -- load native runtime before identity attestation
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from steamcompass.credentials import directory, publish, read_file, regular
from steamcompass.filesystem import local_filesystem
from steamcompass.proton_cache import DBCL, ODBL, Source, disposable_area
from steamcompass.recovery import protected_file
from steamcompass.restricted_outcomes import END, METHOD, START, build_restricted, validate
from tools.execute_qualification import read_approval, reservation
from tools.qualification_deadlines import hard_deadlines
from tools.qualification_runtime import Refused, attest, digest, stamp
from tools.qualification_transport import deadline, termination_scope


class CacheAuthority:
    def __init__(self, path, identity, source, store):
        self.path, self.attestation = path, identity
        self.body, self.stamp = read_approval(path)
        self.data = json.loads(self.body)
        d = self.data
        expected = {
            "format",
            "authorization_id",
            "purpose",
            "issued",
            "expires",
            "identity",
            "source",
            "archive_bytes",
            "source_choice",
            "source_contract_reviewed",
            "semantic_interval",
            "recipient",
            "approved",
            "approval_file",
            "ledger_root",
            "source_file",
            "store",
            "source_cleanup",
        }
        if (
            set(d) != expected
            or d["format"] != "steamcompass-operational-cache-v1"
            or d["purpose"] != "C-1-build"
            or d["approved"] is not True
            or d["identity"] != identity.identity
            or not isinstance(d["authorization_id"], str)
            or re.fullmatch(r"[0-9a-f]{32}", d["authorization_id"]) is None
            or d["approval_file"] != str(path)
            or d["ledger_root"] != str(path.parent)
            or d["source_file"] != str(source)
            or d["store"] != str(store)
            or d["source_cleanup"] is not True
            or d["source_contract_reviewed"] is not True
            or d["semantic_interval"] != [START, END]
            or type(d["archive_bytes"]) is not int
            or not 0 < d["archive_bytes"] <= 96 * 1024**2
        ):
            raise Refused()
        self.source = Source(**d["source"])
        self.source.validate()
        from tools.qualify_restricted import ARCHIVE, COMMIT

        if self.source.synthetic:
            if d["source_choice"] != "authored":
                raise Refused()
        elif d["source_choice"] == "november-operational-new-purpose":
            from tools.qualify_restricted import MEMBER_SIZE, SHA, SIZE

            if (
                self.source.commit != COMMIT
                or self.source.archive != ARCHIVE
                or self.source.sha256 != SHA
                or self.source.member_bytes != MEMBER_SIZE
                or d["archive_bytes"] != SIZE
            ):
                raise Refused()
        elif (
            d["source_choice"] != "future-source-reviewed"
            or self.source.commit == COMMIT
            or self.source.archive == ARCHIVE
        ):
            raise Refused()
        r = d["recipient"]
        if (
            not isinstance(r, dict)
            or set(r)
            != {
                "database_license",
                "contents_license",
                "method_url",
                "free_source_and_method_access",
                "attribution_visible",
                "no_extra_restrictions",
                "recipient_process_reviewed",
            }
            or r["database_license"] != ODBL
            or r["contents_license"] != DBCL
            or r["method_url"] != METHOD
            or any(
                r[k] is not True
                for k in (
                    "free_source_and_method_access",
                    "attribution_visible",
                    "no_extra_restrictions",
                    "recipient_process_reviewed",
                )
            )
        ):
            raise Refused()
        self.last = 0
        self.check()

    def check(self):
        self.attestation.unchanged()
        now = time.time()
        d = self.data
        if (
            any(
                type(x) not in (int, float) or not math.isfinite(x)
                for x in (d["issued"], d["expires"], now)
            )
            or not d["issued"] <= now < d["expires"] <= d["issued"] + 86400
            or now < self.last
            or read_approval(self.path) != (self.body, self.stamp)
        ):
            raise Refused()
        self.last = now


def verified(path):
    with protected_file(path), closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as c:
        c.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
        c.execute("PRAGMA trusted_schema=OFF")
        m = json.loads(c.execute("SELECT value FROM manifest").fetchone()[0])
        validate(c, m, full=True)
        return m


def state(parent):
    d = json.loads(read_file(parent, "state.json"))
    if (
        set(d) != {"current", "rollback", "selection_enabled"}
        or d["selection_enabled"] is not False
    ):
        raise Refused()
    for value in (d["current"], d["rollback"]):
        if value is not None and (
            not isinstance(value, str) or re.fullmatch(r"gen-[0-9a-f]{32}", value) is None
        ):
            raise Refused()
    return d


def build(approval, source_file, store, *, identity=attest, checkpoint=lambda phase: None):
    authority = CacheAuthority(approval, identity(), source_file, store)
    local_filesystem(store)
    source_stamp = stamp(source_file)
    lock = -1
    consumed = False
    try:
        with directory(store) as parent:
            lock = os.open(
                ".operation.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=parent
            )
            regular(lock)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if (store / "state.json").is_symlink():
                raise Refused()
            if (store / "state.json").exists():
                previous = state(parent)
            else:
                previous = {"current": None, "rollback": None, "selection_enabled": False}
            for name in (previous["current"], previous["rollback"]):
                if name:
                    verified(store / name / "reports.sqlite3")
            with (
                hard_deadlines(),
                reservation(approval.parent, authority) as record,
                termination_scope(),
                deadline(time.monotonic() + 1800),
            ):
                consumed = True
                record({"state": "build_intent", "purpose": "C-1-build"})
                with protected_file(source_file) as fd:
                    if (
                        os.fstat(fd).st_size != authority.data["archive_bytes"]
                        or digest(source_file) != authority.source.sha256
                    ):
                        raise Refused()
                if shutil.disk_usage(store).free < 6 * 1024**3:
                    raise Refused()
                authority.check()
                checkpoint("before_build")
                with disposable_area() as area:
                    manifest = build_restricted(
                        source_file,
                        area,
                        authority.source,
                        now=time.time(),
                        checkpoint=lambda n: authority.check(),
                    )
                    candidate = area.path / "licensed-cache/reports.sqlite3"
                    if verified(candidate) != manifest:
                        raise Refused()
                    authority.check()
                    checkpoint("after_build")
                    name = "gen-" + uuid4().hex
                    published = False
                    with TemporaryDirectory(prefix=".pending-", dir=store) as temporary:
                        staged = Path(temporary)
                        shutil.copyfile(candidate, staged / "reports.sqlite3")
                        (staged / "reports.sqlite3").chmod(0o600)
                        receipt = {
                            "source": asdict(authority.source),
                            "recipient": authority.data["recipient"],
                            "selection_enabled": False,
                            "schema": 5,
                            "reproduction_commit": authority.data["identity"].get(
                                "commit", "authored"
                            ),
                            "method_access": (
                                "Public complete transformation/source method; "
                                "no private approval needed for recipient reproduction"
                            ),
                            "verified": True,
                        }
                        with directory(staged) as staging:
                            publish(
                                staging,
                                "receipt.json",
                                json.dumps(receipt, sort_keys=True).encode(),
                                initial=True,
                            )
                            with protected_file(staged / "reports.sqlite3") as fd:
                                os.fsync(fd)
                            os.fsync(staging)
                        verified(staged / "reports.sqlite3")
                        authority.check()
                        checkpoint("before_publish")
                        os.rename(staged, store / name)
                        os.fsync(parent)
                        # TemporaryDirectory cleanup tolerates its renamed staging path.
                        try:
                            publish(
                                parent,
                                "state.json",
                                json.dumps(
                                    {
                                        "current": name,
                                        "rollback": previous["current"],
                                        "selection_enabled": False,
                                    }
                                ).encode(),
                            )
                            published = True
                            verified(store / name / "reports.sqlite3")
                            authority.check()
                        except BaseException:
                            publish(parent, "state.json", json.dumps(previous).encode())
                            shutil.rmtree(store / name)
                            raise
                        if published and previous["rollback"]:
                            shutil.rmtree(store / previous["rollback"])
                            os.fsync(parent)
                record({"state": "complete", "selection_enabled": False})
                return {
                    "state": "complete",
                    "selection_enabled": False,
                    "retained": 1 + int(previous["current"] is not None),
                }
    finally:
        if lock >= 0:
            os.close(lock)
        # Explicit reviewed source cleanup, no path substitution or old-ledger reuse.
        if consumed and stamp(source_file) == source_stamp:
            source_file.unlink()
            with directory(source_file.parent) as parent:
                os.fsync(parent)
