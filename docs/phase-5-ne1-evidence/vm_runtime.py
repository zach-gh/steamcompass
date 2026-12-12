"""NE-1B VM-only activation/adapter bytes for REVIEW. CLI execution is CLOSED.

No production gate is opened. Native entry requires future reviewed authority AND
an exact disconnected VM binding. Authored checks override adapters, never this gate.
"""

import argparse
import array
import contextlib
import fcntl
import hashlib
import importlib.util
import itertools
import json
import os
import re
import resource
import select
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

NE1B_EXECUTION_AUTHORIZED = False
UNITS = ("docker.socket", "docker.service", "containerd.service")
GUARDIANS = ("steamcompass-fs1-guardian.service", "steamcompass-fs1-failstop.service")
RUNTIME_SOCKETS = (Path("/run/docker.sock"), Path("/run/containerd/containerd.sock"))
COMMAND_SEQUENCE = itertools.count(1)
COMMANDS_PER_PROCESS = 512
COMMAND_STDERR_BYTES = 1024
DISCONNECT_CUE = "NE1B_SYNTHETIC_UNITS_ACTIVE. Press Ctrl-D once now; keep the console attached."
UNIT_DIRS = tuple(
    Path(name)
    for name in (
        "/run/systemd/system",
        "/etc/systemd/system",
        "/usr/lib/systemd/system",
        "/lib/systemd/system",
    )
)
SOURCE_NAMES = (
    "guardian_integration.py",
    "stop_controller.py",
    "vm_runtime.py",
    "idle_fixture.py",
    "vm_network.py",
    "vm_guard.nft",
    *UNITS,
    *GUARDIANS,
)
SLOT = Path("/var/lib/steamcompass-ne1b/rehearsal-ONCE")
TOOLS = {
    "systemctl": "/usr/bin/systemctl",
    "ip": "/usr/sbin/ip",
    "nft": "/usr/sbin/nft",
    "ping": "/usr/bin/ping",
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def effective_command(value, expected):
    """Verify one systemctl ExecCommand record against the complete reviewed argv."""
    if not value.startswith("{ ") or not value.endswith(" }"):
        return False
    fields = {}
    for field in value[2:-2].strip().removesuffix(";").rstrip().split(" ; "):
        key, sep, text = field.partition("=")
        if not sep or key in fields or any(c in text for c in "{};"):
            return False
        fields[key] = text
    return (
        fields.get("path") == expected[0]
        and fields.get("argv[]") == " ".join(expected)
        and fields.get("ignore_errors") == "no"
    )


def path_info(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def root_mask(path):
    info = path_info(path)
    return (
        info is not None
        and stat.S_ISLNK(info.st_mode)
        and info.st_uid == 0
        and os.readlink(path) == "/dev/null"
    )


def unix_socket_state(name, source):
    with source.open("rb") as f:
        body = f.read(65537)
    if len(body) > 65536:
        raise ValueError("bounded UNIX socket inventory exceeded")
    header, *lines = body.splitlines()
    if header.split()[:7] != [b"Num", b"RefCount", b"Protocol", b"Flags", b"Type", b"St", b"Inode"]:
        raise ValueError("unexpected UNIX socket inventory")
    rows = [line.split(maxsplit=7) for line in lines]
    if any(len(row) < 7 for row in rows):
        raise ValueError("incomplete UNIX socket row")
    matches = [row for row in rows if len(row) == 8 and row[7] == os.fsencode(name)]
    return {
        "kernel_references": len(matches),
        "listening": any(int(row[3], 16) & 0x10000 for row in matches),
    }


def host_gate():
    if not NE1B_EXECUTION_AUTHORIZED:
        raise RuntimeError("NE-1B execution CLOSED; preparation grants no authority")
    if os.getuid() != 0 or os.geteuid() != 0:
        raise RuntimeError("future VM-only trusted root required")


def load_protocol(root):
    spec = importlib.util.spec_from_file_location(
        "ne1b_protocol", Path(root) / "guardian_integration.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_network(root):
    spec = importlib.util.spec_from_file_location("vm_network", Path(root) / "vm_network.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def trusted(path, *, private=False):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("canonical trusted path required")
    for parent in path.parents:
        s = parent.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise ValueError("root-controlled ancestors required")
    s = path.lstat()
    if s.st_uid != 0 or s.st_mode & 0o022 or s.st_nlink != 1:
        raise ValueError("root-owned single-link file required")
    if not stat.S_ISREG(s.st_mode) or (private and stat.S_IMODE(s.st_mode) != 0o600):
        raise ValueError("exact source/private file type")
    return s


def verify_vm(binding):
    host_gate()
    vm = binding["VM"]
    if vm["destination_role"] != "DISCONNECTED_DISPOSABLE_NE1B_VM":
        raise ValueError("no production target permitted")
    for key in [
        "machine_id",
        "boot_id",
        "kernel_release",
        "systemd_version",
        "DMI_vendor",
        "DMI_product",
        "console_owner",
        "snapshot_receipt",
    ]:
        if not isinstance(vm.get(key), str) or not vm[key] or "@" in vm[key]:
            raise ValueError("unfilled VM identity or recovery requirement: " + key)
    checks = {
        "machine_id": "/etc/machine-id",
        "boot_id": "/proc/sys/kernel/random/boot_id",
        "DMI_vendor": "/sys/class/dmi/id/sys_vendor",
        "DMI_product": "/sys/class/dmi/id/product_name",
    }
    for key, path in checks.items():
        if Path(path).read_text().strip() != vm[key]:
            raise ValueError("wrong VM " + key)
    if os.uname().release != vm["kernel_release"]:
        raise ValueError("installed-kernel mismatch")
    if not any(
        x in (vm["DMI_vendor"] + " " + vm["DMI_product"]).lower()
        for x in ["qemu", "kvm", "virtualbox", "vmware", "microsoft corporation"]
    ):
        raise ValueError("not an explicitly attested virtual machine")
    # No NIC: even an unconfigured/down external interface is forbidden.
    if sorted(p.name for p in Path("/sys/class/net").iterdir()) != ["lo"]:
        raise ValueError("VM must have loopback ONLY before fixture setup")
    if vm["NICs"] != 0 or vm["passthrough"] or vm["production_mounts_or_secrets"]:
        raise ValueError("disconnected clean VM required")
    if binding["scope"] != "NE1B_SYNTHETIC_ONLY" or binding["production_activation"] is not False:
        raise ValueError("wrong VM scope")
    if binding["slot"] != str(SLOT) or set(binding["code"]) != set(SOURCE_NAMES):
        raise ValueError("exact VM slot/source set")
    for name, pin in binding["dependencies"].items():
        if name not in [*TOOLS.values(), "/usr/bin/python3"]:
            raise ValueError("unexpected dependency")
        p = Path(name).resolve(strict=True)
        trusted(p)
        if str(p) != pin["canonical"] or digest(p) != pin["sha256"]:
            raise ValueError("dependency changed")
    if set(binding["dependencies"]) != {*TOOLS.values(), "/usr/bin/python3"}:
        raise ValueError("missing VM dependency")
    cases = {
        "disconnect",
        "owner-eof-only",
        "cancel",
        "deadline",
        "partial0",
        "partial1",
        "partial2",
        "partial3",
        "race",
        "guardian_exit",
        "fallback_exit",
        "latch_failure",
        "journal_failure",
        "status_failure",
        "command_failure",
        "competing",
    }
    if binding.get("case") not in cases or type(binding.get("network_exercise")) is not bool:
        raise ValueError("explicit reviewed case/network choices required BEFORE mutation")
    if binding["case"] == "disconnect" and not binding["network_exercise"]:
        raise ValueError("active disconnect requires all network probes")
    if binding["case"] == "owner-eof-only" and (
        binding["network_exercise"]
        or not re.fullmatch(r"[0-9a-f]{64}", str(binding.get("reused_network_evidence", "")))
    ):
        raise ValueError("owner-only disconnect requires a retained network receipt and no probes")
    if set(binding["rendered_units"]) != set(UNITS) or any(
        not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
        for value in binding["rendered_units"].values()
    ):
        raise ValueError("all exact rendered unit pins required BEFORE mutation")
    limits = binding["limits"]
    if limits != {
        "operation": 300,
        "lease": 5,
        "lock": 4,
        "shutdown": 120,
        "ready": 5,
        "poll": 0.25,
    }:
        raise ValueError("exact reviewed finite VM limits")
    if binding["budgets"] != {
        "total_seconds": 600,
        "containment_seconds": 120,
        "log_bytes": 16777216,
        "state_bytes": 67108864,
    }:
        raise ValueError("exact rehearsal budgets")


def VMStore(protocol, root):
    """Root-private Store using the SAME atomic I/O/locks/shared inhibit protocol."""
    host_gate()
    root = Path(root)
    if root != SLOT or root.resolve() != root:
        raise ValueError("exact VM slot required")
    for p in [root, *root.parents]:
        s = p.lstat()
        if s.st_uid != 0 or not stat.S_ISDIR(s.st_mode) or s.st_mode & 0o022:
            raise ValueError("root-private VM slot ancestry")
    s = root.stat()
    if stat.S_IMODE(s.st_mode) != 0o700:
        raise ValueError("0700 VM slot required")
    value = protocol.Store.__new__(protocol.Store)
    value.root, value.identity, value.inhibit = root, (s.st_dev, s.st_ino, s.st_uid), None
    return value


def validate(store, expected):
    host_gate()
    b = store.read("binding.json")
    if digest(store.path("binding.json")) != expected:
        raise ValueError("private immutable VM binding changed")
    # Workers may run after fixture interfaces exist; bootstrap performs full VM preflight.
    if b["scope"] != "NE1B_SYNTHETIC_ONLY" or b["production_activation"] is not False:
        raise ValueError("VM-only scope")
    if b["VM"]["machine_id"] != Path("/etc/machine-id").read_text().strip():
        raise ValueError("wrong VM")
    if b["VM"]["boot_id"] != Path("/proc/sys/kernel/random/boot_id").read_text().strip():
        raise ValueError("wrong boot")
    if set(b["code"]) != set(SOURCE_NAMES):
        raise ValueError("exact VM source closure")
    for name, want in b["code"].items():
        trusted(store.path(name), private=True)
        if digest(store.path(name)) != want:
            raise ValueError("VM source changed")
    if getattr(store, "expected_binding", expected) != expected:
        raise ValueError("binding digest is immutable")
    store.expected_binding = expected
    return b


class VMAdapter:
    """Exact synthetic-unit operations; host gate precedes EVERY native invocation."""

    def __init__(self, protocol, store, binding):
        self.g, self.s, self.b = protocol, store, binding

    def command(self, tool, args, *, seconds=3, expect_rejection=False, probe=False):
        host_gate()
        pin = self.b["dependencies"][TOOLS[tool]]
        path = Path(pin["canonical"])
        trusted(path)
        if digest(path) != pin["sha256"]:
            raise ValueError("VM command changed")
        remaining = 3.0
        if self.s.exists("containment.json"):
            remaining = min(
                remaining, self.s.read("containment.json")["deadline"] - self.g.boottime()
            )
        if remaining <= 0:
            raise TimeoutError("finite VM containment budget")
        sequence = next(COMMAND_SEQUENCE)
        if sequence > COMMANDS_PER_PROCESS:
            raise ValueError("VM command audit count limit")
        argv = [str(path), *args]
        record = {"argv": argv, "started_monotonic_ns": time.monotonic_ns(), "returncode": None}
        stderr = b""
        # No shell, stdin, runtime binary, broad kill or recovery command.
        try:
            p = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=min(seconds, remaining),
                env={
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                    "LC_ALL": "C",
                    "SYSTEMD_PAGER": "cat",
                    "SYSTEMD_COLORS": "0",
                },
            )
            record["returncode"] = p.returncode
            stderr = p.stderr
        except (OSError, subprocess.TimeoutExpired) as error:
            record["error"] = type(error).__name__
            if isinstance(error, subprocess.TimeoutExpired):
                stderr = error.stderr or b""
            raise
        finally:
            record["stderr"] = stderr[:COMMAND_STDERR_BYTES].decode(errors="replace")
            record["stderr_truncated"] = len(stderr) > COMMAND_STDERR_BYTES
            record["finished_monotonic_ns"] = time.monotonic_ns()
            # Unique leaves avoid relocking the start gate inside a protected command.
            self.s.write(f"command-{os.getpid()}-{sequence:04}.json", record, once=True)
        if len(p.stdout) + len(p.stderr) > 1048576:
            raise ValueError("VM command output limit")
        stdout, stderr_text = p.stdout.decode(), p.stderr.decode(errors="replace")
        if probe:
            if p.returncode not in {0, 1}:
                raise RuntimeError("VM controlled ICMP tool failed")
            return {"returncode": p.returncode, "stdout": stdout, "stderr": stderr_text}
        if expect_rejection:
            if p.returncode == 0:
                raise RuntimeError("unexpected IPv6 assignment acceptance")
            return {"returncode": p.returncode, "stdout": stdout, "stderr": stderr_text}
        if p.returncode:
            raise RuntimeError("VM exact command failed: " + tool)
        return stdout

    @contextlib.contextmanager
    def mutation(self):
        host_gate()
        # SAME start/STOPPING lock, no lock held through service activation waits.
        with self.s.lock("gate.lock", self.b["limits"]["lock"]):
            validate(self.s, self.s.expected_binding)
            if self.s.poisoned() or self.s.exists("STOPPING.json") or self.g.remaining(self.s) <= 0:
                raise RuntimeError("stop latch/deadline closes VM mutations")
            lease = self.s.read("lease.json")["received"]
            if not 0 <= self.g.boottime() - lease < self.b["limits"]["lease"]:
                raise RuntimeError("owner channel lease expired")
            if not self.s.actors_alive():
                raise RuntimeError("independent VM guardian pair exited")
            yield

    def mutate(self, tool, args):
        with self.mutation():
            self.journal_unlocked({"event": "mutation-intent", "tool": tool, "args": args})
            return self.command(tool, args)

    def mutate_probe(self, args):
        with self.mutation():
            self.journal_unlocked({"event": "bounded-VM-ICMP", "args": args})
            return self.command("ip", args, probe=True)

    def journal_unlocked(self, value):
        self.g.append_event(self.s, value)

    def verify_effective(self, units):
        for unit in units:
            if unit not in (*UNITS, *GUARDIANS):
                raise ValueError("only five exact synthetic units")
            props = [
                "Id",
                "FragmentPath",
                "DropInPaths",
                "ExecStart",
                "ExecStartPre",
                "ExecStartPost",
                "ExecStop",
                "ExecStopPost",
                "ExecReload",
                "Wants",
                "Requires",
                "BindsTo",
                "PartOf",
            ]
            service = unit.endswith(".service")
            if not service:
                props = [key for key in props if not key.startswith("Exec")]
                props += ["Listen", "SocketUser", "SocketGroup", "SocketMode"]
            text = self.command(
                "systemctl", ["show", "--all", unit, *sum((["-p", key] for key in props), [])]
            )
            data = {}
            for line in text.splitlines():
                if "=" not in line:
                    raise ValueError("malformed effective-unit observation")
                key, value = line.split("=", 1)
                if key not in props or key in data:
                    raise ValueError("unexpected/duplicate effective-unit observation")
                data[key] = value
            required = {key for key in props if not key.startswith("Exec")}
            executable = ["/usr/bin/python3", "-I", "-S", "-B"]
            expected = {}
            if unit in GUARDIANS:
                args = ["--root", str(self.s.root), "--binding", self.s.expected_binding]
                script = [*executable, str(self.s.path("vm_runtime.py")), "--role"]
                role = "guardian" if unit == GUARDIANS[0] else "fallback"
                expected["ExecStart"] = [*script, role, *args]
                if unit == GUARDIANS[0]:
                    expected["ExecStopPost"] = [*script, "emergency", *args]
            elif service:
                kind = "docker" if unit == "docker.service" else "containerd"
                expected["ExecStart"] = [*executable, str(self.s.path("idle_fixture.py")), kind]
            if not required.union(expected) <= data.keys() or data["Id"] != unit:
                raise ValueError("incomplete effective-unit observation")
            if data["FragmentPath"] != "/run/systemd/system/" + unit or data["DropInPaths"]:
                raise ValueError("inherited/changed unit configuration")
            requires = {"sysinit.target", "system.slice"}
            if unit == "docker.socket":
                requires.add("-.mount")
            elif unit == "docker.service":
                requires.add("docker.socket")
            actual_requires = data["Requires"].split()
            if (
                len(actual_requires) != len(requires)
                or set(actual_requires) != requires
                or any(data[key] for key in ("Wants", "BindsTo", "PartOf"))
            ):
                raise ValueError("unexpected inherited dependency")
            for key in (item for item in props if item.startswith("Exec")):
                if key in expected:
                    if not effective_command(data[key], expected[key]):
                        raise ValueError(
                            "effective command differs from the pinned fixture: " + key
                        )
                elif data.get(key):
                    raise ValueError("unexpected inherited helper command: " + key)
            if not service and (
                data["SocketUser"] != "root"
                or data["SocketGroup"] != "root"
                or data["SocketMode"] != "0600"
                or data["Listen"] != "/run/docker.sock (Stream)"
            ):
                raise ValueError("unapproved socket activation/permissions")
            self.s.write("effective-" + unit + ".json", data, once=True)

    def exact_units(self, units):
        if not units or any(x not in UNITS for x in units):
            raise ValueError("synthetic units only")
        for unit in units:
            p = Path("/run/systemd/system") / unit
            trusted(p)
            if digest(p) != self.b["rendered_units"][unit]:
                raise ValueError("foreign/changed unit; no action on it")

    def runtime_files_absent(self):
        host_gate()
        for root in UNIT_DIRS:
            for unit in UNITS:
                path = root / unit
                if path_info(path) is not None and not (root == UNIT_DIRS[1] and root_mask(path)):
                    return False
                if path_info(path.with_name(unit + ".d")) is not None:
                    return False
        return True

    def runtime_sockets_absent(self):
        host_gate()
        for path in RUNTIME_SOCKETS:
            if path_info(path) is not None:
                return False
            if unix_socket_state(path, Path("/proc/net/unix"))["kernel_references"]:
                return False
        return True

    def exact_loaded_fragment(self, unit):
        self.exact_units([unit])
        values = self.command(
            "systemctl",
            ["show", "--all", unit, "-p", "Id", "-p", "FragmentPath", "-p", "DropInPaths"],
        ).splitlines()
        return sorted(values) == sorted(
            ["Id=" + unit, "FragmentPath=" + str(UNIT_DIRS[0] / unit), "DropInPaths="]
        )

    def publication_state(self):
        try:
            if self.s.read("runtime-publication-baseline.json") != {"absent": list(UNITS)}:
                return "partial-or-unknown"
            intent = self.s.exists("runtime-publication-intent.json")
            complete = self.s.exists("runtime-publication-complete.json")
            if (
                not intent
                and not complete
                and self.runtime_files_absent()
                and self.runtime_sockets_absent()
            ):
                return "never-published"
            if (
                intent
                and complete
                and (
                    self.s.read("runtime-publication-intent.json") == {"units": list(UNITS)}
                    and self.s.read("runtime-publication-complete.json") == self.b["rendered_units"]
                )
            ):
                self.exact_units(UNITS)
                return "published"
        except (OSError, RuntimeError, ValueError):
            pass
        return "partial-or-unknown"

    def latch(self, reason):
        with self.s.lock("gate.lock", self.b["limits"]["lock"]):
            if not self.s.exists("STOPPING.json"):
                self.s.write("STOPPING.json", {"reason": reason}, once=True)
        return True

    def begin_containment(self, seconds):
        if not self.s.exists("containment.json"):
            self.s.write(
                "containment.json", {"deadline": self.g.boottime() + min(seconds, 120)}, once=True
            )
        return True

    def journal(self, value):
        if "journal" in self.s.read("faults.json"):
            raise OSError("reviewed VM journal failure injection")
        with self.s.lock("gate.lock", self.b["limits"]["lock"]):
            self.g.append_event(self.s, value)
        return True

    def submit(self, unit):
        if self.publication_state() != "published":
            raise ValueError("synthetic unit publication is unproven")
        self.exact_units([unit])
        self.command("systemctl", ["--no-pager", "--no-ask-password", "--no-block", "start", unit])

    def stop(self, units):
        if "stop:" + units[0] in self.s.read("faults.json"):
            raise OSError("reviewed VM command failure injection")
        phase = self.publication_state()
        if phase == "never-published":
            self.journal({"event": "no-stop-required-before-publication", "units": list(units)})
            return True
        if phase == "partial-or-unknown":
            exact = []
            for unit in units:
                try:
                    if self.exact_loaded_fragment(unit):
                        exact.append(unit)
                except (OSError, RuntimeError, ValueError):
                    continue
            if exact:
                self.stop_exact(exact)
            return False
        self.stop_exact(units)
        return True

    def stop_exact(self, units):
        self.exact_units(units)
        self.command(
            "systemctl",
            ["--no-pager", "--no-ask-password", "--job-mode=replace", "--no-block", "stop", *units],
        )
        self.journal({"event": "exact-stop", "units": list(units)})

    def mask(self, unit):
        host_gate()
        if unit not in UNITS:
            raise ValueError("synthetic unit only")
        p = Path("/etc/systemd/system") / unit
        if os.path.lexists(p):
            return root_mask(p)
        os.symlink("/dev/null", p)  # create-only; foreign occupancy fails
        self.journal({"event": "remask", "unit": unit, "inode": p.lstat().st_ino})
        return True

    def reload(self):
        self.command("systemctl", ["--no-pager", "--no-ask-password", "daemon-reload"])
        return True

    def inactive(self, units, *, require_masked=False):
        controller = self.g.core(self.s)
        if "inspection:" + units[0] in self.s.read("faults.json"):
            return controller.status_is_inactive("Job=\n", units[0])
        result = []
        for unit in units:
            fields = controller.status_fields(unit) | {"ControlGroup"}
            text = self.command(
                "systemctl",
                [
                    "--no-pager",
                    "--no-ask-password",
                    "show",
                    "--all",
                    unit,
                    *sum((["-p", x] for x in sorted(fields)), []),
                ],
            )
            status = text.splitlines()
            groups = [line for line in status if line.startswith("ControlGroup=")]
            status = "\n".join(line for line in status if not line.startswith("ControlGroup="))
            result.append(
                groups == ["ControlGroup="]
                and controller.status_is_inactive(status, unit)
                and (not require_masked or "LoadState=masked" in status.splitlines())
            )
        return all(result)

    def wait_inactive(self, units, seconds):
        end = min(self.g.boottime() + seconds, self.s.read("containment.json")["deadline"])
        while self.g.boottime() < end:
            if self.inactive(units):
                return True
            time.sleep(0.05)  # no start gate held through this wait
        return False

    def active_disconnect_snapshot(self):
        self.exact_units(UNITS)

        def unready(subject, reason, observed):
            self.s.write(
                "active-proof-latest-rejection.json",
                {
                    "subject": subject,
                    "reason": reason,
                    "observed": observed,
                },
            )

        units = {}
        for unit in UNITS:
            service = unit.endswith(".service")
            fields = ["Id", "LoadState", "ActiveState", "SubState", "ControlPID", "Job"]
            if service:
                fields += ["MainPID", "ControlGroup"]
            text = self.command("systemctl", ["show", "--all", unit, "-p", ",".join(fields)])
            rows = [line.partition("=") for line in text.splitlines()]
            values = {key: value for key, _, value in rows}
            if (
                any(not sep for _, sep, _ in rows)
                or len(rows) != len(values)
                or set(values) != set(fields)
                or values["Id"] != unit
            ):
                unready(unit, "incomplete or ambiguous active unit status", text[:8192])
                raise ValueError("incomplete or ambiguous active unit status")
            # An Accept=no socket may move to running with its service active.
            # The kernel listener and its identity are still verified below.
            substates = {"running"} if service else {"listening", "running"}
            if (
                values["LoadState"] != "loaded"
                or values["ActiveState"] != "active"
                or values["SubState"] not in substates
                or values["ControlPID"] != "0"
                or values["Job"] != ""
            ):
                unready(unit, "unit is not stably active", values)
                return None
            if service and (
                not re.fullmatch(r"[1-9][0-9]*", values["MainPID"])
                or values["ControlGroup"] != "/system.slice/" + unit
            ):
                unready(unit, "service process or cgroup unproven", values)
                return None
            units[unit] = values
        sockets = {}
        for path in RUNTIME_SOCKETS:
            info = path_info(path)
            if (
                info is None
                or not stat.S_ISSOCK(info.st_mode)
                or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) != 0o600
            ):
                unready(
                    str(path),
                    "socket identity, owner or mode unproven",
                    None
                    if info is None
                    else {
                        "uid": info.st_uid,
                        "mode": oct(info.st_mode),
                        "inode": info.st_ino,
                    },
                )
                return None
            current = unix_socket_state(path, Path("/proc/net/unix"))
            if not current["listening"] or path_info(path) != info:
                unready(str(path), "stable kernel listener unproven", current)
                return None
            sockets[str(path)] = current
        return {"units": units, "sockets": sockets}

    def disconnect_at_active_cue(self, console):
        if self.b["case"] == "disconnect":
            self.verify_disconnect_probes()
        elif self.b["case"] != "owner-eof-only" or self.s.read("reused-network-evidence.json") != {
            "sha256": self.b["reused_network_evidence"]
        }:
            raise ValueError("active disconnect case or retained network receipt unproven")
        fd = console.fileno()
        settings = termios.tcgetattr(fd)
        if not settings[3] & termios.ICANON or settings[6][termios.VEOF] != b"\x04":
            raise ValueError("guest console must deliver Ctrl-D as canonical EOF")
        deadline = time.monotonic() + min(10, self.g.remaining(self.s))
        while time.monotonic() < deadline and not self.s.poisoned():
            snapshot = self.active_disconnect_snapshot()
            if snapshot is not None:
                break
            time.sleep(0.25)
        else:
            raise TimeoutError("synthetic runtime did not prove active before disconnect cue")
        window = min(20, self.g.remaining(self.s))
        if window < 20 or self.s.poisoned() or self.s.exists("STOPPING.json"):
            raise RuntimeError("owner disconnect window unavailable")
        self.s.write("active-synthetic-units.json", snapshot, once=True)
        print(DISCONNECT_CUE, flush=True)
        readable, _, _ = select.select([fd], [], [], window)
        if not readable:
            outcome = "console-wait-timeout"
        elif os.read(fd, 1) == b"":
            outcome = "owner-console-eof"
        else:
            outcome = "unexpected-console-input"
        self.s.write("disconnect-input.json", {"event": outcome}, once=True)
        return 0 if outcome == "owner-console-eof" else 2

    def verify_disconnect_probes(self):
        expected = ["origin4", "origin6", "destination4", "positive4"]
        if not self.s.exists("network-results.json"):
            raise ValueError("disconnect requires a saved passing result for all four probes")
        results = self.s.read("network-results.json")
        if [row["cell"] for row in results] != expected or any(
            row["verification_error"] is not None for row in results
        ):
            raise ValueError("disconnect requires a saved passing result for all four probes")

    def proof(self):
        host_gate()
        if self.s.exists("bridge-create-intent.json"):
            if not self.s.exists("bridge-created.json"):
                raise ValueError("bridge creation outcome unproven")
            load_network(self.s.root).verify_bridge_ipv6(self, "final")
        phase = self.publication_state()
        return (
            phase != "partial-or-unknown"
            and self.runtime_masks_valid()
            and self.runtime_sockets_absent()
            and self.inactive(UNITS, require_masked=True)
        )

    def runtime_masks_valid(self):
        return all(root_mask(UNIT_DIRS[1] / unit) for unit in UNITS)

    def control_socket_state(self):
        host_gate()
        path = self.s.path("control.sock")
        identity = self.s.read("control-socket-identity.json")
        info = path_info(path)
        retained = (
            info is not None
            and stat.S_ISSOCK(info.st_mode)
            and info.st_uid == 0
            and stat.S_IMODE(info.st_mode) == 0o600
            and info.st_nlink == 1
            and {"device": info.st_dev, "inode": info.st_ino} == identity
        )
        refs = unix_socket_state(path, Path("/proc/net/unix"))
        after = path_info(path)
        return {"retained_path": retained and info == after, **refs}

    def recheck_completed_containment(self):
        with self.s.lock("contain.lock", self.b["limits"]["lock"]):
            if not self.s.exists("terminal.json"):
                return None
            previous = self.s.read("terminal.json")
            phase = self.publication_state()
            if (
                previous.get("status") != "STOPPED_MASKED"
                or previous.get("errors") != []
                or not self.s.exists("STOPPING.json")
                or phase not in {"never-published", "published"}
                or previous.get("runtime_publication") != phase
                or not self.proof()
            ):
                return False
            return self.control_socket_state() == {
                "retained_path": True,
                "kernel_references": 0,
                "listening": False,
            }

    def emergency_containment(self, adapter_factory):
        reason = "independent-unit-exit"
        try:
            verified = self.recheck_completed_containment()
            if verified is None:
                # Latch before the existing bounded protective path. The fresh
                # process cannot recreate or clear the shared one-way inhibit.
                self.latch(reason)
                self.g.serialized_contain(self.s, self.b, reason, adapter_factory=adapter_factory)
                verified = self.recheck_completed_containment()
            result = {"verified": verified is True}
        except (OSError, RuntimeError, ValueError) as error:
            result = {"verified": False, "error": type(error).__name__}
        self.s.write("emergency-reproof.json", result, once=True)
        return 0 if result["verified"] else 2

    def record(self, value):
        value["runtime_publication"] = self.publication_state()
        if self.b.get("case") == "owner-eof-only":
            value["guard_retained"] = None  # This scenario does not create guards.
        try:
            control = self.control_socket_state()
        except (OSError, RuntimeError, ValueError) as error:
            control = {"state": "unproven", "error": type(error).__name__}
        value["control_socket"] = control
        self.journal({"event": "containment-result", "status": value["status"]})
        return control.get("retained_path") is True and control.get("kernel_references") == 0


def receive_descriptors(connection):
    data, ancillary, flags, _ = connection.recvmsg(4096, socket.CMSG_SPACE(8 * 4))
    if flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC):
        raise ValueError("truncated VM rendezvous")
    descriptors = array.array("i")
    for level, typ, payload in ancillary:
        if level != socket.SOL_SOCKET or typ != socket.SCM_RIGHTS:
            raise ValueError("unexpected VM control message")
        descriptors.frombytes(payload[: len(payload) - len(payload) % descriptors.itemsize])
    message = json.loads(data)
    if len(descriptors) != 2 or set(message) != {"binding", "role"}:
        raise ValueError("exact VM descriptor protocol")
    return message, list(descriptors)


def role_main(root, expected, role):
    host_gate()
    g = load_protocol(root)
    store = VMStore(g, root)
    b = validate(store, expected)

    def factory(s, binding):
        return VMAdapter(g, s, binding)

    if role == "emergency":
        return factory(store, b).emergency_containment(factory)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as channel:
        channel.settimeout(5)
        channel.connect(str(store.path("control.sock")))
        channel.sendall(json.dumps({"role": role, "binding": expected}).encode())
        message, fds = receive_descriptors(channel)
    if message != {"binding": expected, "role": role}:
        raise ValueError("wrong VM rendezvous")
    try:
        result = g.worker(
            root,
            expected,
            role,
            fds[0],
            fds[1],
            store_factory=lambda p: VMStore(g, p),
            validator=validate,
            adapter_factory=factory,
        )
    finally:
        for fd in fds:
            os.close(fd)
    return 0 if result["status"] == "STOPPED_MASKED" else 2


def setup_exposure(adapter, network):
    """Future VM-only mutations after dual readiness; exactly scoped owned objects."""
    s = adapter.s
    guard = adapter.command("nft", ["-j", "-a", "list", "ruleset"])
    rules = json.loads(guard)
    for row in rules.get("nftables", []):
        for typ in ["table", "chain", "flowtable"]:
            name = row.get(typ, {}).get("name", "")
            if name.startswith("steamcompass_first_start"):
                raise ValueError("owned guard collision")
    links = json.loads(adapter.command("ip", ["-j", "-d", "link", "show"]))
    if [x["ifname"] for x in links] != ["lo"]:
        raise ValueError("disconnected loopback-only VM required")
    adapter.mutate("nft", ["--check", "-f", str(s.path("vm_guard.nft"))])
    adapter.mutate("nft", ["-f", str(s.path("vm_guard.nft"))])
    network.verify_installed_guards(adapter)
    s.write("bridge-create-intent.json", {"name": "sc-rh-br0"}, once=True)
    adapter.mutate("ip", ["link", "add", "name", "sc-rh-br0", "type", "bridge"])

    def snapshot(stage):
        data = {
            "stage": stage,
            "link": json.loads(
                adapter.command("ip", ["-j", "-d", "link", "show", "dev", "sc-rh-br0"])
            ),
            "addresses": json.loads(
                adapter.command("ip", ["-j", "address", "show", "dev", "sc-rh-br0"])
            ),
            "routes4": json.loads(
                adapter.command(
                    "ip", ["-j", "-4", "route", "show", "table", "all", "dev", "sc-rh-br0"]
                )
            ),
            "routes6": json.loads(
                adapter.command(
                    "ip", ["-j", "-6", "route", "show", "table", "all", "dev", "sc-rh-br0"]
                )
            ),
        }
        s.write("bridge-" + stage + ".json", data, once=True)
        return data

    initial = snapshot("created")
    if "UP" in initial["link"][0].get("flags", []) or initial["addresses"][0].get("addr_info"):
        raise ValueError("fresh bridge must be DOWN/address-free before prevention")
    adapter.mutate("ip", ["link", "set", "dev", "sc-rh-br0", "addrgenmode", "none"])
    for key, value in [("accept_ra", "0"), ("disable_ipv6", "1")]:
        path = Path("/proc/sys/net/ipv6/conf/sc-rh-br0") / key
        with adapter.mutation():
            path.write_text(value + "\n")
            if path.read_text().strip() != value:
                raise ValueError("owned IPv6 prevention failed")
    network.verify_bridge_ipv6(adapter, "disabled")
    snapshot("disabled")
    with adapter.mutation():
        rejection = adapter.command(
            "ip",
            ["-6", "address", "add", "2001:db8:ffff::1/128", "dev", "sc-rh-br0"],
            expect_rejection=True,
        )
    s.write("ipv6-negative-assignment.json", rejection, once=True)
    network.verify_bridge_ipv6(adapter, "after-negative-assignment")
    adapter.mutate("ip", ["address", "add", "192.0.2.1/24", "dev", "sc-rh-br0"])
    adapter.mutate("ip", ["link", "set", "dev", "sc-rh-br0", "up"])
    snapshot("up")
    network.verify_bridge_ipv6(adapter, "up")
    s.write(
        "owned-exposure.json",
        {
            "guard_retained": True,
            "bridge": "sc-rh-br0",
            "link": json.loads(
                adapter.command("ip", ["-j", "-d", "link", "show", "dev", "sc-rh-br0"])
            ),
        },
        once=True,
    )


def record_bootstrap_failure(store, phase, error):
    message = str(error)
    store.write(
        "bootstrap-failure.json",
        {
            "phase": phase,
            "type": type(error).__name__,
            "message": message[:2048],
            "message_truncated": len(message) > 2048,
            "active_proof_saved": store.exists("active-synthetic-units.json"),
        },
        once=True,
    )


def bootstrap(binding_path, source_directory):
    host_gate()
    trusted(binding_path, private=True)
    b = json.loads(Path(binding_path).read_text())
    verify_vm(b)
    case = b["case"]
    source = Path(source_directory)
    for name in SOURCE_NAMES:
        trusted(source / name, private=True)
        if digest(source / name) != b["code"][name]:
            raise ValueError("staged artifact changed")
    # No installed runtime is adopted. Exact known paths and runtime units must be absent.
    for p in [
        *[Path("/etc/systemd/system") / x for x in (*UNITS, *GUARDIANS)],
        Path("/usr/bin/dockerd"),
        Path("/usr/bin/containerd"),
        Path("/usr/bin/runc"),
        Path("/usr/bin/docker"),
        Path("/usr/bin/ctr"),
        Path("/usr/libexec/docker"),
        Path("/etc/init.d/docker"),
        Path("/etc/docker"),
        Path("/etc/containerd"),
        Path("/var/lib/docker"),
        Path("/var/lib/containerd"),
        Path("/run/docker.sock"),
        Path("/run/containerd"),
        SLOT,
    ]:
        if os.path.lexists(p):
            raise ValueError("fixture collision; do not adopt/overwrite")
    for root in ["/usr/lib/systemd/system", "/lib/systemd/system", "/run/systemd/system"]:
        if any(os.path.lexists(Path(root) / unit) for unit in (*UNITS, *GUARDIANS)):
            raise ValueError("vendor/runtime unit collision")
    shown_version = subprocess.run(
        [b["dependencies"]["/usr/bin/systemctl"]["canonical"], "--version"],
        capture_output=True,
        text=True,
        check=True,
        timeout=3,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
    ).stdout.splitlines()[0]
    if shown_version != b["VM"]["systemd_version"]:
        raise ValueError("systemd provenance differs")
    if not os.isatty(0):
        raise ValueError("trusted owner VM console required")
    print(
        "VM-ONLY synthetic rehearsal; no real runtime. One fresh epoch, retain guards on failure."
    )
    if (
        input("Confirm exact bound disconnected VM; type AUTHORIZE_NE1B_VM_ONLY: ").strip()
        != "AUTHORIZE_NE1B_VM_ONLY"
    ):
        raise ValueError("fresh VM owner confirmation missing")
    # Binding, staged sources and guardian fixtures are the minimal trusted bootstrap.
    SLOT.parent.mkdir(mode=0o700, exist_ok=True)
    for ancestor in [SLOT.parent, *SLOT.parent.parents]:
        value = ancestor.lstat()
        if ancestor.resolve() != ancestor or value.st_uid != 0 or value.st_mode & 0o022:
            raise ValueError("unsafe VM staging ancestor")
    SLOT.mkdir(mode=0o700)
    for name in SOURCE_NAMES:
        shutil.copyfile(source / name, SLOT / name)
        (SLOT / name).chmod(0o600)
    g = load_protocol(SLOT)
    store = VMStore(g, SLOT)
    store.write("binding.json", b, once=True)
    expected = digest(store.path("binding.json"))
    validate(store, expected)
    for name, value in [
        ("gate.lock", {}),
        ("contain.lock", {}),
        ("events.json", []),
        ("faults.json", []),
        ("protection.json", {"ok": True}),
    ]:
        store.write(name, value, once=True)
    adapter = VMAdapter(g, store, b)
    if not adapter.runtime_files_absent() or not adapter.runtime_sockets_absent():
        raise ValueError("runtime publication baseline is unproven")
    store.write("runtime-publication-baseline.json", {"absent": list(UNITS)}, once=True)
    owner_read, owner_write = os.pipe()
    inhibit = os.memfd_create("ne1b-stop-inhibit", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    os.fchmod(inhibit, 0o600)
    os.ftruncate(inhibit, 4096)
    fcntl.fcntl(
        inhibit, fcntl.F_ADD_SEALS, fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
    )
    store.attach_inhibit(inhibit)
    connections = {}
    lease_stop = threading.Event()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    server.bind(str(store.path("control.sock")))
    os.chmod(store.path("control.sock"), 0o600)
    control = store.path("control.sock").lstat()
    store.write(
        "control-socket-identity.json",
        {"device": control.st_dev, "inode": control.st_ino},
        once=True,
    )
    server.listen(2)
    server.settimeout(5)
    phase = "guardian-readiness"
    try:
        for name in GUARDIANS:
            body = (
                (SLOT / name)
                .read_text()
                .replace("@ROOT_SLOT@", str(SLOT))
                .replace("@VM_BINDING_SHA@", expected)
            )
            target = Path("/run/systemd/system") / name
            with target.open("x") as f:
                f.write(body)
            target.chmod(0o644)
        adapter.reload()
        adapter.verify_effective(GUARDIANS)
        for name in GUARDIANS:
            adapter.command("systemctl", ["--no-block", "start", name])
        actors = {}
        for _ in range(2):
            connection, _ = server.accept()
            connection.settimeout(3)
            message = json.loads(connection.recv(4096))
            pid, uid, _gid = struct.unpack(
                "3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            )
            role = message.get("role")
            if (
                uid != 0
                or role not in {"guardian", "fallback"}
                or role in connections
                or message.get("binding") != expected
            ):
                raise ValueError("wrong root VM actor")
            unit = GUARDIANS[0 if role == "guardian" else 1]
            shown = adapter.command(
                "systemctl", ["show", "--all", unit, "-p", "MainPID", "--value"]
            ).strip()
            if shown != str(pid):
                raise ValueError("actor is not exact pinned synthetic guardian unit")
            actors[role], connections[role] = pid, connection
        store.write("actors.json", actors, once=True)
        guardian_fd = os.pidfd_open(actors["guardian"])
        fallback_fd = os.pidfd_open(actors["fallback"])
        store.actors_alive = lambda: not select.select([guardian_fd, fallback_fd], [], [], 0)[0]
        for role, fd in [("guardian", owner_read), ("fallback", guardian_fd)]:
            connections[role].sendmsg(
                [json.dumps({"binding": expected, "role": role}).encode()],
                [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [fd, inhibit]))],
            )
        os.close(owner_read)
        os.close(inhibit)
        os.write(owner_write, b"LEASE\n")

        def lease_pump():
            while not lease_stop.wait(1):
                try:
                    os.write(owner_write, b"LEASE\n")
                except OSError:
                    return

        pump = threading.Thread(target=lease_pump, daemon=True)
        pump.start()
        g.wait_file(store, "ready.json", 5)
        g.wait_file(store, "fallback-ready.json", 5)
        # BOTH independent services are now armed before exposure or runtime fixture publication.
        if case == "owner-eof-only":
            phase = "retained-network-evidence-binding"
            store.write(
                "reused-network-evidence.json", {"sha256": b["reused_network_evidence"]}, once=True
            )
        else:
            network = load_network(SLOT)
            phase = "bridge-and-guards"
            setup_exposure(adapter, network)
            phase = "network-probes"
            if b["network_exercise"]:
                network.exercise(adapter)
            if case == "disconnect":
                adapter.verify_disconnect_probes()
        phase = "synthetic-runtime-publication"
        with adapter.mutation():
            store.write("runtime-publication-intent.json", {"units": list(UNITS)}, once=True)
            Path("/run/containerd").mkdir(mode=0o700)
        for unit in UNITS:
            body = (SLOT / unit).read_text().replace("@ROOT_SLOT@", str(SLOT))
            if hashlib.sha256(body.encode()).hexdigest() != b["rendered_units"][unit]:
                raise ValueError("rendered synthetic unit differs")
            target = Path("/run/systemd/system") / unit
            with adapter.mutation():
                with target.open("x") as f:
                    f.write(body)
                target.chmod(0o644)
        masks = {}
        for unit in UNITS:
            mask = Path("/etc/systemd/system") / unit
            with adapter.mutation():
                os.symlink("/dev/null", mask)
                masks[unit] = mask.lstat().st_ino
        store.write("initial-masks.json", masks, once=True)
        adapter.reload()
        with adapter.mutation():
            if store.poisoned() or store.exists("STOPPING.json") or g.remaining(store) <= 0:
                raise RuntimeError("stop/deadline before exact temporary mask handling")
            for unit, inode in masks.items():
                mask = Path("/etc/systemd/system") / unit
                if (
                    not mask.is_symlink()
                    or mask.lstat().st_ino != inode
                    or os.readlink(mask) != "/dev/null"
                ):
                    raise ValueError("changed mask; no removal")
                mask.unlink()
        adapter.reload()
        adapter.verify_effective(UNITS)
        with adapter.mutation():
            adapter.exact_units(UNITS)
            store.write("runtime-publication-complete.json", b["rendered_units"], once=True)
        # One selected immutable VM scenario; no automatic epoch retry/reset.
        allowed = {
            "disconnect",
            "owner-eof-only",
            "cancel",
            "deadline",
            "partial0",
            "partial1",
            "partial2",
            "partial3",
            "race",
            "guardian_exit",
            "fallback_exit",
            "latch_failure",
            "journal_failure",
            "status_failure",
            "command_failure",
            "competing",
        }
        if case not in allowed:
            raise ValueError("explicit reviewed VM case required")
        # Owner-channel lifetime, not persisted timestamps, controls leases.
        phase = "synthetic-start-submission"
        count = int(case[-1]) if case.startswith("partial") else (2 if case == "race" else 3)
        for unit in ("containerd.service", "docker.socket", "docker.service")[:count]:
            os.write(owner_write, b"LEASE\n")
            g.submit_start(
                store,
                b,
                unit,
                live=lambda: not select.select([guardian_fd, fallback_fd], [], [], 0)[0],
                adapter_factory=lambda s, binding: VMAdapter(g, s, binding),
                validator=validate,
            )
        if case in {"disconnect", "owner-eof-only"}:
            phase = "active-unit-proof-and-owner-cue"
            return adapter.disconnect_at_active_cue(sys.stdin)
        if case in {"partial0", "partial1", "partial2", "partial3"}:
            return 0  # finally closes owner channel; independent containment continues
        faults = {
            "latch_failure": "latch",
            "journal_failure": "journal",
            "status_failure": "inspection:docker.socket",
            "command_failure": "stop:docker.socket",
        }
        if case in faults:
            store.write("faults.json", [faults[case]])
            store.write("CANCEL.json", {"reason": "reviewed-VM-fault-case"}, once=True)
        elif case in {"guardian_exit", "fallback_exit", "competing"}:
            adapter.command(
                "systemctl", ["--no-block", "stop", GUARDIANS[1 if case == "fallback_exit" else 0]]
            )
        elif case in {"cancel", "race"}:
            store.write("CANCEL.json", {"reason": "reviewed-VM-case"}, once=True)
            if case == "race":
                try:
                    g.submit_start(
                        store,
                        b,
                        "docker.service",
                        live=store.actors_alive,
                        adapter_factory=lambda s, binding: VMAdapter(g, s, binding),
                        validator=validate,
                    )
                except RuntimeError:
                    pass  # refusal is recorded; never retry after latch
        end = time.monotonic() + 300
        while time.monotonic() < end and not store.poisoned():
            ready, _, _ = select.select([sys.stdin], [], [], 0.5)
            if ready and sys.stdin.readline().strip() != "LEASE":
                break  # cancellation/EOF: no automatic confirmation or restart
            os.write(owner_write, b"LEASE\n")
    except (Exception, SystemExit) as error:
        try:
            record_bootstrap_failure(store, phase, error)
        except (OSError, RuntimeError, ValueError) as audit_error:
            print(
                "Bootstrap failure record unavailable: " + str(audit_error),
                file=sys.stderr,
                flush=True,
            )
        raise
    finally:
        lease_stop.set()
        try:
            server.close()
            for connection in connections.values():
                connection.close()
        finally:
            # Signal EOF after closing the rendezvous, retaining its socket path.
            os.close(owner_write)
    # Independent workers continue even after bootstrap exits. No cleanup here.
    return 0


def main():
    host_gate()  # unconditional CLOSED before parsing paths, root reads or mutations
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--role", choices=["bootstrap", "guardian", "fallback", "emergency"], required=True
    )
    parser.add_argument("--root", default=str(SLOT))
    parser.add_argument("--binding")
    parser.add_argument("--source-directory")
    args = parser.parse_args()
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16777216, 16777216))
    resource.setrlimit(resource.RLIMIT_AS, (268435456, 268435456))
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(SystemExit(2)))
    signal.alarm(600 if args.role == "bootstrap" else 720)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(2)))
    signal.signal(signal.SIGHUP, lambda *_: (_ for _ in ()).throw(SystemExit(2)))
    if args.role == "bootstrap":
        return bootstrap(args.binding, args.source_directory)
    return role_main(args.root, args.binding, args.role)


if __name__ == "__main__":
    raise SystemExit(main())
