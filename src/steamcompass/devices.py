"""Explicit private devices; streaming hosts and stale personal experience are distinct."""

import json
import sqlite3
from datetime import date
from typing import Any

from steamcompass.auth import Auth
from steamcompass.backlog import Backlog, label, personal
from steamcompass.library import GameMissing, context
from steamcompass.records import ValidationError, integer, text
from steamcompass.repository import Store

KINDS = ("linux-desktop", "handheld", "streaming", "desktop")
ASSESSMENTS = ("unknown", "works", "issues", "fails", "avoid")
ENUMS = {
    "os": ("unknown", "linux", "windows", "macos", "other"),
    "cpu": ("unknown", "amd", "intel", "arm", "other"),
    "gpu": ("unknown", "amd", "intel", "nvidia", "other"),
    "input": ("unknown", "controller", "keyboard-mouse", "touch", "mixed"),
    "execution": ("unknown", "native", "proton"),
    "variant": ("unknown", "official", "experimental", "ge", "older", "other"),
}
STRINGS = ("os_version", "cpu_model", "gpu_model", "proton_version", "preferences")
NUMBERS = {"ram_gib": 4096, "vram_gib": 512, "width": 16384, "height": 16384}


def characteristics(values: dict[str, Any]) -> dict[str, Any]:
    if type(values) is not dict or set(values) - set(ENUMS) - set(STRINGS) - set(NUMBERS):
        raise ValidationError("invalid device characteristics")
    result: dict[str, Any] = {}
    for key, options in ENUMS.items():
        value = values.get(key, "unknown")
        if type(value) is not str or value not in options:
            raise ValidationError("invalid device category")
        result[key] = value
    for key in STRINGS:
        value = values.get(key, "")
        text(value, 512 if key == "preferences" else 128, allow_empty=True)
        result[key] = value
    for key, maximum in NUMBERS.items():
        value = values.get(key)
        if value is not None:
            integer(value, maximum)
        result[key] = value
    if result["os"] != "linux" and result["execution"] == "proton":
        raise ValidationError("Proton execution requires a Linux host")
    return result


def get_device(c: sqlite3.Connection, pid: int, did: int) -> dict[str, Any]:
    integer(did)
    row = c.execute("SELECT * FROM devices WHERE profile_id=? AND id=?", (pid, did)).fetchone()
    if row is None:
        raise GameMissing()
    return {**dict(row), "spec": json.loads(row["characteristics"])}


def execution(c: sqlite3.Connection, pid: int, device: dict[str, Any]) -> dict[str, Any] | None:
    if device["kind"] != "streaming":
        return device
    if device["host_id"] is None:
        return None
    return get_device(c, pid, device["host_id"])


def stamp(device: dict[str, Any], host: dict[str, Any] | None) -> str:
    return json.dumps(
        [
            device["id"],
            device["context_revision"],
            host["id"] if host else None,
            host["context_revision"] if host else None,
        ],
        separators=(",", ":"),
    )


def experience(c: sqlite3.Connection, pid: int, aid: int, device: dict[str, Any]) -> dict[str, Any]:
    host = execution(c, pid, device)
    row = c.execute(
        "SELECT * FROM device_experience WHERE profile_id=? AND appid=? AND device_id=?",
        (pid, aid, device["id"]),
    ).fetchone()
    data = (
        dict(row) if row else {"assessment": "unknown", "note": "", "observed": None, "revision": 0}
    )
    data["stale"] = bool(row and row["context_stamp"] != stamp(device, host))
    data["unresolved"] = host is None
    return data


class Devices(Backlog):
    def __init__(self, store: Store, auth: Auth) -> None:
        super().__init__(store, auth)

    def listing(self, token: str, selected: str | None) -> dict[str, Any]:
        with self.store.database.transaction() as c:
            data = context(c, self.store, self.auth, token, selected)
            data.update(devices=[], kinds=KINDS, enums=ENUMS, strings=STRINGS, numbers=NUMBERS)
            if data["pid"] is not None:
                data["devices"] = [
                    get_device(c, data["pid"], r[0])
                    for r in c.execute(
                        "SELECT id FROM devices WHERE profile_id=? ORDER BY id LIMIT 32",
                        (data["pid"],),
                    )
                ]
            return data

    def put(
        self,
        token: str,
        pid: int,
        name: str,
        kind: str,
        values: dict[str, Any],
        host_id: int | None = None,
        did: int | None = None,
        revision: int = 0,
        context_revision: int = 0,
    ) -> int:
        name = label(name, 64)
        if kind not in KINDS:
            raise ValidationError("invalid device class")
        spec = characteristics(values)
        encoded = json.dumps(spec, sort_keys=True)
        with self.store.database.transaction(write=True) as c:
            self.authorize(c, token, pid)
            if host_id is not None:
                host = get_device(c, pid, host_id)
                if kind != "streaming" or host["kind"] == "streaming" or did == host_id:
                    raise ValidationError("streaming requires a separate execution host")
            if kind != "streaming" and host_id is not None:
                raise ValidationError("only a streaming client has an execution host")
            if did is None:
                if (
                    c.execute("SELECT count(*) FROM devices WHERE profile_id=?", (pid,)).fetchone()[
                        0
                    ]
                    >= 32
                ):
                    raise ValidationError("device limit reached")
                r = c.execute(
                    "INSERT INTO devices(profile_id,name,kind,characteristics,h"
                    "ost_id,revision,context_revision) VALUES(?,?,?,?,?,1,1)",
                    (pid, name, kind, encoded, host_id),
                )
                assert r.lastrowid is not None
                return r.lastrowid
            old = get_device(c, pid, did)
            if old["revision"] != revision or old["context_revision"] != context_revision:
                raise ValidationError("device changed; reload")
            if (
                kind == "streaming"
                and c.execute("SELECT 1 FROM devices WHERE host_id=?", (did,)).fetchone()
            ):
                raise ValidationError("a referenced execution host cannot become a client")
            changed = (kind, encoded, host_id) != (
                old["kind"],
                old["characteristics"],
                old["host_id"],
            )
            c.execute(
                "UPDATE devices SET name=?,kind=?,characteristics=?,host_id=?,r"
                "evision=revision+1,context_revision=context_revision+? WHERE "
                "profile_id=? AND id=?",
                (name, kind, encoded, host_id, int(changed), pid, did),
            )
            return did

    def delete(self, token: str, pid: int, did: int, revision: int, context_revision: int) -> None:
        with self.store.database.transaction(write=True) as c:
            self.authorize(c, token, pid)
            old = get_device(c, pid, did)
            if old["revision"] != revision or old["context_revision"] != context_revision:
                raise ValidationError("device changed; reload")
            # SET NULL preserves an unresolved client; its old experiences cannot migrate.
            c.execute(
                "UPDATE devices SET "
                "revision=revision+1,context_revision=context_revision+1 WHERE "
                "profile_id=? AND host_id=?",
                (pid, did),
            )
            c.execute("DELETE FROM devices WHERE profile_id=? AND id=?", (pid, did))

    def observe(
        self,
        token: str,
        pid: int,
        aid: int,
        did: int,
        device_revision: int,
        context_revision: int,
        revision: int,
        assessment: str,
        note: str,
        observed: str | None,
        expected_stamp: str,
    ) -> None:
        if assessment not in ASSESSMENTS:
            raise ValidationError("invalid personal assessment")
        text(note, 2048, allow_empty=True)
        if observed is not None:
            try:
                if (
                    date.fromisoformat(observed).isoformat() != observed
                    or observed > date.fromtimestamp(self.auth.clock()).isoformat()
                ):
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValidationError("invalid observation date") from None
        with self.store.database.transaction(write=True) as c:
            self.authorize(c, token, pid)
            personal(c, pid, aid)
            device = get_device(c, pid, did)
            host = execution(c, pid, device)
            current = experience(c, pid, aid, device)
            if (
                device["revision"] != device_revision
                or device["context_revision"] != context_revision
                or current["revision"] != revision
                or expected_stamp != stamp(device, host)
            ):
                raise ValidationError("device or experience changed; reload")
            if host is None and assessment != "unknown":
                raise ValidationError("select an execution host before assessing this client")
            c.execute(
                "INSERT INTO device_experience VALUES(?,?,?,?,?,?,?,1) ON "
                "CONFLICT(profile_id,appid,device_id) DO UPDATE SET assessment="
                "excluded.assessment,note=excluded.note,observed=excluded.obser"
                "ved,context_stamp=excluded.context_stamp,revision=revision+1",
                (pid, aid, did, assessment, note, observed, stamp(device, host)),
            )
