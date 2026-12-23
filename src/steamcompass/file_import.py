"""Bounded, session-scoped file previews using the existing protected form transport."""

import base64
import hashlib
import secrets
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime
from itertools import batched
from typing import Any

from steamcompass.engine_models import METRICS, Entry, Outcome, Result, Scope, iso
from steamcompass.imports import Inspection, inspect_import
from steamcompass.library_import import LibraryImport
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Actor
from steamcompass.snapshots import Snapshots

CHUNK = 11700  # 15,600 URL-safe base64 characters plus form metadata
MAX_FILE = 4 * 1024 * 1024
LIFETIME = 600
FIELDS = ("name", "icon_reference", *METRICS)


@dataclass(repr=False)
class Draft:
    binding: str
    started: float
    size: int
    format: str
    timer: threading.Timer
    raw: bytearray = field(default_factory=bytearray)
    ready: list[Entry] = field(default_factory=list)
    decreases: list[Entry] = field(default_factory=list)
    fingerprint: bytes = b""
    completed: int | None = None


def _existing(c: sqlite3.Connection, pid: int, entries: list[Entry]) -> dict[int, sqlite3.Row]:
    rows = {}
    for group in batched(entries, 400):
        marks = ",".join("?" for _ in group)
        # Start with profile-local metadata too. A title may predate library membership.
        query = f"""
            WITH ids AS (
                SELECT appid FROM library WHERE profile_id=? AND appid IN ({marks})
                UNION SELECT appid FROM profile_games WHERE profile_id=? AND appid IN ({marks})
            )
            SELECT i.appid, l.appid AS owned, g.name, g.icon_reference, public.name AS shared,
            EXISTS(SELECT 1 FROM memberships WHERE profile_id=? AND appid=i.appid
                   AND scope='manual:v1' AND state='local' AND conflicted=0) AS local,
            {",".join("l." + k for k in METRICS)},
            (SELECT max(observed) FROM library_evidence
             WHERE profile_id=? AND appid=i.appid) AS metrics_at,
            (SELECT max(observed) FROM profile_game_evidence
             WHERE profile_id=? AND appid=i.appid) AS metadata_at
            FROM ids i JOIN games public ON public.appid=i.appid
            LEFT JOIN library l ON l.appid=i.appid AND l.profile_id=?
            LEFT JOIN profile_games g ON g.appid=i.appid AND g.profile_id=?
        """
        ids = [entry.game.appid for entry in group]
        for row in c.execute(query, (pid, *ids, pid, *ids, pid, pid, pid, pid, pid)):
            rows[row["appid"]] = row
    return rows


def _fingerprint(rows: dict[int, sqlite3.Row]) -> bytes:
    digest = hashlib.sha256()
    for aid in sorted(rows):
        digest.update(repr(tuple(rows[aid])).encode())
    return digest.digest()


def _compare(draft: Draft, report: Inspection, existing: dict[int, sqlite3.Row]) -> dict[str, Any]:
    counts = dict(
        added=0,
        updated=0,
        unchanged=0,
        conflicts=0,
        duplicates=report.duplicates,
        rejected=report.rejected,
    )
    rows = []
    observed = datetime.fromisoformat(iso(draft.started)).timestamp()
    for entry in report.entries:
        aid = entry.game.appid
        old = existing.get(aid)
        changes = []
        if old and old["owned"] and not old["local"]:
            changes.append("Add local membership")
        lower = False
        for key in FIELDS:
            new = getattr(entry.library if key in METRICS else entry.game, key)
            previous = old[key] if old else None
            if key == "name" and previous is None and old and old["owned"]:
                previous = old["shared"]
            if new is None or previous == new:
                continue
            label = key.replace("_", " ")
            if key == "icon_reference":
                changes.append("icon reference changed")
            else:
                changes.append(f"{label} {previous if previous is not None else '—'} → {new}")
            if (
                key in METRICS
                and key != "recent_minutes"
                and previous is not None
                and new < previous
            ):
                lower = True
        kind = "added" if not old or not old["owned"] else "updated"
        if kind == "updated" and not changes:
            kind = "unchanged"
        elif old and max(old["metrics_at"] or 0, old["metadata_at"] or 0) >= observed:
            kind = "conflicts"
            changes.insert(0, "Protected · same-time or newer evidence")
        elif lower:
            kind = "conflicts"
            changes.insert(0, "Lower value")
            draft.decreases.append(entry)
        else:
            draft.ready.append(entry)
        counts[kind] += 1
        rows.append(
            (
                kind,
                aid,
                entry.game.name or ((old["name"] or old["shared"]) if old else None),
                " · ".join(changes) or ("New membership" if kind == "added" else "Matches"),
            )
        )
    return dict(counts=counts, rows=rows, issues=report.issues, lower=len(draft.decreases))


class FileImports:
    """Single-process drafts. Only the explicit commit enters the existing snapshot writer."""

    def __init__(self, imports: LibraryImport):
        self.imports = imports
        self._lock = threading.Lock()
        self._drafts: dict[str, Draft] = {}

    def _expire(self, key: str) -> None:
        with self._lock:
            self._drafts.pop(key, None)

    def _discard(self, key: str) -> None:
        self._drafts.pop(key).timer.cancel()

    def close(self) -> None:
        """Release private previews and their expiry timers at service shutdown."""
        with self._lock:
            timers = [draft.timer for draft in self._drafts.values()]
            self._drafts.clear()
        for timer in timers:
            timer.cancel()
            timer.join()

    def handle(self, token: str, pid: int, form: dict[str, str]) -> dict[str, Any]:
        with self.imports.store.database.transaction() as c:
            session, binding = self.imports.access(c, token, pid)
        if not self._lock.acquire(blocking=False):
            return {"error": "busy"}
        try:
            now = self.imports.auth.clock()
            intent = form.get("intent")
            key = form.get("draft", "")
            if intent == "begin":
                size = form.get("size", "")
                fmt = form.get("format", "")
                if (
                    fmt not in ("csv", "json")
                    or len(size) > 8
                    or not size.isascii()
                    or not size.isdecimal()
                    or not 0 < int(size) <= MAX_FILE
                ):
                    raise ValidationError("invalid file")
                for prior, item in list(self._drafts.items()):
                    if item.binding == binding or now - item.started >= LIFETIME:
                        self._discard(prior)
                if len(self._drafts) >= 4:
                    return {"error": "busy"}
                key = secrets.token_urlsafe(32)
                timer = threading.Timer(LIFETIME, self._expire, (key,))
                timer.daemon = True
                self._drafts[key] = Draft(binding, now, int(size), fmt, timer)
                timer.start()
                return {"draft": key, "chunk": CHUNK}
            draft = self._drafts.get(key)
            if not draft or draft.binding != binding or not 0 <= now - draft.started < LIFETIME:
                return {"error": "expired"}
            if intent == "cancel" and draft.completed is None:
                self._discard(key)
                return {"cancelled": True}
            if intent == "commit" and form.get("confirm") == "yes" and draft.fingerprint:
                if draft.completed is not None:
                    return {"processed": draft.completed}
                choice = form.get("resolve")
                if choice not in ("keep", "replace"):
                    raise ValidationError("choose how to treat lower values")
                selected = draft.ready + (draft.decreases if choice == "replace" else [])
                if not selected:
                    raise ValidationError("no changes selected")
                result = Result(
                    Outcome.COMPLETE,
                    Scope("manual"),
                    draft.started,
                    tuple(selected),
                    source="manual",
                )

                def guard(c: sqlite3.Connection) -> None:
                    _, current = self.imports.access(c, token, pid)
                    if (
                        current != binding
                        or not 0 <= self.imports.auth.clock() - draft.started < LIFETIME
                    ):
                        raise AccessDenied()
                    # Personal edits never need to be locked out or overwritten.
                    rows = _existing(c, pid, draft.ready + draft.decreases)
                    if _fingerprint(rows) != draft.fingerprint:
                        raise Changed()

                def complete(c: sqlite3.Connection, outcome: Outcome) -> None:
                    if outcome != Outcome.COMPLETE:
                        raise Changed()

                try:
                    store = self.imports.store
                    Snapshots(store).apply(
                        Actor(session.user_id, store._authority),
                        pid,
                        result,
                        guard=guard,
                        complete=complete,
                    )
                except Changed:
                    self._discard(key)
                    return {"error": "changed"}
                draft.completed = len(selected)
                draft.ready.clear()
                draft.decreases.clear()
                return {"processed": draft.completed}
            if draft.fingerprint:
                raise ValidationError("preview already sealed")
            if intent == "append" and form.get("offset") == str(len(draft.raw)):
                block = base64.b64decode(
                    form.get("data", "").encode(), altchars=b"-_", validate=True
                )
                if not block or len(block) != min(CHUNK, draft.size - len(draft.raw)):
                    raise ValidationError("invalid chunk")
                draft.raw.extend(block)
                return {"offset": len(draft.raw)}
            if intent == "preview" and len(draft.raw) == draft.size:
                try:
                    report = inspect_import(bytes(draft.raw), draft.format, draft.started)
                    with self.imports.store.database.transaction() as c:
                        _, current = self.imports.access(c, token, pid)
                        if current != binding:
                            raise AccessDenied()
                        rows = _existing(c, pid, report.entries)
                    summary = _compare(draft, report, rows)
                    draft.raw.clear()
                    if report.issues or not (draft.ready or draft.decreases):
                        self._discard(key)
                    else:
                        # Revalidate only records eligible for this write at confirmation.
                        draft.fingerprint = _fingerprint(
                            {
                                e.game.appid: rows[e.game.appid]
                                for e in draft.ready + draft.decreases
                                if e.game.appid in rows
                            }
                        )
                    return summary
                except Exception:
                    self._discard(key)
                    raise
            raise ValidationError("invalid file import step")
        finally:
            self._lock.release()


class Changed(Exception):
    """The preview no longer represents the records that would be written."""
