"""LIB-01 / OPS-01 / SEC-04/05/08. Two one-use pairs, one synthetic owner."""

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx2 as httpx
import pytest

from steamcompass.credentials import CredentialError
from steamcompass.steam import ENDPOINTS, ORIGIN
from tests.engine_support import Clock
from tools.qualification_runtime import Attestation, Refused
from tools.s2_rehearsal import KEY, OWNER, RUNTIME, _approve
from tools.s2_window import ORDER, Window, ledger


@pytest.fixture
def window(tmp_path):
    run = uuid4().hex
    clock = Clock()
    _approve(tmp_path, run, 1, clock())
    return Window(tmp_path, 1, run, RUNTIME, OWNER, clock)


def request_for(kind="owned"):
    params = {"steamid": OWNER}
    if kind == "owned":
        params.update(include_appinfo=True, include_played_free_games=False)
    else:
        params["count"] = 100
    return httpx.Request(
        "GET",
        ORIGIN + ENDPOINTS[kind],
        params={"format": "json", "input_json": json.dumps(params)},
        headers={"x-webapi-key": KEY, "accept-encoding": "identity"},
    )


def finish(window):
    with window.reserve() as pair:
        for kind in ORDER:
            with pair.intent(request_for(kind), KEY):
                pass
            pair.accept(kind)
            window.clock.advance(5)


def test_durable_receipt_before_each_dispatch_and_replay_rejected(window):
    path = window.path.with_suffix(".jsonl")
    with window.reserve() as pair:
        for kind in ORDER:
            with pair.intent(request_for(kind), KEY):
                assert json.loads(path.read_text().splitlines()[-1]) == {
                    "operation": kind,
                    "state": "dispatch_intent",
                }
            pair.accept(kind)
            window.clock.advance(5)
        with pytest.raises(Refused), pair.intent(request_for(), KEY):
            pytest.fail("extra request")
    snapshot = path.read_bytes()
    assert OWNER.encode() not in snapshot and KEY.encode() not in snapshot
    with pytest.raises(CredentialError), window.reserve():
        pytest.fail("reopened a spent pair")
    assert path.read_bytes() == snapshot


@pytest.mark.parametrize("case", ["expired", "rewind", "replaced", "changed"])
def test_clock_and_binding_rechecked_inside_pair(window, case):
    with pytest.raises(Refused), window.reserve() as pair:
        if case == "replaced":
            window.path.write_bytes(window.path.read_bytes())
        elif case == "changed":
            window.path.write_bytes(b"{}")
        else:
            window.clock.advance(300 if case == "expired" else -1)
        with pair.intent(request_for(), KEY):
            pytest.fail("stale permission")
    assert b"dispatch_intent" not in window.path.with_suffix(".jsonl").read_bytes()


@pytest.mark.parametrize("case", ["early", "out-of-order", "identity", "header", "origin", "key"])
def test_wrong_request_never_gets_an_intent(window, case):
    with pytest.raises(Refused), window.reserve() as pair:
        if case == "early":
            with pair.intent(request_for(), KEY):
                pass
            pair.accept("owned")
        request = request_for("recent" if case in ("early", "out-of-order") else "owned")
        if case == "identity":
            request.url = httpx.URL(str(request.url).replace(OWNER, "10003"))
        if case == "header":
            request.headers["cookie"] = "invented"
        if case == "origin":
            request.url = request.url.copy_with(host="example.invalid")
        with pair.intent(request, "synthetic-wrong" if case == "key" else KEY):
            pytest.fail("unexpected request")
    assert window.path.with_suffix(".jsonl").read_bytes().count(b"dispatch_intent") == int(
        case == "early"
    )


def test_second_request_failure_cannot_be_accepted_or_retried(window):
    with pytest.raises(Refused), window.reserve() as pair:
        with pair.intent(request_for(), KEY):
            pass
        pair.accept("owned")
        window.clock.advance(5)
        with pytest.raises(RuntimeError), pair.intent(request_for("recent"), KEY):
            raise RuntimeError()
        with pytest.raises(Refused):
            pair.accept("recent")
        with pytest.raises(Refused), pair.intent(request_for("recent"), KEY):
            pytest.fail("retry forbidden")
    assert window.path.with_suffix(".jsonl").read_bytes().count(b"dispatch_intent") == 2


@pytest.mark.parametrize(
    "case", ["incomplete", "overlap", "late", "runtime", "identity", "consent", "unattended"]
)
def test_restart_requires_same_approval_and_complete_receipt(window, case):
    finish(window)
    run = window.data["authorization_id"]
    root = window.path.parent
    clock = window.clock
    clock.advance({"overlap": 100, "late": 86400}.get(case, 3600))
    _approve(root, run, 2, clock())
    if case == "incomplete":
        ledger(root, 1, run).write_bytes(b'{"state":"stopped"}\n')
    if case == "consent":
        window.path.write_bytes(window.path.read_bytes().replace(b"baseline", b"revoked"))
    if case == "unattended":
        path = ledger(root, 2, run).with_suffix(".json")
        path.write_bytes(path.read_bytes().replace(b"attended-once", b"unattended"))
    runtime = Attestation({"other": 1}, {}) if case == "runtime" else RUNTIME
    owner = "10003" if case == "identity" else OWNER
    with pytest.raises(Refused):
        Window(root, 2, run, runtime, owner, clock)
    assert not ledger(root, 2, run).exists()


@pytest.fixture
def child_env(tmp_path):
    return {
        **os.environ,
        "TMPDIR": str(tmp_path),
        "PYTHONPATH": os.pathsep.join(
            (
                os.environ["PYTHONPATH"],
                str(Path(sys.modules["steamcompass"].__file__).resolve().parents[1]),
            )
        ),
    }


@pytest.mark.parametrize("arg", ["--live", "--key", "--approval"])
def test_no_live_or_operator_inputs(arg, child_env, tmp_path):
    child = subprocess.run(
        [sys.executable, "-m", "tools.s2_rehearsal", arg],
        env=child_env,
        capture_output=True,
        timeout=15,
    )
    assert child.returncode == 2 and not child.stdout and not child.stderr
    assert not list(tmp_path.glob("sc-s2-*"))


@pytest.mark.parametrize(
    ("scenario", "attempts"),
    [
        ("complete", 4),
        ("partial", 3),
        ("failed", 3),
        ("interrupted", 3),
        ("worker-loss", 3),
        ("no-change", 4),
        ("missing", 4),
    ],
)
def test_guarded_workers_dispose_on_all_outcomes(child_env, tmp_path, scenario, attempts):
    args = (
        ["-m", "tools.s2_rehearsal"]
        if scenario == "complete"
        else [
            "-c",
            f"import json, tools.s2_rehearsal as s; print(json.dumps(s.rehearse('{scenario}')))",
        ]
    )
    child = subprocess.run(
        [sys.executable, *args],
        env=child_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert not child.stderr
    assert json.loads(child.stdout) == {
        "mode": "synthetic",
        "windows": 2 if scenario == "complete" else 1,
        "intents": attempts,
        "outcome": "reconciled" if scenario == "complete" else "inconclusive",
        "removed": True,
    }
    assert not list(tmp_path.glob("sc-s2-*"))
