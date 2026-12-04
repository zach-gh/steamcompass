"""Application HTTP/ranker preflight over a full authored normalized derivative."""

import os
import secrets
import time
from urllib.request import Request

from steamcompass.auth import Auth
from steamcompass.community import cache_path
from steamcompass.compatibility_alerts import CompatibilityAlerts
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.devices import Devices, execution, get_device, stamp
from steamcompass.recommendations import Query, Recommendations
from steamcompass.repository import Store
from tools.measure_overview import ORIGIN, rss, server
from tools.measure_phase3 import populate, summary
from tools.phase2b_support import metadata


def application_preflight(area, connection, manifest, report):
    if manifest["synthetic"] is not True:
        raise RuntimeError("Application preflight requires an authored derivative")
    db = Database(area.path / "application.sqlite3")
    password = secrets.token_urlsafe(32) + " synthetic"
    seed(db, password)
    populate(db, 10000, 1000, time.time())
    metadata(db, 10000)
    target = cache_path(db.path)
    target.mkdir(mode=0o700)
    os.link(area.path / "licensed-cache/reports.sqlite3", target / "reports.sqlite3")
    auth, store = Auth(db), Store(db)
    token, csrf = auth.login("explorer", password, "synthetic")
    devices = Devices(store, auth)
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
            did = devices.put(token, 1, "Invented " + gpu + " " + variant, "linux-desktop", spec)
            contexts.append((gpu, variant, did))
    stream = devices.put(token, 1, "Invented streaming client", "streaming", {}, contexts[0][2])
    contexts.append(("amd", "streaming-host-official", stream))
    handheld = devices.put(
        token, 1, "Unqualified handheld", "handheld", {"os": "linux", "gpu": "amd"}
    )
    service = Recommendations(store, auth)
    assert service.browse(token, "1", Query(device=handheld, retained=True))["count"] == 0
    assert service.browse(token, "2", Query(retained=True))["count"] == 0
    http, direct = [], []
    with server(db) as (process, opener):
        headers = {"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf}
        for gpu, variant, did in contexts:
            start = time.perf_counter()
            population = service.browse(token, "1", Query(device=did, retained=True))
            direct.append(
                {
                    "gpu": gpu,
                    "variant": variant,
                    "eligible": population["count"],
                    "full_rank_ms": round((time.perf_counter() - start) * 1000, 2),
                }
            )
            route = f"/discover?profile=1&device={did}&retained=yes&uncertainty=explore&pick=yes"
            samples = []
            for _ in range(31):
                start = time.perf_counter()
                with opener.open(Request(ORIGIN + route, headers=headers), timeout=10) as response:
                    assert response.status == 200 and b"SteamCompass" in response.read()
                samples.append((time.perf_counter() - start) * 1000)
            http.append(
                {
                    "gpu": gpu,
                    "variant": variant,
                    "cold_ms": round(samples[0], 2),
                    **summary(samples[1:]),
                }
            )
        server_memory = rss(process.pid)
        assert server_memory["VmHWM"] < 512
    assert max(row["warm_p95_ms"] for row in http) < 500
    rules = CompatibilityAlerts(store, auth)
    for aid in range(3000000, 3000100):
        with db.transaction() as c:
            device = get_device(c, 1, contexts[0][2])
            current = stamp(device, execution(c, 1, device))
        rules.configure(token, 1, aid, device["id"], True, 0, 0, current)
    timings = []
    for _ in range(31):
        started = time.perf_counter()
        assert rules.evaluate(token, 1) == 0
        timings.append((time.perf_counter() - started) * 1000)
    report["application"] = {
        "library": 10000,
        "dataset_records": manifest["structural"]["counts"]["total"],
        "http": http,
        "direct_rank": direct,
        "server_memory_mib": server_memory,
        "alert_rules": 100,
        "alert_evaluation": summary(timings[1:]),
        "handheld_positive_refused": True,
        "other_profile_isolated": True,
        "ordinary_real_selection_bypass": False,
    }
