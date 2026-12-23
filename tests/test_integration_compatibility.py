"""Synthetic-only evidence selection, expiry, replacement and recovery."""

import shutil
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from steamcompass import library, recommendations, restricted_outcomes
from steamcompass.auth import Auth
from steamcompass.community import cache_path, import_archive
from steamcompass.compatibility_alerts import CompatibilityAlerts
from steamcompass.config import Settings
from steamcompass.devices import execution, get_device
from steamcompass.library import Browse, browse_data, joins
from steamcompass.proton_cache import disposable_area
from steamcompass.recommendations import Query, Recommendations, community_projection
from steamcompass.restricted_outcomes import build_restricted
from steamcompass.web import create_app
from tests.test_phase2b_community import archive as legacy_archive
from tests.test_phase2b_community import report
from tests.test_phase4_evidence import AID, enable, publish
from tests.test_proton_normalization import archive
from tools.restricted_fixture import record

pytest_plugins = ["tests.test_phase4_evidence"]


def detail(ready):
    db, _, _, token, csrf, _, did = ready
    with TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    ) as client:
        client.cookies.set("sc_session", token)
        client.cookies.set("sc_csrf", csrf)
        response = client.get(f"/library/{AID}?profile=1&device={did}")
        assert response.status_code == 200
        return response.text


def test_detail_pins_one_generation_across_atomic_replacement(ready, monkeypatch):
    publish(ready, ["works"] * 3)
    original = library.read_evidence

    def replace_before_summary(*args, **kwargs):
        monkeypatch.setattr(library, "read_evidence", original)
        publish(ready, ["fails"] * 3)
        return original(*args, **kwargs)

    monkeypatch.setattr(library, "read_evidence", replace_before_summary)
    old = detail(ready)
    assert "Compatible local observations" in old
    assert "relevant recent qualified synthetic observations" in old
    new = detail(ready)
    assert "Unfavorable local observations" in new
    assert "unfavorable relevant synthetic observations" in new


def test_newer_support_and_older_opposition_do_not_trigger_change(ready, monkeypatch):
    db, store, auth, token, *_ = ready
    now = auth.clock()
    monkeypatch.setattr(auth, "clock", lambda: now)
    publish(ready, ["works"] * 3, age=1)
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    publish(ready, ["fails", "works", "works"])
    assert rules.evaluate(token, 1) == 0
    publish(ready, ["works", "works", "fails"], age=-1)
    assert rules.evaluate(token, 1) == 1
    assert CompatibilityAlerts(store, Auth(db)).evaluate(token, 1) == 0


@pytest.mark.parametrize(
    "corrupt",
    [
        "PRAGMA user_version=5",
        "INSERT INTO manifest SELECT value FROM manifest",
        "UPDATE manifest SET value='" + "[" * 1500 + "0" + "]" * 1500 + "'",
        "DROP TABLE reports",
    ],
    ids=["mismatched-version", "ambiguous-manifest", "nested-manifest", "missing-table"],
)
def test_broken_cache_does_not_block_library_or_destroy_alert_baseline(ready, corrupt):
    db, store, auth, token, _, _, did = ready
    publish(ready, ["works"] * 3, age=100)
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    with closing(sqlite3.connect(cache_path(db.path) / "reports.sqlite3")) as c:
        c.execute(corrupt)
        c.commit()
    listing = browse_data(store, auth, token, "1", Browse())
    assert listing["total"] and listing["count"] == listing["total"]
    assert all(game["community_count"] is None for game in listing["games"])
    filtered = Browse(filters={"community": "compatible"})
    assert browse_data(store, auth, token, "1", filtered)["count"] == 0
    assert "You can still record your own device assessment" in detail(ready)
    assert (
        Recommendations(store, auth).browse(token, "1", Query(device=did, retained=True))["count"]
        == 0
    )
    assert rules.evaluate(token, 1) == 0
    publish(ready, ["fails"] * 3)
    assert rules.evaluate(token, 1) == 1
    assert rules.evaluate(token, 1) == 0


@pytest.mark.parametrize(
    "days,outcomes,expected",
    [
        ((375, 370, 10), ["works"] * 3, "insufficient"),
        ((10, 9, 8), ["fails"] * 3, "unfavorable"),
        ((10, 9, 8), ["works", "problems", "fails"], "mixed"),
        ((370, 10, 9, 8), ["fails", "works", "works", "works"], "compatible"),
        ((380, 370, 366), ["works"] * 3, "obsolete"),
    ],
)
def test_all_context_filters_match_recent_evidence(ready, tmp_path, days, outcomes, expected):
    db, store, auth, token, *_ = ready
    now = int(auth.clock())
    path, pin = legacy_archive(
        tmp_path,
        [
            dict(report(), timestamp=now - day * 86400, outcome=outcome)
            for day, outcome in zip(days, outcomes, strict=True)
        ],
    )
    import_archive(path, cache_path(db.path), pin)
    for value in ("compatible", "unfavorable", "mixed", "insufficient", "obsolete"):
        filtered = Browse(filters={"community": value})
        listing = browse_data(store, auth, token, "1", filtered)
        assert listing["count"] == int(value == expected)
        if value == expected:
            assert listing["games"][0]["community_stale"] == (expected == "obsolete")
    qualified = Browse(filters={"community": "qualified_outcomes"})
    assert browse_data(store, auth, token, "1", qualified)["count"] == int(
        expected in {"compatible", "mixed", "unfavorable"}
    )
    body = detail(ready)
    assert ("Stale evidence · No recent reports" in body) == (expected == "obsolete")
    assert "Synthetic reports for testing" in body and "ODbL" in body


def restricted_fixture(ready, tmp_path):
    db, _, auth, *_ = ready
    data = []
    for appid in (AID, AID + 1, AID + 900):
        for index in range(3):
            entry = record(0)
            entry["app"]["steam"]["appId"] = appid
            entry["timestamp"] += index  # Within the pinned interpretation window.
            entry["notes"] = f"Authored {index}"
            data.append(entry)
    path, source = archive(tmp_path, data)
    with disposable_area() as area:
        build_restricted(path, area, source, now=auth.clock())
        shutil.copytree(area.path / "licensed-cache", cache_path(db.path), dirs_exist_ok=True)


def test_restricted_projection_uses_selected_profile_and_bounded_scope(
    ready, tmp_path, monkeypatch
):
    db, store, auth, token, _, _, did = ready
    restricted_fixture(ready, tmp_path)
    with db.transaction() as c:
        joins(c, store)
        host = execution(c, 1, get_device(c, 1, did))
        assert set(community_projection(c, 1, host, auth.clock())) == {AID, AID + 1}
        assert set(community_projection(c, 1, host, auth.clock(), appids=[AID, AID + 900])) == {AID}
        assert not community_projection(c, 1, host, auth.clock(), appids=[])
    projected = []
    original = restricted_outcomes.projection

    def track_scope(*args, **kwargs):
        projected.append(kwargs.get("appids"))
        return original(*args, **kwargs)

    monkeypatch.setattr(restricted_outcomes, "projection", track_scope)
    monkeypatch.setattr(recommendations, "MAX_CANDIDATES", 1)
    result = Recommendations(store, auth).browse(
        token, "1", Query(device=did, retained=True, group=1)
    )
    assert result["count"] == 1 and result["games"][0]["appid"] == AID
    body = detail(ready)
    assert "latest applicable adverse prerequisite Unknown" in body
    assert "UTC · latest qualified subjective" in body
    assert "Community reports cannot verify Steam Deck support" in body
    assert "For streaming, the host runs the game" in body
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    assert projected == [[AID], [AID], [AID]]  # Group, selected detail and enabled rule.


def test_legacy_report_without_version_cannot_match_exact_device(ready):
    _, store, auth, token, _, devices, _ = ready
    did = devices.put(
        token,
        1,
        "Invented exact version",
        "linux-desktop",
        {
            "os": "linux",
            "gpu": "amd",
            "execution": "proton",
            "variant": "official",
            "proton_version": "9.0",
        },
    )
    publish(ready, ["works"] * 3)
    result = Recommendations(store, auth).browse(token, "1", Query(device=did, retained=True))
    assert result["count"] == 0
