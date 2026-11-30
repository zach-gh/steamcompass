"""Repeatable database-only measurements; no timing assertions or private host details.

Run: uv run --no-sync python -m tests.measure_database
"""

import json
import platform
import resource
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

from steamcompass.database import Database
from tests.synthetic import games, library, provision


def measure(size):
    with tempfile.TemporaryDirectory() as directory:
        database = Database(Path(directory) / "synthetic.sqlite3")
        database.initialize()
        store, host, _, profiles, actors = provision(database)
        first, second = [store.personal(actor) for actor in actors[1:]]
        p1, p2 = [profile.id for profile in profiles[:2]]
        start = time.perf_counter()
        host.put_games(games(size))
        shared = time.perf_counter() - start
        start = time.perf_counter()
        first.put_library(p1, library(size, 1))
        second.put_library(p2, library(size, 2))
        private = time.perf_counter() - start
        first.annotate(p1, 1, "synthetic local annotation")
        start = time.perf_counter()
        host.put_games(games(size))
        first.put_library(p1, library(size, 1))
        second.put_library(p2, library(size, 2))
        repeated = time.perf_counter() - start
        assert first.count(p1) == second.count(p2) == size
        assert first.library(p1)[0].note == "synthetic local annotation"
        assert second.library(p2)[0].note is None
        # Every sample includes a fresh connection, schema/scope checks and 50 results.
        samples = []
        for _ in range(30):
            start = time.perf_counter()
            assert len(first.library(p1, after_appid=size // 2, limit=50)) == 50
            samples.append((time.perf_counter() - start) * 1000)
        with database.transaction() as connection:
            assert connection.execute("SELECT count(*) FROM games").fetchone()[0] == size
            assert connection.execute("SELECT count(*) FROM library").fetchone()[0] == size * 2
            assert not connection.execute("PRAGMA foreign_key_check").fetchall()
            plan = connection.execute(
                "EXPLAIN QUERY PLAN SELECT * FROM library WHERE profile_id=? AND appid>? "
                "ORDER BY appid LIMIT 50",
                (p1, size // 2),
            ).fetchall()
        return {
            "shared_games": size,
            "ownership_rows": size * 2,
            "shared_write_seconds": round(shared, 4),
            "two_profile_write_seconds": round(private, 4),
            "repeat_all_seconds": round(repeated, 4),
            "warm_query_samples": len(samples),
            "warm_query_p50_ms": round(statistics.median(samples), 3),
            "warm_query_p95_ms": round(sorted(samples)[28], 3),
            "indexed_query": any("INDEX" in row[3] for row in plan),
        }


if __name__ == "__main__":
    result = {
        "environment": {
            "os": "Linux",
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
        },
        "measurements": [measure(5000), measure(10000)],
        "peak_process_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2),
    }
    print(json.dumps(result, indent=2))
