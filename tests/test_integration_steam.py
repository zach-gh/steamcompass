"""LIB-01, REV-01, LIB-03 and SEC-03. Disposable Steam lifecycle only."""

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from steamcompass.config import Settings
from steamcompass.credentials import CredentialError, Vault
from steamcompass.demo_steam import prepare, respond
from steamcompass.library import save_note
from steamcompass.repository import AccessDenied, Store
from steamcompass.steam_workflow import SteamWorkflow
from steamcompass.stewardship import Stewardship
from steamcompass.web import create_app
from tests.test_phase5_operations import SECRET
from tests.test_phase5_operations import ready as ready
from tests.test_web_security import ORIGIN, login, post
from tests.test_web_security import SECRET as WEB_SECRET
from tests.test_web_security import browser as browser


@pytest.fixture
def demo(ready):
    db, auth, _, vault, _, clock = ready
    token, csrf = auth.login("explorer", SECRET, "demo")
    vault.replace(token, csrf, "steam", "api-key", "synthetic-example")
    prepare(db, clock())
    return SteamWorkflow(Store(db), auth, vault, respond), token, csrf, clock


def enable(flow, token, kind, pid=1):
    flow.authorize(token, pid, kind, True, True, "ACTIVATE SYNTHETIC")


def restart(flow):
    return SteamWorkflow(flow.store, flow.auth, flow.coordinator.vault, flow.handler)


def test_disconnected_is_inert_and_missing_confirmation_refused(demo):
    flow, token, _, _ = demo
    closed = SteamWorkflow(flow.store, flow.auth, flow.coordinator.vault)
    assert not closed.status(token, 1)["demo"]
    with pytest.raises(AccessDenied):
        enable(closed, token, "owned")
    with pytest.raises(AccessDenied):
        flow.authorize(token, 1, "owned", True, False, "ACTIVATE SYNTHETIC")
    with pytest.raises(AccessDenied):
        flow.authorize(token, 1, "owned", True, True, "yes")
    assert closed.tick() == 0


def test_scoped_refreshes_resume_reconcile_and_preserve_organization(demo):
    flow, token, _, clock = demo
    for kind in ("owned", "recent"):
        enable(flow, token, kind)
        flow.request(token, 1, kind)
        flow.request(token, 1, kind, hours=168)
        flow.request(token, 1, kind, hours=1)
    enable(flow, token, "owned", 2)
    with flow.store.database.transaction() as c:
        assert c.execute("SELECT count(*) FROM sync_jobs").fetchone()[0] == 3
        assert (
            c.execute(
                "SELECT count(*) FROM sync_schedules WHERE due=?", (clock() + 3600,)
            ).fetchone()[0]
            == 2
        )
    for _ in range(3):
        assert restart(flow).tick() == 1
        clock.advance(2)
    with flow.store.database.transaction() as c:
        assert (
            c.execute("SELECT count(*) FROM sync_jobs WHERE outcome='complete'").fetchone()[0] == 3
        )
        assert c.execute("SELECT count(*) FROM library WHERE appid=4200001").fetchone()[0] == 2
        assert c.execute("SELECT count(*) FROM library WHERE profile_id=1").fetchone()[0] == 14
    save_note(flow.store, flow.auth, token, 1, 4200001, "keep my backlog notes")
    flow.request(token, 1, "recent", hours=0)
    clock.advance(3600)
    assert restart(flow).tick() == 1
    with flow.store.database.transaction() as c:
        assert (
            c.execute(
                "SELECT note FROM annotations WHERE appid=4200001 AND profile_id=1"
            ).fetchone()[0]
            == "keep my backlog notes"
        )
        assert tuple(
            c.execute(
                "SELECT total_minutes,recent_minutes FROM library "
                "WHERE appid=4200001 AND profile_id=1"
            ).fetchone()
        ) == (87, 35)
        assert c.execute("SELECT count(*) FROM sync_jobs").fetchone()[0] == 4
        assert c.execute("SELECT count(*) FROM library WHERE profile_id=1").fetchone()[0] == 14


def test_revoke_during_dispatch_cancels_health_and_write(demo):
    flow, token, _, _ = demo
    enable(flow, token, "owned")

    def revoke(request):
        flow.authorize(token, 1, "owned", False, False, "")
        return respond(request)

    flow.handler = revoke
    assert flow.tick() == 1
    item = flow.status(token, 1)["services"][0]
    assert item["health"]["outcome"] == "cancelled" and not item["enabled"]
    with flow.store.database.transaction() as c:
        assert c.execute("SELECT count(*) FROM library WHERE appid=4200001").fetchone()[0] == 0


def test_privacy_consent_clears_pending_schedules_and_staged_schema(demo):
    flow, token, _, clock = demo
    enable(flow, token, "achievements")
    flow.request(token, 1, "achievements", appid=3000000)
    flow.tick()
    enable(flow, token, "owned")
    flow.request(token, 1, "owned", hours=24)
    with flow.store.database.transaction() as c:
        assert c.execute("SELECT payload FROM enrichment_jobs").fetchone()[0]
    Stewardship(flow.store, flow.auth).consent(token, 1, "local.profile", False, False)
    clock.advance(10)
    assert restart(flow).tick() == 0
    with flow.store.database.transaction() as c:
        assert c.execute("SELECT payload FROM enrichment_jobs").fetchone()[0] is None
        assert c.execute("SELECT state FROM sync_jobs").fetchone()[0] == "cancelled"
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()


def test_revoked_key_blocks_identified_jobs_but_anonymous_review_succeeds(demo):
    flow, token, csrf, _ = demo
    enable(flow, token, "recent")
    flow.coordinator.vault.revoke(token, csrf, "steam", "api-key")
    with pytest.raises(CredentialError):
        enable(flow, token, "owned")
    enable(flow, token, "reviews")
    flow.request(token, 1, "reviews", appid=3000000)
    assert flow.tick() == 1
    owned, recent, reviews, _ = flow.status(token, 1)["services"]
    assert owned["consent"] == "not granted" and recent["attention"]
    assert reviews["health"]["outcome"] == "available"


@pytest.mark.parametrize("change", ["identity", "expiry", "oversize"])
def test_recheck_on_restart_never_adopts_changed_identity(demo, change):
    flow, token, csrf, clock = demo
    enable(flow, token, "owned")
    if change == "identity":
        with flow.store.database.transaction(write=True) as c:
            c.execute("UPDATE steam_profiles SET steamid='90000000000000009' WHERE id=1")
    elif change == "expiry":
        clock.advance(86401)
    else:
        flow.coordinator.vault.replace(token, csrf, "steam", "api-key", "synthetic-" + "a" * 120)
        with pytest.raises(CredentialError):
            enable(flow, token, "owned")
    assert restart(flow).tick() == 0
    with flow.store.database.transaction() as c:
        assert c.execute("SELECT state FROM sync_jobs").fetchone()[0] == "cancelled"


def test_rate_limit_spans_profile_scope_restart_and_anonymous_enrichment(demo):
    flow, token, _, clock = demo
    calls = []

    def limited(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "123"})
        return respond(request)

    flow.handler = limited
    enable(flow, token, "owned")
    flow.tick()
    enable(flow, token, "reviews")
    flow.request(token, 1, "reviews", appid=3000000)
    enable(flow, token, "recent", 2)
    clock.advance(122)
    restart(flow).tick()
    assert len(calls) == 1
    for _ in range(3):
        clock.advance(2)
        restart(flow).tick()
    assert len(calls) == 4
    assert flow.status(token, 1)["services"][0]["health"]["last_success"]


def test_strictest_installation_budget_persists_through_clock_rollback(demo):
    flow, token, _, clock = demo
    with flow.store.database.transaction(write=True) as c:
        c.execute(
            "UPDATE provider_contracts SET quota=1,window=120 WHERE operation='steam.reviews'"
        )
    enable(flow, token, "owned")
    enable(flow, token, "recent", 2)
    assert flow.tick() == 1
    clock.advance(-5)
    assert restart(flow).tick() == 0
    clock.advance(500)
    assert restart(flow).tick() == 0
    clock.advance(3600)
    assert restart(flow).tick() == 1


def test_normal_browser_has_history_only_and_rejects_forged_demo_activation(browser):
    client, auth = browser
    login(client)
    status = client.get("/steam?profile=1")
    assert status.status_code == 200
    assert "Import library" in status.text
    assert "Enable demo" not in status.text and "90000000000000001" not in status.text
    assert (
        post(
            client,
            "/steam?profile=1",
            kind="owned",
            intent="grant",
            owner="yes",
            confirmation="ACTIVATE SYNTHETIC",
        ).status_code
        == 403
    )
    with auth.db.transaction() as c:
        assert not c.execute("SELECT 1 FROM provider_activations").fetchone()


def test_steam_history_requires_assignment_and_hides_identity_from_standard_users(browser):
    client, auth = browser
    admin = auth.login("explorer", WEB_SECRET, "synthetic")[0]
    invitation = auth.invite(admin, "crew", "standard")
    auth.activate(invitation, WEB_SECRET, "synthetic")
    auth.assign(admin, 2, 1, True)
    client.get("/login")
    assert post(client, "/login", username="crew", password=WEB_SECRET).status_code == 303
    status = client.get("/steam?profile=1")
    assert status.status_code == 200 and "SteamID ending" not in status.text
    assert client.get("/steam?profile=2").status_code == 403


def test_demo_steam_form_requires_csrf_and_scope(demo):
    flow, _, _, _ = demo
    db = flow.store.database
    settings = Settings(database_path=db.path, credential_directory=flow.coordinator.vault.path)
    app = create_app(settings, _concept=True)
    app.state.auth.clock = flow.auth.clock
    with TestClient(app, base_url=ORIGIN) as client:
        client.get("/login")

        def send(url, **fields):
            return client.post(
                url,
                data={"csrf": client.cookies.get("sc_demo_8000_csrf"), **fields},
                headers={"origin": ORIGIN},
                follow_redirects=False,
            )

        assert send("/login", username="explorer", password=SECRET).status_code == 303
        for query, change in [
            ("?profile=1", {"csrf": "wrong"}),
            ("?profile=1", {"owner": "no"}),
            ("?profile=1", {"kind": "forged"}),
        ]:
            fields = dict(
                intent="grant", kind="reviews", owner="yes", confirmation="ACTIVATE SYNTHETIC"
            )
            assert send("/steam" + query, **(fields | change)).status_code == 403
        with db.transaction() as c:
            assert not c.execute("SELECT 1 FROM provider_activations").fetchone()


@pytest.mark.parametrize("length", [128, 129])
def test_steam_file_limit_checked_before_reservation(demo, length):
    flow, _, _, _ = demo
    directory = flow.coordinator.vault.path
    source = directory / "steam.fixture"
    source.write_text("synthetic-" + "a" * (length - 10) + "\n")
    source.chmod(0o600)
    vault = Vault(flow.store.database, flow.auth, directory, {("steam", "api-key"): source})
    with flow.store.database.transaction() as c:
        if length == 128:
            vault.validate_available(c, "steam", "api-key")
        else:
            with pytest.raises(CredentialError):
                vault.validate_available(c, "steam", "api-key")
        assert not c.execute("SELECT 1 FROM activation_budgets").fetchone()


@pytest.mark.parametrize("operation", ["revoke", "restore"])
def test_pending_personal_stages_stop_without_a_running_worker(demo, tmp_path_factory, operation):
    from steamcompass.database import Database
    from steamcompass.recovery import backup, restore

    flow, token, csrf, clock = demo
    db = flow.store.database
    enable(flow, token, "achievements")
    flow.request(token, 1, "achievements", appid=3000000)
    flow.tick()
    enable(flow, token, "owned", 2)
    flow.request(token, 2, "owned", hours=6)
    enable(flow, token, "reviews")
    flow.request(token, 1, "reviews", appid=3000001)
    with db.transaction() as c:
        assert c.execute(
            "SELECT payload FROM enrichment_jobs WHERE kind='achievements'"
        ).fetchone()[0]
    if operation == "revoke":
        flow.coordinator.vault.revoke(token, csrf, "steam", "api-key")
    else:
        tmp_path = tmp_path_factory.mktemp("isolated-recovery")
        copies = tmp_path / "backups"
        copies.mkdir(mode=0o700)
        (tmp_path / "isolated").mkdir(mode=0o700)
        bundle = backup(db, copies, now=clock())
        db = Database(tmp_path / "isolated" / "restored.sqlite3")
        restore(db, bundle, copies)
    with db.transaction() as c:
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        assert not c.execute("SELECT 1 FROM enrichment_jobs WHERE payload IS NOT NULL").fetchone()
        assert (
            c.execute("SELECT state FROM enrichment_jobs WHERE kind='achievements'").fetchone()[0]
            == "cancelled"
        )
        assert c.execute("SELECT state FROM sync_jobs").fetchone()[0] == "cancelled"
        assert c.execute("SELECT state FROM enrichment_jobs WHERE kind='reviews'").fetchone()[
            0
        ] == ("pending" if operation == "revoke" else "cancelled")


def test_demo_worker_restart_cannot_extend_contract_or_reissue_request(demo):
    flow, token, _, clock = demo
    db = flow.store.database
    enable(flow, token, "owned")
    assert flow.tick() == 1
    clock.advance(60)
    prepare(db, clock())
    assert restart(flow).tick() == 0
    with db.transaction() as c:
        assert (
            c.execute(
                "SELECT max(expires) FROM provider_contracts WHERE provider='steam'"
            ).fetchone()[0]
            == clock() + 86400 - 60
        )
        assert (
            c.execute("SELECT used FROM activation_budgets WHERE provider='steam'").fetchone()[0]
            == 1
        )


def test_assigned_observer_sees_active_grant_without_ownership_or_controls(demo):
    flow, token, _, _ = demo
    invitation = flow.auth.invite(token, "crew", "standard")
    flow.auth.activate(invitation, SECRET, "synthetic")
    flow.auth.assign(token, 2, 1, True)
    observer, _ = flow.auth.login("crew", SECRET, "crew")
    enable(flow, token, "owned")
    flow.request(token, 1, "owned", hours=12)
    overview = flow.status(observer, 1)
    assert overview["suffix"] == ""
    item = overview["services"][0]
    assert item["active"] and not item["enabled"] and not item["attention"]
    assert item["schedule"]["due"] < item["expires"]
    with pytest.raises(AccessDenied):
        flow.request(observer, 1, "owned")
