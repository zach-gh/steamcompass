"""SC-4-06/07/08: full finalization/readback faults, authored sources only."""

import copy
import io
import json
import runpy
import sqlite3
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from steamcompass import restricted_outcomes as restricted
from steamcompass.community import cache_path
from steamcompass.proton_cache import build_generation, disposable_area, ordinary_cache_allowed
from steamcompass.proton_outcomes import GENERATION, Answer, SyntheticObservation, summarize
from steamcompass.recommendations import Query, Recommendations
from steamcompass.records import ValidationError
from steamcompass.restricted_reconciliation import CONTRACT, GENERATIONS, METRICS
from tests.test_proton_normalization import archive
from tools.qualify_restricted import FixtureResponse, Pin, exercise
from tools.restricted_fixture import NOW, fixture, record

pytest_plugins = ["tests.test_phase4_evidence"]
ROOT = Path(__file__).resolve().parents[1]


def repeated():
    raw = record(0)
    return [{**raw, "notes": "authored " + str(i // 2)} for i in range(8)]


FAULTS = (
    "omission",
    "occurrence-only",
    "canonical-only",
    "inflated-occurrences",
    "inflated-canonical",
    "missing-summary",
    "altered-summary",
    "summary-appid",
    "source-summary-appid",
    "appid-coverage",
    "structural-partition",
    "missing-generation",
    "wrong-generation",
    "wrong-source-generation",
    "source-context",
    "summary-range",
    "source-conflict-partition",
)


def corrupt(c, m, kind):
    if kind == "omission":
        c.execute("UPDATE observations SET n=n-1,d=d-1")
    elif kind == "occurrence-only":
        c.execute("UPDATE observations SET n=n-1")
    elif kind == "canonical-only":
        c.execute("UPDATE observations SET d=d-1")
    elif kind == "inflated-occurrences":
        c.execute("UPDATE observations SET n=n+1")
    elif kind == "inflated-canonical":
        c.execute("UPDATE observations SET n=n+1,d=d+1")
    elif kind == "missing-summary":
        c.execute("DELETE FROM app_summary")
    elif kind == "altered-summary":
        c.execute("UPDATE app_summary SET total=total+1")
    elif kind == "summary-appid":
        c.execute("UPDATE app_summary SET appid=appid+100")
    elif kind == "source-summary-appid":
        c.execute("UPDATE source_context SET appid=appid+100")
        c.execute("UPDATE app_summary SET appid=appid+100")
    elif kind == "appid-coverage":
        m["structural"]["appid_coverage"] += 1
    elif kind == "structural-partition":
        c.execute("UPDATE observations SET structural_conflict=1")
    elif kind == "wrong-source-generation":
        m["source_accounting"]["generations"]["questionnaire_2022"]["recognized"][
            "occurrences"
        ] += 1
    elif kind == "source-context":
        c.execute("UPDATE source_context SET n=n+1")
    elif kind == "summary-range":
        c.execute("UPDATE app_summary SET latest=latest-1")
    elif kind == "source-conflict-partition":
        m["source_accounting"]["partitions"]["structural_conflicts"]["canonical"] = 1
    # Deliberately regenerate the whole derived report: this must never repair loss.
    m["coverage"] = restricted.coverage_report(c, NOW)
    if kind == "missing-generation":
        del m["coverage"]["generations"]
    if kind == "wrong-generation":
        m["coverage"]["generations"]["questionnaire_2022"]["recognized"]["canonical"] += 1
    c.execute("UPDATE manifest SET value=?", (json.dumps(m),))
    c.commit()


@pytest.mark.parametrize("kind", FAULTS)
def test_finalization_rejects_population_fault_before_replace(tmp_path, monkeypatch, kind):
    path, source = archive(tmp_path, repeated())
    with disposable_area() as area:
        build_generation(path, area, source, now=NOW)
        cache = area.path / "licensed-cache/reports.sqlite3"
        prior = cache.read_bytes()
        reader = sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True)
        old = reader.execute("SELECT value FROM manifest").fetchone()[0]
        original = restricted.validate
        injected = []

        def corrupted(c, m, *, full=False):
            if full and not injected:
                injected.append(kind)
                corrupt(c, m, kind)
            return original(c, m, full=full)

        monkeypatch.setattr(restricted, "validate", corrupted)
        with pytest.raises(ValidationError):
            restricted.build_restricted(path, area, source, now=NOW)
        assert injected == [kind]
        assert cache.read_bytes() == prior
        assert reader.execute("SELECT value FROM manifest").fetchone()[0] == old
        reader.close()
        assert not list(area.path.glob("restricted-stage-*"))
        assert not list((area.path / "licensed-cache").glob(".stage-*"))


@pytest.mark.parametrize(
    "kind", ("occurrence-only", "canonical-only", "summary-appid", "missing-generation")
)
def test_completed_readback_rejects_regenerated_coverage(tmp_path, kind):
    path, source = archive(tmp_path, repeated())
    with disposable_area() as area:
        m = restricted.build_restricted(path, area, source, now=NOW)
        with sqlite3.connect(area.path / "licensed-cache/reports.sqlite3") as c:
            corrupt(c, m, kind)
            with pytest.raises(ValidationError):
                restricted.validate(c, m, full=True)


def test_stream_authority_precedes_observation_insert(tmp_path, monkeypatch):
    path, source = archive(tmp_path, repeated())
    original = restricted.Sink.insert_observation
    seen = []

    def omit_one(sink, row, distinct):
        seen.append(sink.authority.snapshot()["partitions"]["recognized"]["occurrences"])
        if len(seen) != 3:
            original(sink, row, distinct)

    monkeypatch.setattr(restricted.Sink, "insert_observation", omit_one)
    with disposable_area() as area:
        with pytest.raises(ValidationError):
            restricted.build_restricted(path, area, source, now=NOW)
        assert seen == list(range(1, 9))
        assert not (area.path / "licensed-cache/reports.sqlite3").exists()


def test_original_audits_unchanged_now_reject_or_correct():
    results = []
    for name in ("population", "question"):
        capture = io.StringIO()
        with redirect_stdout(capture):
            runpy.run_path(
                str(ROOT / f"docs/phase-4-restricted-dispatch-preflight/{name}-audit.py")
            )
        results.append(json.loads(capture.getvalue()))
    population, question = results
    assert population["full_validation_rejected_population_omission"]
    assert population["generation_canonical_counts_in_report"]
    assert population["actual_acquisitions"] == question["actual_acquisitions"] == 0
    assert question["literal_install_answers"]["yes"] == 1
    assert question["literal_install_answers"]["no"] == 3
    assert question["qualified_install_occurrences"] == 3
    assert question["reported_install_classification"] == "unfavorable"
    assert question["overall_contradiction_count"] == 1
    assert question["configured_positive_contributions"] == 0


def heterogeneous():
    raw = record(0)
    legacy = record(8)
    structural = copy.deepcopy(raw)
    structural["responses"]["type"] = "steamPlay"
    semantic = copy.deepcopy(raw)
    semantic["responses"].update(installs="no", opens="unknown", startsPlay="unknown")
    unresolved = copy.deepcopy(raw)
    unresolved["responses"] = {}
    stale_structural = copy.deepcopy(structural)
    stale_structural["timestamp"] = restricted.START - 1
    # Two structural conflicts plus one unresolved record require >=3000 source rows.
    records = [raw, raw, legacy, structural, semantic, unresolved, stale_structural]
    return records + [{**raw, "notes": "authored filler " + str(i)} for i in range(2993)]


def test_generation_canonical_partitions_repeat_and_distinct_conflicts(tmp_path):
    path, source = archive(tmp_path, heterogeneous())
    with disposable_area() as area:
        m = restricted.build_restricted(path, area, source, now=NOW)
        assert m["schema"] == 5 and m["validation_contract"] == CONTRACT
        a = m["source_accounting"]
        assert a["partitions"]["materialized"] == {"occurrences": 3000, "canonical": 2999}
        assert a["partitions"]["unresolved"]["occurrences"] == 1
        assert a["partitions"]["recognized"] == {"occurrences": 2999, "canonical": 2998}
        assert a["partitions"]["structural_conflicts"] == {"occurrences": 2, "canonical": 2}
        assert a["partitions"]["usable_context"] == {"occurrences": 2997, "canonical": 2996}
        gen = m["coverage"]["generations"]
        assert set(gen) == set(GENERATIONS)
        assert all(set(g) == set(METRICS) for g in gen.values())
        assert gen["questionnaire_2019"]["recognized"] == {"occurrences": 1, "canonical": 1}
        v = gen["questionnaire_2022"]
        assert v["structural_conflicts"]["occurrences"] == 2
        assert v["semantic_contradictions"]["occurrences"] == 1
        assert v["contradictory_evidence"]["occurrences"] == 2
        assert gen == a["generations"]
        with sqlite3.connect(area.path / "licensed-cache/reports.sqlite3") as c:
            restricted.validate(c, m, full=True)


@pytest.mark.parametrize(
    "mutation", ("old-schema", "missing-contract", "missing-generation", "missing-source")
)
def test_incomplete_or_earlier_contract_is_fail_closed(tmp_path, mutation):
    path, source = archive(tmp_path, repeated())
    with disposable_area() as area:
        m = restricted.build_restricted(path, area, source, now=NOW)
        if mutation == "old-schema":
            m["schema"] = 4
        elif mutation == "missing-contract":
            del m["validation_contract"]
        elif mutation == "missing-generation":
            del m["coverage"]["generations"]
        else:
            del m["source_accounting"]
        with sqlite3.connect(area.path / "licensed-cache/reports.sqlite3") as c:
            c.execute("UPDATE manifest SET value=?", (json.dumps(m),))
            with pytest.raises(ValidationError):
                restricted.validate(c, m, full=True)
            assert not ordinary_cache_allowed(c)


@pytest.mark.parametrize(
    "qualifying,unqualified,expected",
    [
        (["no"] * 3, "yes", "unfavorable"),
        (["yes"] * 3, "no", "favorable"),
        (["unknown"] * 3, "yes", "insufficient"),
        (["yes"] * 2, "no", "insufficient"),
        (["yes", "yes", "no"], "yes", "mixed"),
    ],
)
def test_projection_qualified_question_contamination(tmp_path, qualifying, unqualified, expected):
    raw = record(0)
    observations = []
    for i, answer in enumerate(qualifying):
        r = copy.deepcopy(raw)
        r["responses"].update(
            installs=answer, opens="unknown", startsPlay="unknown", verdict="unknown"
        )
        r["notes"] = "qualified " + str(i)
        observations.append(r)
    outside = copy.deepcopy(raw)
    outside["responses"].update(
        type="steamPlay",
        installs=unqualified,
        opens="unknown",
        startsPlay="unknown",
        verdict="unknown",
    )
    observations.append(outside)
    filler = {**raw, "app": {"steam": {"appId": 3000001}}}
    observations += [
        {**filler, "notes": "filler " + str(i)} for i in range(1000 - len(observations))
    ]
    path, source = archive(tmp_path, observations)
    with disposable_area() as area:
        restricted.build_restricted(path, area, source, now=NOW)
        with sqlite3.connect(":memory:") as c:
            c.row_factory = sqlite3.Row
            c.execute("CREATE TABLE library(profile_id INTEGER,appid INTEGER)")
            c.execute("INSERT INTO library VALUES(1,3000000)")
            c.execute(
                "ATTACH DATABASE ? AS report_cache",
                (str(area.path / "licensed-cache/reports.sqlite3"),),
            )
            host = {
                "kind": "linux-desktop",
                "spec": {
                    "os": "linux",
                    "gpu": "amd",
                    "execution": "proton",
                    "variant": "official",
                    "proton_version": "",
                },
            }
            ev = restricted.projection(c, 1, host, NOW)[3000000]
            question = ev["questions"]["install"]
            assert question["state"] == expected
            assert question["qualified_answers"] == {a: qualifying.count(a) for a in ("yes", "no")}
            assert question["qualified"] == sum(question["qualified_answers"].values())
            assert question["canonical_qualified"] == sum(
                question["canonical_qualified_answers"].values()
            )
            assert question["answers"][unqualified] >= 1
            assert ev["favorable"] == 0 and ev["conflicts"] == 1


def test_authored_questions_separate_qualified_subset_and_overall_contradiction():
    base = {
        "appid": 3000000,
        "stamp": int(NOW) - 100,
        "generation": GENERATION,
        "install": Answer.YES,
        "menu": Answer.YES,
        "start": Answer.YES,
        "configured": Answer.YES,
    }
    rows = [
        (vars(SyntheticObservation(**{**base, "stamp": base["stamp"] + i})), 1) for i in range(3)
    ]
    bad = vars(
        SyntheticObservation(
            **{**base, "install": Answer.NO, "menu": Answer.UNKNOWN, "start": Answer.UNKNOWN}
        )
    )
    result = summarize([*rows, (bad, 1)], NOW)
    assert result["conflicts"] == 1 and result["state"] == "insufficient"
    question = result["questions"]["configured"]
    assert question["answers"]["yes"] == 4 and question["qualified_answers"]["yes"] == 3
    assert question["qualified"] == 3 and question["state"] == "favorable"
    unknown = vars(SyntheticObservation(**{**base, "generation": "unsupported"}))
    assert summarize([(unknown, 3)], NOW)["favorable"] == 0


def test_failed_synthetic_harness_reconciliation_preserves_budget_cleanup(tmp_path, monkeypatch):
    path, source, blob = fixture(tmp_path, 1000)
    original = restricted.validate

    def fail(c, m, *, full=False):
        if full:
            corrupt(c, m, "canonical-only")
        return original(c, m, full=full)

    monkeypatch.setattr(restricted, "validate", fail)
    calls = []

    def transport(url, timeout):
        calls.append(url)
        return FixtureResponse(path)

    ledger = tmp_path / "synthetic-spent.json"
    result = exercise(Pin(source, path.stat().st_size, blob), transport, ledger)
    assert result["status"] == "stopped" and result["cleanup_verified"]
    assert result["old_reader_preserved"] and result["request_count"] == len(calls) == 1
    assert exercise(Pin(source, path.stat().st_size, blob), transport, ledger)["request_count"] == 0
    assert len(calls) == 1


def test_ordinary_service_never_uses_attached_real_or_old_contract(ready, tmp_path):
    import shutil

    db, store, auth, token, _, _, did = ready
    path, source = archive(tmp_path, repeated())
    with disposable_area() as area:
        manifest = restricted.build_restricted(path, area, source, now=NOW)
        cache_path(db.path).mkdir(exist_ok=True)
        target = cache_path(db.path) / "reports.sqlite3"
        shutil.copyfile(area.path / "licensed-cache/reports.sqlite3", target)
        service = Recommendations(store, auth)
        assert service.browse(token, "1", Query(device=did, retained=True))["count"] == 1
        with sqlite3.connect(target) as c:
            real = copy.deepcopy(manifest)
            real["source"]["identity"] = "protondb:2026-11"
            real["synthetic"] = False
            real["structural"]["source"] = copy.deepcopy(real["source"])
            real["structural"]["synthetic"] = False
            c.execute("UPDATE manifest SET value=?", (json.dumps(real),))
        # joins attaches before refusing. The discovery projection must independently
        # refuse that attached inode instead of reading its typed observations.
        assert service.browse(token, "1", Query(device=did, retained=True))["count"] == 0
        with sqlite3.connect(target) as c:
            old = copy.deepcopy(manifest)
            old["schema"] = 4
            c.execute("UPDATE manifest SET value=?", (json.dumps(old),))
        assert service.browse(token, "1", Query(device=did, retained=True))["count"] == 0


@pytest.mark.parametrize(
    "field",
    (
        "scope",
        "reviewed_commit",
        "transform",
        "interpretation_policy",
        "validation_contract",
        "source_sha256",
        "maximum_acquisitions",
        "retries",
    ),
)
def test_in_memory_approval_binding_requires_corrected_contract(field):
    from tools.qualify_restricted import POLICY, SCOPE, SHA, TRANSFORM, approval_matches

    head = "0" * 40  # Authored in-memory identity; no approval file or real commit.
    value = {
        "approved": True,
        "scope": SCOPE,
        "reviewed_commit": head,
        "transform": TRANSFORM,
        "interpretation_policy": POLICY,
        "validation_contract": CONTRACT,
        "source_sha256": SHA,
        "maximum_acquisitions": 1,
        "retries": 0,
    }
    assert approval_matches(value, head)
    del value[field]
    assert not approval_matches(value, head)


def test_synthetic_ledger_records_private_cleanup_location_only(tmp_path):
    path, source, blob = fixture(tmp_path, 1000)
    ledger = tmp_path / "synthetic-budget.json"
    result = exercise(
        Pin(source, path.stat().st_size, blob), lambda u, t: FixtureResponse(path), ledger
    )
    assert result["status"] == "complete" and result["cleanup_verified"]
    private = json.loads(ledger.read_text())["owned_cleanup_directory"]
    assert not Path(private).exists()
    assert private not in json.dumps(result)
    assert result["acquisition"]["compressed_bytes"] == path.stat().st_size
    assert result["independent_population_reconciliation"]
    assert result["generation_canonical_report_complete"]
    assert result["resource_readback_verified"]
    assert result["restarted_reader_verified"]
    assert result["cleanup_storage"]["owned_allocated_bytes_before"] > 0
    assert result["cleanup_storage"]["free_space_recovery_observed"]


def test_failed_refusal_cannot_report_complete(tmp_path, monkeypatch):
    from tools import qualify_restricted

    path, source, blob = fixture(tmp_path, 1000)
    monkeypatch.setattr(qualify_restricted, "ordinary_cache_allowed", lambda c: True)
    result = exercise(
        Pin(source, path.stat().st_size, blob),
        lambda u, t: FixtureResponse(path),
        tmp_path / "synthetic.json",
    )
    assert result["status"] == "stopped" and result["cleanup_verified"]
    assert result["request_count"] == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("maximum_acquisitions", True),
        ("maximum_acquisitions", 1.0),
        ("retries", False),
        ("retries", 0.0),
    ],
)
def test_approval_quantities_require_integer_types_in_memory(field, value):
    from tools.qualify_restricted import POLICY, SCOPE, SHA, TRANSFORM, approval_matches

    head = "0" * 40
    data = {
        "approved": True,
        "scope": SCOPE,
        "reviewed_commit": head,
        "transform": TRANSFORM,
        "interpretation_policy": POLICY,
        "validation_contract": CONTRACT,
        "source_sha256": SHA,
        "maximum_acquisitions": 1,
        "retries": 0,
    }
    data[field] = value
    assert not approval_matches(data, head)


def test_generation_wire_and_question_populations_are_complete(tmp_path):
    path, source = archive(tmp_path, heterogeneous())
    with disposable_area() as area:
        m = restricted.build_restricted(path, area, source, now=NOW)
        authority = m["source_accounting"]
        assert m["coverage"]["generation_questions"] == authority["generation_questions"]
        for g, data in m["literal_by_generation"].items():
            expected = (
                authority["partitions"]["unresolved"]
                if g == "unresolved"
                else authority["generations"][g]["recognized"]
            )
            for question in data.values():
                assert sum(v["occurrences"] for v in question.values()) == expected["occurrences"]
                assert sum(v["canonical"] for v in question.values()) == expected["canonical"]
        with sqlite3.connect(area.path / "licensed-cache/reports.sqlite3") as c:
            del m["coverage"]["generation_questions"]["questionnaire_2019"]
            c.execute("UPDATE manifest SET value=?", (json.dumps(m),))
            with pytest.raises(ValidationError):
                restricted.validate(c, m, full=True)


def test_selected_detail_displays_matching_qualified_counts(ready, tmp_path):
    import shutil

    from fastapi.testclient import TestClient

    from steamcompass.config import Settings
    from steamcompass.web import create_app

    db, store, auth, token, csrf, _, did = ready
    raw = record(0)
    raw["responses"].update(installs="no", opens="unknown", startsPlay="unknown", verdict="unknown")
    rows = [{**raw, "notes": "qualified negative " + str(i)} for i in range(3)]
    outside = record(0)
    outside["responses"]["type"] = "steamPlay"
    rows.append(outside)
    filler = {**record(0), "app": {"steam": {"appId": 3000001}}}
    rows += [{**filler, "notes": "filler " + str(i)} for i in range(996)]
    path, source = archive(tmp_path, rows)
    with disposable_area() as area:
        restricted.build_restricted(path, area, source, now=NOW)
        cache_path(db.path).mkdir(exist_ok=True)
        shutil.copyfile(
            area.path / "licensed-cache/reports.sqlite3", cache_path(db.path) / "reports.sqlite3"
        )
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    response = client.get(f"/library/3000000?profile=1&device={did}")
    assert response.status_code == 200
    assert "install: unfavorable · Qualified yes 0 / no 3" in response.text
    assert "Literal answers: Yes 1 · No 3" in response.text
    assert "insufficient relevant observations" in response.text
    assert "contradictory observations 1" in response.text
