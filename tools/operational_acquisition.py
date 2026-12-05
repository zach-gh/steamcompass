"""One separately approved November operational acquisition; never a qualification retry."""

import gzip
import hashlib
import json
import os
import re
import shutil
import tarfile
import time

from steamcompass.community import Bounded, exact
from steamcompass.credentials import directory, regular
from steamcompass.filesystem import local_filesystem
from steamcompass.proton_cache import memory
from tools.execute_qualification import Authority, read_approval, reservation
from tools.operational_cache import CacheAuthority
from tools.qualification_deadlines import hard_deadlines
from tools.qualification_runtime import Refused, attest, digest, stamp
from tools.qualification_transport import FixedTLS, connect_public, deadline, termination_scope
from tools.qualify_restricted import ARCHIVE, BLOB, COMMIT, MEMBER_SIZE, SHA, SIZE

HOST = "raw.githubusercontent.com"
PATH = f"/bdefore/protondb-data/{COMMIT}/{ARCHIVE}"
SOURCE = {
    "repository": "bdefore/protondb-data",
    "commit": COMMIT,
    "archive": ARCHIVE,
    "git_blob": BLOB,
    "sha256": SHA,
    "compressed_bytes": SIZE,
    "member": "reports_piiremoved.json",
    "member_bytes": MEMBER_SIZE,
}
LIMITS = {
    "compressed": 96 * 1024**2,
    "expanded": 600 * 1024**2,
    "member": 550 * 1024**2,
    "rss": 1024**3,
    "request_seconds": 600,
    "operation_seconds": 900,
    "attempts": 1,
    "retries": 0,
    "redirects": 0,
}


def fixed_connect(address, timeout):
    return connect_public(HOST, address, timeout)


class ArchiveTLS(FixedTLS):
    def __init__(self, *, context=None, connect=fixed_connect):
        super().__init__(context=context, connect=connect)

    @property
    def host(self):
        return HOST

    @property
    def paths(self):
        return frozenset((PATH,))


class AcquisitionAuthority:
    check = CacheAuthority.check
    permission = Authority.permission

    def __init__(self, path, identity, destination):
        self.path, self.attestation = path, identity
        self.body, self.stamp = read_approval(path)
        self.data = json.loads(self.body)
        d = self.data
        if (
            set(d)
            != {
                "format",
                "authorization_id",
                "purpose",
                "issued",
                "expires",
                "identity",
                "approved",
                "approval_file",
                "ledger_root",
                "destination",
                "source",
                "limits",
                "cleanup_failed",
                "retain_verified_for_separate_build",
            }
            or d["format"] != "steamcompass-operational-acquisition-v1"
            or d["purpose"] != "C-1-acquire"
            or d["approved"] is not True
            or not isinstance(d["authorization_id"], str)
            or re.fullmatch(r"[0-9a-f]{32}", d["authorization_id"]) is None
            or d["identity"] != identity.identity
            or d["approval_file"] != str(path)
            or d["ledger_root"] != str(path.parent)
            or d["destination"] != str(destination)
            or destination.parent != path.parent
            or destination.name in (path.name, f"C-1-acquire-{d['authorization_id']}.jsonl")
            or d["source"] != SOURCE
            or d["limits"] != LIMITS
            or d["cleanup_failed"] is not True
            or d["retain_verified_for_separate_build"] is not True
        ):
            raise Refused()
        self.last = 0
        self.clock = time.time
        self.check()


def member_check(path, source, check):
    # Same strict regular first-member/header/expanded/trailer boundaries as the builder.
    with path.open("rb") as raw, gzip.GzipFile(fileobj=raw) as gz:
        expanded = Bounded(gz, LIMITS["expanded"])
        member = tarfile.TarInfo.frombuf(exact(expanded, 512), "utf-8", "strict")
        if (
            not member.isreg()
            or member.issparse()
            or member.name != source["member"]
            or member.size != source["member_bytes"]
            or member.size > LIMITS["member"]
        ):
            raise Refused()
        remaining = member.size
        while remaining:
            check()
            if memory()["VmRSS"] > LIMITS["rss"]:
                raise Refused()
            chunk = exact(expanded, min(65536, remaining))
            remaining -= len(chunk)
        if any(exact(expanded, (-member.size) % 512)):
            raise Refused()
        trailer = 0
        while chunk := expanded.read(65536):
            check()
            trailer += len(chunk)
            if any(chunk):
                raise Refused()
        if trailer < 1024:
            raise Refused()


def acquire(approval, destination, *, identity=attest, transport=ArchiveTLS):
    authority = AcquisitionAuthority(approval, identity(), destination)
    local_filesystem(destination.parent)
    with hard_deadlines(), reservation(approval.parent, authority) as record, termination_scope():
        with deadline(time.monotonic() + LIMITS["operation_seconds"]):
            with directory(destination.parent) as parent:
                if os.path.lexists(destination):
                    raise Refused()
                if shutil.disk_usage(destination.parent).free < 6 * 1024**3:
                    raise Refused()
                temporary = ".acquire-" + authority.data["authorization_id"]
                published_stamp = None
                fd = os.open(
                    temporary,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=parent,
                )
                try:
                    regular(fd)
                    sha = hashlib.sha256()
                    source = authority.data["source"]
                    blob = hashlib.sha1(
                        b"blob " + str(source["compressed_bytes"]).encode() + b"\0",
                        usedforsecurity=False,
                    )

                    def sink(chunk):
                        authority.permission()
                        if memory()["VmRSS"] > LIMITS["rss"]:
                            raise Refused()
                        sha.update(chunk)
                        blob.update(chunk)
                        view = memoryview(chunk)
                        while view:
                            written = os.write(fd, view)
                            if written <= 0:
                                raise Refused()
                            view = view[written:]

                    sender = transport()
                    sender.guard = authority.permission
                    authority.check()
                    record({"state": "dispatch_intent", "purpose": "C-1-acquire", "number": 1})
                    count = sender.transfer(
                        PATH,
                        "",
                        source["compressed_bytes"],
                        time.monotonic() + LIMITS["request_seconds"],
                        sink,
                        ("application/octet-stream", "application/gzip", "application/x-gzip"),
                    )
                    if (
                        count != source["compressed_bytes"]
                        or sha.hexdigest() != source["sha256"]
                        or blob.hexdigest() != source["git_blob"]
                    ):
                        raise Refused()
                    os.fsync(fd)
                    member_check(destination.parent / temporary, source, authority.permission)
                    authority.check()
                    # Atomic create-only publication; never overwrite an existing source.
                    os.link(
                        temporary,
                        destination.name,
                        src_dir_fd=parent,
                        dst_dir_fd=parent,
                        follow_symlinks=False,
                    )
                    os.unlink(temporary, dir_fd=parent)
                    os.fsync(parent)
                    published_stamp = stamp(destination)
                    if digest(destination) != source["sha256"]:
                        raise Refused()
                    authority.check()
                    record({"state": "complete", "selection_enabled": False})
                    return {
                        "state": "complete",
                        "purpose": "C-1-acquire",
                        "selection_enabled": False,
                    }
                except BaseException:
                    if published_stamp is not None and stamp(destination) == published_stamp:
                        os.unlink(destination.name, dir_fd=parent)
                    raise
                finally:
                    os.close(fd)
                    if os.path.lexists(destination.parent / temporary):
                        os.unlink(temporary, dir_fd=parent)
                    os.fsync(parent)
