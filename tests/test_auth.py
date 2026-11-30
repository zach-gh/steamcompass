"Synthetic authentication tests use real temporary files and independent connections."

import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest
from argon2 import extract_parameters

from steamcompass.auth import ABSOLUTE, IDLE, PH, Auth, AuthError, PasswordPolicy, digest, password
from steamcompass.database import Database, DatabaseError
from steamcompass.migrations import MIGRATIONS, Migration
from steamcompass.records import Consent
from steamcompass.repository import AccessDenied, Store

SECRET = "synthetic violet compass voyage"  # pragma: allowlist secret - synthetic-only fixture
OTHER = "synthetic silver mountain voyage"


@pytest.fixture
def auth(tmp_path):
    db = Database(tmp_path / "auth.sqlite3")
    db.initialize()
    now = [1000000.0]
    service = Auth(db, lambda: now[0])
    service.now = now
    return service


def ready(auth):
    auth.bootstrap(auth.issue_bootstrap(), "pilot", SECRET, "host")
    return auth.login("pilot", SECRET, "loopback")[0]


def advance(auth, seconds=901):
    auth.now[0] += seconds


def test_bootstrap_digest_reissue_replay_and_restart(auth):
    first = auth.issue_bootstrap()
    second = auth.issue_bootstrap()
    with auth.db.transaction() as c:
        row = c.execute("SELECT * FROM auth_tokens").fetchone()
        assert row["digest"] == digest(second) and first not in tuple(row)
    with pytest.raises(AuthError):
        auth.bootstrap(first, "pilot", SECRET, "host")
    auth.bootstrap(second, "pilot", SECRET, "host")
    for token in (first, second, ""):
        with pytest.raises(AuthError):
            auth.bootstrap(token, "other", OTHER, "host")
    restarted = Auth(Database(auth.db.path), auth.clock)
    assert restarted.initialized()
    with pytest.raises(AuthError):
        restarted.issue_bootstrap()
    with auth.db.transaction() as c:
        assert c.execute("SELECT count(*) FROM app_users").fetchone()[0] == 1


def test_bootstrap_expiry_missing_and_no_default(auth):
    token = auth.issue_bootstrap()
    advance(auth, 900)
    for value in (token, "bad", ""):
        with pytest.raises(AuthError):
            auth.bootstrap(value, "pilot", SECRET, "host")
    assert not auth.initialized()
    with pytest.raises(AuthError):
        auth.login("admin", SECRET, "loopback")


def test_concurrent_bootstrap_only_one_admin(auth):
    token = auth.issue_bootstrap()

    def create(i):
        try:
            Auth(Database(auth.db.path), auth.clock).bootstrap(
                token, f"pilot{i}", SECRET, f"host{i}"
            )
            return True
        except AuthError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(create, range(2))) == 1


@pytest.mark.parametrize(
    "value", ["a" * 14, "x" * 257, "🌕" * 257, "111111111111111", "12345678901234567890"]
)
def test_password_rejection(value):
    with pytest.raises(PasswordPolicy):
        password(value)


def test_password_unicode_whitespace_salts_and_parameters(auth):
    assert password("x" * 15) == "x" * 15
    assert password("🌕" * 256) == "🌕" * 256
    assert password("e\u0301" * 128) == "é" * 128
    assert password("  violet synthetic compass  ") == "  violet synthetic compass  "
    a, b = auth.encode(SECRET), auth.encode(SECRET)
    assert a != b
    assert PH.verify(a, SECRET)
    params = extract_parameters(a)
    assert params.memory_cost >= 19456 and params.time_cost >= 2 and params.parallelism == 1
    assert "argon2id" in a


def test_dummy_unknown_and_generic_service_errors(auth, monkeypatch):
    ready(auth)
    observed = []
    original = auth._verify
    monkeypatch.setattr(
        auth,
        "_verify",
        lambda encoded, value: (observed.append(encoded), original(encoded, value))[1],
    )
    messages = []
    for name in ("pilot", "unknown"):
        with pytest.raises(AuthError) as result:
            auth.login(name, OTHER, "other-source")
        messages.append(str(result.value))
    assert observed[0] != observed[1] and len(observed) == 2
    assert messages[0] == messages[1] and OTHER not in messages[0]


def test_throttle_progression_decay_restart_and_hash_slots(auth):
    for _ in range(5):
        with pytest.raises(AuthError):
            auth.login("unknown", OTHER, "source")
    with auth.db.transaction() as c:
        row = c.execute(
            "SELECT * FROM auth_throttle WHERE bucket='account:' || ?", (digest("unknown"),)
        ).fetchone()
        assert row["failures"] == 5 and row["eligible"] == auth.clock() + 1
    with pytest.raises(AuthError):
        Auth(Database(auth.db.path), auth.clock).login("unknown", OTHER, "source")
    advance(auth, 1)
    with pytest.raises(AuthError):
        auth.login("unknown", OTHER, "source")
    with auth.db.transaction() as c:
        assert (
            c.execute("SELECT max(eligible) FROM auth_throttle").fetchone()[0] == auth.clock() + 2
        )
    advance(auth)
    with auth._hash_slot(), auth._hash_slot():
        with pytest.raises(AuthError):
            Auth(Database(auth.db.path), auth.clock).encode(SECRET)
    with auth.db.transaction() as c:
        assert c.execute("SELECT count(*) FROM hash_slots").fetchone()[0] == 0


def test_session_digest_fixation_idle_absolute_logout(auth):
    token = ready(auth)
    session = auth.resolve(token)
    with auth.db.transaction() as c:
        row = c.execute("SELECT * FROM sessions").fetchone()
        assert token not in tuple(row) and row["digest"] == digest(token)
    replacement, csrf = auth.login("pilot", SECRET, "second", token)
    assert replacement != token
    with pytest.raises(AccessDenied):
        auth.resolve(token)
    auth.check_csrf(csrf, csrf, auth.resolve(replacement))
    with pytest.raises(AccessDenied):
        auth.check_csrf("foreign", "foreign", auth.resolve(replacement))
    advance(auth, IDLE)
    with pytest.raises(AccessDenied):
        auth.resolve(replacement)
    advance(auth)
    token, _ = auth.login("pilot", SECRET, "third")
    for _ in range(6):
        advance(auth, IDLE - 1)
        auth.resolve(token)
    advance(auth, IDLE)
    with pytest.raises(AccessDenied):
        auth.resolve(token)
    assert session.user_id == 1 and ABSOLUTE == 604800
    advance(auth)
    token, _ = auth.login("pilot", SECRET, "fourth")
    auth.logout(token)
    with pytest.raises(AccessDenied):
        Auth(Database(auth.db.path), auth.clock).resolve(token)


def test_recent_password_recovery_and_activation(auth):
    token = ready(auth)
    invitation = auth.invite(token, "crew", "standard")
    with auth.db.transaction() as c:
        assert c.execute("SELECT digest FROM auth_tokens WHERE purpose='activation'").fetchone()[
            0
        ] == digest(invitation)
    auth.activate(invitation, OTHER, "activation")
    with pytest.raises(AuthError):
        auth.activate(invitation, OTHER, "activation2")
    usertoken, _ = auth.login("crew", OTHER, "crew-source")
    advance(auth, 600)
    with pytest.raises(AccessDenied):
        auth.change_password(usertoken, SECRET)
    auth.reauthenticate(usertoken, OTHER, "crew-source")
    auth.change_password(usertoken, SECRET)
    with pytest.raises(AccessDenied):
        auth.resolve(usertoken)
    newtoken, _ = auth.login("crew", SECRET, "new-source")
    auth.recover("crew", OTHER)
    with pytest.raises(AccessDenied):
        auth.resolve(newtoken)
    with pytest.raises(AuthError):
        auth.login("crew", SECRET, "new-source")


def test_activation_expiry_and_admin_transactions(auth):
    token = ready(auth)
    invitation = auth.invite(token, "crew", "admin")
    advance(auth, IDLE)
    with pytest.raises(AuthError):
        auth.activate(invitation, OTHER, "activation")
    advance(auth)
    token, _ = auth.login("pilot", SECRET, "admin-source")
    with pytest.raises(AuthError):
        auth.manage(token, 1, "standard", True)
    with pytest.raises(AuthError):
        auth.manage(token, 1, "admin", False)
    invitation = auth.invite(token, "copilot", "admin")
    auth.activate(invitation, OTHER, "activation")
    second, _ = auth.login("copilot", OTHER, "copilot")

    def demote(pair):
        t, uid = pair
        try:
            Auth(Database(auth.db.path), auth.clock).manage(t, uid, "standard", True)
            return True
        except (AuthError, AccessDenied):
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(demote, [(token, 1), (second, 3)])) == 1
    with auth.db.transaction() as c:
        assert (
            c.execute(
                "SELECT count(*) FROM app_users u JOIN passwords p ON p.user_id=u.id WHERE "
                "role='admin' AND enabled=1"
            ).fetchone()[0]
            == 1
        )


def test_revocation_after_identity_and_assignment_changes(auth):
    token = ready(auth)
    invitation = auth.invite(token, "crew", "standard")
    auth.activate(invitation, OTHER, "activation")
    host = Store(auth.db).host_operator()
    profile = host.create_profile(
        "90000000000000001",
        Consent("local.profile", "granted", "2026-11-30T00:00:00+00:00", "v1", "synthetic-owner"),
    )
    usertoken, _ = auth.login("crew", OTHER, "crew")
    auth.assign(token, 2, profile.id, True)
    with pytest.raises(AccessDenied):
        auth.resolve(usertoken)
    usertoken, _ = auth.login("crew", OTHER, "crew2")
    auth.manage(token, 2, "standard", False)
    host.set_enabled(2, True)
    with pytest.raises(AccessDenied):
        auth.resolve(usertoken)
    with pytest.raises(AccessDenied):
        auth.invite(auth.login("crew", OTHER, "crew3")[0], "forged", "admin")


def test_released_v3_upgrade_preserves_legacy_and_rollback(tmp_path):
    db = Database(tmp_path / "legacy.sqlite3")
    db.path.touch(mode=0o600)
    db._migrate(MIGRATIONS[:3], fresh=True)
    # Independently populate released-v3 schema without current repository validation.
    with db._transaction(write=True) as c:
        c.execute("INSERT INTO app_users(username,role,enabled) VALUES('legacy','admin',1)")
        c.execute("INSERT INTO steam_profiles(steamid) VALUES('90000000000000001')")
        c.execute("INSERT INTO profile_assignments VALUES(1,1)")
        c.execute(
            "INSERT INTO profile_consent "
            "VALUES(1,'local.profile','granted','2026-11-30T00:00:00+00:00','v1','owner-"
            "confirmed')"
        )
        c.execute(
            "INSERT INTO games "
            "VALUES(3000001,'Synthetic',NULL,'local-api','2026-11-30T00:00:00+00:00')"
        )
        c.execute(
            "INSERT INTO "
            "library(profile_id,appid,source,observed_at,snapshot_reference) "
            "VALUES(1,3000001,'manual','2026-11-30T00:00:00+00:00','synthetic')"
        )
        c.execute("INSERT INTO annotations VALUES(1,3000001,'preserve synthetic note')")
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS[:3], Migration(4, (*MIGRATIONS[3].statements, "INVALID SQL"))))
    assert db.status(migrations=MIGRATIONS[:3]).value == "initialized"
    db.migrate()
    auth = Auth(db)
    assert not auth.initialized()
    with auth.db.transaction() as c:
        assert c.execute("SELECT count(*) FROM passwords").fetchone()[0] == 0
        assert c.execute("SELECT note FROM annotations").fetchone()[0] == "preserve synthetic note"
        assert c.execute("SELECT count(*) FROM profile_consent").fetchone()[0] == 1
    with pytest.raises(AuthError):
        auth.login("legacy", SECRET, "host")
    auth.recover("legacy", SECRET)
    assert auth.initialized() and auth.resolve(auth.login("legacy", SECRET, "host")[0]).user_id == 1


def test_csrf_expiry_binding(auth):
    token = auth.csrf()
    auth.check_csrf(token, token, None)
    with pytest.raises(AccessDenied):
        auth.check_csrf(token, secrets.token_urlsafe(32), None)
    advance(auth, 1800)
    with pytest.raises(AccessDenied):
        auth.check_csrf(token, token, None)


def test_rehash_increase_revokes_old_sessions_without_downgrade(auth):
    from argon2 import PasswordHasher

    token = ready(auth)
    weaker = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(SECRET)
    with auth.db.transaction(write=True) as c:
        c.execute("UPDATE passwords SET encoded=? WHERE user_id=1", (weaker,))
    replacement, _ = auth.login("pilot", SECRET, "rehash")
    with pytest.raises(AccessDenied):
        auth.resolve(token)
    with auth.db.transaction() as c:
        upgraded = c.execute("SELECT encoded FROM passwords").fetchone()[0]
        assert upgraded != weaker and not PH.check_needs_rehash(upgraded)
    assert auth.resolve(replacement).user_id == 1
    stronger = PasswordHasher(time_cost=3, memory_cost=19456, parallelism=1).hash(SECRET)
    with auth.db.transaction(write=True) as c:
        c.execute("UPDATE passwords SET encoded=? WHERE user_id=1", (stronger,))
    auth.login("pilot", SECRET, "stronger")
    with auth.db.transaction() as c:
        assert c.execute("SELECT encoded FROM passwords").fetchone()[0] == stronger


def test_oversized_password_never_authenticates_dummy_replacement(auth):
    token = ready(auth)
    auth.change_password(token, "invalid synthetic input")
    with pytest.raises(AuthError):
        auth.login("pilot", "🌕" * 257, "oversized")
    with pytest.raises(AccessDenied):
        auth.check_csrf("é" * 32, "🌕" * 32, None)


def test_session_absolute_deadline_with_frequent_activity(auth):
    token = ready(auth)
    for _ in range(13):
        advance(auth, IDLE / 2)
        auth.resolve(token)
    advance(auth, IDLE / 2)
    with pytest.raises(AccessDenied):
        auth.resolve(token)


def test_redacted_audit_and_no_sensitive_repr_or_logs(auth, caplog):
    token = ready(auth)
    with pytest.raises(AuthError):
        auth.login("pilot", OTHER, "synthetic-source")
    session = auth.resolve(token)
    with auth.db.transaction() as c:
        audit = repr([tuple(r) for r in c.execute("SELECT * FROM security_events")])
    for secret_value in (token, SECRET, OTHER, "pilot", "synthetic-source"):
        assert secret_value not in audit and secret_value not in caplog.text
    assert token not in repr(session) and session.token_digest not in repr(session)


def test_account_disable_concurrent_last_administrator(auth):
    first = ready(auth)
    activation = auth.invite(first, "copilot", "admin")
    auth.activate(activation, OTHER, "activation")
    second, _ = auth.login("copilot", OTHER, "copilot")

    def disable(pair):
        token, uid = pair
        try:
            Auth(Database(auth.db.path), auth.clock).manage(token, uid, "admin", False)
            return True
        except (AuthError, AccessDenied):
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(disable, [(first, 1), (second, 2)])) == 1


def test_password_reset_racing_login_does_not_create_session(auth, monkeypatch):
    ready(auth)
    verify = auth._verify

    def race(encoded, value):
        verified = verify(encoded, value)
        Auth(Database(auth.db.path), auth.clock).recover("pilot", OTHER)
        return verified

    monkeypatch.setattr(auth, "_verify", race)
    with pytest.raises(AuthError):
        auth.login("pilot", SECRET, "race")
