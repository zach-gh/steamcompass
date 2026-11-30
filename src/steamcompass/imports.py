"""Version 1 local CSV/JSON import, bounded preview then explicit scoped commit."""

import csv
import io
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


def parse_import(body: bytes, format: str, observed: float) -> Result:
    try:
        if len(body) > MAX_BODY:
            raise ValidationError("import exceeds size limit")
        if format == "json":
            data = bounded_json(body)
            if (
                not isinstance(data, dict)
                or set(data) != {"schema_version", "games"}
                or type(data["schema_version"]) is not int
                or data["schema_version"] != 1
            ):
                raise ValidationError("unsupported import schema")
            rows = data["games"]
        elif format == "csv":
            reader = csv.DictReader(io.StringIO(body.decode("utf-8")), strict=True)
            if (
                reader.fieldnames is None
                or len(reader.fieldnames) != len(set(reader.fieldnames))
                or not {"schema_version", "appid"} <= set(reader.fieldnames)
                or set(reader.fieldnames) - set(COLUMNS)
            ):
                raise ValidationError("invalid CSV columns")
            rows = []
            for row in reader:
                if (
                    len(rows) >= MAX_ROWS
                    or None in row
                    or any(value is None for value in row.values())
                ):
                    raise ValidationError("invalid CSV row")
                if row.pop("schema_version") != "1":
                    raise ValidationError("unsupported import schema")
                converted: dict[str, Any] = {}
                for key, value in row.items():
                    if value == "":
                        continue
                    if key in ("appid", *METRICS):
                        if not value.isascii() or not value.isdigit() or len(value) > 20:
                            raise ValidationError("invalid CSV numeric field")
                        converted[key] = int(value)
                    else:
                        converted[key] = value
                rows.append(converted)
        else:
            raise ValidationError("unsupported import format")
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            raise ValidationError("invalid import rows")
        entries = []
        for row in rows:
            if not isinstance(row, dict) or set(row) - set(COLUMNS[1:]):
                raise ValidationError("invalid import record")
            appid = integer(row.get("appid", 0), 2**32 - 1)
            entries.append(
                Entry(
                    Game(
                        appid, "manual", iso(observed), row.get("name"), row.get("icon_reference")
                    ),
                    LibraryObservation(
                        appid,
                        "manual",
                        iso(observed),
                        "manual-v1",
                        **{name: row.get(name) for name in METRICS},
                    ),
                )
            )
        return Result(
            Outcome.COMPLETE if entries else Outcome.EMPTY,
            Scope("manual"),
            observed,
            tuple(entries),
            source="manual",
        )
    except (ValueError, TypeError, OverflowError, csv.Error, UnicodeError):
        raise ValidationError(
            "manual import rejected; check format, schema and field limits"
        ) from None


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
