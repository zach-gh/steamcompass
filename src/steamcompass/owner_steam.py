"""Private LIB-01 composition. Operator declarations cannot supply a release policy."""

import hashlib
import json
import math
import sqlite3
from typing import Any

from steamcompass import owner_https
from steamcompass.activation import ActivationRefused, Activations, Permit
from steamcompass.auth import Auth
from steamcompass.config import Settings
from steamcompass.credentials import ProtectedVault
from steamcompass.database import Database
from steamcompass.engine_models import Outcome
from steamcompass.jobs import Gate
from steamcompass.orchestration import ActivatedLibraryJobs
from steamcompass.records import steamid
from steamcompass.repository import AccessDenied, Store
from steamcompass.steam import SteamAdapter
from steamcompass.steam_workflow import LIBRARY, SteamWorkflow, _permit
from steamcompass.stewardship import NOTICE_VERSION, cancel_steam

QUOTA = 60
WINDOW = 86400
_SLOTS = tuple(f"steam:owner:{i}" for i in range(QUOTA))


class OwnerActivations(Activations):
    settings: Settings

    @staticmethod
    def _next_slot(c: sqlite3.Connection) -> tuple[str | None, float]:
        # Each installation-wide allowance has its own 24-hour cooldown. Store
        # only these bounded deadlines, independent of jobs, profiles and keys.
        deadlines = dict(
            c.execute(
                "SELECT provider,next_attempt FROM provider_budget "
                "WHERE provider GLOB 'steam:owner:*' LIMIT ?",
                (QUOTA + 1,),
            )
        )
        if not deadlines:
            # A legacy fixed-window counter cannot reconstruct the spend times.
            # Wait out the entire period from the last recorded interval.
            legacy = c.execute(
                "SELECT max(window_started,next_attempt) FROM activation_budgets "
                "WHERE provider='steam' AND used>0"
            ).fetchone()
            return None, legacy[0] + WINDOW if legacy else 0.0
        if deadlines.keys() != set(_SLOTS) or any(
            not math.isfinite(t) or t < 0 for t in deadlines.values()
        ):
            raise ActivationRefused("invalid Steam accounting")
        slot = min(_SLOTS, key=deadlines.__getitem__)
        return slot, deadlines[slot]

    def next_eligible(self, c: sqlite3.Connection, permit: Permit) -> float:
        _, available = self._next_slot(c)
        return max(super().next_eligible(c, permit), available)

    def check(
        self,
        c: sqlite3.Connection,
        permit: Permit,
        slot: str,
        *,
        synthetic_transport: bool,
        reserve: bool = False,
    ) -> None:
        if reserve:
            # Recheck inside the dispatcher's BEGIN IMMEDIATE. The earlier
            # eligibility read cannot reserve capacity for a concurrent worker.
            if not c.in_transaction:
                raise ActivationRefused("transaction required")
            name, available = self._next_slot(c)
            now = self.clock()
            if available > now:
                raise ActivationRefused("rolling Steam allowance exhausted")
        # Retain the independent, potentially stricter contract and spacing
        # checks. Both debits commit together before any HTTP attempt.
        super().check(c, permit, slot, synthetic_transport=synthetic_transport, reserve=reserve)
        if reserve:
            if name is None:
                # Initialize the entire pool at once so a lost row fails closed.
                c.executemany("INSERT INTO provider_budget VALUES(?,0)", ((key,) for key in _SLOTS))
                name = _SLOTS[0]
            c.execute(
                "UPDATE provider_budget SET next_attempt=? WHERE provider=?",
                (now + WINDOW, name),
            )

    def policy(self) -> owner_https.OwnerPolicy:
        policy = owner_https.reviewed_policy()
        if (
            policy is None
            or not policy.revision
            or not policy.expires > self.clock()
            or not self.settings.storage_countries
            or not self.settings.steam_enabled
            or self.settings.runtime_mode != "production"
            or type(self.vault) is not ProtectedVault
        ):
            raise ActivationRefused("owner operation closed")
        return policy

    def _transport(self, synthetic: bool) -> None:
        if synthetic:
            raise ActivationRefused()
        self.policy()

    def evidence(self, c: sqlite3.Connection, uid: int, pid: int, op: str) -> str:
        policy = self.policy()
        if (
            op not in {s.consent for s in LIBRARY.values()}
            or c.execute("SELECT 1 FROM app_users WHERE enabled=1 AND id<>?", (uid,)).fetchone()
            or c.execute(
                "SELECT 1 FROM provider_activations WHERE provider='steam' AND enabled=1 "
                "AND (profile_id<>? OR principal<>?)",
                (pid, uid),
            ).fetchone()
        ):
            raise ActivationRefused("single owner required")
        sid = c.execute("SELECT steamid FROM steam_profiles WHERE id=?", (pid,)).fetchone()[0]
        binding = [
            policy.revision,
            policy.scheduled,
            self.settings.canonical_origin,
            self.settings.storage_countries,
            self.settings.backup_copies,
            NOTICE_VERSION,
            uid,
            pid,
            sid,
            op,
        ]
        return "owner-v1:" + hashlib.sha256(json.dumps(binding).encode()).hexdigest()

    def _contract(self, c: sqlite3.Connection, contract: sqlite3.Row, uid: int, pid: int) -> None:
        op = contract["operation"]
        proof = self.evidence(c, uid, pid, op)
        consent = c.execute(
            "SELECT confirmation FROM profile_consent WHERE profile_id=? AND scope=?", (pid, op)
        ).fetchone()
        if (
            contract["provider"] != "steam"
            or contract["synthetic"]
            or contract["evidence"] != proof
            or contract["expires"] != self.policy().expires
            or contract["quota"] != QUOTA
            or contract["window"] != WINDOW
            or not consent
            or consent[0] != proof
        ):
            raise ActivationRefused("review owner settings")


class _OwnerKey:
    def __init__(self, coordinator: OwnerActivations, stamp: str):
        self.coordinator, self.stamp = coordinator, stamp

    def key(self) -> str:
        self.coordinator.policy()
        return self.coordinator.vault._resolve_dispatch_secret(
            "steam", "api-key", expected_stamp=self.stamp
        ).value


class _OwnerJobs(ActivatedLibraryJobs):
    def _retry(self, c: sqlite3.Connection, row: sqlite3.Row) -> bool:
        policy = owner_https.reviewed_policy()
        return bool(
            policy
            and policy.scheduled
            and c.execute(
                "SELECT 1 FROM sync_schedules WHERE principal=? AND profile_id=? AND scope=?",
                (row["principal"], row["profile_id"], row["scope"]),
            ).fetchone()
        )

    def _due(self, c: sqlite3.Connection) -> list[sqlite3.Row]:
        policy = owner_https.reviewed_policy()
        return super()._due(c) if policy and policy.scheduled else []

    def _finish(self, c: sqlite3.Connection, job: str, fence: int, outcome: Outcome) -> None:
        # The parent verifies the current activation, credential generation and job
        # fence under this write lock. A late denial cannot cancel a new key.
        super()._finish(c, job, fence, outcome)
        if outcome == Outcome.DENIED:
            for scope in LIBRARY.values():
                cancel_steam(c, self.permit.profile, scope.consent, self.clock())


class OwnerWorkflow(SteamWorkflow):
    coordinator: OwnerActivations

    def __init__(self, store: Store, auth: Auth, vault: ProtectedVault, settings: Settings):
        if (
            type(vault) is not ProtectedVault
            or settings.runtime_mode != "production"
            or vault.db is not store.database
            or vault.auth is not auth
            or auth.db is not store.database
            or settings.database_path != store.database.path
            or settings.credential_directory != vault.path
            or vault.files.get(("steam", "api-key")) != settings.steam_key_file
        ):
            raise ActivationRefused()
        super().__init__(store, auth, vault)
        self.coordinator = OwnerActivations(store, auth, vault, auth.clock)
        self.coordinator.settings = settings

    def available(self, kind: str) -> bool:
        try:
            self.coordinator.policy()
            return kind in LIBRARY
        except ActivationRefused:
            return False

    def authorize(
        self,
        token: str,
        pid: int,
        kind: str,
        grant: bool,
        owner: bool,
        confirmation: str,
        *,
        identity: str = "",
        registered: bool = False,
    ) -> None:
        if kind not in LIBRARY or type(grant) is not bool:
            raise AccessDenied()
        if grant and (
            not self.available(kind)
            or owner is not True
            or registered is not True
            or confirmation != "CONNECT OWNER"
        ):
            raise AccessDenied()
        self._record(token, pid, kind, grant, identity)

    def _prepare(
        self, c: sqlite3.Connection, uid: int, pid: int, operation: str, identity: str | None
    ) -> str:
        policy = self.coordinator.policy()
        sid = steamid(identity or "")
        # Public universe, individual account, desktop instance and nonzero account ID.
        if (
            int(sid) >> 32 != 0x01100001
            or not int(sid) & 0xFFFFFFFF
            or not c.execute(
                "SELECT 1 FROM steam_profiles WHERE id=? AND steamid=?", (pid, sid)
            ).fetchone()
        ):
            raise ActivationRefused("check account identity")
        proof = self.coordinator.evidence(c, uid, pid, operation)
        c.execute(
            "INSERT INTO provider_contracts VALUES('steam',?,1,?,?,0,1,1,?,?) "
            "ON CONFLICT(provider,operation) DO UPDATE SET evidence=excluded.evidence,"
            "expires=excluded.expires,synthetic=0,permission=1,retention=1,"
            "quota=excluded.quota,window=excluded.window",
            (operation, proof, policy.expires, QUOTA, WINDOW),
        )
        return proof

    def request(
        self, token: str, pid: int, kind: str, *, appid: int | None = None, hours: int | None = None
    ) -> None:
        if hours and not self.coordinator.policy().scheduled:
            raise AccessDenied()
        super().request(token, pid, kind, appid=appid, hours=hours)

    def _library(self, row: sqlite3.Row) -> ActivatedLibraryJobs:
        permit = _permit(row)
        self.coordinator.policy()
        scope = next(scope for scope in LIBRARY.values() if scope.consent == permit.operation)

        def reserve(sid: str) -> None:
            with self.store.database.transaction(write=True) as c:
                if not c.execute(
                    "SELECT 1 FROM steam_profiles WHERE id=? AND steamid=?", (permit.profile, sid)
                ).fetchone():
                    raise ActivationRefused()
                self.coordinator.check(
                    c, permit, "api-key", synthetic_transport=False, reserve=True
                )

        adapter = SteamAdapter(owner_https.OwnerHTTPS(scope, reserve), clock=self.auth.clock)
        gate = Gate(
            configured=True,
            owner_enabled=True,
            credentials=_OwnerKey(self.coordinator, row["credential_stamp"]),
        )
        jobs = _OwnerJobs(self.store, adapter, gate, clock=self.auth.clock)
        jobs.bind_activation(self.coordinator, permit)
        return jobs

    def status(self, token: str, pid: int) -> dict[str, Any]:
        data = super().status(token, pid)
        data["owner_ready"] = self.available("owned")
        data["scheduled"] = data["owner_ready"] and self.coordinator.policy().scheduled
        return data


def owner_worker(db: Database, settings: Settings) -> OwnerWorkflow | None:
    if (
        settings.runtime_mode != "production"
        or not settings.steam_enabled
        or owner_https.reviewed_policy() is None
    ):
        return None
    assert settings.credential_directory
    auth = Auth(db)
    files = {("steam", "api-key"): settings.steam_key_file} if settings.steam_key_file else {}
    return OwnerWorkflow(
        Store(db), auth, ProtectedVault(db, auth, settings.credential_directory, files), settings
    )
