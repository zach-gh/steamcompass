"""NE-1B synthetic idle fixture. Native invocation CLOSED pending future review."""

import os
import signal
import socket
import stat
import sys
from pathlib import Path

EXECUTION_AUTHORIZED = False


def main():
    if not EXECUTION_AUTHORIZED or os.geteuid() != 0:
        raise RuntimeError("NE-1B idle fixture CLOSED; no current execution authority")
    if len(sys.argv) != 2 or sys.argv[1] not in {"docker", "containerd"}:
        raise ValueError("exact synthetic role")
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    connection = None
    path = Path("/run/containerd/containerd.sock") if sys.argv[1] == "containerd" else None
    owned = None
    try:
        if path is not None:
            os.umask(0o077)
            connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            connection.bind(str(path))
            path.chmod(0o600)
            connection.listen(1)
            owned = path.lstat().st_ino
        while True:
            signal.pause()
    finally:
        if connection is not None:
            connection.close()
        if path is not None and path.exists():
            s = path.lstat()
            if stat.S_ISSOCK(s.st_mode) and s.st_uid == 0 and s.st_ino == owned:
                path.unlink()  # only the exact task fixture socket; no general cleanup


if __name__ == "__main__":
    main()
