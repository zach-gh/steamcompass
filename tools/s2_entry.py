"""Bounded, hidden credential entry before any request in an attended S-2 window."""

import math
import os
import select
import termios
import time

from tools.s2_window import require

ENTRY_SECONDS = 600
REOPEN_SECONDS = 180
MAX_ENTRY = 2 * ENTRY_SECONDS + REOPEN_SECONDS


class _Elapsed(TimeoutError):
    """Only expiration of the local input timer can offer another entry."""


class Entry:
    def __init__(self, check):
        self.check = check
        self.end = time.monotonic() + ENTRY_SECONDS
        self.reopened = False
        self.fd = None

    def read(self, prompt):
        fd = self.fd
        require(fd is not None)
        termios.tcflush(fd, termios.TCIFLUSH)
        os.write(fd, ("\n" + prompt + "\n").encode())
        try:
            while True:
                self.check()
                require(not termios.tcgetattr(fd)[3] & (termios.ECHO | termios.ECHONL))
                left = self.end - time.monotonic()
                if left <= 0:
                    raise _Elapsed
                minutes, seconds = divmod(math.ceil(left), 60)
                os.write(fd, f"\r[{minutes:02}:{seconds:02} remaining] Input hidden > ".encode())
                if select.select([fd], [], [], min(1, left))[0]:
                    line = os.read(fd, 256)
                    require(line.endswith(b"\n") and line.isascii())
                    self.check()
                    if time.monotonic() >= self.end:
                        raise _Elapsed
                    return line[:-1].decode("ascii")
        finally:
            os.write(fd, b"\n")

    def collect(self, read_group):
        """Re-enter one timed-out group in place. Never rerun a reservation or exchange."""
        self.check()
        with open("/dev/tty", "r+b", buffering=0) as tty:
            fd = tty.fileno()
            saved = termios.tcgetattr(fd)
            require(saved[3] & termios.ICANON and saved[3] & termios.ISIG)
            hidden = saved.copy()
            hidden[3] &= ~(termios.ECHO | termios.ECHONL)
            try:
                termios.tcsetattr(fd, termios.TCSAFLUSH, hidden)
                self.fd = fd
                while True:
                    try:
                        return read_group()
                    except _Elapsed:
                        if self.reopened:
                            os.write(
                                fd, b"Entry timed out again. Session closed. Do not restart.\n"
                            )
                            raise
                    self.check()
                    self.reopened = True
                    self.end = time.monotonic() + REOPEN_SECONDS
                    require(
                        self.read(
                            "Entry timed out. No request sent in this window.\n"
                            "Type REOPEN for 10 more minutes or Ctrl+C to stop: "
                        )
                        == "REOPEN"
                    )
                    self.check()
                    self.end = time.monotonic() + ENTRY_SECONDS
            finally:
                self.fd = None
                termios.tcsetattr(fd, termios.TCSAFLUSH, saved)
