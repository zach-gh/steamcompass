"""Explicitly authored preferences for the isolated demo; never normal startup."""

from steamcompass.auth import Auth
from steamcompass.backlog import Backlog, Query
from steamcompass.database import Database
from steamcompass.devices import Devices, execution, get_device, stamp
from steamcompass.estimates import Estimate, put_synthetic
from steamcompass.repository import Store


def seed_personal(database: Database, password: str) -> None:
    auth, store = Auth(database), Store(database)
    # Empty bootstrap fixtures have no personal example to enrich.
    if not auth.initialized():
        return
    token, _ = auth.login("explorer", password, "synthetic-personal-seed")
    backlog, devices = Backlog(store, auth), Devices(store, auth)
    host = devices.put(
        token,
        1,
        "Aurora · invented Linux desktop",
        "linux-desktop",
        {
            "os": "linux",
            "gpu": "amd",
            "execution": "proton",
            "variant": "official",
            "ram_gib": 16,
            "input": "keyboard-mouse",
        },
    )
    devices.put(
        token,
        1,
        "Pocket compass · invented handheld",
        "handheld",
        {"os": "linux", "gpu": "amd", "input": "controller", "width": 1280, "height": 800},
    )
    devices.put(
        token,
        1,
        "Sofa window · invented streaming client",
        "streaming",
        {"input": "controller", "width": 1920, "height": 1080},
        host,
    )
    for i in range(6):
        backlog.edit(
            token,
            1,
            3000000 + i,
            0,
            {
                "status": (
                    "in-progress",
                    "unstarted",
                    "completed",
                    "abandoned",
                    "unclassified",
                    "unstarted",
                )[i],
                "priority": 3 if i == 0 else 1,
                "excluded": i == 3,
                "tags": ["evening", "adventure"] if i % 2 == 0 else ["weekend"],
                "session_minutes": 25 if i % 2 == 0 else 60,
                "normal_minutes": 4800 if i == 0 else None,
            },
        )
    with database.transaction() as c:
        d = get_device(c, 1, host)
        current = stamp(d, execution(c, 1, d))
    devices.observe(
        token,
        1,
        3000000,
        host,
        1,
        1,
        0,
        "works",
        "Authored demo: comfortable with my preferred controls.",
        "2026-12-01",
        current,
    )
    devices.observe(
        token,
        1,
        3000001,
        host,
        1,
        1,
        0,
        "issues",
        "Authored demo: I would reassess the input setup.",
        None,
        current,
    )
    backlog.save_search(token, 1, "Evening adventures", Query(tag="evening", sort="priority"))
    now = auth.clock()
    put_synthetic(store, Estimate(3000000, 800001, 80, 3600, 7200, 10800, 12, now - 86400, now))
    auth.logout(token)
