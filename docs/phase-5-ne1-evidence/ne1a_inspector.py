"""NE-1A read-only inspector. Private BINDING is injected into a reviewed copy.

Only main() requires root/TTY; importing this module performs no inspection.
No writes, runtime invocation, namespace creation, probes or kernel transactions.
"""

import fcntl
import hashlib
import json
import os
import re
import resource
import selectors
import signal
import stat
import subprocess
import time
from pathlib import Path

BINDING = None  # private exact SSH destination/host identity never published
LIMITS = dict(
    seconds=180,
    command_seconds=3,
    commands=512,
    command_bytes=25165824,
    result_bytes=33554432,
    processes=4096,
    fds_process=256,
    fds=32768,
    namespaces=16,
    interfaces=32,
    tc_parents=32,
    bpf=256,
    policy_files=128,
    policy_file_bytes=65536,
    policy_bytes=2097152,
)
PATHS = {
    "uname": "/usr/bin/uname",
    "dpkg-query": "/usr/bin/dpkg-query",
    "systemctl": "/usr/bin/systemctl",
    "networkctl": "/usr/bin/networkctl",
    "nmcli": "/usr/bin/nmcli",
    "nsenter": "/usr/bin/nsenter",
    "ip": "/usr/sbin/ip",
    "tc": "/usr/sbin/tc",
    "nft": "/usr/sbin/nft",
    "iptables-save": "/usr/sbin/iptables-save",
    "ip6tables-save": "/usr/sbin/ip6tables-save",
    "bpftool": "/usr/sbin/bpftool",
    "ethtool": "/usr/sbin/ethtool",
    "devlink": "/usr/sbin/devlink",
}
PROPERTIES = [
    "Id",
    "LoadState",
    "ActiveState",
    "SubState",
    "FragmentPath",
    "DropInPaths",
    "ExecStart",
]


class Incomplete(Exception):
    pass


def identity(s):
    return [
        s.st_dev,
        s.st_ino,
        s.st_uid,
        s.st_gid,
        s.st_mode,
        s.st_nlink,
        s.st_size,
        s.st_mtime_ns,
        s.st_ctime_ns,
    ]


class Inspector:
    def __init__(self):
        self.end = time.monotonic() + LIMITS["seconds"]
        self.count = self.bytes = self.fd_count = self.policy_bytes = self.policy_count = 0
        self.result = {
            "operation": "NE-1A",
            "status": "INCOMPLETE",
            "missing": [],
            "commands": [],
            "dependencies": {},
            "phases": {},
            "observed_epoch": time.time(),
            "host_writes": False,
            "runtime_execution": False,
            "kernel_transaction": False,
        }
        self.handles = {}

    def missing(self, scope, reason):
        self.result["missing"].append({"scope": scope, "reason": reason})

    def check_time(self):
        if time.monotonic() >= self.end:
            raise Incomplete("180-second total limit")

    def read(self, path, bound, *, trusted=True):
        self.check_time()
        path = Path(path)
        resolved = path.resolve(strict=True)
        if trusted:
            for parent in [resolved.parent, *resolved.parent.parents]:
                s = parent.lstat()
                if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
                    raise Incomplete("untrusted file ancestry: " + str(path))
        fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            s = os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or (trusted and (s.st_uid != 0 or s.st_mode & 0o022)):
                raise Incomplete("nonregular/untrusted file: " + str(path))
            if s.st_size > bound:
                raise Incomplete("file size limit: " + str(path))
            chunks, size = [], 0
            while True:
                self.check_time()
                b = os.read(fd, min(65536, bound + 1 - size))
                if not b:
                    break
                size += len(b)
                if size > bound:
                    raise Incomplete("file read limit: " + str(path))
                chunks.append(b)
            if identity(s) != identity(os.fstat(fd)) or identity(s) != identity(resolved.stat()):
                raise Incomplete("file changed: " + str(path))
            return b"".join(chunks), {
                "path": str(path),
                "canonical": str(resolved),
                "identity": identity(s),
            }
        finally:
            os.close(fd)

    def dependency(self, name):
        path = Path(PATHS[name])
        resolved = path.resolve(strict=True)
        for p in [resolved, *resolved.parents]:
            s = p.lstat()
            if (
                s.st_uid != 0
                or s.st_mode & 0o022
                or (p != resolved and not stat.S_ISDIR(s.st_mode))
            ):
                raise Incomplete("untrusted command dependency: " + name)
        s = resolved.stat()
        if not stat.S_ISREG(s.st_mode) or not s.st_mode & 0o111:
            raise Incomplete("nonexecutable command: " + name)
        value = {"path": str(path), "canonical": str(resolved), "identity": identity(s)}
        old = self.result["dependencies"].get(name)
        if old is not None and old != value:
            raise Incomplete("command dependency changed: " + name)
        self.result["dependencies"][name] = value
        return str(resolved)

    def run(self, name, args, ns=None, *, filter_bpf=False):
        self.check_time()
        if self.count >= LIMITS["commands"]:
            raise Incomplete("512-command limit")
        self.count += 1
        executable = self.dependency(name)
        argv, inherited = [executable, *args], ()
        if ns is not None:
            self.validate_net(ns)
            argv = [self.dependency("nsenter"), "--net=/proc/self/fd/" + str(ns), *argv]
            inherited = (ns,)
        record = {"argv": argv, "namespace_inode": os.fstat(ns).st_ino if ns is not None else None}
        # Output is drained with byte/time bounds, not buffered unbounded by communicate().
        process = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=inherited,
            close_fds=True,
            env={
                "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                "LC_ALL": "C",
                "SYSTEMD_PAGER": "cat",
                "SYSTEMD_COLORS": "0",
            },
        )
        sel = selectors.DefaultSelector()
        streams = {process.stdout: bytearray(), process.stderr: bytearray()}
        for stream in streams:
            os.set_blocking(stream.fileno(), False)
            sel.register(stream, selectors.EVENT_READ)
        deadline = min(self.end, time.monotonic() + LIMITS["command_seconds"])
        failure = None
        try:
            while sel.get_map():
                if time.monotonic() >= deadline:
                    raise Incomplete("3-second command deadline: " + name)
                for key, _ in sel.select(min(0.05, max(0, deadline - time.monotonic()))):
                    data = os.read(key.fileobj.fileno(), 65536)
                    self.bytes += len(data)
                    if self.bytes > LIMITS["command_bytes"]:
                        raise Incomplete("24MiB aggregate command-output limit")
                    if data:
                        streams[key.fileobj].extend(data)
                    else:
                        sel.unregister(key.fileobj)
            process.wait(timeout=max(0.001, deadline - time.monotonic()))
        except BaseException as error:
            failure = error
        finally:
            # Only the exact read-only command child is terminated on a bound failure.
            if process.poll() is None:
                process.kill()
                process.wait(timeout=0.5)
            sel.close()
            for stream in streams:
                stream.close()
        out, err = [bytes(v).decode("utf-8", "replace") for v in streams.values()]
        if filter_bpf:
            # Never retain unrelated link contents. Unknown classifications are explicit gaps.
            try:
                parsed = json.loads(out)
                if not isinstance(parsed, list):
                    raise ValueError("link list schema")
                kept = []
                for item in parsed:
                    typ = item.get("type")
                    attach = str(item.get("attach_type", ""))
                    if typ in {"xdp", "tcx", "netfilter", "netns"} or (
                        typ == "cgroup"
                        and attach.startswith(
                            ("inet_", "sock_", "sk_", "cgroup_skb", "cgroup_sock")
                        )
                    ):
                        kept.append(item)
                    elif typ not in {
                        "tracing",
                        "perf_event",
                        "raw_tracepoint",
                        "iter",
                        "uprobe_multi",
                        "kprobe_multi",
                    }:
                        self.missing(
                            "BPF link classification",
                            "unclassified link type/attach_type: " + str(typ) + "/" + attach,
                        )
                if len(kept) > LIMITS["bpf"]:
                    raise Incomplete("256 network BPF-link record limit")
                out = json.dumps(kept)
                err = "" if not err else "[BPF stderr omitted; command failure remains incomplete]"
            except Exception as error:
                out, err = "", "[unretained BPF link output]"
                self.missing("BPF links", type(error).__name__)
        try:
            if name == "ip" and args == ["-j", "-d", "link", "show"]:
                links = json.loads(out)
                if not isinstance(links, list) or len(links) > LIMITS["interfaces"]:
                    raise Incomplete("32-interface inventory output limit")
            if name == "bpftool" and args == ["-j", "net", "show"]:

                def count_records(value):
                    if isinstance(value, list):
                        return sum(count_records(x) for x in value)
                    if isinstance(value, dict):
                        return 1 + sum(
                            count_records(x) for x in value.values() if isinstance(x, (dict, list))
                        )
                    return 0

                if count_records(json.loads(out)) > LIMITS["bpf"]:
                    raise Incomplete("256 BPF network-output record limit")
        except Exception as error:
            out = ""
            failure = error
        record.update(
            returncode=process.returncode,
            stdout=out,
            stderr=err,
            failure=type(failure).__name__ if failure else None,
        )
        self.result["commands"].append(record)
        if failure:
            raise failure
        if process.returncode:
            raise Incomplete("command failed: " + name + " exit " + str(process.returncode))
        return out

    def attempt(self, scope, fn):
        try:
            self.check_time()
            return fn()
        except Exception as error:
            self.missing(scope, type(error).__name__ + ": " + str(error))
            return None

    def kernel(self):
        release = self.run("uname", ["-r"]).strip()
        if (
            not re.fullmatch(r"[A-Za-z0-9.+_-]{1,128}", release)
            or release != BINDING["kernel_release"]
        ):
            raise Incomplete("kernel release differs from privately prefilled accepted observation")
        result = {"release": release, "files": {}, "guardian_dependencies": {}}
        self.result["phases"]["kernel"] = result
        for p, bound in [
            ("/proc/version", 4096),
            ("/proc/version_signature", 4096),
            ("/etc/os-release", 16384),
            ("/boot/config-" + release, 262144),
        ]:

            def capture(p=p, bound=bound):
                body, meta = self.read(p, bound)
                result["files"][p] = {
                    **meta,
                    "text": body.decode(),
                    "sha256": hashlib.sha256(body).hexdigest(),
                }

            self.attempt("kernel file " + p, capture)
        self.attempt(
            "kernel packages",
            lambda: self.run(
                "dpkg-query",
                [
                    "-W",
                    "-f=${Package}\t${Version}\t${db:Status-Abbrev}\n",
                    "linux-image-" + release,
                    "linux-modules-" + release,
                    "systemd",
                    "iproute2",
                    "nftables",
                ],
            ),
        )
        for p in ["/usr/bin/python3", "/usr/bin/systemctl"]:

            def capture(p=p):
                body, meta = self.read(p, 64 * 1024 * 1024)
                result["guardian_dependencies"][p] = {
                    **meta,
                    "sha256": hashlib.sha256(body).hexdigest(),
                }

            self.attempt("guardian dependency " + p, capture)

    def policies(self):
        units = ["systemd-networkd.service", "NetworkManager.service"]
        out = self.attempt(
            "manager states",
            lambda: self.run(
                "systemctl",
                [
                    "--no-pager",
                    "--no-ask-password",
                    "show",
                    "--all",
                    *units,
                    *sum((["-p", p] for p in PROPERTIES), []),
                ],
            ),
        )
        if out and "ActiveState=active" in out:
            # Per-manager activation is parsed independently; inactive never means future exclusion.
            blocks = out.strip().split("\n\n")
            for block in blocks:
                if "ActiveState=active" not in block.splitlines():
                    continue
                if "Id=systemd-networkd.service" in block.splitlines():
                    self.attempt(
                        "active networkd device metadata",
                        lambda: self.run("networkctl", ["--no-pager", "list"]),
                    )
                if "Id=NetworkManager.service" in block.splitlines():
                    self.attempt(
                        "active NetworkManager device metadata",
                        lambda: self.run(
                            "nmcli",
                            ["--terse", "--fields", "DEVICE,TYPE,STATE", "device", "status"],
                        ),
                    )
        records = []
        self.result["phases"]["manager_policies"] = records
        roots = [(f"/{prefix}/systemd/network", "systemd") for prefix in ["usr/lib", "run", "etc"]]
        roots += [
            (f"/{prefix}/NetworkManager/conf.d", "NetworkManager")
            for prefix in ["usr/lib", "run", "etc"]
        ]
        for root, manager in roots:
            folder = Path(root)
            if not folder.exists():
                records.append({"root": root, "absent": True})
                continue
            for p in sorted(self.entries(folder, 128)):
                if not p.name.endswith(
                    (".network", ".netdev", ".link") if manager == "systemd" else (".conf",)
                ):
                    continue
                self.policy_count += 1
                if self.policy_count > LIMITS["policy_files"]:
                    raise Incomplete("128 policy-file total limit")
                if p.is_symlink() and p.resolve() == Path("/dev/null"):
                    records.append({"path": str(p), "manager": manager, "mask": "/dev/null"})
                    continue
                body, meta = self.read(p, LIMITS["policy_file_bytes"])
                self.policy_bytes += len(body)
                if self.policy_bytes > LIMITS["policy_bytes"]:
                    raise Incomplete("2MiB policy aggregate limit")
                kept, section = [], ""
                for line in body.decode().splitlines():
                    clean = line.strip()
                    if clean.startswith("[") and clean.endswith("]"):
                        section = clean[1:-1]
                    elif "=" in clean and not clean.startswith(("#", ";")):
                        key, value = clean.split("=", 1)
                        if section == "Match" or key.strip() in {
                            "Name",
                            "NamePolicy",
                            "AlternativeNamesPolicy",
                            "Kind",
                            "MACAddressPolicy",
                            "ActivationPolicy",
                            "RequiredForOnline",
                            "Unmanaged",
                            "LinkLocalAddressing",
                            "IPv6AcceptRA",
                            "IPv6LinkLocalAddressGenerationMode",
                            "KeepConfiguration",
                            "Bridge",
                            "Bond",
                            "VRF",
                            "Address",
                            "ConfigureWithoutCarrier",
                            "managed",
                            "unmanaged-devices",
                            "match-device",
                            "stop-match",
                            "plugins",
                            "ignore-carrier",
                            "assume-ipv6ll-only",
                        }:
                            kept.append(
                                {"section": section, "key": key.strip(), "value": value.strip()}
                            )
                records.append(
                    {
                        **meta,
                        "manager": manager,
                        "sha256": hashlib.sha256(body).hexdigest(),
                        "policy": kept,
                    }
                )
        self.missing(
            "manager precedence",
            (
                "Reviewed roots exclude NetworkManager main config and /usr/local systemd policy. "
                "udev/custom handlers and future policies remain unknown. "
                "Inactivity is not exclusion."
            ),
        )

    def entries(self, folder, bound):
        found = []
        with os.scandir(folder) as iterator:
            for e in iterator:
                self.check_time()
                if len(found) >= bound:
                    raise Incomplete("directory entry cap: " + str(folder))
                found.append(Path(e.path))
        return found

    def validate_net(self, fd):
        s = os.fstat(fd)
        target = os.readlink("/proc/self/fd/" + str(fd))
        if (
            target != "net:[" + str(s.st_ino) + "]"
            or s.st_dev != os.stat("/proc/self/ns/net").st_dev
        ):
            raise Incomplete("namespace fs/device/inode identity")
        if fcntl.ioctl(fd, 0xB703) != 0x40000000:  # NS_GET_NSTYPE / CLONE_NEWNET
            raise Incomplete("namespace type not network")
        return s

    def pin(self, path, origin):
        before = os.lstat(path)
        if stat.S_ISLNK(before.st_mode):
            if not re.fullmatch(r"net:\[[0-9]+\]", os.readlink(path)):
                raise Incomplete("unrecognized namespace symlink")
        elif before.st_dev != os.stat("/proc/self/ns/net").st_dev:
            raise Incomplete("named reference is not nsfs")
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
        try:
            s = self.validate_net(fd)
            key = (s.st_dev, s.st_ino)
            if key in self.handles:
                self.handles[key]["origins"].append(origin)
                return
            if len(self.handles) >= LIMITS["namespaces"]:
                raise Incomplete("16 namespace limit")
            self.handles[key] = {"fd": fd, "origins": [origin]}
            fd = None
        finally:
            if fd is not None:
                os.close(fd)

    def namespaces(self):
        count = 0
        with os.scandir("/proc") as iterator:
            for e in iterator:
                if not e.name.isdecimal():
                    continue
                self.check_time()
                count += 1
                if count > LIMITS["processes"]:
                    raise Incomplete("4096 process limit")
                self.attempt(
                    "process namespace " + e.name,
                    lambda e=e: self.pin(e.path + "/ns/net", {"process": e.name}),
                )

                def scan(e=e):
                    entries = self.entries(Path(e.path) / "fd", LIMITS["fds_process"])
                    for p in entries:
                        self.fd_count += 1
                        if self.fd_count > LIMITS["fds"]:
                            raise Incomplete("32768 aggregate FD limit")
                        try:
                            target = os.readlink(p)
                            if re.fullmatch(r"net:\[[0-9]+\]", target):
                                self.pin(str(p), {"holder_process": e.name, "fd": p.name})
                        except (OSError, Incomplete) as error:
                            self.missing(
                                "FD namespace reference",
                                type(error).__name__ + " process " + e.name,
                            )

                self.attempt("FD scan process " + e.name, scan)
        for folder in ["/run/netns", "/run/docker/netns"]:
            if Path(folder).exists():
                for p in self.entries(Path(folder), 32):
                    self.attempt(
                        "named namespace " + str(p), lambda p=p: self.pin(str(p), {"named": str(p)})
                    )
        # Only nsfs rows, no unrelated mount path capture. Never follow mount targets.
        body, _ = self.read("/proc/self/mountinfo", 2 * 1024 * 1024, trusted=False)
        rows = [line for line in body.decode().splitlines() if " - nsfs " in line]
        if len(rows) > 256:
            raise Incomplete("256 nsfs mount-metadata limit")
        self.result["phases"]["namespace_inventory"] = {
            "processes": count,
            "fd_links_read": self.fd_count,
            "nsfs_mount_rows": rows,
            "namespaces": [
                {"device_inode": list(k), "origins": v["origins"]} for k, v in self.handles.items()
            ],
        }
        for line in rows:
            target = line.split()[4]
            if not target.startswith(("/run/netns/", "/run/docker/netns/")):
                self.missing(
                    "processless namespace mount",
                    "nsfs reference outside the two reviewed direct roots; not followed",
                )
        self.missing(
            "namespace coverage",
            (
                "Socket-only/kernel-held and transient namespaces without accessible handles "
                "remain unqualified."
            ),
        )

    def network(self):
        output = self.result["phases"]["network"] = []
        for key, value in self.handles.items():
            fd = value["fd"]
            record = {"device_inode": list(key), "interfaces": [], "hardware": []}
            output.append(record)
            raw = self.attempt(
                "namespace link inventory",
                lambda fd=fd: self.run("ip", ["-j", "-d", "link", "show"], fd),
            )
            if raw is None:
                continue
            links = json.loads(raw)
            if not isinstance(links, list) or len(links) > LIMITS["interfaces"]:
                raise Incomplete("32 interfaces per namespace limit")
            for name, args in [
                ("ip", ["-j", "-4", "route", "show", "table", "all"]),
                ("ip", ["-j", "-6", "route", "show", "table", "all"]),
                ("ip", ["-j", "-4", "rule", "show"]),
                ("ip", ["-j", "-6", "rule", "show"]),
                ("ip", ["-j", "address", "show"]),
                ("nft", ["-j", "-a", "list", "ruleset"]),
                ("iptables-save", []),
                ("ip6tables-save", []),
            ]:
                self.attempt(
                    "namespace routing/firewall " + name,
                    lambda name=name, args=args, fd=fd: self.run(name, args, fd),
                )
            self.attempt("BPF network attachments", lambda fd=fd: self.bpf_net(fd))
            for link in links:
                iface = link.get("ifname")
                if not isinstance(iface, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,15}", iface):
                    self.missing("interface identity", "unexpected interface-name serialization")
                    continue
                record["interfaces"].append({"name": iface, "ifindex": link.get("ifindex")})
                q = self.attempt(
                    "TC qdisc " + iface,
                    lambda iface=iface, fd=fd: self.run(
                        "tc", ["-j", "-d", "qdisc", "show", "dev", iface], fd
                    ),
                )
                parents = set()
                if q is not None:
                    for item in json.loads(q):
                        for field in ["handle", "parent"]:
                            parent = item.get(field, "")
                            if re.fullmatch(
                                r"[0-9a-fA-F]{1,8}:[0-9a-fA-F]{0,8}", parent
                            ) and parent not in {"0:", "ffff:"}:
                                parents.add(parent)
                if len(parents) > LIMITS["tc_parents"]:
                    raise Incomplete("32 TC parents per interface limit")
                for suffix in [["ingress"], ["egress"], *[["parent", p] for p in sorted(parents)]]:
                    self.attempt(
                        "TC filters " + iface + " " + " ".join(suffix),
                        lambda suffix=suffix, iface=iface, fd=fd: self.run(
                            "tc", ["-j", "-d", "filter", "show", "dev", iface, *suffix], fd
                        ),
                    )
                if key == (
                    os.stat("/proc/self/ns/net").st_dev,
                    os.stat("/proc/self/ns/net").st_ino,
                ):
                    self.attempt(
                        "hardware offload " + iface,
                        lambda iface=iface, link=link, record=record: self.hardware(
                            iface, link, record
                        ),
                    )
                elif (
                    not link.get("linkinfo", {}).get("info_kind")
                    and link.get("link_type") != "loopback"
                ):
                    self.missing(
                        "nonhost hardware mapping",
                        "hardware identity/sysfs view unverified for namespace interface " + iface,
                    )
        self.attempt(
            "BPF link metadata",
            lambda: self.run("bpftool", ["-j", "link", "show"], filter_bpf=True),
        )
        self.missing(
            "TC/BPF/offload interpretation",
            (
                "Class descendants not listed by qdisc and unknown expressions need review. "
                "External switch/VF/hypervisor paths and races remain unknown; no packet proof."
            ),
        )

    def bpf_net(self, fd):
        out = self.run("bpftool", ["-j", "net", "show"], fd)
        value = json.loads(out)

        def records(x):
            if isinstance(x, list):
                return sum(records(i) for i in x)
            if isinstance(x, dict):
                return 1 + sum(records(v) for v in x.values() if isinstance(v, (dict, list)))
            return 0

        if records(value) > LIMITS["bpf"]:
            raise Incomplete("256 BPF network attachment record limit")
        return value

    def hardware(self, iface, link, record):
        base = Path("/sys/class/net") / iface
        if not (base / "device").exists():
            if (
                not link.get("linkinfo", {}).get("info_kind")
                and link.get("link_type") != "loopback"
            ):
                self.missing("hardware mapping", "no exact device mapping for " + iface)
            return
        observed, _ = self.read(base / "ifindex", 64)
        if int(observed) != link["ifindex"]:
            raise Incomplete("interface/sysfs race")
        device = (base / "device").resolve(strict=True)
        record["hardware"].append({"interface": iface, "device": str(device)})
        self.attempt("hardware features " + iface, lambda: self.run("ethtool", ["-k", iface]))
        switch = base / "phys_switch_id"
        if switch.exists():

            def eswitch():
                data, _ = self.read(switch, 128)
                if data.strip():
                    pci = device.name
                    if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", pci):
                        raise Incomplete("switch device is not an exact mapped PCI device")
                    self.run("devlink", ["-j", "dev", "eswitch", "show", "pci/" + pci])

            self.attempt("switchdev identity " + iface, eswitch)

    def main(self):
        if os.getuid() != 0 or os.geteuid() != 0 or not os.isatty(0) or BINDING is None:
            raise Incomplete("reviewed private root TTY binding required")
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
        signal.signal(
            signal.SIGALRM, lambda *_: (_ for _ in ()).throw(Incomplete("180-second alarm"))
        )
        signal.alarm(180)
        for label, fn in [
            ("kernel", self.kernel),
            ("manager policy", self.policies),
            ("namespace inventory", self.namespaces),
            ("network attachments", self.network),
        ]:
            self.attempt(label, fn)
        self.result.update(
            status="INCOMPLETE" if self.result["missing"] else "OBSERVED_WITHIN_SCOPE",
            command_count=self.count,
            command_bytes=self.bytes,
            finished_epoch=time.time(),
        )
        return self.result


def entry():
    inspector = Inspector()
    try:
        result = inspector.main()
    except BaseException as error:
        inspector.missing("inspection", type(error).__name__ + ": " + str(error))
        result = inspector.result
    finally:
        for value in inspector.handles.values():
            os.close(value["fd"])
    data = json.dumps(result)
    if len(data.encode()) > LIMITS["result_bytes"]:
        data = json.dumps(
            {
                "operation": "NE-1A",
                "status": "INCOMPLETE",
                "missing": ["32MiB result limit"],
                "partial_capture_preserved": False,
            }
        )
    print("NE1A_BEGIN")
    print(data)
    print("NE1A_END")
    # INCOMPLETE is an expected inspection outcome; result, not shell rc, controls evidence.
    return 0 if result.get("status") in {"INCOMPLETE", "OBSERVED_WITHIN_SCOPE"} else 2


if __name__ == "__main__":
    raise SystemExit(entry())
