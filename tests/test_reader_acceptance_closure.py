"""Authored SC-5-06 result/failure checks; kernel rehearsal evidence is separate."""

import copy
import sqlite3
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from steamcompass.qualification_reader import ReaderRefused
from steamcompass.recommendations import Query, Recommendations
from steamcompass.repository import Store
from tests.test_finite_cache_reader import approval, authored, opened
from tools.finite_cache_reader import ReaderAuthority, execute_body, exercise, qualify
from tools.qualification_runtime import Refused
from tools.reader_acceptance import verify_result


@contextmanager
def asgi(app, token, csrf):
    with TestClient(
        app,
        base_url="http://127.0.0.1:18182",
        client=("127.0.0.1", 1),
        cookies={"sc_session": token, "sc_csrf": csrf},
    ) as client:

        def get(route):
            r = client.get(route)
            return r.status_code, r.text

        yield get


def unit_proof(scope):
    return {"kernel_verified": True, "authored_unit_mock": True, "mode": "unit-ASGI"}


@pytest.fixture(scope="module")
def measured_result(tmp_path_factory):
    from pathlib import Path

    a = authored.__wrapped__(Path(tmp_path_factory.mktemp("sc506-authored")))
    p, app, i, _ = approval(a, a[0].parent)
    result = execute_body(
        ReaderAuthority(p, i, a[0], app),
        a[0],
        app,
        exercise,
        http_factory=asgi,
        confinement_check=unit_proof,
    )
    result["source_before_after"].update(namespace_exited=True, view_teardown_verified=True)
    result["http_transport"] = "authored unit ASGI; kernel enforcement mocked"
    return result


def test_measured_contract_has_series_results_and_closed_cleanup(measured_result):
    assert verify_result(measured_result)
    assert all(len(x["warm_observations_ms"]) >= 30 for x in measured_result["http"])
    assert measured_result["observed_categories"]["selected"]["favorable"] == 1
    assert measured_result["checks"]["capability_closed"] and measured_result["checks"]["cleanup"]
    assert (
        measured_result["notification_event_observation"]["before"]
        == measured_result["notification_event_observation"]["after"]
    )


@pytest.mark.parametrize(
    "field",
    [
        "format",
        "checks",
        "http",
        "core_memory_mib",
        "confinement",
        "observed_categories",
        "validation",
        "manifest_import_coverage",
        "source_before_after",
        "fixture_library_appids",
        "notification_event_observation",
    ],
)
def test_missing_evidence_refuses(measured_result, field):
    result = copy.deepcopy(measured_result)
    del result[field]
    with pytest.raises((Refused, KeyError, TypeError)):
        verify_result(result)


@pytest.mark.parametrize(
    "field",
    [
        "library",
        "detail",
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
    ],
)
def test_partial_acceptance_never_passes(measured_result, field):
    result = copy.deepcopy(measured_result)
    result["checks"][field] = False
    with pytest.raises(Refused):
        verify_result(result)


@pytest.mark.parametrize(
    "problem",
    [
        "no-series",
        "short-series",
        "bad-p95",
        "slow-p95",
        "bad-cold",
        "high-memory",
        "missing-hwm",
        "fake-kernel",
        "bad-source",
        "unclosed-namespace",
        "retained-view",
        "bad-validation",
        "bad-categories",
        "notification-change",
    ],
)
def test_invalid_actual_evidence_refuses(measured_result, problem):
    result = copy.deepcopy(measured_result)
    http = result["http"][0]
    if problem == "no-series":
        del http["warm_observations_ms"]
    if problem == "short-series":
        http["warm_observations_ms"] = http["warm_observations_ms"][:29]
    if problem == "bad-p95":
        http["warm_p95_ms"] = http["warm_p95_ms"] + 10
    if problem == "slow-p95":
        http["warm_p95_ms"] = 500
    if problem == "bad-cold":
        http["cold_ms"] = float("inf")
    if problem == "high-memory":
        result["core_memory_mib"]["VmHWM"] = 512
    if problem == "missing-hwm":
        del result["core_memory_mib"]["VmHWM"]
    if problem == "fake-kernel":
        result["confinement"]["kernel_verified"] = False
    if problem == "bad-source":
        result["source_before_after"]["after"]["receipt.json"]["sha256"] = "0" * 64
    if problem == "unclosed-namespace":
        result["source_before_after"]["namespace_exited"] = False
    if problem == "retained-view":
        result["source_before_after"]["view_teardown_verified"] = False
    if problem == "bad-validation":
        result["validation"]["catalog_exact"] = False
    if problem == "bad-categories":
        result["observed_categories"]["selected"] = {"unreviewed-official-tier": 1}
    if problem == "notification-change":
        result["notification_event_observation"]["after"] += 1
    with pytest.raises(Refused):
        verify_result(result)


def test_finite_projection_error_is_not_unknown_success(authored, monkeypatch):
    def broken(*args):
        raise sqlite3.OperationalError("authored query failure")

    monkeypatch.setattr("steamcompass.restricted_outcomes.projection", broken)
    _, _, db, auth, token, _, did = authored
    with opened(authored) as reader:
        with pytest.raises(ReaderRefused):
            Recommendations(Store(db, _qualification=reader), auth).browse(
                token, "1", Query(device=did, retained=True, uncertainty="explore")
            )


def test_generic_result_cannot_complete_or_reuse_authority(authored, tmp_path, monkeypatch):
    p, app, i, _ = approval(authored, tmp_path)

    def incomplete(authorization, source, application, operation, record):
        return {"state": "complete", "passed": True}

    monkeypatch.setattr("tools.finite_cache_reader.namespace_run", incomplete)
    with pytest.raises(Refused):
        qualify(p, authored[0], app, identity=lambda: i)
    assert "stopped" in next(p.parent.glob("*.jsonl")).read_text()


def test_bad_http_cannot_complete_and_owned_app_cleans(authored, tmp_path):
    p, app, i, _ = approval(authored, tmp_path)

    @contextmanager
    def broken_http(*args):
        yield lambda route: (200, "missing attribution and source")

    with pytest.raises(Refused):
        execute_body(
            ReaderAuthority(p, i, authored[0], app),
            authored[0],
            app,
            exercise,
            http_factory=broken_http,
            confinement_check=unit_proof,
        )
    assert not app.exists()


def test_normal_host_cannot_claim_namespace_enforcement(authored, tmp_path):
    from tools.reader_namespace import verify

    _, _, _, data = approval(authored, tmp_path)
    with pytest.raises(Refused):
        verify(data["scope"]["execution"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("owner_uid", -1),
        ("owner_gid", -1),
        ("source_directory_identity", []),
        ("helper_files", {}),
        ("setup_sha256", "changed"),
        ("operator_exclusive", False),
        ("mode", "fallback"),
        ("host_namespaces", {}),
    ],
)
def test_invalid_enclosure_scope_is_refused_before_consumption(authored, tmp_path, field, value):
    import json

    p, app, identity, data = approval(authored, tmp_path)
    data["scope"]["execution"][field] = value
    p.write_text(json.dumps(data))
    with pytest.raises(Refused):
        ReaderAuthority(p, identity, authored[0], app)
    assert not list(p.parent.glob("*.jsonl")) and not app.exists()
