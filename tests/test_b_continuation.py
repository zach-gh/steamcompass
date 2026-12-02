"""Invented archives only. Complete pre-dispatch checks for SC-2B-Q01–Q05."""

import hashlib
import io
import json
import os
import sqlite3
import tarfile

import pytest

from tools import continue_protondb as continuation
from tools import qualify_protondb as base
from tools.protondb_digests import Digests
from tools.protondb_fields import field_types
from tools.qualification_io import QualificationStop


def record(**changes):
    return {
        "app": {"steam": 1234},
        "timestamp": 1700000000,
        "responses": {"variant": "official", "verdict": "yes"},
        "systemInfo": {
            "os": "Synthetic Linux",
            "gpu": "Invented AMD",
            "cpu": "Invented Intel",
            "gpuDriver": "Invented Mesa",
        },
        **changes,
    }


def packed(records=None, raw=None):
    body = json.dumps(records or [record()]).encode() if raw is None else raw
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w:gz", format=tarfile.USTAR_FORMAT) as tar:
        info = tarfile.TarInfo("reports_piiremoved.json")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    return result.getvalue(), len(body)


def pin(label, name, body, mask):
    blob = hashlib.sha1(
        b"blob " + str(len(body)).encode() + b"\0" + body, usedforsecurity=False
    ).hexdigest()
    return label, name, len(body), blob, hashlib.sha256(body).hexdigest(), mask


@pytest.fixture
def harness(tmp_path, monkeypatch):
    first, size = packed()
    second, second_size = packed([record(timestamp=1700000001)])
    pins = (
        pin("october", "reports_oct1_2026.tar.gz", first, 1),
        pin("november", "reports_nov1_2026.tar.gz", second, 2),
    )
    original = tmp_path / "old.json"
    original.write_bytes(b'{"status":"stopped","unchanged":true}\n')
    reviews = tmp_path / "a.json"
    reviews.write_bytes(b'{"requests":8,"unchanged":true}\n')
    monkeypatch.setattr(continuation, "ORIGINAL", original)
    monkeypatch.setattr(continuation, "REVIEW_LEDGER", reviews)
    monkeypatch.setattr(continuation, "PINS", pins)
    monkeypatch.setattr(
        continuation,
        "OCTOBER_MEMBER",
        {"name": "reports_piiremoved.json", "bytes": size, "type": "regular JSON"},
    )
    monkeypatch.setattr(continuation, "NOVEMBER_MEMBER_BYTES", second_size)
    monkeypatch.setattr(continuation, "limits", lambda: None)
    monkeypatch.setattr(continuation.time, "sleep", lambda s: None)
    monkeypatch.setattr(
        continuation.shutil, "disk_usage", lambda p: type("Space", (), {"free": 3 * 1024**3})()
    )
    requests = []
    state = {"error": None, "bodies": [first, second]}
    output = tmp_path / "continuation.json"

    class Response:
        status = 200
        headers = {}

        def __init__(self, url, body):
            self.url = url
            self.body = io.BytesIO(body)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.body.close()

        def geturl(self):
            return self.url

        def read(self, size):
            return self.body.read(size)

    def fetch(url, timeout):
        ledger = json.loads(output.read_text())
        assert ledger["request_count"] == len(requests) + 1
        assert ledger["archives"][-1]["acquisition_attempts"][0]["state"] == "intent"
        requests.append(url)
        if state["error"] is not None:
            raise state["error"]
        return Response(url, state["bodies"][len(requests) - 1])

    monkeypatch.setattr(continuation, "open_response", fetch)
    return output, requests, state, original, reviews, pins


def test_q01_all_established_october_and_november_pins():
    oct_pin, nov_pin = continuation.PINS
    # Reviewed public immutable identity, not a credential.
    # pragma: allowlist nextline secret
    assert base.COMMIT == "beb766004cd58e386e59e85e86f5212728f86a63"
    assert oct_pin[1:5] == (
        "reports_oct1_2026.tar.gz",
        71531147,
        # Reviewed public immutable identity, not a credential.
        # pragma: allowlist nextline secret
        "7464b5d6d382ca525b80bcbd20cefc16bb35f4ba",
        # Reviewed public immutable identity, not a credential.
        # pragma: allowlist nextline secret
        "6f08003de88ede39f30c5040849072f59cb723ef9768851645edb34e4e45dbd6",
    )
    assert continuation.OCTOBER_MEMBER == {
        "name": "reports_piiremoved.json",
        "bytes": 529417993,
        "type": "regular JSON",
    }
    assert nov_pin[1:5] == (
        "reports_nov1_2026.tar.gz",
        72586929,
        # Reviewed public immutable identity, not a credential.
        # pragma: allowlist nextline secret
        "f7cc83789b70458f5bae84fbce59fa14099db918",
        # Reviewed public immutable identity, not a credential.
        # pragma: allowlist nextline secret
        "1b32ce9a5a2a6568549109b11625fa27bab840060b1623a68c3ee6ab593f4101",
    )
    assert continuation.NOVEMBER_MEMBER_BYTES == 536876505


def test_q02_success_conditional_november_and_preserved_ledgers(harness):
    output, requests, state, original, reviews, _ = harness
    before = (original.read_bytes(), reviews.read_bytes())
    result = continuation.run(output)
    assert result["status"] == "complete" and result["request_count"] == 2
    assert requests[0].endswith("reports_oct1_2026.tar.gz") and requests[1].endswith(
        "reports_nov1_2026.tar.gz"
    )
    assert (
        result["original_ledgers_unchanged"]
        and (original.read_bytes(), reviews.read_bytes()) == before
    )
    assert result["temporary_directory_removed"] and not result["cache_activated"]
    with pytest.raises(SystemExit, match="cannot be renewed"):
        continuation.run(output)
    assert len(requests) == 2


@pytest.mark.parametrize("failure", ["network", "interrupt", "digest", "member", "parse"])
def test_q02_failure_consumes_once_no_november_and_no_repeat(harness, monkeypatch, failure):
    output, requests, state, original, reviews, pins = harness
    before = (original.read_bytes(), reviews.read_bytes())
    if failure == "network":
        state["error"] = OSError("invented private upstream error")
    if failure == "interrupt":
        state["error"] = KeyboardInterrupt()
    if failure == "digest":
        state["bodies"][0] = b"incorrect bytes"
    if failure == "member":
        monkeypatch.setattr(
            continuation,
            "OCTOBER_MEMBER",
            {"name": "wrong.json", "bytes": 2, "type": "regular JSON"},
        )
    if failure == "parse":
        payload, size = packed(
            raw=b'[{"app":{"steam":1234},"private":"' + b"x" * (128 * 1024) + b'"}]'
        )
        state["bodies"][0] = payload
        monkeypatch.setattr(continuation, "PINS", (pin("october", pins[0][1], payload, 1), pins[1]))
        monkeypatch.setattr(
            continuation,
            "OCTOBER_MEMBER",
            {"name": "reports_piiremoved.json", "bytes": size, "type": "regular JSON"},
        )
    result = continuation.run(output)
    assert result["status"] == "stopped" and result["request_count"] == len(requests) == 1
    assert result["temporary_directory_removed"]
    assert (original.read_bytes(), reviews.read_bytes()) == before
    assert "invented private" not in output.read_text()
    if failure == "parse":
        diag = result["archives"][0]["diagnostics"]
        assert result["failure_label"] == "report size exceeded"
        assert diag["stage"] == "records" and diag["record_bytes"] == 128 * 1024 + 1
        assert diag["compressed_position"] > 0 and diag["expanded_position"] > 0
        assert diag["json_member_position"] > 0 and diag["emitted_record_lower_bound"] == 0
        assert diag["VmRSS"] > 0 and diag["VmHWM"] >= diag["VmRSS"]
        assert diag["database_observed_high_water"] >= diag["database_file_bytes"]
    with pytest.raises(SystemExit):
        continuation.run(output)
    assert len(requests) == 1


def test_q02_helper_rejects_consumed_authority_and_november_before_october(harness, tmp_path):
    output, requests, state, _, _, pins = harness
    row = {"acquisition_attempts": [{"state": "intent"}]}
    with pytest.raises(QualificationStop, match="exhausted"):
        continuation.acquire_once(tmp_path, pins[0], row, {"request_count": 1}, output)
    with pytest.raises(QualificationStop, match="October not complete"):
        continuation.acquire_once(
            tmp_path,
            pins[1],
            {"acquisition_attempts": []},
            {"request_count": 0, "archives": [{"state": "stopped"}]},
            output,
        )
    assert not requests


def test_q02_november_failure_retains_completed_october(harness):
    output, requests, state, *_ = harness
    state["bodies"][1] = b"bad november digest"
    result = continuation.run(output)
    assert result["status"] == "stopped" and result["request_count"] == 2
    assert result["archives"][0]["state"] == "complete"
    assert result["archives"][0]["counts"]["total"] == 1
    assert result["archives"][1]["state"] == "stopped" and result["temporary_directory_removed"]


def test_q04_optimized_matches_legacy_with_asymmetric_eligibility_and_repeats():
    c = sqlite3.connect(":memory:", autocommit=True)
    old = sqlite3.connect(":memory:", autocommit=True)
    old.execute(
        "CREATE TABLE hashes(kind INTEGER,digest BLOB,mask INTEGER,oct INTEGER,nov INTEGER,"
        "PRIMARY KEY(kind,digest)) WITHOUT ROWID"
    )
    store = Digests(c)
    # Eligibility can be asymmetric; coarse equivalence can unite different exact content.
    for mask, exact, coarse, eligible in [
        (1, b"a", b"x", True),
        (1, b"a", b"x", True),
        (1, b"b", b"x", True),
        (2, b"a", b"x", False),
        (2, b"a", b"x", False),
        (2, b"b", b"x", True),
        (2, b"c", b"y", True),
    ]:
        store.add(0, exact, mask)
        base.add_hash(old, 0, exact, mask)
        if eligible:
            store.add(1, coarse, mask)
            store.add(2, exact, mask)
            base.add_hash(old, 1, coarse, mask)
            base.add_hash(old, 2, exact, mask)
    for mask, col in ((1, "oct"), (2, "nov")):
        expected = {
            name: {
                "distinct": old.execute(
                    f"SELECT count(*) FROM hashes WHERE kind=? AND {col}>0", (i,)
                ).fetchone()[0],
                "duplicate_occurrences": old.execute(
                    f"SELECT coalesce(sum({col}-1),0) FROM hashes WHERE kind=? AND {col}>0", (i,)
                ).fetchone()[0],
            }
            for i, name in enumerate(
                ("exact_content", "coarse_equivalent", "eligible_exact_content")
            )
        }
        assert store.duplicates(mask) == expected
    expected = {
        name: {
            "both_exports": old.execute(
                "SELECT count(*) FROM hashes WHERE kind=? AND mask=3", (i,)
            ).fetchone()[0],
            "only_october": old.execute(
                "SELECT count(*) FROM hashes WHERE kind=? AND mask=1", (i,)
            ).fetchone()[0],
            "only_november": old.execute(
                "SELECT count(*) FROM hashes WHERE kind=? AND mask=2", (i,)
            ).fetchone()[0],
        }
        for i, name in enumerate(("exact_content", "coarse_equivalent", "eligible_exact_content"))
    }
    assert store.overlap() == expected
    assert c.execute("SELECT count(*) FROM exact").fetchone()[0] == 3
    assert old.execute("SELECT count(*) FROM hashes WHERE kind IN (0,2)").fetchone()[0] == 6
    c.close()
    old.close()


def test_q05_unknown_personal_looking_field_names_never_exported(tmp_path):
    source = record()
    source["Alice_Example"] = "invented person"
    source["responses"]["user_Zach_private"] = "invented value"
    source["systemInfo"]["NVIDIA_Unique_Serial"] = "fingerprint"
    fields = field_types(source)
    assert ("root.other_field", "string") in fields
    rendered = json.dumps(
        [{"field": path, "type": kind, "count": count} for (path, kind), count in fields.items()]
    )
    assert all(
        name not in rendered for name in ("Alice", "Zach", "Unique", "fingerprint", "invented")
    )
    assert ("responses.variant", "string") in fields
    # Check the complete analyzer output, not only the field-name helper.
    packed_data, size = packed([source])
    path = tmp_path / "synthetic.tar.gz"
    path.write_bytes(packed_data)
    c = sqlite3.connect(tmp_path / "analysis.sqlite3", autocommit=True)
    try:
        store = Digests(c)
        c.execute("CREATE TABLE apps(appid INTEGER PRIMARY KEY,mask INTEGER)")
        row = {}
        base.analyze(
            path, base.member_pin(path), c, os.urandom(32), 1, row, tmp_path, digests=store
        )
        rendered = json.dumps(row)
        assert all(
            name not in rendered for name in ("Alice", "Zach", "Unique", "fingerprint", "invented")
        )
    finally:
        c.close()
