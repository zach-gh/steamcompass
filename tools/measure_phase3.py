"""Authenticated synthetic Wishlist HTTP benchmark; no provider traffic or CI timing assertions."""

import json
import math
import os
import platform
import secrets
import sqlite3
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request
from uuid import UUID

from steamcompass.alerts import evaluate
from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.price_store import persist_prices, write_mapping
from steamcompass.pricing import Mapping, Money, Offer, Prices
from tools.measure_overview import ORIGIN, PROJECT, rss, server


def populate(db, size, wishes, stamp):
    with db.transaction(write=True) as c:
        c.executemany(
            "INSERT INTO games VALUES(?,?,NULL,'synthetic','2026-12-02T00:00:00+00:00') "
            "ON CONFLICT DO NOTHING",
            ((3000000 + i, f"Invented library {i:05d}") for i in range(size)),
        )
        for pid in (1, 2):
            c.executemany(
                "INSERT INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
                "VALUES(?,?,'synthetic','2026-12-02T00:00:00+00:00','phase3-generated') "
                "ON CONFLICT DO NOTHING",
                ((pid, 3000000 + i) for i in range(size)),
            )
            c.executemany(
                "INSERT INTO wishlist(profile_id,appid,name,target_minor,alerts,changed) "
                "VALUES(?,?,?,?,1,?)",
                (
                    (pid, 3300000 + i, f"Invented wishlist {i:04d}", 1000, stamp - 120)
                    for i in range(wishes)
                ),
            )
        for i in range(wishes):
            aid = 3300000 + i
            uuid = str(UUID(int=aid))
            write_mapping(c, Mapping(aid, "found", uuid, stamp, "game"))
            observed = stamp - 60
            offer = Offer(
                uuid,
                777,
                "Invented storefront",
                Money(500 + i % 1500),
                Money(3000),
                50,
                observed,
                stamp,
                None,
                f"https://retailer.example/invented-{i}",
                (),
                None,
                edition="base-game" if i % 5 else "unknown",
                activation="direct-steam" if i % 5 else "unknown",
                eligible_retailer=i % 5 != 0,
                evidence="authored comparable scope" if i % 5 else None,
            )
            persist_prices(c, aid, Prices(uuid, (offer,), None, None, None), stamp)
            for pid in (1, 2):
                c.execute(
                    "INSERT INTO price_rules VALUES(?,?,'target',1,1,'created',"
                    "1,NULL,NULL,0,NULL,1)",
                    (pid, aid),
                )
                evaluate(c, pid, aid, stamp)


def summary(timings):
    return dict(
        requests=len(timings),
        warm_p50_ms=round(statistics.median(timings), 2),
        warm_p95_ms=round(sorted(timings)[math.ceil(len(timings) * 0.95) - 1], 2),
    )


def main():
    cases = []
    writes = []
    plans = []
    with TemporaryDirectory(prefix="sc-phase3-measure-") as temp:
        for size, wish_count in ((5000, 100), (10000, 1000)):
            db = Database(Path(temp) / f"measure-{size}.sqlite3")
            password = secrets.token_urlsafe(32) + " synthetic"
            seed(db, password)
            start = time.perf_counter()
            populate(db, size, wish_count, time.time())
            fixture_seconds = time.perf_counter() - start
            with db.transaction() as c:
                for pid in (1, 2):
                    assert (
                        c.execute(
                            "SELECT count(*) FROM library WHERE profile_id=?", (pid,)
                        ).fetchone()[0]
                        == size
                    )
                    assert (
                        c.execute(
                            "SELECT count(*) FROM wishlist WHERE profile_id=?", (pid,)
                        ).fetchone()[0]
                        == wish_count
                    )
            auth = Auth(db)
            admin, csrf = auth.login("explorer", password, "synthetic")
            auth.activate(auth.invite(admin, "reader", "standard"), password, "synthetic-activate")
            auth.assign(admin, 2, 1, True)
            auth.assign(admin, 2, 2, True)
            users = [
                auth.login(name, password, "synthetic-" + name) for name in ("explorer", "reader")
            ]
            with db.transaction() as c:
                plans.append(
                    dict(
                        library=size,
                        wishlist=wish_count,
                        detail=[
                            r["detail"]
                            for r in c.execute(
                                "EXPLAIN QUERY PLAN SELECT * FROM wishlist WHERE profile_id=1 "
                                "AND appid=3300000"
                            )
                        ],
                        price_current=[
                            r["detail"]
                            for r in c.execute(
                                "EXPLAIN QUERY PLAN SELECT * FROM "
                                "price_current WHERE appid=3300000 AND mapping_revision=1"
                            )
                        ],
                    )
                )
            with server(db) as (process, opener):
                for user, (token, csrf) in enumerate(users):
                    headers = {"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf}
                    routes = {
                        "wishlist": "/wishlist?profile=1",
                        "search": "/wishlist?profile=1&q=000",
                        "combined": (
                            "/wishlist?profile=1&tracking=yes&alerts=yes"
                            "&offer=comparable&reached=yes"
                        ),
                        "price_sort": "/wishlist?profile=1&sort=price",
                        "detail": "/wishlist/3300001?profile=1",
                        "alerts": "/alerts?profile=1",
                        "library": "/library?profile=1",
                        "overview": "/?profile=1",
                        "settings": "/settings?profile=1",
                        "overlapping_profile": "/wishlist?profile=2",
                    }
                    if user == 0:
                        routes["credentials"] = "/credentials"
                        routes["delivery_settings"] = "/notifications"

                    def get(path, headers=headers, opener=opener):
                        request = Request(ORIGIN + path, headers=headers)
                        begin = time.perf_counter()
                        with opener.open(request, timeout=10) as response:
                            assert response.status == 200 and b"SteamCompass" in response.read()
                        return (time.perf_counter() - begin) * 1000

                    for name, path in routes.items():
                        cold = get(path)
                        values = [get(path) for _ in range(30)]
                        cases.append(
                            dict(
                                library=size,
                                wishlist=wish_count,
                                user=user + 1,
                                case=name,
                                cold_ms=round(cold, 2),
                                **summary(values),
                                server_memory_mib=rss(process.pid),
                            )
                        )
                    # Target mutations retain current revision, CSRF and exact Origin.
                    values = []
                    for _i in range(30):
                        with db.transaction() as c:
                            revision = c.execute(
                                "SELECT revision FROM wishlist WHERE profile_id=1 AND appid=3300001"
                            ).fetchone()[0]
                        data = urlencode(
                            dict(
                                csrf=csrf,
                                revision=revision,
                                name="Invented wishlist 0001",
                                note="authored measurement note",
                                target="9.99",
                                currency="USD",
                                tracking="on",
                                alerts="on",
                            )
                        ).encode()
                        request = Request(
                            ORIGIN + "/wishlist/3300001?profile=1",
                            data=data,
                            headers={
                                **headers,
                                "Origin": ORIGIN,
                                "Content-Type": "application/x-www-form-urlencoded",
                            },
                        )
                        begin = time.perf_counter()
                        with opener.open(request, timeout=10) as response:
                            assert response.status == 200
                            response.read()
                        values.append((time.perf_counter() - begin) * 1000)
                    cases.append(
                        dict(
                            library=size,
                            wishlist=wish_count,
                            user=user + 1,
                            case="target_update",
                            **summary(values),
                            server_memory_mib=rss(process.pid),
                        )
                    )

                    def commit(db=db, wish_count=wish_count):
                        begin = time.perf_counter()
                        for _i in range(30):
                            with db.transaction(write=True) as c:
                                c.execute(
                                    "UPDATE price_health SET last_attempt=? "
                                    "WHERE appid BETWEEN ? AND ?",
                                    (time.time(), 3300000, 3300000 + wish_count - 1),
                                )
                        return time.perf_counter() - begin

                    with ThreadPoolExecutor(max_workers=1) as pool:
                        pending = pool.submit(commit)
                        values = [get("/wishlist?profile=1&sort=price") for _ in range(30)]
                        write_seconds = pending.result()
                    cases.append(
                        dict(
                            library=size,
                            wishlist=wish_count,
                            user=user + 1,
                            case="browse_during_price_health_commits",
                            **summary(values),
                            server_memory_mib=rss(process.pid),
                        )
                    )
                    writes.append(
                        dict(
                            library=size,
                            wishlist=wish_count,
                            fixture_seconds=round(fixture_seconds, 3),
                            commits=30,
                            commit_seconds=round(write_seconds, 3),
                        )
                    )
    report = dict(
        scope=(
            "Partial Phase3 HTTP checkpoint; actual provider and "
            "full synchronization timing excluded"
        ),
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        os=platform.system(),
        architecture=platform.machine(),
        logical_cpus=os.cpu_count(),
        cases=cases,
        writes=writes,
        query_plans=plans,
        driver_memory_mib=rss(os.getpid()),
        performance_assertions_in_ci=False,
        percentile_method="nearest rank ceil(0.95*n)",
    )
    output = (
        PROJECT
        / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-3-final-evidence")
        / "performance-checkpoint.json"
    )
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                cases=len(cases),
                worst_p95_ms=max(r["warm_p95_ms"] for r in cases),
                driver_memory_mib=report["driver_memory_mib"],
            )
        )
    )


if __name__ == "__main__":
    main()
