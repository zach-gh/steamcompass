"""Authored normal-user pipes/idle processes only: no root/systemd/network/runtime."""

import os
import select
import signal
import subprocess
import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from tools.native_https_lifetime import (
    APP_COMMIT,
    Bindings,
    NativeSystemdAdapter,
    OwnerSession,
    PreviewHold,
    plan,
    spawn_contract,
)

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="authored owner process must be nonroot")
IDLE = "import signal; signal.pause()"
FD_PROBE = (
    "import os,signal,sys; fd=int(sys.argv[1]); inode=int(sys.argv[2]); "
    "\ntry: leak=os.fstat(fd).st_ino==inode"
    "\nexcept OSError: leak=False"
    "\nprint('LEAK' if leak else 'ISOLATED',flush=True); signal.pause()"
)


class Clock:
    value = 100.0

    def __call__(self):
        return self.value


class AuthoredManager:
    """Scratch adapter models dependencies using only cat, mkdir and idle Python."""

    def __init__(self, binding):
        self.binding = binding
        self.children = {}
        self.plans = []
        self.queued = []
        self.monitors = []
        self.lock = threading.RLock()
        self.defer = set()
        self.fail_after = None
        self.probe_fd = None
        self.probe_inode = None
        self.probe_results = []

    def active(self, role):
        with self.lock:
            process = self.children.get(role)
            return process is not None and process.poll() is None

    def admission(self, role):
        # This is the *real standard mkdir* on scratch, not package/helper content.
        result = subprocess.run(
            ["/usr/bin/mkdir", "--mode=0700", "--", self.binding.once(role)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if result.returncode:
            raise PreviewHold("create-once admission spent")

    def _lease_lost(self, process):
        process.wait()
        self.stop_children()

    def dispatch(self, unit, stdin_fd):
        with self.lock:
            self.plans.append(unit)
            if unit.role in self.defer:
                self.queued.append((unit, stdin_fd))
                return
            self.activate(unit, stdin_fd)
            if self.fail_after == unit.role:
                raise RuntimeError("authored partial submission")

    def activate(self, unit, stdin_fd):
        with self.lock:
            if unit.role != "lease" and not self.active("lease"):
                # Model BindsTo attempting pull-in after inactive/GC: durable mkdir refuses.
                self.admission("lease")
                raise AssertionError("lease unexpectedly admitted twice")
            if unit.role == "proxy" and not self.active("app"):
                raise PreviewHold("application dependency inactive")
            self.admission(unit.role)
            if unit.role == "lease":
                process = subprocess.Popen(
                    ["/usr/bin/cat"],
                    stdin=stdin_fd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
                self.children[unit.role] = process
                monitor = threading.Thread(target=self._lease_lost, args=(process,), daemon=True)
                self.monitors.append(monitor)
                monitor.start()
            else:
                args = [sys.executable, "-I", "-S", "-B", "-c", IDLE]
                out = subprocess.DEVNULL
                if self.probe_fd is not None:
                    args = [
                        sys.executable,
                        "-I",
                        "-S",
                        "-B",
                        "-c",
                        FD_PROBE,
                        str(self.probe_fd),
                        str(self.probe_inode),
                    ]
                    out = subprocess.PIPE
                process = subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
                self.children[unit.role] = process
                if out == subprocess.PIPE:
                    assert select.select([process.stdout], [], [], 2)[0]
                    self.probe_results.append(process.stdout.readline().strip())

    def flush(self):
        for unit, fd in self.queued:
            self.activate(unit, fd)
        self.queued.clear()

    def stop_children(self):
        with self.lock:
            children = list(self.children.items())
        for role, child in children:
            if role != "lease" and child.poll() is None:
                fd = os.pidfd_open(child.pid)
                try:
                    signal.pidfd_send_signal(fd, signal.SIGTERM)
                finally:
                    os.close(fd)
                child.wait(timeout=2)

    def finish(self):
        for thread in self.monitors:
            thread.join(timeout=3)
            assert not thread.is_alive()
        self.stop_children()
        for child in self.children.values():
            child.wait(timeout=2)
            if child.stdout:
                child.stdout.close()


@pytest.fixture
def bound(tmp_path):
    admission = tmp_path / "admission"
    admission.mkdir(mode=0o700)
    return Bindings(
        "authored01",
        os.getuid(),
        os.getgid(),
        str(admission),
        "/not-executed/python",
        "/not-executed/nginx",
        "/not-executed/https.toml",
        "/not-executed/proxy.conf",
        "/not-executed/task",
    )


@pytest.fixture
def manager(bound):
    value = AuthoredManager(bound)
    yield value
    value.finish()


def test_native_entry_stays_closed(bound):
    value = plan(bound, "lease", 100)
    with pytest.raises(PreviewHold, match="CLOSED"):
        NativeSystemdAdapter().dispatch(value, None)
    assert not Path(bound.once("lease")).exists()
    with pytest.raises(PreviewHold, match="current nonroot owner"):
        OwnerSession(replace(bound, uid=bound.uid + 1), AuthoredManager(bound))


def test_render_exact_three_unit_admission_and_dependencies(bound):
    for role in ("lease", "app", "proxy"):
        value = plan(bound, role, 42.9)
        assert "RuntimeMaxSec=42s" in value.properties
        assert f"ExecStartPre=/usr/bin/mkdir --mode=0700 -- {bound.once(role)}" in value.properties
        assert "Restart=no" in value.properties
        assert value.root_argv[:5] == (
            "/usr/bin/sudo",
            "-n",
            "--",
            "/usr/bin/systemd-run",
            "--quiet",
        )
        assert value.stdin_is_lease_reader == (role == "lease")
        if role != "lease":
            assert any(
                x.startswith("BindsTo=") and bound.unit("lease") in x for x in value.properties
            )
    with pytest.raises(ValueError):
        replace(bound, app_commit="different")
    assert bound.app_commit == APP_COMMIT


def test_sole_writer_not_inherited_and_full_eof_stop(bound, manager):
    with OwnerSession(bound, manager) as owner:
        assert not os.get_inheritable(owner.writer)
        assert not os.get_inheritable(owner.reader)
        manager.probe_fd = owner.writer
        manager.probe_inode = os.fstat(owner.writer).st_ino
        owner.submit("lease")
        owner.submit("app")
        owner.submit("proxy")
        assert manager.probe_results == [b"ISOLATED", b"ISOLATED"]
        assert len(manager.children) == 3
    manager.finish()
    assert all(p.poll() is not None for p in manager.children.values())
    assert manager.children["lease"].returncode == 0


def test_expiry_between_readiness_and_app_submission(bound, manager):
    clock = Clock()
    with OwnerSession(bound, manager, clock=clock) as owner:
        owner.submit("lease")
        assert manager.active("lease")
        before = owner.deadline
        clock.value += 2701
        with pytest.raises(PreviewHold, match="deadline"):
            owner.submit("app")
        assert owner.deadline == before
        with pytest.raises(AttributeError):
            owner.deadline = before + 2700
    assert "app" not in manager.children


def test_disconnect_between_readiness_and_proxy_submission(bound, manager):
    with OwnerSession(bound, manager) as owner:
        owner.submit("lease")
        owner.submit("app")
        assert manager.active("lease") and manager.active("app")
        owner.close()
        with pytest.raises(PreviewHold, match="stop latched"):
            owner.submit("proxy")
    assert "proxy" not in manager.children


@pytest.mark.parametrize("role", ["app", "proxy"])
def test_partial_submission_closes_writer_and_contains_all(bound, manager, role):
    with OwnerSession(bound, manager) as owner:
        owner.submit("lease")
        if role == "proxy":
            owner.submit("app")
        manager.fail_after = role
        with pytest.raises(RuntimeError, match="partial"):
            owner.submit(role)
        assert owner.stopping and owner.writer == -1
    manager.finish()
    assert all(p.poll() is not None for p in manager.children.values())


@pytest.mark.parametrize("role", ["app", "proxy"])
def test_pending_job_after_lease_loss_cannot_restart_epoch(bound, manager, role):
    with OwnerSession(bound, manager) as owner:
        owner.submit("lease")
        if role == "proxy":
            owner.submit("app")
        manager.defer.add(role)
        owner.submit(role)
        owner.close()
        manager.finish()  # Model manager has observed lease inactivity before queued activation.
        with pytest.raises(PreviewHold, match="admission spent"):
            manager.flush()
        assert role not in manager.children
        assert Path(bound.once("lease")).is_dir()


def test_owner_deadline_closes_pipe_without_another_submission(bound, manager):
    with OwnerSession(bound, manager, budget_seconds=2.5) as owner:
        owner.submit("lease")
        manager.children["lease"].wait(timeout=4)
        assert owner.stopping


def test_stop_submission_serialization_has_no_post_latch_dispatch(bound, manager):
    with OwnerSession(bound, manager) as owner:
        owner.submit("lease")
        barrier = threading.Barrier(2)
        outcomes = []

        def contender():
            barrier.wait()
            try:
                owner.submit("app")
                outcomes.append("submitted_before_stop")
            except PreviewHold:
                outcomes.append("refused_after_stop")

        thread = threading.Thread(target=contender)
        thread.start()
        barrier.wait()
        owner.close()
        thread.join(timeout=2)
        assert not thread.is_alive()
        count = len(manager.plans)
        with pytest.raises(PreviewHold):
            owner.submit("proxy")
        assert len(manager.plans) == count
        assert len(outcomes) == 1


def test_kernel_owner_exit_closes_last_writer():
    reader, writer = os.pipe2(os.O_CLOEXEC)
    lease = subprocess.Popen(
        ["/usr/bin/cat"],
        stdin=reader,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    code = "import os,sys; sys.stdin.buffer.read(1); os._exit(0)"
    holder = subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        pass_fds=(writer,),
        close_fds=True,
    )
    os.close(reader)
    os.close(writer)
    try:
        assert lease.poll() is None
        holder.stdin.write(b"x")
        holder.stdin.close()
        holder.wait(timeout=2)
        lease.wait(timeout=2)
        assert lease.returncode == 0
    finally:
        for child in (holder, lease):
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=2)


def test_negative_control_inherited_writer_prevents_eof_until_owned_leaker_exits():
    reader, writer = os.pipe2(os.O_CLOEXEC)
    lease = subprocess.Popen(
        ["/usr/bin/cat"],
        stdin=reader,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    leak = subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", "-c", IDLE],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        pass_fds=(writer,),
        close_fds=True,
    )
    os.close(reader)
    os.close(writer)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            lease.wait(timeout=0.1)
        leak.terminate()
        leak.wait(timeout=2)
        lease.wait(timeout=2)
        assert lease.returncode == 0
    finally:
        for child in (leak, lease):
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=2)


def test_fd_contract_rejects_writer_or_nonlease_stdin(bound):
    reader, writer = os.pipe2(os.O_CLOEXEC)
    try:
        lease = plan(bound, "lease", 100)
        spec = spawn_contract(lease, reader)
        assert spec["close_fds"] is True and spec["pass_fds"] == ()
        with pytest.raises(PreviewHold, match="read end"):
            spawn_contract(lease, writer)
        with pytest.raises(PreviewHold, match="only to the lease"):
            spawn_contract(plan(bound, "app", 100), reader)
    finally:
        os.close(reader)
        os.close(writer)
