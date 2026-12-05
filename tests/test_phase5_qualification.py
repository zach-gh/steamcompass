"""No network: complete finite S-1/R-1 engine with invented inputs and durable intents."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import httpx2 as httpx
import pytest

from tools.prepare_phase5_qualification import Authorization, Stop, code_identity, run

NOW = 1800000000


def authorization(purpose):
    return Authorization(
        purpose,
        NOW + 3600,
        code_identity(),
        "owner-confirmed-finite-exercise",
        "10001" if purpose == "S-1" else "",
        False,
        True,
    )


def response(request):
    if "/IPlayerService/" in request.url.path:
        payload = {"response": {"game_count" if "Owned" in request.url.path else "total_count": 0}}
    else:
        payload = {
            "response": {
                "query_summary": {
                    "total_positive": 2,
                    "total_negative": 1,
                    "total_reviews": 3,
                    "num_reviews": 1,
                },
                "reviews": [{"review": "invented-private-review-never-retained"}],
            }
        }
    return httpx.Response(200, json=payload)


@pytest.mark.parametrize("purpose", ["S-1", "R-1"])
def test_exact_two_scopes_no_retry_no_body_retention(tmp_path, purpose):
    requests = []

    def send(request):
        requests.append(request)
        return response(request)

    ledger = tmp_path / "finite.jsonl"
    result = run(
        authorization(purpose),
        ledger,
        httpx.MockTransport(send),
        key="invented-key-only" if purpose == "S-1" else "",
        clock=lambda: NOW,
    )
    assert result["state"] == "complete" and len(requests) == 2
    assert all(r.url.host == "api.steampowered.com" and r.method == "GET" for r in requests)
    if purpose == "S-1":
        assert requests[0].url.params["include_appinfo"] == "true"
        assert requests[0].url.params["include_played_free_games"] == "false"
        assert requests[1].url.params["count"] == "100"
        assert all(r.url.params["steamid"] == "10001" for r in requests)
    else:
        scopes = [json.loads(r.url.params["input_json"]) for r in requests]
        assert [s["appid"] for s in scopes] == [620, 440]
        assert all(
            s["purchase_type"] == 0 and s["review_type"] == 0 and s["num_per_page"] == 1
            for s in scopes
        )
    assert ledger.stat().st_mode & 0o777 == 0o600
    saved = ledger.read_text()
    assert "invented-key-only" not in saved and "10001" not in saved
    assert "invented-private-review-never-retained" not in saved
    with pytest.raises(Stop):
        run(
            authorization(purpose),
            ledger,
            httpx.MockTransport(send),
            key="invented-key-only" if purpose == "S-1" else "",
            clock=lambda: NOW,
        )
    assert len(requests) == 2  # complete authorization remains consumed across restart


@pytest.mark.parametrize(
    "failure", ["429", "redirect", "timeout", "malformed", "oversize", "encoding", "interrupt"]
)
def test_failure_consumes_before_dispatch_and_never_retries(tmp_path, failure):
    calls = []
    ledger = tmp_path / "finite.jsonl"

    def send(request):
        calls.append(request)
        assert json.loads(ledger.read_text().splitlines()[-1])["state"] == "dispatch_intent"
        if failure == "timeout":
            raise httpx.ReadTimeout("invented sensitive URL")
        if failure == "interrupt":
            raise KeyboardInterrupt
        if failure in ("429", "redirect"):
            return httpx.Response(
                429 if failure == "429" else 302,
                headers={"location": "https://other.example.test/"},
            )
        if failure == "encoding":
            return httpx.Response(200, headers={"content-encoding": "gzip"})
        return httpx.Response(
            200,
            content=b"bad" if failure == "malformed" else b" " * (2 * 1024**2 + 1),
            headers={"content-type": "application/json"},
        )

    with pytest.raises(Stop, match="Finite qualification stopped"):
        run(authorization("R-1"), ledger, httpx.MockTransport(send), clock=lambda: NOW)
    assert len(calls) == 1
    assert ledger.read_text().endswith('{"state":"stopped"}\n')
    with pytest.raises(Stop):
        run(authorization("R-1"), ledger, httpx.MockTransport(send), clock=lambda: NOW)
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["expiry", "code", "consent", "scope", "identity"])
def test_approval_changes_refused_before_ledger_or_dispatch(tmp_path, change):
    auth = authorization("R-1")
    auth = {
        "expiry": replace(auth, expires=NOW),
        "code": replace(auth, code="changed"),
        "consent": replace(auth, consent="old"),
        "scope": replace(auth, scope_confirmed=False),
        "identity": replace(auth, identity="10001"),
    }[change]
    with pytest.raises(Stop):
        run(
            auth,
            tmp_path / "finite.jsonl",
            httpx.MockTransport(lambda r: pytest.fail("dispatch")),
            clock=lambda: NOW,
        )
    assert not (tmp_path / "finite.jsonl").exists()


def test_actual_transport_refused_before_any_authority_or_input(tmp_path):
    with pytest.raises(Stop):
        run(authorization("R-1"), tmp_path / "finite.jsonl", None, clock=lambda: NOW)
    assert not (tmp_path / "finite.jsonl").exists()


def test_concurrent_one_shot_has_only_one_dispatch_cohort(tmp_path):
    calls = []

    def send(request):
        calls.append(request)
        return response(request)

    def attempt():
        try:
            return run(
                authorization("R-1"),
                tmp_path / "finite.jsonl",
                httpx.MockTransport(send),
                clock=lambda: NOW,
            )["state"]
        except Stop:
            return "refused"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: attempt(), range(2))) == ["complete", "refused"]
    assert len(calls) == 2
