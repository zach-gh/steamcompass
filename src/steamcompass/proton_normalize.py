"""Pinned questionnaire field contracts; no inference of tiers or flawless outcomes."""

import re
from dataclasses import asdict, dataclass
from typing import Any

VARIANTS = frozenset(("experimental", "ge", "native", "notListed", "official", "older"))
VERSION = re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,2}){1,2}(?:-[0-9]{1,3})?\Z")
TRANSFORM = "sc-proton-fields-v1"


@dataclass(frozen=True)
class Observation:
    appid: int
    stamp: int
    generation: str
    execution: str
    variant: str
    setup: str
    outcome: str
    version: str
    os: str
    cpu: str
    gpu: str
    driver: str
    verdict: str
    installs: str
    opens: str
    starts: str
    oob: str
    conflict: bool

    def values(self) -> tuple[Any, ...]:
        return tuple(asdict(self).values())


def binary(value: Any) -> str:
    # Preserve only literal documented response categories, not bool/int coercions.
    return value if type(value) is str and value in ("yes", "no") else "unknown"


def vendor(value: Any, *, driver: bool = False) -> str:
    if not isinstance(value, str) or not value:
        return "unknown"
    names = (
        ("nvidia", "amd", "intel", "apple", "mesa")
        if driver
        else ("nvidia", "amd", "intel", "apple")
    )
    found = {name for name in names if re.search(r"\b" + name + r"\b", value.lower())}
    # Multiple vendors are ambiguous; don't privilege first substring.
    return next(iter(found)) if len(found) == 1 else "unknown"


def os_family(value: Any) -> str:
    if not isinstance(value, str):
        return "unknown"
    value = value.lower()
    families = {
        "linux": (
            "linux",
            "ubuntu",
            "arch",
            "steamos",
            "fedora",
            "debian",
            "manjaro",
            "nixos",
            "gentoo",
            "suse",
        ),
        "windows": ("windows",),
        "macos": ("macos", "mac os", "darwin"),
    }
    found = {
        family
        for family, names in families.items()
        if any(re.search(r"\b" + re.escape(n) + r"\b", value) for n in names)
    }
    return next(iter(found)) if len(found) == 1 else "unknown"


def normalize(record: dict[str, Any], now: float) -> tuple[Observation | None, str]:
    app, response, system = (record.get(k) for k in ("app", "responses", "systemInfo"))
    if not all(isinstance(v, dict) for v in (app, response, system)):
        return None, "structural_rejection"
    assert isinstance(app, dict) and isinstance(response, dict) and isinstance(system, dict)
    steam = app.get("steam")
    # This is the established nested AppID field, not an arbitrary title/id match.
    ids: set[int] = set()
    if isinstance(steam, dict):
        for k in ("appId", "appid", "id"):
            value = steam.get(k)
            if (
                isinstance(value, str)
                and value.isascii()
                and value.isdecimal()
                and len(value) <= 10
            ):
                value = int(value)
            if type(value) is int and 1 <= value <= 2**32 - 1:
                ids.add(value)
    appid = next(iter(ids)) if len(ids) == 1 else None
    if isinstance(appid, str) and appid.isascii() and appid.isdecimal() and len(appid) <= 10:
        appid = int(appid)
    stamp = record.get("timestamp")
    if type(appid) is not int or not 1 <= appid <= 2**32 - 1 or type(stamp) is not int:
        return None, "structural_rejection"
    if stamp >= 1262304000000:
        if stamp % 1000:
            return None, "timestamp_unqualified"
        stamp //= 1000
    if not 1262304000 <= stamp <= now + 86400:
        return None, "timestamp_unqualified"
    variant = response.get("variant")
    legacy = response.get("type")
    if variant in VARIANTS if isinstance(variant, str) else False:
        generation = "questionnaire_2022"
        conflict = legacy is not None or ("flow" in response)
        execution = "native" if variant == "native" else "proton"
    elif variant is None and legacy in ("steamPlay", "tinker"):
        generation, variant, execution = "questionnaire_2019", "unknown", "proton"
        conflict = response.get("flow") not in (None, "proton")
    else:
        return None, "generation_unqualified"
    version_value = response.get("protonVersion")
    permitted = generation == "questionnaire_2019" or variant == "older"
    version = (
        version_value
        if permitted and isinstance(version_value, str) and VERSION.fullmatch(version_value)
        else "unknown"
    )
    if not permitted and version_value is not None:
        conflict = True
    verdict, installs, opens, starts = (
        binary(response.get(k)) for k in ("verdict", "installs", "opens", "startsPlay")
    )
    # Preserve literal answers. No recommendation, severity or gameplay-quality inference.
    if (installs == "no" and (opens == "yes" or starts == "yes")) or (
        opens == "no" and starts == "yes"
    ):
        conflict = True
    oob = (
        binary(response.get("verdictOob"))
        if binary(response.get("triedOob")) == "yes"
        else "unknown"
    )
    return Observation(
        appid,
        stamp,
        generation,
        execution,
        str(variant),
        "out_of_box" if legacy == "steamPlay" else "tinker" if legacy == "tinker" else "unknown",
        "unknown",
        str(version),
        os_family(system.get("os")),
        vendor(system.get("cpu")),
        vendor(system.get("gpu")),
        vendor(system.get("gpuDriver"), driver=True),
        verdict,
        installs,
        opens,
        starts,
        oob,
        conflict,
    ), "partial_fields"
