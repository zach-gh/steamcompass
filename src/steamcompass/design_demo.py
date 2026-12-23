"Explicit foreground-only synthetic visual sample. Never selects the normal database."

import socket
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from steamcompass.auth import Auth
from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.demo_facts import seed_facts
from steamcompass.records import Consent, Game, LibraryObservation
from steamcompass.repository import Store
from steamcompass.web import create_app

STAMP = "2026-11-30T12:00:00+00:00"


def seed(database: Database, secret: str) -> None:
    database.initialize()
    auth = Auth(database)
    auth.bootstrap(auth.issue_bootstrap(), "explorer", secret, "synthetic-host")
    store = Store(database)
    host = store.host_operator()
    names = ["Signal Frontier", "Moss & Meridian", "Lunar Echoes", "The Last Outpost"]
    for index in range(2):
        profile = host.create_profile(
            str(90000000000000001 + index),
            Consent(
                "local.profile", "granted", STAMP, "privacy-v1", "synthetic-owner-confirmation"
            ),
        )
        # Administrator already has authority; no implicit assignment.
        for offset in range(12 if index == 0 else 0):
            appid = 3000000 + offset
            host.put_games(
                [
                    Game(
                        appid=appid,
                        source="synthetic",
                        observed_at=STAMP,
                        name=names[offset] if offset < 4 else f"Synthetic game {offset + 1}",
                    )
                ]
            )
            store.personal(store.trusted_actor(1)).put_library(
                profile.id,
                [
                    LibraryObservation(
                        appid=appid,
                        total_minutes=(840 - offset * 37) if offset < 10 else None,
                        recent_minutes=120 - offset * 20 if offset < 4 else None,
                        source="synthetic",
                        observed_at=STAMP,
                        snapshot_reference="synthetic-design-sample",
                    )
                ],
            )
    with database.transaction(write=True) as c:
        c.execute("UPDATE auth_state SET onboarding=1")


class DemoStartupError(Exception):
    def __init__(self, port: int) -> None:
        super().__init__(
            f"Demo port {port} unavailable on 127.0.0.1; choose another --port. "
            "Existing listeners were left unchanged."
        )


@contextmanager
def demo_listener(port: int) -> Iterator[socket.socket]:
    """Check and reserve one explicit IPv4 loopback port, without a bind race."""
    Settings(port=port)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        try:
            # Permit immediate restart after normal HTTP connection TIME_WAIT;
            # never enable SO_REUSEPORT or share an active listener.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", port))
            listener.listen(128)
        except OSError:
            raise DemoStartupError(port) from None
        yield listener


def serve_demo(secret: str, listener: socket.socket) -> None:
    port = int(listener.getsockname()[1])
    with TemporaryDirectory(prefix="steamcompass-design-") as directory:
        database = Database(Path(directory) / "concept.sqlite3")
        seed(database, secret)
        seed_facts(database)
        from steamcompass.demo_prices import seed_prices

        seed_prices(database)
        from steamcompass.demo_personal import seed_personal

        seed_personal(database, secret)
        key_directory = Path(directory) / "synthetic-keys"
        key_directory.mkdir(mode=0o700)
        print(f"Login URL: http://127.0.0.1:{port}/login", flush=True)
        print("Username: explorer; use the synthetic password you just chose.", flush=True)
        print(
            "Keep this terminal open. Ctrl-C stops the demo and removes its temporary data.",
            flush=True,
        )
        configuration = uvicorn.Config(
            create_app(
                Settings(
                    port=port, database_path=database.path, credential_directory=key_directory
                ),
                _concept=True,
            ),
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            server_header=False,
            access_log=False,
        )
        from steamcompass.demo_steam import demo_worker

        with demo_worker(database, key_directory):
            uvicorn.Server(configuration).run(sockets=[listener])
