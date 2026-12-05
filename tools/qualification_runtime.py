"""Complete finite-run attestation; no provider I/O or credential discovery."""

import base64
import csv
import hashlib
import importlib.metadata
import io
import platform
import re
import ssl
import subprocess
import sys
import sysconfig
import tomllib
from dataclasses import dataclass
from pathlib import Path

import steamcompass

ROOT = Path(__file__).resolve().parents[1]


class Refused(Exception):
    def __init__(self):
        super().__init__("Finite operation refused; retain its consumed ledger; no retry")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def stamp(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


@dataclass(repr=False)
class Attestation:
    identity: dict
    watched: dict
    clean: bool = False

    def unchanged(self):
        if self.clean and (
            subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            != self.identity["commit"]
            or subprocess.check_output(
                ["git", "status", "--porcelain", "--untracked-files=all"], cwd=ROOT, text=True
            ).strip()
        ):
            raise Refused()
        if any(stamp(path) != expected for path, expected in self.watched.items()):
            raise Refused()


def attest(*, clean=True):
    if clean and (
        not sys.flags.isolated
        or not sys.dont_write_bytecode
        or sys.pycache_prefix != "/proc/self/steamcompass-no-bytecode"
    ):
        raise Refused()

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL, text=True
        ).strip()

    if clean and git("status", "--porcelain", "--untracked-files=all"):
        raise Refused()
    source = ROOT / "src/steamcompass"
    installed = Path(steamcompass.__file__).resolve().parent
    if source == installed:
        raise Refused()

    def files(root):
        return {
            str(p.relative_to(root)): p
            for p in root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
        }

    authored, packaged = files(source), files(installed)
    if authored.keys() != packaged.keys() or any(
        digest(p) != digest(packaged[name]) for name, p in authored.items()
    ):
        raise Refused()
    watched = {}

    def hash_files(paths):
        h = hashlib.sha256()
        for label, path in sorted(paths):
            before = stamp(path)
            h.update(label.encode() + b"\0" + bytes.fromhex(digest(path)))
            if stamp(path) != before:
                raise Refused()
            watched[path] = before
        return "sha256:" + h.hexdigest()

    executable = [
        (str(p.relative_to(ROOT)), p)
        for folder in ("src", "tools")
        for p in (ROOT / folder).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    ]
    executable += [
        (name, ROOT / name) for name in ("uv.lock", "pyproject.toml", "container/requirements.txt")
    ]
    executable += [("installed/" + name, p) for name, p in packaged.items()]
    executable_hash = hash_files(executable)
    locked = tomllib.loads((ROOT / "uv.lock").read_text())
    versions = {re.sub(r"[-_.]+", "-", p["name"].lower()): p["version"] for p in locked["package"]}
    distribution_files = []
    for distribution in importlib.metadata.distributions():
        name = re.sub(r"[-_.]+", "-", distribution.metadata["Name"].lower())
        if versions.get(name) != distribution.version or distribution.files is None:
            raise Refused()
        # Verify installed bytes against each wheel's RECORD, then bind all files,
        # including metadata/data/native extensions and entry-point wrappers.
        record = distribution.read_text("RECORD")
        if record is None:
            raise Refused()
        for relative, expected, _ in csv.reader(io.StringIO(record)):
            path = Path(distribution.locate_file(relative)).resolve()
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            if not path.is_file():
                raise Refused()
            if expected:
                algorithm, encoded = expected.split("=", 1)
                if (
                    algorithm != "sha256"
                    or base64.urlsafe_b64encode(bytes.fromhex(digest(path))).decode().rstrip("=")
                    != encoded
                ):
                    raise Refused()
            elif not relative.endswith("/RECORD"):
                raise Refused()
            distribution_files.append((name + "/" + relative, path))
    # Bind the interpreter and entire stdlib/native runtime tree, not just imported
    # source subsets. Distro shared libraries mapped by Python are bound too.
    stdlib = Path(sysconfig.get_path("stdlib"))
    runtime = [("python", Path(sys.executable).resolve())]
    runtime += [
        ("stdlib/" + n, p) for n, p in files(stdlib).items() if "site-packages" not in p.parts
    ]
    for line in Path("/proc/self/maps").read_text().splitlines():
        value = line.split()[-1]
        if value.startswith("/") and ".so" in value and Path(value).is_file():
            runtime.append(("shared/" + Path(value).name, Path(value)))
    for site in {sysconfig.get_path("purelib"), sysconfig.get_path("platlib")}:
        runtime += [("site/" + name, p) for name, p in files(Path(site)).items()]
    identity = {
        "format": "steamcompass-executable-v1",
        "commit": git("rev-parse", "HEAD"),
        "tree": git("rev-parse", "HEAD^{tree}"),
        "implementation": executable_hash,
        "dependencies": hash_files(distribution_files),
        "runtime": hash_files(runtime),
        "lock": "sha256:" + digest(ROOT / "uv.lock"),
        "python": platform.python_version(),
        "openssl": ssl.OPENSSL_VERSION,
        "platform": sysconfig.get_platform(),
    }
    return Attestation(identity, watched, clean)
