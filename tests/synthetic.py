"""Deterministic independent records. Tiny decimal IDs are synthetic, never live accounts."""

from steamcompass.records import Consent, Game, LibraryObservation, Role
from steamcompass.repository import Store

OBSERVED = "2026-01-01T00:00:00+00:00"


def consent(status="granted", scope="steam.library"):
    return Consent(scope, status, OBSERVED, "synthetic-v1", "synthetic owner confirmation")


def games(size):
    for appid in range(1, size + 1):
        yield Game(appid, "synthetic", OBSERVED, f"Synthetic game {appid}", "synthetic-icon")


def library(size, profile_number=1):
    for appid in range(1, size + 1):
        yield LibraryObservation(
            appid,
            "synthetic",
            OBSERVED,
            "synthetic-snapshot",
            total_minutes=appid * profile_number,
            recent_minutes=None if appid % 2 else 0,
            windows_minutes=0,
            linux_minutes=appid * profile_number,
            macos_minutes=None,
            deck_minutes=appid % 7,
            disconnected_minutes=None if appid % 3 else 0,
            last_played_raw=None,
        )


def provision(database):
    store = Store(database)
    host = store.host_operator()
    admin = host.create_user("synthetic-admin", Role.ADMIN)
    first = host.create_user("synthetic-one")
    second = host.create_user("synthetic-two")
    profiles = [host.create_profile(str(number), consent()) for number in (10001, 10002, 10003)]
    host.assign(first.id, profiles[0].id)
    host.assign(second.id, profiles[1].id)
    host.assign(first.id, profiles[2].id)
    host.assign(second.id, profiles[2].id)
    host.set_consent(profiles[2].id, consent("revoked"))
    actors = [store.trusted_actor(user.id) for user in (admin, first, second)]
    return store, host, (admin, first, second), profiles, actors
