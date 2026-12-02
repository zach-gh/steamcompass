"""Invented questionnaire records; no actual exported content or account identifiers."""

import hashlib
import io
import json
import sqlite3
import tarfile
from dataclasses import replace

import pytest

from steamcompass.community import Limits, evidence
from steamcompass.proton_cache import Source, build_generation, disposable_area
from steamcompass.proton_normalize import normalize
from steamcompass.records import ValidationError
from steamcompass.report_json import Reports

NOW = 1796100000


def report(**changes):
    r = {
        "app": {"steam": {"appId": 3000000}},
        "timestamp": 1796000000,
        "responses": {
            "variant": "official",
            "verdict": "yes",
            "installs": "yes",
            "opens": "yes",
            "startsPlay": "yes",
        },
        "systemInfo": {
            "os": "Synthetic Linux",
            "cpu": "Invented Intel",
            "gpu": "Invented AMD",
            "gpuDriver": "Mesa",
        },
    }
    r.update(changes)
    return r


def archive(tmp_path, records):
    body = json.dumps(records, ensure_ascii=True).encode()
    p = tmp_path / "invented.tar.gz"
    with tarfile.open(p, "w:gz", format=tarfile.USTAR_FORMAT) as t:
        info = tarfile.TarInfo("synthetic.json")
        info.size = len(body)
        t.addfile(info, io.BytesIO(body))
    return p, Source(
        "synthetic:questionnaire",
        hashlib.sha256(p.read_bytes()).hexdigest(),
        "synthetic.json",
        len(body),
    )


@pytest.mark.parametrize(
    "variant", ["official", "experimental", "ge", "older", "notListed", "native"]
)
def test_supported_generations_variants_no_inferred_version_or_tier(variant):
    r = report(responses={"variant": variant, "verdict": "yes"})
    o, reason = normalize(r, NOW)
    assert reason == "partial_fields" and o.generation == "questionnaire_2022"
    assert o.execution == ("native" if variant == "native" else "proton")
    assert o.version == "unknown" and o.outcome == "unknown"
    assert o.verdict == "yes"


@pytest.mark.parametrize("kind", ["steamPlay", "tinker"])
def test_legacy_contract_is_shape_based_not_timestamp(kind):
    r = report(
        responses={"type": kind, "flow": "proton", "protonVersion": "5.0-1"}, timestamp=1796000000
    )
    o, _ = normalize(r, NOW)
    assert o.generation == "questionnaire_2019" and o.execution == "proton"
    assert o.setup == ("out_of_box" if kind == "steamPlay" else "tinker")
    assert o.version == "5.0-1"


@pytest.mark.parametrize(
    "response",
    [{}, {"variant": "future"}, {"type": "future"}, {"variant": True}, {"variant": ["official"]}],
)
def test_unresolved_never_guessed(response):
    assert normalize(report(responses=response), NOW)[0] is None


@pytest.mark.parametrize("stamp", [True, float("inf"), float("nan"), 1, NOW + 86401, 1796000000001])
def test_bad_time_unknown_and_units(stamp):
    assert normalize(report(timestamp=stamp), NOW)[0] is None


def test_optional_missing_conflicts_and_unknown_context():
    o, _ = normalize(
        report(
            responses={
                "variant": "native",
                "protonVersion": "10.0-1",
                "verdict": False,
                "installs": "no",
                "opens": "yes",
            },
            systemInfo={},
        ),
        NOW,
    )
    assert o.conflict and o.version == "unknown" and o.verdict == "unknown"
    assert o.os == o.cpu == o.gpu == o.driver == "unknown"
    old, _ = normalize(report(timestamp=1796000000000, responses={"type": "steamPlay"}), NOW)
    assert old.stamp == 1796000000
    o, _ = normalize(
        report(
            systemInfo={
                "os": "Arch Linux",
                "gpu": "AMD NVIDIA",
                "cpu": "Intel",
                "gpuDriver": "Mesa",
            }
        ),
        NOW,
    )
    assert o.os == "linux" and o.gpu == "unknown" and o.cpu == "intel"


@pytest.mark.parametrize(
    "number", [b"9223372036854775808", b"1e9999", b"-1e9999", b"1e-9999", b"1" * 5000]
)
def test_typed_parser_numeric_contract_fatal(number):
    with pytest.raises(ValidationError, match="numeric"):
        list(Reports(io.BytesIO(b'[{"number":' + number + b"}]")))


def test_occurrences_canonical_and_coarse_do_not_conflate(tmp_path):
    one = report()
    p, s = archive(tmp_path, [one, one, dict(one, notes="invented private text")])
    m = build_generation(p, tmp_path / "cache", s, now=NOW)
    assert m["counts"]["total"] == m["counts"]["partial_fields"] == 3
    assert m["counts"]["distinct_content"] == 2 and m["counts"]["repeated_content"] == 1
    assert m["counts"]["coarse_distinct"] == 1 and m["coarse_repeated"] == 2
    assert m["group_population"] == 3 and m["group_distinct_population"] == 2
    e = evidence(tmp_path / "cache", 3000000, NOW)
    assert e["total"] == 3 and e["distinct_content"] == 2 and e["field_only"]
    assert "unqualified" in e["state"] and e["counts"]["works"] is None
    data = (tmp_path / "cache/reports.sqlite3").read_bytes()
    assert b"invented private text" not in data and b"notes" not in data
    with sqlite3.connect(tmp_path / "cache/reports.sqlite3") as c:
        assert (
            c.execute("SELECT name FROM sqlite_master WHERE name IN ('seen','coarse')").fetchall()
            == []
        )


def test_replacement_not_append_old_reader_and_failed_semantic_policy(tmp_path):
    p, s = archive(tmp_path, [report(), report()])
    cache = tmp_path / "cache"
    build_generation(p, cache, s, now=NOW)
    reader = sqlite3.connect(cache / "reports.sqlite3")
    reader.execute("BEGIN")
    assert reader.execute("SELECT sum(n) FROM groups").fetchone()[0] == 2
    p, s = archive(tmp_path, [report()])
    build_generation(p, cache, s, now=NOW)
    assert reader.execute("SELECT sum(n) FROM groups").fetchone()[0] == 2
    reader.close()
    before = (cache / "reports.sqlite3").read_bytes()
    p, s = archive(tmp_path, [report(), report(responses={})])
    m = build_generation(p, cache, s, now=NOW)
    assert not m["publication_eligible"] and m["counts"]["semantic_unqualified"] == 1
    assert (cache / "reports.sqlite3").read_bytes() == before
    assert not list(cache.glob(".stage-*"))


def test_oversized_policy_counting_and_prior_retained(tmp_path):
    p, s = archive(tmp_path, [report()])
    cache = tmp_path / "cache"
    build_generation(p, cache, s, now=NOW)
    before = (cache / "reports.sqlite3").read_bytes()
    p, s = archive(tmp_path, [report(notes="x" * 131072), report()])
    m = build_generation(p, cache, s, now=NOW)
    assert (
        m["counts"]["total"] == 2 and m["counts"]["materialized"] == m["counts"]["oversized"] == 1
    )
    assert not m["publication_eligible"] and (cache / "reports.sqlite3").read_bytes() == before
    p, s = archive(tmp_path, [report(notes="x" * 131072)] + [report()] * 999)
    m = build_generation(p, cache, s, now=NOW)
    assert m["publication_eligible"] and evidence(cache, 3000000, NOW)["total"] == 999


def test_no_real_activation_and_manifest_privacy(tmp_path):
    p, s = archive(tmp_path, [report()])
    real = replace(s, identity="real:qualification")
    with pytest.raises(ValidationError, match="activation"):
        build_generation(p, tmp_path / "ordinary", real, now=NOW)
    with disposable_area() as area:
        m = build_generation(p, area, real, now=NOW)
        assert m["publication_eligible"]
        assert evidence(area.path / "licensed-cache", 3000000, NOW) is None
        assert not any(
            word in json.dumps(m) for word in ("session", "SteamID", "notes", "ownership")
        )
    assert not area.path.exists()


@pytest.mark.parametrize("failure", ["interrupt", "checksum", "storage", "replace", "fsync"])
def test_failure_rollback_cleanup(tmp_path, monkeypatch, failure):
    import steamcompass.proton_cache as module

    p, s = archive(tmp_path, [report()])
    cache = tmp_path / "cache"
    build_generation(p, cache, s, now=NOW)
    before = (cache / "reports.sqlite3").read_bytes()
    kw = {}
    if failure == "interrupt":

        def stop(n):
            raise KeyboardInterrupt()

        kw["checkpoint"] = stop
    elif failure == "checksum":
        s = replace(s, sha256="0" * 64)
    elif failure == "storage":
        kw["limits"] = replace(Limits(), storage=4096)
    elif failure == "replace":

        def stop(*a):
            raise OSError("invented failure")

        monkeypatch.setattr(module.os, "replace", stop)
    else:
        fsync = module.os.fsync
        calls = []

        def stop(fd):
            calls.append(fd)
            if len(calls) == 2:
                raise OSError("invented fsync failure")
            return fsync(fd)

        monkeypatch.setattr(module.os, "fsync", stop)
    with pytest.raises((ValidationError, OSError, KeyboardInterrupt)):
        build_generation(p, cache, s, now=NOW, **kw)
    assert (cache / "reports.sqlite3").read_bytes() == before and not list(cache.glob(".stage-*"))


def test_deterministic_json_differential_and_key_budget():
    import random

    rng = random.Random(2301)

    def value(depth):
        options = [None, True, False, rng.randint(-100000, 100000), rng.random(), 'é😀"\\}{,[]']
        if depth:
            options += [[value(depth - 1) for _ in range(3)], {"x": value(depth - 1)}]
        return rng.choice(options)

    for _ in range(100):
        r = {"nested": value(3), "integer": rng.randint(-(2**50), 2**50)}
        encoded = json.dumps([r], ensure_ascii=False, separators=(",", ":")).encode()
        assert list(Reports(io.BytesIO(encoded))) == json.loads(encoded)


def test_variant_and_appid_conflicts(tmp_path):
    r = report(app={"steam": {"appId": 3000000, "id": 3000001}})
    assert normalize(r, NOW)[0] is None
    o, _ = normalize(report(responses={"variant": "official", "type": "steamPlay"}), NOW)
    assert o.conflict


def test_browse_during_new_generation_staging(tmp_path):
    p, s = archive(tmp_path, [report()])
    cache = tmp_path / "cache"
    build_generation(p, cache, s, now=NOW)
    p, s = archive(tmp_path, [report()] * 1100)
    observed = []

    def read(n):
        observed.append(evidence(cache, 3000000, NOW)["total"])

    m = build_generation(p, cache, s, now=NOW, checkpoint=read)
    assert observed and all(n == 1 for n in observed) and m["group_population"] == 1100
    assert evidence(cache, 3000000, NOW)["total"] == 1100


@pytest.mark.parametrize("failure", ["network", "interrupt", "digest", "member", "pipeline"])
def test_semantic_request_consumption_no_retry_and_old_ledgers(tmp_path, monkeypatch, failure):
    from tests.test_b_continuation import packed, pin
    from tools import qualify_semantic as q

    data, size = packed([report()])
    ledger = tmp_path / "semantic.json"
    old = tmp_path / "old.json"
    old.write_bytes(b'{"unchanged":true}')
    monkeypatch.setattr(q, "OLD", (old,))
    monkeypatch.setattr(q, "PIN", pin("november", "reports_nov1_2026.tar.gz", data, 2))
    monkeypatch.setattr(q, "limits", lambda: None)
    calls = []

    class Response:
        status = 200
        headers = {}

        def __init__(self, url):
            self.url = url
            self.body = io.BytesIO(data if failure != "digest" else b"wrong")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.body.close()

        def geturl(self):
            return self.url

        def read(self, n):
            return self.body.read(n)

    def fetch(url, timeout):
        assert json.loads(ledger.read_text())["request_count"] == 1
        calls.append(url)
        if failure == "network":
            raise OSError("never publish error payload")
        if failure == "interrupt":
            raise KeyboardInterrupt()
        return Response(url)

    monkeypatch.setattr(q, "open_response", fetch)
    if failure == "pipeline":
        monkeypatch.setattr(
            q.base,
            "member_pin",
            lambda p: {
                "name": "reports_piiremoved.json",
                "bytes": 536876505,
                "type": "regular JSON",
            },
        )

        def stop(*args, **kwargs):
            raise ValidationError("synthetic pipeline stop")

        monkeypatch.setattr(q, "build_generation", stop)
    result = q.run(ledger)
    assert result["status"] == "stopped" and result["request_count"] == len(calls) == 1
    assert result["temporary_directory_removed"] and result["original_ledgers_unchanged"]
    assert old.read_bytes() == b'{"unchanged":true}' and "never publish" not in ledger.read_text()
    with pytest.raises(SystemExit, match="cannot be renewed"):
        q.run(ledger)
    assert len(calls) == 1


def test_corrupt_manifest_valid_json_fails_closed(tmp_path):
    p, s = archive(tmp_path, [report()])
    cache = tmp_path / "cache"
    build_generation(p, cache, s, now=NOW)
    with sqlite3.connect(cache / "reports.sqlite3") as c:
        c.execute("UPDATE manifest SET value='[]'")
    assert evidence(cache, 3000000, NOW) is None


def test_disposable_destination_cannot_target_ordinary_directory(tmp_path):
    from steamcompass.proton_cache import QualificationArea

    p, s = archive(tmp_path, [report()])
    with pytest.raises(ValidationError, match="inactive disposable"):
        build_generation(
            p, QualificationArea(tmp_path / "ordinary"), replace(s, identity="real:test"), now=NOW
        )
    assert not (tmp_path / "ordinary").exists()


def test_numeric_failure_diagnostics_remain_redacted_and_actionable(tmp_path):
    from tools.qualify_semantic import safe_label

    r = report()
    r["arbitrary_private_name"] = float("inf")
    p, s = archive(tmp_path, [r])
    d = {}
    with pytest.raises(ValidationError):
        build_generation(p, tmp_path / "cache", s, now=NOW, diagnostics=d)
    assert d["compressed_position"] and d["expanded_position"] and d["json_member_position"]
    assert d["nesting_depth"] >= 1 and d["emitted_record_lower_bound"] == 0
    assert "arbitrary_private_name" not in json.dumps(d)
    assert (
        safe_label(ValidationError("unsafe materialized numeric value"))
        == "unsafe materialized numeric value"
    )
    assert safe_label(ValidationError("private upstream payload")) == "validation failure"


def test_grammar_valid_numeric_rejection_is_not_json_syntax_failure():
    p = Reports(io.BytesIO(b'[{"n":1e9999}]'))
    with pytest.raises(ValidationError, match="numeric"):
        list(p)
    assert p.stats["numeric_failures"] == 1 and p.stats["syntax_failures"] == 0
    assert p.stats["materialized"] == 0
