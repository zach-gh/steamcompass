"""Validated persistence values. Provider timestamps retain unqualified raw evidence."""

import re
from dataclasses import dataclass, fields
from datetime import datetime, timedelta
from enum import StrEnum

MAX_INTEGER = 2**63 - 1


class ValidationError(ValueError):
    """Messages are fixed labels, never supplied data."""


def integer(value: int, maximum: int = MAX_INTEGER, *, minimum: int = 1) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValidationError("invalid integer value")
    return value


def text(value: str, maximum: int, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or not (0 if allow_empty else 1) <= len(value) <= maximum:
        raise ValidationError("invalid text value")
    if "\x00" in value:
        raise ValidationError("invalid text value")
    return value


def timestamp(value: str) -> str:
    text(value, 40)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValidationError("observation time must be UTC ISO 8601") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValidationError("observation time must be UTC ISO 8601")
    return value


def steamid(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", value):
        raise ValidationError("invalid SteamID64 decimal text")
    if int(value) > 2**64 - 1:
        raise ValidationError("invalid SteamID64 decimal text")
    return value


class Role(StrEnum):
    ADMIN = "admin"
    STANDARD = "standard"


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: Role
    enabled: bool


@dataclass(frozen=True)
class Profile:
    id: int
    steamid: str


@dataclass(frozen=True)
class Consent:
    scope: str
    status: str
    changed_at: str
    notice_version: str
    confirmation: str

    def __post_init__(self) -> None:
        text(self.scope, 64)
        if self.status not in ("granted", "revoked"):
            raise ValidationError("invalid consent status")
        timestamp(self.changed_at)
        text(self.notice_version, 64)
        text(self.confirmation, 256)


@dataclass(frozen=True)
class Game:
    appid: int
    source: str
    observed_at: str
    name: str | None = None
    icon_reference: str | None = None

    def __post_init__(self) -> None:
        integer(self.appid, 2**32 - 1)
        text(self.source, 64)
        timestamp(self.observed_at)
        if self.name is not None:
            text(self.name, 256)
        if self.icon_reference is not None:
            text(self.icon_reference, 512, allow_empty=True)


@dataclass(frozen=True)
class LibraryObservation:
    appid: int
    source: str
    observed_at: str
    snapshot_reference: str
    total_minutes: int | None = None
    recent_minutes: int | None = None
    windows_minutes: int | None = None
    linux_minutes: int | None = None
    macos_minutes: int | None = None
    deck_minutes: int | None = None
    disconnected_minutes: int | None = None
    last_played_raw: int | None = None

    def __post_init__(self) -> None:
        integer(self.appid, 2**32 - 1)
        text(self.source, 64)
        timestamp(self.observed_at)
        text(self.snapshot_reference, 128)
        for field in fields(self)[4:]:
            value = getattr(self, field.name)
            if value is not None:
                integer(value, minimum=0)


@dataclass(frozen=True)
class LibraryEntry:
    observation: LibraryObservation
    note: str | None
