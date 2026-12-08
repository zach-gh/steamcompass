"""Closed FS-1 integration draft; runnable modes are NONROOT scratch adapters only.

No systemd, runtime, network, mask or firewall operation is invoked by this file.
The same latch/lease/serialization protocol is exposed for independent inspection.
"""

import argparse
import contextlib
import ctypes
import errno
import fcntl
import hashlib
import importlib.util
import json
import math
import mmap
import os
import select
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

UNITS = ("docker.socket", "docker.service", "containerd.service")
SOURCES = ("guardian_integration.py", "stop_controller.py")
HOST_ENTRY_ENABLED = False


def boottime():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def closed_host_entry(*_args):
    raise RuntimeError("FS-1 real host entry CLOSED; no execution authority")


class Store:
    """Private single-owner scratch slot, fixed leaf names and no symlink reads."""

    def __init__(self, root):
        self.root = Path(root)
        s = self.root.lstat()
        if (
            os.geteuid() == 0
            or not self.root.is_absolute()
            or self.root.resolve() != self.root
            or not stat.S_ISDIR(s.st_mode)
            or s.st_uid != os.getuid()
            or stat.S_IMODE(s.st_mode) != 0o700
        ):
            raise RuntimeError("nonroot protected scratch slot required")
        self.identity = (s.st_dev, s.st_ino, s.st_uid)
        self.inhibit = None

    def attach_inhibit(self, fd):
        value = os.fstat(fd)
        if value.st_uid != os.getuid() or value.st_nlink != 0 or value.st_size != 4096:
            raise RuntimeError("exact anonymous inhibit descriptor required")
        self.inhibit = mmap.mmap(fd, 4096)

    def poisoned(self):
        return self.inhibit is None or self.inhibit[0] != 0

    def poison(self):
        if self.inhibit is None:
            raise RuntimeError("missing shared inhibit")
        self.inhibit[0] = 1  # never cleared, even when filesystem evidence writes fail

    def path(self, name):
        if not name or "/" in name or name in {".", ".."}:
            raise ValueError("fixed leaf required")
        s = self.root.lstat()
        if (s.st_dev, s.st_ino, s.st_uid) != self.identity or self.root.is_symlink():
            raise RuntimeError("slot changed")
        return self.root / name

    def read(self, name, maximum=65536):
        fd = os.open(self.path(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            s = os.fstat(fd)
            if (
                not stat.S_ISREG(s.st_mode)
                or s.st_uid != os.getuid()
                or s.st_nlink != 1
                or stat.S_IMODE(s.st_mode) != 0o600
                or s.st_size > maximum
            ):
                raise RuntimeError("untrusted bounded scratch file")
            body = os.read(fd, maximum + 1)
            if len(body) > maximum or file_stamp(os.fstat(fd)) != file_stamp(s):
                raise RuntimeError("changed scratch file")
            return json.loads(body)
        finally:
            os.close(fd)

    def write(self, name, value, *, once=False):
        body = (json.dumps(value, sort_keys=True) + "\n").encode()
        if len(body) > 65536:
            raise ValueError("record bound")
        target = f"tmp-{os.getpid()}-{name}"
        fd = os.open(self.path(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            view = memoryview(body)
            while view:
                n = os.write(fd, view)
                if n <= 0:
                    raise OSError("short scratch write")
                view = view[n:]
            os.fsync(fd)
        finally:
            os.close(fd)
        if once:
            # Linux atomic create-only publication: readers never see partial JSON.
            # Missing renameat2 is a hard failure, never an overwrite fallback.
            libc = ctypes.CDLL(None, use_errno=True)
            rename = libc.renameat2
            rename.argtypes = [
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_uint,
            ]
            rename.restype = ctypes.c_int
            if rename(-100, os.fsencode(self.path(target)), -100, os.fsencode(self.path(name)), 1):
                error = ctypes.get_errno()
                if error == errno.EEXIST:
                    raise FileExistsError(name)
                raise OSError(error, "create-only publication failed")
        else:
            if os.path.lexists(self.path(name)):
                self.read(name)
            os.replace(self.path(target), self.path(name))
        dfd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)

    def exists(self, name):
        return os.path.lexists(self.path(name))

    @contextlib.contextmanager
    def lock(self, name, seconds):
        fd = os.open(self.path(name), os.O_RDWR | os.O_NOFOLLOW)
        end = boottime() + seconds
        try:
            s = os.fstat(fd)
            if s.st_uid != os.getuid() or not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
                raise RuntimeError("untrusted lock")
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if boottime() >= end:
                        raise TimeoutError("bounded lock competition") from None
                    time.sleep(0.005)
            yield
        finally:
            os.close(fd)  # also releases the lock after process death


def file_stamp(value):
    return (
        value.st_dev,
        value.st_ino,
        value.st_uid,
        value.st_gid,
        value.st_mode,
        value.st_nlink,
        value.st_size,
        value.st_mtime_ns,
        value.st_ctime_ns,
    )


def validate_binding(store, expected):
    binding = store.read("binding.json")
    if digest(store.path("binding.json")) != expected:
        raise RuntimeError("binding changed")
    keys = {"schema", "scope", "root", "uid", "python", "code", "limits", "adapter"}
    if set(binding) != keys or binding["schema"] != 1:
        raise ValueError("exact binding schema")
    if binding["scope"] != "AUTHORED_SCRATCH_ONLY" or binding["adapter"] != "FILE_FAKE":
        closed_host_entry()
    if binding["root"] != str(store.root) or binding["uid"] != os.getuid():
        raise RuntimeError("wrong scratch identity")
    if set(binding["code"]) != set(SOURCES):
        raise ValueError("exact code set")
    for name, want in binding["code"].items():
        s = store.path(name).lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_nlink != 1:
            raise RuntimeError("code trust")
        if stat.S_IMODE(s.st_mode) != 0o600 or digest(store.path(name)) != want:
            raise RuntimeError("code changed")
    python = binding["python"]
    if python != {"path": str(Path(sys.executable).resolve()), "sha256": digest(sys.executable)}:
        raise RuntimeError("interpreter changed")
    limits = binding["limits"]
    if set(limits) != {"operation", "lease", "lock", "shutdown", "ready", "poll"}:
        raise ValueError("exact limits")
    ceilings = {"operation": 300, "lease": 5, "lock": 1, "shutdown": 120, "ready": 5, "poll": 0.25}
    for key, value in limits.items():
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or not 0 < value <= ceilings[key]
        ):
            raise ValueError("bounded finite limits")
    if hasattr(store, "expected_binding") and store.expected_binding != expected:
        raise RuntimeError("immutable binding digest changed")
    store.expected_binding = expected
    return binding


def core(store):
    spec = importlib.util.spec_from_file_location(
        "fs1_controller", store.path("stop_controller.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def remaining(store):
    armed = store.read("armed.json")
    if (
        set(armed) != {"at", "deadline"}
        or any(type(v) not in (int, float) or not math.isfinite(v) for v in armed.values())
        or armed["deadline"] <= armed["at"]
        or armed["at"] > boottime()
    ):
        raise ValueError("immutable arm schema")
    if armed["deadline"] != armed["at"] + store.read("binding.json")["limits"]["operation"]:
        raise ValueError("operation deadline changed")
    if hasattr(store, "armed_value") and store.armed_value != armed:
        raise ValueError("immutable arm changed")
    store.armed_value = armed
    return armed["deadline"] - boottime()


def append_event(store, event):
    # All fake mutation and journal calls occur under their documented lock.
    events = store.read("events.json")
    if len(events) >= 512:
        raise RuntimeError("event bound")
    store.write("events.json", [*events, event])


class FileFake:
    """Exact containment interface with scratch records, never native commands."""

    def __init__(self, store, binding):
        self.s = store
        self.b = binding

    def fault(self, label):
        if label in self.s.read("faults.json"):
            raise OSError("authored injected " + label)

    def latch(self, reason):
        # serialized_contain already latched under the SAME start gate lock.
        self.fault("latch")
        return self.s.exists("STOPPING.json")

    def begin_containment(self, _seconds):
        if not self.s.exists("containment.json"):
            self.s.write(
                "containment.json",
                {"deadline": boottime() + self.b["limits"]["shutdown"]},
                once=True,
            )
        return True

    def journal(self, event):
        self.fault("journal")
        with self.s.lock("gate.lock", self.b["limits"]["lock"]):
            append_event(self.s, event)
        return True

    def submit(self, unit):
        state = self.s.read("units.json")
        state[unit] = "active"
        self.s.write("units.json", state)

    def stop(self, units):
        self.fault("stop:" + units[0])
        with self.s.lock("gate.lock", self.b["limits"]["lock"]):
            state = self.s.read("units.json")
            for unit in units:
                state[unit] = "inactive"
            self.s.write("units.json", state)
            try:
                self.fault("journal")
                append_event(self.s, {"event": "stop", "units": list(units)})
            except OSError:
                # Evidence loss is reported, but cannot undo or skip the stop.
                raise
        return True

    def mask(self, unit):
        self.fault("mask:" + unit)
        with self.s.lock("gate.lock", self.b["limits"]["lock"]):
            state = self.s.read("masks.json")
            state[unit] = True
            self.s.write("masks.json", state)
        return True

    def reload(self):
        self.fault("reload")
        return True

    def wait_inactive(self, units, _seconds):
        # One authored immediate observation; real waits are not emulated as proof.
        self.fault("inspection:" + units[0])
        state = self.s.read("units.json")
        return all(state[u] == "inactive" for u in units)

    def proof(self):
        return all(v == "inactive" for v in self.s.read("units.json").values()) and all(
            self.s.read("masks.json").values()
        )

    def record(self, value):
        self.journal({"event": "result", "status": value["status"]})
        return True


def serialized_contain(store, binding, reason, *, adapter_factory=FileFake):
    errors = []
    # Close starts BEFORE any competing-containment wait or inspection.
    try:
        with store.lock("gate.lock", binding["limits"]["lock"]):
            store.poison()
            if not store.exists("STOPPING.json"):
                if "latch" in store.read("faults.json"):
                    raise OSError("authored latch failure")
                store.write("STOPPING.json", {"reason": reason}, once=True)
            try:
                if "journal" in store.read("faults.json"):
                    raise OSError("authored journal failure")
                append_event(store, {"event": "latched", "reason": reason})
            except Exception as error:
                errors.append("latch_journal:" + type(error).__name__)
    except Exception as error:
        errors.append("latch:" + type(error).__name__)
        # Missing latch is fail-closed for submissions: readiness is invalidated.
        # Lease is never refreshed by this path. Stops/masks are still attempted.
    try:
        with store.lock("contain.lock", binding["limits"]["lock"]):
            if store.exists("terminal.json"):
                previous = store.read("terminal.json")
                if (
                    previous["status"] == "STOPPED_MASKED"
                    and adapter_factory(store, binding).proof()
                ):
                    if errors:
                        return {
                            "status": "FAILED_CONTAINMENT_REVIEW",
                            "errors": errors,
                            "trigger": reason,
                            "operation_outcome": "ABORTED_REVIEW_ONLY",
                        }
                    return previous
                # A failed pass is retained; no automatic retries of its actions.
                return {"status": "PRIOR_FAILURE_REVIEW", "errors": previous["errors"]}
            result = core(store).contain(adapter_factory(store, binding), reason)
            result["errors"].extend(errors)
            result["trigger"] = reason
            result["operation_outcome"] = "ABORTED_REVIEW_ONLY"
            if result["errors"]:
                result["status"] = "FAILED_CONTAINMENT_REVIEW"
            store.write("terminal.json", result, once=True)
            return result
    except TimeoutError:
        return {"status": "COMPETING_CONTAINMENT_UNPROVEN", "errors": ["bounded_competition"]}


def submit_start(
    store,
    binding,
    unit,
    *,
    live=None,
    delay=0,
    adapter_factory=FileFake,
    validator=validate_binding,
):
    if unit not in UNITS:
        raise ValueError("exact unit")
    with store.lock("gate.lock", binding["limits"]["lock"]):
        if store.poisoned():
            raise RuntimeError("shared stop inhibit")
        if not store.exists("ready.json") or not store.exists("fallback-ready.json"):
            raise RuntimeError("guardian pair not ready")
        expected = store.expected_binding
        validator(store, expected)
        actors = store.read("actors.json")
        arm_digest = digest(store.path("armed.json"))
        if store.read("ready.json") != {
            "binding": expected,
            "pid": actors["guardian"],
            "arm": arm_digest,
        }:
            raise RuntimeError("guardian readiness identity")
        if store.read("fallback-ready.json") != {
            "binding": expected,
            "pid": actors["fallback"],
            "arm": arm_digest,
        }:
            raise RuntimeError("fallback readiness identity")
        if live is not None and not live():
            raise RuntimeError("guardian pair exited")
        if store.exists("STOPPING.json") or store.exists("terminal.json"):
            raise RuntimeError("stop latched")
        if remaining(store) <= 0:
            raise RuntimeError("absolute deadline")
        lease = store.read("lease.json")
        if (
            set(lease) != {"received"}
            or not 0 <= boottime() - lease["received"] < binding["limits"]["lease"]
        ):
            raise RuntimeError("owner lease lost")
        if not store.read("protection.json")["ok"] or store.read("faults.json"):
            raise RuntimeError("protection or evidence failure")
        # Fake submission models the bounded command acknowledgement under lock,
        # NOT a runtime wait. The host adapter remains CLOSED elsewhere.
        if delay:
            if not 0 <= delay <= 0.1:
                raise ValueError("authored submission delay bound")
            time.sleep(delay)
        append_event(store, {"event": "start-intent", "unit": unit})
        adapter_factory(store, binding).submit(unit)
        append_event(store, {"event": "start", "unit": unit})
    # No lock is held for status waits / operation lifetime.


def wait_file(store, name, seconds):
    end = boottime() + seconds
    while not store.exists(name):
        if boottime() >= end:
            raise TimeoutError("readiness bound")
        time.sleep(0.005)
    return store.read(name)


def worker(
    root,
    expected,
    role,
    channel_fd,
    inhibit_fd,
    *,
    store_factory=Store,
    validator=validate_binding,
    adapter_factory=FileFake,
):
    store = store_factory(root)
    store.attach_inhibit(inhibit_fd)
    binding = validator(store, expected)
    limits = binding["limits"]
    if role == "fallback":
        actors = wait_file(store, "actors.json", limits["ready"])
        if actors["fallback"] != os.getpid():
            raise RuntimeError("wrong fallback actor")
        wait_file(store, "armed.json", limits["ready"])
        store.write(
            "fallback-ready.json",
            {"binding": expected, "pid": os.getpid(), "arm": digest(store.path("armed.json"))},
            once=True,
        )
        # Passed PID descriptor refers to exact guardian process, not reusable PID.
        horizon = max(0, remaining(store)) + limits["shutdown"] + limits["ready"]
        if not select.select([channel_fd], [], [], horizon)[0]:
            reason = "guardian_horizon"
        else:
            reason = "guardian_exit"
        return serialized_contain(store, binding, reason, adapter_factory=adapter_factory)
    armed_at = boottime()
    store.write(
        "armed.json", {"at": armed_at, "deadline": armed_at + limits["operation"]}, once=True
    )
    actors = wait_file(store, "actors.json", limits["ready"])
    peer = wait_file(store, "fallback-ready.json", limits["ready"])
    if actors["guardian"] != os.getpid() or actors["fallback"] != peer["pid"]:
        raise RuntimeError("wrong guardian pair")
    peer_fd = os.pidfd_open(peer["pid"])
    os.set_blocking(channel_fd, False)
    buffer = b""
    first = False
    try:
        while True:
            now = boottime()
            if store.poisoned():
                reason = "shared_stop_inhibit"
                break
            if store.exists("CANCEL.json"):
                reason = "cancellation"
                break
            if remaining(store) <= 0:
                reason = "absolute_deadline"
                break
            if not store.read("protection.json")["ok"]:
                reason = "protection_failed"
                break
            if select.select([peer_fd], [], [], 0)[0]:
                reason = "fallback_exit"
                break
            ready, _, _ = select.select([channel_fd], [], [], limits["poll"])
            if ready:
                data = os.read(channel_fd, 256)
                if not data:
                    reason = "owner_disconnect"
                    break
                buffer += data
                if len(buffer) > 256:
                    reason = "owner_protocol"
                    break
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if line != b"LEASE":
                        reason = "owner_protocol"
                        return serialized_contain(
                            store, binding, reason, adapter_factory=adapter_factory
                        )
                    # Timestamp is recorded HERE, never supplied by owner/dispatcher.
                    store.write("lease.json", {"received": boottime()})
                    first = True
            if first and not store.exists("ready.json"):
                if remaining(store) <= 0 or select.select([peer_fd], [], [], 0)[0]:
                    raise RuntimeError("pair died before readiness")
                store.write(
                    "ready.json",
                    {
                        "binding": expected,
                        "pid": os.getpid(),
                        "arm": digest(store.path("armed.json")),
                    },
                    once=True,
                )
            if first:
                if now - store.read("lease.json")["received"] >= limits["lease"]:
                    reason = "lease_lost"
                    break
            elif now - store.read("armed.json")["at"] >= limits["lease"]:
                reason = "initial_lease_missing"
                break
        return serialized_contain(store, binding, reason, adapter_factory=adapter_factory)
    finally:
        os.close(peer_fd)


class Session:
    def __init__(self, store, binding, guardian, fallback, owner_fd):
        self.store, self.binding = store, binding
        self.guardian, self.fallback, self.owner_fd = guardian, fallback, owner_fd

    def heartbeat(self):
        os.write(self.owner_fd, b"LEASE\n")

    def disconnect(self):
        if self.owner_fd is not None:
            os.close(self.owner_fd)
            self.owner_fd = None

    def start(self, unit, *, delay=0):
        submit_start(
            self.store,
            self.binding,
            unit,
            live=lambda: self.guardian.poll() is None and self.fallback.poll() is None,
            delay=delay,
        )

    def wait(self, seconds=5):
        self.guardian.wait(timeout=seconds)
        self.fallback.wait(timeout=seconds)
        return self.store.read("terminal.json")


def bootstrap(root, *, operation=3, lease=0.5, faults=()):
    store = Store(root)
    if list(store.root.iterdir()):
        raise RuntimeError("new empty scratch slot required")
    os.umask(0o077)
    inhibit_fd = os.memfd_create("fs1-authored-stop-inhibit", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    os.fchmod(inhibit_fd, 0o600)
    os.ftruncate(inhibit_fd, 4096)
    fcntl.fcntl(
        inhibit_fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
    )
    store.attach_inhibit(inhibit_fd)
    for name in SOURCES:
        shutil.copyfile(Path(__file__).with_name(name), store.path(name))
        store.path(name).chmod(0o600)
    limits = {
        "operation": operation,
        "lease": lease,
        "lock": 0.5,
        "shutdown": 1.0,
        "ready": 3.0,
        "poll": 0.01,
    }
    binding = {
        "schema": 1,
        "scope": "AUTHORED_SCRATCH_ONLY",
        "root": str(store.root),
        "uid": os.getuid(),
        "python": {"path": str(Path(sys.executable).resolve()), "sha256": digest(sys.executable)},
        "code": {name: digest(store.path(name)) for name in SOURCES},
        "limits": limits,
        "adapter": "FILE_FAKE",
    }
    store.write("binding.json", binding, once=True)
    expected = digest(store.path("binding.json"))
    validate_binding(store, expected)
    for name in ["gate.lock", "contain.lock"]:
        store.write(name, {}, once=True)
    for name, value in [
        ("units.json", {u: "inactive" for u in UNITS}),
        ("masks.json", {u: False for u in UNITS}),
        ("events.json", []),
        ("protection.json", {"ok": True}),
        ("faults.json", list(faults)),
    ]:
        store.write(name, value, once=True)
    owner_read, owner_write = os.pipe()
    command = [
        binding["python"]["path"],
        "-I",
        "-S",
        str(store.path("guardian_integration.py")),
        "--scratch-worker",
        "--root",
        str(store.root),
        "--binding",
        expected,
        "--inhibit-fd",
        str(inhibit_fd),
    ]
    guardian_log = open(store.path("guardian.stderr"), "xb")
    guardian = subprocess.Popen(
        [*command, "--role", "guardian", "--fd", str(owner_read)],
        pass_fds=(owner_read, inhibit_fd),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=guardian_log,
    )
    guardian_log.close()
    os.close(owner_read)
    pid_fd = os.pidfd_open(guardian.pid)
    fallback_log = open(store.path("fallback.stderr"), "xb")
    fallback = subprocess.Popen(
        [*command, "--role", "fallback", "--fd", str(pid_fd)],
        pass_fds=(pid_fd, inhibit_fd),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=fallback_log,
    )
    fallback_log.close()
    os.close(pid_fd)
    os.close(inhibit_fd)
    store.write("actors.json", {"guardian": guardian.pid, "fallback": fallback.pid}, once=True)
    session = Session(store, binding, guardian, fallback, owner_write)
    try:
        session.heartbeat()
        wait_file(store, "ready.json", limits["ready"])
        wait_file(store, "fallback-ready.json", limits["ready"])
        return session
    except Exception:
        # No simulated mutation has been authorized; EOF still triggers containment.
        # Preserve private stderr and the original failure, never retry bootstrap.
        session.disconnect()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scratch-worker", action="store_true")
    parser.add_argument("--host-role", choices=["bootstrap", "guardian", "fallback"])
    parser.add_argument("--root")
    parser.add_argument("--binding")
    parser.add_argument("--role", choices=["guardian", "fallback"])
    parser.add_argument("--fd", type=int)
    parser.add_argument("--inhibit-fd", type=int)
    args = parser.parse_args()
    if args.host_role:
        closed_host_entry()
    if not args.scratch_worker or os.geteuid() == 0:
        raise SystemExit("FS-1 real host entry CLOSED; nonroot authored scratch only")
    outcome = worker(args.root, args.binding, args.role, args.fd, args.inhibit_fd)
    raise SystemExit(0 if outcome["status"] == "STOPPED_MASKED" else 2)
