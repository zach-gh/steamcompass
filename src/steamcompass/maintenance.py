"""Trusted local maintenance locks for services and operator commands."""

import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from steamcompass.credentials import CredentialError, directory, regular


class MaintenanceError(Exception):
    def __init__(self) -> None:
        super().__init__("Maintenance refused; check protected storage and stopped services")


@contextmanager
def service_lock(path: Path, *, exclusive: bool = False) -> Iterator[None]:
    """Hold for service lifetime or offline replacement; lock file is never replaced."""
    from steamcompass.filesystem import local_filesystem

    fd = -1
    lock_path = path.with_name(path.name + ".service.lock")
    try:
        try:
            with directory(path.parent) as parent:
                local_filesystem(path)
                local_filesystem(lock_path)
                fd = os.open(
                    lock_path.name,
                    os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=parent,
                )
                regular(fd)
                fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except (OSError, CredentialError):
            raise MaintenanceError() from None
        yield
    finally:
        if fd >= 0:
            os.close(fd)
