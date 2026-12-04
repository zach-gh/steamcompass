"""Full authorized whole-population ranking and authenticated HTTP; synthetic fixtures only."""

import json
import os
import platform
import secrets
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request

from steamcompass.auth import Auth
from steamcompass.backlog import Backlog, Query
from steamcompass.community import cache_path, import_archive
from steamcompass.compatibility_alerts import CompatibilityAlerts
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.devices import Devices, execution, get_device, stamp
from tools.measure_overview import ORIGIN, PROJECT, rss, server
from tools.measure_phase3 import populate, summary
from tools.phase2b_support import metadata, reports


def personal_fixture(db, size, token):
    from steamcompass.repository import Store

    store, auth = Store(db), Auth(db)
    device_service = Devices(store, auth)
    device_ids = []
    for pid in (1, 2):
        did = device_service.put(
            token,
            pid,
            "Invented execution host",
            "linux-desktop",
            {"os": "linux", "gpu": "amd", "execution": "proton", "variant": "official"},
        )
        device_service.put(
            token, pid, "Invented streaming client", "streaming", {"gpu": "intel"}, did
        )
        device_service.put(token, pid, "Invented handheld", "handheld", {})
        device_ids.append(did)
        with db.transaction(write=True) as c:
            c.execute(
                "INSERT INTO snapshots VALUES(?,?,'manual:v1','manual',?,'complete',?,?)",
                (f"phase4-snapshot-{pid}", pid, time.time(), f"phase4-{pid}", size),
            )
            c.executemany(
                "INSERT INTO memberships VALUES(?,?,'manual:v1','local',?,?,0) "
                "ON CONFLICT DO NOTHING",
                ((pid, 3000000 + i, time.time(), f"phase4-snapshot-{pid}") for i in range(size)),
            )
            c.executemany(
                "INSERT INTO backlog(profile_id,appid,status,priority,excluded,session_minutes,"
                "revision,changed) VALUES(?,?,?,?,?,?,1,?)",
                (
                    (
                        pid,
                        3000000 + i,
                        ("unclassified", "unstarted", "in-progress", "completed", "abandoned")[
                            i % 5
                        ],
                        i % 4,
                        int(i % 11 == 0),
                        20 if i % 3 else None,
                        time.time(),
                    )
                    for i in range(size)
                ),
            )
            c.executemany(
                "INSERT INTO personal_tags VALUES(?,?,?)",
                ((pid, 3000000 + i, "evening" if i % 2 else "weekend") for i in range(size)),
            )
            d = get_device(c, pid, did)
            current = stamp(d, execution(c, pid, d))
            c.executemany(
                "INSERT INTO device_experience VALUES(?,?,?,?,?,?,?,1)",
                (
                    (
                        pid,
                        3000000 + i,
                        did,
                        ("works", "issues", "avoid", "unknown")[i % 4],
                        "Authored fixture",
                        None,
                        current,
                    )
                    for i in range(0, size, 10)
                ),
            )
        Backlog(store, auth).save_search(
            token,
            pid,
            "Evening in progress",
            Query(tag="evening", status="in-progress", sort="priority"),
        )
    # Explicit source tracking for a bounded subset; initial evaluation stays quiet.
    rules = CompatibilityAlerts(store, auth)
    with db.transaction() as c:
        d = get_device(c, 1, device_ids[0])
        current = stamp(d, execution(c, 1, d))
    for i in range(1, 100):
        if i % 11 and i % 10:
            rules.configure(token, 1, 3000000 + i, device_ids[0], True, 0, 1, current)
    return device_ids, rules


def main():
    cases, concurrency, evaluation = [], [], []
    output = PROJECT / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-4-evidence")
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="sc-phase4-measure-") as tmp:
        directory = Path(tmp)
        archive, pinned = reports(directory, 60000)
        for size, wishes in ((5000, 100), (10000, 1000)):
            db = Database(directory / f"measure-{size}.sqlite3")
            password = secrets.token_urlsafe(32) + " synthetic"
            seed(db, password)
            populate(db, size, wishes, time.time())
            metadata(db, size)
            auth = Auth(db)
            admin, _ = auth.login("explorer", password, "synthetic")
            device_ids, rules = personal_fixture(db, size, admin)
            import_archive(archive, cache_path(db.path), pinned)
            auth.activate(auth.invite(admin, "reader", "standard"), password, "synthetic")
            auth.assign(admin, 2, 1, True)
            auth.assign(admin, 2, 2, True)
            users = [
                auth.login(name, password, "synthetic-" + name) for name in ("explorer", "reader")
            ]
            with server(db) as (process, opener):
                for user, (token, csrf) in enumerate(users):
                    headers = {"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf}

                    def get(path, headers=headers):
                        start = time.perf_counter()
                        with opener.open(
                            Request(ORIGIN + path, headers=headers), timeout=10
                        ) as response:
                            body = response.read()
                            assert response.status == 200 and b"SteamCompass" in body
                        return (time.perf_counter() - start) * 1000

                    routes = {
                        "overview": "/?profile=1",
                        "library": "/library?profile=1",
                        "backlog": "/backlog?profile=1",
                        "backlog_combined": (
                            "/backlog?profile=1&status=in-progress&tag=evening&sort=priority"
                        ),
                        "saved_search": "/backlog?profile=1&search=1",
                        "game_detail": "/library/3000002?profile=1&device=1",
                        "devices": "/devices?profile=1",
                        "candidate_selection": "/discover?profile=1&uncertainty=explore",
                        "full_rank": "/discover?profile=1&device=1&uncertainty=explore",
                        "full_rank_page2": (
                            "/discover?profile=1&device=1&uncertainty=explore&page=2"
                        ),
                        "random_full_population": (
                            "/discover?profile=1&device=1&uncertainty=explore&pick=yes"
                        ),
                        "relevant_community": "/discover?profile=1&device=1",
                        "streaming_host": "/discover?profile=1&device=2&uncertainty=explore",
                        "other_profile": "/discover?profile=2&device=4&uncertainty=explore",
                        "wishlist": "/wishlist?profile=1",
                        "pricing": "/wishlist/3300001?profile=1",
                        "alerts": "/alerts?profile=1",
                    }
                    for name, path in routes.items():
                        cold = get(path)
                        timings = [get(path) for _ in range(30)]
                        cases.append(
                            dict(
                                library=size,
                                user=user + 1,
                                case=name,
                                cold_ms=round(cold, 2),
                                **summary(timings),
                                server_memory_mib=rss(process.pid),
                            )
                        )
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        started = time.perf_counter()
                        future = pool.submit(import_archive, archive, cache_path(db.path), pinned)
                        timings = [
                            get("/discover?profile=1&device=1&uncertainty=explore&pick=yes")
                            for _ in range(30)
                        ]
                        result = future.result()
                        concurrency.append(
                            dict(
                                library=size,
                                user=user + 1,
                                **summary(timings),
                                replacement_seconds=round(time.perf_counter() - started, 3),
                                synthetic_records=result["records"],
                                server_memory_mib=rss(process.pid),
                            )
                        )
                # Full durable evaluator includes authority, contexts, projection and transaction.
                cold_start = time.perf_counter()
                rules.evaluate(admin, 1)
                cold = (time.perf_counter() - cold_start) * 1000
                timings = []
                for _ in range(30):
                    start = time.perf_counter()
                    rules.evaluate(admin, 1)
                    timings.append((time.perf_counter() - start) * 1000)
                evaluation.append(dict(library=size, cold_ms=round(cold, 2), **summary(timings)))
    report = dict(
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        os=platform.system(),
        architecture=platform.machine(),
        logical_cpus=os.cpu_count(),
        cases=cases,
        concurrency=concurrency,
        alert_evaluation=evaluation,
        driver_memory_mib=rss(os.getpid()),
        percentile_method="nearest rank ceil(0.95*n)",
        scope=(
            "Full HTTP authentication/render and whole-population rank; "
            "local authored data; no provider calls"
        ),
    )
    (output / "performance.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                cases=len(cases),
                worst_p95_ms=max(r["warm_p95_ms"] for r in cases),
                concurrent_worst_p95_ms=max(r["warm_p95_ms"] for r in concurrency),
                alert_worst_p95_ms=max(r["warm_p95_ms"] for r in evaluation),
                driver_memory_mib=report["driver_memory_mib"],
            )
        )
    )


if __name__ == "__main__":
    main()
