"""Drive the real prompts on a private pseudo-terminal with invented inputs only."""

import os
import select
import subprocess
import termios
import time

from tools.s2_operator import FIXTURE_GAME, FIXTURE_ID, FIXTURE_KEY
from tools.s2_window import require


def exercise(runtime):
    master, slave = os.openpty()
    try:
        with subprocess.Popen(
            runtime.command(["_example"]),
            start_new_session=True,
            env={},
            stdin=slave,
            stdout=slave,
            stderr=slave,
        ) as process:
            try:
                _drive(process, master, slave)
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        os.close(slave)
        os.close(master)


def _drive(process, master, slave):
    until = time.monotonic() + 75
    pending = bytearray()
    initial = termios.tcgetattr(slave)

    def expect(prompt, value=None):
        while prompt not in pending:
            require(len(pending) < 8192 and time.monotonic() < until)
            if select.select([master], [], [], 0.25)[0]:
                chunk = os.read(master, 4096)
                require(chunk)
                pending.extend(chunk)
            else:
                require(process.poll() is None)
        data, _, rest = pending.partition(prompt)
        require(FIXTURE_KEY.encode() not in data)
        pending[:] = rest
        if value is not None:
            require(not termios.tcgetattr(slave)[3] & termios.ECHO)
            answer = f"{value}\n".encode()
            require(os.write(master, answer) == len(answer))

    expect(b"Type START within 2 minutes to proceed: ", "START")
    for number in (1, 2):
        if number == 2:
            expect(b"Type NEXT after that time or Ctrl+C to end and discard.")
            os.write(master, b"NEXT\n")
        expect(b"Your SteamID64 (hidden): ", FIXTURE_ID)
        expect(b"Repeat SteamID64 (hidden): ", FIXTURE_ID)
        expect(b"comparison AppID (hidden): ", FIXTURE_GAME)
        expect(b"Type RELEASE to continue: ", "RELEASE")
        expect(b"Steam key (hidden): ", FIXTURE_KEY)
        expect(b"Private Steam comparison for " + FIXTURE_ID.encode())
        expect(b"Lifetime 87 min" if number == 1 else b"Lifetime 117 min")
        if number == 2:
            expect(b"Previous lifetime 87 min   Previous two weeks 35 min")
        expect(b"Type CONFIRM within 2 minutes: ", "CONFIRM")
    expect(b"Scratch removed.")
    require(process.wait(timeout=5) == 0)
    require(termios.tcgetattr(slave) == initial)
