"""Zero-network verification of the proposed pinned-TLS one-message qualification boundary."""

import hashlib
import json
import os
import socket
import ssl

import pytest

from steamcompass.credentials import Secret, directory
from steamcompass.ntfy import PAYLOAD, Destination
from tools import qualify_itad as q
from tools import qualify_ntfy as c

ADDRESS = "93.184.216.34"
MARKER = "synthetic-c-qualification-token"


class Sock:
    def __init__(self, peer=ADDRESS):
        self.peer = peer
        self.calls = []
        self.closed = False

    def settimeout(self, value):
        assert value == 3

    def connect(self, address):
        self.calls.append(address)

    def getpeername(self):
        return (self.peer, 443)

    def close(self):
        self.closed = True


class TLS:
    check_hostname = True
    verify_mode = ssl.CERT_REQUIRED

    def wrap_socket(self, raw, server_hostname):
        assert server_hostname == "notifications.example"
        return raw


class Response:
    status = 200

    def getheader(self, name, default=None):
        return "application/json" if name == "content-type" else default

    def read(self, maximum):
        assert maximum == 1025
        return json.dumps(
            dict(
                id="synthetic-receipt", event="message", topic="synthetic", message=PAYLOAD.decode()
            )
        ).encode()


class Connection:
    def __init__(self, host, port, timeout):
        assert (host, port, timeout) == ("notifications.example", 443, 3)
        self.calls = []
        self.response = Response()

    def request(self, method, path, body, headers):
        assert self.auto_open is False
        assert method == "POST" and path == "/synthetic" and body == PAYLOAD
        assert headers["Authorization"] == "Bearer " + MARKER
        self.calls.append(1)

    def getresponse(self):
        return self.response

    def close(self):
        pass


def destination():
    return Destination("https://notifications.example/synthetic", (ADDRESS,), restricted=True)


def resolver(host, port, **kwargs):
    assert host == "notifications.example" and port == 443
    assert kwargs == dict(type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ADDRESS, 443))]


def test_peer_pinning_hostname_tls_generic_single_post():
    raw = Sock()
    connections = []

    def factory(*args, **kwargs):
        result = Connection(*args, **kwargs)
        connections.append(result)
        return result

    result = c.send_once(
        destination(),
        lambda: Secret(MARKER),
        resolve=resolver,
        socket_factory=lambda *args: raw,
        context=TLS(),
        connection_factory=factory,
    )
    assert result["result"] == "ACCEPTED_GENERIC_MESSAGE"
    assert raw.calls == [(ADDRESS, 443)] and raw.closed
    assert connections[0].calls == [1]
    assert result["exactly_once_claim"] is False and MARKER not in str(result)


def test_dns_change_rejected_before_socket_or_credential_read():
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(1)
        raise AssertionError("must not connect or read secret")

    with pytest.raises(ValueError):
        c.send_once(
            destination(),
            forbidden,
            resolve=lambda *args, **kwargs: [
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
            ],
            socket_factory=forbidden,
        )
    assert calls == []


def test_actual_peer_mismatch_rejected_before_tls_or_secret():
    raw = Sock("1.1.1.1")

    def forbidden():
        raise AssertionError("must not read secret")

    with pytest.raises(q.Stop):
        c.send_once(
            destination(),
            forbidden,
            resolve=resolver,
            socket_factory=lambda *args: raw,
            context=TLS(),
        )
    assert raw.closed


@pytest.mark.parametrize("status", [301, 302, 401, 403, 429, 500, 503])
def test_no_redirect_or_retry_after_one_message_attempt(status):
    calls = []

    def factory(*args, **kwargs):
        result = Connection(*args, **kwargs)
        result.response.status = status
        calls.append(result)
        return result

    with pytest.raises(q.Stop):
        c.send_once(
            destination(),
            lambda: Secret(MARKER),
            resolve=resolver,
            socket_factory=lambda *args: Sock(),
            context=TLS(),
            connection_factory=factory,
        )
    assert len(calls) == 1 and calls[0].calls == [1]


def test_receipt_mismatch_is_not_confirmed_delivery():
    def factory(*args, **kwargs):
        result = Connection(*args, **kwargs)
        result.response.read = lambda maximum: (
            b'{"id":"synthetic","event":"message","topic":"other"}'
        )
        return result

    with pytest.raises(q.Stop):
        c.send_once(
            destination(),
            lambda: Secret(MARKER),
            resolve=resolver,
            socket_factory=lambda *args: Sock(),
            context=TLS(),
            connection_factory=factory,
        )


def test_approved_destination_digest_cannot_change(tmp_path, monkeypatch):
    body = json.dumps(
        dict(url=destination().url, addresses=[ADDRESS], private_exception=[], restricted=True)
    ).encode()
    path = tmp_path / "destination.json"
    path.write_bytes(body)
    path.chmod(0o600)
    monkeypatch.setattr(
        q,
        "permit",
        lambda *args, **kwargs: {"destination_digest": hashlib.sha256(body).hexdigest()},
    )
    with directory(tmp_path) as parent:
        assert c.configuration(parent).addresses == (ADDRESS,)
        path.write_text("{}")
        with pytest.raises(q.Stop):
            c.configuration(parent)


def test_mocked_run_one_use_cleanup_no_tls_environment_logging(tmp_path, monkeypatch):
    source = tmp_path / q.CREDENTIAL
    source.write_text(MARKER)
    source.chmod(0o600)
    for name in ("SSLKEYLOGFILE", "SSL_CERT_FILE", "SSL_CERT_DIR"):
        monkeypatch.setenv(name, "synthetic-unapproved-environment-reference")
    monkeypatch.setattr(c, "configuration", lambda parent: destination())
    calls = []

    def fake(destination, secret, stage):
        assert all(
            os.environ.get(k) is None for k in ("SSLKEYLOGFILE", "SSL_CERT_FILE", "SSL_CERT_DIR")
        )
        assert secret().value == MARKER
        calls.append(1)
        stage("mocked-acknowledgement")
        return dict(result="ACCEPTED_GENERIC_MESSAGE")

    monkeypatch.setattr(c, "send_once", fake)
    with directory(tmp_path) as parent:
        assert c.run_live(parent)["result"] == "ACCEPTED_GENERIC_MESSAGE"
    assert calls == [1] and not source.exists()
    text = (tmp_path / c.LEDGER).read_text()
    assert MARKER not in text and "notifications.example" not in text and ADDRESS not in text
    assert json.loads(text.splitlines()[0])["budget"] == 1
    assert all(
        os.environ.get(k) == "synthetic-unapproved-environment-reference"
        for k in ("SSLKEYLOGFILE", "SSL_CERT_FILE", "SSL_CERT_DIR")
    )
    with directory(tmp_path) as parent, pytest.raises(q.Stop):
        c.run_live(parent)


@pytest.mark.parametrize("failure", ["encoding", "oversize", "tls"])
def test_response_bounds_and_verified_tls_are_mandatory(failure):
    raw = Sock()
    tls = TLS()
    if failure == "tls":
        tls.check_hostname = False

    def secret():
        assert failure != "tls", "credential must not be read before verified TLS"
        return Secret(MARKER)

    def factory(*args, **kwargs):
        result = Connection(*args, **kwargs)
        if failure == "encoding":
            result.response.getheader = lambda name, default=None: (
                "gzip" if name == "content-encoding" else "application/json"
            )
        elif failure == "oversize":
            result.response.read = lambda maximum: b"x" * maximum
        return result

    with pytest.raises(q.Stop):
        c.send_once(
            destination(),
            secret,
            resolve=resolver,
            socket_factory=lambda *args: raw,
            context=tls,
            connection_factory=factory,
        )
    assert raw.closed
