"""Invented inputs only, including the pseudo-terminal integration."""

import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag

if __name__ == "__main__":
    base = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(base), str(base / "src")]

from tools import s2_memory as mem
from tools import s2_operator as op
from tools.qualification_runtime import Refused


class ExampleRuntime:
    identity = {"mode": "rehearsal"}

    def __init__(self, root):
        self.root = root

    def unchanged(self):
        pass

    def command(self, args):
        return [sys.executable, "-B", str(Path(__file__).resolve()), str(self.root), *args]


if __name__ == "__main__":
    if sys.argv[2] == "expiry":
        import fcntl
        import termios

        from tools.s2_expiry import watchdog

        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        with watchdog(time.time() + 2):
            print("guard ready", flush=True)
            time.sleep(15)
        raise SystemExit(1)
    rt = ExampleRuntime(Path(sys.argv[1]))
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
    folder = tmp_path / ".s2-authority"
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
        op._wait(lambda: 1, 100, 1000, False, lambda: None)


def test_approval_cannot_use_rehearsal_build(tmp_path):
    rt = ExampleRuntime(tmp_path)
    folder = tmp_path / ".s2-authority"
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
