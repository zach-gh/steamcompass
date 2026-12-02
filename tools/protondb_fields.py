"""Bounded public structural vocabulary; provider-controlled unknown names never escape."""

from collections import Counter

SAFE_FIELDS = {
    "root": frozenset(("app", "timestamp", "responses", "systemInfo")),
    "app": frozenset(("steam", "appid", "appId", "steamAppId", "steamAppID", "id", "name")),
    "responses": frozenset(
        (
            "variant",
            "verdict",
            "protonVersion",
            "type",
            "flow",
            "installs",
            "opens",
            "startsPlay",
            "customizationsUsed",
            "followUp",
            "launchFlagsUsed",
            "notes",
            "customProtonVersion",
            "launchOptions",
            "triedOob",
            "tinkerOverride",
            "verdictOob",
            "concludingNotes",
        )
    ),
    "systemInfo": frozenset(("cpu", "gpu", "gpuDriver", "kernel", "os", "ram")),
}


def typename(value):
    return (
        "null"
        if value is None
        else "boolean"
        if type(value) is bool
        else "integer"
        if type(value) is int
        else "number"
        if isinstance(value, float)
        else "string"
        if isinstance(value, str)
        else "object"
        if isinstance(value, dict)
        else "array"
        if isinstance(value, list)
        else "other"
    )


def field_types(record):
    result = Counter()
    for group, allowed in SAFE_FIELDS.items():
        values = record if group == "root" else record.get(group)
        if not isinstance(values, dict):
            continue
        for key, value in values.items():
            name = key if isinstance(key, str) and key in allowed else "other_field"
            result[(group + "." + name, typename(value))] += 1
    return result
