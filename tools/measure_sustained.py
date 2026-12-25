"""Disposable accelerated household exercise. Only injected in-memory responses."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx2 as httpx

from steamcompass.alerts import Alerts
from steamcompass.auth import Auth, SessionRequired
from steamcompass.backlog import Backlog, personal
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.design_demo import seed
from steamcompass.engine_models import Scope, iso
from steamcompass.imports import commit, parse_import
from steamcompass.jobs import Gate, Jobs
from steamcompass.library import Browse, browse_data
from steamcompass.operations import Operations
from steamcompass.price_store import write_mapping
from steamcompass.pricing import Mapping
from steamcompass.recommendations import Query, Recommendations
from steamcompass.records import Consent
from steamcompass.recovery import verify
from steamcompass.repository import AccessDenied, Store
from steamcompass.steam import SteamAdapter
from steamcompass.wishlist import Wishlist
from tests.engine_support import Clock, Credentials, body
from tests.test_price_alerts import observe
from tests.test_pricing import GID, NOW
from tools.measure_overview import rss
from tools.measure_phase3 import summary

FIRST = 4100000


def batch(store, pid, size, clock, day=0):
    csv = "schema_version,appid,name,total_minutes\n" + "".join(
        f"1,{FIRST + i},Edition {pid} game {i},{i + day}\n" for i in range(size)
    )
    result = parse_import(csv.encode(), "csv", clock())
    actor = store.trusted_actor(1)
    assert commit(store, actor, pid, result) == "complete"
    if day:
        assert commit(store, actor, pid, result) == "complete"


def login(auth, password, pid):
    return auth.login(f"member{pid}", password, "fixture")[0]


def setup(db, clock, password, size):
    seed(db, password)
    auth, store = Auth(db, clock), Store(db)
    admin = auth.login("explorer", password, "fixture")[0]
    for pid in (1, 2):
        auth.activate(auth.invite(admin, f"member{pid}", "standard"), password, "fixture")
        auth.assign(admin, pid + 1, pid, True)
        store.host_operator().set_consent(
            pid, Consent(Scope().consent, "granted", iso(clock()), "fixture-v1", "invented owner")
        )
        batch(store, pid, size, clock)
    wishes = Wishlist(store, auth)
    token = login(auth, password, 1)
    wishes.add(
        token,
        1,
        220,
        {"name": "Invented game", "tracking": True, "alerts": True, "target_minor": 1000},
    )
    with db.transaction(write=True) as c:
        write_mapping(c, Mapping(220, "found", GID, NOW, "game"))
    Alerts(store, auth, include_archived=True).configure(
        token, 1, 220, "target", True, wishes.detail(token, "1", 220)["w"]["revision"]
    )
    return {1: token, 2: login(auth, password, 2)}


def reader(store, auth, token, pid, total, deadline):
    samples = defaultdict(list)
    try:
        browse_data(store, auth, token, str(3 - pid), Browse())
    except AccessDenied:
        pass
    else:
        raise AssertionError("foreign profile visible")
    n = busy = 0
    while n < 3 or time.monotonic() < deadline:
        kind = ("browse", "filter", "discover")[2 if n % 12 == 2 else n % 2]
        start = time.perf_counter()
        try:
            auth.resolve(token)
            if kind == "discover":
                result = Recommendations(store, auth).browse(
                    token,
                    str(pid),
                    Query(uncertainty="explore", unknown_type=True, retained=True),
                    pick=True,
                )
                assert result["picked"] and result["profiles"] == [pid]
            else:
                query = Browse(q="game 1", filters={"total": "played"}) if n % 2 else Browse()
                data = browse_data(store, auth, token, str(pid), query)
                assert data["profiles"] == [pid] and data["total"] == total and data["games"]
        except DatabaseError as exc:
            if exc.state != DatabaseState.BUSY:
                raise
            busy += 1
            if busy >= 10:
                raise AssertionError("repeated busy reads") from exc
        else:
            samples[kind].append(1000 * (time.perf_counter() - start))
            n += 1
        time.sleep(0.025)
    return samples, busy


def writes(store, auth, tokens, clock, day, size):
    db = store.database
    pid = 1 + (day - 1) % 2
    actor = store.trusted_actor(pid + 1)
    rows = [
        # Readers can observe the committed Steam title before the manual reimport.
        # Keep the profile marker and filter token in BOTH versions of the fixture.
        {
            "appid": FIRST + i,
            "name": f"Edition {pid} game {i} refreshed",
            "playtime_forever": day + i,
        }
        for i in range(min(500, size))
    ]
    calls = 0

    def response(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            # Exercise personal edits between dispatch and the fenced provider commit.
            Backlog(store, auth).edit(
                tokens[pid],
                pid,
                FIRST,
                (day - 1) // 2,
                {"note": f"Private {pid} day {day}", "tags": [f"p{pid}"], "status": "in-progress"},
            )
            if day % 3 == 0:
                return httpx.Response(429, headers={"Retry-After": "10"})
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=body(rows, len(rows) + int(day % 4 == 2)),
        )

    def worker():
        return Jobs(
            store,
            SteamAdapter(httpx.MockTransport(response), clock=clock),
            Gate(True, True, Credentials()),
            clock=clock,
            jitter=lambda: 0,
        )

    jobs = worker()
    job = jobs.submit(actor, pid)
    assert jobs.submit(actor, pid) == job
    if day % 3 == 1:
        # Kill only our synthetic child after the lease is durable. A fresh
        # worker must respect the active fence before recovering the expired job.
        child = """
import os, sys
from pathlib import Path
from steamcompass.database import Database
from steamcompass.jobs import Gate, Jobs
from steamcompass.repository import Store
from tests.engine_support import Credentials

import httpx2 as httpx
from steamcompass.steam import SteamAdapter

jobs = Jobs(Store(Database(Path(sys.argv[1]))),
            SteamAdapter(httpx.MockTransport(lambda _: httpx.Response(503))),
            gate=Gate(True, True, Credentials()),
            clock=lambda: float(sys.argv[2]))
if jobs.claim(sys.argv[3]) is not None:
    os._exit(73)
"""
        exit_code = subprocess.run(
            [sys.executable, "-c", child, str(db.path), str(clock()), job],
            timeout=20,
            check=False,
        ).returncode
        assert exit_code == 73
        jobs = worker()
        assert jobs.recover() == 0
        clock.advance(61)
        assert jobs.recover() == 1
        job = jobs.submit(actor, pid)
    jobs.run(job)
    if day % 3 == 0:
        assert jobs.submit(actor, pid) == job
        clock.advance(120)
        worker().run(job)
    actual = next(x for x in jobs.inspect(actor, pid) if x["id"] == job)
    assert actual["outcome"] == ("partial" if day % 4 == 2 else "complete"), actual
    assert calls == 1 + int(day % 3 == 0)
    clock.advance(5)
    batch(store, pid, min(size, 500), clock, day)
    Wishlist(store, auth).add(
        tokens[2], 2, 5100000 + day, {"name": f"Wish {day}", "target_minor": day}
    )
    for offset, amount in enumerate((999, 999, 1500, 999, 1500)):
        observe(db, amount, clock() + offset, state="failed" if offset == 2 else "complete")
    clock.advance(5)
    alerts = Alerts(store, auth, include_archived=True)
    assert alerts.page(tokens[1], 1)["count"] == day and alerts.page(tokens[2], 2)["count"] == 0


def check(db, day, size):
    with db.transaction() as c:
        assert not c.execute("PRAGMA foreign_key_check").fetchone()
        for pid in (1, 2):
            count = size + (12 if pid == 1 else 0)
            assert tuple(
                c.execute(
                    "SELECT count(*), count(DISTINCT appid) FROM library WHERE profile_id=?", (pid,)
                ).fetchone()
            ) == (count, count)
            last = day - int(day % 2 != pid % 2)
            if last:
                values = personal(c, pid, FIRST)
                assert values["note"] == f"Private {pid} day {last}" and values["tags"] == [
                    f"p{pid}"
                ]


def run(size, days, seconds):
    clock = Clock()
    clock.now = NOW
    samples = defaultdict(list)
    busy = 0
    history = []
    with TemporaryDirectory(prefix="sc-household-") as name, ThreadPoolExecutor(3) as pool:
        root = Path(name)
        copies = root / "copies"
        copies.mkdir(mode=0o700)
        path = root / "data" / "library.sqlite3"
        path.parent.mkdir(mode=0o700)
        password = secrets.token_urlsafe(32) + " synthetic"
        tokens = setup(Database(path), clock, password, size)
        start, cpu = time.monotonic(), time.process_time()
        for day in range(1, days + 1):
            history.append({"before_day": day, "bytes": path.stat().st_size, **rss(os.getpid())})
            db = Database(path)
            auth, store = Auth(db, clock), Store(db)
            clock.advance(86401)
            for pid in tokens:
                try:
                    auth.resolve(tokens[pid])
                except SessionRequired:
                    pass
                else:
                    raise AssertionError("expired session accepted")
                tokens[pid] = login(auth, password, pid)
            # Force a separate zero-wait writer collision in the disposable DB.
            # Verify the same login still works after that lock is released.
            with db.transaction(write=True):
                try:
                    Auth(Database(path, busy_timeout_ms=0), clock).resolve(tokens[1])
                except DatabaseError as exc:
                    assert exc.state == DatabaseState.BUSY
                else:
                    raise AssertionError("expected writer contention")
            auth.resolve(tokens[1])
            readers = [
                pool.submit(
                    reader,
                    store,
                    auth,
                    tokens[p],
                    p,
                    size + 12 * (p == 1),
                    start + seconds * day / days,
                )
                for p in tokens
            ]
            before = time.monotonic()
            writes(store, auth, tokens, clock, day, size)
            samples["daily_writes"].append(1000 * (time.monotonic() - before))
            before = time.monotonic()
            ops = Operations(db, copies, clock=clock, backup_copies=3)
            assert ops.tick() == 2 and ops.tick() == 0
            with db.transaction() as c:
                assert {r[0] for r in c.execute("SELECT outcome FROM maintenance_schedules")} == {
                    "successful"
                }
            samples["scheduled"].append(1000 * (time.monotonic() - before))
            bundles = [p for p in copies.iterdir() if p.is_dir()]
            assert len(bundles) == min(day, 3)
            latest = max(bundles, key=lambda b: b.stat().st_mtime_ns)
            assert verify(latest)["created"] == clock()
            check(Database(latest / "database.sqlite3"), day, size)
            check(db, day, size)
            for future in readers:
                results, blocked = future.result()
                busy += blocked
                for k, v in results.items():
                    samples[k].extend(v)
        with db.transaction() as c:
            counts = {
                k: c.execute(f"SELECT count(*) FROM {k}").fetchone()[0]
                for k in ("library", "snapshot_items", "wishlist", "sync_jobs")
            }
            outcomes = dict(c.execute("SELECT state,count(*) FROM sync_jobs GROUP BY state"))
        assert counts["snapshot_items"] == 2 * size + 2 * days * min(size, 500)
        assert counts["wishlist"] == days + 1
        assert outcomes.get("interrupted", 0) == (days + 2) // 3
        assert outcomes.get("partial", 0) == (days + 2) // 4
        assert outcomes["successful"] == days - outcomes.get("partial", 0)
        history.append({"after_day": days, "bytes": path.stat().st_size, **rss(os.getpid())})
        return dict(
            shared_games=size,
            days=days,
            elapsed_s=round(time.monotonic() - start, 2),
            cpu_s=round(time.process_time() - cpu, 2),
            busy_reads=busy,
            forced_writer_conflicts_recovered=days,
            jobs=outcomes,
            rows=counts,
            history=history,
            timings={
                k: {
                    **{a.removeprefix("warm_"): b for a, b in summary(v).items()},
                    "max_ms": round(max(v), 2),
                }
                for k, v in samples.items()
            },
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=10000)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--seconds", type=int, default=240)
    args = parser.parse_args()
    if not (2 <= args.size <= 10000 and 1 <= args.days <= 30 and 0 <= args.seconds <= 3600):
        parser.error("use 2–10000 games, 1–30 days and 0–3600 seconds")
    print(json.dumps(run(args.size, args.days, args.seconds), indent=2))
