"""Profile-local manual classifications, bounded tags and versioned typed searches."""

import json
import sqlite3
import unicodedata
from dataclasses import asdict, dataclass, replace
from typing import Any
from urllib.parse import urlencode

from steamcompass.auth import Auth
from steamcompass.enrichment import SCOPE
from steamcompass.library import NAME, GameMissing, context
from steamcompass.records import ValidationError, integer, text
from steamcompass.repository import Actor, Store

STATUSES = ("unclassified", "unstarted", "in-progress", "completed", "abandoned")
SORTS = {
    "name": NAME + " COLLATE NOCASE",
    "priority": "coalesce(b.priority,0) DESC",
    "status": "coalesce(b.status,'unclassified')",
    "playtime": "l.total_minutes DESC NULLS LAST",
}
JOIN = (
    " FROM library l JOIN games g ON g.appid=l.appid "
    "LEFT JOIN profile_games pg ON pg.profile_id=l.profile_id AND pg.appid=l.appid "
    "LEFT JOIN backlog b ON b.profile_id=l.profile_id AND b.appid=l.appid "
    "LEFT JOIN annotations a ON a.profile_id=l.profile_id AND a.appid=l.appid "
    "LEFT JOIN game_enrichment e ON e.appid=l.appid AND e.scope=? "
)
PERSONAL = (
    "coalesce(b.status,'unclassified') status,coalesce(b.priority,0) priority,"
    "coalesce(b.excluded,0) excluded,b.session_minutes,b.quick_minutes,b.normal_minutes,"
    "b.full_minutes,coalesce(b.revision,0) revision,b.changed,a.note"
)


def label(value: str, maximum: int) -> str:
    text(value, maximum)
    result = unicodedata.normalize("NFC", value).strip()
    if not result or any(unicodedata.category(c).startswith("C") for c in result):
        raise ValidationError("invalid personal label")
    text(result, maximum)
    return result


def tags(values: list[str]) -> tuple[str, ...]:
    if type(values) is not list or len(values) > 20:
        raise ValidationError("at most twenty tags")
    result = tuple(sorted({label(v, 32).casefold() for v in values}))
    if any("," in v for v in result):
        raise ValidationError("commas separate tag names")
    if any(len(v) > 32 for v in result):
        raise ValidationError("tag too long after case folding")
    return result


@dataclass(frozen=True)
class Query:
    q: str = ""
    status: str = ""
    tag: str = ""
    excluded: str = ""
    sort: str = "name"
    page: int = 1
    size: int = 50

    def __post_init__(self) -> None:
        text(self.q, 128, allow_empty=True)
        text(self.tag, 32, allow_empty=True)
        integer(self.page, 100000)
        integer(self.size, 100)
        if (
            self.status not in ("", *STATUSES)
            or self.excluded not in ("", "yes", "no")
            or self.sort not in SORTS
        ):
            raise ValidationError("invalid backlog query")

    @classmethod
    def parse(cls, values: Any) -> "Query":
        from steamcompass.wishlist import app_id

        # app_id supplies strict ASCII canonical positive integer validation.
        return cls(
            **{
                k: values.get(k, d)
                for k, d in [
                    ("q", ""),
                    ("status", ""),
                    ("tag", ""),
                    ("excluded", ""),
                    ("sort", "name"),
                ]
            },
            page=app_id(values.get("page", "1")),
            size=app_id(values.get("size", "50")),
        )

    def definition(self) -> str:
        fields = asdict(replace(self, page=1))
        fields.pop("page")
        return json.dumps({"version": 1, "filters": fields}, sort_keys=True)

    @classmethod
    def load(cls, raw: str) -> "Query":
        try:
            if len(raw) > 2048:
                raise ValueError()
            value = json.loads(raw)
            if (
                type(value) is not dict
                or set(value) != {"version", "filters"}
                or type(value["version"]) is not int
                or value["version"] != 1
            ):
                raise ValueError()
            fields = value["filters"]
            if type(fields) is not dict or set(fields) != {
                "q",
                "status",
                "tag",
                "excluded",
                "sort",
                "size",
            }:
                raise ValueError()
            if any(type(fields[k]) is not str for k in fields if k != "size"):
                raise ValueError()
            return cls(**fields)
        except (ValueError, TypeError, KeyError):
            raise ValidationError(
                "unsupported saved search; recreate with current filters"
            ) from None

    def url(self, pid: int, page: int | None = None) -> str:
        return "/backlog?" + urlencode(
            {"profile": pid, **asdict(replace(self, page=page or self.page))}
        )

    def where(self, pid: int) -> tuple[str, list[Any]]:
        clauses = ["l.profile_id=?"]
        args: list[Any] = [pid]
        if self.q:
            clauses.append(NAME + " LIKE ? ESCAPE '\\'")
            args.append(
                "%" + self.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            )
        if self.status:
            clauses.append("coalesce(b.status,'unclassified')=?")
            args.append(self.status)
        if self.tag:
            clauses.append(
                "EXISTS(SELECT 1 FROM personal_tags t WHERE "
                "t.profile_id=l.profile_id AND t.appid=l.appid AND t.tag=?)"
            )
            args.append(tags([self.tag])[0])
        if self.excluded:
            clauses.append("coalesce(b.excluded,0)=?")
            args.append(int(self.excluded == "yes"))
        return " AND ".join(clauses), args


def personal(c: sqlite3.Connection, pid: int, aid: int) -> dict[str, Any]:
    row = c.execute(
        "SELECT " + PERSONAL + JOIN + "WHERE l.profile_id=? AND l.appid=?", (SCOPE, pid, aid)
    ).fetchone()
    if row is None:
        raise GameMissing()
    return {
        **dict(row),
        "tags": [
            r[0]
            for r in c.execute(
                "SELECT tag FROM personal_tags WHERE profile_id=? AND appid=? ORDER BY tag",
                (pid, aid),
            )
        ],
    }


def statistics(c: sqlite3.Connection, pid: int) -> dict[str, Any]:
    rows = c.execute(
        "SELECT coalesce(b.status,'unclassified'),count(*)"
        + JOIN
        + "WHERE l.profile_id=? GROUP BY 1",
        (SCOPE, pid),
    ).fetchall()
    counts = {s: 0 for s in STATUSES} | dict(rows)
    r = c.execute(
        "SELECT count(*) total,count(CASE WHEN e.app_type='game' THEN 1 END) confirmed_games,"
        "count(l.total_minutes) "
        "known_playtime_count,"
        "count(CASE WHEN l.recent_minutes>0 THEN 1 END) recent_active,"
        "count(l.recent_minutes) recent_known,count(CASE WHEN b.excluded=1 THEN 1 END) excluded,"
        "count(CASE WHEN b.status IN ('unstarted','in-progress') THEN 1 END) explicit_backlog,"
        "count(CASE WHEN EXISTS(SELECT 1 FROM personal_tags t WHERE "
        "t.profile_id=l.profile_id AND t.appid=l.appid) THEN 1 END) tagged"
        + JOIN
        + "WHERE l.profile_id=?",
        (SCOPE, pid),
    ).fetchone()
    return {
        **dict(r),
        "known_minutes": sum(
            row[0]
            for row in c.execute(
                "SELECT total_minutes FROM library WHERE profile_id=? AND "
                "total_minutes IS NOT NULL",
                (pid,),
            )
        ),
        "statuses": counts,
        "classified": sum(counts.values()) - counts["unclassified"],
    }


class Backlog:
    def __init__(self, store: Store, auth: Auth) -> None:
        self.store, self.auth = store, auth

    def authorize(self, c: sqlite3.Connection, token: str, pid: int) -> None:
        s = self.auth._session(c, token)
        self.store._authorize(c, Actor(s.user_id, self.store._authority), pid)

    def edit(self, token: str, pid: int, aid: int, revision: int, values: dict[str, Any]) -> None:
        self.bulk(token, pid, [(aid, revision)], values)

    def bulk(
        self, token: str, pid: int, selected: list[tuple[int, int]], values: dict[str, Any]
    ) -> None:
        if not 1 <= len(selected) <= 100 or len({a for a, _ in selected}) != len(selected):
            raise ValidationError("select one to one hundred explicit records")
        allowed = {
            "status",
            "priority",
            "excluded",
            "session_minutes",
            "quick_minutes",
            "normal_minutes",
            "full_minutes",
            "tags",
            "note",
        }
        if not values or set(values) - allowed:
            raise ValidationError("invalid annotation fields")
        for k, v in values.items():
            if k == "status" and v not in STATUSES:
                raise ValidationError("invalid manual status")
            if k == "priority":
                integer(v, 3, minimum=0)
            if k == "excluded" and type(v) is not bool:
                raise ValidationError("invalid exclusion")
            if k.endswith("_minutes") and v is not None:
                integer(v, 1440 if k == "session_minutes" else 600000)
            if k == "note":
                text(v, 4096, allow_empty=True)
        new_tags = tags(values["tags"]) if "tags" in values else None
        for aid, revision in selected:
            integer(aid, 2**32 - 1)
            integer(revision, minimum=0)
        with self.store.database.transaction(write=True) as c:
            self.authorize(c, token, pid)
            # All selected identities/revisions validate before any write.
            for aid, revision in selected:
                if personal(c, pid, aid)["revision"] != revision:
                    raise ValidationError("personal record changed; reload")
            if new_tags is not None:
                vocabulary = {
                    r[0]
                    for r in c.execute(
                        "SELECT DISTINCT tag FROM personal_tags WHERE profile_id=?", (pid,)
                    )
                }
                if len(vocabulary | set(new_tags)) > 200:
                    raise ValidationError("profile tag vocabulary limit reached")
            columns = sorted(set(values) - {"tags", "note"})
            for aid, _ in selected:
                c.execute(
                    "INSERT INTO backlog(profile_id,appid,revision,changed) "
                    "VALUES(?,?,1,?) ON CONFLICT(profile_id,appid) DO UPDATE "
                    "SET revision=revision+1,changed=excluded.changed",
                    (pid, aid, self.auth.clock()),
                )
                if columns:
                    c.execute(
                        "UPDATE backlog SET "
                        + ",".join(k + "=?" for k in columns)
                        + " WHERE profile_id=? AND appid=?",
                        [*(values[k] for k in columns), pid, aid],
                    )
                if new_tags is not None:
                    c.execute(
                        "DELETE FROM personal_tags WHERE profile_id=? AND appid=?", (pid, aid)
                    )
                    c.executemany(
                        "INSERT INTO personal_tags VALUES(?,?,?)", [(pid, aid, t) for t in new_tags]
                    )
                if "note" in values:
                    c.execute(
                        "INSERT INTO annotations VALUES(?,?,?) ON "
                        "CONFLICT(profile_id,appid) DO UPDATE SET "
                        "note=excluded.note",
                        (pid, aid, values["note"]),
                    )

    def browse(
        self, token: str, selected: str | None, q: Query, search: int | None = None
    ) -> dict[str, Any]:
        with self.store.database.transaction() as c:
            data = context(c, self.store, self.auth, token, selected)
            pid = data["pid"]
            data.update(
                query=q, games=[], count=0, stats=None, statuses=STATUSES, tags=[], searches=[]
            )
            if pid is None:
                return data
            if search is not None:
                row = c.execute(
                    "SELECT definition FROM saved_searches WHERE profile_id=? AND id=?",
                    (pid, search),
                ).fetchone()
                if row is None:
                    raise GameMissing()
                q = Query.load(row[0])
                data["query"] = q
            where, args = q.where(pid)
            data["count"] = c.execute(
                "SELECT count(*)" + JOIN + "WHERE " + where, [SCOPE, *args]
            ).fetchone()[0]
            data["games"] = [
                dict(r)
                for r in c.execute(
                    "SELECT l.appid,"
                    + NAME
                    + " name,"
                    + PERSONAL
                    + JOIN
                    + "WHERE "
                    + where
                    + " ORDER BY "
                    + SORTS[q.sort]
                    + ",l.appid LIMIT ? OFFSET ?",
                    [SCOPE, *args, q.size, (q.page - 1) * q.size],
                )
            ]
            data["stats"] = statistics(c, pid)
            data["tags"] = [
                r[0]
                for r in c.execute(
                    "SELECT DISTINCT tag FROM personal_tags WHERE profile_id=? "
                    "ORDER BY tag LIMIT 200",
                    (pid,),
                )
            ]
            data["searches"] = [
                dict(r)
                for r in c.execute(
                    "SELECT id,name,revision,definition FROM saved_searches "
                    "WHERE profile_id=? ORDER BY name,id LIMIT 50",
                    (pid,),
                )
            ]
            return data

    def save_search(
        self,
        token: str,
        pid: int,
        name: str,
        q: Query,
        sid: int | None = None,
        revision: int = 0,
        delete: bool = False,
    ) -> None:
        name = label(name, 64)
        with self.store.database.transaction(write=True) as c:
            self.authorize(c, token, pid)
            if sid is None:
                if (
                    delete
                    or c.execute(
                        "SELECT count(*) FROM saved_searches WHERE profile_id=?", (pid,)
                    ).fetchone()[0]
                    >= 50
                ):
                    raise ValidationError("saved search limit reached")
                if c.execute(
                    "SELECT 1 FROM saved_searches WHERE profile_id=? AND name=?", (pid, name)
                ).fetchone():
                    raise ValidationError("search name already used")
                c.execute(
                    "INSERT INTO "
                    "saved_searches(profile_id,name,definition,revision) "
                    "VALUES(?,?,?,1)",
                    (pid, name, q.definition()),
                )
            else:
                row = c.execute(
                    "SELECT revision FROM saved_searches WHERE profile_id=? AND id=?", (pid, sid)
                ).fetchone()
                if row is None:
                    raise GameMissing()
                if row[0] != revision:
                    raise ValidationError("saved search changed; reload")
                if delete:
                    c.execute("DELETE FROM saved_searches WHERE profile_id=? AND id=?", (pid, sid))
                else:
                    if c.execute(
                        "SELECT 1 FROM saved_searches WHERE profile_id=? AND name=? AND id<>?",
                        (pid, name, sid),
                    ).fetchone():
                        raise ValidationError("search name already used")
                    c.execute(
                        "UPDATE saved_searches SET "
                        "name=?,definition=?,revision=revision+1 WHERE "
                        "profile_id=? AND id=?",
                        (name, q.definition(), pid, sid),
                    )
