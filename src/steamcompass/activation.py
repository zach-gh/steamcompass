"""Fail-closed installation permission plus exact profile authorization coordinator.

Only authored contracts and injected synthetic transports can be exercised here.
Actual transport enablement requires a separately reviewed implementation; there is
no environment/config/credential switch that opens one.
"""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, Vault
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.stewardship import NOTICE_VERSION


class ActivationRefused(Exception):
    def __init__(self, reason: str = "unqualified") -> None:
        self.reason = reason
        super().__init__("Provider activation " + reason)


@dataclass(frozen=True)
class Permit:
    provider: str
    operation: str
    profile: int
    revision: int
    principal: int


def authority(c: sqlite3.Connection, uid: int, pid: int, scope: str) -> str:
    values = []
    for kind, principal, profile, key in (
        ("identity", uid, 0, ""),
        ("assignment", uid, pid, ""),
        ("consent", 0, pid, scope),
    ):
        row = c.execute(
            "SELECT revision FROM authorization_revisions WHERE kind=? AND principal=? "
            "AND profile_id=? AND scope=?",
            (kind, principal, profile, key),
        ).fetchone()
        values.append(row[0] if row else 0)
    # Local storage consent is an independent prerequisite for every external operation.
    local = c.execute(
        "SELECT revision FROM authorization_revisions WHERE kind='consent' "
        "AND principal=0 AND profile_id=? AND scope='local.profile'",
        (pid,),
    ).fetchone()
    values.append(local[0] if local else 0)
    return json.dumps(values)


class Activations:
    def __init__(self, store: Store, auth: Auth, vault: Vault, clock: Callable[[], float]) -> None:
        self.store, self.auth, self.vault, self.clock = store, auth, vault, clock

    def _check(
        self, c: sqlite3.Connection, uid: int, provider: str, operation: str, pid: int, slot: str
    ) -> tuple[sqlite3.Row, str, str, int]:
        self.store._authorize(c, Actor(uid, self.store._authority), pid)
        state = c.execute("SELECT * FROM operation_state").fetchone()
        contract = c.execute(
            "SELECT * FROM provider_contracts WHERE provider=? AND operation=?",
            (provider, operation),
        ).fetchone()
        if state["maintenance"]:
            raise ActivationRefused("maintenance review required")
        if not contract or contract["expires"] <= self.clock():
            raise ActivationRefused("unqualified")
        if not contract["synthetic"] or not contract["evidence"].startswith("authored:"):
            raise ActivationRefused("actual transport closed")
        if not contract["permission"] or not contract["retention"]:
            raise ActivationRefused("permission or retention unresolved")
        for scope in ("local.profile", operation):
            consent = c.execute(
                "SELECT status,notice_version,confirmation FROM profile_consent "
                "WHERE profile_id=? AND scope=?",
                (pid, scope),
            ).fetchone()
            if (
                not consent
                or consent["status"] != "granted"
                or not consent["confirmation"]
                or (scope != "local.profile" and consent["notice_version"] != NOTICE_VERSION)
            ):
                raise ActivationRefused("consent required")
        stamp = self.vault.stamp(c, provider, slot)
        self.vault.validate_available(c, provider, slot)
        return contract, stamp, authority(c, uid, pid, operation), int(state["epoch"])

    def enable(
        self, token: str, provider: str, operation: str, pid: int, slot: str, confirmation: str
    ) -> Permit:
        if confirmation != "ACTIVATE SYNTHETIC":
            raise ActivationRefused("operator authority required")
        try:
            with self.store.database.transaction(write=True) as c:
                s = self.auth._session(c, token, recent=True, admin=True)
                contract, stamp, auth, epoch = self._check(
                    c, s.user_id, provider, operation, pid, slot
                )
                c.execute(
                    "INSERT INTO provider_activations VALUES(?,?,?,?,?,?,?,?,1,1,?) "
                    "ON CONFLICT(provider,operation,profile_id) DO UPDATE SET "
                    "principal=excluded.principal,contract_revision=excluded.contract_revision,"
                    "credential_stamp=excluded.credential_stamp,authority=excluded.authority,"
                    "epoch=excluded.epoch,revision=revision+1,enabled=1,changed=excluded.changed",
                    (
                        provider,
                        operation,
                        s.user_id,
                        pid,
                        contract["revision"],
                        stamp,
                        auth,
                        epoch,
                        self.clock(),
                    ),
                )
                revision = c.execute(
                    "SELECT revision FROM provider_activations WHERE provider=? "
                    "AND operation=? AND profile_id=?",
                    (provider, operation, pid),
                ).fetchone()[0]
                return Permit(provider, operation, pid, revision, s.user_id)
        except CredentialError:
            raise ActivationRefused("credential unavailable") from None

    def check(
        self,
        c: sqlite3.Connection,
        permit: Permit,
        slot: str,
        *,
        synthetic_transport: bool,
        reserve: bool = False,
    ) -> None:
        if not synthetic_transport:
            raise ActivationRefused("actual transport closed")
        try:
            contract, stamp, auth, epoch = self._check(
                c, permit.principal, permit.provider, permit.operation, permit.profile, slot
            )
            activation = c.execute(
                "SELECT * FROM provider_activations WHERE provider=? AND "
                "operation=? AND profile_id=?",
                (permit.provider, permit.operation, permit.profile),
            ).fetchone()
            if (
                not activation
                or not activation["enabled"]
                or activation["revision"] != permit.revision
                or activation["epoch"] != epoch
                or activation["contract_revision"] != contract["revision"]
                or activation["principal"] != permit.principal
                or activation["credential_stamp"] != stamp
                or activation["authority"] != auth
            ):
                raise ActivationRefused("authorization changed")
            if reserve:
                now = self.clock()
                budget = c.execute(
                    "SELECT * FROM activation_budgets WHERE provider=?", (permit.provider,)
                ).fetchone()
                if budget and budget["next_attempt"] > now:
                    raise ActivationRefused("cooldown")
                fresh = not budget or now >= budget["window_started"] + contract["window"]
                # A backward wall clock never resets allowance or shortens cooldown.
                used = 0 if fresh else budget["used"]
                if used >= contract["quota"]:
                    raise ActivationRefused("quota exhausted")
                c.execute(
                    "INSERT INTO activation_budgets VALUES(?,?,?,?) ON CONFLICT(provider) "
                    "DO UPDATE SET window_started=excluded.window_started,used=excluded.used,"
                    "next_attempt=excluded.next_attempt",
                    (
                        permit.provider,
                        now if fresh else budget["window_started"],
                        used + 1,
                        now + 1,
                    ),
                )
        except (CredentialError, AccessDenied):
            raise ActivationRefused("credential or authority unavailable") from None
