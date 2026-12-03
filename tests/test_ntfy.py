"""Optional ntfy mock boundaries: explicit destination, rebinding, redirects and payload privacy."""

import httpx2 as httpx
import pytest

from steamcompass.credentials import Secret
from steamcompass.ntfy import PAYLOAD, Destination, Ntfy
from steamcompass.records import ValidationError

PUBLIC = ("93.184.216.34",)


@pytest.mark.parametrize(
    "url,addresses",
    [
        ("http://notifications.example/synthetic", PUBLIC),
        ("https://notifications.example/synthetic?query=1", PUBLIC),
        (
            "https://user:pass@notifications.example/synthetic",  # pragma: allowlist secret
            PUBLIC,
        ),
        ("https://notifications.example/path/extra", PUBLIC),
        ("https://notifications.example/synthetic", ("127.0.0.1",)),
        ("https://notifications.example/synthetic", ("169.254.169.254",)),
        ("https://notifications.example/synthetic", ("::ffff:127.0.0.1",)),
        ("https://notifications.example/synthetic", ("10.0.0.1",)),
    ],
)
def test_unsafe_destination(url, addresses):
    with pytest.raises(ValidationError):
        Destination(url, addresses, restricted=True)


def test_exact_private_exception_never_allows_metadata():
    d = Destination("https://notifications.example/synthetic", ("10.0.0.1",), ("10.0.0.1",), True)
    assert "10.0.0.1" not in repr(d)
    with pytest.raises(ValidationError):
        Destination(
            "https://notifications.example/synthetic",
            ("169.254.169.254",),
            ("169.254.169.254",),
            True,
        )


def test_restricted_attestation_required():
    with pytest.raises(ValidationError):
        Destination("https://notifications.example/synthetic", PUBLIC)


def test_live_gate_precedes_resolver_and_credentials():
    def forbidden(*args):
        raise AssertionError("must not resolve or read credentials")

    d = Destination("https://notifications.example/synthetic", PUBLIC, restricted=True)
    assert Ntfy().send(d, secret=forbidden, resolve=forbidden, now=1000).state == "disabled"


def test_dns_change_fails_before_secret_access():
    def forbidden():
        raise AssertionError("must not read credentials")

    d = Destination("https://notifications.example/synthetic", PUBLIC, restricted=True)
    called = []
    adapter = Ntfy(httpx.MockTransport(lambda r: called.append(r)))
    assert (
        adapter.send(d, secret=forbidden, resolve=lambda host: ("127.0.0.1",), now=1000).state
        == "destination_rejected"
    )
    assert called == []


def test_generic_payload_pinned_address_redaction_and_no_redirect(caplog):
    marker = "synthetic-invented-ntfy-token"
    d = Destination("https://notifications.example/synthetic", PUBLIC, restricted=True)
    calls = []

    def handler(request):
        assert request.content == PAYLOAD
        assert (
            set(request.headers) - {"host", "content-length", "content-type", "authorization"}
            == set()
        )
        assert request.headers["authorization"] == "Bearer " + marker
        assert request.extensions["approved_connect_addresses"] == PUBLIC
        assert request.extensions["tls_server_name"] == "notifications.example"
        assert marker not in repr(request)
        calls.append(1)
        return httpx.Response(302, headers={"location": "https://unapproved.example/synthetic"})

    reply = Ntfy(httpx.MockTransport(handler)).send(
        d, secret=lambda: Secret(marker), resolve=lambda host: PUBLIC, now=1000
    )
    assert reply.state == "invalid" and calls == [1] and marker not in caplog.text


@pytest.mark.parametrize(
    "status,state",
    [
        (200, "accepted"),
        (401, "denied"),
        (429, "rate_limited"),
        (503, "transient"),
        (500, "transient"),
    ],
)
def test_delivery_result(status, state):
    adapter = Ntfy(
        httpx.MockTransport(lambda r: httpx.Response(status, headers={"retry-after": "999999"}))
    )
    d = Destination("https://notifications.example/synthetic", PUBLIC, restricted=True)
    reply = adapter.send(
        d, secret=lambda: Secret("synthetic-ntfy-token"), resolve=lambda h: PUBLIC, now=1000
    )
    assert reply.state == state
    if status in (429, 503):
        assert reply.retry == 999999


def test_timeout_is_ambiguous_not_proven_failure():
    def handler(request):
        raise httpx.ReadTimeout("synthetic exception must not escape")

    adapter = Ntfy(httpx.MockTransport(handler))
    d = Destination("https://notifications.example/synthetic", PUBLIC, restricted=True)
    assert (
        adapter.send(
            d, secret=lambda: Secret("synthetic-ntfy-token"), resolve=lambda h: PUBLIC, now=1000
        ).state
        == "ambiguous"
    )
