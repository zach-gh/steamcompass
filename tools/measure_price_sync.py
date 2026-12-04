"""Full mocked batch jobs while two authorized users browse overlapping synthetic profiles."""

import json
import os
import platform
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request

import httpx2 as httpx

from steamcompass.auth import Auth
from steamcompass.credentials import Vault
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.engine_models import iso
from steamcompass.price_jobs import PriceJobs
from steamcompass.pricing import ITAD
from steamcompass.records import Consent
from steamcompass.repository import Store
from tools.measure_overview import ORIGIN, PROJECT, rss, server
from tools.measure_phase3 import populate, summary


def main():
    results = []
    with TemporaryDirectory(prefix="sc-phase3-sync-measure-") as temp:
        for library_size, tracked in ((5000, 100), (10000, 1000)):
            db = Database(Path(temp) / f"measure-{tracked}.sqlite3")
            password = secrets.token_urlsafe(32) + " synthetic"
            seed(db, password)
            stamp = time.time()
            populate(db, library_size, tracked, stamp)
            auth, store = Auth(db), Store(db)
            admin, csrf = auth.login("explorer", password, "synthetic")
            auth.activate(auth.invite(admin, "reader", "standard"), password, "synthetic-activate")
            for pid in (1, 2):
                auth.assign(admin, 2, pid, True)
                store.host_operator().set_consent(
                    pid,
                    Consent(
                        "itad.pricing", "granted", iso(stamp), "synthetic-v1", "authored owner"
                    ),
                )
            folder = Path(temp) / f"keys-{tracked}"
            folder.mkdir(mode=0o700)
            vault = Vault(db, auth, folder)
            vault.initialize(admin, csrf)
            vault.replace(admin, csrf, "itad", "api-key", "synthetic-full-sync-benchmark")
            tokens = [
                auth.login(name, password, "synthetic-" + name) for name in ("explorer", "reader")
            ]
            clock = [stamp + 1]
            requests = []
            commit_steps = []

            def handler(request, requests=requests, stamp=stamp):
                assert (
                    request.url.host == "api.isthereanydeal.com"
                    and request.url.path == "/games/prices/v3"
                )
                ids = json.loads(request.content)
                assert len(ids) <= 200
                requests.append(len(ids))
                deal = dict(
                    shop=dict(id=777, name="Invented retailer"),
                    price=dict(amount=10, amountInt=1000, currency="USD"),
                    regular=dict(amount=20, amountInt=2000, currency="USD"),
                    cut=50,
                    timestamp=iso(stamp),
                    expiry=None,
                    voucher=None,
                    storeLow=None,
                    flag=None,
                    drm=[],
                    platforms=[],
                    url="https://retailer.example/synthetic",
                )
                return httpx.Response(
                    200,
                    json=[
                        dict(id=gid, deals=[deal], historyLow=dict(all=None, y1=None, m3=None))
                        for gid in ids
                    ],
                )

            jobs = PriceJobs(
                store,
                vault,
                ITAD(httpx.MockTransport(handler), clock=lambda clock=clock: clock[0]),
                clock=lambda clock=clock: clock[0],
            )
            actor = store.trusted_actor(1)
            barrier = threading.Barrier(2)

            def synchronize(
                barrier=barrier,
                tracked=tracked,
                actor=actor,
                jobs=jobs,
                commit_steps=commit_steps,
                clock=clock,
            ):
                barrier.wait(timeout=10)
                started = time.perf_counter()
                for offset in range(0, tracked, 200):
                    group = tuple(
                        (actor, pid, 3300000 + i)
                        for pid in (1, 2)
                        for i in range(offset, min(offset + 200, tracked))
                    )
                    begin = time.perf_counter()
                    job = jobs.submit(group)
                    assert jobs.run(job) == "available"
                    commit_steps.append(time.perf_counter() - begin)
                    clock[0] += 2
                return time.perf_counter() - started

            with server(db) as (process, opener):

                def get(user, tokens=tokens, opener=opener):
                    req = Request(
                        ORIGIN + "/wishlist?profile=1&sort=price",
                        headers={
                            "Cookie": "sc_session="
                            + tokens[user][0]
                            + "; sc_csrf="
                            + tokens[user][1]
                        },
                    )
                    begin = time.perf_counter()
                    with opener.open(req, timeout=10) as response:
                        assert response.status == 200 and b"SteamCompass" in response.read()
                    return (time.perf_counter() - begin) * 1000

                cold = [get(0), get(1)]
                timings = [[], []]
                overlap = 0
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pending = pool.submit(synchronize)
                    barrier.wait(timeout=10)
                    for _ in range(30):
                        for user in (0, 1):
                            overlap += not pending.done()
                            timings[user].append(get(user))
                    seconds = pending.result(timeout=60)
                assert overlap > 0
                with db.transaction() as c:
                    assert (
                        c.execute(
                            "SELECT count(*) FROM price_jobs WHERE state='complete'"
                        ).fetchone()[0]
                        == (tracked + 199) // 200
                    )
                    assert c.execute("SELECT count(*) FROM price_current").fetchone()[0] == tracked
                    assert c.execute("SELECT count(*) FROM wishlist").fetchone()[0] == 2 * tracked
                    assert (
                        c.execute(
                            "SELECT count(*) FROM price_observations WHERE eligible=0"
                        ).fetchone()[0]
                        >= tracked
                    )
                assert sum(requests) == tracked and len(requests) == (tracked + 199) // 200
                assert jobs.recover() == 0
                results.append(
                    dict(
                        library_per_profile=library_size,
                        tracked_per_profile=tracked,
                        profiles=2,
                        users=2,
                        participant_records=2 * tracked,
                        unique_requested_uuids=tracked,
                        mock_requests=len(requests),
                        batch_sizes=requests,
                        naive_per_membership_requests=2 * tracked,
                        avoided_vs_naive_requests=2 * tracked - len(requests),
                        synchronization_seconds=round(seconds, 4),
                        job_commit_seconds=[round(x, 4) for x in commit_steps],
                        http=[
                            dict(
                                user=i + 1,
                                cold_ms=round(cold[i], 2),
                                warm_max_ms=round(max(timings[i]), 2),
                                **summary(timings[i]),
                            )
                            for i in (0, 1)
                        ],
                        reads_started_while_sync_running=overlap,
                        server_memory_mib=rss(process.pid),
                        driver_memory_mib=rss(os.getpid()),
                        recovery_expired_jobs=0,
                        strict_comparable_from_unknown_provider_scope=0,
                    )
                )
    output = (
        PROJECT
        / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-3-final-evidence")
        / "synchronization-performance.json"
    )
    output.parent.mkdir(exist_ok=True)
    output.write_text(
        json.dumps(
            dict(
                scope=(
                    "Synthetic full submit/dispatch/normalize/commit/evaluate path; "
                    "mock transport only; no live quota/performance claim"
                ),
                percentile_method="nearest rank ceil(0.95*n)",
                python=platform.python_version(),
                cases=results,
            ),
            indent=2,
        )
        + "\n"
    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
