"""Private finite reader enclosure; root mounts only through reviewed owner terminal."""

import errno
import hashlib
import json
import os
import re
import socket
import stat
import subprocess
import sys
from pathlib import Path

from tools.qualification_runtime import Refused, digest

ROOT = Path(__file__).resolve().parents[1]
NAMESPACES = ("mnt", "net", "pid")


def require(value):
    if not value:
        raise Refused()


def nsids():
    return {key: os.readlink("/proc/self/ns/" + key) for key in NAMESPACES}


def identity(path):
    s = path.lstat()
    return [s.st_dev, s.st_ino, s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)]


def helper_files():
    paths = {
        Path("/usr/bin/" + name).resolve()
        for name in ("unshare", "setpriv", "ip", "sudo", "python3")
    }
    for path in list(paths):
        text = subprocess.check_output(["/usr/bin/ldd", str(path)], text=True, timeout=10)
        paths.update(
            Path(x).resolve()
            for x in re.findall(r"(/[a-zA-Z0-9_./+-]+)", text)
            if Path(x).is_file()
        )
    return {str(p): digest(p) for p in sorted(paths)}


def execution_scope(source, view):
    return {
        "mode": "private-mount-net-pid-v1",
        "original_source": str(source),
        "view": str(view),
        "source_directory_identity": identity(source),
        "owner_uid": os.getuid(),
        "owner_gid": os.getgid(),
        "host_namespaces": nsids(),
        "host_user_namespace": os.readlink("/proc/self/ns/user"),
        "helper_files": helper_files(),
        "setup_sha256": digest(ROOT / "tools/reader_namespace_setup.py"),
        "operator_exclusive": True,
        "rehearsal_fault": "none",
    }


def file_state(source):
    result = {}
    for name in ("reports.sqlite3", "receipt.json"):
        fd = os.open(source / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:

            def stamp(s):
                return [
                    s.st_dev,
                    s.st_ino,
                    s.st_uid,
                    s.st_gid,
                    stat.S_IMODE(s.st_mode),
                    s.st_size,
                    s.st_mtime_ns,
                    s.st_ctime_ns,
                ]

            s = os.fstat(fd)
            require(
                stat.S_ISREG(s.st_mode)
                and s.st_uid == os.getuid()
                and not s.st_mode & 0o077
                and s.st_nlink == 1
            )
            before = stamp(s)
            h = hashlib.sha256()
            while block := os.read(fd, 1024 * 1024):
                h.update(block)
            require(stamp(os.fstat(fd)) == before)
            result[name] = {"identity": before, "sha256": h.hexdigest()}
        finally:
            os.close(fd)
    return result


def verify(scope):
    require(scope["mode"] == "private-mount-net-pid-v1")
    current = nsids()
    require(all(current[k] != scope["host_namespaces"][k] for k in NAMESPACES))
    require(os.readlink("/proc/self/ns/user") == scope["host_user_namespace"])
    require(
        os.getuid() == os.geteuid() == scope["owner_uid"]
        and os.getgid() == os.getegid() == scope["owner_gid"]
    )
    status = dict(
        line.split(":", 1)
        for line in Path("/proc/self/status").read_text().splitlines()
        if ":" in line
    )
    require(
        all(
            int(status[k].strip(), 16) == 0
            for k in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")
        )
        and status["NoNewPrivs"].strip() == "1"
        and not status["Groups"].strip()
    )
    require([name for _, name in socket.if_nameindex()] == ["lo"])
    require(len(Path("/proc/net/route").read_text().splitlines()) == 1)
    require(
        all(
            row.split()[-1] == "lo" for row in Path("/proc/net/ipv6_route").read_text().splitlines()
        )
    )
    with socket.socket() as probe:
        probe.settimeout(0.2)
        try:
            probe.connect(("198.51.100.1", 443))
        except OSError as e:
            require(e.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH))
        else:
            raise Refused()
    flags = {}
    for name in ("reports.sqlite3", "receipt.json"):
        fd = os.open(Path(scope["view"]) / name, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            flags[name] = bool(os.fstatvfs(fd).f_flag & os.ST_RDONLY)
            require(flags[name])
        finally:
            os.close(fd)
    try:
        os.stat(Path(scope["original_source"]) / "reports.sqlite3")
    except (FileNotFoundError, PermissionError):
        pass
    else:
        raise Refused()
    # Independent open-for-write refusal; never issue a write against the file.
    try:
        fd = os.open(Path(scope["view"]) / "reports.sqlite3", os.O_WRONLY | os.O_NOFOLLOW)
    except OSError as e:
        require(e.errno == errno.EROFS)
    else:
        os.close(fd)
        raise Refused()
    return {
        "mode": scope["mode"],
        "kernel_verified": True,
        "owner_uid_gid_verified": True,
        "capabilities_zero": True,
        "no_new_privileges": True,
        "private_proc_pid_namespace": True,
        "loopback_only": True,
        "external_connect_refused": True,
        "source_descriptors_ST_RDONLY": flags,
        "open_for_write_EROFS": True,
        "original_alias_inaccessible": True,
    }


def run(authorization, source, application, operation, record):
    from tools.finite_cache_reader import exercise

    require(operation is exercise and sys.stdin.isatty() and sys.stderr.isatty())
    require(
        all(
            not p.is_relative_to("/tmp") and not p.is_relative_to("/run")
            for p in (source, application, authorization.path)
        )
    )
    scope = authorization.data["scope"]["execution"]
    view = Path(scope["view"])
    require(nsids() == scope["host_namespaces"] and scope["operator_exclusive"] is True)
    require(identity(source) == scope["source_directory_identity"])
    require(scope["setup_sha256"] == digest(ROOT / "tools/reader_namespace_setup.py"))
    for path, h in scope["helper_files"].items():
        require(digest(Path(path)) == h)
    require(not os.path.lexists(view) and view.parent == authorization.path.parent)
    initial = file_state(source)
    binding = authorization.data["scope"]["binding"]
    require(
        initial["reports.sqlite3"]["sha256"] == binding["database_sha256"]
        and initial["receipt.json"]["sha256"] == binding["receipt_sha256"]
    )
    view.mkdir(mode=0o700)
    underlay = identity(view)
    intent_path = authorization.path.parent / (
        authorization.data["authorization_id"] + ".namespace-intent.json"
    )
    intent = {
        "execution": scope,
        "python": sys.executable,
        "owner_home": str(Path.home()),
        "view_underlay_identity": underlay,
        "approval": str(authorization.path),
        "application": str(application),
        "initial_source": initial,
        "attestation_clean": getattr(authorization.attestation, "clean", False),
    }
    child = None
    result = None
    failure = None
    terminal = None
    control = None
    audit = {}
    try:
        with intent_path.open("x") as f:
            os.chmod(intent_path, 0o600)
            json.dump(intent, f)
            f.flush()
            os.fsync(f.fileno())
        record({"state": "namespace-started"})
        command = [
            "/usr/bin/sudo",
            "/usr/bin/unshare",
            "--mount",
            "--net",
            "--pid",
            "--fork",
            "--kill-child",
            "--mount-proc",
            "--propagation",
            "private",
            "/usr/bin/python3",
            "-I",
            "-S",
            str(ROOT / "tools/reader_namespace_setup.py"),
            str(intent_path),
        ]
        terminal = open("/dev/tty", "wb", buffering=0)
        child = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stdin=subprocess.PIPE,
            stderr=terminal,
            env={"PATH": "/usr/bin:/bin", "HOME": str(Path.home())},
        )
        control = child.stdin
        control.write(("RUN:" + authorization.data["authorization_id"] + "\n").encode())
        control.flush()
        child.stdin = None  # Preserve the liveness pipe until completion/cancellation.
        out, _ = child.communicate(timeout=590)
        with intent_path.with_suffix(".capture").open("xb") as f:
            os.chmod(f.name, 0o600)
            f.write(out)
        require(child.returncode == 0 and len(out) <= 1024 * 1024)
        result = json.loads(out)
        require(isinstance(result, dict))
    except BaseException as e:
        failure = e
    finally:
        if control is not None:
            control.close()
        if terminal is not None:
            terminal.close()
        # Root guardian has its own <=550s timeout; no broad privileged kill/recovery.
        if child is not None and child.poll() is None:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                failure = Refused()
        try:
            after = file_state(source)
            unchanged = initial == after and identity(source) == scope["source_directory_identity"]
            clean = child is None or child.poll() is not None
            if clean and identity(view) == underlay and not list(view.iterdir()):
                view.rmdir()
            audit = {
                "before": initial,
                "after": after,
                "source_unchanged": unchanged,
                "namespace_exited": clean,
                "view_teardown_verified": not os.path.lexists(view),
            }
            with intent_path.with_suffix(".audit.json").open("x") as f:
                os.chmod(f.name, 0o600)
                json.dump(audit, f)
                f.flush()
                os.fsync(f.fileno())
            require(unchanged and clean and not os.path.lexists(view))
        except BaseException:
            failure = Refused()
    if failure is not None:
        raise Refused() from None
    require(result is not None)
    result["source_before_after"] = audit
    result["checks"]["source_unchanged"] = True
    return result
