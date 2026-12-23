"""Explicit opt-in, scoped synthetic qualitative changes in the existing alert center."""

import json
import sqlite3
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from steamcompass.backlog import Backlog, personal
from steamcompass.devices import execution, get_device, stamp
from steamcompass.enrichment import authorization_stamp
from steamcompass.library import GameMissing, joins
from steamcompass.outcomes import Outcome, classify
from steamcompass.recommendations import community_projection
from steamcompass.records import ValidationError, integer
from steamcompass.repository import AccessDenied, Actor

SCOPE = "local.profile"
CONTRACT = "synthetic-v1:coarse-desktop-os-gpu-execution:365d:three-groups:v1"


def observation(ev: dict[str, Any] | None) -> str | None:
    state = classify(ev)
    return state.value if state in (Outcome.FAVORABLE, Outcome.UNFAVORABLE, Outcome.MIXED) else None


class CompatibilityAlerts(Backlog):
    def configure(
        self,
        token: str,
        pid: int,
        aid: int,
        did: int,
        enabled: bool,
        revision: int,
        personal_revision: int,
        expected_stamp: str,
    ) -> None:
        integer(revision, minimum=0)
        if type(enabled) is not bool:
            raise ValidationError("invalid compatibility opt-in")
        with self.store.database.transaction(write=True) as c:
            self.authorize(c, token, pid)
            s = self.auth._session(c, token)
            p = personal(c, pid, aid)
            device = get_device(c, pid, did)
            current_stamp = stamp(device, execution(c, pid, device))
            if p["revision"] != personal_revision or current_stamp != expected_stamp:
                raise ValidationError("personal context changed; reload")
            if enabled and p["excluded"]:
                raise ValidationError("excluded games cannot enable compatibility alerts")
            consent = c.execute(
                "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?", (pid, SCOPE)
            ).fetchone()
            if enabled and (not consent or consent[0] != "granted"):
                raise AccessDenied()
            row = c.execute(
                "SELECT revision FROM compatibility_rules WHERE profile_id=? "
                "AND appid=? AND device_id=?",
                (pid, aid, did),
            ).fetchone()
            if (row[0] if row else 0) != revision:
                raise ValidationError("compatibility rule changed; reload")
            if (
                row is None
                and c.execute(
                    "SELECT count(*) FROM compatibility_rules WHERE profile_id=?", (pid,)
                ).fetchone()[0]
                >= 1000
            ):
                raise ValidationError("compatibility rule limit reached")
            from steamcompass.devices import experience

            if enabled and experience(c, pid, aid, device)["assessment"] in ("avoid", "fails"):
                raise ValidationError("personal device exclusion prevents alerts")
            authority = json.dumps(authorization_stamp(c, s.user_id, pid, SCOPE))
            c.execute(
                "INSERT INTO compatibility_rules "
                "VALUES(?,?,?,?,?,?,?,?,?,NULL,NULL,NULL,0) ON "
                "CONFLICT(profile_id,appid,device_id) DO UPDATE SET principal=e"
                "xcluded.principal,authority=excluded.authority,context_stamp=e"
                "xcluded.context_stamp,personal_revision=excluded.personal_revi"
                "sion,revision=excluded.revision,enabled=excluded.enabled,basel"
                "ine=NULL,contract=NULL,last_observed=NULL,episode=0",
                (
                    pid,
                    aid,
                    did,
                    s.user_id,
                    authority,
                    current_stamp,
                    personal_revision,
                    revision + 1,
                    int(enabled),
                ),
            )

    def evaluate(
        self,
        token: str,
        pid: int,
        *,
        on_event: Callable[[sqlite3.Connection, str], object] | None = None,
    ) -> int:
        """Explicit synthetic evaluation, never startup/provider/cache-publication side effect."""
        if self.store._qualification is not None:
            from steamcompass.qualification_reader import ReaderRefused

            raise ReaderRefused()
        with self.store.database.transaction(write=True) as c:
            self.authorize(c, token, pid)
            joins(c, self.store)
            emitted = 0
            projections: dict[int, dict[int, dict[str, Any]]] = {}
            rules = c.execute(
                "SELECT * FROM compatibility_rules WHERE profile_id=? AND "
                "enabled=1 ORDER BY appid,device_id LIMIT 1001",
                (pid,),
            ).fetchall()
            if len(rules) > 1000:
                raise ValidationError("bounded rule evaluation exceeded")
            targets: dict[int, list[int]] = {}
            for rule in rules:
                targets.setdefault(rule["device_id"], []).append(rule["appid"])
            if len(targets) > 32:
                raise ValidationError("bounded device evaluation exceeded")
            now = self.auth.clock()
            for rule in rules:
                try:
                    self.store._authorize(c, Actor(rule["principal"], self.store._authority), pid)
                    if rule["authority"] != json.dumps(
                        authorization_stamp(c, rule["principal"], pid, SCOPE)
                    ):
                        continue
                    consent = c.execute(
                        "SELECT status FROM profile_consent WHERE profile_id=? AND scope=?",
                        (pid, SCOPE),
                    ).fetchone()
                    p = personal(c, pid, rule["appid"])
                    device = get_device(c, pid, rule["device_id"])
                    host = execution(c, pid, device)
                    from steamcompass.devices import experience

                    if experience(c, pid, rule["appid"], device)["assessment"] in (
                        "avoid",
                        "fails",
                    ):
                        continue
                    if (
                        not consent
                        or consent[0] != "granted"
                        or p["excluded"]
                        or p["revision"] != rule["personal_revision"]
                        or stamp(device, host) != rule["context_stamp"]
                    ):
                        continue
                except (AccessDenied, GameMissing):
                    continue
                if device["id"] not in projections:
                    projections[device["id"]] = community_projection(
                        c, pid, host, now, appids=targets[device["id"]]
                    )
                ev = projections[device["id"]].get(rule["appid"])
                state = observation(ev)
                if state is None or ev is None:
                    continue  # Missing/stale/context-only never erases a baseline.
                contract = ev.get("contract", CONTRACT)
                latest = ev["latest"]
                if (
                    rule["contract"] == contract
                    and rule["last_observed"] is not None
                    and latest <= rule["last_observed"]
                ):
                    continue
                episode = rule["episode"]
                if (
                    rule["baseline"] is not None
                    and rule["contract"] == contract
                    and state != rule["baseline"]
                ):
                    # A changing window or dataset is insufficient: require newer
                    # comparable source evidence supporting the destination state.
                    if "latest_qualified" in ev:
                        latest_yes = ev.get("latest_favorable", 0)
                        latest_no = max(
                            ev.get("latest_unfavorable", 0), ev.get("latest_adverse", 0)
                        )
                        if state == "favorable":
                            newer = latest_yes
                        elif state == "unfavorable":
                            newer = latest_no
                        else:
                            # Mixed needs a newer observation opposing the old
                            # baseline, not a same-direction report plus newly
                            # imported older counterevidence.
                            newer = latest_no if rule["baseline"] == "favorable" else latest_yes
                        if newer <= (rule["last_observed"] or 0):
                            # Track genuinely newer qualifying support while keeping
                            # the previous qualitative baseline. Older newly imported
                            # opposition cannot become "new" on the next restart.
                            c.execute(
                                "UPDATE compatibility_rules SET last_observed=? "
                                "WHERE profile_id=? AND appid=? AND device_id=?",
                                (latest, pid, rule["appid"], device["id"]),
                            )
                            continue
                    episode += 1
                    eid = uuid4().hex
                    c.execute(
                        "INSERT INTO notification_events VALUES(?,?,?,'compatibility',?)",
                        (eid, pid, rule["appid"], now),
                    )
                    c.execute(
                        "INSERT INTO compatibility_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            eid,
                            pid,
                            rule["appid"],
                            device["id"],
                            rule["revision"],
                            episode,
                            state,
                            rule["baseline"],
                            contract,
                            latest,
                            now,
                        ),
                    )
                    if on_event:
                        on_event(c, eid)
                    emitted += 1
                # Contract changes intentionally establish a new baseline, no source-change claim.
                c.execute(
                    "UPDATE compatibility_rules SET "
                    "baseline=?,contract=?,last_observed=?,episode=? WHERE "
                    "profile_id=? AND appid=? AND device_id=?",
                    (state, contract, latest, episode, pid, rule["appid"], device["id"]),
                )
            return emitted
