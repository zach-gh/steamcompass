"""Explicit, disposable local exercise. Never reads a real account or credential."""

import tempfile
from pathlib import Path

import httpx2 as httpx

from steamcompass.database import Database
from steamcompass.engine_models import Scope, iso
from steamcompass.jobs import Gate, Jobs
from steamcompass.records import Consent
from steamcompass.repository import Store
from steamcompass.steam import SteamAdapter


class _FakeCredentials:
    def key(self) -> str:
        return "synthetic-only"  # pragma: allowlist secret - isolated fake, never dispatched live

    def __repr__(self) -> str:
        return "<synthetic credential source>"


def exercise() -> str:
    with tempfile.TemporaryDirectory() as directory:
        database = Database(Path(directory) / "synthetic.sqlite3")
        database.initialize()
        store = Store(database)
        host = store.host_operator()
        user = host.create_user("synthetic-operator")
        scope = Scope()
        profile = host.create_profile(
            "10001",
            Consent(
                scope.consent, "granted", iso(1_800_000_000), "synthetic-v1", "synthetic owner"
            ),
        )
        host.assign(user.id, profile.id)
        actor = store.trusted_actor(user.id)
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "response": {
                        "game_count": 1,
                        "games": [{"appid": 1, "name": "Synthetic game", "playtime_forever": 0}],
                    }
                },
            )
        )
        jobs = Jobs(store, SteamAdapter(transport), Gate(True, True, _FakeCredentials()))
        job = jobs.submit(actor, profile.id, scope)
        jobs.run(job)
        state = jobs.inspect(actor, profile.id)[0]["state"]
        return (
            f"Synthetic exercise: {state}; records: "
            f"{store.personal(actor).count(profile.id)}; live dispatch disabled"
        )
