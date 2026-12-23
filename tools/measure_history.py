"""Exercise bounded downloads after frequent large, immutable synthetic snapshots."""

import gzip
import json
import os
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.records import ValidationError
from steamcompass.repository import Store
from steamcompass.stewardship import Stewardship
from tests.engine_support import Clock
from tools.measure_overview import rss
from tools.measure_sustained import FIRST, batch


def run():
    with TemporaryDirectory(prefix="sc-history-") as root:
        clock = Clock()
        secret = secrets.token_urlsafe(32) + " synthetic"
        db = Database(Path(root) / "demo.sqlite3")
        seed(db, secret)
        store, auth = Store(db), Auth(db, clock)
        batch(store, 2, 10000, clock)
        with db.transaction(write=True) as c:
            # Keep the original import. Add 50 equivalent full historical memberships.
            for i in range(50):
                reference = f"synthetic-{i:022}"
                c.execute(
                    "INSERT INTO snapshots VALUES(?,2,'owned','synthetic',?,'complete',?,10000)",
                    (reference, clock() - i * 86400, reference),
                )
                c.execute(
                    "INSERT INTO snapshot_items SELECT ?,appid FROM library WHERE profile_id=2",
                    (reference,),
                )
        token = auth.login("explorer", secret, "fixture")[0]
        service = Stewardship(store, auth)
        try:
            service.export(token, 2, "json.gz")
        except ValidationError as exc:
            assert "row limit" in str(exc)
        else:
            raise AssertionError("expected refusal")
        plan, count = service.parts(token, 2)
        assert count == 3
        result = []
        ids = set()
        seen = set()
        for part in range(count + 1):
            start = time.monotonic()
            data = service.export(token, 2, "json.gz", plan=plan, part=part)
            elapsed = round(time.monotonic() - start, 2)
            record = json.loads(gzip.decompress(data))
            assert record["history_set"] == plan and record["part"] == part
            if part == 0:
                assert len(record["records"]["library"]) == 10000
                ids = {r["id"] for r in record["records"]["snapshots"]}
                assert len(ids) == 51
            else:
                items = record["records"]["snapshot_items"]
                assert len(items) == 10000 * len(record["snapshot_ids"])
                for i, key in enumerate(record["snapshot_ids"]):
                    assert key in ids and key not in seen
                    seen.add(key)
                    for j in range(10000):
                        assert items[i * 10000 + j] == {"snapshot_id": key, "appid": FIRST + j}
                del items
            result.append(
                dict(
                    part=part,
                    bytes=len(data),
                    seconds=elapsed,
                    rows=sum(map(len, record["records"].values())),
                )
            )
            del record
        assert seen == ids
        return dict(parts=result, including_decode_mib=rss(os.getpid()))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    print(json.dumps(run(), indent=2))
