"""Atomic scoped snapshots. No provider fetching or parsing inside write transactions."""

import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from steamcompass.engine_models import SUCCESS, Outcome, Result
from steamcompass.evidence import write_game, write_library
from steamcompass.records import Consent, ValidationError, integer
from steamcompass.repository import AccessDenied, Actor, Store


class Snapshots:
    def __init__(self, store: Store) -> None:
        self.store = store

    def apply(
        self,
        actor: Actor,
        profile: int,
        result: Result,
        *,
        guard: Callable[[sqlite3.Connection], None] | None = None,
        complete: Callable[[sqlite3.Connection, Outcome], None] | None = None,
        _checkpoint: Callable[[str], None] = lambda stage: None,
    ) -> Outcome:
        # Revalidate detached normalized inputs before acquiring the write lock.
        replace(result)
        if result.outcome not in SUCCESS:
            raise ValidationError("snapshot must contain successful observations")
        with self.store.database.transaction(write=True) as c:
            self.store._authorize(c, actor, profile)
            if result.source == "steam":
                consent = c.execute(
                    "SELECT scope,status,changed_at,notice_version,confirmation "
                    "FROM profile_consent WHERE profile_id=? AND scope=?",
                    (profile, result.scope.consent),
                ).fetchone()
                if consent is None or Consent(**dict(consent)).status != "granted":
                    raise AccessDenied()
            if guard:
                guard(c)
            existing = c.execute(
                "SELECT outcome FROM snapshots WHERE profile_id=? AND digest=?",
                (profile, result.digest),
            ).fetchone()
            if existing:
                outcome = Outcome(existing[0])
                if complete:
                    complete(c, outcome)
                return outcome
            reference = uuid.uuid4().hex
            c.execute(
                "INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?)",
                (
                    reference,
                    profile,
                    result.scope.key,
                    result.source,
                    result.observed,
                    result.outcome.value,
                    result.digest,
                    len(result.entries),
                ),
            )
            consistent = True
            for entry in result.entries:
                consistent = write_game(c, entry.game, result.scope.key, reference) and consistent
            _checkpoint("metadata")
            for entry in result.entries:
                appid = entry.game.appid
                if (
                    result.scope.kind == "recent"
                    and c.execute(
                        "SELECT 1 FROM library WHERE profile_id=? AND appid=?", (profile, appid)
                    ).fetchone()
                    is None
                ):
                    continue
                consistent = (
                    write_library(c, profile, entry.library, result.scope.key, reference)
                    and consistent
                )
                if result.scope.kind != "recent":
                    c.execute(
                        "INSERT INTO memberships VALUES (?,?,?,?,?,?) ON "
                        "CONFLICT(profile_id,appid,scope) "
                        "DO UPDATE SET "
                        "state=excluded.state,observed=excluded.observed,"
                        "snapshot_id=excluded.snapshot_id "
                        "WHERE memberships.observed<excluded.observed",
                        (
                            profile,
                            appid,
                            result.scope.key,
                            "local" if result.source == "manual" else "present",
                            result.observed,
                            reference,
                        ),
                    )
            outcome = result.outcome if consistent else Outcome.PARTIAL
            if result.scope.kind == "owned" and outcome in (Outcome.COMPLETE, Outcome.EMPTY):
                # Only same-scope prior memberships, and only newer observations. Never delete.
                c.execute(
                    "UPDATE memberships SET state='not_observed',observed=?,snapshot_id=? "
                    "WHERE profile_id=? AND scope=? AND observed<? AND appid NOT IN "
                    "(SELECT appid FROM memberships WHERE snapshot_id=?)",
                    (
                        result.observed,
                        reference,
                        profile,
                        result.scope.key,
                        result.observed,
                        reference,
                    ),
                )
            c.execute("UPDATE snapshots SET outcome=? WHERE id=?", (outcome.value, reference))
            _checkpoint("membership")
            if complete:
                complete(c, outcome)
            _checkpoint("complete")
            return outcome

    def evidence(self, actor: Actor, profile: int, appid: int) -> dict[str, list[dict[str, Any]]]:
        integer(appid, 2**32 - 1)
        with self.store.database.transaction() as c:
            self.store._authorize(c, actor, profile)
            return {
                "library": [
                    dict(row)
                    for row in c.execute(
                        "SELECT "
                        "field,observed,source,scope,reference,uncertain,"
                        "conflicted FROM library_evidence "
                        "WHERE profile_id=? AND appid=?",
                        (profile, appid),
                    )
                ],
                "game": [
                    dict(row)
                    for row in c.execute(
                        "SELECT "
                        "field,observed,source,scope,reference,uncertain,"
                        "conflicted FROM game_evidence WHERE appid=?",
                        (appid,),
                    )
                ],
            }
