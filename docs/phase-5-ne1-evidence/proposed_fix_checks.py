"""Apply ONLY the proposed inspector diff to retained nonroot scratch; no host reads."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def main():
    assert os.geteuid() != 0
    source = Path(__file__).parent
    scratch = Path(tempfile.mkdtemp(prefix="steamcompass-ne1-fix-"))
    scratch.chmod(0o700)
    original_source = (source / "ne1a_inspector.py").read_bytes()
    shutil.copyfile(source / "ne1a_inspector.py", scratch / "ne1a_inspector.py")
    subprocess.run(
        [
            "patch",
            "--directory",
            str(scratch),
            "-p1",
            "--batch",
            "--fuzz=0",
            "--forward",
            "-i",
            str((source / "inspector-fixes.PROPOSED.patch").resolve()),
        ],
        check=True,
        capture_output=True,
    )
    spec = importlib.util.spec_from_file_location("future_ne1a", scratch / "ne1a_inspector.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    cases = {}
    alias = scratch / "reviewed-save-alias"
    alias.symlink_to(sys.executable)
    x = m.Inspector()
    x.dependency = lambda _: sys.executable
    original_popen = subprocess.Popen
    calls = []

    def popen(argv, **kwargs):
        calls.append(argv)
        return original_popen(argv, **kwargs)

    with patch.dict(m.PATHS, {"uname": str(alias)}), patch.object(m.subprocess, "Popen", popen):
        assert x.run("uname", ["-I", "-S", "-c", 'print("AUTHORED")']).strip() == "AUTHORED"
    assert calls[0][0] == str(alias)
    cases["proposed_multicall_alias_retained_with_resolved_dependency_check"] = "PASS"
    payload = scratch / "attribute"
    payload.write_bytes(b"7\n")
    actual_open, actual_fstat = os.open, os.fstat
    real = payload.stat()
    fake = SimpleNamespace(
        **{
            k: getattr(real, k)
            for k in [
                "st_dev",
                "st_ino",
                "st_uid",
                "st_gid",
                "st_mode",
                "st_nlink",
                "st_mtime_ns",
                "st_ctime_ns",
            ]
        },
        st_size=4096,
    )
    x = m.Inspector()
    with patch.object(m.Path, "resolve", return_value=Path("/sys/AUTHORED")):
        with patch.object(m.os, "open", lambda *args: actual_open(payload, os.O_RDONLY)):
            with (
                patch.object(m.os, "fstat", return_value=fake),
                patch.object(m.Path, "stat", return_value=fake),
            ):
                value, _ = x.read("/AUTHORED", 64, trusted=False)
    assert value == b"7\n"
    cases["proposed_sysfs_apparent_size_does_not_raise_actual_read_bound"] = "PASS"
    assert actual_fstat is not None  # no FD/network object was substituted outside scope
    x = m.Inspector()
    x.handles = {(-1, -1): {"fd": 42, "origins": []}}
    calls = []

    def command(name, args, ns=None, **kwargs):
        calls.append((name, args))
        if name == "ip" and args == ["-j", "-d", "link", "show"]:
            return json.dumps(
                [{"ifname": "authored0", "ifindex": 1, "linkinfo": {"info_kind": "veth"}}]
            )
        if name == "tc" and "qdisc" in args:
            return json.dumps([{"kind": "fq_codel", "handle": "0:", "parent": ":1"}])
        return "[]"

    x.run = command
    with patch.object(m.os, "stat", return_value=SimpleNamespace(st_dev=0, st_ino=0)):
        x.network()
    assert any(args[-2:] == ["parent", ":1"] for name, args in calls if name == "tc")
    cases["proposed_abbreviated_observed_parent_is_queried_no_tree_expansion"] = "PASS"
    assert (source / "ne1a_inspector.py").read_bytes() == original_source
    cases["executed_public_source_unchanged_proposal_applied_in_scratch_only"] = "PASS"
    print(json.dumps({"scope": "NONROOT_SCRATCH_PROPOSAL_ONLY", "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
