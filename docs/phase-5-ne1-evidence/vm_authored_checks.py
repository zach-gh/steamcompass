"""VM adapter/protocol authored checks. NO root, systemd or network invocation."""

import importlib.util
import json
import os
from pathlib import Path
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

        def read(self, key):
            return self.values[key]

        def write(self, key, value, **kwargs):
            self.values[key] = value

        def path(self, key):
            return Path("/AUTHORED") / key

    class Protocol:
        def core(self, _):
            return c

    class Authored(vm.VMAdapter):
        def __init__(self):
            super().__init__(Protocol(), Store(), {})
            self.calls = []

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
    effective = Authored()

    def effective_show(tool, args, **kwargs):
        unit = args[2]
        keys = args[4::2]
        data = {key: "" for key in keys}
        data.update(Id=unit, FragmentPath="/run/systemd/system/" + unit)
        if unit.endswith(".service"):
            data["ExecStart"] = "/AUTHORED/idle_fixture.py"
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
    adapter.submit("docker.service")
    assert adapter.calls[-1][1][-3:] == ["--no-block", "start", "docker.service"]
    cases["VM_submission_exact_nonblocking_argv_authored_adapter"] = "PASS"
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
    print(json.dumps({"scope": "NONROOT_AUTHORED_ADAPTERS_ONLY", "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
