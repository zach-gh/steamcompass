"""No real reports: complete archive safety and atomic generation verification."""

import hashlib
import io
import json
import sqlite3
import tarfile
from dataclasses import replace

import pytest

from steamcompass.community import Archive, Limits, evidence, import_archive
from steamcompass.records import ValidationError


def report(**changes):
    return dict(
        schema="sc-synthetic-v1",
        appid=3000000,
        timestamp=1796000000,
        outcome="works",
        os="linux",
        gpu="amd",
        proton="stable",
        **changes,
    )


def archive(tmp_path, records=None, raw=None, members=None):
    path = tmp_path / "input.tar.gz"
    data = (
        json.dumps(records if records is not None else [report()]).encode() if raw is None else raw
    )
    with tarfile.open(path, "w:gz") as tar:
        for name, kind in members or [("synthetic.json", tarfile.REGTYPE)]:
            entry = tarfile.TarInfo(name)
            entry.type = kind
            entry.size = len(data) if kind == tarfile.REGTYPE else 0
            if kind == tarfile.SYMTYPE:
                entry.linkname = "/untrusted"
            tar.addfile(entry, io.BytesIO(data) if entry.size else None)
    return path, Archive("synthetic:test", hashlib.sha256(path.read_bytes()).hexdigest())


def test_stream_dedup_quarantine_and_attribution(tmp_path):
    one = report()
    path, pinned = archive(
        tmp_path,
        [
            one,
            dict(one, notes="secret free text", reporter="private"),
            dict(one, timestamp=1796000001),
            {"schema": "future", "reporter": "private"},
        ],
    )
    cache = tmp_path / "cache"
    result = import_archive(path, cache, pinned)
    assert {k: result[k] for k in ("records", "accepted", "duplicates", "quarantined")} == dict(
        records=4, accepted=2, duplicates=1, quarantined=1
    )
    first = (cache / "reports.sqlite3").read_bytes()
    assert b"secret free text" not in first and b"reporter" not in first
    assert "ODbL" in result["attribution"]
    assert evidence(cache, 3000000, 1796100000)["state"] == "Insufficient evidence"
    assert evidence(cache, 3000001, 1796100000) is None
    assert import_archive(path, cache, pinned) == result
    assert (cache / "reports.sqlite3").read_bytes() == first


@pytest.mark.parametrize(
    "failure",
    [
        "checksum",
        "truncated",
        "corrupt",
        "json",
        "path",
        "symlink",
        "extra",
        "record",
        "depth",
        "compressed",
        "expanded",
        "member",
        "records",
        "storage",
        "unknown",
        "scalar",
    ],
)
def test_failure_retains_prior_and_cleans_stage(tmp_path, failure):
    cache = tmp_path / "cache"
    path, pinned = archive(tmp_path)
    import_archive(path, cache, pinned)
    before = (cache / "reports.sqlite3").read_bytes()
    limits = Limits()
    if failure == "checksum":
        pinned = replace(pinned, sha256="0" * 64)
    elif failure == "truncated":
        path.write_bytes(path.read_bytes()[:-10])
        pinned = replace(pinned, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    elif failure == "corrupt":
        data = bytearray(path.read_bytes())
        data[-8] ^= 0xFF
        path.write_bytes(data)
    elif failure == "json":
        path, pinned = archive(tmp_path, raw=b'[{"schema":')
    elif failure == "scalar":
        path, pinned = archive(tmp_path, raw=b'["' + b"x" * 100000 + b'"]')
    elif failure in ("path", "symlink", "extra"):
        members = {
            "path": [("../synthetic.json", tarfile.REGTYPE)],
            "symlink": [("synthetic.json", tarfile.SYMTYPE)],
            "extra": [("synthetic.json", tarfile.REGTYPE), ("extra", tarfile.REGTYPE)],
        }[failure]
        path, pinned = archive(tmp_path, members=members)
    elif failure == "record":
        limits = replace(limits, record=10)
    elif failure == "depth":
        limits = replace(limits, depth=2)
        path, pinned = archive(tmp_path, [dict(report(), nested={"too": {"deep": []}})])
    elif failure == "compressed":
        limits = replace(limits, compressed=5)
    elif failure == "expanded":
        limits = replace(limits, expanded=100)
    elif failure == "member":
        limits = replace(limits, member=10)
    elif failure == "records":
        limits = replace(limits, records=0)
    elif failure == "storage":
        limits = replace(limits, storage=1)
    elif failure == "unknown":
        path, pinned = archive(tmp_path, [{"schema": "2022-unqualified"}])
    with pytest.raises((ValidationError, EOFError, OSError, ValueError, tarfile.TarError)):
        import_archive(path, cache, pinned, limits=limits)
    assert (cache / "reports.sqlite3").read_bytes() == before
    assert not list(cache.glob(".stage-*"))


def test_interrupt_publish_failure_and_disk_preflight(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    path, pinned = archive(tmp_path)
    import_archive(path, cache, pinned)
    before = (cache / "reports.sqlite3").read_bytes()

    def interrupt(count):
        raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        import_archive(path, cache, pinned, checkpoint=interrupt)
    assert (cache / "reports.sqlite3").read_bytes() == before
    assert not list(cache.glob(".stage-*"))
    import steamcompass.community as module

    original = module.os.replace

    def fail(*args):
        raise OSError("synthetic publication failure")

    monkeypatch.setattr(module.os, "replace", fail)
    with pytest.raises(OSError):
        import_archive(path, cache, pinned)
    assert (cache / "reports.sqlite3").read_bytes() == before
    monkeypatch.setattr(module.os, "replace", original)
    monkeypatch.setattr(module.shutil, "disk_usage", lambda path: type("Space", (), {"free": 0})())
    with pytest.raises(ValidationError, match="disk space"):
        import_archive(path, cache, pinned)
    assert not list(cache.glob(".stage-*"))


def test_interrupted_restart_cleanup_and_open_reader(tmp_path):
    cache = tmp_path / "cache"
    path, pinned = archive(tmp_path)
    import_archive(path, cache, pinned)
    abandoned = cache / ".stage-killed"
    abandoned.mkdir()
    (abandoned / "partial.sqlite3").write_bytes(b"incomplete")
    reader = sqlite3.connect(cache / "reports.sqlite3", autocommit=True)
    reader.execute("BEGIN")
    assert reader.execute("SELECT sum(n) FROM reports").fetchone()[0] == 1
    path, pinned = archive(tmp_path, [report(), dict(report(), timestamp=1796000001)])
    import_archive(path, cache, pinned)
    assert not abandoned.exists()
    assert reader.execute("SELECT sum(n) FROM reports").fetchone()[0] == 1
    reader.close()
    assert evidence(cache, 3000000, 1796100000)["total"] == 2


def test_real_identity_rejected_and_qualitative_policy(tmp_path):
    with pytest.raises(ValidationError, match="gated"):
        Archive("actual:unapproved", "0" * 64)
    cache = tmp_path / "cache"
    path, pinned = archive(tmp_path, [dict(report(), timestamp=1796000000 + i) for i in range(3)])
    import_archive(path, cache, pinned)
    assert evidence(cache, 3000000, 1796100000)["state"] == "Compatible local observations"
    assert evidence(cache, 3000000, 1830000000)["state"] == "Obsolete evidence"


def test_extension_headers_rejected_before_payload_allocation(tmp_path):
    path, pinned = archive(tmp_path, members=[("synthetic.json", tarfile.XHDTYPE)])
    with pytest.raises(ValidationError, match="unexpected"):
        import_archive(path, tmp_path / "cache", pinned)


def test_post_replace_fsync_failure_restores_previous_generation(tmp_path, monkeypatch):
    import steamcompass.community as module

    path, pinned = archive(tmp_path)
    cache = tmp_path / "cache"
    import_archive(path, cache, pinned)
    before = (cache / "reports.sqlite3").read_bytes()
    path, pinned = archive(tmp_path, [dict(report(), timestamp=1796000001)])
    fsync = module.os.fsync
    calls = []

    def fail_directory(fd):
        calls.append(fd)
        if len(calls) == 2:
            raise OSError("synthetic directory durability failure")
        return fsync(fd)

    monkeypatch.setattr(module.os, "fsync", fail_directory)
    with pytest.raises(OSError):
        import_archive(path, cache, pinned)
    assert (cache / "reports.sqlite3").read_bytes() == before
    assert not list(cache.glob(".stage-*"))


def test_corrupt_cache_is_unavailable(tmp_path):
    cache = tmp_path / "cache"
    path, pinned = archive(tmp_path)
    import_archive(path, cache, pinned)
    with sqlite3.connect(cache / "reports.sqlite3") as c:
        c.execute("UPDATE manifest SET value='broken'")
    assert evidence(cache, 3000000, 1796100000) is None
    (cache / "reports.sqlite3").write_bytes(b"corrupted sqlite")
    assert evidence(cache, 3000000, 1796100000) is None
