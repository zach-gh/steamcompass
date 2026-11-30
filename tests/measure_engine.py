"""Full synthetic processing path, including transport/parser/normalization/atomic job commit.
Run: uv run --no-sync python -m tests.measure_engine
"""

import json
import os
import platform
import resource
import sqlite3
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx2 as httpx

import steamcompass.steam as steam
from steamcompass.engine_models import Scope, iso
from steamcompass.imports import commit, parse_import
from steamcompass.records import Consent
from steamcompass.snapshots import Snapshots
from tests.engine_support import body, build


def rows(size, multiplier=1):
    return [
        {
            "appid": i,
            "name": f"Synthetic {i}",
            "playtime_forever": i * multiplier,
            "playtime_linux_forever": i * multiplier,
            "playtime_2weeks": None if i % 2 else 0,
            "playtime_windows_forever": 0,
            "rtime_last_played": None,
        }
        for i in range(1, size + 1)
    ]


def measure(size):
    with tempfile.TemporaryDirectory() as directory:
        parse_seconds = []
        normalize_seconds = []
        native_apply = Snapshots.apply
        commit_samples = []

        def timed_apply(*args, **kwargs):
            start = time.perf_counter()
            try:
                return native_apply(*args, **kwargs)
            finally:
                commit_samples.append(time.perf_counter() - start)

        native_parse = steam.bounded_json
        native_normalize = steam.normalize

        def timed_parse(payload):
            start = time.perf_counter()
            try:
                return native_parse(payload)
            finally:
                parse_seconds.append(time.perf_counter() - start)

        def timed_normalize(*args):
            start = time.perf_counter()
            try:
                return native_normalize(*args)
            finally:
                normalize_seconds.append(time.perf_counter() - start)

        payload = body(rows(size))
        db, store, host, user, profile, actor, clock, jobs = build(
            Path(directory),
            lambda req: httpx.Response(
                200, content=payload, headers={"content-type": "application/json"}
            ),
        )
        repo = store.personal(actor)
        Snapshots.apply = timed_apply
        steam.bounded_json = timed_parse
        steam.normalize = timed_normalize
        # Reader repeatedly exercises independent connections during the initial import.
        concurrent = []

        def reads():
            for _ in range(100):
                start = time.perf_counter()
                count = repo.count(profile.id)
                assert count in (0, size), "partial transaction exposed"
                concurrent.append((time.perf_counter() - start) * 1000)

        try:
            start = time.perf_counter()
            with ThreadPoolExecutor(max_workers=1) as pool:
                reader = pool.submit(reads)
                job = jobs.submit(actor, profile.id)
                jobs.run(job)
                initial = time.perf_counter() - start
                reader.result()
            assert jobs.inspect(actor, profile.id)[0]["state"] == "successful"
            repo.annotate(profile.id, 1, "synthetic note")
            clock.advance(2)
            start = time.perf_counter()
            jobs.run(jobs.submit(actor, profile.id))
            repeated = time.perf_counter() - start
            # Second explicitly authorized profile; shared AppIDs, independent metrics.
            second_user = host.create_user("synthetic-second")
            second = host.create_profile(
                "10002", Consent(Scope().consent, "granted", iso(clock()), "v1", "synthetic owner")
            )
            host.assign(second_user.id, second.id)
            second_actor = store.trusted_actor(second_user.id)
            payload = body(rows(size, 2))
            clock.advance(2)
            jobs.run(jobs.submit(second_actor, second.id))
            assert repo.count(profile.id) == store.personal(second_actor).count(second.id) == size
            assert repo.library(profile.id)[0].note == "synthetic note"
            assert store.personal(second_actor).library(second.id)[0].note is None
            assert store.personal(second_actor).library(second.id)[0].observation.linux_minutes == 2
            with db.transaction() as c:
                assert c.execute("SELECT count(*) FROM games").fetchone()[0] == size
                assert not c.execute("PRAGMA foreign_key_check").fetchall()
            pages = []
            for _ in range(30):
                start = time.perf_counter()
                assert len(repo.library(profile.id, after_appid=size // 2, limit=50)) == 50
                pages.append((time.perf_counter() - start) * 1000)
            # Manual parsing/commit is separately measured on the full same-size path.
            manual = json.dumps(
                {
                    "schema_version": 1,
                    "games": [{"appid": i, "total_minutes": 0} for i in range(1, size + 1)],
                }
            ).encode()
            clock.advance(2)
            start = time.perf_counter()
            result = parse_import(manual, "json", clock())
            manual_parse = time.perf_counter() - start
            start = time.perf_counter()
            commit(store, actor, profile.id, result)
            commit_seconds = time.perf_counter() - start
            return {
                "games_per_profile": size,
                "ownership_rows": size * 2,
                "initial_full_path_seconds": round(initial, 4),
                "atomic_provider_commit_seconds": round(commit_samples[0], 4),
                "initial_json_validation_seconds": round(parse_seconds[0], 4),
                "initial_normalization_seconds": round(normalize_seconds[0] - parse_seconds[0], 4),
                "repeated_sync_seconds": round(repeated, 4),
                "manual_parse_normalize_seconds": round(manual_parse, 4),
                "atomic_manual_commit_seconds": round(commit_seconds, 4),
                "warm_page_p95_ms": round(sorted(pages)[28], 3),
                "concurrent_read_samples": len(concurrent),
                "concurrent_read_p95_ms": round(sorted(concurrent)[94], 3),
            }
        finally:
            Snapshots.apply = native_apply
            steam.bounded_json = native_parse
            steam.normalize = native_normalize


def process_rss(field):
    # Linux VmHWM starts at exec; ru_maxrss may retain the launching tool's peak.
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith(field + ":"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


if __name__ == "__main__":
    baseline = process_rss("VmRSS")
    report = {
        "environment": {
            "os": "Linux",
            "architecture": platform.machine(),
            "cpu_class": "shared multicore CPU",
            "logical_processors": os.cpu_count(),
            "reported_memory_gib": round(
                os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30
            ),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "rss_method": "Linux /proc/self/status VmRSS baseline and VmHWM peak",
        },
        "baseline_rss_mib": round(baseline, 2),
        "measurements": [measure(5000), measure(10000)],
    }
    report["peak_rss_mib"] = round(process_rss("VmHWM"), 2)
    print(json.dumps(report, indent=2))
