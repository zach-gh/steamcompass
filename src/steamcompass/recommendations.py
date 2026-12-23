"""Versioned local ranker. One authorized snapshot, bounded whole population, no network."""

import json
import random
import sqlite3
from dataclasses import dataclass, replace
from typing import Any, Protocol
from urllib.parse import urlencode

from steamcompass.auth import Auth
from steamcompass.backlog import JOIN, PERSONAL, STATUSES
from steamcompass.backlog import Query as BacklogQuery
from steamcompass.devices import execution, get_device, stamp
from steamcompass.enrichment import BOOLEAN_FIELDS, SCOPE
from steamcompass.library import NAME, context, joins
from steamcompass.outcomes import LABELS, Outcome, classify
from steamcompass.qualification_reader import QualificationReader, qualification_read
from steamcompass.records import ValidationError, integer, text
from steamcompass.repository import Store

POLICY = "sc-rank-v1"
MAX_CANDIDATES = 20000
MODES = tuple(k for k in BOOLEAN_FIELDS if k != "native_linux")


class RandomSource(Protocol):
    def randrange(self, stop: int) -> int: ...


@dataclass(frozen=True)
class Query:
    device: int | None = None
    status: str = ""
    tag: str = ""
    without_tag: str = ""
    genre: str = ""
    mode: str = ""
    controller: bool = False
    session: int | None = None
    completion: int | None = None
    uncertainty: str = "confirmed"
    retained: bool = False
    unknown_type: bool = False
    page: int = 1
    size: int = 20
    group: int | None = None

    def __post_init__(self) -> None:
        for key in ("device", "session", "completion"):
            value = getattr(self, key)
            if value is not None:
                integer(value, {"device": 2**63 - 1, "session": 1440, "completion": 600000}[key])
        for value in (self.controller, self.retained, self.unknown_type):
            if type(value) is not bool:
                raise ValidationError("invalid recommendation switch")
        for value in (self.tag, self.without_tag):
            text(value, 32, allow_empty=True)
        text(self.genre, 64, allow_empty=True)
        if self.group is not None:
            integer(self.group, 2**32 - 1)
        integer(self.size, 100)
        integer(self.page, max(1000, (MAX_CANDIDATES + self.size - 1) // self.size))
        if (
            self.status not in ("", *STATUSES)
            or self.mode not in ("", *MODES)
            or self.uncertainty not in ("confirmed", "explore")
        ):
            raise ValidationError("invalid discovery filters")

    @classmethod
    def parse(cls, values: Any) -> "Query":
        from steamcompass.wishlist import app_id

        for key in ("controller", "retained", "unknown_type"):
            if values.get(key, "") not in ("", "yes"):
                raise ValidationError("invalid discovery switch")
        nums: dict[str, Any] = {
            k: app_id(values[k]) if values.get(k) else None
            for k in ("device", "session", "completion", "group")
        }
        return cls(
            **nums,
            **{k: values.get(k, "") for k in ("status", "tag", "without_tag", "genre", "mode")},
            controller=values.get("controller") == "yes",
            retained=values.get("retained") == "yes",
            unknown_type=values.get("unknown_type") == "yes",
            uncertainty=values.get("uncertainty", "confirmed"),
            page=app_id(values.get("page", "1")),
            size=app_id(values.get("size", "20")),
        )

    def url(self, pid: int, page: int) -> str:
        from dataclasses import asdict

        values = {
            k: ("yes" if v else "") if type(v) is bool else v if v is not None else ""
            for k, v in asdict(self).items()
            if k != "group" or v is not None
        }
        return "/discover?" + urlencode({**values, "profile": pid, "page": page})


def community_projection(
    c: sqlite3.Connection,
    pid: int,
    host: dict[str, Any] | None,
    now: float,
    *,
    _qualification: QualificationReader | None = None,
    appids: list[int] | None = None,
) -> dict[int, dict[str, Any]]:
    """Authored data or an explicit finite reader. Context-v2 never promotes outcomes.

    Legacy schema1 has normalized-dedup counts, not occurrence/canonical reporter claims.
    Lack of handheld hardware evidence prevents handheld-specific conclusions.
    """
    if host is None or host["kind"] not in ("linux-desktop", "desktop"):
        return {}
    spec = host["spec"]
    if spec["os"] != "linux" or spec["gpu"] == "unknown" or spec["execution"] == "unknown":
        return {}
    proton = (
        "native"
        if spec["execution"] == "native"
        else {"official": "stable", "experimental": "experimental"}.get(spec["variant"])
    )
    if _qualification is not None:
        _qualification.allow(c, "report_cache.")
    try:
        from steamcompass.proton_cache import ordinary_cache_allowed

        if _qualification is None and not ordinary_cache_allowed(c, "report_cache."):
            return {}
        manifest = json.loads(c.execute("SELECT value FROM report_cache.manifest").fetchone()[0])
        if manifest.get("schema") == 5:
            from steamcompass.restricted_outcomes import projection as restricted_projection

            return restricted_projection(c, pid, host, now, appids=appids)
        if manifest.get("schema") == "sc-proton-outcomes-v3":
            from steamcompass.proton_outcomes import projection

            return projection(c, pid, host, now)
        if manifest.get("schema") == 2:
            return {
                r[0]: {"context_only": True}
                for r in c.execute(
                    "SELECT a.appid FROM report_cache.app_summary a JOIN library l "
                    "ON l.appid=a.appid WHERE l.profile_id=?",
                    (pid,),
                )
            }
        # Legacy summaries never included an exact Proton version.
        if (
            proton is None
            or spec.get("proton_version")
            or manifest.get("schema") != "sc-synthetic-v1"
        ):
            return {}
        rows = c.execute(
            "SELECT r.appid,count(*) distinct_support,sum(r.n) retained_count,"
            "sum(CASE WHEN outcome='works' THEN r.n ELSE 0 END) favorable,"
            "sum(CASE WHEN outcome IN ('problems','fails') THEN r.n ELSE 0 END) unfavorable,"
            "max(stamp) latest FROM report_cache.reports r JOIN library l "
            "ON l.appid=r.appid AND l.profile_id=? WHERE r.os='linux' AND r.gpu=? "
            "AND r.proton=? AND r.stamp<=? GROUP BY r.appid",
            (pid, spec["gpu"], proton, now),
        )
        result = {
            r["appid"]: {**dict(r), "obsolete": r["latest"] < now - 365 * 86400} for r in rows
        }
        recent = c.execute(
            "SELECT r.appid,count(*) distinct_support,sum(r.n) retained_count,"
            "sum(CASE WHEN outcome='works' THEN r.n ELSE 0 END) favorable,"
            "sum(CASE WHEN outcome IN ('problems','fails') THEN r.n ELSE 0 END) unfavorable,"
            "max(stamp) latest,max(stamp) latest_qualified,"
            "max(CASE WHEN outcome='works' THEN stamp ELSE 0 END) latest_favorable,"
            "max(CASE WHEN outcome IN ('problems','fails') THEN stamp ELSE 0 END) "
            "latest_unfavorable "
            "FROM report_cache.reports r JOIN library l "
            "ON l.appid=r.appid AND l.profile_id=? WHERE r.os='linux' AND r.gpu=? "
            "AND r.proton=? AND r.stamp BETWEEN ? AND ? GROUP BY r.appid",
            (pid, spec["gpu"], proton, now - 365 * 86400, now),
        )
        result.update({r["appid"]: dict(r) for r in recent})
        return result
    except (sqlite3.Error, TypeError, ValueError, IndexError, KeyError, OverflowError):
        if _qualification is not None:
            from steamcompass.qualification_reader import ReaderRefused

            raise ReaderRefused() from None
        return {}


def assess(
    row: dict[str, Any],
    evidence: dict[str, Any] | None,
    current_stamp: str | None,
    *,
    _licensed: bool = False,
) -> tuple[str, bool]:
    fresh = bool(current_stamp and row.get("context_stamp") == current_stamp)
    if row["assessment"] in ("avoid", "fails"):
        return "personally excluded on this device" if row[
            "assessment"
        ] == "avoid" else "personal failure on this device", False
    if fresh and row["assessment"] == "works":
        return "personally confirmed on this device", True
    if fresh and row["assessment"] == "issues":
        return "personal issues on this device", False
    state = classify(evidence)
    label = LABELS[state]
    if _licensed:
        label = label.replace("synthetic observations", "licensed report observations")
    return label, state == Outcome.FAVORABLE


def _components(q: Query, row: dict[str, Any], suitability: str, positive: bool) -> dict[str, int]:
    return {
        "personal": 40 if suitability.startswith("personally confirmed") else 0,
        "community": 25 if positive and suitability.startswith("relevant") else 0,
        "priority": 5 * row["priority"],
        "status": {"in-progress": 8, "unstarted": 5}.get(row["status"], 0),
        "session": 6 if q.session and row["session_minutes"] is not None else 0,
        "mode": 4 if q.mode else 0,
        "genre": 3 if q.genre else 0,
        "tag": 3 if q.tag else 0,
    }


class Recommendations:
    def __init__(self, store: Store, auth: Auth) -> None:
        self.store, self.auth = store, auth

    def browse(
        self,
        token: str,
        selected: str | None,
        q: Query,
        *,
        pick: bool = False,
        rng: RandomSource | None = None,
    ) -> dict[str, Any]:
        with (
            qualification_read(self.store._qualification, self.store.database.path),
            self.store.database.transaction() as c,
        ):
            data = context(c, self.store, self.auth, token, selected)
            data.update(
                query=q,
                games=[],
                count=0,
                pool=0,
                library_total=0,
                without_evidence=0,
                ruled_out=0,
                picked=None,
                devices=[],
                modes=MODES,
                statuses=STATUSES,
                policy=POLICY,
                device=None,
                host=None,
                over_limit=False,
                rank_limit=MAX_CANDIDATES,
                groups=[],
            )
            pid = data["pid"]
            if pid is None:
                return data
            data["library_total"] = c.execute(
                "SELECT count(*) FROM library WHERE profile_id=?", (pid,)
            ).fetchone()[0]
            data["explore_url"] = replace(q, uncertainty="explore", unknown_type=True).url(pid, 1)
            data["retained_url"] = replace(q, retained=True).url(pid, 1)
            data["devices"] = [
                dict(r)
                for r in c.execute(
                    "SELECT id,name FROM devices WHERE profile_id=? ORDER BY id LIMIT 32", (pid,)
                )
            ]
            device = get_device(c, pid, q.device) if q.device is not None else None
            host = execution(c, pid, device) if device else None
            current_stamp = stamp(device, host) if device else None
            data.update(device=device, host=host)
            total = data["library_total"]
            data["scope_total"] = total
            if total > MAX_CANDIDATES or q.group:
                last = (total + MAX_CANDIDATES - 1) // MAX_CANDIDATES
                current = q.group or 1
                # Limit rendered links even for a very large profile.
                data["groups"] = [
                    (n, replace(q, group=n).url(pid, 1))
                    for n in sorted({1, current - 1, current, current + 1, last})
                    if 1 <= n <= last
                ]
                data["group_count"] = last
                data["whole_url"] = replace(q, group=None).url(pid, 1)
            where, args = BacklogQuery(status=q.status, tag=q.tag, excluded="no").where(pid)
            if q.group:
                # Partition the authorized library before any preferences so changing
                # filters cannot shift a game into another group.
                offset = (q.group - 1) * MAX_CANDIDATES
                if offset >= total:
                    data["scope_total"] = 0
                    return data
                data["scope_total"] = min(MAX_CANDIDATES, total - offset)
                for edge, op in ((offset, ">="), (offset + MAX_CANDIDATES, "<")):
                    if 0 < edge < total:
                        boundary = c.execute(
                            "SELECT appid FROM library WHERE profile_id=? ORDER BY appid "
                            "LIMIT 1 OFFSET ?",
                            (pid, edge),
                        ).fetchone()[0]
                        where += " AND l.appid " + op + " ?"
                        args.append(boundary)
            # Attach immutable completed inode once, under this authorized read snapshot.
            joins(c, self.store)
            clauses = [
                where,
                "(e.app_type='game'" + (" OR e.app_type IS NULL)" if q.unknown_type else ")"),
            ]
            if not q.retained:
                clauses.append(
                    "EXISTS(SELECT 1 FROM memberships m WHERE "
                    "m.profile_id=l.profile_id AND m.appid=l.appid AND m.state "
                    "IN ('present','local') AND m.conflicted=0)"
                )
                clauses.append(
                    "NOT EXISTS(SELECT 1 FROM memberships m WHERE "
                    "m.profile_id=l.profile_id AND m.appid=l.appid AND "
                    "(m.conflicted=1 OR m.state='not_observed'))"
                )
            if q.without_tag:
                from steamcompass.backlog import tags

                clauses.append(
                    "NOT EXISTS(SELECT 1 FROM personal_tags t WHERE "
                    "t.profile_id=l.profile_id AND t.appid=l.appid AND t.tag=?)"
                )
                args.append(tags([q.without_tag])[0])
            if q.genre:
                clauses.append("EXISTS(SELECT 1 FROM json_each(e.genres) WHERE value=?)")
                args.append(q.genre)
            if q.mode:
                clauses.append("e." + q.mode + "=1")
            if q.controller:
                clauses.append("e.controller='full'")
            if q.session is not None:
                clauses.append("(b.session_minutes IS NULL OR b.session_minutes<=?)")
                args.append(q.session)
            if q.completion is not None:
                # Unknown estimates do not satisfy an explicit total-duration constraint.
                clauses.append("coalesce(b.normal_minutes,ce.normal_seconds/60.0)<=?")
                args.append(q.completion)
            joins_sql = (
                JOIN + "LEFT JOIN device_experience x ON x.profile_id=l.profile_id "
                "AND x.appid=l.appid AND x.device_id=? "
                "LEFT JOIN completion_estimates ce ON ce.appid=l.appid "
                "AND ce.retrieved BETWEEN ? AND ? WHERE " + " AND ".join(clauses)
            )
            now = self.auth.clock()
            params = [SCOPE, q.device, now - 30 * 86400, now, *args]
            # For a large profile, apply preference and group limits before
            # projecting evidence. A single authorized group must not lose
            # its evidence because the *entire* library exceeds the cap.
            if host and total > MAX_CANDIDATES:
                ids = [
                    r[0]
                    for r in c.execute(
                        "SELECT l.appid" + joins_sql + " LIMIT ?",
                        [*params, MAX_CANDIDATES + 1],
                    )
                ]
                if len(ids) > MAX_CANDIDATES:
                    data.update(
                        over_limit=True,
                        count=None,
                        pool=None,
                        ruled_out=None,
                        without_evidence=None,
                    )
                    return data
                community = community_projection(
                    c, pid, host, now, _qualification=self.store._qualification, appids=ids
                )
            elif self.store._qualification is not None:
                community = community_projection(
                    c, pid, host, now, _qualification=self.store._qualification
                )
            else:
                community = community_projection(c, pid, host, now)
            rows = c.execute(
                "SELECT l.appid, coalesce(b.status,'unclassified') status, "
                "coalesce(b.priority,0) priority,b.session_minutes,x.assessment,x.context_stamp"
                + joins_sql
                + " ORDER BY l.appid LIMIT ?",
                [*params, MAX_CANDIDATES + 1],
            )
            licensed = bool(
                self.store._qualification
                and not self.store._qualification.manifest["source"]["identity"].startswith(
                    ("synthetic:", "authored:")
                )
            )
            # SQL yields AppID order, so each score bucket already has the exact
            # policy tie order. Keep only IDs until the page and draw are known.
            buckets: dict[int, list[int]] = {}
            for index, raw in enumerate(rows):
                if index == MAX_CANDIDATES:
                    data.update(
                        over_limit=True,
                        count=None,
                        pool=None,
                        ruled_out=None,
                        without_evidence=None,
                    )
                    return data
                row = dict(raw)
                data["pool"] += 1
                ev = community.get(row["appid"])
                suitability, positive = assess(row, ev, current_stamp, _licensed=licensed)
                if row["assessment"] in ("avoid", "fails") or suitability in (
                    "personal issues on this device",
                    "mixed relevant synthetic observations",
                    "unfavorable relevant synthetic observations",
                    "mixed relevant licensed report observations",
                    "unfavorable relevant licensed report observations",
                ):
                    data["ruled_out"] += 1
                    continue
                if not positive and q.uncertainty != "explore":
                    data["without_evidence"] += 1
                    continue
                score = sum(_components(q, row, suitability, positive).values())
                buckets.setdefault(score, []).append(row["appid"])

            ranked = [aid for score in sorted(buckets, reverse=True) for aid in buckets[score]]
            data["count"] = len(ranked)
            start = (q.page - 1) * q.size
            page = ranked[start : start + q.size]
            selected_ids = page.copy()
            chosen = None
            if pick and ranked:
                chosen = ranked[(rng or random.SystemRandom()).randrange(len(ranked))]
                selected_ids.append(chosen)
            if not selected_ids:
                return data
            # Reuse the same transaction, time window, authority and filters.
            details = c.execute(
                "SELECT l.appid,"
                + NAME
                + " name,e.app_type,"
                + PERSONAL
                + ",ce.normal_seconds,x.assessment,x.context_stamp,"
                "EXISTS(SELECT 1 FROM memberships m WHERE "
                "m.profile_id=l.profile_id AND m.appid=l.appid AND m.state IN "
                "('present','local') AND m.conflicted=0) positive_membership,"
                "EXISTS(SELECT 1 FROM memberships m WHERE m.profile_id=l.profile_id "
                "AND m.appid=l.appid AND (m.conflicted=1 OR m.state='not_observed')) "
                "ownership_conflict"
                + joins_sql
                + " AND l.appid IN ("
                + ",".join("?" for _ in selected_ids)
                + ")",
                [*params, *selected_ids],
            )
            cards = {}
            for raw in details:
                row = dict(raw)
                ev = community.get(row["appid"])
                suitability, positive = assess(row, ev, current_stamp, _licensed=licensed)
                components = _components(q, row, suitability, positive)
                reasons = [suitability]
                if row["priority"]:
                    reasons.append("explicit backlog priority")
                if components["status"]:
                    reasons.append("manually classified " + row["status"])
                if components["session"]:
                    reasons.append("fits your personal session preference")
                elif q.session and row["session_minutes"] is None:
                    reasons.append("session suitability unknown")
                for key in ("mode", "genre", "tag"):
                    if components[key]:
                        reasons.append("matches selected " + key)
                if row["app_type"] is None:
                    reasons.append("application type unknown; explicitly included")
                row["ownership"] = (
                    "conflict"
                    if row["ownership_conflict"]
                    else "current affirmative"
                    if row["positive_membership"]
                    else "retained history"
                )
                if row["ownership_conflict"]:
                    reasons.append(
                        "conflicting ownership evidence; retained inclusion explicitly allowed"
                    )
                elif not row["positive_membership"]:
                    reasons.append("retained ownership uncertainty; explicitly included")
                row["reassess"] = bool(
                    row["context_stamp"] and row["context_stamp"] != current_stamp
                )
                if row["reassess"]:
                    reasons.append("personal experience needs reassessment")
                row.update(
                    score=sum(components.values()),
                    components=components,
                    reasons=reasons,
                    suitability=suitability,
                    evidence=ev,
                )
                cards[row["appid"]] = row
            data["games"] = [cards[aid] for aid in page]
            if chosen is not None:
                data["picked"] = cards[chosen]
            return data
