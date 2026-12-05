"""Independent deadline monitor. IPC contains deadlines only; never credentials or bodies."""

import os
import select
import signal
import socket
import sys
import termios
import time


def monitor(fd, parent):
    channel = socket.socket(fileno=fd)
    limits = []
    terminal = -1
    attributes = None
    try:
        try:
            terminal = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
            attributes = termios.tcgetattr(terminal)
        except OSError:
            pass
        channel.sendall(b"R")
        while True:
            remaining = min(limits) - time.monotonic() if limits else 2
            if remaining <= 0:
                if os.getppid() == parent:
                    os.kill(parent, signal.SIGKILL)
                    if attributes is not None:
                        termios.tcsetattr(terminal, termios.TCSANOW, attributes)
                        os.write(terminal, b"\x1b[2J\x1b[H\x1b[?1049l")
                return
            if not select.select([channel], [], [], remaining)[0]:
                continue
            body = channel.recv(128)
            if not body:
                return
            # SOCK_SEQPACKET preserves one bounded command per record.
            if body == b"-" and len(limits) > 1:
                limits.pop()
            elif body.startswith(b"+") and len(limits) < 16:
                end = float(body[1:])
                if not time.monotonic() < end < time.monotonic() + 2001:
                    raise ValueError
                limits.append(end)
            else:
                raise ValueError
            channel.sendall(b"A")
    finally:
        channel.close()
        if terminal >= 0:
            os.close(terminal)


if __name__ == "__main__":
    try:
        monitor(int(sys.argv[1]), int(sys.argv[2]))
    except BaseException:
        # A monitor failure must fail closed, including while parent is in native code.
        parent = int(sys.argv[2])
        if os.getppid() == parent:
            os.kill(parent, signal.SIGKILL)
        raise SystemExit(2) from None
