"""Synthetic ASGI soak. Seven real days require separate operator authorization."""

import argparse
import json
import os
import secrets
import shutil
import socket
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from steamcompass.auth import Auth, SessionRequired
from steamcompass.config import Settings
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.operations import Operations
from steamcompass.recovery import restore, verify
from steamcompass.repository import Store
from steamcompass.web import create_app
from tests.engine_support import Clock
from tests.test_pricing import NOW
from tools.measure_overview import rss
from tools.measure_phase3 import summary
from tools.measure_sustained import check, login, setup, writes

DAY = 86400
WEEK = 7 * DAY
ORIGIN = "http://127.0.0.1:8000"
MIN_FREE = 256 * 1024**2


class WallClock:
    """Use real provider retry and job lease waits without changing the system clock."""

    __call__ = staticmethod(time.time)
    advance = staticmethod(time.sleep)


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--size", type=int, default=10000)
    parser.add_argument("--seconds", type=int, help="accelerated rehearsal only (0–600 seconds)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--week", action="store_true")
    mode.add_argument("--wall-smoke", action="store_true", help="one 90-second real-time cycle")
    parser.add_argument("--confirm-week", choices=["authorized-synthetic-week"])
    args = parser.parse_args(argv)
    if not 100 <= args.size <= 10000:
        parser.error("use 100–10000 synthetic games")
    if args.week != bool(args.confirm_week) or (args.week and args.seconds is not None):
        parser.error("week mode requires explicit confirmation and no duration override")
    if args.wall_smoke and args.seconds is not None:
        parser.error("real-time smoke duration is fixed")
    if not args.week and args.seconds is not None and not 0 <= args.seconds <= 600:
        parser.error("use 0–600 rehearsal seconds")
    return args


def require_guard():
    module = sys.modules.get("sitecustomize")
    guard = Path(__file__).resolve().parents[1] / "tests/network_guard/sitecustomize.py"
    if (
        not __debug__
        or not module
        or Path(module.__file__).resolve() != guard
        or socket.socket.connect is not module.forbidden
        or socket.getaddrinfo is not module.forbidden
        or Path(os.environ.get("PYTHONPATH", "").split(os.pathsep)[0]).resolve() != guard.parent
    ):
        raise RuntimeError("network guard and assertions required in parent and child")


def monitor(client, sessions, samples):
    for pid, (token, csrf) in sessions.items():
        headers = {"Cookie": f"sc_session={token}; sc_csrf={csrf}"}
        for kind, path in (
            ("library", f"/library?profile={pid}"),
            ("filter", f"/library?profile={pid}&q=game+1&total=played"),
            ("detail", f"/library/4100001?profile={pid}"),
            ("discover", f"/discover?profile={pid}&uncertainty=explore&unknown_type=yes&pick=yes"),
            ("denied", f"/library?profile={3 - pid}"),
        ):
            start = time.monotonic()
            response = client.get(path, headers=headers, follow_redirects=False)
            samples[kind].append(1000 * (time.monotonic() - start))
            assert response.status_code == (403 if kind == "denied" else 200)
            assert f"Edition {3 - pid} game" not in response.text
            if kind in ("library", "filter"):
                assert f"Edition {pid} game" in response.text


def report(root, start, cpu, samples, **fields):
    data = dict(
        elapsed_s=round(time.monotonic() - start, 2),
        cpu_s=round(time.process_time() - cpu, 2),
        db_bytes=(root / "data" / "demo.sqlite3").stat().st_size,
        backup_bytes=sum(
            f.stat().st_size for f in (root / "copies").glob("backup-*/database.sqlite3")
        ),
        **rss(os.getpid()),
        timings={
            name: dict(n=len(v), p95_ms=summary(v)["warm_p95_ms"], max_ms=round(max(v), 2))
            for name, v in samples.items()
        },
        **fields,
    )
    print(json.dumps(data, sort_keys=True), flush=True)
    samples.clear()
    if shutil.disk_usage(root).free < MIN_FREE:
        raise RuntimeError("insufficient free storage")


def cycle(store, auth, tokens, clock, day, size, copies):
    writes(store, auth, tokens, clock, day, size)
    db = store.database
    worker = Operations(db, copies, clock=clock)
    assert worker.tick() == 2 and worker.tick() == 0
    with db.transaction() as c:
        assert dict(c.execute("SELECT kind,outcome FROM maintenance_schedules")) == {
            "backup": "successful",
            "retention": "successful",
        }
        assert (
            c.execute(
                "SELECT count(*) FROM backup_history WHERE outcome='successful' "
                "AND retention_state='successful'"
            ).fetchone()[0]
            == day
        )
        assert (
            c.execute("SELECT count(*) FROM sync_jobs WHERE state='interrupted'").fetchone()[0]
            == (day + 2) // 3
        )
        assert c.execute("SELECT count(*) FROM snapshot_items").fetchone()[
            0
        ] == 2 * size + 2 * day * min(size, 500)
    bundles = list(copies.glob("backup-*"))
    assert len(bundles) == day
    latest = max(bundles, key=lambda b: b.stat().st_mtime_ns)
    verify(latest)
    check(Database(latest / "database.sqlite3"), day, size)
    check(db, day, size)
    return latest


def trial(args):
    require_guard()
    days = 1 if args.wall_smoke else 7
    if args.week or args.wall_smoke:
        clock = WallClock()
        mode, duration = ("elapsed-week", WEEK) if args.week else ("wall-smoke", 90)
    else:
        clock = Clock()
        clock.now = NOW
        mode, duration = "accelerated", 30 if args.seconds is None else args.seconds
    with TemporaryDirectory(prefix="sc-soak-") as tmp:
        root = Path(tmp)
        if shutil.disk_usage(root).free < MIN_FREE:
            raise RuntimeError("insufficient free storage")
        copies = root / "copies"
        copies.mkdir(mode=0o700)
        db = Database(root / "data" / "demo.sqlite3")
        secret = secrets.token_urlsafe(32) + " synthetic"
        idle = setup(db, clock, secret, args.size)
        auth, store = Auth(db, clock), Store(db)
        app = create_app(Settings(database_path=db.path))
        app.state.auth.clock = clock
        samples = defaultdict(list)
        with TestClient(app, base_url=ORIGIN) as client, ThreadPoolExecutor(1) as pool:
            start, cpu, wall = time.monotonic(), time.process_time(), time.time()
            last_probe = start
            report(root, start, cpu, samples, mode=mode, event="start", size=args.size)
            for day in range(1, days + 1):
                if day > 1:
                    if not args.week:
                        clock.advance(DAY + 1)
                    for token in idle.values():
                        try:
                            auth.resolve(token)
                        except SessionRequired as exc:
                            assert exc.reason == "expired"
                        else:
                            raise AssertionError("idle session survived")
                    idle = {p: login(auth, secret, p) for p in (1, 2)}
                sessions = {p: auth.login(f"member{p}", secret, f"reader-{p}") for p in (1, 2)}
                with db.transaction(write=True):
                    try:
                        Auth(Database(db.path, busy_timeout_ms=0), clock).resolve(idle[1])
                    except DatabaseError as exc:
                        assert exc.state == DatabaseState.BUSY
                    else:
                        raise AssertionError("writer did not contend")
                auth.resolve(idle[1])
                task = pool.submit(cycle, store, auth, idle, clock, day, args.size, copies)
                before = time.monotonic()
                deadline = None
                pulse = before + 900
                while True:
                    now = time.monotonic()
                    if now - last_probe > 90 or abs((time.time() - wall) - (now - start)) > 90:
                        raise RuntimeError("monitoring gap or clock jump")
                    last_probe = now
                    monitor(client, sessions, samples)
                    now = time.monotonic()
                    if deadline is None and task.done():
                        latest = task.result()
                        samples["daily_work"].append((now - before) * 1000)
                        # Leave both worker sessions idle for a full day before testing expiry.
                        deadline = (
                            now + DAY + 1
                            if args.week and day < 7
                            else start + duration * day / days
                        )
                    if deadline is None and now - before > 600:
                        raise RuntimeError("daily work stalled")
                    if deadline is not None and now >= deadline:
                        break
                    if now >= pulse:
                        report(root, start, cpu, samples, mode=mode, event="heartbeat", day=day)
                        pulse = now + 900
                    delay = 30 if args.week else 0.25
                    if deadline is not None:
                        delay = min(delay, deadline - now)
                    time.sleep(delay)
                report(
                    root,
                    start,
                    cpu,
                    samples,
                    mode=mode,
                    event="cycle",
                    day=day,
                    backups_verified=day,
                    verified_alerts=day,
                    partial_results=(day + 2) // 4,
                    mock_retries=day // 3,
                    expired=2 * (day - 1),
                    forced_busy_recovered=day,
                    interrupted=(day + 2) // 3,
                )
            assert time.monotonic() - start >= duration
        # Verify recovery on a different path after the web lifespan and worker close.
        fresh = root / "restored"
        fresh.mkdir(mode=0o700)
        target = Database(fresh / "demo.sqlite3")
        restore(target, latest, copies)
        check(target, days, args.size)
        with target.transaction() as c:
            assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1
            assert not c.execute("SELECT 1 FROM sessions").fetchone()
            assert not c.execute("SELECT 1 FROM profile_consent WHERE status='granted'").fetchone()
            assert c.execute("SELECT count(*) FROM price_events").fetchone()[0] == days
        report(root, start, cpu, samples, mode=mode, event="finished", restored_under_hold=True)


if __name__ == "__main__":
    try:
        trial(options(sys.argv[1:]))
    except Exception as exc:
        print(json.dumps(dict(event="failed", kind=type(exc).__name__)), flush=True)
        raise SystemExit(1) from None
