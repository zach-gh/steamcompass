"""Build a new offline Linux private-beta runtime from HEAD and locked installed wheels.

Use python3 -I -S -B tools/build_pb_native.py /absolute/new-directory. Keep the
printed report independently and verify run.py against it before installation.
Neither a trusted Python installation nor protected parent directories can be
established by a self-check inside the runtime.
"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("check_private_beta", "pb_certificate", "pb_host", "pb_recovery")
INPUTS = [
    "src/steamcompass",
    "pyproject.toml",
    "uv.lock",
    "tools/s2_runtime.py",
    *[f"tools/{name}.py" for name in TOOLS],
]

# Only standard library imports before verifying every packaged byte. Bind the
# entire launcher template too. A trusted installer must check the external hash.
LAUNCHER = b'''"""SteamCompass native private-beta launcher. Use python3 -I -S -B."""
import ctypes
import hashlib
import importlib
import json
import os
import resource
import stat
import sys
from pathlib import Path

EXPECTED = "MANIFEST_DIGEST"
COMMANDS = {
    "app": "steamcompass.cli",
    "layout": "tools.check_private_beta",
    "certificate": "tools.pb_certificate",
    "host": "tools.pb_host",
    "recovery": "tools.pb_recovery",
}


def check(ok):
    if not ok:
        raise ValueError()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def launch():
    check(os.geteuid() != 0 and sys.platform == "linux")
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    check(not sys.flags.optimize)
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    prctl = ctypes.CDLL(None).prctl
    check(prctl(4, 0, 0, 0, 0) == 0 and prctl(3, 0, 0, 0, 0) == 0)
    root = Path(__file__).parent
    check(root.resolve() == root and Path(__file__).name == "run.py")
    check(len(sys.argv) >= 2 and sys.argv[1] in COMMANDS)
    command = sys.argv.pop(1)
    manifest = root / "manifest.json"
    check(not manifest.is_symlink() and manifest.is_file())
    raw = manifest.read_bytes()
    check(digest(raw) == EXPECTED)
    report = json.loads(raw)
    check(report["executable"] == digest(Path("/proc/self/exe").read_bytes()))
    files = report["files"]
    seen = set()
    dirs = {root / parent for name in files for parent in Path(name).parents}
    for folder, subdirs, items in os.walk(root, onerror=lambda _: check(False)):
        base = Path(folder)
        check(base in dirs and not base.stat().st_mode & 0o022)
        check(all(not (base / child).is_symlink() for child in subdirs))
        for name in items:
            path = base / name
            info = path.lstat()
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not info.st_mode & 0o022)
            if path == manifest:
                continue
            label = path.relative_to(root).as_posix()
            check(label in files)
            data = path.read_bytes()
            if label == "run.py":
                data = data.replace(EXPECTED.encode(), b"MANIFEST_DIGEST", 1)
            check(digest(data) == files[label])
            seen.add(label)
    check(seen == files.keys())
    sys.path.extend([str(root), str(root / "deps")])
    module = importlib.import_module(COMMANDS[command])
    check(Path(module.__file__) == root / (COMMANDS[command].replace(".", "/") + ".py"))
    return module.main(sys.argv[1:]) if command == "recovery" else module.main()


if __name__ == "__main__":
    try:
        result = launch()
    except Exception:
        print("Stopped. Check runtime integrity, Python and command.", file=sys.stderr)
        result = 2
    raise SystemExit(result)
'''


def _check(condition):
    if not condition:
        raise ValueError()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _git(*args, data=b""):
    return subprocess.check_output(
        ["/usr/bin/git", "--no-replace-objects", *args],
        cwd=ROOT,
        input=data,
        env={"GIT_CONFIG_NOSYSTEM": "1", "GIT_NO_LAZY_FETCH": "1"},
        stderr=subprocess.DEVNULL,
        timeout=30,
    )


def _source():
    commit, tree = _git("rev-parse", "HEAD", "HEAD^{tree}").decode().split()
    blobs = {}
    for entry in _git("ls-tree", "-rz", commit, "--", *INPUTS).split(b"\0"):
        if entry:
            fields, path = entry.split(b"\t", 1)
            mode, kind, oid = fields.split()
            _check(mode in (b"100644", b"100755") and kind == b"blob")
            blobs[path.decode()] = oid
    # Read the committed objects, never the worktree's modules or local operator files.
    raw = _git("cat-file", "--batch", data=b"".join(oid + b"\n" for oid in blobs.values()))
    files = {}
    start = 0
    for name, oid in blobs.items():
        end = raw.index(b"\n", start)
        label, kind, size = raw[start:end].split()
        _check(label == oid and kind == b"blob")
        start = end + 1
        files[name] = raw[start : start + int(size)]
        start += int(size)
        _check(raw[start : start + 1] == b"\n")
        start += 1
    _check(start == len(raw))
    return commit, tree, files


def _dependencies(source):
    # Reuse just the lock graph and RECORD readers. No qualification entry,
    # approval, ledger, runtime directory or credential is involved.
    helper = ROOT / "tools/s2_runtime.py"
    _check(helper.resolve() == helper and helper.read_bytes() == source["tools/s2_runtime.py"])
    sys.pycache_prefix = "/proc/self/steamcompass-no-bytecode"
    spec = importlib.util.spec_from_file_location("runtime_inputs", helper)
    readers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(readers)
    versions = readers.requirements(source)
    site = (
        ROOT
        / ".venv/lib"
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages"
    )
    return versions, readers.dependencies(site, versions, {})


def build(destination):
    _check(destination.is_absolute() and destination.parent.resolve() == destination.parent)
    _check(not os.path.lexists(destination) and destination.name not in ("", ".."))
    commit, tree, source = _source()
    versions, packages = _dependencies(source)
    version = tomllib.loads(source["pyproject.toml"].decode())["project"]["version"]
    files = {
        name.removeprefix("src/"): data
        for name, data in source.items()
        if name.startswith("src/steamcompass/") or name in {f"tools/{s}.py" for s in TOOLS}
    }
    _check("steamcompass/cli.py" in files and "steamcompass/native_tls.py" in files)
    _check(all(f"tools/{tool}.py" in files for tool in TOOLS))
    files.update({"deps/" + k: v for k, v in packages.items()})
    files["tools/__init__.py"] = b""
    files[f"steamcompass-{version}.dist-info/METADATA"] = (
        f"Metadata-Version: 2.1\nName: steamcompass\nVersion: {version}\n"
    ).encode()
    files["run.py"] = LAUNCHER
    report = {
        "format": "steamcompass-native-v1",
        "commit": commit,
        "tree": tree,
        "python": sys.version.split()[0],
        "executable": _digest(Path("/proc/self/exe").read_bytes()),
        "lock": _digest(source["uv.lock"]),
        "packages": versions,
        "files": {name: _digest(data) for name, data in files.items()},
    }
    manifest = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
    files["manifest.json"] = manifest
    files["run.py"] = LAUNCHER.replace(b"MANIFEST_DIGEST", _digest(manifest).encode(), 1)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        image = Path(scratch) / "runtime"
        for name, data in files.items():
            _check(not Path(name).is_absolute() and ".." not in Path(name).parts)
            path = image / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(data)
            path.chmod(0o644)
        for folder, _, _ in os.walk(image):
            os.chmod(folder, 0o755)
        _check(not os.path.lexists(destination))
        image.rename(destination)
    del report["files"]
    return {**report, "manifest": _digest(manifest), "launcher": _digest(files["run.py"])}


def main(args):
    try:
        _check(sys.platform == "linux" and os.geteuid() != 0)
        _check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        _check(not sys.flags.optimize and len(args) == 1)
        print(json.dumps(build(Path(args[0])), sort_keys=True))
    except Exception:
        print(
            "Build refused. Check isolated Python, Git inputs, wheels and new destination.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
