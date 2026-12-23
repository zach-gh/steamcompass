"""In-process synthetic Discover measurements with overlapping local libraries."""

import json
import secrets
import time
import tracemalloc
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.recommendations import Query, Recommendations
from steamcompass.repository import Store
from tools.measure_phase3 import populate, summary


def run(size):
    with TemporaryDirectory(prefix="sc-discover-") as root:
        db = Database(Path(root) / "discover.sqlite3")
        password = secrets.token_urlsafe(32) + " synthetic"
        seed(db, password)
        populate(db, size, 0, time.time())
        auth = Auth(db)
        token, _ = auth.login("explorer", password, "synthetic")
        ranker = Recommendations(Store(db), auth)
        with db.transaction(write=True) as c:
            c.execute(
                "INSERT INTO snapshots VALUES('s',2,'manual:v1','manual',?,'complete','t',?)",
                (time.time(), size),
            )
            c.execute(
                "INSERT INTO memberships SELECT 2,appid,'manual:v1','local',?,'s',0 "
                "FROM library WHERE profile_id=2",
                (time.time(),),
            )
            c.execute(
                "INSERT INTO backlog(profile_id,appid,status,priority,excluded,session_minutes,"
                "revision,changed) SELECT 2,appid,CASE WHEN appid%5=0 THEN 'in-progress' "
                "ELSE 'unstarted' END,appid%4,0,20,1,? FROM library WHERE profile_id=2",
                (time.time(),),
            )

        def measure(filters):
            def request():
                start = time.perf_counter()
                result = ranker.browse(token, "2", filters, pick=True)
                return (time.perf_counter() - start) * 1000, result

            cold, result = request()
            timings = [request()[0] for _ in range(20)]
            tracemalloc.start()
            request()
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            return {
                "cold_ms": round(cold, 2),
                **summary(timings),
                "peak_python_bytes": peak,
                "count": result["count"],
                "picked": result["picked"] is not None,
            }

        q = Query(uncertainty="explore", unknown_type=True, session=30)
        result = {"size": size, "full": measure(q)}
        if size > 20000:
            assert result["full"]["count"] is None and not result["full"]["picked"]
            for number, count in enumerate((20000, 20000, 10000), 1):
                group = measure(replace(q, group=number))
                assert group["count"] == count and group["picked"]
                result[f"group_{number}"] = group
            narrowed = measure(replace(q, status="in-progress"))
            assert narrowed["count"] == size // 5 and narrowed["picked"]
            result["filtered"] = narrowed
        else:
            assert result["full"]["count"] == size and result["full"]["picked"]
        return result


if __name__ == "__main__":
    for size in (10000, 20000, 50000):
        print(json.dumps(run(size)), flush=True)
