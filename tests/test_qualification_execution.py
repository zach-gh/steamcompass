"""Actual finite runner/transport with authored loopback TLS fixtures only."""

import json
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from steamcompass.credentials import CredentialError
from tools.execute_qualification import PURPOSES, Authority, execute
from tools.qualification_runtime import Refused
from tools.qualification_transport import FixedTLS

LOCAL_CONNECT = socket.socket.connect


@dataclass
class Identity:
    identity: dict

    def unchanged(self):
        pass


class Operator:
    comparison = None

    def key(self):
        return "invented-hidden-example"

    def compare(self, value):
        self.comparison = value.copy()
        return True


@pytest.fixture
def approval(tmp_path):
    def make(purpose="R-1"):
        identity = Identity({"complete": "authored-runtime-fixture"})
        path = tmp_path / "approval.json"
        scope = {"appids": [620, 440]}
        if purpose == "S-1":
            scope = {"owner_confirmed": True, "steamid": "10001", "include_free": False}
        if purpose == "A-1":
            scope.update(owner_confirmed=True, steamid="10001")
        value = {
            "format": "steamcompass-finite-approval-v1",
            "authorization_id": "a" * 32,
            "purpose": purpose,
            "issued": time.time() - 1,
            "expires": time.time() + 3600,
            "identity": identity.identity,
            "scope": scope,
            "approved": True,
            "approval_file": str(path),
            "ledger_root": str(tmp_path),
        }
        path.write_text(json.dumps(value))
        path.chmod(0o600)
        return path, identity

    return make


@pytest.fixture
def tls(tmp_path):
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "api.steampowered.com")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("api.steampowered.com")]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .sign(key, hashes.SHA256())
    )
    cp, kp = tmp_path / "cert.pem", tmp_path / "key.pem"
    cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    kp.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    kp.chmod(0o600)
    requests = []
    behavior = {"mode": "ok", "pause": 0.0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append(self.path)
            behavior.setdefault("times", []).append(time.monotonic())
            try:
                mode = behavior["mode"]
                if mode == "slow_headers":
                    time.sleep(0.4)
                if mode == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "https://other.example.test/")
                    self.end_headers()
                    return
                if mode == "429":
                    self.send_response(429)
                    self.end_headers()
                    return
                if "GetOwned" in self.path:
                    data = {"response": {"game_count": 0}}
                elif "Recently" in self.path:
                    data = {"response": {"total_count": 0}}
                elif "GetSchema" in self.path:
                    data = {
                        "game": {
                            "availableGameStats": {
                                "achievements": [{"name": "invented", "displayName": "Invented"}]
                            }
                        }
                    }
                elif "Achievements" in self.path:
                    data = {
                        "playerstats": {
                            "success": True,
                            "gameID": 620 if "appid=620" in self.path else 440,
                            "steamID": "10001",
                            "achievements": [{"apiname": "invented", "achieved": 1}],
                        }
                    }
                else:
                    data = {
                        "response": {
                            "query_summary": {
                                "total_positive": 2,
                                "total_negative": 1,
                                "total_reviews": 3,
                            },
                            "reviews": [{"review": "invented never retain me"}],
                        }
                    }
                body = json.dumps(data).encode()
                if mode == "invalid":
                    body = b"{"
                if mode == "oversize":
                    body = b"x" * 3000
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                if mode == "encoding":
                    self.send_header("Content-Encoding", "gzip")
                if mode == "duplicate":
                    self.send_header("Content-Type", "application/json")
                if mode == "framing":
                    self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if mode == "drip":
                    for byte in body:
                        self.wfile.write(bytes([byte]))
                        self.wfile.flush()
                        time.sleep(0.02)
                else:
                    self.wfile.write(body)
            except (OSError, ssl.SSLError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cp, kp)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    trusted = ssl.create_default_context(cafile=str(cp))

    def connect(address, timeout):
        assert address == ("api.steampowered.com", 443)
        # The global outbound/DNS guards stay installed. Only this exact authored
        # loopback listener is reached via the pre-guard captured socket method.
        assert server.server_address[0] == "127.0.0.1"
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw.settimeout(timeout)
        LOCAL_CONNECT(raw, server.server_address)
        return raw

    yield lambda: FixedTLS(context=trusted, connect=connect), requests, behavior
    server.shutdown()
    server.server_close()
    thread.join(2)


@pytest.mark.parametrize("purpose", ["S-1", "R-1", "A-1"])
def test_exact_runner_uses_actual_tls_requests_and_redacts(
    approval, tls, tmp_path, purpose, capsys
):
    path, identity = approval(purpose)
    factory, requests, behavior = tls
    pauses = []
    operator = Operator()
    result = execute(
        path,
        tmp_path,
        identity=lambda: identity,
        terminal=lambda: operator,
        transport=factory,
        pause=pauses.append,
    )
    assert result["state"] == "complete"
    assert len(requests) == (4 if purpose == "A-1" else 2)
    assert pauses == [5] * (len(requests) - 1)
    public = (
        json.dumps(result)
        + "".join(p.read_text() for p in tmp_path.glob("*.jsonl"))
        + str(capsys.readouterr())
    )
    for forbidden in ("10001", "invented-hidden-example", "invented never retain me"):
        assert forbidden not in public
    if purpose != "R-1":
        assert operator.comparison["requested_identity"] == "10001"
    before = len(requests)
    repeated = execute(
        path,
        tmp_path,
        identity=lambda: identity,
        terminal=Operator,
        transport=factory,
        pause=pauses.append,
    )
    assert repeated["state"] == "stopped"
    assert len(requests) == before


@pytest.mark.parametrize(
    "mode",
    [
        "redirect",
        "429",
        "invalid",
        "oversize",
        "encoding",
        "duplicate",
        "framing",
        "slow_headers",
        "drip",
    ],
)
def test_actual_transport_failures_absolute_deadlines_and_no_retry(
    approval, tls, tmp_path, mode, monkeypatch
):
    path, identity = approval()
    factory, requests, behavior = tls
    behavior["mode"] = mode
    if mode == "oversize":
        monkeypatch.setitem(PURPOSES, "R-1", (2, 30, 2000))
    start = time.monotonic()
    result = execute(
        path,
        tmp_path,
        identity=lambda: identity,
        terminal=Operator,
        transport=factory,
        pause=lambda n: None,
        request_seconds=0.15 if mode in ("drip", "slow_headers") else 10,
    )
    assert result["state"] == "stopped" and len(requests) == 1
    assert next(tmp_path.glob("*.jsonl")).read_text().endswith('{"state":"stopped"}\n')
    if mode in ("drip", "slow_headers"):
        assert time.monotonic() - start < 0.7


def test_authorization_revocation_in_response_stops_cohort(approval, tls, tmp_path):
    path, identity = approval()
    factory, requests, _ = tls

    class Revoke:
        def fetch(self, *args):
            body = factory().fetch(*args)
            path.unlink()
            return body

    result = execute(
        path,
        tmp_path,
        identity=lambda: identity,
        terminal=Operator,
        transport=Revoke,
        pause=lambda n: None,
    )
    assert result["state"] == "stopped" and len(requests) == 1


def test_total_deadline_includes_spacing_and_request_intent(approval, tls, tmp_path, monkeypatch):
    path, identity = approval()
    factory, requests, _ = tls
    monkeypatch.setitem(PURPOSES, "R-1", (2, 0.2, 2 * 1024**2))
    start = time.monotonic()
    result = execute(
        path, tmp_path, identity=lambda: identity, terminal=Operator, transport=factory
    )
    assert result["state"] == "stopped" and len(requests) == 1
    assert time.monotonic() - start < 0.7


def test_tls_identity_and_untrusted_chain_refused(tls):
    factory, requests, _ = tls
    sender = factory()
    sender.context = ssl.create_default_context()
    with pytest.raises(Refused):
        sender.fetch(
            "/IUserReviewsService/GetAppReviews/v1/", "input_json={}", 1000, time.monotonic() + 2
        )
    assert not requests


@pytest.mark.parametrize("change", ["scope", "expiry", "runtime", "path", "mode", "symlink"])
def test_private_approval_binding_fails_before_network(approval, tls, tmp_path, change):
    path, identity = approval()
    factory, requests, _ = tls
    data = json.loads(path.read_text())
    if change == "scope":
        data["scope"]["appids"] = [620, 570]
    elif change == "expiry":
        data["expires"] = time.time() - 1
    elif change == "runtime":
        data["identity"] = {"other": "runtime"}
    elif change == "path":
        data["approval_file"] = str(tmp_path / "elsewhere")
    path.write_text(json.dumps(data))
    if change == "mode":
        path.chmod(0o644)
    if change == "symlink":
        real = tmp_path / "private"
        path.rename(real)
        path.symlink_to(real)
    with pytest.raises((Refused, CredentialError, OSError)):
        execute(
            path,
            tmp_path,
            identity=lambda: identity,
            terminal=Operator,
            transport=factory,
            pause=lambda n: None,
        )
    assert not requests and not list(tmp_path.glob("*.jsonl"))


def test_real_hidden_terminal_runner_with_authored_key(approval, tls, tmp_path):
    import os
    import pty
    import select
    import signal
    import sys

    path, identity = approval("S-1")
    factory, requests, _ = tls
    sender = factory()
    # The fixture closure identifies only its already listening loopback socket.
    connect = sender.connect
    address = next(
        c.cell_contents.server_address
        for c in connect.__closure__
        if isinstance(c.cell_contents, ThreadingHTTPServer)
    )
    certificate = tmp_path / "cert.pem"
    root = Path(__file__).resolve().parents[1]
    script = f"""
import sys,socket,ssl,json
sys.path.insert(0,{str(root)!r})
from tools.execute_qualification import execute
from tools.qualification_transport import FixedTLS
class I:
 identity={{"complete":"authored-runtime-fixture"}}
 def unchanged(self):pass
def connect(address,timeout):
 assert address==('api.steampowered.com',443)
 return socket.create_connection({address!r},timeout)
factory=lambda:FixedTLS(context=ssl.create_default_context(cafile={str(certificate)!r}),connect=connect)
r=execute(__import__('pathlib').Path({str(path)!r}),
          __import__('pathlib').Path({str(tmp_path)!r}),
          identity=I,transport=factory,pause=lambda n:None)
print('PUBLIC_RESULT='+json.dumps(r),flush=True)
"""
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(sys.executable, [sys.executable, "-I", "-c", script], os.environ)
    captured = bytearray()
    key_sent = confirmed = False
    exited = False
    end = time.monotonic() + 15
    try:
        while time.monotonic() < end:
            if select.select([fd], [], [], 0.1)[0]:
                try:
                    captured.extend(os.read(fd, 65536))
                except OSError:
                    break
            if b"(hidden):" in captured and not key_sent:
                os.write(fd, b"invented-hidden-example\n")
                key_sent = True
            if b"Type CONFIRM:" in captured and not confirmed:
                os.write(fd, b"CONFIRM\n")
                confirmed = True
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                exited = True
                assert os.waitstatus_to_exitcode(status) == 0
                break
        assert key_sent and confirmed
        assert b"invented-hidden-example" not in captured
        public = bytes(captured).split(b"PUBLIC_RESULT=", 1)[1].splitlines()[0]
        result = json.loads(public)
        assert result["state"] == "complete" and b"10001" not in public
        assert len(requests) == 2
    finally:
        if not exited:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
        os.close(fd)


def test_tls_wrong_hostname_is_rejected(tls, monkeypatch):
    import tools.qualification_transport as module

    factory, requests, _ = tls
    sender = factory()
    connect = sender.connect
    sender.connect = lambda address, timeout: connect(("api.steampowered.com", 443), timeout)
    monkeypatch.setattr(module, "HOST", "wrong.example.test")
    with pytest.raises(Refused):
        sender.fetch(
            "/IUserReviewsService/GetAppReviews/v1/", "input_json={}", 1000, time.monotonic() + 2
        )
    assert not requests


def test_concurrent_actual_runner_reservation_has_one_owner(approval, tmp_path):
    import multiprocessing

    from tools.execute_qualification import reservation

    path, identity = approval()
    ctx = multiprocessing.get_context("fork")
    started = ctx.Event()
    release = ctx.Event()

    def owner():
        with reservation(tmp_path, Authority(path, identity)):
            started.set()
            release.wait(10)

    child = ctx.Process(target=owner)
    child.start()
    try:
        assert started.wait(5)
        with pytest.raises((FileExistsError, CredentialError)):
            with reservation(tmp_path, Authority(path, identity)):
                pytest.fail("duplicate owner")
    finally:
        release.set()
        child.join(5)
        if child.is_alive():
            child.terminate()
            child.join(5)
    assert child.exitcode == 0


def test_actual_five_second_spacing(approval, tls, tmp_path):
    path, identity = approval()
    factory, requests, behavior = tls
    result = execute(
        path, tmp_path, identity=lambda: identity, terminal=Operator, transport=factory
    )
    assert result["state"] == "complete" and len(requests) == 2
    assert behavior["times"][1] - behavior["times"][0] >= 5


def test_single_public_dns_address_without_connect_retry(monkeypatch):
    from tools.qualification_transport import fixed_connect

    answers = [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.35", 443)),
    ]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: answers)
    calls = []

    class Failing:
        def settimeout(self, t):
            pass

        def connect(self, peer):
            calls.append(peer)
            raise OSError("authored failure")

        def close(self):
            pass

    monkeypatch.setattr(socket, "socket", lambda *a: Failing())
    with pytest.raises(OSError):
        fixed_connect(("api.steampowered.com", 443), 1)
    assert calls == [answers[0][-1]]
    answers[0] = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
    with pytest.raises(Refused):
        fixed_connect(("api.steampowered.com", 443), 1)
    assert len(calls) == 1


def test_absolute_dns_deadline_precedes_connection(monkeypatch):
    from tools.qualification_transport import deadline, fixed_connect

    def slow(*a, **k):
        time.sleep(1)
        pytest.fail("resolver should be interrupted")

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    start = time.monotonic()
    with pytest.raises(Refused), deadline(start + 0.1):
        fixed_connect(("api.steampowered.com", 443), 1)
    assert time.monotonic() - start < 0.7


def test_termination_during_hidden_input_spends_without_dispatch(approval, tls, tmp_path):
    import signal

    path, identity = approval("S-1")
    factory, requests, _ = tls
    old = signal.getsignal(signal.SIGTERM)

    class Interrupted(Operator):
        def key(self):
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)

    result = execute(
        path, tmp_path, identity=lambda: identity, terminal=Interrupted, transport=factory
    )
    assert result["state"] == "stopped" and not requests
    assert signal.getsignal(signal.SIGTERM) == old
    assert next(tmp_path.glob("*.jsonl")).read_text().endswith('{"state":"stopped"}\n')
