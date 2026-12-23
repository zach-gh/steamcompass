"""Synthetic in-process browser file protocol and overlapping library measurements."""

import base64
import gzip
import json
import os
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from steamcompass.auth import Auth
from steamcompass.backlog import Backlog, personal
from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.records import ValidationError
from steamcompass.repository import Store
from steamcompass.stewardship import Stewardship
from steamcompass.web import create_app
from tools.measure_overview import rss
from tools.measure_phase3 import summary

ORIGIN = "http://127.0.0.1:8000"


def step(client, pid, intent, **fields):
    response = client.post(
        f"/library/import/file?profile={pid}",
        headers={"origin": ORIGIN},
        data=dict(csrf=client.cookies["sc_csrf"], intent=intent, **fields),
        follow_redirects=False,
    )
    assert response.status_code == 200, (response.status_code, intent)
    return response.json()


def preview(client, pid, body, fmt="csv"):
    data = step(client, pid, "begin", format=fmt, size=len(body))
    key, chunk = data["draft"], data["chunk"]
    for position in range(0, len(body), chunk):
        part = base64.urlsafe_b64encode(body[position : position + chunk]).decode()
        step(client, pid, "append", draft=key, offset=position, data=part)
    return key, step(client, pid, "preview", draft=key)


def run(size):
    result = {"games_per_profile": size, "batches": []}
    with TemporaryDirectory(prefix="steamcompass-offline-") as root:
        db = Database(Path(root) / "demo.sqlite3")
        password = secrets.token_urlsafe(32) + " synthetic"
        seed(db, password)
        store, auth = Store(db), Auth(db)
        token, csrf = auth.login("explorer", password, "synthetic")
        auth.activate(auth.invite(token, "reader", "standard"), password, "synthetic")
        auth.assign(token, 2, 2, True)
        reader = auth.login("reader", password, "synthetic")[0]
        with TestClient(create_app(Settings(database_path=db.path)), base_url=ORIGIN) as client:
            client.cookies.set("sc_session", token)
            client.cookies.set("sc_csrf", csrf)
            for pid, phase in ((2, "initial"), (1, "overlap"), (2, "repeat"), (2, "updated")):
                started = time.perf_counter()
                totals = {"seconds": 0.0, "added": 0, "updated": 0, "unchanged": 0}
                for start in range(0, size, 10000):
                    body = (
                        "schema_version,appid,name,total_minutes\n"
                        + "".join(
                            f"1,{4100000 + i},Synthetic {pid} edition {i},"
                            f"{i + int(phase == 'updated' and i % 10 == 0)}\n"
                            for i in range(start, min(size, start + 10000))
                        )
                    ).encode()
                    key, review = preview(client, pid, body)
                    assert not review["issues"] and not review["counts"]["conflicts"]
                    counts = review["counts"]
                    for kind in ("added", "updated", "unchanged"):
                        totals[kind] += counts[kind]
                    if counts["added"] + counts["updated"]:
                        reply = step(
                            client, pid, "commit", draft=key, confirm="yes", resolve="keep"
                        )
                        assert reply["processed"] == counts["added"] + counts["updated"]
                totals["seconds"] = round(time.perf_counter() - started, 3)
                assert totals[
                    {"repeat": "unchanged", "updated": "updated"}.get(phase, "added")
                ] == (size // 10 if phase == "updated" else size)
                result["batches"].append({"action": phase, **totals})
                if phase == "initial":
                    Backlog(store, auth).edit(
                        reader,
                        2,
                        4100000,
                        0,
                        {
                            "tags": ["cozy"],
                            "note": "Synthetic",
                            "status": "in-progress",
                            "excluded": True,
                        },
                    )
            with db.transaction() as c:
                assert [
                    r[0]
                    for r in c.execute(
                        "SELECT count(*) FROM library GROUP BY profile_id ORDER BY profile_id"
                    )
                ] == [size + 12, size]
                assert [
                    tuple(r)
                    for r in c.execute(
                        "SELECT name,total_minutes FROM profile_games JOIN library "
                        "USING(profile_id,appid) "
                        "WHERE appid=4100000 ORDER BY profile_id"
                    )
                ] == [("Synthetic 1 edition 0", 0), ("Synthetic 2 edition 0", 1)]
                edit = personal(c, 2, 4100000)
                assert edit["note"] == "Synthetic" and edit["tags"] == ["cozy"] and edit["excluded"]
                assert (
                    edit["status"] == "in-progress"
                    and not c.execute("PRAGMA foreign_key_check").fetchall()
                )
                assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            result["requests"] = {}
            for name, path in (
                ("library", "/library?profile=2"),
                ("search", "/library?profile=2&q=4100000"),
                ("filtered", "/library?profile=2&status=in-progress"),
                ("detail", "/library/4100000?profile=2"),
            ):

                def measure(url=path):
                    begin = time.perf_counter()
                    response = client.get(url)
                    assert response.status_code == 200 and "Synthetic 2 edition 0" in response.text
                    assert "Synthetic 1 edition" not in response.text
                    return (time.perf_counter() - begin) * 1000

                result["requests"][name] = {
                    "cold_ms": round(measure(), 2),
                    **summary([measure() for _ in range(30)]),
                }
            result["core_memory_mib"] = rss(os.getpid())
            try:
                result["personal_export_bytes"] = len(
                    Stewardship(store, auth).export(reader, 2, "json")
                )
            except ValidationError:
                result["personal_export_bytes"] = "refused at export budget"
            compressed = Stewardship(store, auth).export(reader, 2, "json.gz")
            result["compressed_bytes"] = len(compressed)
            result["post_export_memory_mib"] = rss(os.getpid())
            # Verification below runs as a consumer, outside the server memory measurement.
            document = json.loads(gzip.decompress(compressed))
            datasets = document["records"]
            lengths = {table: len(data) for table, data in datasets.items()}
            assert lengths["library"] == lengths["profile_games"] == lengths["memberships"] == size
            assert lengths["snapshot_items"] == size + size // 10
            assert all(
                row.get("profile_id", 2) == 2 for table in datasets.values() for row in table
            )
            assert not any(
                "Synthetic 1 edition" in row["name"] for row in datasets["profile_games"]
            )
            result["export_counts"] = {k: v for k, v in lengths.items() if v}
            result["database_bytes"] = db.path.stat().st_size
    return result


if __name__ == "__main__":
    import sys

    print(json.dumps(run(int(sys.argv[1])), indent=2))
