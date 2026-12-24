"""Steam profile controls and worker plumbing shared with the gated owner workflow."""

import sqlite3
from collections.abc import Callable
from typing import Any, cast

import httpx2 as httpx

from steamcompass.activation import ActivationRefused, Activations, Permit
from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, Vault, synthetic
from steamcompass.engine_models import Scope, iso
from steamcompass.enrichment_jobs import EnrichmentJobs
from steamcompass.enrichment_provider import EnrichmentAdapter
from steamcompass.jobs import Gate, GuardDenied
from steamcompass.orchestration import ActivatedLibraryJobs, guarded_mock, library_pump
from steamcompass.records import ValidationError, integer
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.steam import SteamAdapter
from steamcompass.stewardship import NOTICE_VERSION, cancel_steam

LIBRARY = {"owned": Scope(), "recent": Scope("recent")}
OPERATIONS = {
    **{kind: scope.consent for kind, scope in LIBRARY.items()},
    "reviews": "steam.reviews",
    "achievements": "steam.achievements",
}
LABELS = {
    "owned": "Owned games",
    "recent": "Recently played",
    "reviews": "Aggregate reviews",
    "achievements": "Achievement progress",
}
HELP = {
    "owned": "Adds names and playtime. Excludes played free games outside the owned list.",
    "recent": "Checks up to 100 recent games. Missing activity stays unknown.",
    "reviews": "Anonymous summary per library AppID. Individual reviews are discarded.",
    "achievements": "Checks one game's unlocks. Manual completion stays separate.",
}
OUTCOME = {
    "complete": "Complete",
    "valid_empty": "No games returned. Existing records kept.",
    "partial": "Partial results. Check visibility and try again later.",
    "ambiguous_empty": "No reliable game count. Check profile visibility.",
    "private_or_unavailable": "Check profile visibility or try again later.",
    "auth_or_permission_denied": "Review the API key and profile access.",
    "rate_limited": "Rate limited. Wait for the cooldown.",
    "interrupted": "Interrupted. Request a new refresh.",
    "invalid_response": "Unexpected response. Retained data may be stale.",
    "transient_failure": "Temporary failure. Check the next attempt.",
    "timeout": "Timed out. Check the next attempt.",
    "unsupported_or_unavailable": "Support unknown. No progress inferred.",
    "denied": "Review the API key and profile access.",
    "invalid": "Unexpected response. Retained data may be stale.",
    "transient": "Temporary failure. Check the next attempt.",
    "unsupported": "Unsupported for this game.",
    "cancelled": "Cancelled. Review authorization.",
    "unavailable": "Unavailable. Check access and try later.",
    "no_achievements": "No achievements listed.",
    "cached": "Using a recent summary.",
    "available": "Available",
    "successful": "Complete",
    "running": "Checking now",
    "pending": "Queued",
    "disabled": "Off",
    "not_configured": "Check the credential.",
}


def _permit(row: sqlite3.Row) -> Permit:
    return Permit("steam", row["operation"], row["profile_id"], row["revision"], row["principal"])


def _slot(operation: str) -> str:
    return "" if operation == "steam.reviews" else "api-key"


class _Key:
    def __init__(self, vault: Vault, stamp: str) -> None:
        self.vault, self.stamp = vault, stamp

    def key(self) -> str | None:
        try:
            value = self.vault.dispatch_secret(
                "steam", "api-key", mock=True, expected_stamp=self.stamp
            ).value
            synthetic(value)
            return value if len(value) <= 128 else None
        except CredentialError:
            return None


class SteamWorkflow:
    def __init__(
        self,
        store: Store,
        auth: Auth,
        vault: Vault,
        handler: Callable[[httpx.Request], httpx.Response] | None = None,
    ) -> None:
        if handler is not None and (type(vault) is not Vault or vault.files):
            raise ActivationRefused("isolated synthetic credentials required")
        self.store, self.auth, self.handler = store, auth, handler
        self.coordinator = Activations(store, auth, vault, auth.clock)

    def available(self, kind: str) -> bool:
        return self.handler is not None and kind in OPERATIONS

    def _check(self, c: sqlite3.Connection, permit: Permit) -> None:
        self.coordinator.check(
            c, permit, _slot(permit.operation), synthetic_transport=self.handler is not None
        )

    def authorize(
        self, token: str, pid: int, kind: str, grant: bool, owner: bool, confirmation: str
    ) -> None:
        if self.handler is None or not self.available(kind) or type(grant) is not bool:
            raise AccessDenied()
        if grant and (owner is not True or confirmation != "ACTIVATE SYNTHETIC"):
            raise AccessDenied()
        self._record(token, pid, kind, grant, None)

    def _prepare(
        self, c: sqlite3.Connection, uid: int, pid: int, operation: str, identity: str | None
    ) -> str:
        if identity is not None or self.handler is None:
            raise AccessDenied()
        return "owner-confirmed"

    def _record(self, token: str, pid: int, kind: str, grant: bool, identity: str | None) -> None:
        operation = OPERATIONS[kind]
        now = self.auth.clock()
        with self.store.database.transaction(write=True) as c:
            session = self.auth._session(c, token, recent=True, admin=True)
            self.store._authorize(c, Actor(session.user_id, self.store._authority), pid)
            confirmation = (
                self._prepare(c, session.user_id, pid, operation, identity)
                if grant
                else "operator-revoked"
            )
            cancel_steam(c, pid, operation, now)
            c.execute(
                "INSERT INTO profile_consent VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(profile_id,scope) DO UPDATE SET status=excluded.status,"
                "changed_at=excluded.changed_at,notice_version=excluded.notice_version,"
                "confirmation=excluded.confirmation",
                (
                    pid,
                    operation,
                    "granted" if grant else "revoked",
                    iso(now),
                    NOTICE_VERSION,
                    confirmation,
                ),
            )
            if grant:
                self.coordinator._enable(
                    c, session.user_id, "steam", operation, pid, _slot(operation)
                )
                if kind in LIBRARY:
                    # Initial request and its authorization commit together.
                    actor = Actor(session.user_id, self.store._authority)
                    row = self._row(c, pid, operation)
                    self._library(row)._submit(c, actor, pid, LIBRARY[kind])

    @staticmethod
    def _row(c: sqlite3.Connection, pid: int, operation: str) -> sqlite3.Row:
        row = c.execute(
            "SELECT * FROM provider_activations WHERE enabled=1 AND "
            "provider='steam' AND profile_id=? AND operation=?",
            (pid, operation),
        ).fetchone()
        if row is None:
            raise ActivationRefused()
        return cast(sqlite3.Row, row)

    def _library(self, row: sqlite3.Row) -> ActivatedLibraryJobs:
        if self.handler is None:
            raise AccessDenied()
        permit = _permit(row)
        adapter = SteamAdapter(
            guarded_mock(self.coordinator, permit, "api-key", self.handler), clock=self.auth.clock
        )
        key = _Key(self.coordinator.vault, row["credential_stamp"])
        jobs = ActivatedLibraryJobs(
            self.store, adapter, Gate(True, True, key), clock=self.auth.clock
        )
        jobs.bind_activation(self.coordinator, permit)
        return jobs

    def _enrichment(self, row: sqlite3.Row) -> EnrichmentJobs:
        if self.handler is None:
            raise AccessDenied()
        adapter = EnrichmentAdapter(httpx.MockTransport(self.handler), clock=self.auth.clock)
        jobs = EnrichmentJobs(self.store, adapter, clock=self.auth.clock)
        jobs.bind_activation(self.coordinator, _permit(row))
        return jobs

    def request(
        self, token: str, pid: int, kind: str, *, appid: int | None = None, hours: int | None = None
    ) -> None:
        if not self.available(kind):
            raise AccessDenied()
        with self.store.database.transaction(write=hours == 0) as c:
            session = self.auth._session(c, token, admin=True, recent=hours is not None)
            actor = Actor(session.user_id, self.store._authority)
            self.store._authorize(c, actor, pid)
            row = self._row(c, pid, OPERATIONS[kind])
            if row["principal"] != session.user_id:
                raise AccessDenied()
            if hours == 0 and kind in LIBRARY:
                c.execute(
                    "DELETE FROM sync_schedules WHERE profile_id=? AND scope=?",
                    (pid, LIBRARY[kind].key),
                )
                return
            self._check(c, _permit(row))
        if kind in LIBRARY and appid is None:
            jobs = self._library(row)
            if hours is None:
                jobs.submit(actor, pid, LIBRARY[kind])
            else:
                jobs.schedule(actor, pid, LIBRARY[kind], integer(hours, 168) * 3600)
        elif kind not in LIBRARY and appid is not None and hours is None:
            self._enrichment(row).submit(actor, pid, appid, kind)
        else:
            raise ValidationError("invalid refresh")

    def tick(self) -> int:
        if not any(self.available(k) for k in OPERATIONS):
            return 0
        with self.store.database.transaction() as c:
            rows = c.execute(
                "SELECT * FROM provider_activations WHERE provider='steam' "
                "AND enabled=1 ORDER BY changed,profile_id,operation"
            ).fetchall()
        count = 0
        for row in rows:
            permit = _permit(row)
            if not any(
                op == permit.operation and self.available(k) for k, op in OPERATIONS.items()
            ):
                continue
            try:
                with self.store.database.transaction() as c:
                    self._check(c, permit)
                if permit.operation in ("steam.reviews", "steam.achievements"):
                    count += self._enrichment(row).pump()
                else:
                    count += library_pump(self._library(row))()
            except (ActivationRefused, AccessDenied, CredentialError, GuardDenied):
                with self.store.database.transaction(write=True) as c:
                    current = c.execute(
                        "SELECT revision FROM provider_activations WHERE "
                        "provider='steam' AND operation=? AND profile_id=?",
                        (permit.operation, permit.profile),
                    ).fetchone()
                    if current and current[0] == permit.revision:
                        cancel_steam(c, permit.profile, permit.operation, self.auth.clock())
        return count

    def status(self, token: str, pid: int) -> dict[str, Any]:
        with self.store.database.transaction() as c:
            s = self.auth._session(c, token)
            self.store._authorize(c, Actor(s.user_id, self.store._authority), pid)
            admin = s.role == "admin"
            sid = c.execute("SELECT steamid FROM steam_profiles WHERE id=?", (pid,)).fetchone()[0]
            items = []
            for kind, op in OPERATIONS.items():
                scope = op.removeprefix("steam.")
                consent = c.execute(
                    "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?", (pid, op)
                ).fetchone()
                item: dict[str, Any] = dict(
                    kind=kind,
                    label=LABELS[kind],
                    help=HELP[kind],
                    library=kind in LIBRARY,
                    consent=consent[0] if consent else "not granted",
                    active=False,
                    enabled=False,
                    attention=False,
                )
                if self.available(kind):
                    contract = c.execute(
                        "SELECT expires FROM provider_contracts "
                        "WHERE provider='steam' AND operation=?",
                        (op,),
                    ).fetchone()
                    item["expires"] = contract[0] if contract else 0
                    item["expired"] = item["expires"] <= self.auth.clock()
                    try:
                        permit = _permit(self._row(c, pid, op))
                        self._check(c, permit)
                        item["active"] = True
                        item["enabled"] = admin and permit.principal == s.user_id
                        item["available"] = self.coordinator.next_eligible(c, permit)
                    except ActivationRefused:
                        item["attention"] = item["consent"] == "granted"
                if kind in LIBRARY:
                    item["schedule"] = c.execute(
                        "SELECT cadence,due FROM sync_schedules "
                        "WHERE profile_id=? AND scope=? AND principal=?",
                        (pid, scope, permit.principal if item["active"] else s.user_id),
                    ).fetchone()
                    health = c.execute(
                        "SELECT last_attempt,last_success,outcome FROM sync_health "
                        "WHERE profile_id=? AND scope=?",
                        (pid, scope),
                    ).fetchone()
                    pending = c.execute(
                        "SELECT state,eligible FROM sync_jobs WHERE profile_id=? "
                        "AND scope=? AND state IN ('pending','running')",
                        (pid, scope),
                    ).fetchone()
                else:
                    health = c.execute(
                        "SELECT appid,last_attempt,last_success,outcome FROM "
                        "enrichment_health WHERE profile_id=? AND kind=? "
                        "ORDER BY last_attempt DESC,appid LIMIT 1",
                        (pid, kind),
                    ).fetchone()
                    pending = c.execute(
                        "SELECT appid,state,eligible FROM enrichment_jobs "
                        "WHERE profile_id=? AND kind=? AND state IN ('pending','running') "
                        "ORDER BY eligible,id LIMIT 1",
                        (pid, kind),
                    ).fetchone()
                cadence = item["schedule"][0] if item.get("schedule") else 86400
                item["stale"] = bool(
                    health
                    and health["last_success"] is not None
                    and self.auth.clock() - health["last_success"] > cadence * 2
                )
                item["health"] = health
                item["result"] = (
                    OUTCOME.get(health["outcome"], "Check access and retry.")
                    if health
                    else "Never checked"
                )
                item["pending"] = pending
                if pending:
                    item["due"] = max(pending["eligible"], item.get("available", 0))
                items.append(item)
            return dict(
                services=items,
                suffix=sid[-4:] if admin and len(sid) > 4 else "",
                demo=self.handler is not None,
            )
