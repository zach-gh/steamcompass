"""Offline S-2 launcher. Run with /usr/bin/python3 -I -S tools/s2_runtime.py prepare.

Only the system standard library is visible during preflight. No package manager,
site initialization, editable imports, personal config, private docs or network.
"""

import base64
import csv
import hashlib
import json
import os
import re
import sqlite3
import ssl
import stat
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "tools/s2_runtime.py"
PREFIX = "/proc/self/steamcompass-no-bytecode"
FLAGS = ["-I", "-B", "-S", "-X", "pycache_prefix=" + PREFIX]
CODE = [
    "src/steamcompass",
    "tools",
    "uv.lock",
    "pyproject.toml",
    "container/requirements.txt",
    "docs/phase-5-beta/attended.md",
]


class Drift(Exception):
    """Deliberately omit file names, arguments and input values from diagnostics."""


def check(condition):
    if not condition:
        raise Drift()


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def stamp(path):
    s = path.lstat()
    return s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_ctime_ns, s.st_mtime_ns


def read(path, watched):
    before = stamp(path)
    check(stat.S_ISREG(before[2]) and not before[2] & 0o022)
    data = path.read_bytes()
    check(stamp(path) == before == watched.setdefault(path, before))
    return data


def git(*args):
    return subprocess.check_output(
        ["/usr/bin/git", "--no-replace-objects", *args],
        cwd=ROOT,
        stderr=subprocess.DEVNULL,
        env={"GIT_CONFIG_NOSYSTEM": "1"},
        timeout=8,
    )


def source(rehearsal, watched):
    commit, tree = git("rev-parse", "HEAD", "HEAD^{tree}").decode().split()
    # Watch the branch reference too. Never launch git while holding a credential.
    head = ROOT / ".git/HEAD"
    ref = read(head, watched).decode().strip()
    if ref.startswith("ref: "):
        branch = ROOT / ".git" / ref[5:]
        check(branch.resolve().is_relative_to(ROOT / ".git/refs/heads"))
        check(read(branch, watched).decode().strip() == commit)
    else:
        check(ref == commit)
    entries = {}
    for row in git("ls-tree", "-rz", commit, "--", *CODE).split(b"\0"):
        if row:
            info, name = row.decode().split("\t", 1)
            mode, kind, oid = info.split()
            check(kind == "blob" and mode in ("100644", "100755"))
            entries[name] = oid
    if rehearsal:
        for path in (ROOT / "tools").glob("s2_*.py"):
            entries.setdefault(path.relative_to(ROOT).as_posix(), None)
    files = {}
    for name, oid in entries.items():
        path = ROOT / name
        check(path.resolve() == path)
        data = read(path, watched)
        if not rehearsal:
            header = f"blob {len(data)}\0".encode()
            check(hashlib.sha1(header + data, usedforsecurity=False).hexdigest() == oid)
        files[name.removeprefix("src/")] = data
    check("tools/s2_runtime.py" in files)
    return commit, tree, files


def requirements(files):
    # Frozen Linux CPython graph. certifi is used directly by the finite TLS helper.
    lock = {p["name"]: p for p in tomllib.loads(files["uv.lock"].decode())["package"]}
    todo = ["steamcompass", "certifi"]
    versions = {}
    while todo:
        name = todo.pop()
        if name in versions:
            continue
        p = lock[name]
        versions[name] = p["version"]
        for dep in p.get("dependencies", []):
            marker = dep.get("marker", "")
            if marker == "sys_platform == 'emscripten'":
                continue
            check(
                marker
                in (
                    "",
                    "sys_platform != 'emscripten'",
                    "implementation_name != 'PyPy'",
                    "platform_python_implementation != 'PyPy'",
                    "python_full_version < '3.13'",
                )
            )
            todo.append(dep["name"])
    del versions["steamcompass"]
    return dict(sorted(versions.items()))


def dependencies(site, versions, watched):
    files = {}
    for name, version in versions.items():
        check(re.fullmatch(r"[a-z0-9-]+", name) and re.fullmatch(r"[a-zA-Z0-9.+_-]+", version))
        label = f"{name.replace('-', '_')}-{version}.dist-info/RECORD"
        record = site / label
        check(record.resolve() == record)
        for row, expected, size in csv.reader(read(record, watched).decode().splitlines()):
            if re.fullmatch(r"\.\./\.\./\.\./bin/[\w.-]+", row):
                continue  # console wrappers are never copied or invoked
            path = site / row
            check(
                path.is_relative_to(site)
                and path.resolve() == path
                and row == str(path.relative_to(site))
            )
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            check(path.suffix != ".pth" and row not in files)
            data = read(path, watched)
            if row != label:
                value = (
                    base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
                )
                check(expected == "sha256=" + value and size == str(len(data)))
            files[row] = data
        metadata = files.get(label.removesuffix("RECORD") + "METADATA", b"").splitlines()
        check(f"Version: {version}".encode() in metadata)
        check(label in files)
    return files


def aggregate(files):
    return digest(encode({name: digest(data) for name, data in files.items()}))


def interpreter(watched):
    executable = Path("/proc/self/exe").resolve()
    check(executable == Path(sys.executable).resolve())
    check(sys.implementation.name == "cpython" and sys.platform == "linux")
    stdlib = Path(sysconfig.get_path("stdlib"))
    check([p for p in sys.path if Path(p).exists()] == [str(stdlib), str(stdlib / "lib-dynload")])
    hashes = {}
    for base, folders, files in os.walk(stdlib, onerror=lambda _: check(False)):
        watched[Path(base)] = stamp(Path(base))
        folders[:] = [d for d in folders if d not in ("site-packages", "__pycache__")]
        for name in files:
            path = Path(base) / name
            if path.suffix != ".pyc":
                hashes[str(path.relative_to(stdlib))] = digest(read(path, watched))
    return {
        "python": ".".join(map(str, sys.version_info[:3])),
        "platform": sysconfig.get_platform(),
        "executable": digest(read(executable, watched)),
        "stdlib": digest(encode(hashes)),
        "openssl": ssl.OPENSSL_VERSION,
        "sqlite": sqlite3.sqlite_version,
    }


def native(watched):
    paths = set()
    for line in Path("/proc/self/maps").read_text().splitlines():
        fields = line.split(None, 5)
        if len(fields) == 6 and fields[5].startswith("/") and ".so" in fields[5]:
            path = Path(fields[5])
            if not path.is_relative_to(ROOT / ".s2-runtime"):
                paths.add(path)
    return digest(encode({str(p): digest(read(p, watched)) for p in paths}))


def private(folder):
    s = folder.lstat()
    check(stat.S_ISDIR(s.st_mode) and s.st_uid == os.geteuid() and stat.S_IMODE(s.st_mode) == 0o700)


def snapshot(folder, contents, watched, prepare):
    if prepare:
        folder.parent.mkdir(mode=0o700, exist_ok=True)
    private(folder.parent)
    if prepare and not folder.exists():
        with tempfile.TemporaryDirectory(dir=folder.parent) as stage:
            image = Path(stage) / "image"
            image.mkdir(mode=0o700)
            for name, data in contents.items():
                check(not Path(name).is_absolute() and ".." not in Path(name).parts)
                path = image / name
                for parent in reversed(Path(name).parents):
                    (image / parent).mkdir(mode=0o700, exist_ok=True)
                with path.open("xb") as out:
                    out.write(data)
                path.chmod(0o600)
            image.rename(folder)
    private(folder)
    dirs = {folder / sub for name in contents for sub in Path(name).parents}
    actual = set()
    for path in [folder, *folder.rglob("*")]:
        if path.is_dir():
            check(path in dirs)
            private(path)
            watched[path] = stamp(path)
        else:
            name = str(path.relative_to(folder))
            st = path.lstat()
            check(
                st.st_nlink == 1 and st.st_uid == os.geteuid() and stat.S_IMODE(st.st_mode) == 0o600
            )
            check(name in contents and read(path, watched) == contents[name])
            actual.add(name)
    check(actual == contents.keys())


class Runtime:
    root = ROOT

    def __init__(self, identity, watched):
        self.identity = {**identity, "manifest": digest(encode(identity))}
        self._identity = encode(self.identity)
        self._watched = watched
        self._path = tuple(sys.path)

    def unchanged(self):
        check(tuple(sys.path) == self._path and encode(self.identity) == self._identity)
        check(all(stamp(path) == value for path, value in self._watched.items()))

    def command(self, args):
        self.unchanged()
        rehearsal = ["--rehearsal"] if self.identity["mode"] == "rehearsal" else []
        return [
            sys.executable,
            *FLAGS,
            str(LAUNCHER),
            *rehearsal,
            "--inputs",
            input_digest(self.identity),
            "--expected",
            self.identity["manifest"],
            *args,
        ]


def input_digest(identity):
    return digest(encode({k: v for k, v in identity.items() if k not in {"native", "manifest"}}))


def preimport(argv, identity, expected, watched):
    # Do not import a different prepared image before checking the parent binding.
    if argv[0] in ("_worker", "_example"):
        check(expected == input_digest(identity))
    if argv == ["start"]:
        check(identity["mode"] == "committed")
        ledger = ROOT / ".s2-authority-v2"
        private(ledger)
        path = ledger / "authority.json"
        st = path.lstat()
        check(st.st_nlink == 1 and st.st_uid == os.geteuid() and st.st_size <= 65536)
        check(stat.S_IMODE(st.st_mode) == 0o600)
        check(input_digest(json.loads(read(path, watched))["identity"]) == input_digest(identity))


def launch(argv):
    check(os.geteuid() != 0 and sys.flags.isolated and sys.flags.no_site and not sys.flags.optimize)
    os.umask(0o077)
    rehearsal = argv[:1] == ["--rehearsal"]
    if rehearsal:
        argv = argv[1:]
    inputs = expected = None
    if argv[:1] == ["--inputs"]:
        inputs = argv[1]
        argv = argv[2:]
        check(argv[:1] == ["--expected"])
        expected = argv[1]
        argv = argv[2:]
        check(re.fullmatch(r"sha256:[a-f0-9]{64}", expected))
    check(argv)
    watched = {}
    commit, tree, files = source(rehearsal, watched)
    versions = requirements(files)
    site = (
        ROOT
        / ".venv"
        / "lib"
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages"
    )
    packages = dependencies(site, versions, watched)
    identity = {
        "format": "s2-runtime-v1",
        "mode": "rehearsal" if rehearsal else "committed",
        "commit": commit,
        "tree": tree,
        "implementation": aggregate(files),
        "dependencies": aggregate(packages),
        "lock": digest(files["uv.lock"]),
        **interpreter(watched),
    }
    preimport(argv, identity, inputs, watched)
    folder = ROOT / ".s2-runtime" / digest(encode(identity)).split(":")[1]
    # importlib.metadata.version() needs the project's own version. Never load
    # the editable distribution or its site-level import hooks.
    version = tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]
    check(re.fullmatch(r"[a-zA-Z0-9.+_-]+", version))
    contents = {
        **files,
        **{"deps/" + k: v for k, v in packages.items()},
        f"steamcompass-{version}.dist-info/METADATA": (
            f"Metadata-Version: 2.1\nName: steamcompass\nVersion: {version}\n"
        ).encode(),
        "versions.json": encode(versions),
        "inputs.json": encode(identity),
    }
    snapshot(folder, contents, watched, argv == ["prepare"])
    sys.path.extend([str(folder), str(folder / "deps")])
    from tools import s2_application, s2_operator

    check(Path(s2_application.__file__) == folder / "tools/s2_application.py")
    check(Path(s2_operator.__file__) == folder / "tools/s2_operator.py")
    identity["native"] = native(watched)
    runtime = Runtime(identity, watched)
    check(not expected or runtime.identity["manifest"] == expected)
    check(git("rev-parse", "HEAD").decode().strip() == commit)
    runtime.unchanged()
    if argv in (["prepare"], ["verify"]):
        print(json.dumps({"identity": runtime.identity, "packages": versions}, sort_keys=True))
        return 0
    return s2_operator.main(argv, runtime)


if __name__ == "__main__":
    try:
        if (
            sys.pycache_prefix != PREFIX
            or not sys.dont_write_bytecode
            or set(os.environ) - {"LC_CTYPE"}
        ):
            os.execve(
                "/usr/bin/python3", ["/usr/bin/python3", *FLAGS, str(LAUNCHER), *sys.argv[1:]], {}
            )
        result = launch(sys.argv[1:])
    except BaseException:
        print(
            "S-2 stopped. Check runtime, reviewed inputs and authorization. No retry.",
            file=sys.stderr,
        )
        result = 2
    raise SystemExit(result)
