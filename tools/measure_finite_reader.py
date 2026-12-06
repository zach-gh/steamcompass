"""Authored indexed/HTTP measurements using the reviewed population, summary and RSS harness."""

import gzip
import hashlib
import json
import os
import platform
import socket
import tarfile
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn

from steamcompass.config import Settings
from steamcompass.devices import Devices
from steamcompass.proton_cache import DBCL, ODBL, Source, disposable_area
from steamcompass.qualification_reader import _open_reader
from steamcompass.recommendations import Query, Recommendations
from steamcompass.repository import Store
from steamcompass.restricted_outcomes import METHOD, build_restricted
from steamcompass.web import create_app
from tools.finite_cache_reader import application_fixture
from tools.measure_overview import ORIGIN, rss
from tools.measure_phase3 import populate, summary
from tools.phase2b_support import metadata
from tools.qualification_runtime import attest, digest
from tools.restricted_fixture import NOW, record


@contextmanager
def live(app):
    # Pass the host-owned capability directly; ordinary CLI/config cannot reconstruct it.
    sock = socket.socket()
    sock.bind(("127.0.0.1", 18182))
    sock.listen(128)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=18182,
        log_level="critical",
        access_log=False,
        loop="asyncio",
        http="h11",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
    thread.start()
    try:
        start = time.monotonic()
        while not server.started:
            if not thread.is_alive() or time.monotonic() - start > 10:
                raise RuntimeError("finite fixture server failed")
            time.sleep(0.02)
        yield build_opener(ProxyHandler({}))
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        sock.close()
        if thread.is_alive():
            raise RuntimeError("finite fixture server did not close")


def authored(directory):
    member = directory / "authored.json"
    with member.open("w") as f:
        f.write("[")
        for j in range(60000):
            if j:
                f.write(",")
            json.dump(record(j, apps=10000), f, separators=(",", ":"))
        f.write("]")
    size = member.stat().st_size
    archive = directory / "authored.tar.gz"
    with (
        archive.open("wb") as raw,
        gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped,
        tarfile.open(fileobj=zipped, mode="w|", format=tarfile.USTAR_FORMAT) as tar,
    ):
        info = tarfile.TarInfo("reports_piiremoved.json")
        info.size = size
        with member.open("rb") as f:
            tar.addfile(info, f)
    member.unlink()
    return archive, Source(
        "authored:finite-reader-performance", digest(archive), "reports_piiremoved.json", size
    )


def main():
    runtime = attest(clean=False)
    with TemporaryDirectory(prefix="sc-finite-reader-measure-") as t:
        root = Path(t)
        archive, source = authored(root)
        with disposable_area() as area:
            build_restricted(archive, area, source, now=NOW)
            generation = area.path / "licensed-cache"
            generation.chmod(0o700)
            receipt = {
                "source": asdict(source),
                "recipient": {
                    "database_license": ODBL,
                    "contents_license": DBCL,
                    "method_url": METHOD,
                    "free_source_and_method_access": True,
                    "attribution_visible": True,
                    "no_extra_restrictions": True,
                    "recipient_process_reviewed": True,
                },
                "selection_enabled": False,
                "schema": 5,
                "reproduction_commit": "1" * 40,
                "method_access": (
                    "Public complete transformation/source method; "
                    "no private approval needed for recipient reproduction"
                ),
                "verified": True,
            }
            (generation / "receipt.json").write_text(json.dumps(receipt))
            dbfile = generation / "reports.sqlite3"
            binding = {
                "source": asdict(source),
                "build_commit": "1" * 40,
                "database_bytes": dbfile.stat().st_size,
                "database_sha256": digest(dbfile),
                "receipt_sha256": digest(generation / "receipt.json"),
            }
            import sqlite3

            with sqlite3.connect(dbfile.as_uri() + "?mode=ro", uri=True) as c:
                binding["manifest_sha256"] = hashlib.sha256(
                    c.execute("SELECT value FROM manifest").fetchone()[0].encode()
                ).hexdigest()
            for p in generation.iterdir():
                p.chmod(0o400)
            db, auth, token, csrf, did = application_fixture(root / "application", [3000000])
            populate(db, 10000, 0, time.time())
            metadata(db, 10000)
            devices = Devices(Store(db), auth)
            contexts = []
            for gpu in ("amd", "intel", "nvidia"):
                for variant in ("official", "experimental", "ge", "older", "native"):
                    spec = {
                        "os": "linux",
                        "gpu": gpu,
                        "execution": "native" if variant == "native" else "proton",
                    }
                    if variant != "native":
                        spec["variant"] = variant
                    if variant == "older":
                        spec["proton_version"] = "9.0-1"
                    contexts.append(
                        (
                            gpu,
                            variant,
                            devices.put(
                                token, 1, "Invented " + gpu + " " + variant, "linux-desktop", spec
                            ),
                        )
                    )
            contexts.append(
                (
                    "amd",
                    "streaming-host-official",
                    devices.put(token, 1, "Invented stream", "streaming", {}, contexts[0][2]),
                )
            )
            before = {p.name: digest(p) for p in generation.iterdir()}
            with _open_reader(
                generation,
                binding,
                db.path,
                guard=runtime.unchanged,
                permission=lambda: None,
                seconds=600,
                max_reads=1024,
                max_requests=512,
            ) as reader:
                service = Recommendations(Store(db, _qualification=reader), auth)
                http = []
                direct = []
                with live(
                    create_app(Settings(database_path=db.path, port=18182), _qualification=reader)
                ) as opener:
                    for gpu, variant, device in contexts:
                        start = time.perf_counter()
                        population = service.browse(token, "1", Query(device=device, retained=True))
                        direct.append(
                            {
                                "gpu": gpu,
                                "variant": variant,
                                "eligible": population["count"],
                                "full_rank_ms": round((time.perf_counter() - start) * 1000, 2),
                            }
                        )
                        route = (
                            f"/discover?profile=1&device={device}"
                            "&retained=yes&uncertainty=explore&pick=yes"
                        )
                        timings = []
                        for _ in range(31):
                            start = time.perf_counter()
                            with opener.open(
                                Request(
                                    ORIGIN + route,
                                    headers={"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf},
                                ),
                                timeout=10,
                            ) as r:
                                if (
                                    r.status != 200
                                    or b"Licensed community evidence" not in r.read()
                                ):
                                    raise RuntimeError("finite fixture response failed")
                            timings.append((time.perf_counter() - start) * 1000)
                        http.append(
                            {
                                "gpu": gpu,
                                "variant": variant,
                                "cold_ms": round(timings[0], 2),
                                **summary(timings[1:]),
                            }
                        )
                    memory = rss(os.getpid())
                with db.transaction() as c:
                    reader.attach(c, db.path)
                    plan = [
                        r[3]
                        for r in c.execute(
                            "EXPLAIN QUERY PLAN SELECT sum(n) FROM report_cache.observations "
                            "WHERE os='linux' AND gpu='amd' AND execution='proton' "
                            "AND variant='official'"
                        )
                    ]
                    assert any("contextual" in s for s in plan)
            assert before == {p.name: digest(p) for p in generation.iterdir()}
            passed = max(x["warm_p95_ms"] for x in http) < 500 and memory["VmHWM"] < 512
            result = {
                "python": platform.python_version(),
                "authored_only": True,
                "actual_G1_accessed": False,
                "records": 60000,
                "library": 10000,
                "http": http,
                "direct_rank": direct,
                "process_memory_mib": memory,
                "query_plan": plan,
                "source_hashes_unchanged": True,
                "runtime_identity_guard": True,
                "http_p95_under_500ms": max(x["warm_p95_ms"] for x in http) < 500,
                "core_memory_under_512mib": memory["VmHWM"] < 512,
                "passed": passed,
            }
            out = Path("docs/phase-5-finite-reader-nc1-results/performance.json")
            out.write_text(json.dumps(result, indent=2) + "\n")
            print(
                json.dumps(
                    {
                        "passed": passed,
                        "max_http_p95_ms": max(x["warm_p95_ms"] for x in http),
                        "memory_mib": memory,
                    }
                )
            )
            if not passed:
                raise SystemExit(2)


if __name__ == "__main__":
    main()
