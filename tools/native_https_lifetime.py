"""Closed native-preview proposal and normal-owner pipe/submission protocol.

Real systemd submission is unconditionally closed. Authored adapters may exercise
pipes and scratch admissions; they must never execute UnitPlan.command.
"""

from __future__ import annotations

import fcntl
import math
import os
import re
import stat
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# Public implementing application commit, not an authentication value.
APP_COMMIT = "f28b1f922926462e258f337b0dc1b61317780cff"  # pragma: allowlist secret
ROLES = ("lease", "app", "proxy")


class PreviewHold(RuntimeError):
    """No native execution is authorized by preparation artifacts."""


def _path(value: str) -> str:
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", value) or ".." in Path(value).parts:
        raise ValueError("binding must be an absolute path without expansion/quoting")
    return value


@dataclass(frozen=True)
class Bindings:
    epoch: str
    uid: int
    gid: int
    admission: str
    python: str
    nginx: str
    https_config: str
    proxy_config: str
    task_directory: str
    app_commit: str = APP_COMMIT

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9]{8,32}", self.epoch):
            raise ValueError("invalid unique epoch")
        if self.uid <= 0 or self.gid <= 0 or self.app_commit != APP_COMMIT:
            raise ValueError("unprivileged owner and exact application binding required")
        for field in (
            self.admission,
            self.python,
            self.nginx,
            self.https_config,
            self.proxy_config,
            self.task_directory,
        ):
            _path(field)

    def unit(self, role: str) -> str:
        if role not in ROLES:
            raise ValueError("unknown role")
        return f"sc-preview-{self.epoch}-{role}.service"

    def once(self, role: str) -> str:
        self.unit(role)
        return self.admission + "/" + role + ".once"


@dataclass(frozen=True)
class UnitPlan:
    role: str
    name: str
    once: str
    command: tuple[str, ...]
    properties: tuple[str, ...]
    root_argv: tuple[str, ...]
    stdin_is_lease_reader: bool


def plan(binding: Bindings, role: str, remaining_seconds: float) -> UnitPlan:
    """Render exact inert argv; never inspect paths, create units, or run commands."""
    seconds = math.floor(remaining_seconds)
    if seconds < 1 or seconds > 2700:
        raise PreviewHold("expired or invalid independent remaining lifetime")
    name = binding.unit(role)
    command = {
        "lease": ("/usr/bin/cat",),
        "app": (
            binding.python,
            "-I",
            "-B",
            "-m",
            "steamcompass",
            "--config",
            binding.https_config,
            "serve",
        ),
        "proxy": (
            binding.nginx,
            "-p",
            binding.task_directory + "/",
            "-c",
            binding.proxy_config,
            "-g",
            "daemon off; master_process off;",
        ),
    }[role]
    capabilities = "CAP_NET_BIND_SERVICE" if role == "proxy" else ""
    props = [
        "Type=exec",
        f"User={binding.uid}",
        f"Group={binding.gid}",
        "SupplementaryGroups=",
        "Restart=no",
        f"RuntimeMaxSec={seconds}s",
        "RuntimeRandomizedExtraSec=0",
        "TimeoutStartSec=10s",
        "TimeoutStopSec=10s",
        "KillMode=control-group",
        "RemainAfterExit=no",
        "UMask=0077",
        "NoNewPrivileges=yes",
        f"CapabilityBoundingSet={capabilities}",
        f"AmbientCapabilities={capabilities}",
        "StartLimitIntervalSec=infinity",
        "StartLimitBurst=1",
        f"ExecStartPre=/usr/bin/mkdir --mode=0700 -- {binding.once(role)}",
        "Environment=PATH=/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8",
        "UnsetEnvironment=LD_PRELOAD LD_LIBRARY_PATH PYTHONPATH PYTHONHOME "
        "HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy",
    ]
    if role in {"app", "proxy"}:
        depends = [binding.unit("lease")]
        if role == "proxy":
            depends.append(binding.unit("app"))
        props.extend(
            [
                "BindsTo=" + " ".join(depends),
                "After=" + " ".join(depends),
                "RestrictAddressFamilies=AF_UNIX AF_INET",
                "KillSignal=SIGINT" if role == "app" else "KillSignal=SIGQUIT",
            ]
        )
    props.extend(
        {
            "lease": ["TasksMax=8", "MemoryMax=32M"],
            "app": ["TasksMax=64", "MemoryMax=512M"],
            "proxy": ["TasksMax=16", "MemoryMax=128M"],
        }[role]
    )
    argv = [
        "/usr/bin/sudo",
        "-n",
        "--",
        "/usr/bin/systemd-run",
        "--quiet",
        "--expand-environment=no",
        "--unit=" + name,
        "--wait",
    ]
    if role == "lease":
        argv.append("--pipe")
    argv.extend("--property=" + p for p in props)
    argv.extend(["--", *command])
    return UnitPlan(
        role, name, binding.once(role), command, tuple(props), tuple(argv), role == "lease"
    )


def spawn_contract(unit: UnitPlan, lease_reader: int | None) -> dict[str, object]:
    """Review-only Popen FD contract; no subprocess is created by this function."""
    if unit.stdin_is_lease_reader != (lease_reader is not None):
        raise PreviewHold("lease read end must be passed only to the lease unit")
    if lease_reader is not None and (
        not stat.S_ISFIFO(os.fstat(lease_reader).st_mode)
        or fcntl.fcntl(lease_reader, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY
        or os.get_inheritable(lease_reader)
    ):
        raise PreviewHold("only the close-on-exec read end may reach the lease")
    return {
        "argv": unit.root_argv,
        "stdin_fd": lease_reader,
        "stdout": "private-or-null",
        "stderr": "private-bounded",
        "close_fds": True,
        "pass_fds": (),
        "shell": False,
    }


class Adapter(Protocol):
    def dispatch(self, unit: UnitPlan, stdin_fd: int | None) -> None:
        """Initiate one nonblocking submission; never wait for activation under gate."""

    def active(self, role: str) -> bool:
        """Return current bounded status, without waiting."""


class NativeSystemdAdapter:
    """Closed entrypoint: no preparation flag or binding can activate a real unit."""

    def dispatch(self, unit: UnitPlan, stdin_fd: int | None) -> None:
        raise PreviewHold(
            "native submission CLOSED; independent preparation/launch review required"
        )

    def active(self, role: str) -> bool:
        raise PreviewHold("native inspection CLOSED in authored preparation")


class OwnerSession:
    """Sole writer, immutable deadline and serialized stop/submission, nonroot only."""

    def __init__(
        self, binding: Bindings, adapter: Adapter, clock=time.monotonic, budget_seconds=2700
    ):
        if os.geteuid() == 0 or binding.uid != os.getuid() or binding.gid != os.getgid():
            raise PreviewHold("owner handoff must match the current nonroot owner")
        self.binding = binding
        self.adapter = adapter
        self.clock = clock
        if not 0 < budget_seconds <= 2700:
            raise ValueError("finite owner lifetime must be <=2700 seconds")
        self._deadline = clock() + budget_seconds
        self.lock = threading.Lock()
        self.reader, self.writer = os.pipe2(os.O_CLOEXEC)
        self.stopping = False
        self.submitted: set[str] = set()
        self._closed = threading.Event()
        self._watcher = threading.Thread(target=self._expiry_guard, daemon=True)
        self._watcher.start()

    @property
    def deadline(self) -> float:
        return self._deadline

    def _expiry_guard(self) -> None:
        while not self._closed.is_set():
            remaining = self.deadline - self.clock()
            if remaining <= 0:
                self.close()
                return
            self._closed.wait(remaining)

    def _close_locked(self) -> None:
        self.stopping = True
        self._closed.set()
        for name in ("reader", "writer"):
            fd = getattr(self, name)
            if fd >= 0:
                os.close(fd)
                setattr(self, name, -1)

    def close(self) -> None:
        with self.lock:
            self._close_locked()

    def submit(self, role: str) -> UnitPlan:
        """Recheck immediately at submission; a previous ready check is not authority."""
        with self.lock:
            try:
                if self.stopping or self.writer < 0 or self.clock() >= self.deadline:
                    raise PreviewHold("stop latched or immutable deadline expired")
                if role in self.submitted:
                    raise PreviewHold("one submission only; no resumption/retry")
                if role != "lease" and not self.adapter.active("lease"):
                    raise PreviewHold("same live lease required")
                if role == "proxy" and not self.adapter.active("app"):
                    raise PreviewHold("same live application required")
                unit = plan(self.binding, role, self.deadline - self.clock())
                self.submitted.add(role)
                stdin_fd = self.reader if role == "lease" else None
                spawn_contract(unit, stdin_fd)
                self.adapter.dispatch(unit, stdin_fd)
                if role == "lease":
                    os.close(self.reader)
                    self.reader = -1
                return unit
            except BaseException:
                self._close_locked()
                raise

    def __enter__(self) -> OwnerSession:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
