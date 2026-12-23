"""Version 1 local CSV/JSON import, bounded preview then explicit scoped commit."""

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from steamcompass.engine_models import (
    MAX_BODY,
    MAX_ROWS,
    METRICS,
    Entry,
    Outcome,
    Result,
    Scope,
    bounded_json,
    iso,
)
from steamcompass.records import Game, LibraryObservation, ValidationError, integer
from steamcompass.repository import Actor, Store
from steamcompass.snapshots import Snapshots

COLUMNS = ("schema_version", "appid", "name", "icon_reference", *METRICS)


@dataclass
class Inspection:
    entries: list[Entry] = field(default_factory=list, repr=False)
    issues: list[tuple[int, str]] = field(default_factory=list)
    duplicates: int = 0

    @property
    def rejected(self) -> int:
        return len(self.issues) - self.duplicates


def _rows(body: bytes, format: str) -> Iterator[Any]:
    if len(body) > MAX_BODY:
        raise ValidationError("import exceeds size limit")
    if format == "json":
        data = bounded_json(body)
        if (
            not isinstance(data, dict)
            or set(data) != {"schema_version", "games"}
            or type(data["schema_version"]) is not int
            or data["schema_version"] != 1
            or not isinstance(data["games"], list)
        ):
            raise ValidationError("unsupported import schema")
        yield from data["games"]
    elif format == "csv":
        reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
        if (
            reader.fieldnames is None
            or len(reader.fieldnames) != len(set(reader.fieldnames))
            or not {"schema_version", "appid"} <= set(reader.fieldnames)
            or set(reader.fieldnames) - set(COLUMNS)
        ):
            raise ValidationError("invalid CSV columns")
        yield from reader
    else:
        raise ValidationError("unsupported import format")


def _csv_record(row: dict[str, str]) -> dict[str, Any]:
    if None in row or any(value is None for value in row.values()):
        raise ValidationError("Check column count")
    if row.pop("schema_version") != "1":
        raise ValidationError("Use schema version 1")
    converted: dict[str, Any] = {}
    for key, value in row.items():
        if value == "":
            continue
        if key in ("appid", *METRICS):
            if not value.isascii() or not value.isdigit() or len(value) > 20:
                raise ValidationError("Use whole nonnegative numbers")
            converted[key] = int(value)
        else:
            converted[key] = value
    return converted


def inspect_import(body: bytes, format: str, observed: float) -> Inspection:
    """Report record positions without echoing invalid input. Structural errors abort."""
    report = Inspection()
    seen: dict[int, int] = {}
    stamp = iso(observed)
    try:
        for number, raw in enumerate(_rows(body, format), 1):
            if number > MAX_ROWS:
                raise ValidationError("import exceeds row limit")
            try:
                row = _csv_record(raw) if format == "csv" else raw
                if not isinstance(row, dict) or set(row) - set(COLUMNS[1:]):
                    raise ValidationError("Check record fields")
                appid = integer(row.get("appid", 0), 2**32 - 1)
                game = Game(appid, "manual", stamp, row.get("name"), row.get("icon_reference"))
                (game.name or "").encode()
                (game.icon_reference or "").encode()
                item = LibraryObservation(
                    appid,
                    "manual",
                    stamp,
                    "manual-v1",
                    **{name: row.get(name) for name in METRICS},
                )
            except UnicodeError:
                report.issues.append((number, "Use valid Unicode text"))
                continue
            except ValidationError as exc:
                report.issues.append((number, str(exc)))
                continue
            if appid in seen:
                report.duplicates += 1
                report.issues.append((number, f"Duplicate AppID {appid} from record {seen[appid]}"))
                continue
            seen[appid] = number
            report.entries.append(Entry(game, item))
        return report
    except (ValueError, TypeError, OverflowError, csv.Error, UnicodeError):
        raise ValidationError(
            "manual import rejected; check format, schema and field limits"
        ) from None


def parse_import(body: bytes, format: str, observed: float) -> Result:
    report = inspect_import(body, format, observed)
    if report.issues:
        raise ValidationError("manual import rejected; check format, schema and field limits")
    return Result(
        Outcome.COMPLETE if report.entries else Outcome.EMPTY,
        Scope("manual"),
        observed,
        tuple(report.entries),
        source="manual",
    )


def read_import(path: Path, observed: float) -> Result:
    try:
        if path.suffix.lower() not in (".json", ".csv") or not path.is_file():
            raise ValidationError("select a local CSV or JSON file")
        with path.open("rb") as stream:
            body = stream.read(MAX_BODY + 1)
        return parse_import(body, path.suffix.lower()[1:], observed)
    except (OSError, ValueError):
        raise ValidationError("manual import file unavailable") from None


def preview(store: Store, actor: Actor, profile: int, result: Result) -> dict[str, int]:
    # No DB writes. The target is always supplied by trusted context, never file identity.
    store.personal(actor).profile(profile)
    return {"valid_records": len(result.entries)}


def commit(store: Store, actor: Actor, profile: int, result: Result) -> Outcome:
    if result.source != "manual" or result.scope.kind != "manual":
        raise ValidationError("manual import source required")
    return Snapshots(store).apply(actor, profile, result)
