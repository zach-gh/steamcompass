"""Bounded, redacted normalized library contracts shared by providers and local imports."""

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from steamcompass.records import Game, LibraryObservation, ValidationError, integer

MAX_BODY = 16 * 1024 * 1024
MAX_ROWS = 20_000
METRICS = tuple(LibraryObservation.__dataclass_fields__)[4:]
STEAM_FIELDS = dict(
    zip(
        METRICS,
        (
            "playtime_forever",
            "playtime_2weeks",
            "playtime_windows_forever",
            "playtime_linux_forever",
            "playtime_mac_forever",
            "playtime_deck_forever",
            "playtime_disconnected",
            "rtime_last_played",
        ),
        strict=True,
    )
)


class Outcome(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    EMPTY = "valid_empty"
    AMBIGUOUS = "ambiguous_empty"
    UNAVAILABLE = "private_or_unavailable"
    UNSUPPORTED = "unsupported"
    DENIED = "auth_or_permission_denied"
    RATE_LIMITED = "rate_limited"
    TRANSIENT = "transient_failure"
    TIMEOUT = "timeout"
    INVALID = "invalid_response"
    DISABLED = "disabled"
    UNCONFIGURED = "not_configured"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"
    UNKNOWN = "unknown_failure"


SUCCESS = (Outcome.COMPLETE, Outcome.EMPTY, Outcome.PARTIAL)


@dataclass(frozen=True)
class Scope:
    kind: str = "owned"
    include_free: bool = False
    recent_count: int = 100

    def __post_init__(self) -> None:
        if self.kind not in ("owned", "recent", "manual") or type(self.include_free) is not bool:
            raise ValidationError("invalid request scope")
        integer(self.recent_count, 100)

    @property
    def key(self) -> str:
        if self.kind == "owned":
            return f"owned:free={int(self.include_free)}:appinfo=1"
        return f"recent:count={self.recent_count}" if self.kind == "recent" else "manual:v1"

    @property
    def consent(self) -> str:
        return "steam." + self.key


@dataclass(frozen=True, repr=False)
class Entry:
    game: Game
    library: LibraryObservation

    def __repr__(self) -> str:
        return "<normalized library entry>"


@dataclass(frozen=True)
class Result:
    outcome: Outcome
    scope: Scope
    observed: float
    entries: tuple[Entry, ...] = field(default=(), repr=False)
    retry_after: float | None = None
    source: str = "steam"

    def __post_init__(self) -> None:
        if type(self.observed) not in (int, float) or not math.isfinite(self.observed):
            raise ValidationError("invalid observation time")
        if not 0 <= self.observed <= 253402300799:
            raise ValidationError("invalid observation time")
        if self.source not in ("steam", "manual") or len(self.entries) > MAX_ROWS:
            raise ValidationError("invalid normalized result")
        if self.outcome in SUCCESS and (self.scope.kind == "manual") != (self.source == "manual"):
            raise ValidationError("invalid observation source")
        if self.retry_after is not None and (
            not math.isfinite(self.retry_after) or self.retry_after < 0
        ):
            raise ValidationError("invalid retry delay")
        if not isinstance(self.scope, Scope) or not isinstance(self.outcome, Outcome):
            raise ValidationError("invalid normalized contract")
        seen = set()
        for entry in self.entries:
            if entry.game.source != self.source or entry.library.source != self.source:
                raise ValidationError("inconsistent source")
            if entry.game.observed_at != iso(self.observed) or entry.library.observed_at != iso(
                self.observed
            ):
                raise ValidationError("inconsistent observation time")
            Game(**asdict(entry.game))
            LibraryObservation(**asdict(entry.library))
            if entry.game.appid != entry.library.appid or entry.game.appid in seen:
                raise ValidationError("duplicate or conflicting identity")
            seen.add(entry.game.appid)
        if self.outcome not in SUCCESS and self.entries:
            raise ValidationError("unsuccessful result cannot carry records")

    @property
    def digest(self) -> str:
        payload = [
            self.source,
            self.scope.key,
            self.observed,
            self.outcome.value,
            [asdict(entry) for entry in sorted(self.entries, key=lambda e: e.game.appid)],
        ]
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def iso(observed: float) -> str:
    return datetime.fromtimestamp(observed, UTC).isoformat()


def bounded_json(body: bytes) -> Any:
    if len(body) > MAX_BODY:
        raise ValidationError("input exceeds size limit")
    depth = 0
    nodes = 0
    quoted = escaped = False
    for char in body:
        if quoted:
            if escaped:
                escaped = False
            elif char == 92:
                escaped = True
            elif char == 34:
                quoted = False
        elif char == 34:
            quoted = True
        elif char in (91, 123):
            nodes += 1
            depth += 1
            if depth > 8:
                raise ValidationError("input exceeds nesting limit")
        elif char in (93, 125):
            depth -= 1
        elif char == 44:
            nodes += 1
        if nodes > 500_000:
            raise ValidationError("input exceeds complexity limit")

    def pairs(values: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in values:
            if key in result:
                raise ValidationError("duplicate JSON field")
            result[key] = value
        return result

    def invalid_constant(value: str) -> None:
        raise ValidationError("nonfinite JSON value")

    try:
        return json.loads(body, object_pairs_hook=pairs, parse_constant=invalid_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise ValidationError("invalid JSON input") from None
