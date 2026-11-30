"""Independent synthetic contracts; no real provider records or account IDs."""

import json

import httpx2 as httpx

from steamcompass.database import Database
from steamcompass.engine_models import Scope, iso
from steamcompass.jobs import Gate, Jobs
from steamcompass.records import Consent
from steamcompass.repository import Store
from steamcompass.steam import SteamAdapter


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class Credentials:
    def key(self):
        return "synthetic-only"  # pragma: allowlist secret - fake transport only

    def __repr__(self):
        return "<fake credential source>"


def body(rows=None, count=None, kind="owned"):
    if rows is None:
        rows = [
            {
                "appid": 1,
                "name": "Synthetic one",
                "playtime_forever": 10,
                "playtime_linux_forever": 8,
            }
        ]
    return json.dumps(
        {
            "response": {
                "game_count" if kind == "owned" else "total_count": len(rows)
                if count is None
                else count,
                "games": rows,
            }
        }
    ).encode()


def build(tmp_path, handler=None):
    clock = Clock()
    database = Database(tmp_path / "engine.sqlite3")
    database.initialize()
    store = Store(database)
    host = store.host_operator()
    user = host.create_user("synthetic-worker")
    scope = Scope()
    profile = host.create_profile(
        "10001",
        Consent(
            scope.consent, "granted", iso(clock()), "synthetic-v1", "synthetic owner confirmation"
        ),
    )
    host.assign(user.id, profile.id)
    actor = store.trusted_actor(user.id)
    transport = httpx.MockTransport(
        handler
        or (
            lambda request: httpx.Response(
                200, content=body(), headers={"content-type": "application/json"}
            )
        )
    )
    jobs = Jobs(
        store, SteamAdapter(transport, clock=clock), Gate(True, True, Credentials()), clock=clock
    )
    return database, store, host, user, profile, actor, clock, jobs
