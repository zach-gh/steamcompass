"""SEC-05 synthetic key permissions, authenticated envelopes, rotation and failure recovery."""

import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.fernet import Fernet

from steamcompass.auth import Auth, ReauthenticationRequired
from steamcompass.credentials import CredentialError, Vault, decrypt, directory, keyring
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.repository import AccessDenied

PASSWORD = (
    "synthetic vault compass voyage"  # pragma: allowlist secret — invented authentication fixture
)
MARKER = "synthetic-invented-vault-fixture"


@pytest.fixture
def ready(tmp_path):
    db = Database(tmp_path / "vault.sqlite3")
    seed(db, PASSWORD)
    auth = Auth(db)
    token, csrf = auth.login("explorer", PASSWORD, "synthetic")
    folder = tmp_path / "keys"
    folder.mkdir(mode=0o700)
    vault = Vault(db, auth, folder)
    vault.initialize(token, csrf)
    return db, auth, token, csrf, folder, vault


def test_random_key_permissions_and_no_plaintext(ready, tmp_path):
    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)
    assert (folder / "keyring.json").stat().st_mode & 0o777 == 0o600
    assert folder.stat().st_mode & 0o777 == 0o700
    assert MARKER.encode() not in db.path.read_bytes()
    secret = vault.dispatch_secret("itad", "api-key", mock=True)
    assert secret.value == MARKER
    assert MARKER not in repr(secret) and MARKER not in str(secret)
    status = str(vault.status(token))
    assert MARKER not in status and "ciphertext" not in status
    with pytest.raises(CredentialError, match="live dispatch disabled"):
        vault.dispatch_secret("itad", "api-key")
    # Two installations have independently generated material.
    original = json.loads((folder / "keyring.json").read_bytes())["keys"]
    assert len(set(original.values())) == 1
    assert next(iter(original.values())) != Fernet.generate_key().decode()


@pytest.mark.parametrize("mode", [0o644, 0o660, 0o400])
def test_unsafe_key_permissions(ready, mode):
    db, auth, token, csrf, folder, vault = ready
    (folder / "keyring.json").chmod(mode)
    with pytest.raises(CredentialError):
        vault.replace(token, csrf, "itad", "api-key", MARKER)


def test_unsafe_parent_symlinks_and_nonregular(ready, tmp_path):
    db, auth, token, csrf, folder, vault = ready
    folder.chmod(0o755)
    with pytest.raises(CredentialError):
        vault.replace(token, csrf, "itad", "api-key", MARKER)
    folder.chmod(0o700)
    link = tmp_path / "linked"
    link.symlink_to(folder)
    with pytest.raises(CredentialError):
        Vault(db, auth, link).dispatch_secret("itad", "api-key", mock=True)
    key = folder / "keyring.json"
    key.unlink()
    os.mkfifo(key, 0o600)
    with pytest.raises(CredentialError):
        vault.replace(token, csrf, "itad", "api-key", MARKER)
    key.unlink()
    key.symlink_to(db.path)
    with pytest.raises(CredentialError):
        vault.replace(token, csrf, "itad", "api-key", MARKER)


@pytest.mark.parametrize(
    "failure", ["lost", "wrong", "corrupt", "ciphertext", "provider", "version"]
)
def test_wrong_lost_corrupt_and_substituted(ready, failure):
    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)
    file = folder / "keyring.json"
    if failure == "lost":
        file.unlink()
    elif failure == "wrong":
        data = json.loads(file.read_bytes())
        data["keys"] = {k: Fernet.generate_key().decode() for k in data["keys"]}
        file.write_text(json.dumps(data))
    elif failure == "corrupt":
        file.write_text("{bad json")
    else:
        with db.transaction(write=True) as c:
            if failure == "provider":
                c.execute("UPDATE provider_credentials SET provider='steam'")
            elif failure == "ciphertext":
                c.execute("UPDATE provider_credentials SET ciphertext='synthetic-malformed'")
            else:
                # Direct decrypt rejects future versions independently of SQLite CHECK.
                row = dict(c.execute("SELECT * FROM provider_credentials").fetchone())
                row["version"] = 2
                with directory(folder) as parent, pytest.raises(CredentialError):
                    decrypt(row, keyring(parent))
                return
    before_db = db.path.read_bytes()
    before_keyring = file.read_bytes() if file.exists() else None
    with pytest.raises(CredentialError, match="Protected credentials"):
        vault.dispatch_secret("steam" if failure == "provider" else "itad", "api-key", mock=True)
    if failure == "lost":
        with pytest.raises(CredentialError, match="Protected credentials"):
            vault.initialize(token, csrf)
    assert db.path.read_bytes() == before_db
    assert (file.read_bytes() if file.exists() else None) == before_keyring
    # Local application and status remain usable, with no silent replacement.
    assert auth.resolve(token).role == "admin"
    assert len(vault.status(token)) == 4


def test_file_source_precedence_and_no_database_copy(ready):
    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)
    source = folder / "itad.secret"
    source.write_text("synthetic-file-source-only\n")
    source.chmod(0o600)
    supplied = Vault(db, auth, folder, {("itad", "api-key"): source})
    assert (
        supplied.dispatch_secret("itad", "api-key", mock=True).value == "synthetic-file-source-only"
    )
    assert b"synthetic-file-source-only" not in db.path.read_bytes()
    assert supplied.status(token)[2]["source"] == "protected-file"
    source.chmod(0o644)
    with pytest.raises(CredentialError):
        supplied.dispatch_secret("itad", "api-key", mock=True)  # unsafe file never falls back


def test_rotate_all_retains_keys_and_revisions(ready):
    db, auth, token, csrf, folder, vault = ready
    for provider, slot in [("itad", "api-key"), ("steam", "api-key"), ("ntfy", "bearer")]:
        vault.replace(token, csrf, provider, slot, MARKER)
    with db.transaction() as c:
        old = c.execute("SELECT key_id,revision FROM credential_state").fetchone()
    vault.rotate(token, csrf)
    with db.transaction() as c:
        new = c.execute("SELECT key_id,revision FROM credential_state").fetchone()
        assert new[0] != old[0] and new[1] > old[1]
        assert all(r[0] == new[0] for r in c.execute("SELECT key_id FROM provider_credentials"))
    with directory(folder) as parent:
        keys = keyring(parent)
        assert old[0] in keys and new[0] in keys
    for provider, slot in [("itad", "api-key"), ("steam", "api-key"), ("ntfy", "bearer")]:
        assert vault.dispatch_secret(provider, slot, mock=True).value == MARKER
    vault.revoke(token, csrf, "itad", "api-key")
    with pytest.raises(CredentialError):
        vault.dispatch_secret("itad", "api-key", mock=True)


def test_prepared_rotation_interruption_recovery(ready, monkeypatch):
    import steamcompass.credentials as credentials

    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)
    original = credentials.publish

    def crash(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("synthetic crash after durable keyring")

    monkeypatch.setattr(credentials, "publish", crash)
    with pytest.raises(RuntimeError):
        vault.rotate(token, csrf)
    restarted = Vault(db, auth, folder)
    assert restarted.dispatch_secret("itad", "api-key", mock=True).value == MARKER
    monkeypatch.setattr(credentials, "publish", original)
    restarted.rotate(token, csrf)
    assert restarted.dispatch_secret("itad", "api-key", mock=True).value == MARKER


@pytest.mark.parametrize("failure", ["fsync", "replace", "write"])
def test_rotation_disk_failure_preserves_only_usable_key(ready, monkeypatch, failure):
    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)
    original = (folder / "keyring.json").read_bytes()

    def full(*args, **kwargs):
        raise OSError(28, "synthetic disk full")

    with monkeypatch.context() as patch:
        patch.setattr(
            os, {"fsync": "fsync", "replace": "replace", "write": "fdopen"}[failure], full
        )
        with pytest.raises(CredentialError):
            vault.rotate(token, csrf)
    assert (folder / "keyring.json").read_bytes() == original
    assert vault.dispatch_secret("itad", "api-key", mock=True).value == MARKER
    assert not list(folder.glob(".pending-*"))


def test_authority_recent_csrf_and_synthetic_only(ready):
    db, auth, token, csrf, folder, vault = ready
    with pytest.raises(AccessDenied):
        vault.replace(token, "synthetic-invalid-csrf", "itad", "api-key", MARKER)
    with pytest.raises(CredentialError, match="synthetic input required"):
        vault.replace(token, csrf, "itad", "api-key", "not-a-synthetic-credential")
    with db.transaction(write=True) as c:
        c.execute("UPDATE sessions SET reauthenticated=0")
    with pytest.raises(ReauthenticationRequired):
        vault.rotate(token, csrf)
    with db.transaction(write=True) as c:
        c.execute("UPDATE app_users SET role='standard' WHERE id=1")
    with pytest.raises(AccessDenied):
        vault.status(token)


def test_concurrent_rotation_replacement_is_serialized_or_busy(ready):
    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)

    def change(i):
        try:
            if i % 2:
                vault.rotate(token, csrf)
            else:
                vault.replace(token, csrf, "itad", "api-key", MARKER)
            return "ok"
        except CredentialError as exc:
            assert exc.classification == "busy or unavailable"
            return "busy"

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert "ok" in list(pool.map(change, range(12)))
    assert vault.dispatch_secret("itad", "api-key", mock=True).value == MARKER


def test_wrong_key_without_any_credentials_still_fails_closed(ready):
    db, auth, token, csrf, folder, vault = ready
    file = folder / "keyring.json"
    data = json.loads(file.read_bytes())
    data["keys"] = {k: Fernet.generate_key().decode() for k in data["keys"]}
    file.write_text(json.dumps(data))
    with pytest.raises(CredentialError):
        vault.replace(token, csrf, "itad", "api-key", MARKER)
    with pytest.raises(CredentialError):
        vault.initialize(token, csrf)


def test_explicit_lost_key_reentry(ready):
    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)
    with pytest.raises(CredentialError, match="usable key"):
        vault.discard_lost(token, csrf, "discard-unrecoverable-synthetic-credentials")
    (folder / "keyring.json").unlink()
    vault.discard_lost(token, csrf, "discard-unrecoverable-synthetic-credentials")
    assert not (folder / "keyring.json").exists()
    with db.transaction() as c:
        assert c.execute("SELECT ciphertext FROM provider_credentials").fetchone()[0] is None
    vault.initialize(token, csrf)
    vault.replace(token, csrf, "itad", "api-key", "synthetic-reentered-value")
    assert vault.dispatch_secret("itad", "api-key", mock=True).value == "synthetic-reentered-value"


def test_atomic_explicit_file_replacement_and_stamp_invalidation(ready):
    db, auth, token, csrf, folder, vault = ready
    source = folder / "itad.secret"
    source.write_text("synthetic-original-file-value\n")
    source.chmod(0o600)
    supplied = Vault(db, auth, folder, {("itad", "api-key"): source})
    with db.transaction() as c:
        before = supplied.stamp(c, "itad", "api-key")
    supplied.replace_file(token, csrf, "itad", "api-key", "synthetic-replaced-file-value")
    with db.transaction() as c:
        assert supplied.stamp(c, "itad", "api-key") != before
        assert c.execute("SELECT count(*) FROM provider_credentials").fetchone()[0] == 0
    assert (
        supplied.dispatch_secret("itad", "api-key", mock=True).value
        == "synthetic-replaced-file-value"
    )
    assert b"synthetic-replaced-file-value" not in db.path.read_bytes()
    assert source.stat().st_mode & 0o777 == 0o600
    with pytest.raises(CredentialError):
        Vault(db, auth, folder, {("itad", "api-key"): folder / "keyring.json"})
    with pytest.raises(CredentialError):
        Vault(db, auth, folder, {("itad", "api-key"): db.path})


def test_file_dispatch_needs_no_write_to_source_directory(ready, monkeypatch):
    db, auth, token, csrf, folder, vault = ready
    source = folder / "itad.secret"
    source.write_text("synthetic-readonly-source-value")
    source.chmod(0o600)
    supplied = Vault(db, auth, folder, {("itad", "api-key"): source})
    with db.transaction() as c:
        stamp = supplied.stamp(c, "itad", "api-key")
    original = os.open

    def readonly(path, flags, *args, **kwargs):
        if flags & (os.O_CREAT | os.O_WRONLY | os.O_RDWR):
            raise PermissionError("synthetic readonly source directory")
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", readonly)
    assert (
        supplied.dispatch_secret("itad", "api-key", mock=True, expected_stamp=stamp).value
        == "synthetic-readonly-source-value"
    )


def test_process_exit_after_durable_rotation_generation_preserves_old_database_key(ready):
    import subprocess
    import sys

    db, auth, token, csrf, folder, vault = ready
    vault.replace(token, csrf, "itad", "api-key", MARKER)
    script = folder / "synthetic-interrupt.py"
    script.write_text("""import json, os, sys
from pathlib import Path
from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.credentials import Vault
import steamcompass.credentials as module
config = json.load(sys.stdin)
db = Database(Path(config["database"]))
vault = Vault(db, Auth(db), Path(config["directory"]))
original = module.publish
def interrupted(*args, **kwargs):
    original(*args, **kwargs)
    os._exit(73)
module.publish = interrupted
vault.rotate(config["token"], config["csrf"])
""")
    script.chmod(0o600)
    result = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(
            dict(database=str(db.path), directory=str(folder), token=token, csrf=csrf)
        ),
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 73 and not result.stdout and not result.stderr
    assert Vault(db, auth, folder).dispatch_secret("itad", "api-key", mock=True).value == MARKER
    vault.rotate(token, csrf)
    assert vault.dispatch_secret("itad", "api-key", mock=True).value == MARKER
