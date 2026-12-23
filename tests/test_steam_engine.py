import asyncio
import json
from dataclasses import replace
from email.utils import formatdate

import httpx2 as httpx
import pytest

from steamcompass.engine_models import MAX_BODY, Outcome, Scope, bounded_json
from steamcompass.records import ValidationError
from steamcompass.steam import ORIGIN, SteamAdapter, live_adapter, normalize, retry_after
from tests.engine_support import Clock, Credentials, body


@pytest.mark.parametrize(
    "scope", [Scope(), Scope(include_free=True), Scope("recent", recent_count=25)]
)
def test_official_request_construction(scope):
    observed = []

    def handle(request):
        observed.append(request)
        assert "synthetic-only" not in repr(request)
        assert "10001" not in repr(request)
        assert str(request.url).startswith(ORIGIN + "/IPlayerService/")
        assert request.method == "GET"
        assert request.headers["x-webapi-key"] == "synthetic-only"
        assert "key" not in request.url.params and "synthetic-only" not in str(request.url)
        assert request.url.params["format"] == "json"
        params = json.loads(request.url.params["input_json"])
        assert params["steamid"] == "10001"
        if scope.kind == "owned":
            assert params == {
                "steamid": "10001",
                "include_appinfo": True,
                "include_played_free_games": scope.include_free,
            }
            assert request.url.path == "/IPlayerService/GetOwnedGames/v1/"
        else:
            assert params == {"steamid": "10001", "count": 25}
            assert request.url.path == "/IPlayerService/GetRecentlyPlayedGames/v1/"
        assert request.extensions["timeout"]["connect"] == 3
        return httpx.Response(
            200, content=body(kind=scope.kind), headers={"content-type": "application/json"}
        )

    result = SteamAdapter(httpx.MockTransport(handle)).fetch(scope, "10001", Credentials())
    assert result.outcome == Outcome.COMPLETE
    assert len(observed) == 1
    assert "10001" not in repr(result) and "Synthetic one" not in repr(result)
    assert "Synthetic one" not in repr(result.entries[0])


@pytest.mark.parametrize(
    "payload,outcome",
    [
        (b'{"response":{}}', Outcome.AMBIGUOUS),
        (b'{"response":{"game_count":0}}', Outcome.EMPTY),
        (body([], 0), Outcome.EMPTY),
        (b'{"response":{"games":[]}}', Outcome.AMBIGUOUS),
        (b'{"response":{"game_count":0,"games":null}}', Outcome.INVALID),
        (b"{}", Outcome.INVALID),
        (b'{"response":null}', Outcome.INVALID),
        (b"{", Outcome.INVALID),
        (b'{"response":{"games":true}}', Outcome.INVALID),
        (body(count=2), Outcome.PARTIAL),
        (b'{"response":{"games":[{"appid":1}]}}', Outcome.PARTIAL),
        (body([{"appid": 1}, {"appid": 1}]), Outcome.INVALID),
        (body([{"appid": 1, "name": "a"}, {"appid": 1, "name": "b"}]), Outcome.INVALID),
        (body([True]), Outcome.INVALID),
        (b'{"response":{"game_count":false,"games":[]}}', Outcome.INVALID),
        (b'{"response":{},"response":{}}', Outcome.INVALID),
        (b'{"response":{"game_count":NaN}}', Outcome.INVALID),
    ],
)
def test_response_categories(payload, outcome):
    assert normalize(payload, Scope(), Clock()()).outcome == outcome


@pytest.mark.parametrize(
    "field,value",
    [
        ("appid", True),
        ("appid", 0),
        ("appid", 2**32),
        ("appid", "1"),
        ("playtime_forever", True),
        ("playtime_2weeks", -1),
        ("playtime_linux_forever", 1.5),
        ("playtime_deck_forever", 2**63),
        ("rtime_last_played", "123"),
        ("name", False),
        ("img_icon_url", ["invalid"]),
    ],
)
def test_malformed_numeric_and_metadata(field, value):
    assert (
        normalize(body([{**{"appid": 1}, field: value}]), Scope(), Clock()()).outcome
        == Outcome.INVALID
    )


def test_optional_null_zero_unknown_and_recent_scope():
    result = normalize(
        body(
            [
                {
                    "appid": 1,
                    "playtime_forever": 0,
                    "playtime_linux_forever": None,
                    "rtime_last_played": 0,
                    "future": {"nested": [1]},
                }
            ]
        ),
        Scope(),
        Clock()(),
    )
    assert result.outcome == Outcome.COMPLETE
    item = result.entries[0].library
    assert item.total_minutes == 0 and item.linux_minutes is None and item.last_played_raw == 0
    assert item.deck_minutes is None
    assert (
        normalize(
            body([{"appid": 1}, {"appid": 2}], kind="recent"),
            Scope("recent", recent_count=1),
            Clock()(),
        ).outcome
        == Outcome.INVALID
    )


@pytest.mark.parametrize(
    "status,outcome",
    [
        (401, Outcome.DENIED),
        (403, Outcome.DENIED),
        (429, Outcome.RATE_LIMITED),
        (408, Outcome.TRANSIENT),
        (500, Outcome.TRANSIENT),
        (503, Outcome.TRANSIENT),
        (404, Outcome.UNSUPPORTED),
        (302, Outcome.INVALID),
        (400, Outcome.INVALID),
    ],
)
def test_http_statuses(status, outcome):
    adapter = SteamAdapter(
        httpx.MockTransport(
            lambda request: httpx.Response(
                status, headers={"location": "https://untrusted.invalid", "retry-after": "3600"}
            )
        )
    )
    result = adapter.fetch(Scope(), "10001", Credentials())
    assert result.outcome == outcome
    if status == 429:
        assert result.retry_after == 3600


@pytest.mark.parametrize(
    "headers,content",
    [
        ({"content-type": "text/html"}, b"<html>"),
        ({"content-type": "application/json", "content-encoding": "gzip"}, b"bad"),
        ({"content-type": "application/json", "content-length": str(MAX_BODY + 1)}, b"{}"),
        ({"content-type": "application/json"}, b"x" * (MAX_BODY + 1)),
    ],
)
def test_response_bounds(headers, content):
    adapter = SteamAdapter(
        httpx.MockTransport(lambda request: httpx.Response(200, headers=headers, content=content))
    )
    assert adapter.fetch(Scope(), "10001", Credentials()).outcome in (
        Outcome.INVALID,
        Outcome.UNKNOWN,
    )


def test_exceptions_and_logs_redacted(caplog):
    def fail(request):
        raise RuntimeError(str(request.url))

    result = SteamAdapter(httpx.MockTransport(fail)).fetch(Scope(), "10001", Credentials())
    assert result.outcome == Outcome.UNKNOWN
    assert "synthetic-only" not in caplog.text + repr(result)
    assert "10001" not in caplog.text + repr(result)
    for error, expected in [
        (httpx.ReadTimeout("private"), Outcome.TIMEOUT),
        (httpx.ConnectError("private"), Outcome.TRANSIENT),
    ]:

        def fail_known(request, error=error):
            raise error

        assert (
            SteamAdapter(httpx.MockTransport(fail_known))
            .fetch(Scope(), "10001", Credentials())
            .outcome
            == expected
        )


def test_overall_deadline_and_unfulfilled_live_gate():
    clock = Clock()

    def slow(request):
        clock.advance(11)
        return httpx.Response(200, content=body(), headers={"content-type": "application/json"})

    assert (
        SteamAdapter(httpx.MockTransport(slow), clock=clock)
        .fetch(Scope(), "10001", Credentials())
        .outcome
        == Outcome.TIMEOUT
    )

    class NeverRead:
        def key(self):
            raise AssertionError("must not read credentials behind disabled gate")

    assert live_adapter().fetch(Scope(), "10001", NeverRead()).outcome == Outcome.DISABLED

    class Empty:
        def key(self):
            return None

    assert (
        SteamAdapter(httpx.MockTransport(slow)).fetch(Scope(), "10001", Empty()).outcome
        == Outcome.UNCONFIGURED
    )


def test_async_deadline_cancels_without_real_wait(monkeypatch):
    monkeypatch.setattr("steamcompass.steam.REQUEST_SECONDS", 0.01)

    async def slow(request):
        await asyncio.sleep(1)
        return httpx.Response(200, json={})

    assert (
        SteamAdapter(httpx.MockTransport(slow)).fetch(Scope(), "10001", Credentials()).outcome
        == Outcome.TIMEOUT
    )


def test_retry_after_forms_and_complexity_limits():
    now = Clock()()
    assert retry_after("45", now) == 45
    assert retry_after(formatdate(now + 120, usegmt=True), now) == 120
    assert retry_after("2592000", now) == 2592000  # never cap a long server delay downward
    for value in ("bad", "-1", "", None):
        assert retry_after(value, now) is None
    with pytest.raises(ValidationError):
        bounded_json(b"[" * 9 + b"]" * 9)
    with pytest.raises(ValidationError):
        bounded_json(b"[" + b"0," * 500001 + b"0]")
    with pytest.raises(ValidationError):
        replace(normalize(body(), Scope(), now), observed=now + 1)


def test_live_transport_gate_and_tls_construction_with_fake_backend(monkeypatch):
    from steamcompass.http_transport import GatedHTTPTransport

    request = httpx.Request("GET", ORIGIN + "/IPlayerService/GetOwnedGames/v1/")
    with pytest.raises(ValidationError):
        asyncio.run(GatedHTTPTransport().handle_async_request(request))
    calls = []

    class FakeBackend:
        def __init__(self, **kwargs):
            calls.append(kwargs)

        async def handle_async_request(self, request):
            return httpx.Response(200)

        async def aclose(self):
            pass

    # Test-only bypass uses a fake backend, with socket guard still active.
    monkeypatch.setattr("steamcompass.http_transport._live_authorized", lambda: True)
    monkeypatch.setattr("steamcompass.http_transport.httpx.AsyncHTTPTransport", FakeBackend)

    async def check():
        response = await GatedHTTPTransport().handle_async_request(request)
        await response.aclose()

    asyncio.run(check())
    assert (
        calls[0]["verify"] is True and calls[0]["trust_env"] is False and calls[0]["retries"] == 0
    )
    with pytest.raises(ValidationError):
        asyncio.run(
            GatedHTTPTransport().handle_async_request(
                httpx.Request("GET", "http://untrusted.invalid/")
            )
        )


def test_invalid_identity_unsupported_operation_and_content_length():
    adapter = SteamAdapter(
        httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                content=body(),
                headers={"content-type": "application/json", "content-length": "1"},
            )
        )
    )
    assert adapter.fetch(Scope(), "not-an-identifier", Credentials()).outcome == Outcome.INVALID
    assert adapter.fetch(Scope("manual"), "10001", Credentials()).outcome == Outcome.UNSUPPORTED
    assert adapter.fetch(Scope(), "10001", Credentials()).outcome == Outcome.INVALID


def test_cancelled_and_invalid_budget_do_not_escape():
    async def cancel(request):
        raise asyncio.CancelledError()

    adapter = SteamAdapter(httpx.MockTransport(cancel))
    assert adapter.fetch(Scope(), "10001", Credentials()).outcome == Outcome.CANCELLED
    for budget in (0, -1, float("nan"), float("inf")):
        assert (
            adapter.fetch(Scope(), "10001", Credentials(), budget_seconds=budget).outcome
            == Outcome.INVALID
        )
