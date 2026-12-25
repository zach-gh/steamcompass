"""PB-3 offline transfer for an initialized vault and a verified local snapshot.

Keep custody locations, passphrases and original files separate. This tool cannot
verify independent media, encrypted local storage or the absence of snapshots.
Seal a fresh pair after rotation. Keep each pair with its matching application
version. Only the snapshot's active credential key is required for its recovery.
"""

import fcntl
import getpass
import hashlib
import json
import os
import resource
import sys
import tempfile
import warnings
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from steamcompass import credentials, recovery
from steamcompass.auth import Auth
from steamcompass.credentials import ProtectedVault, directory, publish
from steamcompass.database import Database
from steamcompass.filesystem import local_filesystem
from steamcompass.recovery import RecoveryError

# A bounded one-shot AEAD avoids writing unauthenticated plaintext to disk.
LIMIT = 128 * 1024**2
DATA = b"steamcompass-pb3-db-v1"
KEY = b"steamcompass-pb3-key-v1"


def _require(condition):
    if not condition:
        raise RecoveryError()


def _layout(*roots):
    for index, path in enumerate(roots):
        local_filesystem(path)
        with directory(path):
            for prior in roots[:index]:
                _require(not (path.is_relative_to(prior) or prior.is_relative_to(path)))
                _require(not path.samefile(prior))


def _read(path, maximum):
    with recovery.protected_file(path) as fd:
        size = os.fstat(fd).st_size
        _require(size <= maximum)
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(size + 1)
        _require(len(data) == size)
        return data


def _write(path, data):
    with directory(path.parent) as parent:
        publish(parent, path.name, data, initial=True)


def _cipher(password, salt):
    kdf = Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=65536)
    return AESGCM(kdf.derive(password.encode()))


def _encrypt(role, password, plain):
    salt, nonce = os.urandom(16), os.urandom(12)
    header = role + salt + nonce
    return header + _cipher(password, salt).encrypt(nonce, plain, header)


def _decrypt(role, password, packet):
    split = len(role) + 28
    _require(packet.startswith(role) and len(packet) > split + 16)
    header = packet[:split]
    try:
        return _cipher(password, header[-28:-12]).decrypt(header[-12:], packet[split:], header)
    except InvalidTag:
        raise RecoveryError() from None


def _matching_key(database, folder):
    # Never sweep in historical keys or a later key prepared by an interrupted
    # rotation. The installation check in the snapshot selects its exact epoch.
    vault = ProtectedVault(database, Auth(database), folder)
    with directory(folder) as parent, database._connection(readonly=True) as c:
        keys = credentials.keyring(parent)
        current = credentials.active(c, keys)
        for row in c.execute("SELECT * FROM provider_credentials WHERE ciphertext IS NOT NULL"):
            credentials.identity(row["provider"], row["identity"])
            vault.validate_available(c, row["provider"], row["identity"])
        return credentials.encode({current: keys[current]})


def _passwords(passwords):
    first, second = passwords
    _require(first != second)
    for value in passwords:
        _require(20 <= len(value) <= 512 and value.isprintable() and len(value.strip()) >= 20)
    return first, second


def seal(bundle, keys, data_file, key_file, passwords):
    data_password, key_password = _passwords(passwords)
    _layout(bundle.parent, keys, data_file.parent, key_file.parent)
    for target in (data_file, key_file):
        _require(target.name not in ("", "..") and not os.path.lexists(target))
    with recovery.backup_lock(bundle.parent):
        manifest = recovery.verify(bundle)
        _require(manifest["size"] <= LIMIT)
        database = bundle / "database.sqlite3"
        ring = _matching_key(Database(database), keys)
        snapshot = _read(database, LIMIT)
        _require(hashlib.sha256(snapshot).hexdigest() == manifest["sha256"])
        metadata = json.dumps(manifest, sort_keys=True).encode()
        _require(len(metadata) <= 4096)
    body = len(metadata).to_bytes(4, "big") + metadata + snapshot
    encrypted = _encrypt(DATA, data_password, body)
    # Bind this key artifact to one specific encrypted snapshot, including its
    # random salt. Even re-sealing the same bundle gives a distinct pair.
    proof = hashlib.sha256(encrypted).digest()
    sealed_key = _encrypt(KEY, key_password, proof + ring)
    _write(key_file, sealed_key)
    _require(_read(key_file, credentials.MAX_FILE + 128) == sealed_key)
    _write(data_file, encrypted)
    _require(_read(data_file, LIMIT + 4224) == encrypted)


def recover(data_file, key_file, root, passwords):
    data_password, key_password = _passwords(passwords)
    _layout(data_file.parent, key_file.parent, root)
    with directory(root) as parent:
        fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _require(not os.listdir(parent))
        encrypted = _read(data_file, LIMIT + 4224)
        material = _decrypt(KEY, key_password, _read(key_file, credentials.MAX_FILE + 128))
        _require(material[:32] == hashlib.sha256(encrypted).digest())
        body = _decrypt(DATA, data_password, encrypted)
        size = int.from_bytes(body[:4], "big")
        _require(0 < size <= 4096 and 0 < len(body) - 4 - size <= LIMIT)
        with tempfile.TemporaryDirectory(dir=root, prefix=".pending-") as scratch:
            bundle = Path(scratch) / "bundle"
            candidate = Path(scratch) / "candidate"
            keys = candidate / "keys"
            data = candidate / "data"
            rollback = Path(scratch) / "rollback"
            for folder in (bundle, candidate, keys, data, rollback):
                folder.mkdir(mode=0o700)
            _write(bundle / "manifest.json", body[4 : 4 + size])
            _write(bundle / "database.sqlite3", memoryview(body)[4 + size :])
            _write(keys / "keyring.json", material[32:])
            destination = Database(data / "library.sqlite3")
            recovery.restore(destination, bundle, rollback)  # includes full bundle verification
            _require(_matching_key(destination, keys) == material[32:])
            with destination.transaction() as c:
                _require(c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1)
            with directory(candidate) as staged:
                os.fsync(staged)
            _require(os.listdir(parent) == [Path(scratch).name])
            candidate.rename(root / "restored")
            os.fsync(parent)
        os.fsync(parent)


def _prompt(label, confirm):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        value = getpass.getpass(f"{label} passphrase (20+ random characters): ")
        if confirm:
            _require(value == getpass.getpass(f"Confirm {label} passphrase: "))
        return value


def main(args):
    creating = args[:1] == ["seal"]
    if not ((creating and len(args) == 5) or (args[:1] == ["recover"] and len(args) == 4)):
        print(
            "Use absolute paths in separate private directories.\n"
            "seal BUNDLE VAULT_DIR NEW_ENCRYPTED_DB NEW_ENCRYPTED_KEY\n"
            "recover ENCRYPTED_DB ENCRYPTED_KEY EMPTY_PRIVATE_DIR"
        )
        return 2
    try:
        _require(os.geteuid() != 0 and os.isatty(0) and os.isatty(2))
        _require(os.ttyname(0) == os.ttyname(2) and os.tcgetpgrp(0) == os.getpgrp())
        paths = list(map(Path, args[1:]))
        passwords = tuple(_prompt(label, creating) for label in ("Backup", "Credential key"))
        operation = seal if creating else recover
        operation(*paths, passwords)
    except (Exception, KeyboardInterrupt):
        print(
            "Recovery operation stopped. Check the protected inputs, matching passphrases, "
            "permissions and free space. Treat any partial outputs as private and unusable. "
            "Use fresh destinations.",
            file=sys.stderr,
        )
        return 1
    if creating:
        print("Encrypted pair written. Store separately and test retrieval before relying on it.")
    else:
        print("Restored under maintenance hold. Complete offline reconciliation before resuming.")
    return 0


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    raise SystemExit(main(sys.argv[1:]))
