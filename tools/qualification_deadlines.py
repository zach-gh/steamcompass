"""Single independently scheduled kill monitor for a finite execution, not a worker pool."""

import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from tools.qualification_runtime import Refused

_ACTIVE = None
_LIMITS = []


class Monitor:
    def __init__(self):
        self.channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.channel.settimeout(2)
        self.process = None
        try:
            self.process = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-B",
                    "-X",
                    "pycache_prefix=/proc/self/steamcompass-no-bytecode",
                    str(Path(__file__).with_name("qualification_watchdog.py")),
                    str(peer.fileno()),
                    str(os.getpid()),
                ],
                pass_fds=(peer.fileno(),),
                env={},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            peer.close()
            if self.channel.recv(1) != b"R":
                raise Refused()
            self.change(b"+" + repr(time.monotonic() + 2000).encode())
        except BaseException:
            peer.close()
            self.close()
            raise Refused() from None

    def change(self, body):
        if self.process.poll() is not None:
            raise Refused()
        self.channel.sendall(body)
        if self.channel.recv(1) != b"A":
            raise Refused()

    def close(self):
        self.channel.close()  # EOF releases monitor; no secrets or stop payload.
        if self.process is not None:
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)


@contextmanager
def hard_deadlines():
    global _ACTIVE
    if _ACTIVE is not None:
        yield _ACTIVE
        return
    monitor = Monitor()
    _ACTIVE = monitor
    try:
        yield monitor
    finally:
        _ACTIVE = None
        monitor.close()


def cooperative_delay(remaining):
    return max(remaining * 0.8, remaining - 0.2) if _ACTIVE is not None else remaining


def check_deadline():
    if _LIMITS and time.monotonic() >= min(_LIMITS):
        raise Refused()


@contextmanager
def native_boundary(end):
    monitor = _ACTIVE
    if monitor is None:
        # The shared signal timer remains useful for historical/direct unit tests.
        # Actual execute/build/acquisition always enter hard_deadlines first.
        yield
        return
    monitor.change(b"+" + repr(end).encode())
    _LIMITS.append(end)
    try:
        yield
    finally:
        _LIMITS.pop()
        monitor.change(b"-")
        if time.monotonic() >= end:
            raise Refused()
