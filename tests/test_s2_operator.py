"""Invented inputs only, including the pseudo-terminal integration."""

import os
import secrets
import select
import signal
import subprocess
import sys
import termios
import time
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag

if __name__ == "__main__":
    base = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(base), str(base / "src")]

from tools import s2_entry as entry
from tools import s2_memory as mem
from tools import s2_operator as op
from tools.qualification_runtime import Refused


class ExampleRuntime:
    identity = {"mode": "rehearsal"}

    def __init__(self, root, accelerated=False):
        self.root = root
        self.accelerated = accelerated

    def unchanged(self):
        pass

    def command(self, args):
        fast = ["accelerated"] if self.accelerated else []
        return [sys.executable, "-B", str(Path(__file__).resolve()), str(self.root), *fast, *args]


if __name__ == "__main__":
    if sys.argv[2] == "expiry":
        import fcntl

        from tools.s2_expiry import watchdog

        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        with watchdog(time.time() + 2):
            print("guard ready", flush=True)
            time.sleep(15)
        raise SystemExit(1)
    accelerated = sys.argv[2] == "accelerated"
    if accelerated:
        del sys.argv[2]
        # Only in these isolated fixture processes. Use the real terminal clock.
        entry.ENTRY_SECONDS = 2
        entry.REOPEN_SECONDS = 2
    rt = ExampleRuntime(Path(sys.argv[1]), accelerated)
    assert sys.argv[2] in {"rehearse", "_example", "_worker"}
    raise SystemExit(op.main(sys.argv[2:], rt))


def test_terminal_rehearsal_and_fresh_worker(tmp_path):
    folder = tmp_path / ".s2-runtime"
    folder.mkdir(mode=0o700)
    result = subprocess.run(
        ExampleRuntime(tmp_path).command(["rehearse"]), env={}, capture_output=True, timeout=90
    )
    assert result.returncode == 0, result.stderr
    assert b"Offline S-2 passed" in result.stdout
    assert not result.stderr
    assert not list(folder.iterdir())
    for text in [op.FIXTURE_ID, str(op.FIXTURE_GAME), op.FIXTURE_KEY, "Glass Harbor"]:
        assert text.encode() not in result.stdout


def example(folder, runtime):
    now = time.time()
    return {
        "purpose": op.PURPOSE,
        "identity": runtime.identity,
        "issued": now - 5,
        "expires": now + 7200,
        "country": "Synthetic",
        "requests": 4,
        "authorization_id": secrets.token_hex(16),
        "ledger": op.location(folder),
        "synthetic": True,
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("requests", 5),
        ("synthetic", False),
        ("expires", 1),
        ("expires", 1e12),
        ("issued", 1e12),
        ("country", "\n"),
        ("identity", {}),
        ("purpose", "other"),
        ("authorization_id", ""),
        ("extra", "unknown"),
    ],
)
def test_grant_refusals(tmp_path, field, value):
    rt = ExampleRuntime(tmp_path)
    data = example(tmp_path, rt)
    op._exclusive(tmp_path / "authority.json", {**data, field: value})
    with pytest.raises(Refused):
        op._grant(rt, tmp_path, True)


def test_replay_or_relocation_refused(tmp_path):
    rt = ExampleRuntime(tmp_path)
    folder = tmp_path / ".s2-authority-v2"
    folder.mkdir(mode=0o700)
    data = example(folder, rt)
    op._exclusive(folder / "authority.json", data)
    assert op._grant(rt, folder, True)[0] == data
    with pytest.raises(Refused):
        op._grant(rt, folder, False)
    op._exclusive(folder / "consumed.json", {"run": data["authorization_id"]})
    with pytest.raises(Refused):
        op._run(rt, folder, data)
    folder.rename(tmp_path / "first")
    folder.mkdir(mode=0o700)
    op._exclusive(folder / "authority.json", data)
    with pytest.raises(Refused):
        op._grant(rt, folder, True)


@pytest.mark.parametrize("change", ["body", "key", "scope", "length", "none"])
def test_restart_requires_authenticated_memory_only(change):
    first = mem.MemoryStore()
    second = mem.MemoryStore()
    key = secrets.token_bytes(32)
    context = b"synthetic-grant"
    try:
        first.initialize()
        first.handoff = mem.HEADER.pack(b"SC02", 1, 89, 15, b"x" * 32)
        encrypted = first.seal(key, context)
        assert b"SQLite format 3" not in encrypted
        if change == "body":
            encrypted = encrypted[:-1] + bytes([encrypted[-1] ^ 1])
        elif change == "key":
            key = secrets.token_bytes(32)
        elif change == "scope":
            context += b"other"
        elif change == "length":
            encrypted = encrypted[:50]
        if change == "none":
            second.reopen(key, context, encrypted)
            assert second.handoff == first.handoff
            with pytest.raises(Refused):
                second.reopen(key, context, encrypted)
        else:
            with pytest.raises((InvalidTag, Refused)):
                second.reopen(key, context, encrypted)
            assert second.handoff is None
    finally:
        first.close()
        second.close()


@pytest.mark.parametrize("issue", ["disk", "writeback", "resume", "memory", "valid"])
def test_spill_preflight(monkeypatch, issue):
    def fake(path):
        return {
            "swaps": "Filename Type\n/dev/"
            + ("sda" if issue == "disk" else "zram0")
            + " partition",
            "backing_dev": "none" if issue != "writeback" else "device",
            "resume": "0:0" if issue != "resume" else "8:1",
            "meminfo": "MemAvailable: 10 kB" if issue == "memory" else "MemAvailable: 3000000 kB",
        }[path.name]

    monkeypatch.setattr(Path, "read_text", fake)
    if issue == "valid":
        mem.check_spill()
    else:
        with pytest.raises(Refused):
            mem.check_spill()


@pytest.mark.parametrize("boot,awake,wall", [(110, 100, 110), (110, 110, 100), (110, 110, 110)])
def test_suspend_drift_and_expiry(monkeypatch, boot, awake, wall):
    monkeypatch.setattr(mem, "boot", lambda: boot)
    monkeypatch.setattr(time, "monotonic", lambda: awake)
    monkeypatch.setattr(time, "time", lambda: wall)
    with pytest.raises(Refused):
        mem.SessionClock((100, 100, 100), 110)()


def test_no_terminal_no_key(monkeypatch):
    monkeypatch.setattr(os, "isatty", lambda fd: False)
    with pytest.raises(Refused):
        op._Terminal(1, "Synthetic")


def test_early_next_cannot_release(monkeypatch):
    monkeypatch.setattr(op, "check_spill", lambda: None)
    monkeypatch.setattr(op, "_operator_tty", lambda: None)
    monkeypatch.setattr(op.select, "select", lambda *a: ([0], [], []))
    stream = iter((b"NEXT\n", b"STOP\n"))
    monkeypatch.setattr(os, "read", lambda *a: next(stream))
    with pytest.raises(Refused):
        op._wait(lambda: 1, 100, 10000, False, lambda: None)


def test_approval_cannot_use_rehearsal_build(tmp_path):
    rt = ExampleRuntime(tmp_path)
    folder = tmp_path / ".s2-authority-v2"
    folder.mkdir(mode=0o700)
    data = example(folder, rt)
    data.update(synthetic=False, country="Example")
    op._exclusive(folder / "authority.json", data)
    with pytest.raises(Refused):
        op._grant(rt, folder, False)


def test_expiry_terminates_idle_synthetic_session(tmp_path):
    master, slave = os.openpty()
    try:
        result = subprocess.run(
            ExampleRuntime(tmp_path).command(["expiry"]),
            env={},
            start_new_session=True,
            stdin=slave,
            capture_output=True,
            timeout=10,
        )
    finally:
        os.close(slave)
        os.close(master)
    assert result.returncode == -signal.SIGKILL and result.stdout == b"guard ready\n"


def test_cancel_before_first_window_is_final(tmp_path, monkeypatch):
    rt = ExampleRuntime(tmp_path)
    data = example(tmp_path, rt)
    op._exclusive(tmp_path / "authority.json", data)
    monkeypatch.setattr(op, "_operator_tty", lambda: None)

    def cancel(*args):
        raise Refused()

    monkeypatch.setattr(op, "_confirm", cancel)
    with pytest.raises(Refused):
        op._run(rt, tmp_path, data)
    assert op._record(tmp_path / "consumed.json") == {"run": data["authorization_id"]}
    monkeypatch.setattr(op, "_confirm", lambda *_: pytest.fail("repeat prompt"))
    with pytest.raises(Refused):
        op._run(rt, tmp_path, data)
    assert len(list(tmp_path.iterdir())) == 2


def test_entry_time_fits_watchdogs_and_two_observations():
    assert (entry.ENTRY_SECONDS, entry.REOPEN_SECONDS) == (600, 180)
    assert entry.MAX_ENTRY == 1380
    assert entry.MAX_ENTRY + 30 + 120 < op.APPROVAL_SECONDS
    assert op.APPROVAL_SECONDS < op.WORKER_SECONDS < op.WINDOW_SECONDS < 2000
    assert op.START_SECONDS > 120 + 2 * op.WINDOW_SECONDS + 3600


@pytest.mark.parametrize("case", ["restart", "second-expiry", "reopen-expiry", "decline"])
def test_pre_dispatch_recovery_in_same_terminal(tmp_path, case):
    scratch = tmp_path / ".s2-runtime"
    scratch.mkdir(mode=0o700)
    master, slave = os.openpty()
    saved = termios.tcgetattr(slave)
    pending = bytearray()
    transcript = bytearray()
    marker = b"PRIVATEpartialInput"
    end = time.monotonic() + 65

    def expect(label, answer=None):
        while label not in pending:
            assert time.monotonic() < end and len(pending) < 16384
            if select.select([master], [], [], 0.25)[0]:
                data = os.read(master, 4096)
                pending.extend(data)
                transcript.extend(data)
            else:
                assert process.poll() is None
        del pending[: pending.index(label) + len(label)]
        if answer is not None:
            assert not termios.tcgetattr(slave)[3] & termios.ECHO
            os.write(master, f"{answer}\n".encode())

    def partial():
        assert not termios.tcgetattr(slave)[3] & termios.ECHO
        os.write(master, marker)
        expect(b"00:01 remaining")
        expect(b"No request sent in this window.")
        expect(
            b"Type REOPEN for 10 more minutes or Ctrl+C to stop: ",
            {"reopen-expiry": None, "decline": "STOP"}.get(case, "REOPEN"),
        )

    def identify():
        expect(b"Your SteamID64 (hidden): ", op.FIXTURE_ID)
        expect(b"Repeat SteamID64 (hidden): ", op.FIXTURE_ID)
        expect(b"comparison AppID (hidden): ", op.FIXTURE_GAME)

    try:
        with subprocess.Popen(
            ExampleRuntime(tmp_path, True).command(["_example"]),
            env={},
            start_new_session=True,
            stdin=slave,
            stdout=slave,
            stderr=slave,
        ) as process:
            try:
                expect(b"Type START within 2 minutes to proceed: ", "START")
                if case == "restart":
                    # Timeout after RELEASE, with a partial key and a durable reservation.
                    identify()
                    expect(b"Type RELEASE to continue: ", "RELEASE")
                    expect(b"Steam key (hidden): ")
                    partial()
                    expect(b"Type RELEASE to continue: ", "RELEASE")
                    expect(b"Steam key (hidden): ", op.FIXTURE_KEY)
                    expect(b"Type CONFIRM within 2 minutes: ", "CONFIRM")
                    expect(b"Type NEXT after that time or Ctrl+C to end and discard.")
                    os.write(master, b"NEXT\n")
                expect(b"Your SteamID64 (hidden): ")
                partial()
                if case == "restart":
                    # Window 2 reopens before identity. The encrypted baseline survives.
                    identify()
                    expect(b"Type RELEASE to continue: ", "RELEASE")
                    expect(b"Steam key (hidden): ", op.FIXTURE_KEY)
                    expect(b"Previous lifetime 87 min   Previous two weeks 35 min")
                    expect(b"Type CONFIRM within 2 minutes: ", "CONFIRM")
                    expect(b"four simulated intents")
                    expect(b"Scratch removed.")
                    assert process.wait(timeout=8) == 0
                    assert transcript.count(b"Type RELEASE to continue: ") == 3
                else:
                    if case == "second-expiry":
                        expect(b"Entry timed out again.")
                    assert process.wait(timeout=8) != 0
                    assert b"Type RELEASE" not in transcript
                assert not list(scratch.iterdir())
                assert marker not in transcript and op.FIXTURE_KEY.encode() not in transcript
                assert termios.tcgetattr(slave) == saved
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        os.close(slave)
        os.close(master)


def test_slow_start_has_its_full_two_minutes(tmp_path, monkeypatch):
    rt = ExampleRuntime(tmp_path)
    data = example(tmp_path, rt)
    op._exclusive(tmp_path / "authority.json", data)
    now = [data["expires"] - op.START_SECONDS - 1]
    monkeypatch.setattr(op, "SessionClock", lambda *_: lambda: now[0])
    monkeypatch.setattr(op, "_operator_tty", lambda: None)
    monkeypatch.setattr(op, "_confirm", lambda *_: now.__setitem__(0, now[0] + 119))

    class ReachedFirstWorker(Exception):
        pass

    def launch(*args):
        assert args[5] == 1
        raise ReachedFirstWorker

    monkeypatch.setattr(op, "_launch", launch)
    with pytest.raises(ReachedFirstWorker):
        op._run(rt, tmp_path, data)
