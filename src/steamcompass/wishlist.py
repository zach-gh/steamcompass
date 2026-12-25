"""Authenticated local Wishlist. No catalog promotion or provider dispatch."""

import csv
import hashlib
import io
import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field, replace
from typing import Any
from urllib.parse import urlencode, urlsplit

from steamcompass.auth import Auth
from steamcompass.engine_models import bounded_json
from steamcompass.library import GameMissing, context
from steamcompass.price_evidence import private_steam_quotes
from steamcompass.records import ValidationError, integer, text
from steamcompass.repository import Actor, Store
from steamcompass.tracking import reconcile

MAX_IMPORT = 1024 * 1024
MAX_ROWS = 10000
SORTS = {
    "name": "coalesce(w.name,g.name,'Untitled game') COLLATE NOCASE",
    "appid": "w.appid",
    "target": "w.target_minor NULLS LAST",
    "price": "ep.current_minor NULLS LAST",
}
MEMBER = (
    "(w.manual=1 OR EXISTS(SELECT 1 FROM wishlist_sources ws WHERE "
    "ws.profile_id=w.profile_id AND ws.appid=w.appid AND ws.present=1))"
)
NAME = "coalesce(w.name,g.name,'Untitled game')"
# Distinguish the preference switch from a rule bound to the current revision.
# No provider freshness or delivery guarantee follows from configuration.
RULES = (
    "SELECT 1 FROM price_rules r WHERE r.profile_id=w.profile_id AND r.appid=w.appid "
    "AND r.enabled=1 AND r.wish_revision"
)
CONFIGURED = "w.tracking=1 AND w.alerts=1 AND EXISTS(" + RULES + "=w.revision)"
NEEDS_RESET = "EXISTS(" + RULES + "!=w.revision)"
FIELDS = {"name", "note", "target_minor", "currency", "tracking", "alerts"}


def app_id(raw: str) -> int:
    text(raw, 512)
    if re.fullmatch(r"[1-9][0-9]{0,9}", raw):
        return integer(int(raw), 2**32 - 1)
    try:
        u = urlsplit(raw)
        if (
            u.scheme != "https"
            or u.netloc != "store.steampowered.com"
            or u.query
            or u.fragment
            or not re.fullmatch(r"/app/[1-9][0-9]{0,9}(?:/[^/?#]*)?/?", u.path)
        ):
            raise ValueError()
        return integer(int(u.path.split("/")[2]), 2**32 - 1)
    except ValueError:
        raise ValidationError("use an AppID or official HTTPS Steam app URL") from None


def target(raw: str) -> int | None:
    if raw == "":
        return None
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,2})?", raw):
        raise ValidationError("use a nonnegative USD amount with at most two decimal places")
    whole, _, fraction = raw.partition(".")
    return integer(int(whole) * 100 + int(fraction.ljust(2, "0")), 999999999, minimum=0)


def validate(values: dict[str, Any]) -> None:
    if set(values) - FIELDS:
        raise ValidationError("unsupported wishlist field")
    for k in ("name", "note"):
        if k in values:
            if k == "name" and values[k] is None:
                continue
            text(values[k], 256 if k == "name" else 4096, allow_empty=k == "note")
    if "currency" in values and values["currency"] != "USD":
        raise ValidationError("only USD targets are qualified for this foundation")
    if "target_minor" in values and values["target_minor"] is not None:
        integer(values["target_minor"], 999999999, minimum=0)
    for k in ("tracking", "alerts"):
        if k in values and type(values[k]) is not bool:
            raise ValidationError("invalid wishlist flag")


@dataclass(frozen=True)
class ImportRow:
    appid: int
    # Immutable serialized payload prevents mutation between preview and commit validation.
    payload: str = field(repr=False)

    def values(self) -> dict[str, Any]:
        v: dict[str, Any] = json.loads(self.payload)
        validate(v)
        integer(self.appid, 2**32 - 1)
        return v


def parse_import(body: bytes, format: str, *, local: bool = False) -> tuple[ImportRow, ...]:
    if len(body) > MAX_IMPORT:
        raise ValidationError("wishlist import exceeds size limit")
    fields = {"name", "note"} if local else FIELDS
    try:
        if format == "json":
            root = bounded_json(body)
            if (
                not isinstance(root, dict)
                or set(root) != {"schema_version", "wishlist"}
                or type(root["schema_version"]) is not int
                or root["schema_version"] != 1
            ):
                raise ValidationError("unsupported wishlist import schema")
            rows = root["wishlist"]
        elif format == "csv":
            reader = csv.DictReader(io.StringIO(body.decode("utf-8")), strict=True)
            if (
                not reader.fieldnames
                or len(set(reader.fieldnames)) != len(reader.fieldnames)
                or not {"schema_version", "appid"} <= set(reader.fieldnames)
                or set(reader.fieldnames) - {"schema_version", "appid", *fields}
            ):
                raise ValidationError("invalid wishlist CSV columns")
            rows = []
            for r in reader:
                if len(rows) >= MAX_ROWS or None in r or None in r.values():
                    raise ValidationError("invalid wishlist CSV row")
                if r.pop("schema_version") != "1":
                    raise ValidationError("unsupported wishlist import schema")
                row: dict[str, Any] = {}
                for k, v in r.items():
                    if v == "":
                        continue
                    if k in ("appid", "target_minor"):
                        if not re.fullmatch(r"[0-9]{1,10}", v):
                            raise ValidationError("invalid wishlist numeric field")
                        row[k] = int(v)
                    elif k in ("tracking", "alerts"):
                        if v not in ("true", "false"):
                            raise ValidationError("invalid wishlist flag")
                        row[k] = v == "true"
                    else:
                        row[k] = v
                rows.append(row)
        else:
            raise ValidationError("unsupported wishlist import format")
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            raise ValidationError("invalid wishlist import rows")
        seen: set[int] = set()
        result = []
        for r in rows:
            if not isinstance(r, dict) or "appid" not in r:
                raise ValidationError("invalid wishlist import row")
            aid = integer(r["appid"], 2**32 - 1)
            if aid in seen:
                raise ValidationError("duplicate or conflicting wishlist AppID")
            seen.add(aid)
            values = {k: v for k, v in r.items() if k != "appid"}
            if values.keys() - fields:
                raise ValidationError("unsupported wishlist field")
            validate(values)
            result.append(ImportRow(aid, json.dumps(values, sort_keys=True)))
        return tuple(result)
    except (UnicodeError, csv.Error, ValueError, TypeError, KeyError):
        raise ValidationError(
            "invalid wishlist import; check schema, fields and duplicate AppIDs"
        ) from None


def parse_notes(body: bytes, format: str) -> tuple[ImportRow, ...]:
    """Accept local membership and annotations only. Never silently drop old fields."""
    result = []
    for row in parse_import(body, format, local=True):
        values = row.values()
        values.update(tracking=False, alerts=False)
        result.append(ImportRow(row.appid, json.dumps(values, sort_keys=True)))
    return tuple(result)


@dataclass(frozen=True)
class Query:
    q: str = ""
    sort: str = "name"
    page: int = 1
    size: int = 50
    tracking: str = ""
    alerts: str = ""
    offer: str = ""
    sale: str = ""
    reached: str = ""
    rules: str = ""

    def __post_init__(self) -> None:
        text(self.q, 128, allow_empty=True)
        integer(self.page, 100000)
        integer(self.size, 100)
        if (
            self.sort not in SORTS
            or self.tracking not in ("", "yes", "no")
            or self.alerts not in ("", "yes", "no")
            or self.offer not in ("", "comparable", "direct", "third-party", "unavailable")
            or self.sale not in ("", "yes", "no")
            or self.rules not in ("", "configured", "reset", "none")
            or self.reached not in ("", "yes", "no")
        ):
            raise ValidationError("invalid wishlist query")

    @classmethod
    def parse(cls, params: Any) -> "Query":
        try:
            nums = [params.get(k, d) for k, d in (("page", "1"), ("size", "50"))]
            if any(not re.fullmatch(r"[0-9]{1,6}", v) for v in nums):
                raise ValueError()
            return cls(
                params.get("q", ""),
                params.get("sort", "name"),
                int(nums[0]),
                int(nums[1]),
                params.get("tracking", ""),
                params.get("alerts", ""),
                params.get("offer", ""),
                params.get("sale", ""),
                params.get("reached", ""),
                params.get("rules", ""),
            )
        except ValueError:
            raise ValidationError("invalid wishlist query") from None

    def params(self, pid: int) -> str:
        defaults = Query()
        active = {k: v for k, v in asdict(self).items() if v != getattr(defaults, k)}
        return urlencode({"profile": pid, **active})

    def url(self, pid: int, page: int) -> str:
        return "/wishlist?" + replace(self, page=page).params(pid)


class Wishlist:
    def __init__(self, store: Store, auth: Auth) -> None:
        self.store, self.auth = store, auth

    def _authorize(self, c: sqlite3.Connection, token: str, pid: int) -> None:
        s = self.auth._session(c, token)
        self.store._authorize(c, Actor(s.user_id, self.store._authority), pid)

    def _put(self, c: sqlite3.Connection, pid: int, aid: int, values: dict[str, Any]) -> None:
        validate(values)
        c.execute(
            "INSERT INTO wishlist(profile_id,appid,changed,tracking) VALUES(?,?,?,?) "
            "ON CONFLICT(profile_id,appid) DO UPDATE SET manual=1,revision=revision+1 "
            "WHERE wishlist.manual=0",
            (pid, aid, self.auth.clock(), int(values.get("tracking", True))),
        )
        if values:
            names = sorted(values)
            c.execute(
                "UPDATE wishlist SET "
                + ",".join(k + "=?" for k in names)
                + ",revision=revision+1,changed=? WHERE profile_id=? AND appid=? AND ("
                + " OR ".join(k + " IS NOT ?" for k in names)
                + ")",
                [
                    *(values[k] for k in names),
                    self.auth.clock(),
                    pid,
                    aid,
                    *(values[k] for k in names),
                ],
            )

        reconcile(c, pid, aid, self.auth.clock())

    def add(self, token: str, pid: int, aid: int, values: dict[str, Any]) -> None:
        integer(aid, 2**32 - 1)
        with self.store.database.transaction(write=True) as c:
            self._authorize(c, token, pid)
            self._put(c, pid, aid, values)

    def edit(self, token: str, pid: int, aid: int, revision: int, values: dict[str, Any]) -> None:
        integer(aid, 2**32 - 1)
        integer(revision)
        validate(values)
        with self.store.database.transaction(write=True) as c:
            self._authorize(c, token, pid)
            row = c.execute(
                "SELECT revision FROM wishlist w WHERE profile_id=? AND appid=? AND " + MEMBER,
                (pid, aid),
            ).fetchone()
            if not row:
                raise GameMissing()
            if row[0] != revision:
                raise ValidationError("wishlist changed; reload before editing")
            names = sorted(values)
            if names:
                c.execute(
                    "UPDATE wishlist SET "
                    + ",".join(k + "=?" for k in names)
                    + ",revision=revision+1,changed=? WHERE profile_id=? AND appid=?",
                    [*(values[k] for k in names), self.auth.clock(), pid, aid],
                )

            reconcile(c, pid, aid, self.auth.clock())

    def remove(self, token: str, pid: int, aid: int, revision: int) -> None:
        integer(aid, 2**32 - 1)
        integer(revision)
        with self.store.database.transaction(write=True) as c:
            self._authorize(c, token, pid)
            row = c.execute(
                "SELECT revision FROM wishlist w WHERE profile_id=? AND appid=? AND " + MEMBER,
                (pid, aid),
            ).fetchone()
            if row is None:
                raise GameMissing()
            if row[0] != revision:
                raise ValidationError("wishlist changed; reload before removing")
            c.execute(
                "UPDATE wishlist SET manual=0,tracking=0,alerts=0,revision=revision+1,"
                "changed=? WHERE profile_id=? AND appid=?",
                (self.auth.clock(), pid, aid),
            )

            reconcile(c, pid, aid, self.auth.clock())

    def commit(self, token: str, pid: int, rows: tuple[ImportRow, ...]) -> None:
        if len(rows) > MAX_ROWS or len({r.appid for r in rows}) != len(rows):
            raise ValidationError("invalid wishlist import")
        values = [(r.appid, r.values()) for r in rows]
        with self.store.database.transaction(write=True) as c:
            self._authorize(c, token, pid)
            for aid, v in values:
                self._put(c, pid, aid, v)

    def commit_trusted(self, actor: Actor, pid: int, rows: tuple[ImportRow, ...]) -> None:
        """Trusted local CLI primitive, never an HTTP execution-identity interface."""
        if len(rows) > MAX_ROWS or len({r.appid for r in rows}) != len(rows):
            raise ValidationError("invalid wishlist import")
        values = [(r.appid, r.values()) for r in rows]
        with self.store.database.transaction(write=True) as c:
            self.store._authorize(c, actor, pid)
            for aid, v in values:
                self._put(c, pid, aid, v)

    def local_list(self, token: str, selected: str | None, q: Query) -> dict[str, Any]:
        if q.sort not in ("name", "appid") or any(
            (q.tracking, q.alerts, q.offer, q.sale, q.reached, q.rules)
        ):
            raise ValidationError("unsupported wishlist filter")
        with self.store.database.transaction() as c:
            data = context(c, self.store, self.auth, token, selected)
            pid = data["pid"]
            data.update(wishes=[], count=0, total=0, query=q)
            if pid is None:
                return data
            clauses, args = ["w.profile_id=?", MEMBER], [pid]
            if q.q:
                escaped = q.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                clauses.append(NAME + " LIKE ? ESCAPE '\\'")
                args.append("%" + escaped + "%")
            data["total"] = c.execute(
                "SELECT count(*) FROM wishlist w WHERE w.profile_id=? AND " + MEMBER, (pid,)
            ).fetchone()[0]
            join = " FROM wishlist w LEFT JOIN games g ON g.appid=w.appid WHERE "
            where = " AND ".join(clauses)
            data["count"] = c.execute("SELECT count(*)" + join + where, args).fetchone()[0]
            data["wishes"] = [
                dict(row)
                for row in c.execute(
                    "SELECT w.appid,"
                    + NAME
                    + " AS display_name"
                    + join
                    + where
                    + " ORDER BY "
                    + SORTS[q.sort]
                    + ",w.appid LIMIT ? OFFSET ?",
                    [*args, q.size, (q.page - 1) * q.size],
                )
            ]
            return data

    def browse(self, token: str, selected: str | None, q: Query) -> dict[str, Any]:
        with self.store.database.transaction() as c:
            data = context(c, self.store, self.auth, token, selected)
            pid = data["pid"]
            data.update(
                wishes=[],
                count=0,
                total=0,
                query=q,
                priced_count=0,
                sales_count=0,
                targets_count=0,
                rules_count=0,
            )
            if pid is None:
                return data
            clauses, args = ["w.profile_id=?", MEMBER], [pid]
            if q.q:
                escaped = q.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                clauses.append(NAME + " LIKE ? ESCAPE '\\'")
                args.append("%" + escaped + "%")
            for k in ("tracking", "alerts"):
                value = getattr(q, k)
                if value:
                    clauses.append("w." + k + "=?")
                    args.append(int(value == "yes"))
            if q.rules:
                clauses.append(
                    {
                        "configured": CONFIGURED,
                        "reset": NEEDS_RESET,
                        "none": "NOT (" + CONFIGURED + ")",
                    }[q.rules]
                )
            now = self.auth.clock()
            prefix = (
                "WITH eligible_prices AS (SELECT sw.appid,min(o.minor) current_minor,"
                "min(CASE WHEN o.activation='direct-steam' THEN o.minor END) direct_minor,"
                "min(CASE WHEN o.activation='steam-key' THEN o.minor END) third_minor,"
                "min(CASE WHEN o.discount>0 THEN o.minor END) sale_minor "
                "FROM wishlist sw JOIN price_mappings pm ON pm.appid=sw.appid AND pm.state='found' "
                "JOIN price_current pc ON pc.appid=pm.appid AND pc.mapping_revision=pm.revision "
                "JOIN price_observations o ON o.id=pc.observation_id "
                "JOIN price_health ph ON ph.appid=sw.appid AND ph.state='complete' "
                "WHERE sw.profile_id=? AND "
                + MEMBER.replace("w.", "sw.")
                + " AND o.country='US' AND o.currency='USD' AND o.eligible=1 "
                "AND o.edition='base-game' AND o.activation IN ('direct-steam','steam-key') "
                "AND o.evidence IS NOT NULL AND o.voucher IS NULL "
                "AND o.observed BETWEEN ? AND ? AND pc.retrieved BETWEEN ? AND ? "
                "AND (o.expiry IS NULL OR o.expiry>?) GROUP BY sw.appid) "
            )
            prefix_args = [pid, now - 14400, now, now - 14400, now, now]
            if q.offer:
                clauses.append(
                    {
                        "comparable": "ep.current_minor IS NOT NULL",
                        "direct": "ep.direct_minor IS NOT NULL",
                        "third-party": "ep.third_minor IS NOT NULL",
                        "unavailable": "ep.current_minor IS NULL",
                    }[q.offer]
                )
            if q.sale:
                clauses.append(
                    "ep.sale_minor IS NOT NULL"
                    if q.sale == "yes"
                    else "(ep.current_minor IS NOT NULL AND ep.sale_minor IS NULL)"
                )
            target_clause = "(w.target_minor IS NOT NULL AND ep.current_minor<=w.target_minor)"
            if q.reached:
                clauses.append(
                    target_clause
                    if q.reached == "yes"
                    else "(w.target_minor IS NOT NULL AND ep.current_minor>w.target_minor)"
                )
            join = (
                " FROM wishlist w LEFT JOIN games g ON g.appid=w.appid "
                "LEFT JOIN eligible_prices ep ON ep.appid=w.appid WHERE "
            )
            data["total"] = c.execute(
                "SELECT count(*) FROM wishlist w WHERE w.profile_id=? AND " + MEMBER, (pid,)
            ).fetchone()[0]
            metrics = c.execute(
                prefix + "SELECT count(ep.current_minor),count(ep.sale_minor),"
                "count(CASE WHEN ep.current_minor<=w.target_minor THEN 1 END)"
                + join
                + "w.profile_id=? AND "
                + MEMBER,
                [*prefix_args, pid],
            ).fetchone()
            data.update(priced_count=metrics[0], sales_count=metrics[1], targets_count=metrics[2])
            data["rules_count"] = c.execute(
                "SELECT count(*) FROM price_rules r JOIN wishlist w "
                "ON w.profile_id=r.profile_id AND w.appid=r.appid WHERE w.profile_id=? "
                "AND r.enabled=1 AND w.tracking=1 AND w.alerts=1 "
                "AND r.wish_revision=w.revision AND " + MEMBER,
                (pid,),
            ).fetchone()[0]
            where = " AND ".join(clauses)
            data["count"] = c.execute(
                prefix + "SELECT count(*)" + join + where, [*prefix_args, *args]
            ).fetchone()[0]
            wishes = [
                dict(r)
                for r in c.execute(
                    prefix
                    + "SELECT w.*,ep.current_minor,ep.direct_minor,ep.third_minor,ep.sale_minor,"
                    + CONFIGURED
                    + " AS configured,"
                    + NEEDS_RESET
                    + " AS needs_reset,"
                    + NAME
                    + " AS display_name"
                    + join
                    + where
                    + " ORDER BY "
                    + SORTS[q.sort]
                    + ",w.appid LIMIT ? OFFSET ?",
                    [*prefix_args, *args, q.size, (q.page - 1) * q.size],
                )
            ]
            quotes = private_steam_quotes(c, pid, tuple(w["appid"] for w in wishes), now)
            for wish in wishes:
                wish["private_quote"] = quotes.get(wish["appid"])
            data["wishes"] = wishes
            return data

    def detail(
        self, token: str, selected: str | None, aid: int, *, local: bool = False
    ) -> dict[str, Any]:
        integer(aid, 2**32 - 1)
        with self.store.database.transaction() as c:
            data = context(c, self.store, self.auth, token, selected)
            fields = "w.appid,w.name,w.note,w.manual,w.revision" if local else "w.*"
            row = c.execute(
                "SELECT " + fields + "," + NAME + " AS display_name FROM wishlist w "
                "LEFT JOIN games g ON g.appid=w.appid WHERE w.profile_id=? "
                "AND w.appid=? AND " + MEMBER,
                (data["pid"], aid),
            ).fetchone()
            if row is None:
                raise GameMissing()
            data["w"] = dict(row)
            data["owned"] = bool(
                c.execute(
                    "SELECT 1 FROM library WHERE profile_id=? AND appid=?", (data["pid"], aid)
                ).fetchone()
            )
            return data


@dataclass(frozen=True)
class Snapshot:
    """Provider-independent synthetic contract; no permitted live Steam interface implied."""

    rows: tuple[tuple[int, int | None, float | None], ...]
    observed: float
    outcome: str
    scope: str = "owner-visible-full"
    authoritative: bool = False

    def __post_init__(self) -> None:
        import math

        if (
            not isinstance(self.rows, tuple)
            or len(self.rows) > MAX_ROWS
            or type(self.observed) not in (float, int)
            or not math.isfinite(self.observed)
            or not 0 <= self.observed <= 253402300799
            or self.outcome
            not in ("complete", "partial", "filtered", "private", "unavailable", "valid_empty")
            or self.scope not in ("owner-visible-full", "shared-filtered")
            or type(self.authoritative) is not bool
        ):
            raise ValidationError("invalid wishlist snapshot")
        seen = set()
        for row in self.rows:
            if not isinstance(row, tuple) or len(row) != 3:
                raise ValidationError("invalid wishlist snapshot row")
            aid, priority, added = row
            integer(aid, 2**32 - 1)
            if priority is not None:
                integer(priority, 2**31 - 1, minimum=0)
            if added is not None and (
                type(added) not in (float, int)
                or not math.isfinite(added)
                or not 0 <= added <= self.observed
            ):
                raise ValidationError("invalid wishlist addition time")
            if aid in seen:
                raise ValidationError("duplicate wishlist snapshot AppID")
            seen.add(aid)
        if (
            self.outcome in ("private", "unavailable", "valid_empty")
            and self.rows
            or self.outcome == "complete"
            and not self.rows
            or self.authoritative
            and (
                self.scope != "owner-visible-full"
                or self.outcome not in ("complete", "valid_empty")
            )
        ):
            raise ValidationError("invalid wishlist snapshot completeness")


def apply_snapshot(c: sqlite3.Connection, pid: int, snap: Snapshot) -> None:
    """Internal commit primitive; future job must fence authority and exact consent first."""
    # Failed snapshots never create an apparent successful observation or reconcile absence.
    if snap.outcome in ("private", "unavailable"):
        return
    digest = hashlib.sha256(json.dumps(sorted(snap.rows)).encode()).hexdigest()
    head = c.execute(
        "SELECT observed,digest FROM wishlist_heads WHERE profile_id=? "
        "AND source='steam' AND scope=?",
        (pid, snap.scope),
    ).fetchone()
    if head and snap.observed < head[0]:
        return
    # Equal-time partial pages may repeat positives, but never silently change their
    # attributes or add a positive contradicting an authoritative complete head.
    positives = []
    for aid, priority, added in snap.rows:
        prior = c.execute(
            "SELECT present,priority,added,observed FROM wishlist_sources WHERE profile_id=? "
            "AND appid=? AND source='steam' AND scope=?",
            (pid, aid, snap.scope),
        ).fetchone()
        if prior and not snap.authoritative:
            if prior["observed"] > snap.observed:
                continue
            if prior["present"]:
                # A sparse page can confirm membership without re-stating attributes.
                # Do not carry these across an observed absence and later re-add.
                if priority is None:
                    priority = prior["priority"]
                if added is None:
                    added = prior["added"]
        if (
            prior
            and prior["observed"] == snap.observed
            and tuple(prior)[:3] != (1, priority, added)
        ):
            raise ValidationError("conflicting equal-time wishlist source row")
        if head and head[0] == snap.observed and (not prior or not prior["present"]):
            raise ValidationError("partial snapshot conflicts with complete head")
        positives.append((aid, priority, added))
    if head and snap.observed <= head[0]:
        if snap.observed == head[0] and snap.authoritative and digest != head[1]:
            raise ValidationError("conflicting equal-time wishlist snapshot")
        return
    affected = {r[0] for r in positives}
    if snap.authoritative:
        # Older partial positives must not overwrite newer source membership either.
        latest = c.execute(
            "SELECT max(observed) FROM wishlist_sources WHERE profile_id=? "
            "AND source='steam' AND scope=?",
            (pid, snap.scope),
        ).fetchone()[0]
        if latest is not None and latest >= snap.observed:
            raise ValidationError("snapshot predates or conflicts with source observations")
        removed = {
            r[0]
            for r in c.execute(
                "SELECT appid FROM wishlist_sources WHERE profile_id=? AND source='steam' "
                "AND scope=? AND present=1",
                (pid, snap.scope),
            )
        } - affected
        c.executemany(
            "UPDATE wishlist_sources SET present=0,observed=? WHERE profile_id=? "
            "AND source='steam' AND scope=? AND appid=?",
            [(snap.observed, pid, snap.scope, aid) for aid in removed],
        )
        affected.update(removed)
    for aid, priority, added in positives:
        c.execute(
            "INSERT INTO wishlist(profile_id,appid,manual,changed) VALUES(?,?,0,?) "
            "ON CONFLICT(profile_id,appid) DO NOTHING",
            (pid, aid, snap.observed),
        )
        c.execute(
            "INSERT INTO wishlist_sources VALUES(?,?,'steam',?,1,?,?,?) "
            "ON CONFLICT(profile_id,appid,source,scope) DO UPDATE SET "
            "present=1,priority=excluded.priority,added=excluded.added,observed=excluded.observed "
            "WHERE excluded.observed>wishlist_sources.observed",
            (pid, aid, snap.scope, priority, added, snap.observed),
        )
    if snap.authoritative:
        c.execute(
            "INSERT INTO wishlist_heads VALUES(?,'steam',?,?,?) "
            "ON CONFLICT(profile_id,source,scope) DO UPDATE SET "
            "observed=excluded.observed,digest=excluded.digest",
            (pid, snap.scope, snap.observed, digest),
        )
    for aid in affected:
        reconcile(c, pid, aid, snap.observed, source=True)
