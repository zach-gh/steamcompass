"""Invented Steam responses and one supervised worker for the disposable demo only."""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx2 as httpx

from steamcompass.auth import Auth
from steamcompass.credentials import Vault
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.operations import worker_lock
from steamcompass.repository import Store
from steamcompass.steam_workflow import OPERATIONS, SteamWorkflow


def respond(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/GetAppReviews/v1/"):
        return httpx.Response(
            200,
            json={
                "response": {
                    "query_summary": {
                        "total_positive": 70,
                        "total_negative": 10,
                        "total_reviews": 80,
                    }
                }
            },
        )
    if path.endswith("/GetSchemaForGame/v2/"):
        return httpx.Response(
            200,
            json={
                "game": {
                    "availableGameStats": {
                        "achievements": [
                            {"name": "first", "displayName": "First light"},
                            {"name": "finish", "displayName": "Safe harbor"},
                        ]
                    }
                }
            },
        )
    if path.endswith("/GetPlayerAchievements/v1/"):
        return httpx.Response(
            200,
            json={
                "playerstats": {
                    "success": True,
                    "achievements": [
                        {"apiname": "first", "achieved": 1},
                        {"apiname": "finish", "achieved": 0},
                    ],
                }
            },
        )
    if path.endswith("/GetOwnedGames/v1/"):
        return httpx.Response(
            200,
            json={
                "response": {
                    "game_count": 2,
                    "games": [
                        {"appid": 4200001, "name": "Glass Harbor", "playtime_forever": 87},
                        {"appid": 4200002, "name": "The Hollow Observatory", "playtime_forever": 0},
                    ],
                }
            },
        )
    if path.endswith("/GetRecentlyPlayedGames/v1/"):
        return httpx.Response(
            200,
            json={
                "response": {
                    "total_count": 1,
                    "games": [{"appid": 4200001, "name": "Glass Harbor", "playtime_2weeks": 35}],
                }
            },
        )
    raise ValueError("unrecognized fixture")


def prepare(db: Database, now: float) -> None:
    with db.transaction(write=True) as c:
        c.executemany(
            "INSERT INTO provider_contracts VALUES"
            "('steam',?,1,'authored:disposable-demo',?,1,1,1,30,3600) "
            "ON CONFLICT(provider,operation) DO NOTHING",
            [(op, now + 86400) for op in OPERATIONS.values()],
        )


@contextmanager
def demo_worker(db: Database, keys: Path) -> Iterator[None]:
    """No discovery from config, no background work on normal web startup."""
    prepare(db, time.time())
    auth = Auth(db)
    flow = SteamWorkflow(Store(db), auth, Vault(db, auth, keys), respond)
    stop = threading.Event()

    def run() -> None:
        while not stop.wait(1):
            try:
                flow.tick()
            except DatabaseError as exc:
                if exc.state != DatabaseState.BUSY:
                    break

    with worker_lock(db.path):
        thread = threading.Thread(target=run, name="synthetic-steam")
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()
