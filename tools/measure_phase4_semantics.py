"""Bounded authored v3 projection/ranker performance, no network or real data."""

import json
import os
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from steamcompass.auth import Auth
from steamcompass.community import cache_path
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.devices import Devices
from steamcompass.proton_outcomes import Answer, SyntheticObservation, build_synthetic
from steamcompass.recommendations import Query, Recommendations
from steamcompass.repository import Store
from tools.measure_phase3 import populate, summary
from tools.phase2b_support import metadata


def main():
    with TemporaryDirectory(prefix="sc-v3-measure-") as temp:
        db = Database(Path(temp) / "synthetic.sqlite3")
        password = secrets.token_urlsafe(32) + " synthetic"
        seed(db, password)
        populate(db, 10000, 1000, time.time())
        metadata(db, 10000)
        auth, store = Auth(db), Store(db)
        token, _ = auth.login("explorer", password, "synthetic")
        did = Devices(store, auth).put(
            token,
            1,
            "Invented v3 host",
            "linux-desktop",
            {
                "os": "linux",
                "gpu": "amd",
                "execution": "proton",
                "variant": "official",
            },
        )
        now = int(time.time())
        records = [
            SyntheticObservation(
                3000000 + i // 3,
                now - 100 + i % 3,
                install=Answer.YES,
                menu=Answer.YES,
                start=Answer.YES,
                configured=Answer.YES,
            )
            for i in range(9999)
        ]
        records.append(SyntheticObservation(3009999, now - 100))
        start = time.perf_counter()
        build_synthetic(records, cache_path(db.path))
        build_seconds = time.perf_counter() - start
        service = Recommendations(store, auth)
        timings = []
        for _ in range(31):
            start = time.perf_counter()
            result = service.browse(token, "1", Query(device=did, retained=True))
            timings.append((time.perf_counter() - start) * 1000)
        assert result["count"] > 0
        report = {
            "library": 10000,
            "authored_occurrences": len(records),
            "candidate_count": result["count"],
            "cold_ms": round(timings[0], 2),
            "warm": summary(timings[1:]),
            "build_seconds": round(build_seconds, 3),
            "derivative_bytes": (cache_path(db.path) / "reports.sqlite3").stat().st_size,
            "scope": "Full authorized ranker/v3 projection; 10k fixture ceiling; no providers",
        }
        assert max(timings) < 2000
        output = (
            Path(__file__).resolve().parents[1]
            / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-4-semantic-evidence")
            / "v3-performance.json"
        )
        output.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report))


if __name__ == "__main__":
    main()
