"""Bounded profile-scoped Library projections. Rendering never dispatches providers."""

import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any
from urllib.parse import urlencode

from steamcompass.auth import Auth
from steamcompass.community import cache_path, evidence, read_evidence
from steamcompass.enrichment import BOOLEAN_FIELDS, COLUMNS, REVIEW_SCOPE, SCOPE
from steamcompass.qualification_reader import qualification_read
from steamcompass.records import ValidationError, integer, text
from steamcompass.repository import AccessDenied, Actor, Store

STATUSES = ("unclassified", "unstarted", "in-progress", "completed", "abandoned")
SORTS = {
    "name": "name COLLATE NOCASE ASC",
    "name_desc": "name COLLATE NOCASE DESC",
    "priority": "coalesce(b.priority,0) DESC",
    "playtime": "l.total_minutes DESC NULLS LAST",
    "least_played": "l.total_minutes ASC NULLS LAST",
    "recent": "l.recent_minutes DESC NULLS LAST",
    "activity": "l.last_played_raw DESC NULLS LAST",
    "reviews": "(100.0*r.review_positive/nullif(r.review_total,0)) DESC NULLS LAST",
    "lowest_reviews": "(100.0*r.review_positive/nullif(r.review_total,0)) ASC NULLS LAST",
    "review_count": "r.review_total DESC NULLS LAST",
}
FILTERS = {
    "status": STATUSES,
    "excluded": ("yes", "no"),
    **{name: ("yes", "no", "unknown") for name in BOOLEAN_FIELDS},
    "community": (
        "context",
        "outcomes_unknown",
        "qualified_outcomes",
        "compatible",
        "unfavorable",
        "mixed",
        "insufficient",
        "obsolete",
        "unknown",
    ),
    "controller": ("full", "partial", "none", "unknown"),
    "deck": ("verified", "playable", "unsupported", "unknown", "future"),
    "reviews": ("positive", "mixed", "negative", "unrated", "unknown"),
    "total": ("played", "zero", "unknown"),
    "recent": ("played", "zero", "unknown"),
}
LABELS = {name: name.replace("_", " ").capitalize() for name in FILTERS} | {
    "status": "Backlog status",
    "excluded": "Excluded from picks",
    "total": "Total playtime",
    "recent": "Recent playtime",
    "deck": "Steam Deck",
}
JOIN = (
    " FROM library l JOIN games g ON g.appid=l.appid "
    "LEFT JOIN profile_games pg ON pg.profile_id=l.profile_id AND pg.appid=l.appid "
    "LEFT JOIN backlog b ON b.profile_id=l.profile_id AND b.appid=l.appid "
    "LEFT JOIN game_enrichment e ON e.appid=l.appid AND e.scope=? "
    "LEFT JOIN game_enrichment r ON r.appid=l.appid AND r.scope=e.scope AND r.review_scope=? "
)
NAME = "coalesce(pg.name,g.name,'Untitled local game')"
SELECT = (
    "SELECT l.*, "
    + NAME
    + " AS name,"
    + ",".join("e." + k for k in COLUMNS if not k.startswith("review_"))
    + ",r.review_positive,r.review_negative,r.review_total,r.review_scope,"
    "e.review_scope AS recorded_review_scope,l.appid AS appid,"
    "coalesce(b.status,'unclassified') AS status,coalesce(b.priority,0) AS priority,"
    "coalesce(b.excluded,0) AS excluded,"
    "pc.total AS community_count,pc.latest AS community_latest,pc.works AS community_outcome"
)


def joins(c: sqlite3.Connection, store: Store) -> str:
    if store._qualification is not None:
        store._qualification.attach(c, store.database.path)
        return JOIN + "LEFT JOIN report_cache.app_summary pc ON pc.appid=l.appid "
    path = cache_path(store.database.path) / "reports.sqlite3"
    try:
        if path.is_file():
            c.execute("ATTACH DATABASE ? AS report_cache", (path.as_uri() + "?mode=ro",))
            c.execute(
                "SELECT appid,total,latest,works,problems,fails FROM report_cache.app_summary "
                "LIMIT 0"
            )
            from steamcompass.proton_cache import ordinary_cache_allowed

            if ordinary_cache_allowed(c, "report_cache."):
                return JOIN + "LEFT JOIN report_cache.app_summary pc ON pc.appid=l.appid "
    except (OSError, sqlite3.Error):
        pass
    return JOIN + (
        "LEFT JOIN (SELECT NULL appid,NULL total,NULL latest,NULL works,NULL problems,NULL "
        "fails) pc "
        "ON pc.appid=l.appid "
    )


@dataclass(frozen=True)
class Browse:
    q: str = ""
    view: str = "grid"
    sort: str = "name"
    page: int = 1
    size: int = 50
    genre: str = ""
    filters: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "filters", MappingProxyType(dict(self.filters)))
        text(self.q, 128, allow_empty=True)
        text(self.genre, 64, allow_empty=True)
        integer(self.page, 100000)
        integer(self.size, 100)
        if self.view not in ("grid", "table") or self.sort not in SORTS:
            raise ValidationError("invalid library view or sort")
        if any(k not in FILTERS or v not in FILTERS[k] for k, v in self.filters.items()):
            raise ValidationError("invalid library filter")

    @classmethod
    def parse(cls, params: Mapping[str, str]) -> "Browse":
        try:
            numbers = []
            for name, default in (("page", "1"), ("size", "50")):
                raw = params.get(name, default)
                if not raw.isascii() or not raw.isdecimal() or len(raw) > 6:
                    raise ValueError()
                numbers.append(int(raw))
            return cls(
                q=params.get("q", ""),
                view=params.get("view", "grid"),
                sort=params.get("sort", "name"),
                page=numbers[0],
                size=numbers[1],
                genre=params.get("genre", ""),
                filters={k: params[k] for k in FILTERS if params.get(k)},
            )
        except ValueError:
            raise ValidationError("invalid library query") from None

    def query(self, pid: int, **changes: Any) -> str:
        b = replace(self, **changes)
        return urlencode(
            {
                **({"profile": pid} if pid else {}),
                "q": b.q,
                "view": b.view,
                "sort": b.sort,
                "page": b.page,
                "size": b.size,
                "genre": b.genre,
                **b.filters,
            }
        )

    def where(
        self, pid: int, now: float = 0, *, legacy_reports: bool = False
    ) -> tuple[str, list[Any]]:
        clauses = ["l.profile_id=?"]
        args: list[Any] = [pid]
        if self.q:
            match = NAME + " LIKE ? ESCAPE '\\'"
            escaped = self.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            args.append("%" + escaped + "%")
            if self.q.isascii() and self.q.isdecimal() and len(self.q) <= 10:
                match += " OR l.appid=?"
                args.append(int(self.q))
            clauses.append(match)
        if self.genre:
            if self.genre == "unknown":
                clauses.append("e.genres IS NULL")
            else:
                clauses.append("EXISTS(SELECT 1 FROM json_each(e.genres) WHERE value=?)")
                args.append(self.genre)
        for key, value in self.filters.items():
            if key == "status":
                clauses.append("coalesce(b.status,'unclassified')=?")
                args.append(value)
            elif key == "excluded":
                clauses.append("coalesce(b.excluded,0)=?")
                args.append(int(value == "yes"))
            elif key in BOOLEAN_FIELDS:
                clauses.append(f"e.{key} IS NULL" if value == "unknown" else f"e.{key}=?")
                if value != "unknown":
                    args.append(int(value == "yes"))
            elif key in ("controller", "deck"):
                if value == "unknown":
                    clauses.append(f"(e.{key} IS NULL OR e.{key}='unknown')")
                else:
                    clauses.append(f"e.{key}=?")
                    args.append(value)
            elif key in ("total", "recent"):
                column = "l." + key + "_minutes"
                clauses.append(
                    column + {"unknown": " IS NULL", "zero": "=0", "played": ">0"}[value]
                )
            elif key == "community":
                if value == "unknown":
                    clauses.append("pc.total IS NULL")
                elif value == "context":
                    clauses.append("pc.total>0 AND pc.works IS NULL AND pc.latest BETWEEN ? AND ?")
                    args.extend([now - 365 * 86400, now])
                elif value == "outcomes_unknown":
                    clauses.append("pc.total>0 AND pc.works IS NULL")
                elif value == "obsolete":
                    clauses.append("pc.latest<?")
                    args.append(now - 365 * 86400)
                elif legacy_reports:
                    # Only the authored v1 schema supports all-context outcomes.
                    # Count distinct recent observations, not all-time support.
                    threshold = {
                        "qualified_outcomes": "count(*)>=3",
                        "compatible": "count(*)>=3 AND min(outcome='works')=1",
                        "unfavorable": "count(*)>=3 AND max(outcome='works')=0",
                        "mixed": "count(*)>=3 AND min(outcome='works')<>max(outcome='works')",
                        "insufficient": "count(*) BETWEEN 1 AND 2",
                    }[value]
                    clauses.append(
                        "EXISTS (SELECT count(*) FROM report_cache.reports "
                        "WHERE appid=l.appid AND stamp BETWEEN ? AND ? HAVING " + threshold + ")"
                    )
                    args.extend([now - 365 * 86400, now])
                elif value == "insufficient":
                    clauses.append("pc.latest BETWEEN ? AND ? AND pc.works IS NULL")
                    args.extend([now - 365 * 86400, now])
                else:
                    clauses.append("0")
            elif key == "reviews":
                clauses.append(
                    {
                        "unknown": "r.review_total IS NULL",
                        "unrated": "r.review_total=0",
                        "positive": (
                            "r.review_total>0 AND 100.0*r.review_positive/r.review_total>=80"
                        ),
                        "mixed": (
                            "r.review_total>0 AND "
                            "100.0*r.review_positive/r.review_total>=40 AND "
                            "100.0*r.review_positive/r.review_total<80"
                        ),
                        "negative": (
                            "r.review_total>0 AND 100.0*r.review_positive/r.review_total<40"
                        ),
                    }[value]
                )
        return " AND ".join("(" + clause + ")" for clause in clauses), args

    def without(self, pid: int, key: str) -> str:
        """Remove a single search term without losing the rest of the browse context."""
        if key in ("q", "genre"):
            return self.query(pid, page=1, **{key: ""})
        return self.query(pid, page=1, filters={k: v for k, v in self.filters.items() if k != key})


def context(
    c: sqlite3.Connection, store: Store, auth: Auth, token: str, selected: str | None
) -> dict[str, Any]:
    s = auth._session(c, token)
    actor = Actor(s.user_id, store._authority)
    profiles = [
        r[0]
        for r in c.execute(
            "SELECT p.id FROM steam_profiles p WHERE ?='admin' OR EXISTS(SELECT 1 FROM "
            "profile_assignments a WHERE a.profile_id=p.id AND a.user_id=?) "
            "ORDER BY p.id LIMIT 100",
            (s.role, s.user_id),
        )
    ]
    if selected is not None and (
        not selected.isascii() or not selected.isdecimal() or len(selected) > 10
    ):
        raise AccessDenied()
    pid = int(selected) if selected else (profiles[0] if profiles else None)
    if pid is not None:
        store._authorize(c, actor, pid)
    return {"s": s, "profiles": profiles, "pid": pid}


def decorate(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["genres"] = json.loads(data["genres"]) if data["genres"] else None
    data["review_scope_label"] = (
        "All languages · Steam purchases only · off-topic activity excluded"
        if data["review_scope"] == REVIEW_SCOPE
        else "Unavailable or unqualified scope"
    )
    total = data["review_total"]
    data["review_label"] = (
        "Unavailable"
        if total is None
        else "Unrated"
        if total == 0
        else f"{round(100 * data['review_positive'] / total)}% positive · {total:,} reviews"
    )
    return data


def browse_data(
    store: Store, auth: Auth, token: str, selected: str | None, b: Browse
) -> dict[str, Any]:
    with (
        qualification_read(store._qualification, store.database.path),
        store.database.transaction() as c,
    ):
        data = context(c, store, auth, token, selected)
        pid = data["pid"]
        data.update(
            b=b, games=[], count=0, total=0, genres=[], filters=FILTERS, labels=LABELS, sorts=SORTS
        )
        if pid is None:
            return data
        join = joins(c, store)
        now = auth.clock()
        legacy = False
        if b.filters.get("community") in {
            "qualified_outcomes",
            "compatible",
            "unfavorable",
            "mixed",
            "insufficient",
        }:
            from steamcompass.proton_cache import ordinary_cache_allowed

            if store._qualification is None and ordinary_cache_allowed(c, "report_cache."):
                legacy = c.execute("PRAGMA report_cache.user_version").fetchone()[0] == 1
        where, args = b.where(pid, now, legacy_reports=legacy)
        if data["s"].role == "admin" and store._qualification is None:
            data["can_import"] = (
                c.execute(
                    "SELECT 1 FROM profile_consent WHERE profile_id=? "
                    "AND scope='local.profile' AND status='granted'",
                    (pid,),
                ).fetchone()
                is not None
            )
        data["total"] = c.execute(
            "SELECT count(*) FROM library WHERE profile_id=?", (pid,)
        ).fetchone()[0]
        data["count"] = data["total"]
        if b.q or b.genre or b.filters:
            data["count"] = c.execute(
                "SELECT count(*)" + join + "WHERE " + where, [SCOPE, REVIEW_SCOPE, *args]
            ).fetchone()[0]
        data["games"] = [
            decorate(r)
            for r in c.execute(
                SELECT
                + join
                + " WHERE "
                + where
                + " ORDER BY "
                + SORTS[b.sort]
                + ",l.appid ASC LIMIT ? OFFSET ?",
                [SCOPE, REVIEW_SCOPE, *args, b.size, (b.page - 1) * b.size],
            )
        ]
        annotate_evidence(c, data["games"], now)
        for game in data["games"]:
            latest = game["community_latest"]
            game["community_stale"] = (
                isinstance(latest, (int, float)) and latest < now - 365 * 86400
            )
        data["genres"] = [
            r[0]
            for r in c.execute(
                "SELECT DISTINCT j.value FROM library l JOIN game_enrichment e ON e.appid=l.appid "
                "AND e.scope=? JOIN json_each(e.genres) j WHERE l.profile_id=? "
                "ORDER BY j.value LIMIT 100",
                (SCOPE, pid),
            )
        ]
        return data


def freshness(field: str, observed: float, now: float) -> str:
    age = now - observed
    lifetime = 86400 if field.startswith("review_") else 7 * 86400
    return "Uncertain" if age < 0 else "Stale" if age > lifetime else "Available"


def annotate_evidence(c: sqlite3.Connection, games: list[dict[str, Any]], now: float) -> None:
    """Read evidence warnings only for the visible page, in one bounded query."""
    if not games:
        return
    page = {game["appid"]: game for game in games}
    for game in games:
        game["warnings"] = {}
    placeholders = ",".join("?" for _ in page)
    for appid, fact, observed, conflict in c.execute(
        "SELECT appid,field,observed,conflicted FROM public_fields WHERE scope=? "
        f"AND appid IN ({placeholders}) AND field IN "
        "('deck','native_linux','review_positive','review_negative','review_total','review_scope')",
        [SCOPE, *page],
    ):
        key = "reviews" if fact.startswith("review_") else fact
        if key == "reviews" and page[appid]["review_total"] is None:
            continue
        state = freshness(fact, observed, now)
        warnings = page[appid]["warnings"]
        if conflict:
            warnings[key] = "Conflicting"
        elif state != "Available":
            warnings.setdefault(key, state)


class GameMissing(Exception):
    """Same response for absent, unowned and private-only game IDs."""


def detail_data(
    store: Store, auth: Auth, token: str, selected: str | None, appid: int, b: Browse
) -> dict[str, Any]:
    with detail_snapshot(store, auth, token, selected, appid, b) as (data, _):
        return data


@contextmanager
def detail_snapshot(
    store: Store, auth: Auth, token: str, selected: str | None, appid: int, b: Browse
) -> Iterator[tuple[dict[str, Any], sqlite3.Connection]]:
    """Keep summary, device evidence and personal overrides on the same snapshot."""
    integer(appid, 2**32 - 1)
    with (
        qualification_read(store._qualification, store.database.path),
        store.database.transaction() as c,
    ):
        data = context(c, store, auth, token, selected)
        if not c.execute(
            "SELECT 1 FROM library WHERE profile_id=? AND appid=?", (data["pid"], appid)
        ).fetchone():
            raise GameMissing()
        join = joins(c, store)
        row = c.execute(
            SELECT + ",a.note" + join + "LEFT JOIN annotations a ON a.profile_id=l.profile_id "
            "AND a.appid=l.appid WHERE l.profile_id=? AND l.appid=?",
            (SCOPE, REVIEW_SCOPE, data["pid"], appid),
        ).fetchone()
        if row is None:
            raise GameMissing()
        data.update(g=decorate(row), b=b)
        now = auth.clock()
        data["evaluated_at"] = now
        if store._qualification is not None:
            data["community"] = evidence(
                cache_path(store.database.path), appid, now, _qualification=store._qualification
            )
        else:
            data["community"] = read_evidence(c, appid, now, attached=True)
        if data["community"] is not None:
            latest = data["g"]["community_latest"]
            data["community"]["stale"] = (
                isinstance(latest, (int, float)) and latest < now - 365 * 86400
            )
            data["community"]["observed"] = latest
        data["health"] = [
            dict(r)
            for r in c.execute(
                "SELECT kind,outcome,last_attempt,last_success FROM enrichment_health WHERE "
                "profile_id=? AND appid=?",
                (data["pid"], appid),
            )
        ]
        data["facts"] = [
            dict(r)
            for r in c.execute(
                "SELECT field,source,observed,conflicted FROM public_fields WHERE appid=? AND "
                "scope=? "
                "ORDER BY field",
                (appid, SCOPE),
            )
        ]
        for fact in data["facts"]:
            fact["date"] = datetime.fromtimestamp(fact["observed"], UTC).strftime(
                "%d %b %Y · %H:%M UTC"
            )
            fact["freshness"] = freshness(fact["field"], fact["observed"], auth.clock())
        data["achievement"] = c.execute(
            "SELECT * FROM achievement_status WHERE profile_id=? AND appid=?",
            (data["pid"], appid),
        ).fetchone()
        data["memberships"] = [
            dict(r)
            for r in c.execute(
                "SELECT scope,state,observed,conflicted FROM memberships WHERE profile_id=? "
                "AND appid=? "
                "ORDER BY scope LIMIT 20",
                (data["pid"], appid),
            )
        ]
        yield data, c


def save_note(store: Store, auth: Auth, token: str, pid: int, appid: int, note: str) -> None:
    text(note, 4096, allow_empty=True)
    integer(appid, 2**32 - 1)
    with store.database.transaction(write=True) as c:
        s = auth._session(c, token)
        store._authorize(c, Actor(s.user_id, store._authority), pid)
        if not c.execute(
            "SELECT 1 FROM library WHERE profile_id=? AND appid=?", (pid, appid)
        ).fetchone():
            raise GameMissing()
        c.execute(
            "INSERT INTO backlog(profile_id,appid,revision,changed) VALUES(?,?,1,?) "
            "ON CONFLICT(profile_id,appid) DO UPDATE SET "
            "revision=revision+1,changed=excluded.changed",
            (pid, appid, auth.clock()),
        )
        c.execute(
            "INSERT INTO annotations VALUES(?,?,?) ON CONFLICT(profile_id,appid) "
            "DO UPDATE SET note=excluded.note",
            (pid, appid, note),
        )
