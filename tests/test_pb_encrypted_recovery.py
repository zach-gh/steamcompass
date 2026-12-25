"""PB-3 isolated, invented snapshots and keys. No outbound transport or real vault."""

import hashlib
import json
import os
import stat

import pytest

from steamcompass import credentials, recovery
from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, ProtectedVault
from steamcompass.database import Database
from steamcompass.recovery import RecoveryError, backup, verify
from steamcompass.wishlist import Wishlist
from tests.test_owner_steam import owner as owner
from tests.test_phase5_operations import SECRET
from tests.test_phase5_operations import ready as ready
from tools import pb_recovery as pb

PHRASES = ("invented backup phrase for testing", "invented recovery phrase for testing")


@pytest.fixture
def roots(tmp_path_factory):
    area = tmp_path_factory.mktemp("portable")
    snapshots, data, keys, restore = (area / n for n in ("snapshots", "data", "keys", "restore"))
    for path in (snapshots, data, keys, restore):
        path.mkdir(mode=0o700)
    return snapshots, data / "first.sc", keys / "second.sc", restore


@pytest.fixture
def sealed(owner, roots):
    flow, *_ = owner
    snapshots, data, key, target = roots
    bundle = backup(flow.store.database, snapshots)
    pb.seal(bundle, flow.coordinator.vault.path, data, key, PHRASES)
    return bundle, data, key, target


def test_offline_recovery_from_separate_pair_after_replacement_and_rotation(owner, roots):
    flow, token, csrf, clock = owner
    snapshots, data, key, target = roots
    db = flow.store.database
    vault = flow.coordinator.vault
    vault.replace(token, csrf, "steam", "api-key", "inventedReplacement")
    vault.rotate(token, csrf)
    Wishlist(flow.store, flow.auth).add(
        token, 1, 3100123, {"note": "Verify this private note", "tracking": False}
    )
    bundle = backup(db, snapshots)
    with db.transaction() as c:
        epoch = c.execute("SELECT key_id FROM credential_state").fetchone()[0]
        profiles = list(c.execute("SELECT * FROM steam_profiles ORDER BY id"))
    vault.rotate(token, csrf)  # newer live epoch must never travel with an older snapshot
    pb.seal(bundle, vault.path, data, key, PHRASES)
    for path in (data, key):
        payload = path.read_bytes()
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        for marker in (
            b"SQLite format 3",
            b"steamcompass-private-backup",
            b"Verify this private note",
            b"inventedReplacement",
            epoch.encode(),
            *(s.encode() for s in PHRASES),
        ):
            assert marker not in payload
    db.path.rename(db.path.with_suffix(".offline"))
    snapshots.rename(snapshots.with_suffix(".offline"))
    vault.path.rename(vault.path.with_suffix(".offline"))
    pb.recover(data, key, target, PHRASES)
    root = target / "restored"
    assert list(target.iterdir()) == [root]
    recovered = Database(root / "data/library.sqlite3")
    with recovered.transaction() as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("PRAGMA foreign_key_check").fetchone() is None
        assert list(c.execute("SELECT * FROM steam_profiles ORDER BY id")) == profiles
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1
        assert not c.execute("SELECT 1 FROM profile_consent WHERE status='granted'").fetchone()
        for table in (*recovery.SANITIZED_TABLES, "sync_schedules", "price_schedules"):
            assert not c.execute(f"SELECT 1 FROM {table}").fetchone()
    with credentials.directory(root / "keys") as parent:
        assert list(credentials.keyring(parent)) == [epoch]
    auth = Auth(recovered, clock=clock)
    restored = ProtectedVault(recovered, auth, root / "keys")
    assert restored.dispatch_secret("steam", "api-key", mock=True).value == "inventedReplacement"
    with pytest.raises(CredentialError):
        restored.dispatch_secret("steam", "api-key")
    with recovered.transaction() as c:
        assert c.execute("SELECT 1 FROM wishlist WHERE note='Verify this private note'").fetchone()
    fresh, _ = auth.login("explorer", SECRET, "invented")
    assert fresh != token
    followup = target.parent / "followup"
    followup.mkdir(mode=0o700)
    verify(backup(recovered, followup))
    with pytest.raises(RecoveryError):
        pb.recover(data, key, target, PHRASES)


def test_unavailable_mispaired_and_damaged_artifacts_never_publish(owner, sealed):
    bundle, data, key, target = sealed
    second = data.with_name("another.sc")
    other = key.with_name("another.sc")
    pb.seal(bundle, owner[0].coordinator.vault.path, second, other, PHRASES)
    assert second.read_bytes() != data.read_bytes() and other.read_bytes() != key.read_bytes()
    for left, right, passwords in (
        (data, other, PHRASES),
        (second, key, PHRASES),
        (data, key, (PHRASES[0] + "wrong", PHRASES[1])),
        (data, key, (PHRASES[0], PHRASES[1] + "wrong")),
        (key, data, PHRASES),
        (data, key.with_name("missing"), PHRASES),
    ):
        with pytest.raises((RecoveryError, CredentialError)):
            pb.recover(left, right, target, passwords)
        assert not list(target.iterdir())
    for path in (data, key):
        original = path.read_bytes()
        for content in (original[:-1], original + b"extra", b""):
            path.write_bytes(content)
            with pytest.raises(RecoveryError):
                pb.recover(data, key, target, PHRASES)
            assert not list(target.iterdir())
        path.write_bytes(original)


def test_refuse_missing_and_mismatched_key_material_before_writing(owner, roots):
    flow, *_ = owner
    snapshots, data, key, target = roots
    bundle = backup(flow.store.database, snapshots)
    with pytest.raises(CredentialError):
        pb.seal(bundle, target, data, key, PHRASES)
    with credentials.directory(flow.coordinator.vault.path) as source:
        keys = credentials.keyring(source)
    with credentials.directory(target) as wrong:
        other = {kid: credentials.Fernet.generate_key().decode() for kid in keys}
        credentials.publish(wrong, "keyring.json", credentials.encode(other))
    with pytest.raises(CredentialError):
        pb.seal(bundle, target, data, key, PHRASES)
    assert not data.exists() and not key.exists()


def test_authenticated_pair_still_requires_matching_key_and_valid_bundle(sealed):
    _, data, key, target = sealed
    material = pb._decrypt(pb.KEY, PHRASES[1], key.read_bytes())
    wrong = {
        kid: credentials.Fernet.generate_key().decode() for kid in json.loads(material[32:])["keys"]
    }
    key.write_bytes(pb._encrypt(pb.KEY, PHRASES[1], material[:32] + credentials.encode(wrong)))
    with pytest.raises(CredentialError):
        pb.recover(data, key, target, PHRASES)
    assert not list(target.iterdir())
    body = pb._decrypt(pb.DATA, PHRASES[0], data.read_bytes())
    packet = pb._encrypt(pb.DATA, PHRASES[0], body[:-1])
    data.write_bytes(packet)
    key.write_bytes(
        pb._encrypt(pb.KEY, PHRASES[1], hashlib.sha256(packet).digest() + material[32:])
    )
    with pytest.raises(RecoveryError):
        pb.recover(data, key, target, PHRASES)
    assert not list(target.iterdir())


def test_refuse_collision_alias_overflow_and_weak_or_repeated_phrases(owner, sealed, monkeypatch):
    bundle, data, key, target = sealed
    vault = owner[0].coordinator.vault.path
    original = data.read_bytes(), key.read_bytes()
    for pair in (("too short", PHRASES[1]), PHRASES[:1] * 2):
        with pytest.raises(RecoveryError):
            pb.seal(bundle, vault, data, key, pair)
    with pytest.raises(RecoveryError):
        pb.seal(bundle, vault, data, key, PHRASES)
    with pytest.raises(RecoveryError):
        pb.seal(bundle, vault, data.with_name("a"), data.with_name("b"), PHRASES)
    alias = key.with_name("alias")
    alias.symlink_to(key)
    with pytest.raises(CredentialError):
        pb.recover(data, alias, target, PHRASES)
    alias.unlink()
    os.link(key, alias)
    with pytest.raises(CredentialError):
        pb.recover(data, key, target, PHRASES)
    alias.unlink()
    monkeypatch.setattr(pb, "LIMIT", 1)
    with pytest.raises(RecoveryError):
        pb.recover(data, key, target, PHRASES)
    with pytest.raises(RecoveryError):
        pb.seal(bundle, vault, data.with_name("a"), key.with_name("b"), PHRASES)
    assert (data.read_bytes(), key.read_bytes()) == original
    assert not list(target.iterdir())


def test_interrupted_restore_never_publishes_and_can_retry(sealed, monkeypatch):
    _, data, key, target = sealed

    def interrupt(*args):
        raise KeyboardInterrupt()

    with monkeypatch.context() as patch:
        patch.setattr(recovery, "restore", interrupt)
        with pytest.raises(KeyboardInterrupt):
            pb.recover(data, key, target, PHRASES)
    assert not list(target.iterdir())
    pb.recover(data, key, target, PHRASES)
    assert (target / "restored/data/library.sqlite3").is_file()


def test_terminal_only_errors_never_echo_inputs(monkeypatch, capsys):
    args = ["seal", *["/invented-private-location"] * 4]
    monkeypatch.setattr(os, "isatty", lambda _: False)
    assert pb.main(args) == 1
    monkeypatch.setattr(os, "isatty", lambda _: True)
    monkeypatch.setattr(os, "ttyname", lambda _: "fixture")
    monkeypatch.setattr(os, "tcgetpgrp", lambda _: os.getpgrp())
    inputs = iter(PHRASES)
    monkeypatch.setattr(pb.getpass, "getpass", lambda _: next(inputs))
    assert pb.main(args) == 1
    assert pb.main([*args, PHRASES[0]]) == 2
    result = capsys.readouterr()
    assert all(value not in result.out + result.err for value in [*PHRASES, args[1]])


def test_terminal_pair_seal_and_recover(owner, roots, monkeypatch, capsys):
    flow, *_ = owner
    snapshots, data, key, target = roots
    bundle = backup(flow.store.database, snapshots)
    monkeypatch.setattr(os, "isatty", lambda _: True)
    monkeypatch.setattr(os, "ttyname", lambda _: "fixture")
    monkeypatch.setattr(os, "tcgetpgrp", lambda _: os.getpgrp())
    inputs = iter([PHRASES[0], PHRASES[0], PHRASES[1], PHRASES[1], *PHRASES])
    monkeypatch.setattr(pb.getpass, "getpass", lambda _: next(inputs))
    assert (
        pb.main(["seal", str(bundle), str(flow.coordinator.vault.path), str(data), str(key)]) == 0
    )
    assert pb.main(["recover", str(data), str(key), str(target)]) == 0
    result = capsys.readouterr()
    assert "maintenance hold" in result.out
    assert not result.err
    assert all(value not in result.out for value in [*PHRASES, str(target.parent)])


def test_partial_write_leaves_only_unusable_sealed_key(owner, roots, monkeypatch):
    flow, *_ = owner
    snapshots, data, key, target = roots
    bundle = backup(flow.store.database, snapshots)
    original = pb._write

    def interrupted(path, contents):
        if path == data:
            raise OSError("storage full")
        original(path, contents)

    with monkeypatch.context() as patch:
        patch.setattr(pb, "_write", interrupted)
        with pytest.raises(OSError):
            pb.seal(bundle, flow.coordinator.vault.path, data, key, PHRASES)
    assert key.read_bytes().startswith(pb.KEY) and not data.exists()
    with pytest.raises(CredentialError):
        pb.recover(data, key, target, PHRASES)
    assert not list(target.iterdir())
    verify(bundle)
