"""One explicit worker process, durable maintenance schedules and bounded restart recovery."""

import fcntl
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, directory, regular
from steamcompass.database import Database
from steamcompass.maintenance import MaintenanceError, service_lock
from steamcompass.records import integer
from steamcompass.recovery import RecoveryError, backup
from steamcompass.repository import AccessDenied
from steamcompass.stewardship import retain

LEASE = 300


@contextmanager
def worker_lock(path: Path) -> Iterator[None]:
    fd = -1
    try:
        with service_lock(path), directory(path.parent) as parent:
            fd = os.open(
                path.name + ".worker.lock",
                os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent,
            )
            regular(fd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
    except (OSError, CredentialError):
        raise MaintenanceError() from None
    finally:
        if fd >= 0:
            os.close(fd)


class Operations:
    def __init__(
        self,
        database: Database,
        backup_directory: Path | None = None,
        *,
        clock: Callable[[], float] = time.time,
        synthetic_pumps: tuple[Callable[[], int], ...] = (),
        backup_copies: int = 14,
    ) -> None:
        self.database, self.backup_directory, self.clock = database, backup_directory, clock
        self.synthetic_pumps = synthetic_pumps
        self._startup = True
        integer(backup_copies, 365)
        self.backup_copies = backup_copies

    def configure(self, token: str, kind: str, enabled: bool, hours: int) -> None:
        integer(hours, 168)
        if kind not in ("backup", "retention") or type(enabled) is not bool:
            raise AccessDenied()
        with self.database.transaction(write=True) as c:
            Auth(self.database)._session(c, token, recent=True, admin=True)
            c.execute(
                "UPDATE maintenance_schedules SET enabled=?,cadence=?,due=?,fence=fence+1,"
                "lease=NULL,outcome='configured' WHERE kind=?",
                (int(enabled), hours * 3600, self.clock(), kind),
            )

    def tick(self) -> int:
        now = self.clock()
        with self.database.transaction(write=True) as c:
            if c.execute("SELECT maintenance FROM operation_state").fetchone()[0]:
                return 0
            if self._startup:
                # D-067. Fence pre-upgrade work once per worker, before any
                # maintenance snapshot. Preserve settings, events and history.
                c.execute(
                    "UPDATE provider_activations SET enabled=0,revision=revision+1,changed=? "
                    "WHERE provider='itad' AND enabled=1",
                    (now,),
                )
                c.execute(
                    "UPDATE price_schedules SET authorization='retired' "
                    "WHERE authorization!='retired'"
                )
                c.execute(
                    "UPDATE price_jobs SET state='cancelled',outcome='retired',"
                    "lease=NULL,fence=fence+1 WHERE state IN ('pending','running')"
                )
                c.execute(
                    "UPDATE delivery_outbox SET "
                    "state=CASE WHEN state='running' THEN 'ambiguous' ELSE 'cancelled' END,"
                    "outcome='retired',lease=NULL,fence=fence+1 "
                    "WHERE state IN ('pending','running') AND event_id IN "
                    "(SELECT id FROM price_events)"
                )
            c.execute(
                "UPDATE maintenance_schedules SET lease=NULL,fence=fence+1,"
                "due=min(due,?),outcome='interrupted' WHERE lease<=?",
                (now + 60, now),
            )
            jobs = [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM maintenance_schedules "
                    "WHERE enabled=1 AND lease IS NULL AND due<=? ORDER BY due,kind LIMIT 2",
                    (now,),
                )
            ]
            for job in jobs:
                c.execute(
                    "UPDATE maintenance_schedules SET lease=?,fence=fence+1,last_attempt=?,"
                    "due=?,outcome='running' WHERE kind=?",
                    (now + LEASE, now, now + job["cadence"], job["kind"]),
                )
                job["fence"] += 1
        self._startup = False
        for job in jobs:
            outcome = "successful"
            try:
                if job["kind"] == "backup":
                    if self.backup_directory is None:
                        outcome = "unconfigured"
                    else:
                        backup(
                            self.database,
                            self.backup_directory,
                            retain=self.backup_copies,
                            now=self.clock(),
                            schedule_fence=job["fence"],
                        )
                else:
                    retain(self.database, self.clock())
            except (RecoveryError, AccessDenied):
                outcome = "failed"
            with self.database.transaction(write=True) as c:
                # Stale/disabled/reconfigured worker cannot report a new success.
                c.execute(
                    "UPDATE maintenance_schedules SET lease=NULL,outcome=?,"
                    "last_success=CASE WHEN ?='successful' THEN ? ELSE last_success END "
                    "WHERE kind=? AND fence=? AND lease>? AND enabled=1",
                    (outcome, outcome, self.clock(), job["kind"], job["fence"], self.clock()),
                )
        return len(jobs) + sum(pump() for pump in self.synthetic_pumps)
