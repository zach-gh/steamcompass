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
import threading
import time
from pathlib import Path

NE1B_EXECUTION_AUTHORIZED = False
UNITS = ("docker.socket", "docker.service", "containerd.service")
GUARDIANS = ("steamcompass-fs1-guardian.service", "steamcompass-fs1-failstop.service")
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
        # No shell, stdin, runtime binary, broad kill or recovery command.
        p = subprocess.run(
            [str(path), *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=min(seconds, remaining),
            env={
                "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                "LC_ALL": "C",
                "SYSTEMD_PAGER": "cat",
                "SYSTEMD_COLORS": "0",
            },
        )
        if len(p.stdout.encode()) + len(p.stderr.encode()) > 1048576:
            raise ValueError("VM command output limit")
        if probe:
            if p.returncode not in {0, 1}:
                raise RuntimeError("VM controlled ICMP tool failed")
            return {"returncode": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
        if expect_rejection:
            if p.returncode == 0:
                raise RuntimeError("unexpected IPv6 assignment acceptance")
            return {"returncode": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
        if p.returncode:
            raise RuntimeError("VM exact command failed: " + tool)
        return p.stdout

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
            if set(data) != set(props) or data["Id"] != unit:
                raise ValueError("incomplete effective-unit observation")
            if data["FragmentPath"] != "/run/systemd/system/" + unit or data["DropInPaths"]:
                raise ValueError("inherited/changed unit configuration")
            allowed = {"sysinit.target", "basic.target", "docker.socket"}
            if any(
                set(data[key].split()) - allowed
                for key in ["Wants", "Requires", "BindsTo", "PartOf"]
            ):
                raise ValueError("unexpected inherited dependency")
            for key in ["ExecStartPre", "ExecStartPost", "ExecStop", "ExecReload"]:
                if data.get(key):
                    raise ValueError("unexpected inherited helper command")
            if unit != GUARDIANS[0] and data.get("ExecStopPost"):
                raise ValueError("unexpected inherited stop helper")
            if (
                unit != "docker.socket"
                and str(self.s.path("vm_runtime.py" if unit in GUARDIANS else "idle_fixture.py"))
                not in data["ExecStart"]
            ):
                raise ValueError("effective executable is not the pinned fixture")
            if not service and (
                data["SocketUser"] != "root"
                or data["SocketGroup"] != "root"
                or data["SocketMode"] != "0600"
                or "/run/docker.sock" not in data["Listen"]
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
        self.exact_units([unit])
        self.command("systemctl", ["--no-pager", "--no-ask-password", "--no-block", "start", unit])

    def stop(self, units):
        if "stop:" + units[0] in self.s.read("faults.json"):
            raise OSError("reviewed VM command failure injection")
        self.exact_units(units)
        self.command(
            "systemctl",
            ["--no-pager", "--no-ask-password", "--job-mode=replace", "--no-block", "stop", *units],
        )
        self.journal({"event": "exact-stop", "units": list(units)})
        return True

    def mask(self, unit):
        host_gate()
        if unit not in UNITS:
            raise ValueError("synthetic unit only")
        p = Path("/etc/systemd/system") / unit
        if os.path.lexists(p):
            return p.is_symlink() and os.readlink(p) == "/dev/null"
        os.symlink("/dev/null", p)  # create-only; foreign occupancy fails
        self.journal({"event": "remask", "unit": unit, "inode": p.lstat().st_ino})
        return True

    def reload(self):
        self.command("systemctl", ["--no-pager", "--no-ask-password", "daemon-reload"])
        return True

    def inactive(self, units):
        controller = self.g.core(self.s)
        if "inspection:" + units[0] in self.s.read("faults.json"):
            return controller.status_is_inactive("Job=\n", units[0])
        result = []
        for unit in units:
            text = self.command(
                "systemctl",
                [
                    "--no-pager",
                    "--no-ask-password",
                    "show",
                    "--all",
                    unit,
                    *sum((["-p", x] for x in sorted(controller.status_fields(unit))), []),
                ],
            )
            result.append(controller.status_is_inactive(text, unit))
        return all(result)

    def wait_inactive(self, units, seconds):
        end = min(self.g.boottime() + seconds, self.s.read("containment.json")["deadline"])
        while self.g.boottime() < end:
            if self.inactive(units):
                return True
            time.sleep(0.05)  # no start gate held through this wait
        return False

    def proof(self):
        host_gate()
        masks = all(
            (Path("/etc/systemd/system") / x).is_symlink()
            and os.readlink(Path("/etc/systemd/system") / x) == "/dev/null"
            for x in UNITS
        )
        sockets_absent = not any(
            os.path.lexists(x) for x in ["/run/docker.sock", "/run/containerd/containerd.sock"]
        )
        return masks and sockets_absent and self.inactive(UNITS)

    def record(self, value):
        self.journal({"event": "containment-result", "status": value["status"]})
        return True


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
        # No missing FD is treated as readiness. Disk latch under shared start lock;
        # exact idempotent protection continues, outcome remains failure/unproven.
        factory(store, b).latch("independent-unit-exit")
        result = g.serialized_contain(store, b, "independent-unit-exit", adapter_factory=factory)
        return 2 if result["status"] != "STOPPED_MASKED" else 0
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


def setup_exposure(adapter):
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
    if json.loads(adapter.command("ip", ["-j", "-6", "address", "show", "dev", "sc-rh-br0"]))[
        0
    ].get("addr_info"):
        raise ValueError("owned IPv6 address appeared before UP")
    snapshot("disabled")
    with adapter.mutation():
        rejection = adapter.command(
            "ip",
            ["-6", "address", "add", "2001:db8:ffff::1/128", "dev", "sc-rh-br0"],
            expect_rejection=True,
        )
    s.write("ipv6-negative-assignment.json", rejection, once=True)
    if json.loads(adapter.command("ip", ["-j", "-6", "address", "show", "dev", "sc-rh-br0"]))[
        0
    ].get("addr_info"):
        raise ValueError("negative assignment left an owned IPv6 address")
    adapter.mutate("ip", ["address", "add", "192.0.2.1/24", "dev", "sc-rh-br0"])
    adapter.mutate("ip", ["link", "set", "dev", "sc-rh-br0", "up"])
    snapshot("up")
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


def bootstrap(binding_path, source_directory):
    host_gate()
    trusted(binding_path, private=True)
    b = json.loads(Path(binding_path).read_text())
    verify_vm(b)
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
    server.listen(2)
    server.settimeout(5)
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
        setup_exposure(adapter)
        if type(b["network_exercise"]) is not bool:
            raise ValueError("explicit reviewed network exercise choice required")
        if b["network_exercise"]:
            spec = importlib.util.spec_from_file_location("vm_network", SLOT / "vm_network.py")
            network = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(network)
            network.exercise(adapter)
        with adapter.mutation():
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
        # One selected immutable VM scenario; no automatic epoch retry/reset.
        case = b["case"]
        allowed = {
            "disconnect",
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
        if case in {"disconnect", "partial0", "partial1", "partial2", "partial3"}:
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
    finally:
        lease_stop.set()
        # SIGTERM/SIGHUP/default process death also close this FD in the kernel.
        os.close(owner_write)
        server.close()
        for connection in connections.values():
            connection.close()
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
