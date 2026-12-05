"""Current affected 5k/10k HTTP workflows and recovery; entirely authored local data."""

import json
import os
import platform
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request

from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.recovery import backup, restore, verify
from tools.measure_overview import ORIGIN, PROJECT, rss, server
from tools.measure_phase3 import populate, summary


def main():
    report = {
        "scope": "authored HTTP and isolated restore; no actual provider or deployment",
        "python": platform.python_version(),
        "cases": [],
        "recovery": [],
        "budgets": {"warm_p95_ms": 500, "core_peak_mib": 512},
        "external_requests": 0,
    }
    with TemporaryDirectory(prefix="sc-phase5-measure-") as temp:
        root = Path(temp)
        for size in (5000, 10000):
            private = root / str(size)
            private.mkdir(mode=0o700)
            copies = root / (str(size) + "-copies")
            copies.mkdir(mode=0o700)
            db = Database(private / "app.sqlite3")
            password = secrets.token_urlsafe(32) + " invented"
            seed(db, password)
            populate(db, size, 100, time.time())
            auth = Auth(db)
            token, csrf = auth.login("explorer", password, "invented-admin")
            auth.activate(auth.invite(token, "reader", "standard"), password, "invented-activate")
            auth.assign(token, 2, 1, True)
            auth.assign(token, 2, 2, True)
            users = [
                auth.login(name, password, "invented-" + name) for name in ("explorer", "reader")
            ]
            with server(db) as (process, opener):

                def request(path, user=0, values=None, users=users, opener=opener):
                    token, csrf = users[user]
                    headers = {"Cookie": f"sc_session={token}; sc_csrf={csrf}"}
                    body = None
                    if values is not None:
                        body = urlencode({"csrf": csrf, **values}).encode()
                        headers.update(
                            {"Origin": ORIGIN, "Content-Type": "application/x-www-form-urlencoded"}
                        )
                    start = time.perf_counter()
                    with opener.open(
                        Request(ORIGIN + path, data=body, headers=headers), timeout=20
                    ) as response:
                        assert response.status == 200
                        response.read()
                    return (time.perf_counter() - start) * 1000

                for user in (0, 1):
                    for name, path, values in (
                        ("settings", "/settings?profile=1", None),
                        ("privacy", "/privacy?profile=1", None),
                        ("library", "/library?profile=1", None),
                        ("export_json", "/privacy/export", {"profile": "1", "format": "json"}),
                        ("export_csv", "/privacy/export", {"profile": "1", "format": "csv"}),
                    ):
                        cold = request(path, user, values)
                        warm = [request(path, user, values) for _ in range(30)]
                        report["cases"].append(
                            {
                                "size": size,
                                "user": user + 1,
                                "case": name,
                                "cold_ms": round(cold, 2),
                                **summary(warm),
                                "server_memory_mib": rss(process.pid),
                            }
                        )
                # Measure browse while the online backup actually executes, separately.
                with ThreadPoolExecutor(max_workers=1) as pool:
                    started = time.perf_counter()
                    work = pool.submit(backup, db, copies)
                    concurrent = [request("/library?profile=1") for _ in range(30)]
                    bundle = work.result()
                    backup_seconds = time.perf_counter() - started
                # Separate duration without the concurrent browse loop's runtime.
                started = time.perf_counter()
                bundle = backup(db, copies)
                measured_backup = time.perf_counter() - started
                target_dir = root / (str(size) + "-fresh")
                target_dir.mkdir(mode=0o700)
                target = Database(target_dir / "app.sqlite3")
                started = time.perf_counter()
                restore(target, bundle, copies)
                restored_seconds = time.perf_counter() - started
                with target.transaction() as c:
                    assert (
                        c.execute("SELECT count(*) FROM library WHERE profile_id=1").fetchone()[0]
                        == size
                    )
                    assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1
                    assert not c.execute("SELECT 1 FROM sessions").fetchone()
                manifest = verify(bundle)
                report["recovery"].append(
                    {
                        "size": size,
                        "backup_seconds": round(measured_backup, 4),
                        "backup_with_browse_window_seconds": round(backup_seconds, 4),
                        "fresh_restore_seconds": round(restored_seconds, 4),
                        "database_bytes": db.path.stat().st_size,
                        "snapshot_bytes": manifest["size"],
                        "session_invalidation": True,
                        "maintenance_hold": True,
                        "concurrent_browse": summary(concurrent),
                        "server_memory_mib": rss(process.pid),
                    }
                )
    assert all(
        c["warm_p95_ms"] <= 500 and c["server_memory_mib"]["VmHWM"] <= 512 for c in report["cases"]
    )
    assert all(r["concurrent_browse"]["warm_p95_ms"] <= 500 for r in report["recovery"])
    output = Path(os.environ.get("SC_PHASE5_EVIDENCE_DIR", PROJECT / "docs/phase-5-evidence"))
    output.mkdir(exist_ok=True)
    (output / "resources-phase5.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
