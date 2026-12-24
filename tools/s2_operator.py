"""Attended S-2 only. Launch via the verified runtime, never the application server."""

import fcntl
import getpass
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time
import warnings
from pathlib import Path

from steamcompass.credentials import directory, publish
from steamcompass.engine_models import bounded_json
from tools.execute_qualification import read_approval
from tools.qualification_deadlines import hard_deadlines
from tools.qualification_runtime import Refused
from tools.qualification_transport import deadline
from tools.s2_application import observe
from tools.s2_entry import MAX_ENTRY, Entry
from tools.s2_exchange import OwnerTerminal
from tools.s2_memory import MAX_PACKET, MemoryStore, SessionClock, boot, check_spill, protect
from tools.s2_window import Window, events, ledger, require

_ACTIVE = None
PURPOSE = "S-2-attended-owned-recent-v2"
SCOPE = "owned-appinfo-no-free+recent-100"
FIXTURE_ID = str((0x01100001 << 32) + 0xFFFFFFFE)
FIXTURE_GAME = 4200001
# Allow the shared entry clock, pair (30 s), comparison (120 s) and worker startup.
APPROVAL_SECONDS = MAX_ENTRY + 210
WORKER_SECONDS = APPROVAL_SECONDS + 60
WINDOW_SECONDS = WORKER_SECONDS + 30
START_PROMPT = 120
START_SECONDS = START_PROMPT + 2 * WINDOW_SECONDS + 3600 + 40
FIXTURE_KEY = "syntheticRehearsalOnly"  # pragma: allowlist secret - invented


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def _exclusive(path, data):
    with directory(path.parent) as parent:
        publish(parent, path.name, _encode(data), initial=True)


def _record(path):
    return bounded_json(read_approval(path)[0])


def location(folder):
    with directory(folder) as parent:
        st = os.fstat(parent)
        return [str(folder), st.st_dev, st.st_ino]


def _grant(runtime, folder, synthetic):
    """The launcher has no option to issue or reset a real approval."""
    path = folder / "authority.json"
    body, stamp = read_approval(path)
    data = bounded_json(body)
    require(
        set(data)
        == {
            "purpose",
            "identity",
            "authorization_id",
            "issued",
            "expires",
            "requests",
            "country",
            "synthetic",
            "ledger",
        }
    )
    require(data["ledger"] == location(folder))
    require(data["synthetic"] is synthetic and data["purpose"] == PURPOSE)
    require(data["requests"] == 4 and data["identity"] == runtime.identity)
    require(re.fullmatch(r"[0-9a-f]{32}", data["authorization_id"]))
    require(re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,54}", data["country"]))
    start, end = data["issued"], data["expires"]
    require(all(type(x) in (float, int) and math.isfinite(x) for x in (start, end)))
    require(0 < start <= time.time() < end <= start + 86400)
    if not synthetic:
        require(
            runtime.identity["mode"] == "committed" and folder == runtime.root / ".s2-authority-v2"
        )
        require(data["country"] != "Synthetic")
    return data, (body, stamp)


def _operator_tty():
    require(all(os.isatty(fd) and os.tcgetpgrp(fd) == os.getpgrp() for fd in (0, 2)))
    require(os.ttyname(0) == os.ttyname(2))
    with open("/dev/tty", "rb", buffering=0) as tty:
        require(os.tcgetpgrp(tty.fileno()) == os.getpgrp())


def _confirm(prompt, answer):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        require(getpass.getpass(prompt) == answer)


class _Terminal(OwnerTerminal):
    def __init__(self, number, country, check=_operator_tty):
        _operator_tty()
        super().__init__()
        self.number = number
        print(
            f"Window {number} of 2. Temporary processing in {country}. "
            "Only your account, this registered application and these two Steam reads. "
            "No backup, export or repeat. Steam data is provided as available, "
            "subject to Valve's warranty exclusions and limits of liability. "
            "Review the S-2 privacy and Steam terms notice before continuing. "
            "You have 10 minutes for ID, game, release and key together. "
            "If entry times out, type REOPEN within 3 minutes for one more try. "
            "All input is hidden. Cancel with Ctrl+C.",
            file=sys.stderr,
        )
        self.entry = Entry(check)
        self.selection = self.entry.collect(lambda: OwnerTerminal.identify(self, self.entry.read))

    def key(self):
        return self.entry.read("Separately approved finite Steam key (hidden): ")

    def identify(self):
        return self.selection

    def compare(self, private):
        if "attended_release" in private:
            if self.number == 1:
                text = (
                    "I own this account and eligible registration, accept the notice "
                    "and request both reads now."
                )
            else:
                text = (
                    "I independently saw BOTH playtime values increase for this game "
                    "and request both reads now."
                )
            require(self.entry.read(text + " Type RELEASE to continue: ") == "RELEASE")
        else:
            with open("/dev/tty", "w") as tty:
                tty.write("\x1b[?1049h\x1b[2J\x1b[H")
                try:
                    tty.write(f"Private Steam comparison for {private['requested_identity']}\n")
                    counts = private["observations"]
                    tty.write(
                        f"Owned games {counts['owned']}   Recently played {counts['recent']}\n"
                    )
                    minutes = private["minutes"]
                    tty.write(
                        f"AppID {private['chosen_appid']}   Lifetime {minutes['owned']} min   "
                        f"Last two weeks {minutes['recent']} min\n"
                    )
                    if old := private["previous_minutes"]:
                        tty.write(
                            f"Previous lifetime {old[0]} min   Previous two weeks {old[1]} min\n"
                        )
                    tty.flush()
                    _confirm(
                        "Identity, counts and minutes match? Type CONFIRM within 2 minutes: ",
                        "CONFIRM",
                    )
                finally:
                    tty.write("\x1b[2J\x1b[H\x1b[?1049l")
                    tty.flush()
        return True


def _deny_network(event, args):
    if event in ("socket.getaddrinfo", "socket.connect", "socket.sendto", "socket.bind"):
        raise Refused()


def session(window):
    require(_ACTIVE is not None and window is _ACTIVE and type(window) is _Session)
    window.check()
    return window


class _Session(Window):
    def __init__(self, folder, number, runtime, clock, grant, proof, terminal, key, database):
        self.database = database
        self.terminal = terminal
        self.grant = grant
        self.proof = proof
        self.marker = read_approval(folder / "consumed.json")
        self.folder = folder
        self.number = number
        owner, _ = terminal.identify()
        require(re.fullmatch(r"[0-9]{17}", owner))
        self.commitment = hmac.digest(key, b"owner:" + owner.encode(), hashlib.sha256).hex()
        run = grant["authorization_id"]
        path = ledger(folder, number, run).with_suffix(".json")
        now = clock()
        require(grant["expires"] - now >= 180)
        data = {
            "purpose": f"S-2-{number}",
            "authorization_id": run,
            "identity": runtime.identity,
            "issued": now,
            "expires": min(now + APPROVAL_SECONDS, grant["expires"]),
            "approval_file": str(path),
            "owner": self.commitment,
            "consent": SCOPE,
            "release": "attended-once",
            "comparison": "baseline" if number == 1 else "owner-observed-increase",
        }
        _exclusive(path, data)
        super().__init__(folder, number, run, runtime, owner, clock)

    def _owner_binding(self):
        return self.commitment

    def check(self):
        super().check()
        require(read_approval(self.folder / "consumed.json") == self.marker)
        require(location(self.folder) == self.grant["ledger"])
        require(_record(self.folder / "consumed.json") == {"run": self.grant["authorization_id"]})
        require(read_approval(self.folder / "authority.json") == self.proof)
        require(self.clock() < self.grant["expires"])
        if not self.grant["synthetic"]:
            check_spill()
            _operator_tty()

    def binding(self):
        return self.terminal, None if self.grant["synthetic"] else socket

    def fixture(self, kind):
        require(self.grant["synthetic"])
        delta = (self.number - 1) * 30
        game = {"appid": FIXTURE_GAME, "name": "Glass Harbor", "playtime_forever": 87 + delta}
        if kind == "recent":
            game["playtime_2weeks"] = 35 + delta
        count = "game_count" if kind == "owned" else "total_count"
        return _encode({"response": {count: 1, "games": [game]}})


def _send(sock, packet):
    require(len(packet) <= MAX_PACKET)
    sock.sendall(struct.pack("!I", len(packet)) + packet)


def _receive(sock, limit=MAX_PACKET):
    def exact(size):
        data = bytearray()
        while len(data) < size:
            chunk = sock.recv(min(size - len(data), 65536))
            require(chunk)
            data.extend(chunk)
        return bytes(data)

    size = struct.unpack("!I", exact(4))[0]
    require(size <= limit)
    return exact(size)


def _worker(runtime, channel, expected_parent):
    global _ACTIVE
    protect(expected_parent)
    channel.settimeout(330)
    task = bounded_json(_receive(channel, 4096))
    synthetic = task["synthetic"]
    require(type(synthetic) is bool and task["number"] in (1, 2))
    if synthetic:
        sys.addaudithook(_deny_network)
    folder = Path(task["folder"])
    grant, proof = _grant(runtime, folder, synthetic)
    require(hmac.compare_digest(task["grant"], hashlib.sha256(proof[0]).hexdigest()))
    require(_record(folder / "consumed.json") == {"run": grant["authorization_id"]})
    number = task["number"]
    clock = SessionClock(
        task["origin"], grant["expires"], shift=3610 if synthetic and number == 2 else 0
    )
    clock()
    key = _receive(channel, 32)
    require(len(key) == 32)
    database = MemoryStore()
    try:
        if number == 2:
            database.reopen(key, proof[0], _receive(channel))

        marker = read_approval(folder / "consumed.json")

        def check_identity():
            clock()
            runtime.unchanged()
            _operator_tty()
            require(location(folder) == grant["ledger"])
            require(read_approval(folder / "authority.json") == proof)
            require(read_approval(folder / "consumed.json") == marker)
            if not synthetic:
                check_spill()

        with hard_deadlines(), deadline(time.monotonic() + MAX_ENTRY + 15):
            terminal = _Terminal(number, grant["country"], check_identity)
        window = _Session(folder, number, runtime, clock, grant, proof, terminal, key, database)
        terminal.entry.check = window.check
        _ACTIVE = window
        observe(window)
        window.check()
        if number == 1:
            with database.transaction() as c:
                due, count = c.execute("SELECT max(due),count(*) FROM sync_schedules").fetchone()
                require(count == 2 and due > clock())
            _send(channel, struct.pack("!d", due))
            _send(channel, database.seal(key, proof[0]))
        else:
            with database.transaction() as c:
                for query in (
                    "sync_schedules",
                    "profile_consent WHERE status='granted'",
                    "app_users WHERE enabled=1",
                    "provider_credentials",
                ):
                    require(not c.execute("SELECT 1 FROM " + query).fetchone())
            _send(channel, b"reconciled")
    finally:
        _ACTIVE = None
        database.close()


def _launch(runtime, folder, grant, proof, origin, number, key, checkpoint):
    task = {
        "folder": str(folder),
        "synthetic": grant["synthetic"],
        "number": number,
        "origin": origin,
        "grant": hashlib.sha256(proof[0]).hexdigest(),
    }
    host, child = socket.socketpair()
    with host, child:
        host.settimeout(WORKER_SECONDS)
        command = runtime.command(["_worker", str(child.fileno()), str(os.getpid())])
        process = subprocess.Popen(
            command, env={}, pass_fds=(child.fileno(),), stdout=subprocess.DEVNULL
        )
        child.close()
        try:
            _send(host, _encode(task))
            _send(host, key)
            if number == 2:
                _send(host, checkpoint)
                require(_receive(host, 16) == b"reconciled")
                result = None
            else:
                due = struct.unpack("!d", _receive(host, 8))[0]
                result = (due, _receive(host))
            require(process.wait(timeout=10) == 0)
            receipt = ledger(folder, number, grant["authorization_id"])
            lines = read_approval(receipt)[0].splitlines()
            require(
                [bounded_json(line) for line in lines] == list(events(number, runtime.identity))
            )
            return result
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


def _wait(clock, due, expires, synthetic, recheck):
    require(clock() < due and due + WINDOW_SECONDS < expires)
    print(
        "First observation confirmed. Leave this terminal open and the computer awake. "
        "Play the chosen game normally, exit it and check both playtime increases in Steam.",
        flush=True,
    )
    print(
        "Start the second entry before",
        time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(expires - WINDOW_SECONDS)),
        "\nEarliest second release",
        time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(due)),
        "\nType NEXT after that time or Ctrl+C to end and discard.",
        flush=True,
    )
    while True:
        recheck()
        if not synthetic:
            check_spill()
            _operator_tty()
        remaining = expires - clock() - WINDOW_SECONDS
        require(remaining > 0)
        if select.select([0], [], [], min(15, remaining))[0]:
            answer = os.read(0, 64)
            require(answer == b"NEXT\n")
            if synthetic or clock() >= due:
                return
            print("The second observation is not due yet. Type NEXT when eligible.", flush=True)


def _run(runtime, folder, approved):
    synthetic = approved["synthetic"]
    grant, proof = _grant(runtime, folder, synthetic)
    require(approved == grant)
    origin = [time.time(), boot(), time.monotonic()]
    clock = SessionClock(origin, grant["expires"])
    require(grant["expires"] - clock() > START_SECONDS)
    runtime.unchanged()
    if not synthetic:
        check_spill()
    require(set(folder.iterdir()) == {folder / "authority.json"})
    _operator_tty()
    _exclusive(folder / "consumed.json", {"run": grant["authorization_id"]})
    marker = read_approval(folder / "consumed.json")

    def recheck():
        runtime.unchanged()
        require(location(folder) == grant["ledger"])
        require(read_approval(folder / "authority.json") == proof)
        require(read_approval(folder / "consumed.json") == marker)

    with hard_deadlines(), deadline(time.monotonic() + START_PROMPT):
        _confirm("One-use session reserved. Type START within 2 minutes to proceed: ", "START")
    require(_grant(runtime, folder, synthetic) == (grant, proof))
    require(grant["expires"] - clock() > START_SECONDS - START_PROMPT)
    key = secrets.token_bytes(32)
    checkpoint = None
    try:
        for number in (1, 2):
            recheck()
            remaining = grant["expires"] - clock()
            require(remaining > WINDOW_SECONDS)
            with hard_deadlines(), deadline(time.monotonic() + WORKER_SECONDS):
                result = _launch(runtime, folder, grant, proof, origin, number, key, checkpoint)
            if number == 1:
                due, checkpoint = result
                del result
                _wait(clock, due, grant["expires"], synthetic, recheck)
        recheck()
        clock()
        _exclusive(folder / "completed.json", {"result": "reconciled", "windows": 2, "intents": 4})
    finally:
        del checkpoint, key


def _synthetic(runtime):
    require(os.getsid(0) == os.getpid())
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    _operator_tty()
    sys.addaudithook(_deny_network)
    with tempfile.TemporaryDirectory(prefix="s2-check-", dir=runtime.root / ".s2-runtime") as root:
        folder = Path(root)
        now = time.time()
        grant = {
            "ledger": location(folder),
            "purpose": PURPOSE,
            "authorization_id": secrets.token_hex(16),
            "identity": runtime.identity,
            "synthetic": True,
            "country": "Synthetic",
            "requests": 4,
            "issued": now,
            "expires": now + 86400,
        }
        _exclusive(folder / "authority.json", grant)
        _supervise(runtime, folder, grant)
        require(
            _record(folder / "completed.json")
            == {"result": "reconciled", "windows": 2, "intents": 4}
        )
        for file in folder.iterdir():
            data = file.read_bytes()
            require(
                all(
                    x.encode() not in data
                    for x in (FIXTURE_ID, FIXTURE_KEY, "Glass Harbor", "SQLite format 3")
                )
            )
    require(not folder.exists())
    print(
        "Synthetic S-2 passed. Two workers, four simulated intents, "
        "encrypted restart, edits and isolation verified. Scratch removed."
    )


def main(argv, runtime):
    signal.signal(signal.SIGTSTP, signal.SIG_IGN)
    if len(argv) == 3 and argv[0] == "_worker":
        with socket.socket(fileno=int(argv[1])) as channel:
            _worker(runtime, channel, int(argv[2]))
        return 0
    protect()
    if argv == ["_example"]:
        _synthetic(runtime)
        return 0
    if argv == ["rehearse"]:
        from tools.s2_terminal import exercise

        sys.addaudithook(_deny_network)
        exercise(runtime)
        print(
            "Offline S-2 passed. Hidden terminal, two workers, four simulated intents, "
            "encrypted restart, edits, isolation and disposal verified."
        )
        return 0
    if argv == ["start"]:
        folder = runtime.root / ".s2-authority-v2"
        grant, _ = _grant(runtime, folder, False)
        _operator_tty()
        return _supervise(runtime, folder, grant)
    print("Choose verify, rehearse or separately authorized start.", file=sys.stderr)
    return 2


def _supervise(runtime, folder, grant):
    from tools.s2_expiry import watchdog

    before = termios.tcgetattr(0)
    try:
        with watchdog(grant["expires"]):
            _run(runtime, folder, grant)
    finally:
        termios.tcsetattr(0, termios.TCSAFLUSH, before)
    print("Comparison passed. Temporary workers closed. No ordinary Steam access enabled.")
    return 0
