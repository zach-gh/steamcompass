"""SEC-05/06/07 + OPS-01. No installation, privileged operation, credential or network."""

import base64
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

from tools import s2_runtime as rt


@pytest.fixture(autouse=True)
def private_test_files():
    previous = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(previous)


@pytest.fixture
def wheel(tmp_path):
    info = tmp_path / "sample-1.dist-info"
    info.mkdir()
    metadata = info / "METADATA"
    metadata.write_bytes(b"Name: sample\nVersion: 1\n")
    entry = tmp_path / "sample.py"
    entry.write_bytes(b"fixture=1\n")
    record = info / "RECORD"
    rows = []
    for p in (metadata, entry):
        d = base64.urlsafe_b64encode(hashlib.sha256(p.read_bytes()).digest()).decode().rstrip("=")
        rows.append(f"{p.relative_to(tmp_path)},sha256={d},{p.stat().st_size}")
    rows.append("sample-1.dist-info/RECORD,,")
    record.write_text("\n".join(rows) + "\n")
    return entry, record


def test_s2_record_subset_and_stamp(tmp_path, wheel):
    entry, _ = wheel
    (tmp_path / "unrecorded.py").write_bytes(b"raise AssertionError")
    watched = {}
    data = rt.dependencies(tmp_path, {"sample": "1"}, watched)
    assert set(data) == {"sample.py", "sample-1.dist-info/METADATA", "sample-1.dist-info/RECORD"}
    runtime = rt.Runtime({"mode": "committed"}, watched)
    runtime.unchanged()
    entry.write_text("fixture=2\n")
    with pytest.raises(rt.Drift):
        runtime.unchanged()


@pytest.mark.parametrize(
    "scenario",
    [
        "drift",
        "unhashed",
        "wrong-size",
        "pth",
        "relative",
        "absolute",
        "symlink",
        "unprotected",
        "version",
    ],
)
def test_s2_refuses_changed_dependency(tmp_path, wheel, scenario):
    entry, record = wheel
    body = record.read_text()
    version = "1"
    if scenario == "drift":
        entry.write_bytes(b"fixture=2\n")
    elif scenario == "unhashed":
        body += "extra.py,,\n"
        (tmp_path / "extra.py").write_bytes(b"extra=1")
    elif scenario == "wrong-size":
        body = body.replace(",10\n", ",11\n")
    elif scenario == "pth":
        entry.rename(tmp_path / "sample.pth")
        body = body.replace("sample.py", "sample.pth")
    elif scenario == "relative":
        body = body.replace("sample.py", "../sample.py")
    elif scenario == "absolute":
        body = body.replace("sample.py", str(entry))
    elif scenario == "symlink":
        entry.rename(tmp_path / "linked")
        entry.symlink_to(tmp_path / "linked")
    elif scenario == "unprotected":
        entry.chmod(0o666)
    elif scenario == "version":
        version = "2"
        record.parent.rename(tmp_path / "sample-2.dist-info")
        record = tmp_path / "sample-2.dist-info/RECORD"
        body = body.replace("sample-1", "sample-2")
    record.write_text(body)
    with pytest.raises(rt.Drift):
        rt.dependencies(tmp_path, {"sample": version}, {})


def test_reviewed_s2_dependency_graph():
    lock = (rt.ROOT / "uv.lock").read_bytes()
    versions = rt.requirements({"uv.lock": lock})
    assert {"certifi", "cryptography", "argon2-cffi", "httpx2"} <= versions.keys()
    assert not {"steamcompass", "pytest", "httpx2-jsfetch", "playwright"} & versions.keys()
    with pytest.raises(rt.Drift):
        rt.requirements({"uv.lock": lock.replace(b"sys_platform != 'emscripten'", b"other")})


@pytest.mark.parametrize("scenario", ["module", "extra", "link", "mode", "directory", "bytecode"])
def test_isolated_image_refuses_drift_and_does_not_repair(tmp_path, scenario):
    image = tmp_path / "runtime" / "image"
    files = {"nested/fixture.py": b"fixture=1\n"}
    watched = {}
    rt.snapshot(image, files, watched, True)
    rt.snapshot(image, files, {}, False)
    before = rt.Runtime({"mode": "rehearsal"}, watched)
    module = image / "nested/fixture.py"
    if scenario == "module":
        module.write_bytes(b"fixture=2\n")
    elif scenario == "extra":
        (image / "unreviewed.py").write_bytes(b"")
    elif scenario == "link":
        os.link(module, image / "link")
    elif scenario == "mode":
        image.chmod(0o755)
    elif scenario == "directory":
        (image / "unknown").mkdir(mode=0o700)
    else:
        (image / "fixture.pyc").write_bytes(b"")
    with pytest.raises(rt.Drift):
        before.unchanged()
    for prepare in (False, True):
        with pytest.raises(rt.Drift):
            rt.snapshot(image, files, {}, prepare)


@pytest.mark.parametrize("mode", ["committed", "rehearsal"])
def test_worker_pins_parent_manifest_and_mode(mode, monkeypatch):
    runtime = rt.Runtime({"mode": mode, "tree": "tree"}, {})
    cmd = runtime.command(["worker", "1"])
    assert cmd[-4:] == ["--expected", runtime.identity["manifest"], "worker", "1"]
    assert cmd[1:6] == rt.FLAGS and ("--rehearsal" in cmd) == (mode == "rehearsal")
    assert str(Path.cwd()) not in json.dumps(runtime.identity)
    monkeypatch.setattr(sys, "path", [*sys.path, "/invented"])
    with pytest.raises(rt.Drift):
        runtime.command(["worker", "1"])


def test_manifest_mutation_refused():
    runtime = rt.Runtime({"mode": "rehearsal"}, {})
    runtime.identity["mode"] = "committed"
    with pytest.raises(rt.Drift):
        runtime.unchanged()


def test_committed_runtime_uses_only_tracked_unchanged_code(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "ROOT", tmp_path)
    branch = tmp_path / ".git/refs/heads/reviewed"
    branch.parent.mkdir(parents=True)
    branch.write_text("head\n")
    (tmp_path / ".git/HEAD").write_text("ref: refs/heads/reviewed\n")
    tools = tmp_path / "tools"
    tools.mkdir()
    script = tools / "s2_runtime.py"
    script.write_bytes(b"fixture\n")
    (tools / "s2_untracked.py").write_bytes(b"extra\n")
    local = tmp_path / "notes"
    local.write_bytes(b"private\n")

    def git(operation, *args):
        if operation == "rev-parse":
            return b"head\ntree\n"
        assert operation == "ls-tree"
        oid = hashlib.sha1(b"blob 8\x00fixture\n", usedforsecurity=False).hexdigest()
        return f"100644 blob {oid}\ttools/s2_runtime.py\x00".encode()

    monkeypatch.setattr(rt, "git", git)
    watched = {}
    assert rt.source(False, watched) == ("head", "tree", {"tools/s2_runtime.py": b"fixture\n"})
    runtime = rt.Runtime({"mode": "committed"}, watched)
    local.write_bytes(b"unrelated edit\n")
    runtime.unchanged()
    script.write_bytes(b"changed\n")
    with pytest.raises(rt.Drift):
        rt.source(False, {})
    with pytest.raises(rt.Drift):
        runtime.unchanged()
    assert rt.source(True, {})[2] == {
        "tools/s2_runtime.py": b"changed\n",
        "tools/s2_untracked.py": b"extra\n",
    }
    branch.write_text("different head\n")
    with pytest.raises(rt.Drift):
        rt.source(True, {})


def test_preimport_rejects_wrong_worker_or_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "ROOT", tmp_path)
    identity = {"mode": "committed", "tree": "A"}
    prepared = {**identity, "native": "B", "manifest": "C"}
    rt.preimport(["_worker"], identity, rt.input_digest(prepared), {})
    with pytest.raises(rt.Drift):
        rt.preimport(["_worker"], identity, "other", {})
    folder = tmp_path / ".s2-authority-v2"
    folder.mkdir(mode=0o700)
    path = folder / "authority.json"
    path.write_text(json.dumps({"identity": prepared}))
    path.chmod(0o600)
    rt.preimport(["start"], identity, None, {})
    with pytest.raises(rt.Drift):
        rt.preimport(["start"], {**identity, "tree": "changed"}, None, {})


def test_previous_authority_cannot_start_updated_runner(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "ROOT", tmp_path)
    old = tmp_path / ".s2-authority"
    old.mkdir(mode=0o700)
    identity = {"mode": "committed", "tree": "A"}
    path = old / "authority.json"
    path.write_text(json.dumps({"identity": identity}))
    path.chmod(0o600)
    with pytest.raises(FileNotFoundError):
        rt.preimport(["start"], identity, None, {})
    assert path.exists() and not (tmp_path / ".s2-authority-v2").exists()
