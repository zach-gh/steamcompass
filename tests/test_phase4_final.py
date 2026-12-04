"""Final bounded projection scope: exact versions versus disclosed variant pooling."""

import shutil

import pytest
from fastapi.testclient import TestClient

from steamcompass.community import cache_path
from steamcompass.config import Settings
from steamcompass.devices import execution, get_device
from steamcompass.outcomes import classify
from steamcompass.proton_cache import disposable_area
from steamcompass.recommendations import Query, Recommendations
from steamcompass.restricted_outcomes import build_restricted
from steamcompass.web import create_app
from tests.test_phase4_evidence import AID
from tests.test_proton_normalization import archive
from tools.restricted_fixture import record

pytest_plugins = ["tests.test_phase4_evidence"]


@pytest.mark.parametrize("opposition", [False, True])
def test_version_pooling_is_disclosed_and_opposition_never_becomes_positive(
    ready, tmp_path, opposition
):
    db, store, auth, token, csrf, devices, _ = ready
    observations = []
    for version, answer, count in [("9.0", "yes", 3), ("10.0", "no" if opposition else "yes", 3)]:
        for i in range(count):
            raw = record(0)
            raw["app"]["steam"]["appId"] = AID
            raw["responses"].update(variant="older", protonVersion=version, verdict=answer)
            raw["notes"] = f"Authored {version} {i}"
            observations.append(raw)
    path, source = archive(tmp_path, observations)
    with disposable_area() as area:
        build_restricted(path, area, source, now=auth.clock())
        shutil.copytree(area.path / "licensed-cache", cache_path(db.path), dirs_exist_ok=True)
    spec = {"os": "linux", "gpu": "amd", "execution": "proton", "variant": "older"}
    pooled = devices.put(token, 1, "Invented pooled versions", "linux-desktop", spec)
    exact = devices.put(
        token, 1, "Invented exact version", "linux-desktop", {**spec, "proton_version": "9.0"}
    )
    service = Recommendations(store, auth)
    broad = service.browse(token, "1", Query(device=pooled, retained=True, uncertainty="explore"))
    assert broad["count"] == (0 if opposition else 1)
    narrow = service.browse(token, "1", Query(device=exact, retained=True))
    assert narrow["count"] == 1
    assert narrow["games"][0]["evidence"]["favorable"] == 3
    assert narrow["games"][0]["evidence"]["unfavorable"] == 0
    with db.transaction() as c:
        from steamcompass.library import joins
        from steamcompass.recommendations import community_projection

        joins(c, store)
        host = execution(c, 1, get_device(c, 1, pooled))
        ev = community_projection(c, 1, host, auth.clock())[AID]
        assert classify(ev).value == ("mixed" if opposition else "favorable")
        assert ev["distinct_support"] == 6
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    detail = client.get(f"/library/{AID}?profile=1&device={pooled}")
    assert detail.status_code == 200
    assert "GPU model and driver are not matched" in detail.text
    assert "otherwise versions within that variant are pooled" in detail.text
    assert "Imported " in detail.text and "Dataset snapshot" not in detail.text
    ranked = client.get(f"/discover?profile=1&device={exact}&retained=yes")
    assert ranked.status_code == 200
    assert "3 source-canonical contents" in ranked.text
    assert "Actual-source community suitability is not enabled" in ranked.text


def test_authored_v3_counts_are_not_labeled_source_canonical(ready):
    from steamcompass.proton_outcomes import Answer, SyntheticObservation, build_synthetic

    db, _, auth, token, csrf, _, did = ready
    build_synthetic(
        [
            SyntheticObservation(
                AID,
                int(auth.clock()) - 100 + i,
                install=Answer.YES,
                menu=Answer.YES,
                start=Answer.YES,
                configured=Answer.YES,
            )
            for i in range(3)
        ],
        cache_path(db.path),
    )
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    response = client.get(f"/discover?profile=1&device={did}&retained=yes")
    assert response.status_code == 200
    assert "3 authored canonical contents" in response.text
    assert "source-canonical contents" not in response.text
