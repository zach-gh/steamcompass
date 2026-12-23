"""Normalized, independently obtained public facts and scoped achievement observations.

No credentials, discovery or network dispatch. Synthetic callers supply explicit evidence.
"""

import json
import math
import sqlite3
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from steamcompass.records import ValidationError, integer, text
from steamcompass.repository import Actor, Store

SCOPE = "en-US:US"
# Official enum 0 is Steam purchases only; this existing numeric identity is unchanged.
REVIEW_SCOPE = "languages=all:review_type=0:purchase_type=0:offtopic=excluded"
REVIEW_FIELDS = ("review_positive", "review_negative", "review_total", "review_scope")
BOOLEAN_FIELDS = (
    "single_player",
    "local_multiplayer",
    "online_multiplayer",
    "local_coop",
    "online_coop",
    "native_linux",
)
COLUMNS = (
    *BOOLEAN_FIELDS,
    "app_type",
    "genres",
    "controller",
    "deck",
    "review_positive",
    "review_negative",
    "review_total",
    "review_scope",
    "artwork",
)


def moment(value: float) -> None:
    if (
        type(value) not in (float, int)
        or not math.isfinite(value)
        or not 0 <= value <= 253402300799
    ):
        raise ValidationError("invalid observation time")


@dataclass(frozen=True)
class PublicObservation:
    appid: int
    fields: Mapping[str, Any]
    observed: float
    scope: str = SCOPE
    source: str = "synthetic"

    def __post_init__(self) -> None:
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))
        integer(self.appid, 2**32 - 1)
        moment(self.observed)
        if self.scope != SCOPE or self.source not in (
            "synthetic",
            "synthetic.valve-deck",
            "steam.reviews",
            "qualified-public",
        ):
            raise ValidationError("unqualified public scope/source")
        if set(self.fields) - set(COLUMNS):
            raise ValidationError("unknown public field")
        if self.source == "steam.reviews" and (
            set(self.fields).difference(REVIEW_FIELDS)
            or any(self.fields.get(k) is None for k in REVIEW_FIELDS[:3])
        ):
            raise ValidationError("Steam reviews require a complete aggregate only")
        if self.source == "synthetic.valve-deck" and set(self.fields) != {"deck"}:
            raise ValidationError("Deck observations require a separate assessment")
        if self.source == "qualified-public" and set(self.fields).intersection(
            ("deck", *REVIEW_FIELDS)
        ):
            raise ValidationError("distinct source required for ratings and assessments")
        for name, value in self.fields.items():
            if value is None:
                continue
            if name in BOOLEAN_FIELDS and type(value) is not bool:
                raise ValidationError("invalid tri-state observation")
            if name == "genres":
                if not isinstance(value, tuple) or len(value) > 32:
                    raise ValidationError("invalid genres")
                for genre in value:
                    text(genre, 64)
                if len(set(value)) != len(value):
                    raise ValidationError("duplicate genres")
            if name in ("app_type", "controller", "deck"):
                text(value, 64)
                if name == "controller" and value not in ("full", "partial", "none", "unknown"):
                    raise ValidationError("invalid controller category")
                if name == "deck" and value not in (
                    "verified",
                    "playable",
                    "unsupported",
                    "unknown",
                    "future",
                ):
                    raise ValidationError("invalid assessment")
            if name == "review_scope" and value != REVIEW_SCOPE:
                raise ValidationError("unqualified review scope")
            if name == "artwork" and value != "local-placeholder":
                raise ValidationError("remote artwork remains unqualified")
            if name.startswith("review_") and name != "review_scope":
                integer(value, minimum=0)
        counts = [self.fields.get("review_" + key) for key in ("positive", "negative", "total")]
        if self.fields.get("review_scope") is not None and counts[2] is None:
            raise ValidationError("missing review denominator")
        if any(v is not None for v in counts):
            if (
                any(v is None for v in counts)
                or sum(v for v in counts[:2] if v is not None) != counts[2]
            ):
                raise ValidationError("review denominator mismatch")
            object.__setattr__(
                self, "fields", MappingProxyType({**self.fields, "review_scope": REVIEW_SCOPE})
            )


def write_public(c: sqlite3.Connection, observation: PublicObservation) -> None:
    """Trusted normalized-public boundary; never pass private library response names here."""
    c.execute(
        "INSERT INTO games VALUES(?,NULL,NULL,'identity','1970-01-01T00:00:00+00:00') "
        "ON CONFLICT DO NOTHING",
        (observation.appid,),
    )
    c.execute(
        "INSERT INTO game_enrichment(appid,scope) VALUES(?,?) ON CONFLICT DO NOTHING",
        (observation.appid, observation.scope),
    )
    # A review denominator is one inseparable comparable observation.
    for field, value in observation.fields.items():
        if value is None:
            continue
        encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
        old = c.execute(
            "SELECT * FROM public_fields WHERE appid=? AND scope=? AND field=?",
            (observation.appid, observation.scope, field),
        ).fetchone()
        if old and old["observed"] > observation.observed:
            continue
        if old and old["observed"] == observation.observed:
            if old["value"] != encoded:
                c.execute(
                    "UPDATE public_fields SET conflicted=1 WHERE appid=? AND scope=? AND field=?",
                    (observation.appid, observation.scope, field),
                )
            continue
        c.execute(
            "INSERT INTO public_fields VALUES(?,?,?,?,?,?,0) ON CONFLICT(appid,scope,field) "
            "DO UPDATE SET value=excluded.value,source=excluded.source,"
            "observed=excluded.observed,conflicted=0",
            (
                observation.appid,
                observation.scope,
                field,
                encoded,
                observation.source,
                observation.observed,
            ),
        )
        # Column names come only from validated COLUMNS, never browser/provider identifiers.
        projected = (
            encoded if field == "genres" else int(value) if isinstance(value, bool) else value
        )
        c.execute(
            f"UPDATE game_enrichment SET {field}=? WHERE appid=? AND scope=?",
            (projected, observation.appid, observation.scope),
        )


class Enrichment:
    def __init__(self, store: Store) -> None:
        self.store = store

    def public(self, observation: PublicObservation) -> None:
        with self.store.database.transaction(write=True) as c:
            write_public(c, observation)

    def achievements(
        self,
        actor: Actor,
        pid: int,
        appid: int,
        state: str,
        definitions: Mapping[str, str],
        progress: Mapping[str, tuple[bool, int | None]],
        observed: float,
        expected_revision: tuple[int, int, int],
        *,
        _connection: sqlite3.Connection | None = None,
    ) -> None:
        integer(appid, 2**32 - 1)
        moment(observed)
        if state not in (
            "supported",
            "none",
            "private",
            "denied",
            "unsupported",
            "invalid",
            "unavailable",
            "private_or_unavailable",
            "unsupported_or_unavailable",
        ):
            raise ValidationError("invalid achievement state")
        if len(definitions) > 5000 or len(progress) > 5000 or set(progress) - set(definitions):
            raise ValidationError("invalid achievement denominator")
        for name, title in definitions.items():
            text(name, 128)
            text(title, 256)
        for unlocked, stamp in progress.values():
            if type(unlocked) is not bool or (
                stamp is not None and (type(stamp) is not int or stamp < 0 or not unlocked)
            ):
                raise ValidationError("invalid achievement progress")
        with (
            nullcontext(_connection)
            if _connection is not None
            else self.store.database.transaction(write=True)
        ) as c:
            self.store._authorize(c, actor, pid)
            if (
                authorization_stamp(c, actor.user_id, pid, "steam.achievements")
                != expected_revision
            ):
                from steamcompass.repository import AccessDenied

                raise AccessDenied()
            consent = c.execute(
                "SELECT 1 FROM profile_consent WHERE profile_id=? AND "
                "scope='steam.achievements' AND status='granted'",
                (pid,),
            ).fetchone()
            if (
                not consent
                or not c.execute(
                    "SELECT 1 FROM library WHERE profile_id=? AND appid=?", (pid, appid)
                ).fetchone()
            ):
                from steamcompass.repository import AccessDenied

                raise AccessDenied()
            old = c.execute(
                "SELECT observed FROM achievement_status WHERE profile_id=? AND appid=?",
                (pid, appid),
            ).fetchone()
            if old and old[0] >= observed:
                return
            c.execute(
                "INSERT INTO achievement_attempts VALUES(?,?,?,?) "
                "ON CONFLICT(profile_id,appid) DO UPDATE SET state=excluded.state,"
                "observed=excluded.observed "
                "WHERE excluded.observed>achievement_attempts.observed",
                (pid, appid, state, observed),
            )
            if state not in ("supported", "none"):
                # Failure state cannot erase or freshen last-known-good personal progress.
                return
            if (state == "none" and (definitions or progress)) or (
                state == "supported" and (not definitions or set(progress) != set(definitions))
            ):
                raise ValidationError("incomplete achievement observation")
            c.execute(
                "DELETE FROM achievement_progress WHERE profile_id=? AND appid=?", (pid, appid)
            )
            for name, title in definitions.items():
                c.execute(
                    "INSERT INTO achievement_definitions VALUES(?,?,?,?) ON CONFLICT(appid,name) "
                    "DO UPDATE SET title=excluded.title,observed=excluded.observed "
                    "WHERE excluded.observed>achievement_definitions.observed",
                    (appid, name, title, observed),
                )
                unlocked, stamp = progress[name]
                c.execute(
                    "INSERT INTO achievement_progress VALUES(?,?,?,?,?,?,?) "
                    "ON CONFLICT(profile_id,appid,name) DO UPDATE SET unlocked=excluded.unlocked,"
                    "unlocked_at=excluded.unlocked_at,observed=excluded.observed,scope=excluded"
                    ".scope",
                    (pid, appid, name, int(unlocked), stamp, observed, "steam.achievements"),
                )
            c.execute(
                "INSERT INTO achievement_status VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(profile_id,appid) DO UPDATE SET state=excluded.state,"
                "observed=excluded.observed,total=excluded.total,unlocked=excluded.unlocked",
                (
                    pid,
                    appid,
                    state,
                    observed,
                    len(definitions),
                    sum(v[0] for v in progress.values()),
                ),
            )


def authorization_stamp(
    c: sqlite3.Connection, user_id: int, pid: int, scope: str
) -> tuple[int, int, int]:
    """Persisted exact-scope fence, including withdraw/regrant and disable/re-enable."""
    values = []
    for kind, principal, profile, key in (
        ("identity", user_id, 0, ""),
        ("assignment", user_id, pid, ""),
        ("consent", 0, pid, scope),
    ):
        row = c.execute(
            "SELECT revision FROM authorization_revisions WHERE kind=? AND "
            "principal=? AND profile_id=? AND scope=?",
            (kind, principal, profile, key),
        ).fetchone()
        values.append(int(row[0]) if row else 0)
    return values[0], values[1], values[2]
