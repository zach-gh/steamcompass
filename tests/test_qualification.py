"""Qualification behavior uses only invented records/transports; never live dispatch."""

import json
from pathlib import Path

import pytest

from steamcompass.enrichment import REVIEW_SCOPE
from steamcompass.library import Browse, browse_data, detail_data
from steamcompass.migrations import MIGRATIONS
from tests import test_phase2b_library as library_cases
from tools import qualify_reviews as reviews
from tools.qualification_io import QualificationStop, deadline
from tools.qualify_protondb import appid_of, bucket, hardware


@pytest.fixture
def ready(tmp_path):
    return library_cases.ready.__wrapped__(tmp_path)


def test_review_scope_is_steam_purchases_and_old_incompatible_data_retained(ready):
    db, store, auth, token, _ = ready
    assert ":purchase_type=0:" in REVIEW_SCOPE
    with db.transaction(write=True) as c:
        c.execute("UPDATE game_enrichment SET review_scope='purchase_type=1' WHERE appid=3000000")
    data = detail_data(store, auth, token, "1", 3000000, Browse())
    assert data["g"]["review_label"] == "Unavailable"
    assert data["g"]["recorded_review_scope"] == "purchase_type=1"
    assert "unqualified" in data["g"]["review_scope_label"]
    assert data["g"]["native_linux"] == 1  # other metadata remains visible
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"reviews": "unknown"}))["count"] == 7
    )
    with db.transaction() as c:
        assert c.execute(
            "SELECT review_scope,review_total FROM game_enrichment WHERE appid=3000000"
        ).fetchone()[:] == ("purchase_type=1", 0)


def test_label_declares_steam_only(ready):
    db, store, auth, token, _ = ready
    data = detail_data(store, auth, token, "1", 3000001, Browse())
    assert "Steam purchases only" in data["g"]["review_scope_label"]
    assert data["g"]["review_scope"] == REVIEW_SCOPE


def test_v1_to_v6_published_checksums_preserved():
    expected = json.loads((Path(__file__).parent / "fixtures/phase2b-migrations.json").read_text())
    assert {str(m.version): m.checksum for m in MIGRATIONS[:6]} == expected


def test_qualification_summary_drops_all_personal_content():
    payload = {
        "response": {
            "query_summary": {
                "total_positive": 3,
                "total_negative": 1,
                "total_reviews": 4,
                "num_reviews": 1,
                "review_score": 8,
                "review_score_desc": "Very Positive",
            },
            "reviews": [
                {"author": "invented-private", "review": "invented text", "hardware": "fingerprint"}
            ],
            "cursor": "discard",
        }
    }
    result = reviews.aggregate(payload)
    assert result["reviews"] == 4 and result["page_count"] == 1
    assert "invented" not in json.dumps(result) and "cursor" not in result
    payload["response"]["query_summary"]["total_reviews"] = 5
    with pytest.raises(QualificationStop, match="denominator"):
        reviews.aggregate(payload)


def test_eight_one_parameter_comparisons_and_no_ledger_repeat(tmp_path, monkeypatch):
    assert len(reviews.CASES) == 8
    assert [appid for appid, _ in reviews.CASES[:4]] == [620, 440, 570, 730]
    assert reviews.CASES[5] == (620, {"purchase_type": 1})
    assert all(len(change) == 1 for _, change in reviews.CASES[4:])
    output = tmp_path / "ledger.json"
    output.write_text("{}")
    monkeypatch.setattr(reviews, "OUTPUT", output)
    with pytest.raises(SystemExit, match="do not repeat"):
        reviews.main()


def test_deadline_is_actively_enforced():
    import time

    with pytest.raises(QualificationStop, match="deadline"), deadline(0.01):
        time.sleep(0.1)


def test_structure_helpers_do_not_normalize_unknown_values():
    assert appid_of({"app": {"steam": {"appid": 1234}}}) == 1234
    assert appid_of({"app": {"steam": "1234"}}) == 1234
    assert appid_of({"app": {"steam": 1234, "appid": 1235}}) is None
    assert hardware("Invented GPU model private details") == "other"
    assert bucket("unrecognized", ("yes", "no")) == "other"


@pytest.mark.parametrize("failure", ["record", "interrupt"])
def test_failed_characterization_preserves_fixed_guard_and_cleans_every_artifact(
    tmp_path, monkeypatch, failure
):
    from tests.test_phase2b_community import archive
    from tools import qualify_protondb as proton

    output = tmp_path / "result.json"
    monkeypatch.setattr(proton, "OUTPUT", output)
    ceilings = []
    monkeypatch.setattr(
        proton.resource, "setrlimit", lambda kind, limits: ceilings.append((kind, limits))
    )
    paths = []

    def synthetic_acquire(directory, pin, row, report):
        paths.append(directory)
        if failure == "interrupt":
            raise KeyboardInterrupt()
        # Entirely invented payload crossing the unchanged 128 KiB bound.
        path, _ = archive(
            directory, raw=b'[{"app":{"steam":1234},"notes":"' + b"x" * (128 * 1024) + b'"}]'
        )
        return path

    monkeypatch.setattr(proton, "acquire", synthetic_acquire)
    proton.main()
    result = json.loads(output.read_text())
    assert result["status"] == "stopped"
    assert result["reason"] == (
        "report size exceeded" if failure == "record" else "KeyboardInterrupt (payload omitted)"
    )
    assert result["temporary_directory_removed"] is True
    assert all(not p.exists() for p in paths)
    if failure == "record":
        assert result["archives"][0]["partial_counts"]["total"] == 0
        assert result["archives"][0]["partial_counts"]["semantic_normalized"] == 0
    assert len(ceilings) == 3 and ceilings[0][1] == (1024**3, 1024**3)
    assert result["normalizer_called"] is False and result["cache_activated"] is False


def test_correct_git_object_hash_and_failed_hash_cleanup(tmp_path, monkeypatch):
    import hashlib

    from tools import qualify_protondb as proton

    data = b"invented bounded archive bytes"

    class Response:
        status = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def geturl(self):
            return proton.ORIGIN + "fixture.tar.gz"

        def read(self, size):
            nonlocal data
            result = data
            data = b""
            return result

    monkeypatch.setattr(proton, "open_response", lambda *a: Response())
    monkeypatch.setattr(proton, "OUTPUT", tmp_path / "ledger.json")
    monkeypatch.setattr(
        proton.shutil, "disk_usage", lambda path: type("Free", (), {"free": 3 * 1024**3})()
    )
    raw = b"invented bounded archive bytes"
    git = hashlib.sha1(
        b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False
    ).hexdigest()
    pin = ("synthetic", "fixture.tar.gz", len(raw), git, hashlib.sha256(raw).hexdigest(), 1)
    row = {"acquisition_attempts": []}
    path = proton.acquire(tmp_path, pin, row, {"archives": [row]})
    assert row["git_blob"] == git and path.read_bytes() == raw
    data = raw
    bad = (*pin[:3], hashlib.sha1(raw, usedforsecurity=False).hexdigest(), *pin[4:])
    with pytest.raises(QualificationStop, match="identity mismatch"):
        proton.acquire(tmp_path, bad, {"acquisition_attempts": []}, {})
    assert not path.exists()


def test_full_synthetic_characterization_distinguishes_content_and_coarse_equivalence(tmp_path):
    import os
    import sqlite3

    from tests.test_phase2b_community import archive
    from tools import qualify_protondb as proton

    row = {}
    record = {
        "app": {"steam": 1234},
        "timestamp": 1700000000,
        "responses": {"variant": "official", "verdict": "yes"},
        "systemInfo": {
            "os": "Synthetic Linux",
            "cpu": "Invented Intel fingerprint",
            "gpu": "Invented AMD fingerprint",
            "gpuDriver": "Invented Mesa fingerprint",
        },
        "notes": "invented first note",
    }
    path, _ = archive(tmp_path, [record, record, dict(record, notes="invented second note")])
    pin = proton.member_pin(path)
    c = sqlite3.connect(tmp_path / "analysis.sqlite3", autocommit=True)
    try:
        c.execute(
            "CREATE TABLE hashes(kind INTEGER,digest BLOB,mask INTEGER,oct INTEGER,nov INTEGER,"
            "PRIMARY KEY(kind,digest)) WITHOUT ROWID"
        )
        c.execute("CREATE TABLE apps(appid INTEGER PRIMARY KEY,mask INTEGER)")
        proton.analyze(path, pin, c, os.urandom(32), 1, row, tmp_path)
        assert row["counts"]["total"] == row["counts"]["structurally_valid"] == 3
        assert row["duplicates"]["exact_content"] == {"distinct": 2, "duplicate_occurrences": 1}
        assert row["duplicates"]["coarse_equivalent"] == {"distinct": 1, "duplicate_occurrences": 2}
        assert row["timestamp_units"] == {"seconds": 3}
        assert row["appid_coverage"] == 1
        assert "invented first note" not in json.dumps(row)
        assert "fingerprint" not in json.dumps(row)
    finally:
        c.close()


def test_achievement_mock_contract_uses_public_host():
    from steamcompass.enrichment_provider import ENDPOINTS
    from tools.qualify_protondb import ORIGIN

    assert (
        ENDPOINTS["schema"] == "https://api.steampowered.com/ISteamUserStats/GetSchemaForGame/v2/"
    )
    assert (
        ENDPOINTS["achievements"]
        == "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/"
    )
    assert ORIGIN.startswith("https://raw.githubusercontent.com/bdefore/protondb-data/")


@pytest.mark.parametrize("bad_scope", ["missing", "incompatible", "conflicted"])
def test_cached_review_requires_qualified_scope_proof(ready, bad_scope):
    import httpx2 as httpx

    from steamcompass.enrichment import Enrichment, PublicObservation
    from steamcompass.enrichment_jobs import EnrichmentJobs
    from steamcompass.enrichment_provider import EnrichmentAdapter
    from tests.test_phase2b_providers import grant, summary

    db, store, *_ = ready
    grant(store, "steam.reviews")
    Enrichment(store).public(
        PublicObservation(
            3000000,
            {"review_positive": 10, "review_negative": 0, "review_total": 10},
            1000,
            source="steam.reviews",
        )
    )
    with db.transaction(write=True) as c:
        if bad_scope == "missing":
            c.execute("DELETE FROM public_fields WHERE appid=3000000 AND field='review_scope'")
        elif bad_scope == "incompatible":
            c.execute(
                "UPDATE public_fields SET value=? WHERE appid=3000000 AND field='review_scope'",
                (json.dumps("purchase_type=1"),),
            )
        else:
            c.execute(
                "UPDATE public_fields SET conflicted=1 WHERE appid=3000000 AND field='review_scope'"
            )
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=summary())

    worker = EnrichmentJobs(
        store,
        EnrichmentAdapter(httpx.MockTransport(handler), clock=lambda: 2000.0),
        clock=lambda: 2000.0,
    )
    worker.run(worker.submit(store.trusted_actor(1), 1, 3000000, "reviews"))
    assert len(calls) == 1
    with db.transaction() as c:
        assert (
            c.execute("SELECT review_total FROM game_enrichment WHERE appid=3000000").fetchone()[0]
            == 100
        )
