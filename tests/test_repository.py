import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.records import Game, LibraryObservation, ValidationError, steamid
from steamcompass.repository import AccessDenied, Actor, Store
from tests.synthetic import OBSERVED, consent, games, library, provision


@pytest.fixture
def setup(tmp_path):
    database = Database(tmp_path / "synthetic.sqlite3")
    database.initialize()
    return (database, *provision(database))


def test_user_profile_shared_metadata_and_assignments(setup):
    database, store, host, users, profiles, actors = setup
    admin, first, second = [store.personal(actor) for actor in actors]
    assert host.user(users[1].id) == users[1]
    assert first.profile(profiles[0].id) == profiles[0]
    assert second.profile(profiles[1].id) == profiles[1]
    assert admin.profile(profiles[1].id) == profiles[1]
    # Many-to-many membership, no implicit access to the other's dedicated profile.
    for repository in (first, second):
        assert repository.profile(profiles[2].id) == profiles[2]
    with pytest.raises(AccessDenied):
        first.profile(profiles[1].id)
    host.assign(users[1].id, profiles[0].id)  # repeat assignment is harmless
    host.put_games(games(2))
    host.put_games(games(2))
    assert host.game(1).name == "Synthetic game 1"
    assert host.game(999) is None
    assert set(host.game(1).__dataclass_fields__) == {
        "appid",
        "name",
        "icon_reference",
        "source",
        "observed_at",
    }
    with database.transaction() as connection:
        assert connection.execute("SELECT count(*) FROM games").fetchone()[0] == 2
    with pytest.raises(DatabaseError):
        host.create_user(users[1].username.upper())
    with pytest.raises(DatabaseError):
        host.create_profile(profiles[0].steamid, consent())
    with pytest.raises(ValidationError):
        host.create_user("invalid", "admin")  # only typed roles in trusted provisioning
    with pytest.raises(ValidationError):
        host.create_profile("99999", consent("revoked"))


def test_idempotence_unknown_zero_and_preserved_notes(setup):
    database, store, host, users, profiles, actors = setup
    first, second = [store.personal(actor) for actor in actors[1:]]
    p1, p2 = [p.id for p in profiles[:2]]
    host.put_games(games(2))
    first.put_library(p1, library(2, 1))
    second.put_library(p2, library(2, 2))
    hostile = "synthetic note'); DROP TABLE library; --"
    first.annotate(p1, 1, hostile)
    first.put_library(p1, library(2, 1))
    assert first.count(p1) == second.count(p2) == 2
    one, two = first.library(p1)
    assert one.observation.recent_minutes is None
    assert two.observation.recent_minutes == 0
    assert one.observation.total_minutes == 1
    assert second.library(p2)[0].observation.total_minutes == 2
    assert one.note == hostile
    assert second.library(p2)[0].note is None
    first.put_library(
        p1,
        [
            LibraryObservation(
                1, "synthetic", "2026-01-02T00:00:00+00:00", "second", total_minutes=0
            )
        ],
    )
    entry = first.library(p1)[0]
    assert entry.observation.total_minutes == 0
    assert entry.observation.linux_minutes == 1  # missing update does not erase prior evidence
    assert entry.note == hostile
    host.put_games([Game(1, "synthetic", OBSERVED)])
    assert host.game(1).name == "Synthetic game 1"


@pytest.mark.parametrize(
    "operation", ["profile", "count", "library", "put", "annotate", "consent", "prerequisites"]
)
def test_direct_profile_substitution_denied(setup, operation):
    _, store, host, users, profiles, actors = setup
    first = store.personal(actors[1])
    foreign = profiles[1].id

    def apply(profile):
        return {
            "profile": lambda: first.profile(profile),
            "count": lambda: first.count(profile),
            "library": lambda: first.library(profile),
            "put": lambda: first.put_library(profile, []),
            "annotate": lambda: first.annotate(profile, 1, "synthetic"),
            "consent": lambda: first.consent(profile, "steam.library"),
            "prerequisites": lambda: first.sync_prerequisites(profile, "steam.library"),
        }[operation]()

    for profile in (foreign, 99999):
        with pytest.raises(AccessDenied):
            apply(profile)


def test_disabled_unknown_forged_actor_and_revoked_access(setup):
    _, store, host, users, profiles, actors = setup
    p1 = profiles[0].id
    with pytest.raises(AccessDenied):
        store.trusted_actor(9999)
    with pytest.raises(AccessDenied):
        store.personal(Actor(users[1].id, object())).count(p1)
    with pytest.raises(AccessDenied):
        store.personal(None).count(p1)
    foreign_store = Store(store.database)
    with pytest.raises(AccessDenied):
        foreign_store.personal(actors[1]).count(p1)
    first = store.personal(actors[1])
    host.set_enabled(users[1].id, False)
    with pytest.raises(AccessDenied):
        first.count(p1)
    with pytest.raises(AccessDenied):
        store.trusted_actor(users[1].id)
    host.set_enabled(users[1].id, True)
    host.revoke_assignment(users[1].id, p1)
    for action in (lambda: first.count(p1), lambda: first.put_library(p1, [])):
        with pytest.raises(AccessDenied):
            action()
    host.set_enabled(users[0].id, False)
    with pytest.raises(AccessDenied):
        store.personal(actors[0]).count(p1)


def test_consent_and_credentials_fail_closed(setup):
    database, store, host, _, profiles, actors = setup
    repo = store.personal(actors[1])
    profile = profiles[0].id

    class FakeCredentials:
        def available(self, profile_id, scope):
            return profile_id == profile and scope == "steam.library"

    fake = FakeCredentials()
    assert repo.consent(profile, "steam.library") == consent()
    assert not repo.sync_prerequisites(profile, "steam.library")
    assert not repo.sync_prerequisites(profile, "steam.library", configured=True)
    assert not repo.sync_prerequisites(profile, "steam.library", credentials=fake)
    assert repo.sync_prerequisites(profile, "steam.library", configured=True, credentials=fake)
    assert not repo.sync_prerequisites(profile, "other.scope", configured=True, credentials=fake)
    host.set_consent(profile, consent("revoked"))
    assert not repo.sync_prerequisites(profile, "steam.library", configured=True, credentials=fake)
    with database.transaction(write=True) as connection:
        connection.execute("DELETE FROM profile_consent WHERE profile_id=?", (profile,))
    assert not repo.sync_prerequisites(profile, "steam.library", configured=True, credentials=fake)
    host.set_consent(profile, consent())
    with database.transaction(write=True) as connection:
        connection.execute(
            "UPDATE profile_consent SET changed_at='invalid' WHERE profile_id=?", (profile,)
        )
    with pytest.raises(ValidationError):
        repo.sync_prerequisites(profile, "steam.library", configured=True, credentials=fake)


def test_bulk_atomic_failure_and_sql_constraints(setup):
    database, store, host, _, profiles, actors = setup
    repo = store.personal(actors[1])
    profile = profiles[0].id
    host.put_games(games(1))
    with pytest.raises(DatabaseError) as error:
        repo.put_library(profile, library(2))  # second AppID has no shared record
    assert error.value.state == DatabaseState.CONSTRAINT
    assert repo.count(profile) == 0
    with pytest.raises(DatabaseError):
        host.assign(99999, profile)
    with pytest.raises(DatabaseError):
        repo.annotate(profile, 1, "no ownership")
    with database.transaction() as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(RuntimeError):

        def failed_batch():
            yield Game(2, "synthetic", OBSERVED)
            raise RuntimeError("synthetic failure")

        host.put_games(failed_batch())
    assert host.game(2) is None


@pytest.mark.parametrize("value", [True, False, 0, -1, 2**32, 1.0, "1", None])
def test_bad_appids(value):
    with pytest.raises(ValidationError):
        Game(value, "synthetic", OBSERVED)


@pytest.mark.parametrize(
    "value", [True, 1, "0", "01", "-1", "1.0", " 1", "١", "18446744073709551616", ""]
)
def test_bad_steamids(value):
    with pytest.raises(ValidationError):
        steamid(value)


def test_identity_boundaries_and_numeric_fields():
    assert steamid("18446744073709551615") == "18446744073709551615"
    assert Game(2**32 - 1, "synthetic", OBSERVED).appid == 2**32 - 1
    initial = LibraryObservation(1, "synthetic", OBSERVED, "synthetic")
    for field in (
        "total_minutes",
        "recent_minutes",
        "windows_minutes",
        "linux_minutes",
        "macos_minutes",
        "deck_minutes",
        "disconnected_minutes",
        "last_played_raw",
    ):
        for value in (-1, True, 0.5, "1", 2**63):
            with pytest.raises(ValidationError):
                replace(initial, **{field: value})
        assert getattr(replace(initial, **{field: 0}), field) == 0
    with pytest.raises(ValidationError):
        Game(1, "synthetic", "2026-01-01")
    with pytest.raises(ValidationError):
        consent(status="unknown")


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO games VALUES (0,NULL,NULL,'synthetic','time')",
        "INSERT INTO games VALUES (4294967296,NULL,NULL,'synthetic','time')",
        "INSERT INTO steam_profiles(steamid) VALUES ('01')",
        "INSERT INTO steam_profiles(steamid) VALUES ('18446744073709551616')",
        "INSERT INTO app_users VALUES (99,'synthetic','root',1)",
    ],
)
def test_direct_sql_integrity_guards(setup, sql):
    database = setup[0]
    with pytest.raises(DatabaseError), database.transaction(write=True) as connection:
        connection.execute(sql)


def test_write_revocation_order_is_serialized(setup):
    database, store, host, users, profiles, actors = setup
    profile = profiles[0].id
    host.put_games(games(2))
    repo = store.personal(actors[1])
    entered = threading.Event()
    release = threading.Event()
    revoking = threading.Event()

    def observations():
        entered.set()  # write lock and authorization already held
        assert release.wait(5)
        yield next(library(1))

    def revoke():
        revoking.set()
        host.revoke_assignment(users[1].id, profile)

    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(repo.put_library, profile, observations())
        assert entered.wait(5)
        revoker = pool.submit(revoke)
        assert revoking.wait(5)
        release.set()
        writer.result(timeout=5)
        revoker.result(timeout=5)
    with pytest.raises(AccessDenied):
        repo.put_library(profile, library(2))
    assert store.personal(actors[0]).count(profile) == 1
    assert database.status() == DatabaseState.INITIALIZED


@pytest.mark.parametrize("size", [5, 5000, 10000])
def test_deterministic_large_library(setup, size):
    database, store, host, _, profiles, actors = setup
    host.put_games(games(size))
    first, second = [store.personal(actor) for actor in actors[1:]]
    p1, p2 = [p.id for p in profiles[:2]]
    first.put_library(p1, library(size, 1))
    second.put_library(p2, library(size, 2))
    first.annotate(p1, 1, "synthetic local annotation")
    host.put_games(games(size))
    first.put_library(p1, library(size, 1))
    second.put_library(p2, library(size, 2))
    assert first.count(p1) == second.count(p2) == size
    assert first.library(p1)[0].note == "synthetic local annotation"
    assert second.library(p2)[0].note is None
    seen = []
    while True:
        entries = first.library(p1, after_appid=seen[-1] if seen else 0, limit=100)
        if not entries:
            break
        seen.extend(entry.observation.appid for entry in entries)
    assert seen == list(range(1, size + 1))
    assert first.library(p1)[0].observation.linux_minutes == 1
    assert second.library(p2)[0].observation.linux_minutes == 2
    assert list(games(5)) == list(games(5))
    assert list(library(5, 2)) == list(library(5, 2))
    with database.transaction() as connection:
        assert connection.execute("SELECT count(*) FROM games").fetchone()[0] == size
        assert connection.execute("SELECT count(*) FROM library").fetchone()[0] == size * 2
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        plan = connection.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM library WHERE profile_id=? AND appid>? "
            "ORDER BY appid LIMIT 50",
            (p1, size // 2),
        ).fetchall()
        assert any("INDEX" in row[3] and "profile_id=?" in row[3] for row in plan)
    with pytest.raises(ValidationError):
        first.library(p1, limit=101)


def test_role_is_reloaded_and_ids_not_reused(setup):
    database, store, host, users, profiles, actors = setup
    first = store.personal(actors[1])
    foreign = profiles[1].id
    with pytest.raises(AccessDenied):
        first.count(foreign)
    with database.transaction(write=True) as connection:
        connection.execute("UPDATE app_users SET role='admin' WHERE id=?", (users[1].id,))
    assert first.count(foreign) == 0
    with database.transaction(write=True) as connection:
        connection.execute("UPDATE app_users SET role='standard' WHERE id=?", (users[1].id,))
    with pytest.raises(AccessDenied):
        first.count(foreign)
    last = host.create_user("temporary-synthetic")
    stale = store.trusted_actor(last.id)
    with database.transaction(write=True) as connection:
        connection.execute("DELETE FROM app_users WHERE id=?", (last.id,))
    replacement = host.create_user("replacement-synthetic")
    assert replacement.id > last.id
    with pytest.raises(AccessDenied):
        store.personal(stale).count(profiles[0].id)


def test_private_sql_numeric_constraints(setup):
    database, store, host, _, profiles, actors = setup
    host.put_games(games(1))
    store.personal(actors[1]).put_library(profiles[0].id, library(1))
    for value in (-1, 1.5, "not-a-number"):
        with pytest.raises(DatabaseError), database.transaction(write=True) as connection:
            connection.execute("UPDATE library SET total_minutes=?", (value,))
    with pytest.raises(DatabaseError), database.transaction(write=True) as connection:
        connection.execute("INSERT INTO library SELECT * FROM library")
