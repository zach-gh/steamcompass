"""Reviewed privileged bootstrap only: private namespaces, fixed mounts, drop reader privilege.

Run only through the separately reviewed trusted-terminal operator procedure.
No application or third-party import while privileged; no host service/sysctl/fstab edit.
"""

import ctypes
import hashlib
import json
import os
import resource
import select
import stat
import subprocess
import sys
import time
from pathlib import Path


def require(value):
    if not value:
        raise RuntimeError("Private namespace prerequisite refused")


def identity(path):
    s = path.lstat()
    return [s.st_dev, s.st_ino, s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)]


def trusted(path, owner):
    require(path.is_absolute() and path.resolve() == path)
    for p in [path, *path.parents]:
        s = p.lstat()
        require(
            stat.S_ISDIR(s.st_mode)
            and s.st_uid in (0, owner)
            and (not s.st_mode & 0o022 or s.st_uid == 0 and s.st_mode & stat.S_ISVTX)
        )


def mount(source, target, kind, flags, data=None):
    libc = ctypes.CDLL(None, use_errno=True)

    def arg(x):
        return x.encode() if x is not None else None

    require(
        libc.mount(arg(source), arg(str(target)), arg(kind), ctypes.c_ulong(flags), arg(data)) == 0
    )


def main():
    require(len(sys.argv) == 2 and os.getuid() == os.geteuid() == 0)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    intent_path = Path(sys.argv[1])
    s = intent_path.lstat()
    uid = int(os.environ["SUDO_UID"])
    gid = int(os.environ["SUDO_GID"])
    trusted(intent_path.parent, uid)
    require(
        stat.S_ISREG(s.st_mode)
        and s.st_uid == uid
        and stat.S_IMODE(s.st_mode) == 0o600
        and s.st_nlink == 1
    )
    intent = json.loads(intent_path.read_text())
    scope = intent["execution"]
    require(
        uid == scope["owner_uid"]
        and gid == scope["owner_gid"]
        and scope["mode"] == "private-mount-net-pid-v1"
    )
    require(scope["setup_sha256"] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    require(
        all(
            os.readlink("/proc/self/ns/" + k) != scope["host_namespaces"][k]
            for k in ("mnt", "net", "pid")
        )
    )
    require(os.readlink("/proc/self/ns/user") == scope["host_user_namespace"])
    approval_path = Path(intent["approval"])
    require(approval_path.parent == intent_path.parent)
    a = approval_path.lstat()
    require(
        stat.S_ISREG(a.st_mode)
        and a.st_uid == uid
        and stat.S_IMODE(a.st_mode) == 0o600
        and a.st_nlink == 1
    )
    approval = json.loads(approval_path.read_text())
    require(
        approval["approved"] is True
        and approval["scope"]["execution"] == scope
        and approval["issued"] <= time.time() < approval["expires"]
        and approval["purpose"] == "C-1-reader"
    )
    expected_name = "C-1-reader-" + approval["authorization_id"] + ".jsonl"
    ledger = approval_path.parent / expected_name
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    require(
        rows[0]["state"] == "consumed"
        and rows[-1]["state"] == "namespace-started"
        and rows[0]["identity"] == approval["identity"]
    )
    source = Path(scope["original_source"])
    view = Path(scope["view"])
    trusted(source, uid)
    trusted(view, uid)
    require(
        source != view
        and not source.is_relative_to(view)
        and not view.is_relative_to(source)
        and view.parent == intent_path.parent
    )
    require(
        identity(source) == scope["source_directory_identity"]
        and identity(view) == intent["view_underlay_identity"]
        and not list(view.iterdir())
    )
    fd = os.open(source, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        require(
            [st.st_dev, st.st_ino, st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)]
            == scope["source_directory_identity"]
        )
        mount(None, "/", None, 1 << 14 | 1 << 18)  # recursive private propagation first
        mount("/proc/self/fd/" + str(fd), view, None, 4096)
        mount(None, view, None, 4096 | 32 | 1 | 2 | 4 | 8)
        mount("tmpfs", source, "tmpfs", 1 | 2 | 4 | 8, "mode=000,size=4096")
    finally:
        os.close(fd)
    # Eliminate common host socket/temp aliases within this namespace only.
    mount("tmpfs", "/run", "tmpfs", 1 | 2 | 4 | 8, "mode=0755,size=4096")
    mount("tmpfs", "/tmp", "tmpfs", 2 | 4 | 8, "mode=1777,size=33554432")
    subprocess.run(["/usr/bin/ip", "link", "set", "lo", "up"], check=True, timeout=5)
    python = Path(intent["python"])
    require(python.is_absolute() and python.parent.name == "bin")
    command = [
        "/usr/bin/setpriv",
        "--reuid=" + str(uid),
        "--regid=" + str(gid),
        "--clear-groups",
        "--bounding-set=-all",
        "--inh-caps=-all",
        "--ambient-caps=-all",
        "--no-new-privs",
        str(python),
        "-I",
        str(Path(__file__).resolve().parent / "qualification_entry.py"),
        "cache-qualify-inner",
        "--approval",
        str(approval_path),
        "--ledger-root",
        str(approval_path.parent),
        "--source",
        str(source),
        "--store",
        intent["application"],
        "--isolation",
        str(intent_path),
    ]
    # The root guardian accepts no RPC/input after this fixed spawn. Its timeout
    # kills only its own reader; exit of namespace PID1 kills residual descendants.
    require(sys.stdin.readline(100) == "RUN:" + approval["authorization_id"] + "\n")
    reader = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin", "HOME": intent["owner_home"]},
    )
    end = time.monotonic() + min(550, approval["expires"] - time.time())
    try:
        while reader.poll() is None:
            ready, _, _ = select.select([0], [], [], 0.2)
            if ready or time.monotonic() >= end:
                reader.kill()
                reader.wait(timeout=5)
                return 2
        return reader.returncode
    finally:
        if reader.poll() is None:
            reader.kill()
            reader.wait(timeout=5)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print("Private namespace bootstrap refused; retain consumed intent", file=sys.stderr)
        raise SystemExit(2) from None
