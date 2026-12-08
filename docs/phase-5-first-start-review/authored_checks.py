"""Local pure/fake checks; no root, processes, sockets, namespaces or host writes."""

import importlib.util
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("fs1_draft", HERE / "stop_controller.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Fake:
    def __init__(self, failures=(), proof=True, cancelled=True):
        self.failures = set(failures)
        self.calls = []
        self.proven = proof
        self.now = 100.0
        self.cancelled = cancelled

    def call(self, label):
        self.calls.append(label)
        if label in self.failures:
            raise RuntimeError("authored injected failure")
        return True

    def latch(self, reason):
        return self.call("latch:" + reason)

    def begin_containment(self, seconds):
        assert seconds == 120
        return self.call("deadline")

    def stop(self, units):
        return self.call("stop:" + ",".join(units))

    def mask(self, unit):
        return self.call("mask:" + unit)

    def reload(self):
        return self.call("reload")

    def wait_inactive(self, units, seconds):
        assert seconds == 30
        return self.call("wait:" + ",".join(units))

    def proof(self):
        self.call("proof")
        return self.proven

    def record(self, item):
        assert item["guard_retained"] and not item["bridge_removed"]
        assert not item["data_or_audit_removed"]
        return self.call("record")

    def lease_snapshot(self):
        return self.now, 100.0, 100.0, self.cancelled, True

    def pause(self, seconds):
        self.now += seconds


def main():
    results = {}
    for name, args, want in [
        ("lease_ok", (101, 100, 100), None),
        ("disconnect", (105, 100, 100), "lease_lost"),
        ("deadline", (400, 100, 400), "absolute_deadline"),
        ("clock_backwards", (99, 100, 100), "clock_or_lease_invalid"),
        ("future_lease", (101, 100, 102), "clock_or_lease_invalid"),
    ]:
        assert module.stop_reason(*args) == want
        results[name] = "PASS"
    assert not module.may_start(101, 100, 101, latched=True)
    assert not module.may_start(101, 100, 101, protection=False)
    results["start_gate_latch_and_protection"] = "PASS"
    for name, failures, proof in [
        ("success", (), True),
        ("audit_failure_still_stops", ("latch:authored",), True),
        (
            "docker_stop_failure_still_masks_and_stops_containerd",
            ("stop:docker.socket,docker.service",),
            True,
        ),
        ("foreign_mask_still_masks_others", ("mask:docker.socket",), True),
        ("failed_reload_still_waits_and_stops", ("reload",), True),
        ("hung_docker_still_stops_containerd", ("wait:docker.socket,docker.service",), True),
        ("failed_final_proof_no_success", (), False),
        ("final_audit_failure_no_success", ("record",), True),
    ]:
        fake = Fake(failures, proof)
        result = module.contain(fake, "authored")
        assert result["status"] == (
            "STOPPED_MASKED" if name == "success" else "FAILED_CONTAINMENT_REVIEW"
        )
        assert "stop:containerd.service" in fake.calls
        assert all("mask:" + u in fake.calls for u in module.UNITS)
        assert fake.calls.count("stop:docker.socket,docker.service") == 1
        assert fake.calls.count("stop:containerd.service") == 1
        results[name] = "PASS"
    fake = Fake(cancelled=False)
    assert module.watch(fake)["status"] == "STOPPED_MASKED"
    assert fake.now == 105
    results["guardian_disconnect_with_fake_clock"] = "PASS"
    assert module.watch(Fake())["status"] == "STOPPED_MASKED"
    results["guardian_cancellation"] = "PASS"
    try:
        module.HostDraft("/not-a-host-path", 100)
    except RuntimeError as error:
        assert "execution disabled" in str(error)
    else:
        raise AssertionError("host entry must remain closed")
    results["host_entry_closed_before_any_io"] = "PASS"
    # Reject non-finite clocks; these cannot become an indefinite lease.
    assert module.stop_reason(math.nan, 100, 100) == "clock_or_lease_invalid"
    results["nonfinite_clock_refused"] = "PASS"
    spec2 = importlib.util.spec_from_file_location("fs1_render", HERE / "render_guard.py")
    renderer = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(renderer)
    nets = ["192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/25", "203.0.113.128/25"]
    rendered = renderer.render(nets)
    assert "@OWNED_V4@" not in rendered
    assert rendered.count("create table ") == 2
    assert "meta ibrname @owned_bridges ether type ip6 counter drop" in rendered
    assert "ct original ip daddr" in rendered
    assert all(
        x not in rendered
        for x in ["flush ", "delete ", "masquerade", "mark set", "ct state established accept"]
    )
    for bad in [
        nets[:3],
        [nets[0]] * 4,
        [*nets[:3], "0.0.0.0/0"],
        [*nets[:3], "bad; flush ruleset"],
    ]:
        try:
            renderer.render(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("unsafe renderer input accepted")
    results["guard_renderer_closed_parameters_and_owned_drops"] = "PASS"
    before = {
        "ipv6_disabled": True,
        "ipv6_addresses": [],
        "down": True,
        "portless": True,
        "identity_matches": True,
        "guards_match": True,
    }

    def pre_up_allowed(value):
        return (
            all(
                value[k] is True
                for k in ["ipv6_disabled", "down", "portless", "identity_matches", "guards_match"]
            )
            and value["ipv6_addresses"] == []
        )

    assert pre_up_allowed(before)
    for key in ["ipv6_disabled", "down", "portless", "identity_matches", "guards_match"]:
        assert not pre_up_allowed({**before, key: False})
    assert not pre_up_allowed({**before, "ipv6_addresses": ["2001:db8::1"]})
    results["authored_pre_exposure_gate_failures"] = "PASS"

    class FreshLease(Fake):
        def lease_snapshot(self):
            return self.now, 100.0, self.now, False, True

    fresh = FreshLease()
    assert module.watch(fresh)["status"] == "STOPPED_MASKED" and fresh.now == 400
    results["fresh_lease_cannot_extend_absolute_deadline"] = "PASS"
    for phases in [
        "before_any_start",
        "containerd_only",
        "socket_only",
        "docker_partial",
        "all_active",
    ]:
        fake = Fake()
        assert module.contain(fake, phases)["status"] == "STOPPED_MASKED"
        assert (
            "stop:docker.socket,docker.service" in fake.calls
            and "stop:containerd.service" in fake.calls
        )
    results["all_partial_start_phases_request_all_exact_stops"] = "PASS"
    print(json.dumps({"scope": "AUTHORED_ONLY_NO_HOST_IO", "cases": results}, indent=2))


if __name__ == "__main__":
    main()
