"""Measured finite acceptance through existing application projections and HTTP routes."""

import math
import os
import re
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from urllib.request import Request

from steamcompass.config import Settings
from steamcompass.devices import Devices, execution, get_device, stamp
from steamcompass.library import Browse, browse_data, detail_data, joins
from steamcompass.outcomes import Outcome, classify
from steamcompass.proton_cache import DBCL, ODBL
from steamcompass.recommendations import Query, Recommendations, community_projection
from steamcompass.repository import AccessDenied, Store
from steamcompass.restricted_outcomes import METHOD, projection
from steamcompass.web import create_app
from tools.measure_overview import ORIGIN, rss
from tools.measure_phase3 import summary
from tools.qualification_runtime import Refused
from tools.reader_namespace import verify


def require(value):
    if not value:
        raise Refused()


@contextmanager
def http_loopback(app, token, csrf):
    from tools.measure_finite_reader import live

    with live(app) as opener:

        def get(route):
            with opener.open(
                Request(
                    ORIGIN + route, headers={"Cookie": "sc_session=" + token + "; sc_csrf=" + csrf}
                ),
                timeout=10,
            ) as r:
                return r.status, r.read().decode()

        yield get


def verify_result(result, *, teardown=True):
    require(isinstance(result, dict) and result.get("format") == "finite-reader-evidence-v3")
    expected = {
        "library",
        "detail",
        "selected_detail",
        "contextual_projection",
        "recommendation_policy",
        "unknown_conservative",
        "profile_isolation",
        "personal_precedence",
        "selected_host",
        "variant_version",
        "http",
        "attribution",
        "readonly",
        "validation",
        "indexed_plan",
        "source_unchanged",
        "capability_closed",
        "ordinary_rollback",
        "cleanup",
        "offline_enforced",
        "notification_state_unchanged",
    }
    checks = result.get("checks")
    require(
        isinstance(checks, dict)
        and set(checks) == expected
        and all(value is True for value in checks.values())
    )
    http = result.get("http")
    require(isinstance(http, list) and len(http) == 5)
    for row in http:
        require(
            isinstance(row, dict)
            and type(row.get("requests")) is int
            and row["requests"] >= 30
            and type(row.get("cold_ms")) in (int, float)
            and math.isfinite(row["cold_ms"])
            and row["cold_ms"] >= 0
            and type(row.get("warm_p95_ms")) in (int, float)
            and 0 <= row["warm_p95_ms"] < 500
        )
    for row in http:
        observations = row.get("warm_observations_ms")
        require(
            isinstance(observations, list)
            and len(observations) == row["requests"]
            and len(observations) >= 30
        )
        require(
            all(
                type(value) in (int, float) and math.isfinite(value) and value >= 0
                for value in observations
            )
        )
        require(abs(summary(observations)["warm_p95_ms"] - row["warm_p95_ms"]) <= 0.02)
    memory = result.get("core_memory_mib")
    require(
        isinstance(memory, dict)
        and type(memory.get("VmHWM")) in (int, float)
        and 0 < memory["VmHWM"] < 512
    )
    confinement = result.get("confinement")
    require(isinstance(confinement, dict) and confinement.get("kernel_verified") is True)
    require(
        isinstance(result.get("observed_categories"), dict) and bool(result["observed_categories"])
    )
    require(
        isinstance(result.get("validation"), dict)
        and result["validation"].get("full_domain_coverage_reconciliation_integrity") is True
    )
    require(
        isinstance(result.get("manifest_import_coverage"), dict)
        and isinstance(result.get("source_before_after"), dict)
    )
    events = result.get("notification_event_observation")
    require(
        isinstance(events, dict)
        and type(events.get("before")) is int
        and events["before"] >= 0
        and events.get("after") == events["before"]
    )
    validation = result["validation"]
    require(type(validation.get("schema")) is int and validation["schema"] == 5)
    require(
        all(
            validation.get(k) is True
            for k in ("catalog_exact", "complete_manifest_verified", "source_binding_verified")
        )
    )
    source = result["source_before_after"]
    require(source.get("source_unchanged") is True and source.get("before") == source.get("after"))
    require(
        isinstance(source.get("before"), dict)
        and set(source["before"]) == {"reports.sqlite3", "receipt.json"}
    )
    for item in source["before"].values():
        require(
            isinstance(item, dict)
            and isinstance(item.get("identity"), list)
            and len(item["identity"]) == 8
            and isinstance(item.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is not None
        )
    if teardown:
        require(
            source.get("namespace_exited") is True and source.get("view_teardown_verified") is True
        )
    require(bool(result["manifest_import_coverage"]))
    manifest = result.get("verified_manifest")
    require(
        isinstance(manifest, dict)
        and type(manifest.get("schema")) is int
        and manifest["schema"] == 5
        and manifest.get("coverage") == result["manifest_import_coverage"]
    )
    require(
        validation.get("integrity_check") == "ok"
        and isinstance(validation.get("catalog"), list)
        and bool(validation["catalog"])
    )
    require(
        isinstance(validation.get("table_rows"), dict)
        and set(validation["table_rows"])
        == {"observations", "app_summary", "source_context", "manifest"}
        and validation["table_rows"]["manifest"] == 1
    )
    require(
        isinstance(validation.get("manifest_value_sha256"), str)
        and re.fullmatch(r"[0-9a-f]{64}", validation["manifest_value_sha256"]) is not None
    )
    appids = result.get("fixture_library_appids")
    require(
        isinstance(appids, list)
        and 1 <= len(appids) <= 32
        and len(set(appids)) == len(appids)
        and all(type(aid) is int and 1 <= aid <= 2**32 - 1 for aid in appids)
    )
    device = result.get("selected_device")
    require(type(device) is int and device > 0)
    require([row.get("route") for row in http] == _routes(appids, device))
    for counts in result["observed_categories"].values():
        require(
            isinstance(counts, dict)
            and counts
            and sum(counts.values()) == len(appids)
            and all(
                k in {str(x) for x in Outcome} and type(v) is int and v >= 0
                for k, v in counts.items()
            )
        )
    return result


def _routes(appids, did):
    return [
        "/library?profile=1",
        f"/library/{appids[0]}?profile=1",
        f"/library/{appids[-1]}?profile=1",
        f"/discover?profile=1&device={did}&retained=yes&uncertainty=explore",
        f"/library/{appids[0]}?profile=1&device={did}",
    ]


def _verify_selected(text, ev):
    """The revised detail must reconcile with the independent full-library read."""
    require("Selected device ·" in text)
    if ev is None:
        require("compatibility remains unknown" in text and "Latest context " not in text)
        return
    require(f"· {ev['relevant_occurrences']} recent relevant occurrence" in text)
    require(f"· {ev['relevant_canonical']} distinct canonical record" in text)
    require(f"policy {ev['policy']}" in text)
    for label, field in (
        ("Latest context", "latest_context"),
        ("latest qualified subjective", "latest_qualified"),
        ("latest applicable adverse prerequisite", "latest_adverse"),
    ):
        stamp = ev[field]
        date = (
            datetime.fromtimestamp(stamp, UTC).strftime("%d %b %Y · %H:%M UTC")
            if stamp
            else "Unknown"
        )
        require(f"{label} {date}" in text)
    cutoff = ev["after_cutoff"]
    require(("Recent matching observations on or after" in text) == bool(cutoff))
    if cutoff:
        require(f"{ev['report_before']} UTC · {cutoff}." in text)


def exercise(
    reader,
    db,
    auth,
    token,
    csrf,
    did,
    appids,
    *,
    execution_scope,
    http_factory=http_loopback,
    confinement_check=verify,
):
    confinement = confinement_check(execution_scope)
    with db.transaction() as c:
        notifications_before = c.execute("SELECT count(*) FROM notification_events").fetchone()[0]
    store = Store(db, _qualification=reader)
    library = browse_data(store, auth, token, "1", Browse(size=100))
    expected_ids = set(appids)
    # Fixed ownership is authored explicitly, never inferred from this source.
    require(
        library["count"] == len(appids)
        and library["total"] == len(appids)
        and {g["appid"] for g in library["games"]} == expected_ids
    )
    with reader.connection() as c:
        summaries = {
            aid: c.execute("SELECT total FROM app_summary WHERE appid=?", (aid,)).fetchone()
            for aid in appids
        }
    for game in library["games"]:
        source = summaries[game["appid"]]
        require(game["community_count"] == (source[0] if source else None))
    for aid in appids:
        detail = detail_data(store, auth, token, "1", aid, Browse())
        require(detail["g"]["appid"] == aid)
        source = summaries[aid]
        ev = detail["community"]
        require(
            (source is None and ev is None)
            or (
                source is not None
                and isinstance(ev, dict)
                and ev.get("total") == source[0]
                and ev.get("state") == "context-only without selected device"
            )
        )
    try:
        browse_data(store, auth, token, "2", Browse())
    except AccessDenied:
        pass
    else:
        raise Refused()
    devices = Devices(Store(db), auth)
    contexts = [("selected", did)]
    for gpu, variant, version in [
        ("amd", "experimental", None),
        ("amd", "ge", None),
        ("amd", "older", "9.0-1"),
        ("amd", "official", "9.0-1"),
        ("intel", "official", None),
        ("nvidia", "official", None),
    ]:
        values = {"os": "linux", "gpu": gpu, "execution": "proton", "variant": variant}
        if version:
            values["proton_version"] = version
        contexts.append(
            (
                gpu + "-" + variant + ("-exact" if version else "-pooled"),
                devices.put(token, 1, "Authored " + gpu + " " + variant, "linux-desktop", values),
            )
        )
    stream = devices.put(token, 1, "Authored streaming client", "streaming", {}, did)
    unknown = devices.put(
        token, 1, "Authored unknown host", "linux-desktop", {"os": "linux", "gpu": "unknown"}
    )
    categories = {}
    evidence = {}
    rank = Recommendations(store, auth)
    for label, device_id in contexts:
        with db.transaction() as c:
            joins(c, store)
            host = execution(c, 1, get_device(c, 1, device_id))
            canonical = projection(c, 1, host, auth.clock())
            actual = community_projection(c, 1, host, auth.clock(), _qualification=reader)
            require(actual == canonical)
        evidence[label] = canonical
        categories[label] = dict(Counter(str(classify(canonical.get(aid))) for aid in appids))
        result = rank.browse(
            token, "1", Query(device=device_id, retained=True, uncertainty="explore")
        )
        eligible = {
            aid
            for aid in appids
            if classify(canonical.get(aid)) not in (Outcome.UNFAVORABLE, Outcome.MIXED)
        }
        require(
            {g["appid"] for g in result["games"]} == eligible and result["count"] == len(eligible)
        )
        require(all(g["evidence"] == canonical.get(g["appid"]) for g in result["games"]))
    with db.transaction() as c:
        joins(c, store)
        require(community_projection(c, 1, None, auth.clock(), _qualification=reader) == {})
        require(
            community_projection(
                c,
                1,
                execution(c, 1, get_device(c, 1, unknown)),
                auth.clock(),
                _qualification=reader,
            )
            == {}
        )
    selected = rank.browse(token, "1", Query(device=did, retained=True, uncertainty="explore"))
    streamed = rank.browse(token, "1", Query(device=stream, retained=True, uncertainty="explore"))
    require(
        [(g["appid"], g["evidence"]) for g in selected["games"]]
        == [(g["appid"], g["evidence"]) for g in streamed["games"]]
    )
    # Fixed authored overrides; compare with shared ranking and restore before timing.
    aid = appids[0]
    with db.transaction(write=True) as c:
        current = stamp(get_device(c, 1, did), execution(c, 1, get_device(c, 1, did)))
        c.execute(
            "INSERT INTO device_experience VALUES(?,?,?,?,?,?,?,?)",
            (
                1,
                aid,
                did,
                "avoid",
                "authored finite override",
                "2026-12-06T00:00:00+00:00",
                current,
                1,
            ),
        )
    require(
        aid
        not in {
            g["appid"]
            for g in rank.browse(
                token, "1", Query(device=did, retained=True, uncertainty="explore")
            )["games"]
        }
    )
    with db.transaction(write=True) as c:
        c.execute(
            "UPDATE device_experience SET assessment='works' "
            "WHERE profile_id=1 AND appid=? AND device_id=?",
            (aid, did),
        )
    overridden = rank.browse(token, "1", Query(device=did, retained=True))
    require(
        any(
            g["appid"] == aid and g["suitability"] == "personally confirmed on this device"
            for g in overridden["games"]
        )
    )
    with db.transaction(write=True) as c:
        c.execute(
            "DELETE FROM device_experience WHERE profile_id=1 AND appid=? AND device_id=?",
            (aid, did),
        )
    with db.transaction() as c:
        reader.attach(c, db.path)
        plan = [
            r[3]
            for r in c.execute(
                "EXPLAIN QUERY PLAN SELECT sum(n) FROM report_cache.observations "
                "WHERE os='linux' AND gpu='amd' AND execution='proton' AND variant='official'"
            )
        ]
        require(any("contextual" in row for row in plan))
        try:
            c.execute("UPDATE report_cache.manifest SET value=value")
        except sqlite3.OperationalError as e:
            require("readonly" in str(e).replace("-", "").lower())
        else:
            raise Refused()
    notice = reader.notice()
    http = []
    routes = _routes(appids, did)
    app = create_app(Settings(database_path=db.path, port=18182), _qualification=reader)
    with http_factory(app, token, csrf) as get:
        for route in routes:
            samples = []
            for _ in range(31):
                started = time.perf_counter()
                status, text = get(route)
                samples.append((time.perf_counter() - started) * 1000)
                if route == routes[-1]:
                    _verify_selected(text, evidence["selected"].get(appids[0]))
                if not notice["authored"]:
                    require(
                        notice["source_revision"] and f'href="{notice["source_revision"]}"' in text
                    )
                require(
                    status == 200
                    and all(
                        label in text
                        for label in (
                            "Licensed community evidence",
                            ODBL,
                            DBCL,
                            METHOD,
                            "Complete implementing source and reproduction tools",
                            "Dependency lock",
                            "No additional licensed-data restrictions",
                            "current evidence freshness differ",
                            "statistical confidence",
                        )
                    )
                )
            require(
                all(
                    f'href="{notice[key]}"' in text
                    for key in (
                        "source",
                        "database_license",
                        "contents_license",
                        "method",
                        "implementation",
                        "lock",
                    )
                )
            )
            require(
                all(
                    str(notice[key]) in text
                    for key in (
                        "identity",
                        "source_commit",
                        "source_sha256",
                        "retrieved",
                        "imported",
                        "report_from",
                        "report_before",
                    )
                )
            )
            http.append(
                {
                    "route": route,
                    "cold_ms": round(samples[0], 3),
                    "warm_observations_ms": [round(value, 4) for value in samples[1:]],
                    **summary(samples[1:]),
                }
            )
    memory = rss(os.getpid())
    require(max(row["warm_p95_ms"] for row in http) < 500 and memory["VmHWM"] < 512)
    require(reader.validation.get("full_domain_coverage_reconciliation_integrity") is True)
    confinement_check(execution_scope)
    with db.transaction() as c:
        notifications_after = c.execute("SELECT count(*) FROM notification_events").fetchone()[0]
    require(notifications_after == notifications_before)
    checks = {
        k: True
        for k in (
            "library",
            "detail",
            "selected_detail",
            "contextual_projection",
            "recommendation_policy",
            "unknown_conservative",
            "profile_isolation",
            "personal_precedence",
            "selected_host",
            "variant_version",
            "http",
            "attribution",
            "readonly",
            "validation",
            "indexed_plan",
            "offline_enforced",
            "notification_state_unchanged",
        )
    }
    return {
        "format": "finite-reader-evidence-v3",
        "checks": checks,
        "observed_categories": categories,
        "fixture_library_appids": appids,
        "selected_device": did,
        "observed_contexts": list(evidence),
        "synthetic_regression_categories_are_separate": True,
        "http": http,
        "http_transport": "loopback HTTP",
        "core_memory_mib": memory,
        "confinement": confinement,
        "indexed_plan": plan,
        "validation": reader.validation,
        "manifest_import_coverage": reader.manifest["coverage"],
        "verified_manifest": reader.manifest,
        "freshness_observed_at": auth.clock(),
        "notification_event_observation": {
            "before": notifications_before,
            "after": notifications_after,
        },
        "notifications": (
            "No notification evaluation/delivery operation exists in the reviewed fixed "
            "exercise; external transport is kernel-excluded"
        ),
    }
