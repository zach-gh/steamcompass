"""Targeted Phase 1C acceptance reproductions; synthetic transport and identities only."""

import json

import httpx2 as httpx
import pytest

from steamcompass.engine_models import Outcome, Scope, iso
from steamcompass.imports import commit, parse_import
from steamcompass.records import Consent
from steamcompass.snapshots import Snapshots
from steamcompass.steam import normalize
from tests.engine_support import body, build

DEFAULT_SCOPE = Scope()


def consent(host, profile, clock, status="granted", scope=DEFAULT_SCOPE):
    host.set_consent(
        profile.id, Consent(scope.consent, status, iso(clock()), "v1", "synthetic owner")
    )


def test_final_429_cooldown_reproduction(tmp_path):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(429, headers={"retry-after": "7200" if len(calls) == 3 else "2"})

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, respond)
    job = jobs.submit(actor, profile.id)
    for _ in range(3):
        jobs.run(job)
        with db.transaction() as c:
            eligible = c.execute("SELECT eligible FROM sync_jobs WHERE id=?", (job,)).fetchone()[0]
        if len(calls) < 3:
            clock.now = max(clock() + 3, eligible)
    final = clock()
    clock.advance(2)
    jobs.run(jobs.submit(actor, profile.id))
    assert len(calls) == 3
    with db.transaction() as c:
        assert c.execute("SELECT next_attempt FROM provider_budget").fetchone()[0] >= final + 7200


@pytest.mark.parametrize("empty,partial", [(False, False), (True, False), (False, True)])
def test_late_new_membership_reproduction(tmp_path, empty, partial):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    snapshots = Snapshots(store)
    snapshots.apply(
        actor, profile.id, normalize(body([] if empty else [{"appid": 1}]), Scope(), clock())
    )
    older = normalize(body([{"appid": 2}], count=2 if partial else 1), Scope(), clock() - 10)
    snapshots.apply(actor, profile.id, older)
    with db.transaction() as c:
        row = c.execute("SELECT state,observed FROM memberships WHERE appid=2").fetchone()
        assert tuple(row) == ("not_observed", clock())
        assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 2


def test_manual_metadata_poisoning_reproduction(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    Snapshots(store).apply(actor, profile.id, normalize(body(), Scope(), clock()))
    other = host.create_user("other")
    p2 = host.create_profile(
        "10002", Consent(Scope().consent, "granted", iso(clock()), "v1", "synthetic owner")
    )
    host.assign(other.id, p2.id)
    clock.advance(10)
    payload = json.dumps(
        {
            "schema_version": 1,
            "games": [
                {"appid": 1, "name": "private customized name", "icon_reference": "private-icon"}
            ],
        }
    ).encode()
    commit(store, store.trusted_actor(other.id), p2.id, parse_import(payload, "json", clock()))
    assert host.game(1).name != "private customized name"
    evidence = Snapshots(store).evidence(actor, profile.id, 1)
    assert all(row["scope"] != "manual:v1" for row in evidence["game"])


@pytest.mark.parametrize("revocation", ["consent", "assignment"])
def test_reauthorization_does_not_revalidate_old_job(tmp_path, revocation):
    def respond(request):
        if revocation == "consent":
            consent(host, profile, clock, "revoked")
            consent(host, profile, clock)
        else:
            host.revoke_assignment(user.id, profile.id)
            host.assign(user.id, profile.id)
        return httpx.Response(200, content=body(), headers={"content-type": "application/json"})

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, respond)
    job = jobs.submit(actor, profile.id)
    jobs.run(job)
    assert store.personal(actor).count(profile.id) == 0
    assert jobs.inspect(actor, profile.id)[0]["state"] == "cancelled"


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize("terminal", ["attempts", "budget", "revoked", "lease"])
def test_terminal_response_retains_cooldown(tmp_path, status, terminal):
    calls = []

    def respond(request):
        calls.append(1)
        if terminal == "budget":
            clock.advance(10)
        if terminal == "lease":
            clock.advance(61)
        if terminal == "revoked":
            consent(host, profile, clock, "revoked")
        return httpx.Response(status, headers={"retry-after": "7200"})

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, respond)
    job = jobs.submit(actor, profile.id)
    with db.transaction(write=True) as c:
        c.execute(
            "UPDATE sync_jobs SET attempts=?,execution_seconds=? WHERE id=?",
            (2 if terminal == "attempts" else 0, 20 if terminal == "budget" else 0, job),
        )
    jobs.run(job)
    with db.transaction() as c:
        assert c.execute("SELECT next_attempt FROM provider_budget").fetchone()[0] == clock() + 7200
        assert (
            c.execute("SELECT state FROM sync_jobs WHERE id=?", (job,)).fetchone()[0] != "pending"
        )
    consent(host, profile, clock)
    # Recreate Store/Jobs from the same on-disk state, another profile and scope.
    from steamcompass.jobs import Jobs
    from steamcompass.repository import Store

    restarted = Store(db)
    worker = Jobs(restarted, jobs.adapter, jobs.gate, clock=clock)
    p2 = host.create_profile(
        "10002",
        Consent(Scope(include_free=True).consent, "granted", iso(clock()), "v1", "synthetic owner"),
    )
    host.assign(user.id, p2.id)
    new_actor = restarted.trusted_actor(user.id)
    new_job = worker.submit(new_actor, p2.id, Scope(include_free=True))
    worker.run(new_job)
    assert len(calls) == 1
    worker.schedule(new_actor, p2.id, Scope(include_free=True), 3600)
    clock.advance(3600)
    assert worker.tick() == 1
    worker.run(new_job)
    assert len(calls) == 1


def test_existing_longer_cooldown_survives_inflight_response(tmp_path):
    def respond(request):
        with db.transaction(write=True) as c:
            c.execute("UPDATE provider_budget SET next_attempt=?", (clock() + 20000,))
        return httpx.Response(429, headers={"retry-after": "7200"})

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, respond)
    jobs.run(jobs.submit(actor, profile.id))
    with db.transaction() as c:
        assert (
            c.execute("SELECT next_attempt FROM provider_budget").fetchone()[0] == clock() + 20000
        )


def test_equal_time_membership_conflict_history_and_replay(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    snapshots = Snapshots(store)
    first = normalize(body([{"appid": 1}]), Scope(), clock())
    snapshots.apply(actor, profile.id, first)
    store.personal(actor).annotate(profile.id, 1, "keep note")
    manual = parse_import(
        b'{"schema_version":1,"games":[{"appid":3,"name":"local"}]}', "json", clock()
    )
    commit(store, actor, profile.id, manual)
    other = normalize(body([{"appid": 2}]), Scope(), clock())
    assert snapshots.apply(actor, profile.id, other) == Outcome.PARTIAL
    assert snapshots.apply(actor, profile.id, other) == Outcome.PARTIAL
    with db.transaction() as c:
        assert [
            tuple(r)
            for r in c.execute(
                "SELECT appid,state,conflicted FROM memberships WHERE scope=? ORDER BY appid",
                (Scope().key,),
            )
        ] == [(1, "present", 1), (2, "not_observed", 1)]
        assert c.execute("SELECT state FROM memberships WHERE appid=3").fetchone()[0] == "local"
        assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 3
        assert c.execute("SELECT count(*) FROM snapshot_items").fetchone()[0] == 3
    assert store.personal(actor).library(profile.id)[0].note == "keep note"
    # A strictly newer comparable complete observation resolves the membership uncertainty.
    clock.advance(1)
    snapshots.apply(actor, profile.id, normalize(body([{"appid": 2}]), Scope(), clock()))
    assert all(
        not row["conflicted"] for row in snapshots.evidence(actor, profile.id, 1)["membership"]
    )


def test_incompatible_scope_does_not_supply_absence_barrier(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    consent(host, profile, clock, scope=Scope(include_free=True))
    snapshots = Snapshots(store)
    snapshots.apply(actor, profile.id, normalize(body([]), Scope(), clock()))
    snapshots.apply(
        actor, profile.id, normalize(body([{"appid": 2}]), Scope(include_free=True), clock() - 5)
    )
    with db.transaction() as c:
        assert c.execute("SELECT state FROM memberships").fetchone()[0] == "present"


def test_shared_public_facts_and_private_provenance_boundary(tmp_path):
    from steamcompass.records import Game

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    host.put_games([Game(1, "public-fixture", iso(clock()), "Public name", "public-icon")])
    snapshots = Snapshots(store)
    snapshots.apply(actor, profile.id, normalize(body(), Scope(), clock()))
    baseline = snapshots.evidence(actor, profile.id, 1)
    public = host.game(1)
    other = host.create_user("other")
    p2 = host.create_profile(
        "10002", Consent(Scope().consent, "granted", iso(clock()), "v1", "synthetic owner")
    )
    host.assign(other.id, p2.id)
    second = store.trusted_actor(other.id)
    clock.advance(5)
    private = parse_import(
        b'{"schema_version":1,"games":[{"appid":1,"name":"private name",'
        b'"icon_reference":"private-icon"}]}',
        "json",
        clock(),
    )
    commit(store, second, p2.id, private)
    assert host.game(1) == public
    assert store.personal(second).game(p2.id, 1).name == "private name"
    assert store.personal(actor).game(profile.id, 1).name == "Synthetic one"
    assert snapshots.evidence(actor, profile.id, 1) == baseline
    assert snapshots.evidence(second, p2.id, 1)["game"][0]["reference"] not in json.dumps(baseline)
    from steamcompass.repository import AccessDenied

    with pytest.raises(AccessDenied):
        store.personal(actor).game(p2.id, 1)


@pytest.mark.parametrize("revocation", ["consent", "assignment", "identity"])
def test_pending_jobs_and_schedules_do_not_inherit_reauthorization(tmp_path, revocation):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    jobs.schedule(actor, profile.id, Scope(), 3600)
    old = jobs.submit(actor, profile.id)
    if revocation == "consent":
        consent(host, profile, clock, "revoked")
        consent(host, profile, clock)
    elif revocation == "assignment":
        host.revoke_assignment(user.id, profile.id)
        host.assign(user.id, profile.id)
    else:
        host.set_enabled(user.id, False)
        host.set_enabled(user.id, True)
    clock.advance(3600)
    assert jobs.tick() == 0
    # Explicit new submission cancels the obsolete active single-flight row.
    new = jobs.submit(actor, profile.id)
    assert new != old
    jobs.run(old)
    assert store.personal(actor).count(profile.id) == 0
    jobs.run(new)
    assert store.personal(actor).count(profile.id) == 1
    jobs.schedule(actor, profile.id, Scope(), 3600)
    clock.advance(3600)
    assert jobs.tick() == 1


def test_partial_health_and_manual_conflict_cli(tmp_path, monkeypatch, capsys):
    from steamcompass.cli import main

    calls = []

    def respond(request):
        calls.append(1)
        return httpx.Response(
            200,
            content=body(count=2 if len(calls) > 1 else 1),
            headers={"content-type": "application/json"},
        )

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path, respond)
    jobs.run(jobs.submit(actor, profile.id))
    first = jobs.health(actor, profile.id)
    clock.advance(10)
    jobs.run(jobs.submit(actor, profile.id))
    second = jobs.health(actor, profile.id)
    assert second["outcome"] == "partial"
    assert (
        first["last_complete"]
        == second["last_complete"]
        == first["last_success"]
        == second["last_success"]
    )
    # Same observation instant, incompatible manual values: durable partial result, redacted CLI.
    config = tmp_path / "settings.toml"
    config.write_text('[database]\npath="' + str(db.path) + '"')
    payload = tmp_path / "synthetic.json"
    payload.write_text('{"schema_version":1,"games":[{"appid":1,"total_minutes":20}]}')
    monkeypatch.setattr("steamcompass.cli.time.time", clock)
    prefix = [
        "--config",
        str(config),
        "import",
        "--operator-user",
        str(user.id),
        "--profile",
        str(profile.id),
        "--file",
        str(payload),
        "--commit",
    ]
    assert main(prefix) == 5
    assert "committed with conflicts (partial)" in capsys.readouterr().out


def test_v2_upgrade_private_metadata_authority_and_rollback(tmp_path):
    import sqlite3
    from dataclasses import replace

    from steamcompass.database import Database, DatabaseError
    from steamcompass.migrations import MIGRATIONS

    path = tmp_path / "upgrade.sqlite3"
    path.touch(mode=0o600)
    db = Database(path)
    db._migrate(MIGRATIONS[:2], fresh=True)
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO app_users VALUES (1,'synthetic','standard',1)")
        c.execute("INSERT INTO steam_profiles VALUES (1,'10001')")
        c.execute("INSERT INTO profile_assignments VALUES (1,1)")
        c.execute(
            "INSERT INTO games VALUES (1,'private-name','private-icon','manual','2026-"
            "01-01T00:00:00+00:00')"
        )
        c.execute(
            "INSERT INTO games VALUES (2,'public-name',NULL,'public-fixture','2026-01-"
            "01T00:00:00+00:00')"
        )
        c.execute(
            "INSERT INTO games VALUES (3,'unattributable-private',NULL,'manual','2026-"
            "01-01T00:00:00+00:00')"
        )
        c.execute(
            "INSERT INTO library(profile_id,appid,total_minutes,source,observed_at,sna"
            "pshot_reference) VALUES (1,1,4,'manual','2026-01-01T00:00:00+00:00','priv"
            "ate-snapshot')"
        )
        c.execute("INSERT INTO annotations VALUES (1,1,'keep note')")
        c.execute(
            "INSERT INTO snapshots VALUES ('private-snapshot',1,'manual:v1','manual',1"
            "00,'complete','synthetic-digest',1)"
        )
        c.execute("INSERT INTO memberships VALUES (1,1,'manual:v1','local',100,'private-snapshot')")
        c.execute(
            "INSERT INTO game_evidence VALUES (1,'name',100,'manual','manual:v1','priv"
            "ate-snapshot',0,0)"
        )
        c.execute(
            "INSERT INTO game_evidence VALUES (1,'icon_reference',100,'manual','manual"
            ":v1','private-snapshot',0,0)"
        )
        c.execute(
            "INSERT INTO game_evidence VALUES (2,'name',NULL,'public-fixture','legacy'"
            ",'legacy',1,0)"
        )
        c.execute("INSERT INTO game_evidence VALUES (3,'name',NULL,'manual','legacy','legacy',1,0)")
        c.execute(
            "INSERT INTO sync_jobs(id,principal,profile_id,provider,scope,state,create"
            "d,eligible) VALUES ('old-job',1,1,'steam','owned:free=0:appinfo=1','pendi"
            "ng',100,100)"
        )
        c.execute("INSERT INTO sync_schedules VALUES (1,1,'owned:free=0:appinfo=1',3600,3700)")
        c.execute("INSERT INTO provider_budget VALUES ('steam',999999)")
    broken = replace(
        MIGRATIONS[2],
        statements=(*MIGRATIONS[2].statements, "INSERT INTO missing_synthetic_table VALUES (1)"),
    )
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:2], broken))
    with sqlite3.connect(path) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 2
        assert c.execute("SELECT name FROM games WHERE appid=1").fetchone()[0] == "private-name"
        assert (
            c.execute("SELECT count(*) FROM sqlite_schema WHERE name='profile_games'").fetchone()[0]
            == 0
        )
    db.migrate()
    with db.transaction() as c:
        assert tuple(
            c.execute(
                "SELECT name,icon_reference FROM profile_games WHERE profile_id=1 AND appid=1"
            ).fetchone()
        ) == ("private-name", "private-icon")
        assert [tuple(r) for r in c.execute("SELECT appid,name FROM games ORDER BY appid")] == [
            (1, None),
            (2, "public-name"),
            (3, None),
        ]
        assert c.execute("SELECT count(*) FROM private_metadata_quarantine").fetchone()[0] == 3
        assert c.execute("SELECT count(*) FROM game_evidence").fetchone()[0] == 1
        assert c.execute("SELECT note FROM annotations").fetchone()[0] == "keep note"
        assert c.execute("SELECT total_minutes FROM library").fetchone()[0] == 4
        assert c.execute("SELECT state FROM sync_jobs").fetchone()[0] == "cancelled"
        assert c.execute("SELECT count(*) FROM sync_schedules").fetchone()[0] == 0
        assert c.execute("SELECT next_attempt FROM provider_budget").fetchone()[0] == 999999
        assert not c.execute("PRAGMA foreign_key_check").fetchall()


def test_complete_inventory_time_uses_observation_not_replay_time(tmp_path):
    from steamcompass.jobs import Jobs

    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    original = normalize(body(), Scope(), clock())

    class ReplayAdapter:
        synthetic = True

        def fetch(self, *args, **kwargs):
            return original

    jobs = Jobs(store, ReplayAdapter(), jobs.gate, clock=clock)
    jobs.run(jobs.submit(actor, profile.id))
    clock.advance(100)
    jobs.run(jobs.submit(actor, profile.id))
    assert jobs.health(actor, profile.id)["last_complete"] == original.observed


@pytest.mark.parametrize("first_empty", [False, True])
def test_equal_time_empty_positive_conflict_in_both_orders(tmp_path, first_empty):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    snapshots = Snapshots(store)
    empty = normalize(body([]), Scope(), clock())
    positive = normalize(body([{"appid": 1}]), Scope(), clock())
    snapshots.apply(actor, profile.id, empty if first_empty else positive)
    assert snapshots.apply(actor, profile.id, positive if first_empty else empty) == Outcome.PARTIAL
    assert snapshots.evidence(actor, profile.id, 1)["membership"][0]["conflicted"] == 1


def test_equal_time_partial_then_complete_absence_is_uncertain(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    snapshots = Snapshots(store)
    snapshots.apply(actor, profile.id, normalize(body([{"appid": 1}], count=2), Scope(), clock()))
    assert (
        snapshots.apply(actor, profile.id, normalize(body([]), Scope(), clock())) == Outcome.PARTIAL
    )
    assert snapshots.evidence(actor, profile.id, 1)["membership"][0]["conflicted"] == 1
