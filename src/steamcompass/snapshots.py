"""Atomic scoped snapshots. No provider fetching or parsing inside write transactions."""

import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from steamcompass.engine_models import SUCCESS, Outcome, Result
from steamcompass.evidence import write_library, write_profile_game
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
                consistent = (
                    write_profile_game(c, profile, entry.game, result.scope.key, reference)
                    and consistent
                )
                c.execute("INSERT INTO snapshot_items VALUES (?,?)", (reference, entry.game.appid))
            _checkpoint("metadata")
            head = c.execute(
                "SELECT * FROM scope_heads WHERE profile_id=? AND scope=?",
                (profile, result.scope.key),
            ).fetchone()
            incoming = {entry.game.appid for entry in result.entries}
            prior = (
                set()
                if head is None
                else {
                    r[0]
                    for r in c.execute(
                        "SELECT appid FROM snapshot_items WHERE snapshot_id=?",
                        (head["snapshot_id"],),
                    )
                }
            )
            collision = (
                head is not None
                and head["observed"] == result.observed
                and (
                    not incoming.issubset(prior)
                    or (result.outcome in (Outcome.COMPLETE, Outcome.EMPTY) and incoming != prior)
                )
            )
            # Equal-time positive partial evidence may predate the first complete set.
            if result.scope.kind == "owned" and result.outcome in (Outcome.COMPLETE, Outcome.EMPTY):
                same_time = {
                    row[0]
                    for row in c.execute(
                        "SELECT appid FROM memberships WHERE profile_id=? AND scope=? "
                        "AND observed=? AND state='present'",
                        (profile, result.scope.key, result.observed),
                    )
                }
                collision = collision or not same_time.issubset(incoming)
            if collision:
                consistent = False
                c.execute(
                    "UPDATE scope_heads SET conflicted=1 WHERE profile_id=? AND scope=?",
                    (profile, result.scope.key),
                )
                c.execute(
                    "UPDATE memberships SET conflicted=1 WHERE profile_id=? AND scope=?",
                    (profile, result.scope.key),
                )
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
                    stale_absence = (
                        head is not None
                        and head["observed"] >= result.observed
                        and appid not in prior
                    )
                    state = (
                        "local"
                        if result.source == "manual"
                        else "not_observed"
                        if stale_absence
                        else "present"
                    )
                    observed = head["observed"] if stale_absence else result.observed
                    membership_reference = head["snapshot_id"] if stale_absence else reference
                    uncertain = int(collision or (stale_absence and head["conflicted"]))
                    c.execute(
                        "INSERT INTO memberships VALUES (?,?,?,?,?,?,?) ON "
                        "CONFLICT(profile_id,appid,scope) "
                        "DO UPDATE SET "
                        "state=excluded.state,observed=excluded.observed,"
                        "snapshot_id=excluded.snapshot_id,conflicted=excluded.conflicted "
                        "WHERE memberships.observed<excluded.observed",
                        (
                            profile,
                            appid,
                            result.scope.key,
                            state,
                            observed,
                            membership_reference,
                            uncertain,
                        ),
                    )
            outcome = result.outcome if consistent else Outcome.PARTIAL
            if (
                result.scope.kind == "owned"
                and outcome in (Outcome.COMPLETE, Outcome.EMPTY)
                and (head is None or result.observed > head["observed"])
            ):
                c.execute(
                    "INSERT INTO scope_heads VALUES (?,?,?,?,0) ON "
                    "CONFLICT(profile_id,scope) DO UPDATE SET "
                    "observed=excluded.observed,snapshot_id=excluded.snapshot_id,conflicted=0",
                    (profile, result.scope.key, result.observed, reference),
                )
                # Only same-scope prior memberships, and only newer observations. Never delete.
                c.execute(
                    "UPDATE memberships SET "
                    "state='not_observed',observed=?,snapshot_id=?,conflicted=0 "
                    "WHERE profile_id=? AND scope=? AND observed<? AND appid NOT IN "
                    "(SELECT appid FROM snapshot_items WHERE snapshot_id=?)",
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
                "public_game": [
                    dict(row)
                    for row in c.execute(
                        "SELECT "
                        "field,observed,source,scope,reference,uncertain,conflicted "
                        "FROM game_evidence WHERE appid=?",
                        (appid,),
                    )
                ],
                "membership": [
                    dict(row)
                    for row in c.execute(
                        "SELECT scope,state,observed,conflicted,snapshot_id FROM "
                        "memberships WHERE profile_id=? AND appid=?",
                        (profile, appid),
                    )
                ],
                "game": [
                    dict(row)
                    for row in c.execute(
                        "SELECT "
                        "field,observed,source,scope,reference,uncertain,"
                        "conflicted FROM profile_game_evidence WHERE profile_id=? AND appid=?",
                        (profile, appid),
                    )
                ],
            }
