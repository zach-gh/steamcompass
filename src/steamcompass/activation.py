"""Fail-closed installation permission plus exact profile authorization coordinator.

Only authored contracts and injected synthetic transports can be exercised here.
Actual transport enablement requires a separately reviewed implementation; there is
no environment/config/credential switch that opens one.
"""

import hashlib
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

    def _contract(self, c: sqlite3.Connection, contract: sqlite3.Row, uid: int, pid: int) -> None:
        if not contract["synthetic"] or not contract["evidence"].startswith("authored:"):
            raise ActivationRefused("actual transport closed")

    def _transport(self, synthetic: bool) -> None:
        if not synthetic:
            raise ActivationRefused("actual transport closed")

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
        self._contract(c, contract, uid, pid)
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
        if provider == "steam" and operation == "steam.reviews":
            if slot:
                raise ActivationRefused("anonymous reviews only")
            stamp = "anonymous"
        else:
            if provider == "steam" and slot != "api-key":
                raise ActivationRefused("Steam API key required")
            stamp = self.vault.stamp(c, provider, slot)
            self.vault.validate_available(c, provider, slot)
        binding = authority(c, uid, pid, operation)
        if provider == "steam":
            sid = c.execute("SELECT steamid FROM steam_profiles WHERE id=?", (pid,)).fetchone()[0]
            binding = hashlib.sha256(json.dumps([binding, sid]).encode()).hexdigest()
        return contract, stamp, binding, int(state["epoch"])

    def enable(
        self, token: str, provider: str, operation: str, pid: int, slot: str, confirmation: str
    ) -> Permit:
        if confirmation != "ACTIVATE SYNTHETIC":
            raise ActivationRefused("operator authority required")
        try:
            with self.store.database.transaction(write=True) as c:
                s = self.auth._session(c, token, recent=True, admin=True)
                return self._enable(c, s.user_id, provider, operation, pid, slot)
        except CredentialError:
            raise ActivationRefused("credential unavailable") from None

    def _enable(
        self, c: sqlite3.Connection, uid: int, provider: str, operation: str, pid: int, slot: str
    ) -> Permit:
        contract, stamp, auth, epoch = self._check(c, uid, provider, operation, pid, slot)
        c.execute(
            "INSERT INTO provider_activations VALUES(?,?,?,?,?,?,?,?,1,1,?) "
            "ON CONFLICT(provider,operation,profile_id) DO UPDATE SET "
            "principal=excluded.principal,contract_revision=excluded.contract_revision,"
            "credential_stamp=excluded.credential_stamp,authority=excluded.authority,"
            "epoch=excluded.epoch,revision=revision+1,enabled=1,changed=excluded.changed",
            (
                provider,
                operation,
                uid,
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
        return Permit(provider, operation, pid, revision, uid)

    @staticmethod
    def _limits(c: sqlite3.Connection, provider: str) -> tuple[int, int]:
        # Changing operations must never buy a second allowance or an earlier reset.
        quota, window = c.execute(
            "SELECT min(quota),max(window) FROM provider_contracts WHERE provider=?",
            (provider,),
        ).fetchone()
        if not quota or not window:
            raise ActivationRefused()
        return quota, window

    def next_eligible(self, c: sqlite3.Connection, permit: Permit) -> float:
        quota, window = self._limits(c, permit.provider)
        budget = c.execute(
            "SELECT * FROM activation_budgets WHERE provider=?", (permit.provider,)
        ).fetchone()
        cooldown = c.execute(
            "SELECT next_attempt FROM provider_budget WHERE provider=?", (permit.provider,)
        ).fetchone()
        earliest = max(self.clock(), cooldown[0] if cooldown else 0.0)
        if budget:
            earliest = max(earliest, budget["next_attempt"])
            if budget["used"] >= quota:
                earliest = max(earliest, budget["window_started"] + window)
        return earliest

    @staticmethod
    def defer(c: sqlite3.Connection, provider: str, until: float) -> None:
        c.execute(
            "INSERT INTO provider_budget VALUES(?,?) ON CONFLICT(provider) "
            "DO UPDATE SET next_attempt=max(next_attempt,excluded.next_attempt)",
            (provider, until),
        )
        c.execute(
            "UPDATE activation_budgets SET next_attempt=max(next_attempt,?) WHERE provider=?",
            (until, provider),
        )

    def check(
        self,
        c: sqlite3.Connection,
        permit: Permit,
        slot: str,
        *,
        synthetic_transport: bool,
        reserve: bool = False,
    ) -> None:
        self._transport(synthetic_transport)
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
                quota, window = self._limits(c, permit.provider)
                fresh = not budget or now >= budget["window_started"] + window
                # A backward wall clock never resets allowance or shortens cooldown.
                used = 0 if fresh else budget["used"]
                if used >= quota:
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
