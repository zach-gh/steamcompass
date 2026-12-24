"""Explicit authored-provider worker injection using the existing queues and fences.

No CLI/config selects these dependencies. Actual transports remain refused. The
activation check is inside the same transaction as each protected commit, and the
mock dispatch separately reserves its installation quota outside write transactions.
"""

import json
import sqlite3
from collections.abc import Callable

import httpx2 as httpx

from steamcompass.activation import ActivationRefused, Activations, Permit
from steamcompass.engine_models import Scope
from steamcompass.jobs import GuardDenied, Jobs
from steamcompass.price_jobs import PriceJobs
from steamcompass.repository import AccessDenied, Actor


def guarded_mock(
    coordinator: Activations,
    permit: Permit,
    slot: str,
    handler: Callable[[httpx.Request], httpx.Response],
) -> httpx.MockTransport:
    def send(request: httpx.Request) -> httpx.Response:
        with coordinator.store.database.transaction(write=True) as c:
            coordinator.check(c, permit, slot, synthetic_transport=True, reserve=True)
        # No transport or provider work occurs while the SQLite write lock is held.
        return handler(request)

    return httpx.MockTransport(send)


class ActivatedLibraryJobs(Jobs):
    def bind_activation(self, coordinator: Activations, permit: Permit) -> None:
        if (
            not (self.adapter.synthetic or self.adapter.owner)
            or permit.provider != "steam"
            or coordinator.store.database is not self.store.database
            or hasattr(self, "permit")
        ):
            raise ActivationRefused("actual transport closed")
        self.activation, self.permit = coordinator, permit

    def _authorization(
        self, c: sqlite3.Connection, actor: Actor, profile: int, scope: Scope
    ) -> str:
        return json.dumps(
            [
                super()._authorization(c, actor, profile, scope),
                self.permit.revision,
                self.permit.principal,
            ]
        )

    def _due(self, c: sqlite3.Connection) -> list[sqlite3.Row]:
        return c.execute(
            "SELECT * FROM sync_schedules WHERE due<=? AND profile_id=? AND "
            "principal=? AND scope=?",
            (
                self.clock(),
                self.permit.profile,
                self.permit.principal,
                self.permit.operation.removeprefix("steam."),
            ),
        ).fetchall()

    def _prerequisites(
        self, c: sqlite3.Connection, actor: Actor, profile: int, scope: Scope
    ) -> None:
        super()._prerequisites(c, actor, profile, scope)
        if (
            not hasattr(self, "permit")
            or self.permit.profile != profile
            or self.permit.principal != actor.user_id
            or self.permit.operation != scope.consent
        ):
            raise GuardDenied()

    def _check_key(self, c: sqlite3.Connection) -> None:
        # Validate inside the transaction. Acquire the vault lock to read the
        # actual synthetic value only after releasing the database lock.
        if not hasattr(self, "permit"):
            raise GuardDenied()
        try:
            self.activation.check(
                c, self.permit, "api-key", synthetic_transport=self.adapter.synthetic
            )
        except ActivationRefused:
            raise GuardDenied() from None


class ActivatedPriceJobs(PriceJobs):
    def bind_activations(self, coordinator: Activations, permits: tuple[Permit, ...]) -> None:
        if not self.adapter.synthetic or any(p.provider != "itad" for p in permits):
            raise ActivationRefused("actual transport closed")
        self.activation = coordinator
        self.permits = {(p.principal, p.profile): p for p in permits}

    def _guard(self, c: sqlite3.Connection, actor: Actor, pid: int, aid: int) -> tuple[str, int]:
        result = super()._guard(c, actor, pid, aid)
        permit = getattr(self, "permits", {}).get((actor.user_id, pid))
        if permit is None or permit.operation != "itad.pricing":
            raise AccessDenied()
        try:
            self.activation.check(c, permit, "api-key", synthetic_transport=self.adapter.synthetic)
        except ActivationRefused:
            raise AccessDenied() from None
        return result


def library_pump(jobs: ActivatedLibraryJobs) -> Callable[[], int]:
    if not (jobs.adapter.synthetic or jobs.adapter.owner):
        raise ActivationRefused("actual transport closed")

    def tick() -> int:
        jobs.recover()
        jobs.tick()
        with jobs.store.database.transaction() as c:
            permit = jobs.permit
            if jobs.activation.next_eligible(c, permit) > jobs.clock():
                return 0
            row = c.execute(
                "SELECT id FROM sync_jobs WHERE state='pending' AND eligible<=? "
                "AND profile_id=? AND principal=? AND scope=? ORDER BY created,id LIMIT 1",
                (
                    jobs.clock(),
                    permit.profile,
                    permit.principal,
                    permit.operation.removeprefix("steam."),
                ),
            ).fetchone()
        if row is None:
            return 0
        jobs.run(row[0])
        return 1

    return tick


def price_pump(jobs: ActivatedPriceJobs) -> Callable[[], int]:
    if not jobs.adapter.synthetic:
        raise ActivationRefused("actual transport closed")

    def tick() -> int:
        jobs.recover()
        jobs.tick()
        with jobs.store.database.transaction() as c:
            row = c.execute(
                "SELECT id FROM price_jobs WHERE state='pending' AND eligible<=? "
                "ORDER BY created,id LIMIT 1",
                (jobs.clock(),),
            ).fetchone()
        if row is None:
            return 0
        jobs.run(row[0])
        return 1

    return tick
