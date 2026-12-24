"""Closed attended exchange. Fake terminal, resolver and sockets; real HTTP framing."""

import io
import json
import socket
import ssl
from dataclasses import replace
from uuid import uuid4

import httpx2 as httpx
import pytest

from steamcompass.engine_models import Outcome, Scope
from steamcompass.steam import ENDPOINTS, SteamAdapter, library_request
from tests.engine_support import Clock
from tools import s2_exchange as exchange
from tools import s2_rehearsal as rehearsal
from tools.qualification_runtime import Refused
from tools.qualification_transport import HOST
from tools.s2_window import ORDER, Window

OWNER = str((0x01100001 << 32) + 0xFFFFFFFE)
KEY = "syntheticRehearsalKey"  # pragma: allowlist secret - invented fixture
PEER = ("93.184.216.34", 443)


class Operator:
    owner = OWNER
    appid = rehearsal.ACTIVITY
    credential = KEY
    refuse = None

    def identify(self):
        return self.owner, self.appid

    def compare(self, private):
        return self.refuse != ("start" if "attended_release" in private else "finish")

    def key(self):
        return self.credential


class FakeSocket:
    def __init__(self, network):
        self.network = network

    def settimeout(self, seconds):
        assert seconds == 10

    def connect(self, peer):
        assert peer == PEER
        self.network.connects += 1
        if self.network.fail:
            raise OSError("synthetic failure")

    def getpeername(self):
        return self.network.peer

    def sendall(self, data):
        self.network.requests.append(data)

    def makefile(self, mode):
        assert mode == "rb"
        if self.network.raw is not None:
            return io.BytesIO(self.network.raw)
        index = len(self.network.requests) - 1
        body = rehearsal._fixture(ORDER[index % 2], "complete", 1 + index // 2).content
        headers = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
        if index % 2 == 0:
            return io.BytesIO(headers + b"Content-Length: %d\r\n\r\n" % len(body) + body)
        return io.BytesIO(
            headers
            + b"Transfer-Encoding: chunked\r\n\r\n%x\r\n" % len(body)
            + body
            + b"\r\n0\r\n\r\n"
        )

    def close(self):
        pass


class Network:
    verify_mode = ssl.CERT_REQUIRED
    check_hostname = True
    keylog_filename = None
    peer = PEER
    fail = False
    raw = None
    expire = False
    connects = 0
    resolutions = 0

    def __init__(self, window):
        self.window = window
        self.requests = []
        self.answers = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", PEER)]

    def getaddrinfo(self, host, port, **kwargs):
        self.resolutions += 1
        assert (host, port) == (HOST, 443)
        contents = self.window.path.with_suffix(".jsonl").read_text()
        assert json.loads(contents.splitlines()[-1])["state"] == "dispatch_intent"
        return self.answers

    def socket(self, *args):
        assert args == (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        return FakeSocket(self)

    def wrap_socket(self, raw, *, server_hostname):
        assert server_hostname == HOST
        if self.expire:
            self.window.clock.advance(300)
        return raw


@pytest.fixture
def first(tmp_path, monkeypatch):
    run = uuid4().hex
    clock = Clock()
    monkeypatch.setattr(rehearsal, "OWNER", OWNER)
    rehearsal._approve(tmp_path, run, 1, clock())
    return Window(tmp_path, 1, run, rehearsal.RUNTIME, OWNER, clock)


@pytest.fixture
def fake(first, monkeypatch):
    operator = Operator()
    network = Network(first)
    monkeypatch.setattr(exchange, "_binding", lambda _: (operator, network))
    monkeypatch.setattr(exchange, "verified_context", lambda: network)
    monkeypatch.setattr(exchange, "sleep", first.clock.advance)
    return operator, network


def test_zero_live_binding_even_after_approval(first):
    with pytest.raises(Refused), exchange.attended(first):
        pytest.fail("no operational binding")
    with pytest.raises(Refused):
        exchange._transfer(first, "owned", KEY, bytearray())
    assert not first.path.with_suffix(".jsonl").exists()


def drive(window, operator, old=None):
    with exchange.attended(window, old) as pair:
        adapter = SteamAdapter(httpx.MockTransport(pair.send), clock=window.clock)
        for kind in ORDER:
            result = adapter.fetch(Scope(kind), OWNER, operator)
            assert result.outcome == Outcome.COMPLETE
            target = result.entries[0].library
            pair.accept(kind, target.total_minutes if kind == "owned" else target.recent_minutes)
    assert not pair.key and not pair.minutes
    return pair.comparison


def second_window(first, network):
    folder = first.path.parent
    run = first.data["authorization_id"]
    first.clock.advance(3600)
    rehearsal._approve(folder, run, 2, first.clock())
    network.window = Window(folder, 2, run, rehearsal.RUNTIME, OWNER, first.clock)
    return network.window


def test_header_only_terminal_release_and_persisted_change(first, fake):
    operator, network = fake
    old = drive(first, operator)
    second = second_window(first, network)
    new = drive(second, operator, old)
    assert new.total - old.total == new.recent - old.recent == 30
    assert network.connects == network.resolutions == len(network.requests) == 4
    for kind, wire in zip(ORDER * 2, network.requests, strict=True):
        line, headers = wire.decode().split("\r\n", 1)
        assert line.startswith(f"GET {ENDPOINTS[kind]}?")
        assert f"Host: {HOST}\r\n" in headers
        assert KEY not in line and f"x-webapi-key: {KEY}\r\n" in headers
        assert "Cookie:" not in headers
    for window in (first, second):
        audit = window.path.with_suffix(".jsonl").read_text()
        assert all(value not in audit for value in (KEY, OWNER, str(rehearsal.ACTIVITY)))


@pytest.mark.parametrize("case", ["owner", "appid", "key", "missing", "altered", "decline"])
def test_continuity_checked_before_second_resolution(first, fake, case):
    operator, network = fake
    old = drive(first, operator)
    if case == "owner":
        operator.owner = "10004"
    elif case == "appid":
        operator.appid += 1
    elif case == "key":
        operator.credential = "otherSyntheticKey"
    elif case == "decline":
        operator.refuse = "start"
    elif case == "altered":
        old = replace(old, total=old.total + 1)
    else:
        old = None
    second = second_window(first, network)
    with pytest.raises(Refused), exchange.attended(second, old):
        pytest.fail("unexpected release")
    assert network.resolutions == 2
    assert "dispatch_intent" not in second.path.with_suffix(".jsonl").read_text()


@pytest.mark.parametrize("case", ["mixed", "mismatch", "failed", "expiry", "keylog", "verify"])
def test_refuses_unsafe_peer_or_tls_and_never_falls_back(first, fake, case):
    _, network = fake
    if case == "mixed":
        network.answers.append((*network.answers[0][:4], ("127.0.0.1", 443)))
    elif case == "mismatch":
        network.peer = ("93.184.216.35", 443)
    elif case == "failed":
        network.answers.append((*network.answers[0][:4], ("93.184.216.35", 443)))
        network.fail = True
    elif case == "expiry":
        network.expire = True
    elif case == "keylog":
        network.keylog_filename = "invented"
    else:
        network.verify_mode = ssl.CERT_NONE
    with pytest.raises(Refused), exchange.attended(first) as pair:
        pair.send(library_request(Scope(), OWNER, KEY))
    assert network.connects <= 1 and not network.requests
    assert first.path.with_suffix(".jsonl").read_text().count("dispatch_intent") == 1


@pytest.mark.parametrize(
    "payload",
    [
        b"302 Found\r\nLocation: https://example.invalid/\r\n\r\n",
        b"429 Slow Down\r\nRetry-After: 2\r\n\r\n",
        b"200 OK\r\nContent-Type: application/json\r\nContent-Length: 99999999\r\n\r\n",
        b"200 OK\r\nContent-Type: application/json\r\nContent-Length: 5\r\n\r\n{}",
        b"200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n"
        b"Content-Length: 2\r\n\r\n{}",
        b"200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: gzip\r\n\r\n",
        b"200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}",
    ],
)
def test_response_boundaries_stop_without_second_send(first, fake, payload):
    _, network = fake
    network.raw = b"HTTP/1.1 " + payload
    with pytest.raises(Refused), exchange.attended(first) as pair:
        pair.send(library_request(Scope(), OWNER, KEY))
    assert len(network.requests) == 1


def test_rejected_private_comparison_does_not_authorize_second_pair(first, fake):
    operator, network = fake
    operator.refuse = "finish"
    with pytest.raises(Refused):
        drive(first, operator)
    with pytest.raises(Refused):
        second_window(first, network)


def test_hidden_owner_entry_rejects_mismatch(monkeypatch):
    values = iter((OWNER, "10004"))
    monkeypatch.setattr(exchange.getpass, "getpass", lambda _: next(values))
    with pytest.raises(Refused):
        exchange.OwnerTerminal.identify(None)


def test_s2_application_refuses_unbound_storage(first, fake):
    from tools.s2_application import observe

    with pytest.raises(Refused):
        observe(first)
    assert not fake[1].resolutions


@pytest.mark.parametrize(
    "scenario",
    [
        "complete",
        "changed",
        "partial",
        "early",
        "clock",
        "conflict",
        "observer",
        "handoff",
        "unsafe",
    ],
)
def test_two_attended_workers_apply_only_confirmed_responses(first, fake, monkeypatch, scenario):
    from steamcompass.database import Database
    from steamcompass.repository import AccessDenied
    from tools import s2_application as application

    _, network = fake
    path = first.path.parent / "disposable.sqlite3"
    monkeypatch.setattr(application, "_workspace", lambda _: Database(path))
    application.observe(first)
    handoff = path.parent / application._NAME
    assert handoff.stat().st_mode & 0o777 == 0o600
    assert KEY.encode() not in handoff.read_bytes()
    if scenario == "handoff":
        handoff.write_bytes(b"short")
    if scenario == "unsafe":
        handoff.chmod(0o644)
    second = second_window(first, network)
    if scenario == "changed":
        with Database(path).transaction(write=True) as c:
            c.execute("UPDATE annotations SET note='changed'")
    if scenario == "conflict":
        source = rehearsal._fixture

        def contrary(kind, case, number):
            result = source(kind, case, number)
            if number == 2 and kind == "recent":
                row = result.json()
                row["response"]["games"][0]["playtime_forever"] = 1234
                return httpx.Response(200, json=row)
            return result

        monkeypatch.setattr(rehearsal, "_fixture", contrary)
    if scenario == "observer":
        with Database(path).transaction(write=True) as c:
            c.execute("UPDATE app_users SET enabled=0 WHERE id=2")
    if scenario == "partial":
        body = rehearsal._fixture("owned", "partial", 2).content
        network.raw = (
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n"
            % len(body)
            + body
        )
    if scenario == "early":
        with Database(path).transaction(write=True) as c:
            c.execute("UPDATE sync_schedules SET due=due+120")
    if scenario == "clock":
        second.clock.advance(3600)
    if scenario == "complete":
        final = application.observe(second)
        assert final.total == 117 and final.recent == 65 and len(network.requests) == 4
    else:
        with pytest.raises(AccessDenied if scenario == "observer" else Refused):
            application.observe(second)
        assert len(network.requests) == {"partial": 3, "conflict": 4}.get(scenario, 2)
    with Database(path).transaction() as c:
        assert not c.execute("SELECT 1 FROM provider_credentials").fetchone()
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        assert not c.execute("SELECT 1 FROM profile_consent WHERE status='granted'").fetchone()
