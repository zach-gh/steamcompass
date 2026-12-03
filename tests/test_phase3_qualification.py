"""Zero-provider-request rehearsal of the proposed bounded qualification harness."""

import asyncio
import json
import logging
import os

import httpx2 as httpx
import pytest

from steamcompass.credentials import Secret, directory
from tools import qualify_itad as q

MARKER = "synthetic-qualification-header-fixture"


def run(tmp_path, handler):
    with directory(tmp_path) as parent:
        ledger = q.Ledger(parent)
        try:
            result = asyncio.run(
                q.plan(httpx.MockTransport(handler), Secret(MARKER), ledger, spacing=0)
            )
            return result
        finally:
            ledger.close()


def test_exact_ten_request_positive_rehearsal_and_no_secret_ledger(tmp_path):
    calls = []

    def handler(request):
        assert request.url.scheme == "https" and request.url.host == "api.isthereanydeal.com"
        assert MARKER not in str(request.url) and MARKER not in repr(request)
        if request.url.path.startswith("/games/"):
            assert request.headers["ITAD-API-Key"] == MARKER
        assert "steamid" not in request.url.params and "key" not in request.url.params
        calls.append((request.method, request.url.path))
        return q.fixture(request)

    result = run(tmp_path, handler)
    assert result["requests"] == 10 and len(calls) == 10
    assert result["general_current"]["offers"] == 3
    assert result["strict_offer_comparability"] == "unqualified"
    assert result["history"]["no_offer_gaps"] == 1
    text = (tmp_path / q.LEDGER).read_text()
    assert MARKER not in text and "http" not in text.replace("http-status", "")
    with directory(tmp_path) as parent, pytest.raises(q.Stop):
        q.Ledger(parent)


@pytest.mark.parametrize("status", [301, 401, 403, 429, 503, 500])
def test_http_fail_stop_never_retries_or_continues(tmp_path, status):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(
            status, headers={"location": "https://unapproved.example/", "retry-after": "1"}
        )

    with pytest.raises(q.Stop):
        run(tmp_path, handler)
    assert calls == [1]
    lines = [json.loads(line) for line in (tmp_path / q.LEDGER).read_text().splitlines()]
    assert sum(row["event"] == "dispatch-intent" for row in lines) == 1


@pytest.mark.parametrize(
    "failure", ["shop_map_dict", "ambiguous_shop", "missing_game", "currency", "unexpected_id"]
)
def test_contract_failures_stop_before_remaining_requests(tmp_path, failure):
    calls = []

    def handler(request):
        calls.append(1)
        response = q.fixture(request)
        data = json.loads(response.content)
        if failure == "shop_map_dict" and request.url.path == "/service/shops/map/v1":
            data = {"777": "Steam"}  # schema is an array of id/title objects, not a dictionary
        elif failure == "ambiguous_shop" and request.url.path == "/service/shops/v1":
            data.append(dict(id=778, title="Steam", deals=0, games=0, update=None))
        elif failure == "missing_game" and request.url.path == "/games/lookup/v1":
            data = {"found": False}
        elif failure == "currency" and request.url.path == "/games/prices/v3":
            data[0]["deals"][0]["price"]["currency"] = "JPY"
        elif failure == "unexpected_id" and request.url.path == "/games/prices/v3":
            data[0]["id"] = "00000000-0000-0000-0000-000000000001"
        return httpx.Response(200, json=data)

    with pytest.raises((q.Stop, ValueError)):
        run(tmp_path, handler)
    assert len(calls) < 10


def test_permit_requires_exact_clean_reviewed_head_and_explicit_terms(tmp_path, monkeypatch):
    permit = tmp_path / "permit.json"
    value = dict(
        plan=q.PLAN,
        reviewed_commit="synthetic-reviewed-head",
        terms_reviewed=True,
        use_permitted=True,
        qualification_directory=str(tmp_path),
    )
    permit.write_text(json.dumps(value))
    permit.chmod(0o600)

    def git(args, **kwargs):
        return "synthetic-reviewed-head\n" if "rev-parse" in args else ""

    monkeypatch.setattr(q.subprocess, "check_output", git)
    with directory(tmp_path) as parent:
        q.permit(parent)
        value["terms_reviewed"] = False
        permit.write_text(json.dumps(value))
        with pytest.raises(q.Stop):
            q.permit(parent)
        value["terms_reviewed"] = True
        value["reviewed_commit"] = "other-reviewed-head"
        permit.write_text(json.dumps(value))
        with pytest.raises(q.Stop):
            q.permit(parent)


def test_mocked_live_boundary_tls_no_proxy_retries_cleanup_redaction(tmp_path, monkeypatch, caplog):
    source = tmp_path / q.CREDENTIAL
    source.write_text(MARKER)
    source.chmod(0o600)
    settings = []
    calls = []

    def handler(request):
        calls.append(1)
        logging.getLogger("httpcore2").debug(MARKER)
        return q.fixture(request)

    def factory(**kwargs):
        settings.append(kwargs)
        return httpx.MockTransport(handler)

    monkeypatch.setattr(
        q, "permit", lambda parent: None
    )  # synthetic permit; all transport remains mocked
    monkeypatch.setattr(q.httpx, "AsyncHTTPTransport", factory)
    caplog.set_level(logging.DEBUG)
    with directory(tmp_path) as parent:
        result = q.run_live(parent)
    assert result["requests"] == 10 and len(calls) == 10
    assert settings[0]["verify"] is True and settings[0]["trust_env"] is False
    assert settings[0]["retries"] == 0
    assert not source.exists() and MARKER not in caplog.text
    assert MARKER not in (tmp_path / q.LEDGER).read_text()


def test_mocked_failure_cleans_ephemeral_input_and_preserves_consumed_ledger(tmp_path, monkeypatch):
    source = tmp_path / q.CREDENTIAL
    source.write_text(MARKER)
    source.chmod(0o600)
    monkeypatch.setattr(q, "permit", lambda parent: None)
    monkeypatch.setattr(
        q.httpx,
        "AsyncHTTPTransport",
        lambda **kwargs: httpx.MockTransport(lambda request: httpx.Response(403)),
    )
    with directory(tmp_path) as parent, pytest.raises(q.Stop):
        q.run_live(parent)
    assert not source.exists()
    assert (tmp_path / q.LEDGER).stat().st_mode & 0o777 == 0o600
    with directory(tmp_path) as parent, pytest.raises(q.Stop):
        q.run_live(parent)


def test_ledger_fsync_failure_closes_descriptor_and_preserves_fail_stop(tmp_path, monkeypatch):
    original_close = os.close
    closed = []

    def close(fd):
        closed.append(fd)
        original_close(fd)

    def full(fd):
        raise OSError("synthetic disk-full")

    with directory(tmp_path) as parent:
        monkeypatch.setattr(os, "close", close)
        monkeypatch.setattr(os, "fsync", full)
        with pytest.raises(q.Stop):
            q.Ledger(parent)
    assert closed and (tmp_path / q.LEDGER).exists()


def test_synthetic_ordinary_interrupt_removes_input_without_renewing_ledger(tmp_path, monkeypatch):
    source = tmp_path / q.CREDENTIAL
    source.write_text(MARKER)
    source.chmod(0o600)
    monkeypatch.setattr(q, "permit", lambda parent: None)
    monkeypatch.setattr(q.httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(q.fixture))

    async def interrupted(*args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(q, "plan", interrupted)
    with directory(tmp_path) as parent, pytest.raises(KeyboardInterrupt):
        q.run_live(parent)
    assert not source.exists()
    with directory(tmp_path) as parent, pytest.raises(q.Stop):
        q.Ledger(parent)
