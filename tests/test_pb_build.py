"""PB-2 isolated launcher tests with mock committed objects and one synthetic package."""

import hashlib
import json
import os
import subprocess
import sys

import pytest

from tools import build_pb_native as native


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    module = b"""
import ctypes, resource, sys
import sample
from importlib.metadata import version
def main(args=None):
    assert not ctypes.CDLL(None).prctl(3, 0, 0, 0, 0)
    assert resource.getrlimit(resource.RLIMIT_CORE) == (0, 0)
    assert sample.fixture
    if __name__ == "tools.pb_recovery":
        assert args == ["probe"]
    else:
        assert args is None and sys.argv[1:] == ["probe"]
    print(version("steamcompass"), __name__)
    return 0
"""
    source = {
        "pyproject.toml": b'[project]\nversion = "1.2.3"',
        "uv.lock": b"fixture",
        "src/steamcompass/cli.py": module,
        "src/steamcompass/native_tls.py": module,
        "src/steamcompass/__init__.py": b"",
        "src/steamcompass/static/example.css": b"body {}",
        **{f"tools/{tool}.py": module for tool in native.TOOLS},
        "tools/s2_runtime.py": b"raise AssertionError",
        "tools/other.py": b"raise AssertionError",
        "private.ini": b"raise AssertionError",
    }
    monkeypatch.setattr(native, "_source", lambda: ("commit", "tree", source))
    monkeypatch.setattr(
        native, "_dependencies", lambda _: ({"sample": "1"}, {"sample.py": b"fixture=True"})
    )
    destination = tmp_path / "installed"
    report = native.build(destination)
    assert report["commit"] == "commit" and report["tree"] == "tree"
    for item, filename in (("manifest", "manifest.json"), ("launcher", "run.py")):
        assert report[item] == hashlib.sha256((destination / filename).read_bytes()).hexdigest()
    assert not (destination / "tools/s2_runtime.py").exists()
    assert not (destination / "tools/other.py").exists()
    assert not (destination / "private.ini").exists()
    return destination


def launch(runtime, command, flags=("-I", "-S", "-B")):
    return subprocess.run(
        [sys.executable, *flags, runtime / "run.py", command, "probe"],
        env={"PYTHONPATH": str(runtime.parent)},
        cwd=runtime.parent,
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize(
    ("command", "module"),
    [
        ("app", "steamcompass.cli"),
        ("layout", "tools.check_private_beta"),
        ("certificate", "tools.pb_certificate"),
        ("host", "tools.pb_host"),
        ("recovery", "tools.pb_recovery"),
    ],
)
def test_native_dispatch_ignores_editable_paths_and_suppresses_core(runtime, command, module):
    (runtime.parent / "sample.py").write_text("raise AssertionError")
    result = launch(runtime, command)
    assert result.returncode == 0 and result.stdout.strip() == "1.2.3 " + module
    assert not list(runtime.rglob("__pycache__"))
    with pytest.raises(ValueError):
        native.build(runtime)


@pytest.mark.parametrize(
    "drift",
    ["extra", "missing", "changed", "manifest", "launcher", "symlink", "hardlink", "writable"],
)
def test_native_refuses_unreviewed_runtime(runtime, drift):
    package = runtime / "deps/sample.py"
    if drift == "extra":
        (runtime / "extra.py").touch()
    elif drift == "missing":
        (runtime / "steamcompass/static/example.css").unlink()
    elif drift == "changed":
        package.write_text("fixture=1")
    elif drift == "manifest":
        manifest = runtime / "manifest.json"
        contents = json.loads(manifest.read_text())
        contents["commit"] = "other"
        manifest.write_text(json.dumps(contents))
    elif drift == "launcher":
        with (runtime / "run.py").open("a") as f:
            f.write("\n# edited\n")
    elif drift == "symlink":
        moved = runtime.parent / "elsewhere"
        package.rename(moved)
        package.symlink_to(moved)
    elif drift == "hardlink":
        os.link(package, runtime.parent / "link")
    else:
        package.chmod(0o666)
    result = launch(runtime, "app")
    assert result.returncode == 2 and not result.stdout and str(runtime) not in result.stderr


def test_native_refuses_missing_isolation_flags_and_unknown_command(runtime):
    assert launch(runtime, "app", flags=("-S", "-B")).returncode == 2
    assert launch(runtime, "other").returncode == 2


def test_builder_requires_complete_runtime(runtime, monkeypatch):
    commit, tree, source = native._source()
    source.pop("tools/pb_host.py")
    monkeypatch.setattr(native, "_source", lambda: (commit, tree, source))
    with pytest.raises(ValueError):
        native.build(runtime.parent / "incomplete")
