"""Nonroot scratch-process regressions. No systemd/root/runtime/network objects."""

import importlib.util
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c = load("stop_controller")
g = load("guardian_integration")
results = {}


def status(unit="docker.service", **changes):
    fields = {
        "Id": unit,
        "LoadState": "masked",
        "ActiveState": "inactive",
        "SubState": "dead",
        "ControlPID": "0",
        "Job": "",
    }
    if unit.endswith(".service"):
        fields["MainPID"] = "0"
    fields.update(changes)
    return "\n".join(k + "=" + v for k, v in fields.items()) + "\n"


def refused(text, unit="docker.service"):
    try:
        c.status_is_inactive(text, unit)
    except c.StatusError:
        return
    raise AssertionError("malformed status accepted")


def parser_cases():
    raw = status()
    assert c.status_is_inactive(raw, "docker.service")
    assert c.status_is_inactive(status("docker.socket"), "docker.socket")
    results["documented_empty_Job_no_IndexError_service_and_socket"] = "PASS"
    for field in c.status_fields("docker.service"):
        refused("\n".join(line for line in raw.splitlines() if not line.startswith(field + "=")))
    results["every_missing_required_field_rejected_no_PID_or_Job_defaults"] = "PASS"
    for field in c.status_fields("docker.service"):
        refused(raw + field + "=0\n")
    results["every_duplicate_field_rejected"] = "PASS"
    for bad in [
        "\n",
        "oops",
        raw + "Unexpected=0\n",
        raw + "\n",
        raw.replace("Job=\n", "Job= \n"),
        raw.replace("Id=docker.service", "Id=containerd.service"),
    ]:
        refused(bad)
    for key in ["MainPID", "ControlPID"]:
        for bad in ["", "-1", "+0", "00", "0 suffix", "1.0", "4294967296", "０"]:
            refused(status(**{key: bad}))
    for bad in ["0", "0 /", "-1", "01", "5 path", "4294967296"]:
        refused(status(Job=bad))
    for fields in [
        {"Job": "5"},
        {"MainPID": "1"},
        {"ControlPID": "2"},
        {"ActiveState": "active"},
        {"SubState": "running"},
    ]:
        assert not c.status_is_inactive(status(**fields), "docker.service")
    for fields in [{"LoadState": "not-found"}, {"ActiveState": ""}, {"SubState": "bad state"}]:
        refused(status(**fields))
    refused(status("docker.socket", MainPID="0"), "docker.socket")
    results["malformed_unexpected_and_active_status_fail_proof"] = "PASS"


class Protective:
    def __init__(self, error):
        self.error, self.calls = error, []

    def latch(self, _reason):
        return True

    def begin_containment(self, _seconds):
        return True

    def stop(self, units):
        self.calls.append(("stop", units))
        if self.error == "command" and units == c.UNITS[:2]:
            raise OSError("authored command failure")
        return True

    def mask(self, unit):
        self.calls.append(("mask", unit))
        return True

    def reload(self):
        return True

    def wait_inactive(self, units, _seconds):
        self.calls.append(("inspect", units))
        if units == c.UNITS[:2]:
            if self.error == "IndexError":
                raise IndexError("authored unexpected adapter error")
            if self.error == "parse":
                c.parse_unit_status("Job=\n", "docker.service")
        return True

    def proof(self):
        return True

    def record(self, _item):
        self.calls.append(("record",))
        return True


def containment_cases():
    for error in ["parse", "IndexError", "command"]:
        backend = Protective(error)
        result = c.contain(backend, "authored")
        assert result["status"] == "FAILED_CONTAINMENT_REVIEW" and result["errors"]
        assert ("stop", c.UNITS[2:]) in backend.calls
        assert all(("mask", unit) in backend.calls for unit in c.UNITS)
        assert ("record",) in backend.calls
        results["remaining_containerd_and_masks_after_" + error] = "PASS"
    host = c.HostDraft.__new__(c.HostDraft)
    calls = []

    def command(args, deadline=None):
        calls.append(args)
        unit = next(x for x in c.UNITS if x in args)
        return status(unit)

    host.command = command
    assert host.inactive(c.UNITS)
    assert all("--all" in args for args in calls)
    results["real_inactive_parser_via_authored_command_adapter"] = "PASS"


def process_cases(root):
    sessions = []

    def boot(name, **kwargs):
        path = root / name
        path.mkdir(mode=0o700)
        session = g.bootstrap(path, **kwargs)
        sessions.append(session)
        assert session.store.read("ready.json")["binding"] == g.digest(path / "binding.json")
        assert session.store.read("fallback-ready.json")["pid"] == session.fallback.pid
        return session

    try:
        session = boot("disconnect")
        session.start("containerd.service")
        session.disconnect()
        assert session.wait()["status"] == "STOPPED_MASKED"
        results["independent_guardian_owner_disconnect_partial_start"] = "PASS"

        session = boot("cancellation")
        session.start("docker.socket")
        session.store.write("CANCEL.json", {"reason": "authored"}, once=True)
        assert session.wait()["status"] == "STOPPED_MASKED"
        session.disconnect()
        results["cancellation_without_owner_EOF"] = "PASS"

        session = boot("deadline", operation=0.8, lease=0.5)
        armed = session.store.read("armed.json")
        until = time.monotonic() + 2
        while session.guardian.poll() is None and time.monotonic() < until:
            try:
                session.heartbeat()
            except BrokenPipeError:
                break
            time.sleep(0.03)
        assert session.wait()["status"] == "STOPPED_MASKED"
        assert session.store.read("armed.json") == armed
        session.disconnect()
        results["absolute_deadline_not_extended_by_live_owner_channel"] = "PASS"

        session = boot("race")
        error = []

        def race_start():
            try:
                session.start("docker.service", delay=0.08)
            except RuntimeError:
                error.append("start_closed")

        thread = threading.Thread(target=race_start)
        thread.start()
        time.sleep(0.01)
        session.disconnect()
        thread.join(timeout=2)
        assert not thread.is_alive()
        assert session.wait()["status"] == "STOPPED_MASKED"
        events = session.store.read("events.json")
        first_latch = next(i for i, x in enumerate(events) if x["event"] == "latched")
        assert not any(x["event"] == "start" for x in events[first_latch + 1 :])
        try:
            session.start("docker.service")
        except RuntimeError:
            pass
        else:
            raise AssertionError("post-latch start")
        results["start_stop_race_serialized_no_post_latch_start"] = "PASS"

        session = boot("guardian-exit")
        session.start("containerd.service")
        session.guardian.terminate()  # ONLY the captured authored child, never runtime PIDs
        session.guardian.wait(timeout=2)
        session.fallback.wait(timeout=3)
        assert session.store.read("terminal.json")["status"] == "STOPPED_MASKED"
        session.disconnect()
        results["independent_fallback_after_guardian_process_exit"] = "PASS"

        session = boot("fallback-exit")
        session.fallback.terminate()
        assert session.wait()["status"] == "STOPPED_MASKED"
        session.disconnect()
        results["guardian_stops_when_independent_fallback_exits"] = "PASS"

        for fault in ["latch", "journal", "inspection:docker.socket", "stop:docker.socket"]:
            session = boot("fault-" + fault.replace(":", "-"))
            session.start("containerd.service")
            session.store.write("faults.json", [fault])
            session.disconnect()
            result = session.wait()
            assert result["status"] == "FAILED_CONTAINMENT_REVIEW" and result["errors"]
            assert session.store.read("units.json")["containerd.service"] == "inactive"
            assert all(session.store.read("masks.json").values())
            results["scratch_containment_continues_after_" + fault] = "PASS"

        session = boot("owner-process-exit")
        owner = subprocess.Popen(
            [
                str(Path(os.sys.executable).resolve()),
                "-I",
                "-S",
                "-c",
                "import os,sys,time;f=int(sys.argv[1]);os.write(f,b'LEASE\\n');time.sleep(2)",
                str(session.owner_fd),
            ],
            pass_fds=(session.owner_fd,),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        session.disconnect()  # sole remaining writer is the captured owner child
        owner.terminate()
        owner.wait(timeout=2)
        assert session.wait()["status"] == "STOPPED_MASKED"
        results["owner_process_death_EOF_independent_pair_lifetime"] = "PASS"

        session = boot("latch-failure-live-owner")
        session.start("containerd.service")
        session.store.write("faults.json", ["latch"])
        answer = g.serialized_contain(session.store, session.binding, "authored_latch_io_failure")
        assert answer["status"] == "FAILED_CONTAINMENT_REVIEW"
        assert session.store.poisoned() and not session.store.exists("STOPPING.json")
        try:
            session.start("docker.service")
        except RuntimeError:
            pass
        else:
            raise AssertionError("failed disk latch reopened starts")
        session.disconnect()
        session.wait()
        results["failed_durable_latch_shared_inhibit_closes_live_owner_starts"] = "PASS"

        session = boot("gate-free-during-wait")

        class WaitProbe(g.FileFake):
            def wait_inactive(self, units, seconds):
                with self.s.lock("gate.lock", 0.05):
                    pass
                return super().wait_inactive(units, seconds)

        answer = g.serialized_contain(
            session.store, session.binding, "authored_wait", adapter_factory=WaitProbe
        )
        assert answer["status"] == "STOPPED_MASKED"
        session.disconnect()
        session.wait()
        results["shared_start_lock_released_before_inactivity_waits"] = "PASS"

        session = boot("readiness-pins")
        session.store.write(
            "ready.json", {"binding": "wrong", "pid": session.guardian.pid, "arm": "wrong"}
        )
        try:
            session.start("docker.service")
        except RuntimeError:
            pass
        else:
            raise AssertionError("unbound readiness accepted")
        assert all(v == "inactive" for v in session.store.read("units.json").values())
        session.disconnect()
        session.wait()
        results["changed_readiness_cannot_authorize_any_mutation"] = "PASS"

        session = boot("binding")
        session.store.write("CANCEL.json", {}, once=True)
        session.wait()
        session.disconnect()
        original = g.digest(session.store.path("binding.json"))
        changed = session.store.read("binding.json")
        changed["adapter"] = "HOST"
        session.store.write("binding.json", changed)
        try:
            g.validate_binding(session.store, original)
        except RuntimeError:
            pass
        else:
            raise AssertionError("changed binding accepted")
        results["protected_binding_digest_change_rejected"] = "PASS"

        session = boot("competing")
        session.disconnect()
        with session.store.lock("contain.lock", 0.5):
            answer = g.serialized_contain(session.store, session.binding, "authored_competitor")
            assert answer["status"] == "COMPETING_CONTAINMENT_UNPROVEN"
        # Worker may have timed out its own competing pass; perform no action retry.
        session.guardian.wait(timeout=3)
        session.fallback.wait(timeout=3)
        assert session.store.exists("STOPPING.json")
        results["bounded_competing_containment_never_claims_success"] = "PASS"
    finally:
        for session in sessions:
            session.disconnect()
            for process in [session.guardian, session.fallback]:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=3)


def main():
    if os.geteuid() == 0:
        raise RuntimeError("root test execution forbidden")
    parser_cases()
    containment_cases()
    root = Path(tempfile.mkdtemp(prefix="steamcompass-fs1-integration-"))
    root.chmod(0o700)
    publication = root / "atomic-publication"
    publication.mkdir(mode=0o700)
    store = g.Store(publication)
    original_write = g.os.write
    observed = []

    def interrupted_write(fd, data):
        observed.append(not store.exists("record.json"))
        return original_write(fd, data[: max(1, len(data) // 2)])

    g.os.write = interrupted_write
    try:
        store.write("record.json", {"complete": "authored" * 100}, once=True)
    finally:
        g.os.write = original_write
    assert observed and all(observed)
    assert store.read("record.json")["complete"] == "authored" * 100
    try:
        store.write("record.json", {"overwrite": True}, once=True)
    except FileExistsError:
        pass
    else:
        raise AssertionError("create-only record overwritten")
    assert "overwrite" not in store.read("record.json")
    results["atomic_complete_create_only_publication_with_short_writes"] = "PASS"
    process_cases(root)
    trust = load("trust_contract")
    binding = {
        "schema": 1,
        "scope": "REVIEW_ONLY_HOST_ENTRY_CLOSED",
        "slot": "/authored/slot",
        "dependencies": {x: {"canonical": x, "sha256": "a" * 64} for x in trust.DEPENDENCIES},
        "code": {x: "a" * 64 for x in trust.SOURCE_LEAVES},
    }

    def observe(path):
        if path in trust.DEPENDENCIES or path.startswith("/authored/slot/"):
            return {
                "kind": "file",
                "uid": 0,
                "gid": 0,
                "mode": 0o600 if path.startswith("/authored/slot/") else 0o755,
                "nlink": 1,
                "canonical": path,
                "sha256": "a" * 64,
            }
        return {
            "kind": "directory",
            "uid": 0,
            "gid": 0,
            "mode": 0o700 if path == "/authored/slot" else 0o755,
            "canonical": path,
        }

    assert trust.check(binding, observe)["execution"] == "CLOSED"
    for field, value in [
        ("uid", 1),
        ("mode", 0o777),
        ("nlink", 2),
        ("sha256", "b" * 64),
        ("canonical", "/wrong"),
    ]:

        def corrupt(path, field=field, value=value):
            item = observe(path)
            if path == "/usr/bin/systemctl":
                item[field] = value
            return item

        try:
            trust.check(binding, corrupt)
        except ValueError:
            pass
        else:
            raise AssertionError("untrusted dependency accepted")
    results["exact_host_dependency_pins_and_root_ancestry_authored_metadata"] = "PASS"

    for fn in [c.closed_host_entry] if hasattr(c, "closed_host_entry") else [g.closed_host_entry]:
        try:
            fn()
        except RuntimeError:
            pass
        else:
            raise AssertionError("host entry not closed")
    results["real_host_entry_closed"] = "PASS"
    # Path stays private in /tmp; only sanitized case results are emitted.
    (root / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    (root / "results.json").chmod(0o600)
    Path("/tmp/steamcompass-fs1-integration-locator.txt").write_text(str(root) + "\n")
    print(json.dumps({"scope": "NONROOT_AUTHORED_SCRATCH_ONLY", "cases": results}, indent=2))


if __name__ == "__main__":
    main()
