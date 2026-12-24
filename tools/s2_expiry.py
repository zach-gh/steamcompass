"""Independent outer expiry guard for a single terminal session, including its idle gap."""

import os
import select
import signal
import socket
import subprocess
import sys
import termios
import time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def watchdog(expires):
    from tools.s2_window import require

    host, peer = socket.socketpair()
    with host, peer:
        host.settimeout(4)
        process = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                "-X",
                "pycache_prefix=/proc/self/steamcompass-no-bytecode",
                str(Path(__file__)),
                str(peer.fileno()),
                str(os.getpid()),
                str(expires),
            ],
            pass_fds=(peer.fileno(),),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={},
        )
        peer.close()
        try:
            require(host.recv(1) == b"R")
            yield
        finally:
            host.close()
            require(process.wait(timeout=5) == 0)


def guard(channel, parent, expires):
    # Do not use the worker's wall-clock checks as our sole expiry boundary.
    def clock():
        return time.clock_gettime(time.CLOCK_BOOTTIME)

    start = clock()
    limit = expires - time.time()
    if not 0 < limit <= 86400 or os.getppid() != parent:
        raise ValueError
    saved = termios.tcgetattr(0)
    channel.sendall(b"R")
    try:
        while True:
            remaining = min(expires - time.time(), limit - (clock() - start))
            if remaining <= 0:
                if os.getppid() == parent:
                    os.kill(parent, signal.SIGKILL)
                break
            if select.select([channel], [], [], min(1, remaining))[0]:
                if not channel.recv(1):
                    break
                raise ValueError
    finally:
        termios.tcsetattr(0, termios.TCSAFLUSH, saved)
        with open("/dev/tty", "wb", buffering=0) as tty:
            tty.write(b"\x1b[?1049l")


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    parent = int(sys.argv[2])
    try:
        with socket.socket(fileno=int(sys.argv[1])) as channel:
            guard(channel, parent, float(sys.argv[3]))
    except BaseException:
        if os.getppid() == parent:
            os.kill(parent, signal.SIGKILL)
        raise SystemExit(2) from None
