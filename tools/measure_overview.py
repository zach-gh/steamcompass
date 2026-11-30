"""Complete authenticated loopback HTTP Overview measurements; synthetic records only."""

import json
import os
import platform
import secrets
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, Request, build_opener

from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.design_demo import seed

PROJECT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:18182"


@contextmanager
def server(database):
    process = subprocess.Popen(
        [
            sys.executable,
            str(PROJECT / "tools/browser_server.py"),
            str(database.path),
            "--normal",
            "--port",
            "18182",
        ],
        env={**os.environ, "PYTHONPATH": str(PROJECT / "tests/network_guard")},
    )
    opener = build_opener(ProxyHandler({}))
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Measurement server exited")
            try:
                with opener.open(ORIGIN + "/health", timeout=0.2) as response:
                    assert response.status == 200
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("Measurement startup timed out")
        yield process, opener
    finally:
        process.terminate()
        process.wait(timeout=10)


def rss(pid):
    status = Path(f"/proc/{pid}/status").read_text()
    return {
        name: round(
            int(
                next(line.split()[1] for line in status.splitlines() if line.startswith(name + ":"))
            )
            / 1024,
            2,
        )
        for name in ("VmRSS", "VmHWM")
    }


def main():
    results = []
    with TemporaryDirectory(prefix="sc-overview-measure-") as directory:
        for size in (5000, 10000):
            db = Database(Path(directory) / f"synthetic-{size}.sqlite3")
            secret = secrets.token_urlsafe(32) + " synthetic"
            seed(db, secret)
            with db.transaction(write=True) as c:
                c.executemany(
                    "INSERT INTO games VALUES(?,NULL,NULL,'identity',"
                    "'1970-01-01T00:00:00+00:00') ON CONFLICT DO NOTHING",
                    [(3000000 + i,) for i in range(size)],
                )
                for pid in (1, 2):
                    c.executemany(
                        "INSERT INTO library(profile_id,appid,total_minutes,recent_minutes,source,"
                        "observed_at,snapshot_reference) VALUES(?,?,?,?,'manual',"
                        "'2026-11-30T12:00:00+00:00','synthetic-measurement') "
                        "ON CONFLICT(profile_id,appid) DO UPDATE SET "
                        "total_minutes=excluded.total_minutes,recent_minutes=excluded.recent_minutes",
                        [
                            (
                                pid,
                                3000000 + i,
                                None if i % 5 == 0 else i,
                                15 if i % 7 == 0 else None,
                            )
                            for i in range(size)
                        ],
                    )
            auth = Auth(db)
            admin = auth.login("explorer", secret, "measurement-admin")[0]
            auth.activate(auth.invite(admin, "reader", "standard"), secret, "activation")
            auth.assign(admin, 2, 1, True)
            auth.assign(admin, 2, 2, True)
            token, csrf = auth.login("reader", secret, "measurement-reader")
            with server(db) as (process, opener):
                for pid in (1, 2):
                    request = Request(
                        ORIGIN + f"/?profile={pid}",
                        headers={"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf},
                    )

                    def get(request=request, size=size):
                        start = time.perf_counter()
                        with opener.open(request, timeout=5) as response:
                            content = response.read()
                            assert response.status == 200 and str(size).encode() in content
                            assert (
                                b"Your library, in sight." in content
                                and b"SYNTHETIC DEMO" not in content
                            )
                        return (time.perf_counter() - start) * 1000

                    cold = get()
                    timings = [get() for _ in range(30)]
                    results.append(
                        {
                            "games_per_profile": size,
                            "profiles": 2,
                            "selected_profile": pid,
                            "requests": 30,
                            "cold_ms": round(cold, 2),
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
        "method": "actual loopback HTTP; full authentication, SQL, Jinja render, response "
        "headers/body; fresh TCP per request; no remote provider/artwork",
        "cases": results,
        "performance_assertions_in_ci": False,
    }
    output = PROJECT / "docs/phase-2a-evidence/overview-performance.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
