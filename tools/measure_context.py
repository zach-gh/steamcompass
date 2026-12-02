"""Full authenticated HTTP and bounded streaming exercise; synthetic only, no CI timing gate."""

import json
import os
import platform
import secrets
import sqlite3
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request

from steamcompass.auth import Auth
from steamcompass.community import cache_path
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.proton_cache import build_generation
from tools.measure_overview import ORIGIN, PROJECT, rss, server
from tools.phase2b_support import metadata
from tools.proton_synthetic import fixture as reports


def import_archive(path, cache, pinned):
    diagnostics = {}
    result = build_generation(path, cache, pinned, diagnostics=diagnostics)
    return {
        **result,
        "records": result["counts"]["total"],
        "compressed_bytes": path.stat().st_size,
        "expanded_bytes": diagnostics["expanded_position"],
    }


def main():
    driver_baseline = rss(os.getpid())
    cases = []
    imports = []
    with TemporaryDirectory(prefix="sc-2b-measure-") as temp:
        directory = Path(temp)
        archive, pinned = reports(directory, 200000)
        for size in (5000, 10000):
            db = Database(directory / f"measure-{size}.sqlite3")
            password = secrets.token_urlsafe(32) + " synthetic"
            seed(db, password)
            start = time.perf_counter()
            with db.transaction(write=True) as c:
                c.executemany(
                    "INSERT INTO games VALUES(?,?,NULL,'synthetic','2026-11-30T12:00:00+00:00') "
                    "ON CONFLICT DO NOTHING",
                    ((3000000 + i, f"Synthetic game {i:05}") for i in range(size)),
                )
                for pid in (1, 2):
                    c.executemany(
                        "INSERT INTO "
                        "library(profile_id,appid,total_minutes,recent_minutes,source,observed_"
                        "at,snapshot_reference) "
                        "VALUES(?,?,?,?,'synthetic','2026-11-30T12:00:00+00:00','generated-2b')"
                        " ON CONFLICT DO NOTHING",
                        (
                            (
                                pid,
                                3000000 + i,
                                None if i % 5 == 0 else i,
                                0 if i % 3 == 0 else i % 100,
                            )
                            for i in range(size)
                        ),
                    )
            core = time.perf_counter() - start
            metadata(db, size)
            auth = Auth(db)
            admin = auth.login("explorer", password, "synthetic-admin")[0]
            auth.activate(auth.invite(admin, "reader", "standard"), password, "synthetic-activate")
            auth.assign(admin, 2, 1, True)
            auth.assign(admin, 2, 2, True)
            users = [
                auth.login(name, password, "synthetic-" + name) for name in ("explorer", "reader")
            ]
            # One installed shared generation before warm timing, then concurrent replacement.
            start = time.perf_counter()
            result = import_archive(archive, cache_path(db.path), pinned)
            imports.append(
                {
                    "games_per_profile": size,
                    "core_import_seconds": round(core, 3),
                    "synthetic_report_records": result["records"],
                    "streaming_seconds": round(time.perf_counter() - start, 3),
                    "compressed_bytes": result["compressed_bytes"],
                    "expanded_bytes": result["expanded_bytes"],
                }
            )
            with db.transaction() as c:
                plans = {
                    "detail": [
                        r["detail"]
                        for r in c.execute(
                            "EXPLAIN QUERY PLAN SELECT * FROM library WHERE profile_id=1 AND "
                            "appid=3000000"
                        )
                    ],
                    "page": [
                        r["detail"]
                        for r in c.execute(
                            "EXPLAIN QUERY PLAN SELECT * FROM library WHERE profile_id=1 ORDER "
                            "BY appid LIMIT 50"
                        )
                    ],
                }
            with server(db) as (process, opener):
                baseline = rss(process.pid)
                for user, (token, csrf) in enumerate(users):
                    routes = {
                        "grid": "/library?profile=1",
                        "table": "/library?profile=1&view=table",
                        "search": "/library?profile=1&q=Synthetic+game+00",
                        "combined_filters": (
                            "/library?profile=1&native_linux=yes&genre=Strategy"
                            "&reviews=positive&community=context"
                        ),
                        "sort": "/library?profile=1&sort=reviews&view=table",
                        "detail": "/library/3000000?profile=1",
                        "overview": "/?profile=1",
                        "profile_switch": "/library?profile=2&view=table",
                    }
                    for name, path in routes.items():
                        request = Request(
                            ORIGIN + path,
                            headers={"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf},
                        )

                        def get(request=request):
                            start = time.perf_counter()
                            with opener.open(request, timeout=10) as response:
                                body = response.read()
                                assert response.status == 200 and b"SteamCompass" in body
                            return (time.perf_counter() - start) * 1000

                        cold = get()
                        timings = [get() for _ in range(30)]
                        cases.append(
                            {
                                "games_per_profile": size,
                                "user": user + 1,
                                "case": name,
                                "requests": 30,
                                "cold_ms": round(cold, 2),
                                "warm_p50_ms": round(statistics.median(timings), 2),
                                "warm_p95_ms": round(sorted(timings)[28], 2),
                                "server_memory_mib": rss(process.pid),
                                "baseline_memory_mib": baseline,
                            }
                        )
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        running = pool.submit(import_archive, archive, cache_path(db.path), pinned)
                        request = Request(
                            ORIGIN + "/library?profile=1&view=table",
                            headers={"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf},
                        )
                        timings = [get(request) for _ in range(30)]
                        running.result()
                        cases.append(
                            {
                                "games_per_profile": size,
                                "user": user + 1,
                                "case": "concurrent_import",
                                "requests": 30,
                                "warm_p50_ms": round(statistics.median(timings), 2),
                                "warm_p95_ms": round(sorted(timings)[28], 2),
                                "server_memory_mib": rss(process.pid),
                            }
                        )
    report = {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "os": platform.system(),
        "architecture": platform.machine(),
        "logical_cpus": os.cpu_count(),
        "memory_class_gib": round(
            os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024**3, 1
        ),
        "driver_baseline_memory_mib": driver_baseline,
        "rss_method": "Linux /proc VmRSS and VmHWM, avoiding inherited pre-exec ru_maxrss",
        "driver_peak_rss_mib": rss(os.getpid())["VmHWM"],
        "method": (
            "Complete authenticated HTTP; fresh TCP, guarded loopback server; "
            "2 users, 2 overlapping profiles; 30 warm requests/case. OS caches warm. "
            "Core import is generated normalized SQL insertion, not real provider acquisition."
        ),
        "imports": imports,
        "query_plans": plans,
        "cases": cases,
        "performance_assertions_in_ci": False,
        "actual_archive_qualification": "Separate ledger; authored synthetic data only",
    }
    out = PROJECT / "docs/phase-2b-final-evidence/performance.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "cases": len(cases),
                "worst_p95_ms": max(r["warm_p95_ms"] for r in cases),
                "driver_baseline_memory_mib": driver_baseline,
                "rss_method": "Linux /proc VmRSS and VmHWM, avoiding inherited pre-exec ru_maxrss",
                "driver_peak_rss_mib": report["driver_peak_rss_mib"],
                "imports": imports,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
