"""Disposable S-2 exercise. Synthetic credentials, guarded network, no operator inputs."""

import json
import multiprocessing
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx2 as httpx

from steamcompass.auth import Auth
from steamcompass.backlog import Backlog, personal
from steamcompass.credentials import Vault, directory, publish
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.engine_models import Outcome, Scope
from steamcompass.library import Browse, detail_data
from steamcompass.repository import AccessDenied, Store
from steamcompass.steam import normalize
from steamcompass.steam_workflow import LIBRARY, SteamWorkflow
from tests.engine_support import Clock
from tools.execute_qualification import read_approval
from tools.household_soak import require_guard
from tools.qualification_deadlines import hard_deadlines
from tools.qualification_runtime import Attestation, Refused
from tools.qualification_transport import deadline, termination_scope
from tools.s2_window import ORDER, Window, events, ledger, require

OWNER = "90000000000000001"
ACTIVITY = 4200001
OMITTED = 4200002
KEY = "synthetic-example"  # pragma: allowlist secret - invented fixture
PASSWORD = "synthetic invented journey only"  # pragma: allowlist secret - invented fixture
EDIT = {"note": "Synthetic checkpoint", "status": "in-progress", "tags": ["quiet"], "priority": 2}
RUNTIME = Attestation({"rehearsal": "synthetic-only"}, {})
SCENARIOS = ("complete", "partial", "failed", "no-change", "interrupted", "missing", "worker-loss")


def _approve(root, run, number, now):
    path = ledger(root, number, run).with_suffix(".json")
    body = {
        "purpose": f"S-2-{number}",
        "authorization_id": run,
        "identity": RUNTIME.identity,
        "issued": now,
        "expires": now + 300,
        "approval_file": str(path),
        "owner": OWNER,
        "consent": "owned-appinfo-no-free+recent-100",
        "release": "attended-once",
        "comparison": "baseline" if number == 1 else "owner-observed-increase",
    }
    with directory(root) as parent:
        publish(parent, path.name, json.dumps(body).encode(), initial=True)


def _fixture(kind, scenario, number):
    if number == 2 and scenario == "failed":
        return httpx.Response(429)
    if number == 2 and scenario == "interrupted":
        raise httpx.ReadError("synthetic interruption")
    delta = 30 if number == 2 and scenario != "no-change" else 0
    game = {"appid": ACTIVITY, "name": "Glass Harbor"}
    games = [game]
    if kind == "owned":
        field = "game_count"
        game["playtime_forever"] = 87 + delta
        if number == 1:
            games.append(
                {"appid": OMITTED, "name": "The Hollow Observatory", "playtime_forever": 0}
            )
    else:
        field = "total_count"
        if not (number == 2 and scenario == "missing"):
            game["playtime_2weeks"] = 35 + delta
    count = len(games) + int(number == 2 and scenario == "partial")
    return httpx.Response(200, json={"response": {field: count, "games": games}})


def _initialize(db, vault, auth):
    seed(db, PASSWORD)
    token, csrf = auth.login("explorer", PASSWORD, "invented")
    auth.activate(auth.invite(token, "observer", "standard"), PASSWORD, "invented")
    auth.assign(token, 2, 2, True)
    vault.initialize(token, csrf)
    vault.replace(token, csrf, "steam", "api-key", KEY)
    with db.transaction(write=True) as c:
        c.executemany(
            "INSERT INTO provider_contracts VALUES('steam',?,1,'authored:s2-only',?,1,1,1,4,86400)",
            [(scope.consent, auth.clock() + 86400) for scope in LIBRARY.values()],
        )


def _check_snapshot(flow, token, number, baseline=None):
    observer, _ = flow.auth.login("observer", PASSWORD, "invented")
    try:
        detail_data(flow.store, flow.auth, observer, "1", ACTIVITY, Browse())
    except AccessDenied:
        pass
    else:
        raise Refused()
    with flow.store.database.transaction() as c:
        require(not c.execute("SELECT 1 FROM library WHERE profile_id=2").fetchone())
        require(not c.execute("PRAGMA foreign_key_check").fetchone())
        require(c.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
        require(c.execute("SELECT count(*) FROM sync_jobs").fetchone()[0] == 2 * number)
        require(
            c.execute("SELECT used FROM activation_budgets WHERE provider='steam'").fetchone()[0]
            == 2 * number
        )
        require(
            c.execute(
                "SELECT count(*) FROM library WHERE profile_id=1 AND appid IN (?,?)",
                (ACTIVITY, OMITTED),
            ).fetchone()[0]
            == 2
        )
        require(
            tuple(
                c.execute(
                    "SELECT total_minutes,recent_minutes FROM library "
                    "WHERE profile_id=1 AND appid=?",
                    (OMITTED,),
                ).fetchone()
            )
            == (0, None)
        )
        saved = personal(c, 1, ACTIVITY)
        require(saved["revision"] == 1 and all(saved[k] == v for k, v in EDIT.items()))
        result = tuple(
            c.execute(
                "SELECT total_minutes,recent_minutes FROM library WHERE profile_id=1 AND appid=?",
                (ACTIVITY,),
            ).fetchone()
        )
        if number == 1:
            require(result == (87, 35))
        else:
            require(
                result == (117, 65)
                and all(v > old for v, old in zip(result, baseline, strict=True))
            )
    for service in flow.status(token, 1)["services"][:2]:
        require(service["health"]["outcome"] == "complete" and not service["pending"])
    return result


def _revoke(flow, token, csrf):
    for kind in ORDER:
        flow.authorize(token, 1, kind, False, False, "")
    flow.coordinator.vault.revoke(token, csrf, "steam", "api-key")
    require(flow.tick() == 0)


def _verify_revoked(db, scenario):
    with db.transaction() as c:
        require(
            c.execute(
                "SELECT count(*) FROM profile_consent WHERE profile_id=1 "
                "AND scope LIKE 'steam.%' AND status='revoked'"
            ).fetchone()[0]
            == 2
        )
        saved = personal(c, 1, ACTIVITY)
        require(saved["revision"] == 1 and all(saved[k] == v for k, v in EDIT.items()))
        if scenario != "complete":
            minutes = c.execute(
                "SELECT total_minutes,recent_minutes FROM library WHERE profile_id=1 AND appid=?",
                (ACTIVITY,),
            ).fetchone()
            # A complete first response in pair two can commit independently.
            require(tuple(minutes) == ((117 if scenario == "missing" else 87), 35))
        for table in (
            "sync_schedules",
            "sync_jobs WHERE state IN ('pending','running')",
            "provider_activations WHERE enabled=1",
            "provider_credentials WHERE ciphertext IS NOT NULL",
        ):
            require(not c.execute("SELECT 1 FROM " + table).fetchone())


def refuse_dispatch(_request):
    raise Refused()


def _recover_for_removal(root, db, rows):
    # The worker exited abruptly after a debit. Never run its queue before revocation.
    require(rows == list(events(2, RUNTIME.identity))[:2])
    clock = Clock()
    clock.advance(3650)
    auth = Auth(db, clock)
    vault = Vault(db, auth, root / "keys")
    flow = SteamWorkflow(Store(db), auth, vault, refuse_dispatch)
    token, csrf = auth.login("explorer", PASSWORD, "invented")
    with db.transaction() as c:
        require(
            c.execute(
                "SELECT count(*) FROM sync_jobs WHERE state='running' AND attempts=1"
            ).fetchone()[0]
            == 1
        )
    _revoke(flow, token, csrf)


def _observe(root, run, number, scenario):
    require_guard()
    clock = Clock()
    db = Database(root / "observation.sqlite3")
    auth = Auth(db, clock)
    keys = root / "keys"
    vault = Vault(db, auth, keys)
    baseline = None
    if number == 1:
        keys.mkdir(mode=0o700)
        _initialize(db, vault, auth)
    else:
        # A new process opens the same records before the next scheduled run.
        clock.advance(1800)

        offline = SteamWorkflow(Store(db), auth, vault, refuse_dispatch)
        offline_token, _ = auth.login("explorer", PASSWORD, "invented")
        require(offline.tick() == 0)
        baseline = _check_snapshot(offline, offline_token, 1)
        clock.advance(1810)
    token, csrf = auth.login("explorer", PASSWORD, "invented")
    window = Window(root, number, run, RUNTIME, OWNER, clock)
    with hard_deadlines(), termination_scope(), window.reserve() as pair:

        def mock(request):
            with pair.intent(request, KEY) as kind:
                if number == 2 and scenario == "worker-loss":
                    os._exit(23)  # Only the spawned synthetic worker, before a reply.
                response = _fixture(kind, scenario, number)
                if response.status_code == 200:
                    result = normalize(response.content, Scope(kind), clock())
                    # A partial response must never become this exercise's new baseline.
                    require(result.outcome == Outcome.COMPLETE)
                    target = next(e.library for e in result.entries if e.game.appid == ACTIVITY)
                    if kind == "recent":
                        require(target.recent_minutes is not None)
                return response

        flow = SteamWorkflow(Store(db), auth, vault, mock)
        successful = False
        try:
            if number == 1:
                for kind in ORDER:
                    flow.authorize(token, 1, kind, True, True, "ACTIVATE SYNTHETIC")
                    flow.request(token, 1, kind, hours=1)
            with deadline(time.monotonic() + 30):
                for index, kind in enumerate(ORDER):
                    require(flow.tick() == 1)
                    health = flow.status(token, 1)["services"][index]["health"]
                    require(health and health["outcome"] == "complete")
                    require(health["last_success"] == health["last_attempt"] == clock())
                    pair.accept(kind)
                    clock.advance(5)
            if number == 1:
                Backlog(flow.store, auth).edit(token, 1, ACTIVITY, 0, EDIT)
            _check_snapshot(flow, token, number, baseline)
            successful = True
        finally:
            if number == 2 or not successful:
                _revoke(flow, token, csrf)


def _worker(root, run, number, scenario):
    try:
        _observe(root, run, number, scenario)
    except BaseException:
        raise SystemExit(2) from None


def rehearse(scenario="complete"):
    require_guard()
    require(scenario in SCENARIOS)
    run = uuid4().hex
    attempts = 0
    completed = 0
    with TemporaryDirectory(prefix="sc-s2-") as folder:
        root = Path(folder)
        for number in (1, 2):
            _approve(root, run, number, Clock()() + (3610 if number == 2 else 0))
            worker = multiprocessing.get_context("spawn").Process(
                target=_worker, args=(root, run, number, scenario)
            )
            worker.start()
            try:
                worker.join(60)
            finally:
                if worker.is_alive():
                    worker.kill()
                    worker.join()
                code = worker.exitcode
                worker.close()
            receipt = read_approval(ledger(root, number, run))[0]
            rows = [json.loads(line) for line in receipt.splitlines()]
            attempts += sum(row["state"] == "dispatch_intent" for row in rows)
            if number == 2:
                db = Database(root / "observation.sqlite3")
                if scenario == "worker-loss":
                    require(code == 23)
                    _recover_for_removal(root, db, rows)
                _verify_revoked(db, scenario)
            if code != 0 or rows != list(events(number, RUNTIME.identity)):
                break
            completed += 1
    require(not root.exists())
    return {
        "mode": "synthetic",
        "intents": attempts,
        "windows": completed,
        "outcome": "reconciled" if completed == 2 else "inconclusive",
        "removed": True,
    }


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 1)
        summary = rehearse()
    except BaseException:
        raise SystemExit(2) from None
    print(json.dumps(summary, sort_keys=True))
    raise SystemExit(0 if summary["windows"] == 2 else 2)
