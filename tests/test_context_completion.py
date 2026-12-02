"""Authored synthetic context-policy and final integration regressions."""

import copy
import json
import sqlite3

import pytest

from steamcompass.community import cache_path, evidence
from steamcompass.library import Browse, browse_data
from steamcompass.proton_cache import build_generation, context_policy, validate_manifest
from steamcompass.records import ValidationError
from tests.test_phase2b_library import ready as ready
from tests.test_proton_normalization import NOW, archive, report


@pytest.mark.parametrize(
    "materialized,excluded,passes",
    [
        (999, 1, False),
        (1000, 1, True),
        (1001, 1, True),
        (1000000, 1000, True),
        (999999, 1000, False),
        (1000001, 1001, False),
        (400903, 237, True),
    ],
)
def test_independent_context_thresholds(materialized, excluded, passes):
    assert context_policy(materialized, excluded) is passes


def test_supported_conflicted_unknown_populations_and_exclusion_reasons(tmp_path):
    valid = report()
    conflict = report(
        responses={"variant": "official", "type": "steamPlay", "installs": "no", "opens": "yes"}
    )
    unsupported = report(responses={"type": "undocumented"})
    p, s = archive(tmp_path, [valid] * 2998 + [conflict, unsupported])
    m = build_generation(p, tmp_path / "cache", s, now=NOW)
    c = m["counts"]
    assert m["publication_eligible"] and c["materialized"] == 3000
    assert c["partial_fields"] == 2999 and c["usable_context"] == 2998
    assert c["semantic_unqualified"] == 1 and c["conflicting"] == 1 and c["context_excluded"] == 2
    assert m["group_population"] == 2998 and m["unknown_outcomes"] == 2998
    assert m["conflict_reasons"] == {
        "legacy_type_in_variant_contract": 1,
        "installation_chain_conflict": 1,
    }
    with sqlite3.connect(tmp_path / "cache/reports.sqlite3") as conn:
        assert conn.execute("SELECT count(*) FROM groups WHERE conflict<>0").fetchone()[0] == 0
    e = evidence(tmp_path / "cache", 3000000, NOW)
    assert e["total"] == 2998 and e["distinct_content"] == 1
    assert e["dataset_conflicted"] == e["dataset_unqualified"] == 1
    assert e["contexts"][0]["execution"] == "proton" and e["counts"]["works"] is None


def test_absolute_context_exclusions_stop_early_and_retain_previous(tmp_path):
    cache = tmp_path / "cache"
    p, s = archive(tmp_path, [report()])
    build_generation(p, cache, s, now=NOW)
    before = (cache / "reports.sqlite3").read_bytes()
    d = {}
    p, s = archive(tmp_path, [report(responses={})] * 1002)
    with pytest.raises(ValidationError, match="context exclusion count"):
        build_generation(p, cache, s, now=NOW, diagnostics=d)
    assert d["partial_counts"]["context_excluded"] == 1001 and d["partial_counts"]["total"] == 1001
    assert (cache / "reports.sqlite3").read_bytes() == before and not list(cache.glob(".stage-*"))


def test_completed_percentage_holds_prior_generation(tmp_path):
    cache = tmp_path / "cache"
    p, s = archive(tmp_path, [report()])
    build_generation(p, cache, s, now=NOW)
    before = (cache / "reports.sqlite3").read_bytes()
    p, s = archive(tmp_path, [report()] * 998 + [report(responses={})])
    m = build_generation(p, cache, s, now=NOW)
    assert m["counts"]["total"] == 999 and not m["context_policy"]["passed"]
    assert not m["publication_eligible"] and (cache / "reports.sqlite3").read_bytes() == before


@pytest.mark.parametrize(
    "mutation",
    [
        "transform",
        "source",
        "counts",
        "policy",
        "license",
        "eligible",
        "extra_table",
        "group_count",
    ],
)
def test_manifest_integrity_and_fail_closed_reads(tmp_path, mutation):
    cache = tmp_path / "cache"
    p, s = archive(tmp_path, [report()])
    m = build_generation(p, cache, s, now=NOW)
    altered = copy.deepcopy(m)
    if mutation == "transform":
        altered["transform"] = "unrecognized"
    elif mutation == "source":
        altered["source"]["sha256"] = "invalid"
    elif mutation == "counts":
        altered["counts"]["usable_context"] += 1
    elif mutation == "policy":
        altered["context_policy"]["passed"] = False
    elif mutation == "license":
        altered["database_license"] = "invalid"
    elif mutation == "eligible":
        altered["distinct_eligible_canonical"] += 1
    with sqlite3.connect(cache / "reports.sqlite3") as conn:
        if mutation == "extra_table":
            conn.execute("CREATE TABLE private_sessions(secret TEXT)")
        if mutation == "group_count":
            conn.execute("UPDATE groups SET n=n+1")
        conn.execute("UPDATE manifest SET value=?", (json.dumps(altered),))
        with pytest.raises(ValidationError, match="manifest"):
            validate_manifest(conn, altered, full=True)
    if mutation not in ("extra_table", "group_count"):
        assert evidence(cache, 3000000, NOW) is None


@pytest.mark.parametrize(
    "choice,expected",
    [
        ("context", 1),
        ("outcomes_unknown", 1),
        ("qualified_outcomes", 0),
        ("compatible", 0),
        ("mixed", 0),
        ("unknown", 11),
    ],
)
def test_context_cannot_be_positive_outcome_evidence(ready, tmp_path, choice, expected):
    db, store, auth, token, _ = ready
    p, s = archive(tmp_path, [report()] * 3)
    build_generation(p, cache_path(db.path), s, now=auth.clock())
    data = browse_data(store, auth, token, "1", Browse(filters={"community": choice}))
    assert data["count"] == expected


def test_obsolete_context_and_global_health_are_distinct(ready, tmp_path):
    from steamcompass.dashboard import overview_data

    db, store, auth, token, _ = ready
    p, s = archive(tmp_path, [report(timestamp=1400000000)] * 3)
    build_generation(p, cache_path(db.path), s, now=auth.clock())
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"community": "context"}))["count"] == 0
    )
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"community": "obsolete"}))["count"]
        == 1
    )
    assert (
        browse_data(store, auth, token, "1", Browse(filters={"community": "outcomes_unknown"}))[
            "count"
        ]
        == 1
    )
    h = overview_data(store, auth, token, "1")["community_health"]
    assert h["counts"]["usable_context"] == 3 and "profile" not in json.dumps(h)


@pytest.mark.parametrize("mode", ["success", "network", "interrupt", "digest"])
def test_final_qualification_one_request_publication_and_cleanup(tmp_path, monkeypatch, mode):
    import io

    from tests.test_b_continuation import packed, pin
    from tools import qualify_context as q

    data, size = packed([report(), report()])
    output = tmp_path / "final.json"
    old = tmp_path / "old.json"
    old.write_bytes(b'{"unchanged":true}\n')
    monkeypatch.setattr(q, "OLD", (old,))
    monkeypatch.setattr(q, "limits", lambda: None)
    monkeypatch.setattr(q, "PIN", pin("november", "reports_nov1_2026.tar.gz", data, 2))
    monkeypatch.setattr(
        q, "MEMBER", {"name": "reports_piiremoved.json", "bytes": size, "type": "regular JSON"}
    )

    def prior(directory, count):
        path, source = archive(directory, [report()])
        return path, source

    monkeypatch.setattr(q, "fixture", prior)
    calls = []

    class Response:
        status = 200
        headers = {}

        def __init__(self, url):
            self.url = url
            self.body = io.BytesIO(data if mode != "digest" else b"wrong")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.body.close()

        def geturl(self):
            return self.url

        def read(self, n):
            return self.body.read(n)

    def fetch(url, timeout):
        assert json.loads(output.read_text())["request_count"] == 1
        calls.append(url)
        if mode == "network":
            raise OSError("never include payload")
        if mode == "interrupt":
            raise KeyboardInterrupt()
        return Response(url)

    monkeypatch.setattr(q, "open_response", fetch)
    result = q.run(output)
    assert len(calls) == result["request_count"] == 1
    assert result["status"] == ("complete" if mode == "success" else "stopped")
    assert result["original_ledgers_unchanged"] and result["temporary_directory_removed"]
    if mode == "success":
        assert result["disposable_cache_published"] and not result["ordinary_cache_activated"]
        assert result["publication_readback"]["actual_replacement"]
        assert result["publication_readback"]["old_reader_preserved"]
        assert result["publication_readback"]["ordinary_selection_refused"]
        assert result["publication_readback"]["published_usable_population"] == 2
    with pytest.raises(SystemExit, match="cannot be renewed"):
        q.run(output)
    assert len(calls) == 1 and "never include payload" not in output.read_text()
