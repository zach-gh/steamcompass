"""BACK-01 / COMP-02 / REC-01: explicit personal truth and adversarial profile scopes."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from steamcompass.auth import Auth
from steamcompass.backlog import Backlog, Query, personal, statistics, tags
from steamcompass.config import Settings
from steamcompass.database import Database, DatabaseError
from steamcompass.design_demo import seed
from steamcompass.devices import Devices, execution, experience, get_device, stamp
from steamcompass.enrichment import Enrichment, PublicObservation
from steamcompass.estimates import Estimate, put_synthetic
from steamcompass.library import GameMissing
from steamcompass.migrations import MIGRATIONS, Migration
from steamcompass.recommendations import Query as Discover
from steamcompass.recommendations import Recommendations
from steamcompass.records import Role, ValidationError
from steamcompass.repository import AccessDenied, Store
from steamcompass.web import create_app

PASSWORD = "synthetic personal compass journey"  # pragma: allowlist secret - authored fixture
AID = 3000000


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "personal.sqlite3")
    seed(db, PASSWORD)
    store, auth = Store(db), Auth(db)
    token, csrf = auth.login("explorer", PASSWORD, "synthetic")
    return db, store, auth, token, csrf


def get(ready, aid=AID):
    db, _, _, _, _ = ready
    with db.transaction() as c:
        return personal(c, 1, aid)


def test_v16_checksums_upgrade_and_both_new_migration_rollback(tmp_path):
    frozen = json.loads(
        (Path(__file__).parent / "fixtures/phase3-final-migrations.json").read_text()
    )
    assert {str(m.version): m.checksum for m in MIGRATIONS[:16]} == frozen
    for version in (17, 18, 19):
        db = Database(tmp_path / f"upgrade{version}.sqlite3")
        db.path.touch(mode=0o600)
        db._migrate(MIGRATIONS[: version - 1], fresh=True)
        broken = Migration(
            version, (*MIGRATIONS[version - 1].statements, "SELECT invented_failure()")
        )
        with pytest.raises(DatabaseError):
            db._migrate((*MIGRATIONS[: version - 1], broken))
        with db._connection() as c:
            assert c.execute("PRAGMA user_version").fetchone()[0] == version - 1
        db.migrate()
        with db.transaction() as c:
            assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.status().value == "initialized"


def test_manual_status_zero_playtime_preservation_and_exact_denominators(ready):
    db, store, auth, token, _ = ready
    b = Backlog(store, auth)
    assert get(ready)["status"] == "unclassified"
    b.edit(
        token,
        1,
        AID,
        0,
        {
            "status": "completed",
            "tags": ["Cafe\u0301", "CAFÉ"],
            "note": "one general note",
            "excluded": True,
        },
    )
    assert get(ready)["tags"] == ["café"]
    with db.transaction(write=True) as c:
        c.execute("UPDATE library SET total_minutes=0 WHERE profile_id=1 AND appid=?", (AID,))
        c.execute(
            "UPDATE memberships SET state='not_observed' WHERE profile_id=1 AND appid=?", (AID,)
        )
    assert get(ready)["status"] == "completed"
    assert get(ready)["note"] == "one general note"
    with db.transaction() as c:
        stats = statistics(c, 1)
    assert stats["total"] == 12 and stats["confirmed_games"] == 0
    assert stats["classified"] == 1 and stats["statuses"]["unclassified"] == 11
    assert stats["tagged"] == stats["excluded"] == 1
    assert stats["explicit_backlog"] == 0 and stats["known_playtime_count"] == 10
    b.edit(token, 1, AID, 1, {"status": "unstarted"})
    assert b.browse(token, "1", Query(status="unstarted"))["count"] == 1
    with pytest.raises(ValidationError):
        b.edit(token, 1, AID, 1, {"status": "completed"})


@pytest.mark.parametrize(
    "values",
    [["a"] * 21, ["x" * 33], ["\x00"], ["\ud800"], ["\u202eevil"], [" "], ["a,b"], "wrong", [None]],
)
def test_tag_bounds(values):
    with pytest.raises(ValidationError):
        tags(values)


@pytest.mark.parametrize(
    "values",
    [
        {"status": "finished"},
        {"priority": True},
        {"priority": 4},
        {"excluded": 1},
        {"session_minutes": 0},
        {"normal_minutes": True},
        {"note": "x" * 4097},
        {"sql": "DROP TABLE"},
    ],
)
def test_annotation_validation(ready, values):
    _, store, auth, token, _ = ready
    with pytest.raises(ValidationError):
        Backlog(store, auth).edit(token, 1, AID, 0, values)
    assert get(ready)["revision"] == 0


def test_bulk_atomic_scope_revision_and_tag_vocabulary(ready):
    db, store, auth, token, _ = ready
    b = Backlog(store, auth)
    with pytest.raises(GameMissing):
        b.bulk(token, 1, [(AID, 0), (1, 0)], {"status": "completed"})
    assert get(ready)["revision"] == 0
    b.bulk(token, 1, [(AID, 0), (AID + 1, 0)], {"status": "in-progress", "tags": ["Shared"]})
    assert b.browse(token, "1", Query(tag="SHARED"))["count"] == 2
    assert b.browse(token, "2", Query())["tags"] == []
    with pytest.raises(ValidationError):
        b.bulk(token, 1, [(AID, 0), (AID + 1, 1)], {"status": "abandoned"})
    assert get(ready, AID + 1)["status"] == "in-progress"
    with pytest.raises(ValidationError):
        b.bulk(token, 1, [(AID, 1)] * 101, {"status": "completed"})


@pytest.mark.parametrize(
    "raw",
    [
        {"version": 2, "filters": {}},
        {"version": True, "filters": {}},
        {"version": 1, "filters": {"sql": "x"}},
        {
            "version": 1,
            "filters": {
                "q": "",
                "status": "",
                "tag": "",
                "excluded": "",
                "sort": "name",
                "size": True,
            },
        },
    ],
)
def test_saved_search_rejects_unknown_schema(raw):
    with pytest.raises(ValidationError):
        Query.load(json.dumps(raw))


def test_search_lifecycle_scope_limits_and_determinism(ready):
    _, store, auth, token, _ = ready
    b = Backlog(store, auth)
    q = Query(status="completed", sort="priority", tag="café")
    b.save_search(token, 1, "Evening", q)
    data = b.browse(token, "1", Query())
    sid = data["searches"][0]["id"]
    assert b.browse(token, "1", Query(), sid)["query"] == q
    with pytest.raises(GameMissing):
        b.browse(token, "2", Query(), sid)
    b.save_search(token, 1, "Weekend", Query(sort="status"), sid, 1)
    with pytest.raises(ValidationError):
        b.save_search(token, 1, "Old", q, sid, 1)
    b.save_search(token, 1, "Weekend", q, sid, 2, True)
    assert b.browse(token, "1", Query())["searches"] == []
    for n in range(50):
        b.save_search(token, 1, f"Search {n}", q)
    with pytest.raises(ValidationError):
        b.save_search(token, 1, "One too many", q)
    a = b.browse(token, "1", Query(size=3))
    z = b.browse(token, "1", Query(size=3, page=2))
    assert not {r["appid"] for r in a["games"]} & {r["appid"] for r in z["games"]}


def device_setup(ready):
    db, store, auth, token, _ = ready
    service = Devices(store, auth)
    host = service.put(
        token,
        1,
        "Invented Linux host",
        "linux-desktop",
        {"os": "linux", "gpu": "amd", "execution": "proton", "variant": "official"},
    )
    client = service.put(
        token,
        1,
        "Invented streaming client",
        "streaming",
        {"gpu": "intel", "input": "controller"},
        host,
    )
    handheld = service.put(token, 1, "Invented handheld", "handheld", {})
    return service, host, client, handheld


def observe(ready, service, did, assessment="works", aid=AID):
    db, _, _, token, _ = ready
    with db.transaction() as c:
        d = get_device(c, 1, did)
        e = experience(c, 1, aid, d)
        s = stamp(d, execution(c, 1, d))
    service.observe(
        token,
        1,
        aid,
        did,
        d["revision"],
        d["context_revision"],
        e["revision"],
        assessment,
        "Invented device observation",
        None,
        s,
    )


def test_devices_host_client_stale_reassessment_and_deletion(ready):
    db, store, auth, token, _ = ready
    service, host, client, handheld = device_setup(ready)
    observe(ready, service, client)
    with db.transaction() as c:
        d = get_device(c, 1, client)
        h = execution(c, 1, d)
        assert d["spec"]["gpu"] == "intel" and h["spec"]["gpu"] == "amd"
        assert not experience(c, 1, AID, d)["stale"]
        assert experience(c, 1, AID, get_device(c, 1, handheld))["assessment"] == "unknown"
    service.put(token, 1, "Renamed only", "linux-desktop", h["spec"], None, host, 1, 1)
    with db.transaction() as c:
        assert not experience(c, 1, AID, get_device(c, 1, client))["stale"]
    service.put(
        token, 1, "Changed GPU", "linux-desktop", {**h["spec"], "gpu": "nvidia"}, None, host, 2, 1
    )
    with db.transaction() as c:
        assert experience(c, 1, AID, get_device(c, 1, client))["stale"]
    observe(ready, service, client)
    service.delete(token, 1, host, 3, 2)
    with db.transaction() as c:
        d = get_device(c, 1, client)
        assert d["host_id"] is None and execution(c, 1, d) is None
        assert experience(c, 1, AID, d)["stale"]
    with pytest.raises(ValidationError):
        observe(ready, service, client)


def test_device_cross_profile_recursion_and_scope(ready):
    db, store, auth, token, _ = ready
    service, host, client, handheld = device_setup(ready)
    other = service.put(token, 2, "Other host", "desktop", {})
    for target in (other, client):
        with pytest.raises((ValidationError, GameMissing)):
            service.put(token, 1, "Invalid client", "streaming", {}, target)
    with pytest.raises(ValidationError):
        service.put(token, 1, "Recursive", "streaming", {}, None, host, 1, 1)
    with pytest.raises(ValidationError):
        service.put(token, 1, "Self", "streaming", {}, host, host, 1, 1)
    with pytest.raises(ValidationError):
        service.put(token, 1, "Stale", "linux-desktop", {}, None, host, 0, 0)
    with pytest.raises(GameMissing):
        service.delete(token, 2, host, 1, 1)


def test_device_count_and_unknown_hardware(ready):
    _, _, _, token, _ = ready
    service, host, client, handheld = device_setup(ready)
    for n in range(29):
        service.put(token, 1, f"Optional {n}", "desktop", {})
    with pytest.raises(ValidationError):
        service.put(token, 1, "Overflow", "desktop", {})


def test_ranker_full_population_exclusions_modes_and_unknown_policy(ready):
    db, store, auth, token, _ = ready
    enrich = Enrichment(store)
    for offset in range(12):
        enrich.public(
            PublicObservation(
                AID + offset, {"app_type": "game", "single_player": offset % 2 == 0}, auth.clock()
            )
        )
    rec = Recommendations(store, auth)
    assert rec.browse(token, "1", Discover())["count"] == 0
    q = Discover(uncertainty="explore", retained=True, size=2)
    result = rec.browse(token, "1", q)
    assert result["count"] == 12
    b = Backlog(store, auth)
    b.edit(token, 1, AID + 11, 0, {"priority": 3, "status": "in-progress"})
    b.edit(token, 1, AID + 10, 0, {"excluded": True, "priority": 3})
    result = rec.browse(token, "1", q)
    assert result["count"] == 11 and result["games"][0]["appid"] == AID + 11
    assert result == rec.browse(token, "1", q)
    assert result["games"][0]["score"] == sum(result["games"][0]["components"].values())

    class Last:
        def randrange(self, stop):
            assert stop == 11
            return stop - 1

    chosen = rec.browse(token, "1", replace(q, page=100), pick=True, rng=Last())
    assert chosen["picked"]["appid"] not in (AID + 10, AID + 11) and chosen["games"] == []
    assert rec.browse(token, "1", replace(q, mode="single_player"))["count"] == 5
    assert rec.browse(token, "1", replace(q, mode="online_coop"))["count"] == 0
    assert rec.browse(token, "1", replace(q, controller=True))["count"] == 0
    assert rec.browse(token, "2", q)["count"] == 0


def test_personal_device_precedence_streaming_and_completion_session_distinction(ready):
    db, store, auth, token, _ = ready
    service, host, client, handheld = device_setup(ready)
    Enrichment(store).public(PublicObservation(AID, {"app_type": "game"}, auth.clock()))
    b = Backlog(store, auth)
    b.edit(token, 1, AID, 0, {"normal_minutes": 4800, "session_minutes": 20})
    rec = Recommendations(store, auth)
    observe(ready, service, client)
    q = Discover(device=client, session=30, retained=True)
    assert rec.browse(token, "1", q)["count"] == 1
    assert rec.browse(token, "1", replace(q, device=host))["count"] == 0
    assert rec.browse(token, "1", replace(q, device=handheld))["count"] == 0
    assert rec.browse(token, "1", replace(q, completion=120))["count"] == 0
    observe(ready, service, client, "avoid")
    assert rec.browse(token, "1", replace(q, uncertainty="explore"))["count"] == 0
    b.edit(token, 1, AID, 1, {"excluded": True})
    observe(ready, service, client)
    assert rec.browse(token, "1", q)["count"] == 0


def test_shared_estimate_unknown_stale_override_and_mapping_conflict(ready):
    db, store, auth, token, _ = ready
    Enrichment(store).public(PublicObservation(AID, {"app_type": "game"}, auth.clock()))
    e = Estimate(AID, 55, 80, 3600, 7200, 10000, 5, auth.clock() - 100, auth.clock())
    put_synthetic(store, e)
    rec = Recommendations(store, auth)
    q = Discover(uncertainty="explore", retained=True, completion=130)
    assert rec.browse(token, "1", q)["count"] == 1
    Backlog(store, auth).edit(token, 1, AID, 0, {"normal_minutes": 300})
    assert rec.browse(token, "1", q)["count"] == 0
    with pytest.raises(ValidationError):
        put_synthetic(store, replace(e, game_id=66))
    with db.transaction(write=True) as c:
        c.execute("UPDATE completion_estimates SET retrieved=retrieved-2678400")
    Backlog(store, auth).edit(token, 1, AID, 1, {"normal_minutes": None})
    assert rec.browse(token, "1", q)["count"] == 0


def test_new_routes_session_csrf_scope_duplicates_and_escaping(ready):
    db, store, auth, token, csrf = ready
    app = create_app(Settings(database_path=db.path))
    client = TestClient(
        app, base_url="http://127.0.0.1:8000", headers={"origin": "http://127.0.0.1:8000"}
    )
    for route in ("/backlog", "/devices", "/discover"):
        assert client.get(route, follow_redirects=False).status_code == 303
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    for route in ("/backlog", "/devices", "/discover", "/library/3000000"):
        response = client.get(route + "?profile=1")
        assert response.status_code == 200, response.text
        assert client.get(route + "?profile=1&profile=2").status_code == 400
    assert (
        client.post(
            "/backlog/3000000?profile=1", data={"status": "completed", "revision": "0"}
        ).status_code
        == 403
    )
    response = client.post(
        "/backlog/3000000?profile=1",
        data={
            "csrf": csrf,
            "status": "completed",
            "revision": "0",
            "tags": "<script>inert</script>",
        },
    )
    assert response.status_code == 200
    assert "&lt;script&gt;" in response.text and "<script>inert</script>" not in response.text
    assert (
        client.post(
            "/backlog/3000000?profile=1",
            data={"csrf": csrf, "status": "abandoned", "revision": "0"},
        ).status_code
        == 400
    )
    # Persisted standard identity gains access only to its explicit assignment.
    host = store.host_operator()
    user = host.create_user("bounded-user", role=Role.STANDARD)
    host.assign(user.id, 2)
    auth.recover("bounded-user", PASSWORD)
    other, _ = auth.login("bounded-user", PASSWORD, "other")
    with pytest.raises(AccessDenied):
        Backlog(store, auth).browse(other, "1", Query())
    with pytest.raises(AccessDenied):
        Recommendations(store, auth).browse(other, "1", Discover())
    with pytest.raises(AccessDenied):
        Devices(store, auth).listing(other, "1")


def test_note_revision_stale_form_and_noreferrer_navigation_proof(ready):
    db, store, auth, token, csrf = ready
    client = TestClient(
        create_app(Settings(database_path=db.path)), base_url="http://127.0.0.1:8000"
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    proof = {
        "origin": "null",
        "sec-fetch-site": "same-origin",
        "sec-fetch-mode": "navigate",
        "sec-fetch-dest": "document",
    }
    path = f"/library/{AID}/notes?profile=1"
    for missing in proof:
        headers = {k: v for k, v in proof.items() if k != missing}
        assert (
            client.post(
                path, headers=headers, data={"csrf": csrf, "note": "rejected", "revision": "0"}
            ).status_code
            == 403
        )
    assert (
        client.post(
            path,
            headers={**proof, "origin": "https://evil.invalid"},
            data={"csrf": csrf, "revision": "0"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            path,
            headers={**proof, "sec-fetch-site": "same-site"},
            data={"csrf": csrf, "revision": "0"},
        ).status_code
        == 403
    )
    assert (
        client.post(path, headers=proof, data={"csrf": "wrong", "revision": "0"}).status_code == 403
    )
    assert (
        client.post(
            path,
            headers=proof,
            data={"csrf": csrf, "note": "navigation fallback", "revision": "0"},
            follow_redirects=False,
        ).status_code
        == 303
    )
    assert (
        client.post(
            path, headers=proof, data={"csrf": csrf, "note": "stale", "revision": "0"}
        ).status_code
        == 400
    )
    assert get(ready)["note"] == "navigation fallback"
    assert client.get("/backlog?profile=1").headers["referrer-policy"] == "no-referrer"


def test_personal_truth_preserved_by_partial_import_and_changed_name(ready):
    from steamcompass.imports import parse_import
    from steamcompass.snapshots import Snapshots

    db, store, auth, token, _ = ready
    b = Backlog(store, auth)
    b.edit(
        token,
        1,
        AID,
        0,
        {"status": "completed", "tags": ["local"], "note": "one note", "excluded": True},
    )
    actor = store.trusted_actor(1)
    result = parse_import(
        json.dumps(
            {
                "schema_version": 1,
                "games": [{"appid": AID, "name": "New private display name", "total_minutes": 0}],
            }
        ).encode(),
        "json",
        auth.clock(),
    )
    Snapshots(store).apply(actor, 1, result)
    assert get(ready)["status"] == "completed" and get(ready)["tags"] == ["local"]
    assert get(ready)["note"] == "one note" and get(ready)["excluded"]
    assert get(ready)["revision"] == 1
    # Aggregate integer arithmetic remains exact even when per-row maxima exceed SQLite sum.
    with db.transaction(write=True) as c:
        c.execute("UPDATE library SET total_minutes=? WHERE profile_id=1", (2**63 - 1,))
    with db.transaction() as c:
        assert statistics(c, 1)["known_minutes"] == 12 * (2**63 - 1)


def test_rank_snapshot_survives_cache_replacement(ready, tmp_path, monkeypatch):
    from steamcompass import recommendations
    from steamcompass.community import cache_path
    from steamcompass.proton_cache import build_generation
    from tests.test_phase4_evidence import publish
    from tests.test_proton_normalization import archive, report

    db, store, auth, token, csrf = ready
    devices, did, _, _ = device_setup(ready)
    Enrichment(store).public(PublicObservation(AID, {"app_type": "game"}, auth.clock()))
    publish((db, store, auth, token, csrf, devices, did), ["works"] * 3)
    old = recommendations.community_projection

    def replacing(c, pid, host, now):
        # Attach has selected its completed inode; replacement cannot mix generations.
        path, source = archive(tmp_path, [report()] * 3)
        build_generation(path, cache_path(db.path), source, now=auth.clock())
        return old(c, pid, host, now)

    monkeypatch.setattr(recommendations, "community_projection", replacing)
    service = Recommendations(store, auth)
    assert service.browse(token, "1", Discover(device=did, retained=True))["count"] == 1
    monkeypatch.setattr(recommendations, "community_projection", old)
    assert service.browse(token, "1", Discover(device=did, retained=True))["count"] == 0


def test_populated_v16_upgrade_preserves_events_reads_outbox_credentials(tmp_path):
    db = Database(tmp_path / "populated.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:16], fresh=True)
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
        c.execute("INSERT INTO app_users VALUES(1,'synthetic','admin',1)")
        c.execute("INSERT INTO wishlist(profile_id,appid,changed,note) VALUES(1,220,1,'preserved')")
        c.execute(
            "INSERT INTO price_events VALUES(?,1,220,'target',1,1,'synthetic-observation',"
            "100,'USD','Invented seller','https://retailer.example/game',1,1)",
            ("a" * 32,),
        )
        c.execute("INSERT INTO notification_reads VALUES(?,1,2)", ("a" * 32,))
        c.execute(
            "INSERT INTO delivery_outbox VALUES(?,?,1,1,'pending',0,1,0,NULL,'created',"
            "'synthetic-authority','synthetic-generation')",
            ("b" * 32, "a" * 32),
        )
        c.execute(
            "INSERT INTO provider_credentials VALUES('itad','api-key','synthetic-envelope',"
            "'synthetic-key-id',1,3,1)"
        )
        old = [tuple(r) for r in c.execute("SELECT * FROM delivery_outbox")]
    db.migrate()
    with db.transaction() as c:
        assert [tuple(r) for r in c.execute("SELECT * FROM delivery_outbox")] == old
        assert c.execute("SELECT count(*) FROM notification_details").fetchone()[0] == 1
        assert c.execute("SELECT read_at FROM notification_reads").fetchone()[0] == 2
        assert c.execute("SELECT revision FROM provider_credentials").fetchone()[0] == 3
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    with db.transaction(write=True) as c:
        c.execute("DELETE FROM price_events")
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM notification_reads").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM delivery_outbox").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM notification_events").fetchone()[0] == 0


def test_backlog_edit_keeps_library_browse_and_device_context(ready):
    db, store, auth, token, csrf = ready
    _, did, _, _ = device_setup(ready)
    client = TestClient(
        create_app(Settings(database_path=db.path)),
        base_url="http://127.0.0.1:8000",
        headers={"origin": "http://127.0.0.1:8000"},
    )
    client.cookies.set("sc_session", token)
    client.cookies.set("sc_csrf", csrf)
    path = f"/backlog/{AID}?profile=1&q=Signal&view=table&sort=recent&device={did}"
    result = client.post(path, data={"csrf": csrf, "status": "completed", "revision": "0"})
    assert result.status_code == 200
    assert "q=Signal" in str(result.url) and "view=table" in str(result.url)
    assert f"device={did}" in str(result.url)
    # Invalid browse context fails before the otherwise valid preference mutation.
    assert (
        client.post(
            path.replace("sort=recent", "sort=sql"),
            data={"csrf": csrf, "status": "abandoned", "revision": "1"},
        ).status_code
        == 400
    )
    assert get(ready)["status"] == "completed"
