"""FS-1 publication draft. Host entry is CLOSED; authored adapters only in checks.

No start, unmask, network, firewall, deletion or recovery operation is implemented.
The proposed host stop adapter is reviewable but deliberately not executable.
"""

import json
import math
import os
import re
import stat
import subprocess
import time
from pathlib import Path

UNITS = ("docker.socket", "docker.service", "containerd.service")
MASK_ROOT = Path("/etc/systemd/system")
HOST_EXECUTION_ENABLED = False


class StatusError(ValueError):
    """Incomplete or unexpected systemctl serialization is not inactivity proof."""


def status_fields(unit):
    if unit not in UNITS:
        raise StatusError("unexpected unit")
    fields = {"Id", "LoadState", "ActiveState", "SubState", "ControlPID", "Job"}
    if unit.endswith(".service"):
        fields.add("MainPID")
    return fields


def parse_unit_status(text, unit):
    required = status_fields(unit)
    if not isinstance(text, str) or len(text) > 16384 or not text:
        raise StatusError("bounded status text required")
    values = {}
    for line in text.splitlines():
        if "=" not in line:
            raise StatusError("malformed status line")
        key, value = line.split("=", 1)
        if key not in required or key in values:
            raise StatusError("unexpected or duplicate status field")
        values[key] = value
    if set(values) != required or values["Id"] != unit:
        raise StatusError("missing field or wrong unit")
    if values["LoadState"] not in {"loaded", "masked"}:
        raise StatusError("unexpected load state")
    for key in ["ActiveState", "SubState"]:
        if not re.fullmatch(r"[a-z][a-z-]{0,63}", values[key]):
            raise StatusError("malformed state")
    for key in required & {"MainPID", "ControlPID"}:
        if not re.fullmatch(r"0|[1-9][0-9]{0,9}", values[key]) or int(values[key]) > 2**32 - 1:
            raise StatusError("malformed PID")
    # systemctl's Job (uo) printer emits an EMPTY value for D-Bus job id zero.
    # --all is mandatory so that absence of the Job field cannot masquerade as it.
    job = values["Job"]
    if job != "" and (not re.fullmatch(r"[1-9][0-9]{0,9}", job) or int(job) > 2**32 - 1):
        raise StatusError("malformed serialized job")
    return values


def status_is_inactive(text, unit):
    values = parse_unit_status(text, unit)
    return (
        values["ActiveState"] == "inactive"
        and values["SubState"] == "dead"
        and values["ControlPID"] == "0"
        and (not unit.endswith(".service") or values["MainPID"] == "0")
        and values["Job"] == ""
    )


def stop_reason(now, armed, lease, *, cancellation=False, protection=True):
    """All values use the same host CLOCK_BOOTTIME, including suspend time."""
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (now, armed, lease)):
        return "clock_or_lease_invalid"
    if now < armed or lease < armed or lease > now:
        return "clock_or_lease_invalid"
    if cancellation:
        return "cancellation"
    if not protection:
        return "protection_invariant_failed"
    if now - armed >= 300:
        return "absolute_deadline"
    if now - lease >= 5:
        return "lease_lost"
    return None


def may_start(now, armed, lease, *, latched=False, protection=True):
    return not latched and stop_reason(now, armed, lease, protection=protection) is None


def contain(backend, reason):
    """One containment pass; failed actions do not skip later protective actions.

    No success is inferred from command return alone. No operation is retried.
    Repeated containment is bounded and idempotent; it never restarts the attempt.
    """
    errors = []

    def attempt(label, action):
        try:
            value = action()
            if value is False:
                errors.append(label)
            return value
        except Exception as error:
            # Ordinary adapter/status failures must not skip later exact protections.
            errors.append(label + ":" + type(error).__name__)
            return None

    attempt("durable_latch", lambda: backend.latch(reason))
    attempt("containment_deadline", lambda: backend.begin_containment(120))
    # An audit/latch I/O failure is never permission to leave units running.
    attempt("stop_docker", lambda: backend.stop(UNITS[:2]))
    for unit in UNITS:
        attempt("mask:" + unit, lambda unit=unit: backend.mask(unit))
    attempt("reload", backend.reload)
    attempt("docker_inactive", lambda: backend.wait_inactive(UNITS[:2], 30))
    # Request containerd stop even if Docker shutdown failed; do not kill processes.
    attempt("stop_containerd", lambda: backend.stop(UNITS[2:]))
    attempt("containerd_inactive", lambda: backend.wait_inactive(UNITS[2:], 30))
    proof = attempt("final_proof", backend.proof)
    if proof is not True:
        errors.append("unproven_final_state")
    result = {
        "status": "STOPPED_MASKED" if not errors else "FAILED_CONTAINMENT_REVIEW",
        "errors": errors,
        "guard_retained": True,
        "bridge_removed": False,
        "data_or_audit_removed": False,
    }
    attempt("final_audit", lambda: backend.record(result))
    if errors:
        result["status"] = "FAILED_CONTAINMENT_REVIEW"
    return result


def watch(backend):
    """Independent guardian logic; fake clock/lease in authored checks only."""
    while True:
        try:
            now, armed, lease, cancelled, protection = backend.lease_snapshot()
            reason = stop_reason(now, armed, lease, cancellation=cancelled, protection=protection)
        except Exception as error:
            reason = "lease_or_clock_read_failed:" + type(error).__name__
        if reason:
            return contain(backend, reason)
        backend.pause(0.25)


class HostDraft:
    """Exact proposed stop adapter. Every host entry checks the closed gate.

    Future activation needs a separately reviewed private bootstrap binding this
    source, interpreter/systemctl, root-only audit ancestors and shared start latch.
    This draft is NOT a privileged launcher and accepts no host execution option.
    """

    def __init__(self, audit, armed):
        self._closed()
        self.audit = Path(audit)
        self.armed = armed
        self.command_deadline = float("inf")
        for p in [self.audit, *self.audit.parents]:
            s = p.lstat()
            if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
                raise RuntimeError("untrusted audit ancestry")
        if self.audit.is_symlink() or stat.S_IMODE(self.audit.stat().st_mode) != 0o700:
            raise RuntimeError("private audit required")

    @staticmethod
    def _closed():
        if not HOST_EXECUTION_ENABLED:
            raise RuntimeError("FS-1 DRAFT: host execution disabled; independent review required")

    def lease_snapshot(self):
        self._closed()
        p = self.audit / "lease.json"
        s = p.lstat()
        if (
            not stat.S_ISREG(s.st_mode)
            or s.st_uid != 0
            or s.st_nlink != 1
            or s.st_mode & 0o077
            or s.st_size > 1024
        ):
            raise RuntimeError("untrusted lease")
        value = json.loads(p.read_text())
        if set(value) != {"boottime", "protection"}:
            raise ValueError("exact lease schema")
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        cancelled = os.path.lexists(self.audit / "CANCEL") or os.path.lexists(
            self.audit / "STOPPING"
        )
        return now, self.armed, value["boottime"], cancelled, value["protection"] is True

    @staticmethod
    def pause(seconds):
        HostDraft._closed()
        time.sleep(seconds)

    def record(self, item):
        self._closed()
        p = self.audit / "controller.jsonl"
        fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            s = os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_nlink != 1 or s.st_mode & 0o077:
                raise RuntimeError("untrusted journal")
            if s.st_size > 1024 * 1024:
                raise RuntimeError("journal bound")
            os.write(fd, (json.dumps(item, sort_keys=True) + "\n").encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        return True

    def latch(self, reason):
        self._closed()
        try:
            fd = os.open(self.audit / "STOPPING", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            marker = self.audit / "STOPPING"
            s = marker.lstat()
            if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_nlink != 1 or s.st_mode & 0o077:
                raise RuntimeError(
                    "foreign stop marker retained; containment still required"
                ) from None
            return self.record({"event": "existing_stop_latch"})
        try:
            os.write(fd, reason.encode("ascii") + b"\n")
            os.fsync(fd)
        finally:
            os.close(fd)
        dfd = os.open(self.audit, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        return self.record({"event": "latched", "reason": reason})

    def begin_containment(self, seconds):
        self._closed()
        self.command_deadline = time.clock_gettime(time.CLOCK_BOOTTIME) + seconds
        return True

    def command(self, args, deadline=None):
        self._closed()
        left = min(self.command_deadline, deadline or float("inf")) - time.clock_gettime(
            time.CLOCK_BOOTTIME
        )
        if left <= 0:
            raise RuntimeError("containment command deadline")
        result = subprocess.run(
            ["/usr/bin/systemctl", "--no-pager", "--no-ask-password", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=min(5, left),
            check=False,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
        )
        if len(result.stdout) + len(result.stderr) > 65536:
            raise RuntimeError("bounded unit output exceeded")
        self.record({"event": "systemctl", "argv": args, "returncode": result.returncode})
        if result.returncode:
            raise RuntimeError("exact systemctl operation failed")
        return result.stdout.decode()

    def stop(self, units):
        if tuple(units) not in (UNITS[:2], UNITS[2:]):
            raise ValueError("exact stop group required")
        self.command(["--job-mode=replace", "--no-block", "stop", *units])
        return True

    def mask(self, unit):
        self._closed()
        if unit not in UNITS:
            raise ValueError("exact task unit required")
        p = MASK_ROOT / unit
        # Never overwrite a foreign file/link. Newly restored masks have new inodes.
        if os.path.lexists(p):
            s = p.lstat()
            if not stat.S_ISLNK(s.st_mode) or s.st_uid != 0 or os.readlink(p) != "/dev/null":
                raise RuntimeError("foreign mask-path occupant retained")
        else:
            os.symlink("/dev/null", p)
        return True

    def reload(self):
        self.command(["daemon-reload"])
        return True

    def inactive(self, units, deadline=None):
        for unit in units:
            properties = sorted(status_fields(unit))
            fields = self.command(
                ["show", "--all", unit, *sum((["-p", p] for p in properties), [])],
                deadline=deadline,
            )
            if not status_is_inactive(fields, unit):
                return False
        return True

    def wait_inactive(self, units, seconds):
        self._closed()
        end = time.clock_gettime(time.CLOCK_BOOTTIME) + seconds
        for _ in range(61):
            if self.inactive(units, deadline=end):
                return True
            if time.clock_gettime(time.CLOCK_BOOTTIME) >= end:
                return False
            time.sleep(0.5)
        return False

    def proof(self):
        self._closed()
        masks = all(
            (MASK_ROOT / u).is_symlink()
            and (MASK_ROOT / u).lstat().st_uid == 0
            and os.readlink(MASK_ROOT / u) == "/dev/null"
            for u in UNITS
        )
        runtime = False
        entries = [p for p in Path("/proc").iterdir() if p.name.isdecimal()]
        if len(entries) > 4096:
            raise RuntimeError("process bound")
        for p in entries:
            try:
                name = (p / "comm").read_text()[:64].strip()
            except (FileNotFoundError, ProcessLookupError):
                continue
            if name in {
                "dockerd",
                "containerd",
                "containerd-shim",
                "containerd-shim-runc-v2",
                "docker-proxy",
                "runc",
            }:
                runtime = True
        sockets = any(
            os.path.lexists(p) for p in ["/run/docker.sock", "/run/containerd/containerd.sock"]
        )
        return masks and self.inactive(UNITS) and not runtime and not sockets


if __name__ == "__main__":
    raise SystemExit("FS-1 publication draft only; no host execution entry point")
