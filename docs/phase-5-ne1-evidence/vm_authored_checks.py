"""VM adapter/protocol authored checks. NO root, systemd or network invocation."""

import copy
import importlib.util
import json
import os
from contextlib import nullcontext
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    assert os.geteuid() != 0
    root = Path(__file__).parent
    vm = load("vm", root / "vm_runtime.py")
    idle = load("idle", root / "idle_fixture.py")
    g = load("g", root.parent / "phase-5-first-start-review/guardian_integration.py")
    c = load("c", root.parent / "phase-5-first-start-review/stop_controller.py")
    cases = {}
    for label, function in [("VM_CLI", vm.main), ("idle_fixture", idle.main)]:
        with patch.object(vm.Path, "read_text", side_effect=AssertionError("host read")):
            try:
                function()
            except RuntimeError:
                pass
            else:
                raise AssertionError("native entry open")
        cases[label + "_closed_before_any_host_read"] = "PASS"

    class Store:
        def __init__(self):
            self.values = {"faults.json": []}
            self.root = Path("/AUTHORED")
            self.expected_binding = "a" * 64
            self.inhibit = None

        def read(self, key):
            if key not in self.values:
                raise FileNotFoundError(key)
            return self.values[key]

        def write(self, key, value, **kwargs):
            self.values[key] = value

        def exists(self, key):
            return key in self.values

        def path(self, key):
            return Path("/AUTHORED") / key

        def lock(self, leaf, seconds):
            assert leaf in {"gate.lock", "contain.lock"} and seconds > 0
            return nullcontext()

    class Protocol:
        def core(self, _):
            return c

    class Authored(vm.VMAdapter):
        def __init__(self):
            super().__init__(
                Protocol(), Store(), {"rendered_units": {unit: "a" * 64 for unit in vm.UNITS}}
            )
            self.calls = []
            self.s.write("runtime-publication-baseline.json", {"absent": list(vm.UNITS)})
            self.s.write("runtime-publication-intent.json", {"units": list(vm.UNITS)})
            self.s.write("runtime-publication-complete.json", self.b["rendered_units"])

        def command(self, tool, args, **kwargs):
            self.calls.append((tool, args))
            if args[0] == "--no-pager" and "show" in args:
                unit = args[args.index("--all") + 1]
                fields = dict(
                    Id=unit,
                    LoadState="masked",
                    ActiveState="inactive",
                    SubState="dead",
                    ControlPID="0",
                    Job="",
                    ControlGroup="",
                )
                if unit.endswith(".service"):
                    fields["MainPID"] = "0"
                return "".join(k + "=" + v + "\n" for k, v in fields.items())
            return ""

        def exact_units(self, units):
            assert all(x in vm.UNITS for x in units)

        def journal(self, value):
            self.calls.append(("journal", value))

        def latch(self, reason):
            return True

        def begin_containment(self, seconds):
            return True

        def wait_inactive(self, units, seconds):
            return self.inactive(units)

        def mask(self, unit):
            self.calls.append(("mask", unit))
            return True

        def reload(self):
            self.calls.append(("reload", []))
            return True

        def proof(self):
            return True

        def control_socket_state(self):
            return {"retained_path": True, "kernel_references": 0, "listening": False}

    for fault in ["inspection:docker.socket", "stop:docker.socket"]:
        adapter = Authored()
        adapter.s.values["faults.json"] = [fault]
        result = c.contain(adapter, "AUTHORED")
        assert result["status"] == "FAILED_CONTAINMENT_REVIEW"
        assert any(
            call[0] == "systemctl" and call[1][-1] == "containerd.service" and "stop" in call[1]
            for call in adapter.calls
        )
        assert len([x for x in adapter.calls if x[0] == "mask"]) == 3
        cases["VM_adapter_remaining_containment_after_" + fault] = "PASS"
    adapter = Authored()
    assert adapter.inactive(vm.UNITS)
    assert len(adapter.calls) == 3
    assert all("--all" in args for _, args in adapter.calls)
    cases["VM_adapter_uses_same_strict_status_parser"] = "PASS"

    for substate, listening, passes in (
        ("listening", True, True),
        ("running", True, True),
        ("deferred", True, False),
        ("running", False, False),
    ):
        active_adapter = Authored()

        def active_show(tool, args, socket_substate=substate):
            assert tool == "systemctl" and args[:2] == ["show", "--all"]
            unit = args[2]
            fields = {
                "Id": unit,
                "LoadState": "loaded",
                "ActiveState": "active",
                "ControlPID": "0",
                "Job": "",
                "SubState": socket_substate,
            }
            if unit.endswith(".service"):
                fields.update(
                    SubState="running", MainPID="42", ControlGroup="/system.slice/" + unit
                )
            return "".join(f"{key}={value}\n" for key, value in fields.items())

        active_adapter.command = active_show
        socket_info = SimpleNamespace(st_mode=vm.stat.S_IFSOCK | 0o600, st_uid=0, st_ino=10)
        kernel_state = {"listening": listening, "kernel_references": 1}
        with (
            patch.object(vm, "path_info", return_value=socket_info),
            patch.object(vm, "unix_socket_state", return_value=kernel_state),
        ):
            snapshot = active_adapter.active_disconnect_snapshot()
        assert (snapshot is not None) == passes
        if passes:
            assert snapshot["units"]["docker.socket"]["SubState"] == substate
            assert set(snapshot["sockets"]) == {str(path) for path in vm.RUNTIME_SOCKETS}
            assert not active_adapter.s.exists("active-proof-latest-rejection.json")
        else:
            rejection = active_adapter.s.read("active-proof-latest-rejection.json")
            if substate == "deferred":
                assert (
                    rejection["subject"] == "docker.socket"
                    and rejection["observed"]["SubState"] == "deferred"
                )
            else:
                assert rejection["reason"] == "stable kernel listener unproven"
                assert rejection["observed"] == kernel_state
    cases["active_socket_substates_require_exact_kernel_listeners_and_record_rejection"] = "PASS"

    for case, evidence, passes in (
        ("owner-eof-only", None, False),
        ("owner-eof-only", {"sha256": "b" * 64}, False),
        ("owner-eof-only", {"sha256": "a" * 64}, True),
        ("disconnect", {"sha256": "a" * 64}, False),
    ):
        store = Store()
        if evidence:
            store.write("reused-network-evidence.json", evidence)
        focused = vm.VMAdapter(
            SimpleNamespace(remaining=lambda _: 40),
            store,
            {"case": case, "reused_network_evidence": "a" * 64},
        )
        store.poisoned = lambda: False
        focused.active_disconnect_snapshot = lambda: {"units": "authored", "sockets": "authored"}
        console = SimpleNamespace(fileno=lambda: 9)
        settings = [0, 0, 0, vm.termios.ICANON, 0, 0, [b"\x04"] * 32]
        with (
            patch.object(vm.termios, "tcgetattr", return_value=settings),
            patch.object(vm.select, "select", return_value=([9], [], [])),
            patch.object(vm.os, "read", return_value=b""),
            patch("builtins.print") as cue,
        ):
            try:
                status = focused.disconnect_at_active_cue(console)
            except (FileNotFoundError, ValueError):
                assert not passes
                cue.assert_not_called()
            else:
                assert passes and status == 0
                cue.assert_called_once_with(vm.DISCONNECT_CUE, flush=True)
                assert store.read("disconnect-input.json") == {"event": "owner-console-eof"}
    cases["owner_eof_only_requires_bound_receipt_and_preserves_integrated_probe_gate"] = "PASS"

    effective = Authored()

    def command_record(argv):
        return "{ path=/usr/bin/python3 ; argv[]=" + " ".join(argv) + " ; ignore_errors=no ; }"

    def effective_show(tool, args, **kwargs):
        unit = args[2]
        keys = args[4::2]
        data = {key: "" for key in keys}
        data.update(Id=unit, FragmentPath="/run/systemd/system/" + unit)
        dependencies = ["sysinit.target", "system.slice"]
        if unit == "docker.socket":
            dependencies.append("-.mount")
        if unit == "docker.service":
            dependencies.append("docker.socket")
        data["Requires"] = " ".join(dependencies)
        python = ["/usr/bin/python3", "-I", "-S", "-B"]
        if unit in vm.GUARDIANS:
            role = "guardian" if unit == vm.GUARDIANS[0] else "fallback"
            suffix = ["--root", "/AUTHORED", "--binding", "a" * 64]
            argv = [*python, "/AUTHORED/vm_runtime.py", "--role"]
            data["ExecStart"] = command_record([*argv, role, *suffix])
            if role == "guardian":
                data["ExecStopPost"] = command_record([*argv, "emergency", *suffix])
        elif unit.endswith(".service"):
            data["ExecStart"] = command_record(
                [*python, "/AUTHORED/idle_fixture.py", unit.split(".")[0]]
            )
        else:
            data.update(
                Listen="/run/docker.sock (Stream)",
                SocketUser="root",
                SocketGroup="root",
                SocketMode="0600",
            )
        return "".join(key + "=" + value + "\n" for key, value in data.items())

    effective.command = effective_show
    effective.verify_effective(vm.UNITS)
    assert len([x for x in effective.s.values if x.startswith("effective-")]) == 3
    effective.command = lambda *args, **kwargs: effective_show(*args, **kwargs) + "Id=duplicate\n"
    try:
        effective.verify_effective(["docker.socket"])
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate effective field accepted")
    cases["effective_service_socket_schemas_and_inherited_override_refusal_authored"] = "PASS"
    audit = (
        json.loads(Path(os.environ["NE1B_RETAINED_AUDIT"]).read_text())
        if "NE1B_RETAINED_AUDIT" in os.environ
        else None
    )
    missing_on_259 = {
        vm.GUARDIANS[0]: {"ExecReload", "ExecStartPost", "ExecStartPre", "ExecStop"},
        vm.GUARDIANS[1]: {
            "ExecReload",
            "ExecStartPost",
            "ExecStartPre",
            "ExecStop",
            "ExecStopPost",
        },
    }
    if audit is not None:
        assert {
            unit: set(values["missing_properties"]) for unit, values in audit["guardians"].items()
        } == missing_on_259

    def show_259(tool, args, **kwargs):
        missing = missing_on_259[args[2]]
        return "\n".join(
            row
            for row in effective_show(tool, args, **kwargs).splitlines()
            if row.partition("=")[0] not in missing
        )

    effective.command = show_259
    effective.verify_effective(vm.GUARDIANS)
    cases[
        "systemd_259_omission_replay_with_retained_receipt"
        if audit is not None
        else "systemd_259_omission_authored"
    ] = "PASS"
    for transform in (
        lambda text: "\n".join(
            row for row in text.splitlines() if not row.startswith("ExecStart=")
        ),
        lambda text: "\n".join(
            row for row in text.splitlines() if not row.startswith("ExecStopPost=")
        ),
        lambda text: "\n".join(
            row for row in text.splitlines() if not row.startswith("FragmentPath=")
        ),
        lambda text: text.replace("--role emergency", "--role fallback"),
        lambda text: text.replace("path=/usr/bin/python3", "path=/bin/sh"),
        lambda text: text + "\nExecReload={ path=/bin/sh ; argv[]=/bin/sh ; ignore_errors=no ; }",
    ):
        effective.command = lambda *args, transform=transform, **kwargs: transform(
            show_259(*args, **kwargs)
        )
        try:
            effective.verify_effective([vm.GUARDIANS[0]])
        except ValueError:
            pass
        else:
            raise AssertionError("incomplete or changed effective command accepted")
    cases["missing_required_fields_and_changed_commands_fail_closed"] = "PASS"
    adapter.submit("docker.service")
    assert adapter.calls[-1][1][-3:] == ["--no-block", "start", "docker.service"]
    cases["VM_submission_exact_nonblocking_argv_authored_adapter"] = "PASS"

    class Publication(Authored):
        proof = vm.VMAdapter.proof

        def __init__(self, phase):
            super().__init__()
            self.present = set(vm.UNITS)
            self.masked = set()
            self.runtime_socket = False
            self.control_live = False
            if phase in {"never", "partial", "unknown"}:
                self.s.values.pop("runtime-publication-complete.json")
            if phase == "never":
                self.s.values.pop("runtime-publication-intent.json")
                self.present.clear()
            if phase == "partial":
                self.present = {"docker.socket"}
            if phase == "unknown":
                self.s.values.pop("runtime-publication-baseline.json")
                self.present.clear()

        def exact_units(self, units):
            if not set(units) <= self.present:
                raise FileNotFoundError("fixture absent")

        def exact_loaded_fragment(self, unit):
            return unit in self.present

        def runtime_files_absent(self):
            return not self.present

        def runtime_sockets_absent(self):
            return not self.runtime_socket

        def runtime_masks_valid(self):
            return set(vm.UNITS) == self.masked

        def mask(self, unit):
            self.masked.add(unit)
            return super().mask(unit)

        def control_socket_state(self):
            return {
                "retained_path": True,
                "kernel_references": int(self.control_live),
                "listening": self.control_live,
            }

    for phase, expected, stops, success in (
        ("never", "never-published", [], True),
        ("published", "published", [list(vm.UNITS[:2]), [vm.UNITS[2]]], True),
        ("partial", "partial-or-unknown", [["docker.socket"]], False),
        ("unknown", "partial-or-unknown", [], False),
    ):
        backend = Publication(phase)
        with patch.object(vm, "host_gate"):
            result = c.contain(backend, "AUTHORED")
        assert result["runtime_publication"] == expected
        assert (result["status"] == "STOPPED_MASKED") == success
        assert result["control_socket"] == {
            "retained_path": True,
            "kernel_references": 0,
            "listening": False,
        }
        assert [
            row[1]["units"]
            for row in backend.calls
            if row[0] == "journal" and row[1]["event"] == "exact-stop"
        ] == stops
        assert backend.runtime_masks_valid()
        cases["publication_" + phase + "_containment"] = "PASS"

    for suspect in ("runtime_socket", "control_live"):
        backend = Publication("never")
        setattr(backend, suspect, True)
        with patch.object(vm, "host_gate"):
            result = c.contain(backend, "AUTHORED")
        assert result["status"] == "FAILED_CONTAINMENT_REVIEW"
        assert result["runtime_publication"] == (
            "partial-or-unknown" if suspect == "runtime_socket" else "never-published"
        )
        assert result["control_socket"]["listening"] == (suspect == "control_live")
    cases["runtime_socket_blocks_proof_and_control_socket_is_separate"] = "PASS"
    for old, changed in (
        ("LoadState=masked", "LoadState=loaded"),
        ("ActiveState=inactive", "ActiveState=active"),
        ("ControlGroup=", "ControlGroup=/system.slice/docker.service"),
    ):
        backend = Publication("never")
        normal_status = backend.command
        backend.command = (
            lambda *args, normal_status=normal_status, old=old, changed=changed, **kwargs: (
                normal_status(*args, **kwargs).replace(old, changed)
            )
        )
        with patch.object(vm, "host_gate"):
            result = c.contain(backend, "AUTHORED")
        assert result["status"] == "FAILED_CONTAINMENT_REVIEW"
        assert "unproven_final_state" in result["errors"]
    cases["never_published_requires_masked_inactive_units_with_no_cgroups"] = "PASS"

    for drift in (
        None,
        "unknown-publication",
        "active-unit",
        "missing-mask",
        "runtime-socket",
        "control-socket",
    ):
        backend = Publication("never")
        backend.b["limits"] = {"lock": 4}
        backend.masked.update(vm.UNITS)
        backend.s.write("STOPPING.json", {"reason": "owner_disconnect"})
        previous = {
            "status": "STOPPED_MASKED",
            "errors": [],
            "runtime_publication": "never-published",
        }
        backend.s.write("terminal.json", copy.deepcopy(previous))
        if drift == "unknown-publication":
            backend.s.values.pop("runtime-publication-baseline.json")
        if drift == "active-unit":
            normal_status = backend.command
            backend.command = lambda *args, normal_status=normal_status, **kwargs: normal_status(
                *args, **kwargs
            ).replace("ActiveState=inactive", "ActiveState=active")
        if drift == "missing-mask":
            backend.masked.remove("docker.socket")
        if drift == "runtime-socket":
            backend.runtime_socket = True
        if drift == "control-socket":
            backend.control_live = True
        with patch.object(vm, "host_gate"):
            status = backend.emergency_containment(None)
        assert status == (0 if drift is None else 2)
        assert backend.s.read("emergency-reproof.json")["verified"] is (drift is None)
        assert backend.s.inhibit is None and backend.s.read("terminal.json") == previous
        assert all(call[0] == "systemctl" and "show" in call[1] for call in backend.calls)
    cases["fresh_emergency_reproves_completed_only_and_rejects_ambiguous_or_open_runtime"] = "PASS"

    backend = Publication("never")
    backend.b["limits"] = {"lock": 4}
    backend.g = g
    backend.s.poison = lambda: g.Store.poison(backend.s)
    backend.s.write("events.json", [])
    backend.masked.update(vm.UNITS)
    with patch.object(vm, "host_gate"), patch.object(g, "core", return_value=c):
        assert backend.emergency_containment(lambda *_: backend) == 2
    assert backend.s.read("terminal.json")["status"] == "FAILED_CONTAINMENT_REVIEW"
    assert "latch:RuntimeError" in backend.s.read("terminal.json")["errors"]
    assert not backend.s.read("emergency-reproof.json")["verified"]
    cases["fresh_emergency_without_completed_containment_still_fails"] = "PASS"

    store = Store()
    argv = ["/AUTHORING/ip", "route", "show"]
    command = vm.VMAdapter(
        g, store, {"dependencies": {vm.TOOLS["ip"]: {"canonical": argv[0], "sha256": "bound"}}}
    )
    responses = [
        CompletedProcess(argv, 0, b"[]", b""),
        CompletedProcess(argv, 2, b"", b"Nexthop has invalid gateway"),
        TimeoutExpired(argv, 3, stderr=b"partial diagnostic"),
        CompletedProcess(argv, 0, b"[]", b"x" * (vm.COMMAND_STDERR_BYTES + 1)),
    ]
    with (
        patch.object(vm, "host_gate"),
        patch.object(vm, "trusted"),
        patch.object(vm, "digest", return_value="bound"),
        patch.object(vm.subprocess, "run", side_effect=responses),
    ):
        assert command.command("ip", argv[1:]) == "[]"
        for error in (RuntimeError, TimeoutExpired):
            try:
                command.command("ip", argv[1:])
            except error:
                pass
            else:
                raise AssertionError("failed command accepted")
        assert command.command("ip", argv[1:]) == "[]"
    details = [value for key, value in store.values.items() if key.startswith("command-")]
    assert [(row["returncode"], row["stderr"]) for row in details[:3]] == [
        (0, ""),
        (2, "Nexthop has invalid gateway"),
        (None, "partial diagnostic"),
    ]
    assert details[2]["error"] == "TimeoutExpired"
    assert details[3]["stderr_truncated"] and len(details[3]["stderr"]) == vm.COMMAND_STDERR_BYTES
    assert all(
        row["argv"] == argv and row["started_monotonic_ns"] <= row["finished_monotonic_ns"]
        for row in details
    )
    cases["exact_command_exit_stderr_timeout_and_truncation_are_audited"] = "PASS"

    with TemporaryDirectory() as path:
        inventory = Path(path) / "unix"
        header = "Num RefCount Protocol Flags Type St Inode Path\n"
        name = Path("/AUTHORED/control.sock")
        foreign = "1234: 00000002 00000000 00010000 0005 01 575 /AUTHORED/control.sock.other\n"
        inventory.write_text(header + foreign)
        assert vm.unix_socket_state(name, inventory) == {"kernel_references": 0, "listening": False}
        inventory.write_text(
            header
            + foreign
            + "1235: 00000002 00000000 00010000 0005 01 576 /AUTHORED/control.sock\n"
        )
        assert vm.unix_socket_state(name, inventory) == {"kernel_references": 1, "listening": True}
    cases["unix_inventory_uses_exact_socket_path_and_listener_flag"] = "PASS"
    assert g.HOST_ENTRY_ENABLED is False and c.HOST_EXECUTION_ENABLED is False
    cases["production_entries_unchanged_closed"] = "PASS"
    binding = json.loads((root / "VM-binding.UNAPPROVED.json").read_text())
    assert binding["production_activation"] is False
    assert set(binding["dependencies"]) == {*vm.TOOLS.values(), "/usr/bin/python3"}
    assert set(binding["code"]) == set(vm.SOURCE_NAMES)
    assert all(binding["VM"][x] is None for x in ["machine_id", "boot_id", "kernel_release"])
    assert all(v is None for v in binding["code"].values())
    cases["invalid_placeholder_VM_binding_has_no_authority"] = "PASS"
    assert (root / "vm_guard.nft").read_text() == (
        root.parent / "phase-5-first-start-review/firewall.AUTHORED.nft"
    ).read_text().replace('"docker0"', '"sc-rh-br0"')
    cases["VM_guard_exactly_two_owned_name_substitutions_only"] = "PASS"
    network = load("vm_network", root / "vm_network.py")

    class UnreachableFixture:
        def __init__(self, drift):
            self.s = Store()
            self.calls = []
            self.drift = drift

        def mutation(self):
            return nullcontext()

        def mutate(self, tool, args):
            self.calls.append((tool, args))

        def command(self, tool, args):
            if "route" in args:
                assert (
                    "ip",
                    ["-n", "sc-rh-ingress", "link", "set", "sc-rh-n1", "up"],
                ) in self.calls
                route = {"dst": "198.18.0.1", "dev": "sc-rh-n1", "prefsrc": "198.18.0.2"}
                if self.drift == "gateway":
                    route["gateway"] = "198.18.0.3"
                return json.dumps([route])
            interface = args[-1]
            flags = ["UP"] if self.drift == "carrier" else ["UP", "LOWER_UP"]
            return json.dumps(
                [{"ifname": interface, "address": "02:00:00:00:00:01", "flags": flags}]
            )

    for drift in ("carrier", "gateway"):
        fixture = UnreachableFixture(drift)
        with (
            patch.object(network.os.path, "lexists", return_value=False),
            patch.object(network, "verify_bridge_ipv6"),
            patch.object(network.Path, "write_text"),
            patch.object(network.Path, "read_text", side_effect=["0", "1"] * 2),
        ):
            try:
                network.prepare_probe_network(fixture)
            except ValueError as error:
                assert (
                    str(error) == "ingress peer or on-link gateway unproven before dependent route"
                )
            else:
                raise AssertionError("unproven gateway accepted")
        assert fixture.s.exists("ingress-gateway-before-route.json")
        assert all("route" not in args for _, args in fixture.calls)
    cases["unproven_ingress_carrier_or_gateway_blocks_route_add"] = "PASS"

    tables = {}
    for family, table in network.GUARD_TABLES:
        objects = [{"table": {"family": family, "name": table, "handle": 1}}]
        parent = {"family": family, "table": table}
        objects.append(
            {
                "set": parent
                | {"name": "owned_bridges", "type": "ifname", "handle": 2, "elem": ["sc-rh-br0"]}
            }
        )
        if family == "inet":
            objects.append(
                {
                    "set": parent
                    | {
                        "name": "owned_v4",
                        "type": "ipv4_addr",
                        "handle": 3,
                        "flags": ["interval"],
                        "elem": [
                            {"prefix": {"addr": p.split("/")[0], "len": int(p.split("/")[1])}}
                            for p in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
                        ],
                    }
                }
            )
        for hook, (priority, entries) in network.guard_layout(family).items():
            name = hook + "_guard"
            objects.append(
                {
                    "chain": parent
                    | dict(
                        name=name,
                        type="filter",
                        hook=hook,
                        prio=priority,
                        policy="accept",
                        handle=len(objects) + 1,
                    )
                }
            )
            for label, expressions in entries:
                objects.append(
                    {
                        "rule": parent
                        | {
                            "chain": name,
                            "comment": "SC-FS1-v2-" + label,
                            "handle": len(objects) + 1,
                            "expr": [
                                *copy.deepcopy(expressions),
                                {"counter": {"packets": 0, "bytes": 0}},
                                {"drop": None},
                            ],
                        }
                    }
                )
        tables[family] = {"nftables": objects}

    guard_text = (root / "vm_guard.nft").read_text()
    assert [
        row.split('comment "')[-1][:-1]
        for row in guard_text.splitlines()
        if row.startswith("add rule ")
    ] == [
        item["rule"]["comment"]
        for data in tables.values()
        for item in data["nftables"]
        if "rule" in item
    ]

    class PreExposure(Authored):
        def __init__(self, fault=None):
            super().__init__()
            self.fault = fault

        def mutate(self, tool, args):
            self.calls.append((tool, args))
            if args[:2] == ["link", "add"]:
                assert self.s.exists("guards-before-bridge.json")
                raise StopIteration("authored bridge boundary only")

        def command(self, tool, args, **kwargs):
            self.calls.append((tool, args))
            if args[-2:] == ["list", "ruleset"]:
                return '{"nftables":[]}'
            if tool == "ip":
                return '[{"ifname":"lo"}]'
            family = args[-2]
            data = copy.deepcopy(tables[family])
            if family == "bridge" and self.fault == "read":
                raise RuntimeError("authored read failure")
            if family == "bridge" and self.fault == "verdict":
                data["nftables"][-1]["rule"]["expr"][-1] = {"accept": None}
            if family == "inet" and self.fault == "set":
                data["nftables"][2]["set"]["elem"].pop()
            if family == "inet" and self.fault == "priority":
                data["nftables"][3]["chain"]["prio"] = -320
            if family == "bridge" and self.fault == "counter":
                data["nftables"][-1]["rule"]["expr"][-2]["counter"]["packets"] = 1
            return json.dumps(data)

    adapter = PreExposure()
    try:
        vm.setup_exposure(adapter, network)
    except StopIteration:
        pass
    else:
        raise AssertionError("authored bridge boundary was not reached")
    assert adapter.calls[-1][1][:2] == ["link", "add"]
    for fault in ("read", "verdict", "set", "priority", "counter"):
        adapter = PreExposure(fault)
        try:
            vm.setup_exposure(adapter, network)
        except (ValueError, RuntimeError):
            pass
        else:
            raise AssertionError("failed or changed guard readback accepted")
        assert not adapter.s.exists("guards-before-bridge.json")
        assert all(args[:2] != ["link", "add"] for _, args in adapter.calls)
    cases["guard_read_error_verdict_set_priority_or_counter_mismatch_blocks_bridge_creation"] = (
        "PASS"
    )

    if "NE1B_RETAINED_GUARD_AUDIT" in os.environ:
        receipt = json.loads(Path(os.environ["NE1B_RETAINED_GUARD_AUDIT"]).read_bytes())
        installed = {
            family: receipt["current_guard_tables"][family]["content"]
            for family, _ in network.GUARD_TABLES
        }

        class CapturedExposure(PreExposure):
            def command(self, tool, args, **kwargs):
                if tool == "nft" and args[:3] == ["-j", "-a", "list"] and args[3] == "table":
                    self.calls.append((tool, args))
                    data = copy.deepcopy(installed[args[-2]])
                    if args[-2] == "inet" and self.fault:
                        for row in data["nftables"]:
                            rule = row.get("rule", {})
                            if rule.get("comment") == "SC-FS1-v2-input-original-v4":
                                key = rule["expr"][1]["match"]["left"]["ct"]
                                key.update(self.fault)
                                break
                        else:
                            raise AssertionError("captured expression missing")
                    return json.dumps(data)
                return super().command(tool, args, **kwargs)

        adapter = CapturedExposure()
        try:
            vm.setup_exposure(adapter, network)
        except StopIteration:
            assert adapter.s.read("guards-before-bridge.json") == list(installed.values())
        else:
            raise AssertionError("captured readbacks did not reach the authored bridge boundary")
        for changed in ({"dir": "reply"}, {"key": "ip6 daddr"}, {"key": "ip saddr"}):
            adapter = CapturedExposure(changed)
            try:
                vm.setup_exposure(adapter, network)
            except ValueError:
                assert all(args[:2] != ["link", "add"] for _, args in adapter.calls)
            else:
                raise AssertionError("changed captured guard reached the bridge boundary")
        cases["both_captured_tables_replayed_and_direction_family_field_drift_blocks_bridge"] = (
            "PASS"
        )

    adapter = Authored()
    adapter.s.write("bridge-created.json", {"link": [{"ifindex": 9}]})
    link = {
        "ifname": "sc-rh-br0",
        "ifindex": 9,
        "inet6_addr_gen_mode": "none",
        "linkinfo": {"info_kind": "bridge"},
    }

    def bridge_show(_tool, args, **kwargs):
        if "link" in args:
            return json.dumps([link])
        if "address" in args:
            return json.dumps([{"ifindex": 9, "addr_info": addresses}])
        return json.dumps(routes)

    adapter.command = bridge_show
    sysctls = {"disable_ipv6": "1", "accept_ra": "0"}
    with patch.object(network.Path, "read_text", lambda p: sysctls[p.name]):
        addresses, routes = [], []
        network.verify_bridge_ipv6(adapter, "attached")
        addresses = [{"family": "inet6", "local": "fe80::1"}]
        try:
            network.verify_bridge_ipv6(adapter, "final")
        except ValueError:
            pass
        else:
            raise AssertionError("final proof accepted an IPv6 address")
        addresses, routes = [], [{"dst": "fe80::/64"}]
        try:
            network.verify_bridge_ipv6(adapter, "final")
        except ValueError:
            pass
        else:
            raise AssertionError("final proof accepted an IPv6 route")
    cases["post_attachment_and_final_ipv6_address_route_checks"] = "PASS"
    if "NE1B_RETAINED_IPV6_AUDIT" in os.environ:
        receipt = json.loads(Path(os.environ["NE1B_RETAINED_IPV6_AUDIT"]).read_bytes())
        created = receipt["bridge_created_saved"]
        disabled = receipt["disabled_ipv6_saved"]
        final = receipt["final_ipv6_saved"]
        guard_captures = [
            receipt["current_guard_tables"][family]["content"] for family, _ in network.GUARD_TABLES
        ]
        assert (
            disabled["link"][0]["inet6_addr_gen_mode"]
            == final["link"][0]["inet6_addr_gen_mode"]
            == "none"
        )

        class BridgeReplay(Publication):
            def __init__(self, invalid_mode=None):
                super().__init__("never")
                self.invalid_mode = invalid_mode
                self.sysctls = disabled["sysctls"].copy()
                self.mode_write_seen = False
                self.ipv6_snapshot = None

            def mutation(self):
                return nullcontext()

            def mutate(self, tool, args):
                self.calls.append((tool, args))
                if tool == "ip" and args[-2:] == ["addrgenmode", "none"]:
                    self.mode_write_seen = True
                if tool == "ip" and args[-1] == "up":
                    raise AssertionError("replay crossed the disabled checkpoint")

            def command(self, tool, args, **kwargs):
                if tool == "systemctl" and "show" in args:
                    unit = args[args.index("--all") + 1]
                    keys = args[args.index("--all") + 3 :: 2]
                    values = receipt["unit_state"][unit] | {"Id": unit}
                    return "".join(k + "=" + values[k] + "\n" for k in keys)
                if tool == "systemctl":
                    return super().command(tool, args, **kwargs)
                if tool == "nft":
                    if args[-1] == "ruleset":
                        return '{"nftables":[]}'
                    index = [family for family, _ in network.GUARD_TABLES].index(args[-2])
                    return json.dumps(guard_captures[index])
                if args == ["-j", "-d", "link", "show"]:
                    return '[{"ifname":"lo"}]'
                if self.s.exists("bridge-ipv6-disabled.json") and self.ipv6_snapshot is None:
                    # The next read is the disabled snapshot, before assignment and UP.
                    raise StopIteration("disabled proof passed")
                record = (
                    self.ipv6_snapshot
                    if self.ipv6_snapshot is not None
                    else disabled
                    if self.mode_write_seen
                    else created
                )
                if "link" in args:
                    rows = copy.deepcopy(record["link"])
                    if record is not created:
                        mode = rows[0]
                        if self.invalid_mode == "missing":
                            mode.pop("inet6_addr_gen_mode")
                            mode["addrgenmode"] = "none"  # The legacy alias alone cannot pass.
                        elif self.invalid_mode == "changed":
                            mode["inet6_addr_gen_mode"] = "eui64"
                        elif self.invalid_mode == "conflicting":
                            mode["addrgenmode"] = "eui64"
                        elif self.invalid_mode == "duplicate":
                            return json.dumps(rows).replace(
                                '"inet6_addr_gen_mode": "none"',
                                '"inet6_addr_gen_mode": "eui64", "inet6_addr_gen_mode": "none"',
                            )
                    return json.dumps(rows)
                if "address" in args:
                    return json.dumps(record["addresses"])
                return json.dumps(
                    record.get("routes", record.get("routes4" if "-4" in args else "routes6"))
                )

        for drift in (None, "missing", "changed", "conflicting", "duplicate"):
            startup = BridgeReplay(drift)
            with (
                patch.object(
                    vm.Path, "read_text", lambda p, startup=startup: startup.sysctls[p.name]
                ),
                patch.object(
                    vm.Path,
                    "write_text",
                    lambda p, value, startup=startup: startup.sysctls.update(
                        {p.name: value.strip()}
                    ),
                ),
            ):
                try:
                    vm.setup_exposure(startup, network)
                except StopIteration:
                    assert drift is None and startup.s.read("bridge-ipv6-disabled.json") == disabled
                except ValueError:
                    assert drift is not None
                else:
                    raise AssertionError("unexpected startup replay completion")

            shutdown = BridgeReplay(drift)
            shutdown.ipv6_snapshot = final
            shutdown.s.write("bridge-create-intent.json", {"name": "sc-rh-br0"})
            shutdown.s.write("bridge-created.json", created)
            with (
                patch.object(vm, "host_gate"),
                patch.object(vm, "load_network", return_value=network),
                patch.object(network.Path, "read_text", lambda p: final["sysctls"][p.name]),
            ):
                outcome = c.contain(shutdown, "AUTHORED_SNAPSHOT_REPLAY")
            assert (outcome["status"] == "STOPPED_MASKED") == (drift is None)
            if drift is None:
                assert shutdown.s.read("bridge-ipv6-final.json") == final
                assert outcome["runtime_publication"] == "never-published"
            else:
                assert "final_proof:ValueError" in outcome["errors"]
        cases[
            "native_startup_and_final_replay_rejects_missing_changed_conflicting_or_duplicate_mode"
        ] = "PASS"

        # Same target JSON records, through the parser shared by post-attachment stages. UP and
        # IPv4 assignment are authored variants because this stopped attempt never reached them.
        attached = BridgeReplay()
        attached.s.write("bridge-created.json", created)
        attached.ipv6_snapshot = disabled
        with patch.object(network.Path, "read_text", lambda p: disabled["sysctls"][p.name]):
            network.verify_bridge_ipv6(attached, "attached")
            assert attached.s.read("bridge-ipv6-attached.json") == disabled
            up = copy.deepcopy(disabled)
            up["link"][0]["flags"].append("UP")
            up["addresses"][0]["addr_info"].append({"family": "inet", "local": "192.0.2.1"})
            attached.ipv6_snapshot = up
            network.verify_bridge_ipv6(attached, "ports-up")
            network.verify_bridge_ipv6(attached, "after-probes")
        cases["post_attachment_parser_replays_native_schema_with_authored_up_and_ipv4_variants"] = (
            "PASS"
        )
    # Synthetic byte strings only; no packet socket, root call or network object.
    v4 = bytearray(42)
    v4[12:14] = bytes.fromhex("0800")
    v4[14] = 0x45
    v4[16:18] = bytes([0, 28])
    v4[23] = 1
    v4[30:34] = bytes([192, 0, 2, 1])
    v4[34] = 8
    v4[38:40] = (42001).to_bytes(2, "big")
    assert network.classify_frame(v4, "-4", "192.0.2.1", 42001) == (True, True)
    assert network.classify_frame(v4, "-4", "192.0.2.1", 42002) == (True, False)
    assert network.classify_frame(v4, "-4", "192.0.2.2", 42001) == (True, False)
    v6 = bytearray(62)
    v6[12:14] = bytes.fromhex("86dd")
    v6[14] = 0x60
    v6[18:20] = bytes([0, 8])
    v6[20] = 58
    v6[38:54] = bytes.fromhex("20010db8ffff00000000000000000001")
    v6[54] = 128
    v6[58:60] = (42002).to_bytes(2, "big")
    assert network.classify_frame(v6, "-6", "2001:db8:ffff::1", 42002) == (True, True)
    for frame, family, destination in [
        (v4[:30], "-4", "192.0.2.1"),
        (v6[:54], "-6", "2001:db8:ffff::1"),
    ]:
        try:
            network.classify_frame(frame, family, destination, 42001)
        except ValueError:
            pass
        else:
            raise AssertionError("truncated capture accepted")
    cases["pure_ICMP_header_ID_destination_and_truncation_attribution"] = "PASS"

    class ProbeReplay:
        def __init__(self):
            self.s = Store()
            self.link_reads = []
            self.comment_counts = {
                comment: 0
                for comment in ("SC-FS1-v2-l2-v4", "SC-FS1-v2-l2-v6", "SC-FS1-v2-v4-destination")
            }
            self.pending = []
            self.bound = None

        def command(self, tool, args):
            if tool == "ip":
                assert args[:5] == ["-j", "-d", "link", "show", "dev"]
                name = args[-1]
                self.link_reads.append(name)
                return json.dumps(
                    [{"ifname": name, "ifindex": {"sc-rh-h0": 2, "sc-rh-h1": 3}[name]}]
                )
            assert tool == "nft" and args[:4] == ["-j", "-a", "list", "table"]
            return json.dumps(
                {
                    "nftables": [
                        {"rule": {"comment": comment, "expr": [{"counter": {"packets": count}}]}}
                        for comment, count in self.comment_counts.items()
                        if (args[4] == "bridge") == comment.startswith("SC-FS1-v2-l2-")
                    ]
                }
            )

        def mutate_probe(self, args):
            identifier, target = int(args[-2]), args[-1]
            index = identifier - 42001
            assert (
                0 <= index < 4
                and self.bound == ("sc-rh-h0", "sc-rh-h0", "sc-rh-h1", "sc-rh-h1")[index]
            )
            assert args[5:-2] == ["-n", "-i", "0.2", "-c", "3", "-s", "56", "-W", "1", "-e"]
            family = args[4]
            frame = bytearray(v6 if family == "-6" else v4)
            if family == "-6":
                frame[38:54] = network.socket.inet_pton(network.socket.AF_INET6, target)
                frame[58:60] = identifier.to_bytes(2, "big")
            else:
                frame[30:34] = network.socket.inet_pton(network.socket.AF_INET, target)
                frame[38:40] = identifier.to_bytes(2, "big")
            self.pending[:] = [bytes(frame)] * 3
            comment = (*self.comment_counts, None)[index]
            if comment is not None:
                self.comment_counts[comment] += 3
            received = 0 if comment is not None else 3
            return {
                "returncode": int(comment is not None),
                "stdout": f"3 packets transmitted, {received} received, time 400ms\n",
                "stderr": "",
            }

    class StubPacket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def bind(self, address):
            replay.bound = address[0]

        def setblocking(self, flag):
            assert flag is False

        def recvfrom(self, size):
            assert size == 2049
            if not replay.pending:
                raise BlockingIOError
            return replay.pending.pop(), (replay.bound, 0, 0)

    replay = ProbeReplay()
    with (
        patch.object(network, "prepare_probe_network") as prepare,
        patch.object(network, "verify_bridge_ipv6") as ipv6,
        patch.object(network.socket, "socket", side_effect=lambda *_: StubPacket()),
    ):
        results = network.exercise(replay)
    prepare.assert_called_once_with(replay)
    ipv6.assert_called_once_with(replay, "after-probes")
    assert replay.link_reads == ["sc-rh-h0"] * 4 + ["sc-rh-h1"] * 4
    assert [(r["cell"], r["echo_ingress"], r["guard_delta"]) for r in results] == [
        ("origin4", 3, 3),
        ("origin6", 3, 3),
        ("destination4", 3, 3),
        ("positive4", 3, None),
    ]
    assert replay.s.read("network-results.json") == results
    cases["probe_orchestration_resolves_owned_links_and_records_all_four_cells"] = "PASS"

    replay = ProbeReplay()
    normal_probe = replay.mutate_probe
    replay.mutate_probe = lambda args: (
        normal_probe(args) | {"returncode": 0, "stderr": "authored reply"}
    )
    with (
        patch.object(network, "prepare_probe_network"),
        patch.object(network.socket, "socket", side_effect=lambda *_: StubPacket()),
    ):
        try:
            network.exercise(replay)
        except ValueError as error:
            assert str(error) == "unattributed guard counter or unexpected replies"
        else:
            raise AssertionError("unexpected denial reply accepted")
    failed = replay.s.read("probe-origin4.json")
    assert failed["verification_error"] and failed["probe"]["returncode"] == 0
    assert failed["probe"]["stderr"] == "authored reply" and replay.s.exists(
        "probe-origin4-intent.json"
    )
    assert not replay.s.exists("probe-origin6-intent.json") and not replay.s.exists(
        "network-results.json"
    )
    cases["failed_probe_keeps_observed_outcome_and_stops_before_next_cell"] = "PASS"

    for drift, expected in (
        ("transmitted", "fixed probe transmission count not proven"),
        ("guard", "unattributed guard counter or unexpected replies"),
    ):
        replay = ProbeReplay()
        normal_probe = replay.mutate_probe

        def drifted_probe(args, normal_probe=normal_probe, drift=drift, replay=replay):
            result = normal_probe(args)
            if drift == "transmitted":
                result["stdout"] = "10 packets transmitted, 0 received, time 2000ms\n"
            else:
                replay.comment_counts["SC-FS1-v2-l2-v4"] += 1
            return result

        replay.mutate_probe = drifted_probe
        with patch.object(network.socket, "socket", side_effect=lambda *_: StubPacket()):
            try:
                network._probe_cell(replay, 0)
            except ValueError as error:
                assert str(error) == expected
            else:
                raise AssertionError("probe count disagreement accepted")
        failed = replay.s.read("probe-origin4.json")
        assert failed["echo_ingress"] == 3 and failed["verification_error"] == expected
        assert (failed["transmitted"], failed["guard_delta"]) == (
            (10, 3) if drift == "transmitted" else (3, 4)
        )
    cases["three_packet_budget_requires_transmit_capture_and_guard_agreement"] = "PASS"
    print(json.dumps({"scope": "NONROOT_AUTHORED_ADAPTERS_ONLY", "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
