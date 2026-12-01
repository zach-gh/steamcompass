"""Authored synthetic inputs only; no network or retained provider content."""

import io
import json
import sqlite3
import tarfile
import time
import tracemalloc

import pytest

from steamcompass.community import Bounded
from steamcompass.records import ValidationError
from tests.test_b_continuation import packed, pin, record
from tools import qualify_protondb as base
from tools import quarantine_protondb as run
from tools.protondb_digests import Digests
from tools.qualification_io import QualificationStop, deadline
from tools.quarantine_json import LIMIT, Reports


def parse(data, **kw):
    parser = Reports(io.BytesIO(data), **kw)
    return list(parser), parser


def sized(n):
    return b'{"x":"' + b"a" * (n - 8) + b'"}'


@pytest.mark.parametrize("size", [LIMIT - 1, LIMIT, LIMIT + 1, 4 * 1024 * 1024])
def test_qr_boundary_and_token(size):
    body = sized(size)
    values, p = parse(b"[" + body + b",{}]")
    assert len(body) == size
    assert (values[0] is None) == (size > LIMIT)
    assert values[1] == {}
    assert p.stats["encountered"] == 2
    assert p.stats["oversized"] == int(size > LIMIT)
    assert p.stats["materialized"] + p.stats["oversized"] == 2
    assert p.stats["syntax_failures"] == 0
    if size > LIMIT:
        assert p.stats["oversized_min_bytes"] == p.stats["oversized_max_bytes"] == size


@pytest.mark.parametrize(
    "pieces",
    [
        [LIMIT + 1, 20, LIMIT + 2],
        [LIMIT + 1, LIMIT + 2, 20],
        [20, LIMIT + 1, LIMIT + 2],
    ],
)
def test_qr_first_last_and_consecutive(pieces):
    values, p = parse(b"[" + b",".join(sized(n) for n in pieces) + b"]")
    assert len(values) == p.stats["encountered"] == 3
    assert p.stats["oversized"] == 2 and p.stats["materialized"] == 1


@pytest.mark.parametrize("chunk", [1, 2, 3, 7, 8192])
def test_qr_nested_escape_utf8_delimiters(chunk):
    r = {
        "nested": [[{"x": 'a"\\\n},{[]é😀' * 15000}]],
        "number": -1.25e-20,
        "bool": True,
        "nil": None,
    }
    data = json.dumps([r, {"after": "é😀"}], ensure_ascii=False).encode()

    class Chunks(io.BytesIO):
        def read(self, n):
            return super().read(min(n, chunk))

    p = Reports(Chunks(data))
    assert list(p) == [None, {"after": "é😀"}]
    assert p.stats["oversized"] == 1


@pytest.mark.parametrize(
    "bad",
    [
        b'[{"x":"\xff"}]',
        b'[{"x":"\xc0\x80"}]',
        b'[{"x":"\xed\xa0\x80"}]',
        b'[{"x":"\\z"}]',
        b'[{"x":"\\u12zz"}]',
        b'[{"x":"\n"}]',
        b'[{"x":01}]',
        b'[{"x":1.}]',
        b'[{"x":1e+}]',
        b'[{"x":-}]',
        b'[{"x":NaN}]',
        b'[{"x":Infinity}]',
        b'[{"x":truee}]',
        b'[{"x":null,}]',
        b'[{"x":[1,]}]',
        b'[{"x" 1}]',
        b"[{},]",
        b"[1]",
        b"{}",
        b"[]x",
        b'[{"x":"unfinished',
        b'[{"x":[]}',
    ],
)
def test_qr_malformed_is_fatal(bad):
    with pytest.raises(ValidationError):
        parse(bad)


@pytest.mark.parametrize("suffix", [b'"', b'\\z"}', b'\xff"}', b'",}', b'", "x":1}', b'"}x'])
def test_qr_malformed_or_duplicate_oversized_fatal(suffix):
    p = Reports(io.BytesIO(b'[{"x":"' + b"a" * (LIMIT + 10) + suffix + b"]"))
    with pytest.raises(ValidationError):
        list(p)
    assert p.stats["syntax_failures"] == 1
    assert p.stats["oversized"] == int(suffix == b'"}x')


@pytest.mark.parametrize(
    "data",
    [
        b'[{"x":1,"\\u0078":2}]',
        b'[{"x":"' + b"a" * LIMIT + b'","n":{"a":1,"a":2}}]',
        b'[{"x":' + b"[" * 16 + b"0" + b"]" * 16 + b"}]",
    ],
)
def test_qr_duplicates_and_depth(data):
    with pytest.raises(ValidationError):
        parse(data)


def test_qr_exact_duplicate_tracking_budget():
    # Too many distinct keys and one overlong key must fail, not lose duplicate tracking.
    for data in [
        json.dumps([{str(i): 0 for i in range(2000)}]).encode(),
        b'[{"' + b"x" * LIMIT + b'":0}]',
    ]:
        with pytest.raises(QualificationStop, match="duplicate-key tracking"):
            parse(data)


def test_qr_thresholds_and_count():
    for total, accept in [(999, False), (1000, True), (1001, True)]:
        _, p = parse(b"[" + sized(LIMIT + 1) + b",{}" * (total - 1) + b"]")
        assert p.accepted() == accept
    _, p = parse(b"[" + b",".join([sized(9)] * 1000) + b"]", limit=8)
    assert p.stats["oversized"] == 1000
    with pytest.raises(QualificationStop, match="exclusion count"):
        parse(b"[" + b",".join([sized(9)] * 1001) + b"]", limit=8)
    with pytest.raises(QualificationStop, match="record count"):
        parse(b"[{},{},{}]", maximum=2)
    with pytest.raises(ValidationError, match="byte budget"):
        list(Reports(Bounded(io.BytesIO(b"[" + sized(LIMIT + 1) + b"]"), 10000)))


class Generated:
    """Generate a single string without ever holding its full contents."""

    def __init__(self, n):
        self.n = n
        self.head = b'[{"x":"'
        self.tail = b'"},{}]'

    def read(self, size):
        assert 0 < size <= 8192
        if self.head:
            data, self.head = self.head[:size], self.head[size:]
            return data
        if self.n:
            take = min(self.n, size)
            self.n -= take
            return b"a" * take
        data, self.tail = self.tail[:size], self.tail[size:]
        return data


def test_qr_generated_32mib_token_constant_memory_and_backend_isolation(monkeypatch):
    calls = []
    original = json.loads

    def guarded(data, *a, **kw):
        assert len(data) <= LIMIT
        calls.append(len(data))
        return original(data, *a, **kw)

    monkeypatch.setattr(json, "loads", guarded)
    peaks = []
    for n in (2 * 1024**2, 32 * 1024**2):
        tracemalloc.start()
        p = Reports(Generated(n))
        assert list(p) == [None, {}]
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peaks.append(peak)
        assert p.stats["oversized_max_bytes"] == n + 8
    assert max(peaks) < 2 * 1024**2 and abs(peaks[1] - peaks[0]) < 512 * 1024
    assert max(calls) <= LIMIT


def test_qr_deadline_and_monitor():
    with pytest.raises(QualificationStop, match="wall deadline"):
        with deadline(0.001):
            list(Reports(Generated(32 * 1024**2)))

    def monitor():
        raise QualificationStop("RSS ceiling exceeded")

    with pytest.raises(QualificationStop, match="RSS"):
        list(Reports(Generated(2 * 1024**2), monitor=monitor))


def analyze(tmp_path, body, c, store, mask=1):
    data, _ = packed(raw=body)
    path = tmp_path / "input.tar.gz"
    path.write_bytes(data)
    row = {}
    base.analyze(
        path,
        base.member_pin(path),
        c,
        b"synthetic-key",
        mask,
        row,
        tmp_path,
        digests=store,
        quarantine=True,
    )
    return row


def test_qr_sustained_archive_accounting_and_overlap(tmp_path):
    c = sqlite3.connect(tmp_path / "analysis.sqlite3", autocommit=True)
    c.execute("PRAGMA journal_mode=MEMORY")
    store = Digests(c)
    c.execute("CREATE TABLE apps(appid INTEGER PRIMARY KEY,mask INTEGER)")
    ordinary = json.dumps(record()).encode()
    body = b"[" + sized(2 * 1024**2) + b"," + b",".join([ordinary] * 12000) + b"]"
    start = time.monotonic()
    first = analyze(tmp_path, body, c, store)
    second = analyze(tmp_path, body, c, store, 2)
    assert time.monotonic() - start < 60
    for r in (first, second):
        assert r["characterization_complete"] and r["quarantine_policy_passed"]
        assert r["counts"]["total"] == 12001
        assert r["counts"]["structurally_valid"] + r["counts"]["invalid"] == 12000
        assert r["counts"]["semantic_unqualified"] == 12000
        assert r["quarantine"]["materialized"] == 12000
        assert r["quarantine"]["oversized"] == 1
        assert r["analysis_population"]["exact_content"] == 12000
        assert r["duplicates"]["exact_content"] == {"distinct": 1, "duplicate_occurrences": 11999}
        assert r["appid_coverage"] == 1
    assert store.overlap()["exact_content"]["both_exports"] == 1
    c.close()


@pytest.fixture
def harness(tmp_path, monkeypatch):
    first, size = packed()
    second, size2 = packed()
    old = []
    for attr in ("ORIGINAL", "REVIEW_LEDGER", "DIAGNOSTIC_LEDGER"):
        p = tmp_path / (attr + ".json")
        p.write_bytes(b'{"old":true}\n')
        old.append(p)
        monkeypatch.setattr(run, attr, p)
    monkeypatch.setattr(
        run,
        "PINS",
        (pin("october", "oct.tar.gz", first, 1), pin("november", "nov.tar.gz", second, 2)),
    )
    monkeypatch.setattr(
        run,
        "OCTOBER_MEMBER",
        {"name": "reports_piiremoved.json", "bytes": size, "type": "regular JSON"},
    )
    monkeypatch.setattr(run, "NOVEMBER_MEMBER_BYTES", size2)
    monkeypatch.setattr(run, "limits", lambda: None)
    monkeypatch.setattr(run.time, "sleep", lambda n: None)
    requests = []
    state = {"bodies": [first, second]}
    output = tmp_path / "ledger.json"

    class Response:
        status = 200
        headers = {}

        def __init__(self, data, url):
            self.body, self.url = io.BytesIO(data), url

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.body.close()

        def geturl(self):
            return self.url

        def read(self, size):
            if state.get("interrupt"):
                raise KeyboardInterrupt()
            return self.body.read(size)

    def fetch(url, timeout):
        persisted = json.loads(output.read_text())
        assert persisted["request_count"] == len(requests) + 1
        assert persisted["archives"][-1]["acquisition_attempts"][0]["state"] == "intent"
        requests.append(url)
        return Response(state["bodies"][len(requests) - 1], url)

    monkeypatch.setattr(run, "open_response", fetch)
    return output, requests, state, old


@pytest.mark.parametrize(
    "mode",
    [
        "success",
        "interrupt",
        "threshold",
        "bad_json",
        "bad_gzip",
        "bad_tar",
        "staging",
        "memory",
        "time",
    ],
)
def test_qr_ledger_dispatch_cleanup_and_preservation(harness, monkeypatch, mode):
    output, requests, state, old = harness
    before = [p.read_bytes() for p in old]
    if mode in ("threshold", "bad_json", "bad_gzip", "bad_tar"):
        body = b"[" + sized(LIMIT + 1) + b",{}]" if mode == "threshold" else b'[{"x":]'
        data, size = packed(raw=body)
        if mode == "bad_gzip":
            data = data[:-5]
        if mode == "bad_tar":
            data = b"not an archive"
        state["bodies"][0] = data
        monkeypatch.setattr(run, "PINS", (pin("october", "oct.tar.gz", data, 1), run.PINS[1]))
        monkeypatch.setattr(
            run,
            "OCTOBER_MEMBER",
            {"name": "reports_piiremoved.json", "bytes": size, "type": "regular JSON"},
        )
    if mode == "interrupt":
        state["interrupt"] = True
    if mode in ("staging", "memory", "time"):
        label = {
            "staging": "analysis staging budget exceeded",
            "memory": "RSS ceiling exceeded",
            "time": "wall deadline exceeded",
        }[mode]

        def failure(*a, **kw):
            raise QualificationStop(label)

        monkeypatch.setattr(base, "analyze", failure)
    result = run.run(output)
    assert len(requests) == result["request_count"] == (2 if mode == "success" else 1)
    assert result["status"] == (
        "complete" if mode == "success" else "hold" if mode == "threshold" else "stopped"
    )
    assert result["temporary_directory_removed"] and result["original_ledgers_unchanged"]
    assert [p.read_bytes() for p in old] == before
    with pytest.raises(SystemExit, match="cannot be renewed"):
        run.run(output)
    if mode == "threshold":
        assert result["archives"][0]["characterization_complete"]
        assert not result["archives"][0]["quarantine_policy_passed"]


@pytest.mark.parametrize("damage", ["crc", "gzip_truncated", "tar_truncated", "tar_checksum"])
def test_qr_archive_integrity_still_fatal(tmp_path, damage):
    import gzip

    data, member_size = packed(raw=b"[" + sized(LIMIT + 1) + b",{}]")
    if damage == "crc":
        data = data[:-8] + bytes([data[-8] ^ 1]) + data[-7:]
    elif damage == "gzip_truncated":
        data = data[:-5]
    else:
        raw = gzip.decompress(data)
        raw = raw[:600] if damage == "tar_truncated" else bytes([raw[0] ^ 1]) + raw[1:]
        data = gzip.compress(raw)
    p = tmp_path / "bad.tar.gz"
    p.write_bytes(data)
    c = sqlite3.connect(tmp_path / "analysis.sqlite3", autocommit=True)
    store = Digests(c)
    c.execute("CREATE TABLE apps(appid INTEGER PRIMARY KEY,mask INTEGER)")
    row = {}
    try:
        with pytest.raises(
            (OSError, EOFError, ValidationError, QualificationStop, ValueError, tarfile.TarError)
        ):
            base.analyze(
                p,
                {"name": "reports_piiremoved.json", "bytes": member_size},
                c,
                b"synthetic",
                1,
                row,
                tmp_path,
                digests=store,
                quarantine=True,
            )
        assert not row.get("characterization_complete")
    finally:
        c.close()


def test_qr_actual_sqlite_full_and_enforced_rss(tmp_path, monkeypatch):
    c = sqlite3.connect(tmp_path / "analysis.sqlite3", autocommit=True)
    c.execute("PRAGMA max_page_count=4")
    store = Digests(c)
    c.execute("CREATE TABLE apps(appid INTEGER PRIMARY KEY,mask INTEGER)")
    body = json.dumps([record(timestamp=1700000000 + i) for i in range(100)]).encode()
    try:
        with pytest.raises(sqlite3.OperationalError, match="full"):
            analyze(tmp_path, body, c, store)
    finally:
        c.close()
    monkeypatch.setattr(base, "memory", lambda: {"VmRSS": 1024**3 + 1, "VmHWM": 1024**3 + 1})
    with pytest.raises(QualificationStop, match="RSS"):
        base.enforce(tmp_path)


def test_qr_signal_interruption_during_discard_and_cleanup(harness, monkeypatch):
    output, requests, state, _ = harness

    def interrupted(*args, **kwargs):
        def stop():
            raise KeyboardInterrupt()

        list(Reports(Generated(2 * 1024**2), monitor=stop))

    monkeypatch.setattr(base, "analyze", interrupted)
    result = run.run(output)
    assert len(requests) == 1 and result["failure_label"] == "intentional interruption"
    assert result["temporary_directory_removed"]


@pytest.mark.parametrize(
    "body", [b'{"n":1' + b"0" * (2 * LIMIT) + b"}", b'{"a":[' + b"0," * LIMIT + b"0]}"]
)
def test_qr_large_number_and_array_no_backend_materialization(body):
    values, p = parse(b"[" + body + b",{}]")
    assert values == [None, {}] and p.stats["oversized_max_bytes"] == len(body)


def test_qr_escaped_key_equivalence_and_number_grammar():
    for k in [("é", "\\u00e9"), ("😀", "\\ud83d\\ude00")]:
        with pytest.raises(ValidationError, match="duplicate"):
            parse(('[{"' + k[0] + '":0,"' + k[1] + '":1}]').encode())
    body = b'[{"v":[0,-0,1,-1,0.5,1e20,-2.0E-2,true,false,null,{},[]]}]'
    assert parse(body)[0] == json.loads(body)


def test_qr_exhausted_helpers(harness, tmp_path):
    output, requests, *_ = harness
    for row, report in [
        ({"acquisition_attempts": [{"state": "intent"}]}, {"request_count": 1}),
        ({"acquisition_attempts": []}, {"request_count": 2}),
    ]:
        with pytest.raises(QualificationStop, match="exhausted"):
            run.acquire_once(tmp_path, run.PINS[0], row, report, output)
    with pytest.raises(QualificationStop, match="October not complete"):
        run.acquire_once(
            tmp_path,
            run.PINS[1],
            {"acquisition_attempts": []},
            {"request_count": 0, "archives": [{"state": "hold"}]},
            output,
        )
    assert not requests


def test_qr_november_failure_preserves_october(harness):
    output, requests, state, *_ = harness
    state["bodies"][1] = b"incorrect digest"
    result = run.run(output)
    assert len(requests) == 2 and result["status"] == "stopped"
    assert result["archives"][0]["characterization_complete"]
    assert result["archives"][0]["quarantine_policy_passed"]
    assert result["archives"][0]["state"] == "complete"
    assert result["temporary_directory_removed"]
