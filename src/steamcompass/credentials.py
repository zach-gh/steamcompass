"""SEC-05 protected storage; default development vault remains synthetic-only.

Keyring is published durably BEFORE SQLite switches its active key. Old keys are
retained, so either database transaction outcome remains decryptable after interruption.
All vault access takes one OS lock then a database transaction in that fixed order.
"""

import fcntl
import json
import os
import re
import sqlite3
import stat
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken

from steamcompass.auth import Auth
from steamcompass.database import Database

PROVIDERS = {
    "steam": ("api-key", "share-token"),
    "itad": ("api-key",),
    "ntfy": ("bearer",),
    "igdb": ("client-id", "client-secret"),
}
MAX_FILE = 16384


class CredentialError(Exception):
    def __init__(self, classification: str = "unavailable") -> None:
        # Call sites supply fixed labels only; never wrap provider/OS/crypto exceptions.
        self.classification = classification
        super().__init__("Protected credentials " + classification)


@dataclass(frozen=True)
class Secret:
    value: str = field(repr=False)

    def __str__(self) -> str:
        return "<protected credential>"


def identity(provider: str, slot: str) -> None:
    if provider not in PROVIDERS or slot not in PROVIDERS[provider]:
        raise CredentialError("unsupported identity")


def synthetic(value: str) -> None:
    # No flag or environment switch enables actual input. Qualification needs separate work.
    if (
        not isinstance(value, str)
        or not value.startswith("synthetic-")
        or not 12 <= len(value) <= 2048
        or not value.isascii()
        or any(ord(c) < 33 or ord(c) > 126 for c in value)
    ):
        raise CredentialError("synthetic input required")


@contextmanager
def directory(path: Path) -> Iterator[int]:
    """Walk using pinned directory FDs; reject symlink components and writable ancestors.

    Root-owned sticky temporary ancestors are allowed only above the protected owner
    directory. Host/root and current service UID are trusted; same-UID attackers are
    outside this host trust model. No path resolution followed by insecure reopen.
    """
    fd = -1
    try:
        if not path.is_absolute() or ".." in path.parts or path == Path("/"):
            raise CredentialError("unsafe path")
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            st = os.fstat(fd)
            if (
                st.st_uid not in (0, os.geteuid())
                or st.st_mode & 0o022
                and not (st.st_uid == 0 and st.st_mode & stat.S_ISVTX)
            ):
                raise CredentialError("unsafe permissions")
        st = os.fstat(fd)
        if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o700:
            raise CredentialError("unsafe permissions")
        yield fd
    except OSError:
        raise CredentialError("file unavailable") from None
    finally:
        if fd >= 0:
            os.close(fd)


def regular(fd: int) -> None:
    st = os.fstat(fd)
    if (
        not stat.S_ISREG(st.st_mode)
        or st.st_uid != os.geteuid()
        or stat.S_IMODE(st.st_mode) != 0o600
        or st.st_nlink != 1
    ):
        raise CredentialError("unsafe permissions")


def read_file(parent: int, name: str) -> bytes:
    fd = -1
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        regular(fd)
        data = os.read(fd, MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise CredentialError("file too large")
        return data
    except OSError:
        raise CredentialError("file unavailable") from None
    finally:
        if fd >= 0:
            os.close(fd)


def publish(parent: int, name: str, data: bytes, *, initial: bool = False) -> None:
    temp = ".pending-" + uuid4().hex
    fd = -1
    try:
        fd = os.open(
            temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent
        )
        with os.fdopen(fd, "wb") as stream:
            fd = -1
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if initial:
            os.link(temp, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
            os.unlink(temp, dir_fd=parent)
        else:
            os.replace(temp, name, src_dir_fd=parent, dst_dir_fd=parent)
        os.fsync(parent)
    except OSError:
        raise CredentialError("protected write failed") from None
    finally:
        if fd >= 0:
            os.close(fd)
        try:
            os.unlink(temp, dir_fd=parent)
        except FileNotFoundError:
            pass


def keyring(parent: int) -> dict[str, str]:
    try:
        data = json.loads(read_file(parent, "keyring.json"))
        if (
            not isinstance(data, dict)
            or set(data) != {"version", "keys"}
            or type(data["version"]) is not int
            or data["version"] != 1
            or not isinstance(data["keys"], dict)
            or not 1 <= len(data["keys"]) <= 32
        ):
            raise ValueError()
        keys: dict[str, str] = data["keys"]
        for kid, key in keys.items():
            if not re.fullmatch(r"[0-9a-f]{32}", kid) or not isinstance(key, str):
                raise ValueError()
            Fernet(key.encode("ascii"))
        return keys
    except (ValueError, TypeError, UnicodeError):
        raise CredentialError("key material invalid") from None


def encode(keys: dict[str, str]) -> bytes:
    return json.dumps({"version": 1, "keys": keys}, sort_keys=True).encode()


def encrypt(key: str, kid: str, provider: str, slot: str, value: str) -> str:
    body = json.dumps(
        {"version": 1, "key": kid, "provider": provider, "identity": slot, "value": value},
        sort_keys=True,
    ).encode()
    return Fernet(key.encode()).encrypt(body).decode()


def decrypt(
    row: sqlite3.Row, keys: dict[str, str], *, validator: Callable[[str], None] = synthetic
) -> Secret:
    try:
        if row["version"] != 1 or row["key_id"] not in keys:
            raise ValueError()
        data = json.loads(Fernet(keys[row["key_id"]].encode()).decrypt(row["ciphertext"].encode()))
        if (
            not isinstance(data, dict)
            or set(data) != {"version", "key", "provider", "identity", "value"}
            or type(data["version"]) is not int
            or data["version"] != 1
            or data["provider"] != row["provider"]
            or data["identity"] != row["identity"]
            or data["key"] != row["key_id"]
        ):
            raise ValueError()
        validator(data["value"])
        return Secret(data["value"])
    except (InvalidToken, ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        raise CredentialError("ciphertext invalid or wrong key") from None


def active(c: sqlite3.Connection, keys: dict[str, str]) -> str:
    row = c.execute("SELECT * FROM credential_state").fetchone()
    try:
        if not row or row["key_id"] not in keys:
            raise ValueError()
        check = Fernet(keys[row["key_id"]].encode()).decrypt(row["key_check"].encode())
        if check != ("steamcompass-vault-v1:" + row["installation"]).encode():
            raise ValueError()
        return str(row["key_id"])
    except (InvalidToken, ValueError, TypeError, KeyError):
        raise CredentialError("key verification failed") from None


class Vault:
    """Internal synthetic development service. Caller cannot enable real secrets/traffic."""

    def __init__(
        self,
        db: Database,
        auth: Auth,
        path: Path,
        files: Mapping[tuple[str, str], Path] | None = None,
    ) -> None:
        self.db, self.auth, self.path = db, auth, path
        self.files = dict(files or {})
        for p, i in self.files:
            identity(p, i)
            file = self.files[p, i]
            reserved = {
                self.db.path,
                self.path / "keyring.json",
                self.path / "vault.lock",
                *(
                    self.db.path.with_name(self.db.path.name + s)
                    for s in ("-journal", "-wal", "-shm")
                ),
            }
            if not file.is_absolute() or file in reserved:
                raise CredentialError("unsafe credential reference")

    def _validate(self, value: str) -> None:
        synthetic(value)

    @contextmanager
    def _lock(self, path: Path | None = None) -> Iterator[int]:
        with directory(path or self.path) as parent:
            fd = -1
            try:
                fd = os.open(
                    "vault.lock",
                    os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                    0o600,
                    dir_fd=parent,
                )
                regular(fd)
                # Nonblocking: no web worker can wait indefinitely for another process.
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                yield parent
            except OSError:
                raise CredentialError("busy or unavailable") from None
            finally:
                if fd >= 0:
                    os.close(fd)

    def _admin(self, c: sqlite3.Connection, token: str, csrf: str) -> None:
        s = self.auth._session(c, token, recent=True, admin=True)
        self.auth.check_csrf(csrf, csrf, s)

    def initialize(self, token: str, csrf: str) -> None:
        # Parent must be explicitly provisioned 0700 by trusted operator, never mkdir parents.
        with self._lock() as parent, self.db.transaction(write=True) as c:
            self._admin(c, token, csrf)
            if c.execute("SELECT 1 FROM credential_state").fetchone():
                active(c, keyring(parent))
                raise CredentialError("already initialized")
            kid = uuid4().hex
            try:
                os.stat("keyring.json", dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                keys = {kid: Fernet.generate_key().decode()}
                publish(parent, "keyring.json", encode(keys), initial=True)
            else:
                # Recover only the pre-DB initialization crash: fully validate existing keyring.
                keys = keyring(parent)
                if len(keys) != 1:
                    raise CredentialError("recovery required")
                kid = next(iter(keys))
            installation = uuid4().hex
            check = (
                Fernet(keys[kid].encode())
                .encrypt(("steamcompass-vault-v1:" + installation).encode())
                .decode()
            )
            c.execute("INSERT INTO credential_state VALUES(1,?,1,?,?)", (kid, installation, check))

    def replace(self, token: str, csrf: str, provider: str, slot: str, value: str) -> None:
        identity(provider, slot)
        self._validate(value)
        with self._lock() as parent, self.db.transaction(write=True) as c:
            self._admin(c, token, csrf)
            keys = keyring(parent)
            current = active(c, keys)
            # Verify existing ciphertext before replacement; wrong substituted keys fail closed.
            for row in c.execute("SELECT * FROM provider_credentials WHERE ciphertext IS NOT NULL"):
                decrypt(row, keys, validator=self._validate)
            kid = current
            encrypted = encrypt(keys[kid], kid, provider, slot, value)
            c.execute(
                "INSERT INTO provider_credentials VALUES(?,?,?,?,1,1,?) "
                "ON CONFLICT(provider,identity) DO UPDATE SET ciphertext=excluded.ciphertext,"
                "key_id=excluded.key_id,revision=revision+1,changed=excluded.changed",
                (provider, slot, encrypted, kid, self.auth.clock()),
            )
            c.execute("UPDATE credential_state SET revision=revision+1")
            if (provider, slot) == ("steam", "api-key") and (provider, slot) not in self.files:
                _cancel_grants(c, self.auth.clock(), key_only=True)

    def replace_file(self, token: str, csrf: str, provider: str, slot: str, value: str) -> None:
        """Atomically replace a synthetic file without importing its value into SQLite."""
        identity(provider, slot)
        self._validate(value)
        if (provider, slot) not in self.files:
            raise CredentialError("protected file source not configured")
        path = self.files[provider, slot]
        with self._lock(path.parent) as parent, self.db.transaction(write=True) as c:
            self._admin(c, token, csrf)
            fd = -1
            try:
                fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                regular(fd)
            except OSError:
                raise CredentialError("file unavailable") from None
            finally:
                if fd >= 0:
                    os.close(fd)
            # A DB rollback after replacement cannot hide the inode change from job stamps.
            publish(parent, path.name, (value + "\n").encode("ascii"))
            c.execute("UPDATE credential_state SET revision=revision+1")

    def revoke(self, token: str, csrf: str, provider: str, slot: str) -> None:
        identity(provider, slot)
        with self._lock(), self.db.transaction(write=True) as c:
            self._admin(c, token, csrf)
            # No decrypt needed to revoke a lost/corrupt credential; tombstone revision survives.
            c.execute(
                "UPDATE provider_credentials SET ciphertext=NULL,revision=revision+1,"
                "changed=? WHERE provider=? AND identity=?",
                (self.auth.clock(), provider, slot),
            )
            c.execute("UPDATE credential_state SET revision=revision+1")

            if (provider, slot) == ("steam", "api-key") and (provider, slot) not in self.files:
                _cancel_grants(c, self.auth.clock(), key_only=True)

    def rotate(self, token: str, csrf: str) -> None:
        with self._lock() as parent, self.db.transaction(write=True) as c:
            self._admin(c, token, csrf)
            keys = keyring(parent)
            active(c, keys)
            if len(keys) >= 32:
                raise CredentialError("rotation key capacity reached")
            values = [
                (r, decrypt(r, keys, validator=self._validate))
                for r in c.execute(
                    "SELECT * FROM provider_credentials WHERE ciphertext IS NOT NULL"
                )
            ]
            kid = uuid4().hex
            keys[kid] = Fernet.generate_key().decode()
            # Prepared keyring retains every previous key. Database is authoritative for active ID.
            publish(parent, "keyring.json", encode(keys))
            for row, secret in values:
                c.execute(
                    "UPDATE provider_credentials SET ciphertext=?,key_id=?,revision=revision+1 "
                    "WHERE provider=? AND identity=?",
                    (
                        encrypt(keys[kid], kid, row["provider"], row["identity"], secret.value),
                        kid,
                        row["provider"],
                        row["identity"],
                    ),
                )
            installation = c.execute("SELECT installation FROM credential_state").fetchone()[0]
            check = (
                Fernet(keys[kid].encode())
                .encrypt(("steamcompass-vault-v1:" + installation).encode())
                .decode()
            )
            c.execute(
                "UPDATE credential_state SET key_id=?,key_check=?,revision=revision+1", (kid, check)
            )

    def discard_lost(self, token: str, csrf: str, confirmation: str) -> None:
        """Explicit recovery/re-entry after key loss; never automatically generate a new key.

        Leave files untouched. Operator must quarantine corrupt material or restore backup;
        then explicitly initialize and re-enter invented credentials. All revisions survive.
        """
        if confirmation != "discard-unrecoverable-synthetic-credentials":
            raise CredentialError("explicit recovery confirmation required")
        with self._lock() as parent, self.db.transaction(write=True) as c:
            self._admin(c, token, csrf)
            try:
                active(c, keyring(parent))
            except CredentialError:
                pass
            else:
                raise CredentialError("usable key must not be discarded")
            c.execute(
                "UPDATE provider_credentials SET ciphertext=NULL,revision=revision+1,changed=?",
                (self.auth.clock(),),
            )
            c.execute("DELETE FROM credential_state")

    def status(self, token: str, *, include_conditional: bool = False) -> list[dict[str, object]]:
        with self.db.transaction() as c:
            self.auth._session(c, token, admin=True)
            result: list[dict[str, object]] = []
            key_status = "protected storage verified; value unchecked; live dispatch closed"
            # Retained old/new keys make read-only status safe without a writer lock.
            if c.execute(
                "SELECT 1 FROM provider_credentials WHERE ciphertext IS NOT NULL"
            ).fetchone():
                try:
                    with directory(self.path) as parent:
                        active(
                            c, keyring(parent)
                        )  # installation check only, no provider value decrypt
                except CredentialError as exc:
                    key_status = exc.classification + "; live dispatch closed"
            for provider, slots in PROVIDERS.items():
                for slot in slots:
                    row = c.execute(
                        "SELECT ciphertext IS NOT NULL AS configured,changed FROM "
                        "provider_credentials WHERE provider=? AND identity=?",
                        (provider, slot),
                    ).fetchone()
                    supplied = (provider, slot) in self.files
                    configured = supplied or bool(row and row["configured"])
                    # Preserve the established status contract while exposing configured slots.
                    if provider == "igdb" and not include_conditional and not configured:
                        continue
                    status = key_status if configured else "not configured; live dispatch closed"
                    changed = row["changed"] if row else None
                    if supplied:
                        path = self.files[provider, slot]
                        fd = -1
                        try:
                            with directory(path.parent) as parent:
                                fd = os.open(
                                    path.name,
                                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                    dir_fd=parent,
                                )
                                regular(fd)
                                changed = os.fstat(fd).st_mtime
                                status = (
                                    "protected file present; value unchecked; live dispatch closed"
                                )
                        except (CredentialError, OSError):
                            status = "protected file unavailable or unsafe; live dispatch closed"
                        finally:
                            if fd >= 0:
                                os.close(fd)
                    result.append(
                        dict(
                            provider=provider,
                            identity=slot,
                            source="protected-file" if supplied else "encrypted",
                            configured=configured,
                            status=status,
                            changed=changed,
                            checked=self.auth.clock(),
                        )
                    )
            return result

    def stamp(self, c: sqlite3.Connection, provider: str, slot: str) -> str:
        """Internal job fence without credential retrieval; file replacement changes inode/time.

        Config references are frozen per service instance and included in the private stamp.
        No stamp or protected path is returned in browser status or public diagnostics.
        """
        identity(provider, slot)
        state = c.execute("SELECT key_id,revision FROM credential_state").fetchone()
        row = c.execute(
            "SELECT revision,ciphertext IS NOT NULL FROM provider_credentials "
            "WHERE provider=? AND identity=?",
            (provider, slot),
        ).fetchone()
        file_state = None
        if (provider, slot) in self.files:
            path = self.files[provider, slot]
            with directory(path.parent) as parent:
                fd = -1
                try:
                    fd = os.open(
                        path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent
                    )
                    regular(fd)
                    st = os.fstat(fd)
                    file_state = [
                        str(path),
                        st.st_dev,
                        st.st_ino,
                        st.st_mtime_ns,
                        st.st_ctime_ns,
                        st.st_size,
                    ]
                except OSError:
                    raise CredentialError("file unavailable") from None
                finally:
                    if fd >= 0:
                        os.close(fd)
        elif not row or not row[1] or not state:
            raise CredentialError("not configured")
        return json.dumps([list(state) if state else None, list(row) if row else None, file_state])

    def validate_available(self, c: sqlite3.Connection, provider: str, slot: str) -> None:
        """Verify protected material under the caller's consistent authorization snapshot.

        Retained rotation keys permit read-only verification without reversing the
        vault-lock/database-lock order. No value is returned to status or callers.
        """
        before = self.stamp(c, provider, slot)
        if (provider, slot) in self.files:
            path = self.files[provider, slot]
            with directory(path.parent) as parent:
                try:
                    raw = read_file(parent, path.name).decode("ascii").removesuffix("\n")
                    self._validate(raw)
                    length = len(raw)
                    material = raw
                except UnicodeError:
                    raise CredentialError("secret file invalid") from None
        else:
            with directory(self.path) as parent:
                keys = keyring(parent)
                current = active(c, keys)
                row = c.execute(
                    "SELECT * FROM provider_credentials WHERE provider=? "
                    "AND identity=? AND ciphertext IS NOT NULL",
                    (provider, slot),
                ).fetchone()
                if not row or row["key_id"] != current:
                    raise CredentialError("credential unavailable")
                value = decrypt(row, keys, validator=self._validate)
                length = len(value.value)
                material = value.value
        if provider == "steam" and slot == "api-key" and length > 128:
            raise CredentialError("unsupported key length")
        if (
            (provider, slot) == ("steam", "api-key")
            and isinstance(self, ProtectedVault)
            and not material.isalnum()
        ):
            raise CredentialError("unsupported Steam key format")
        if self.stamp(c, provider, slot) != before:
            raise CredentialError("credential generation changed")

    def dispatch_secret(
        self, provider: str, slot: str, *, mock: bool = False, expected_stamp: str | None = None
    ) -> Secret:
        # Final gate before touching either file-sourced or database ciphertext.
        if not mock:
            raise CredentialError("live dispatch disabled")
        return self._resolve_dispatch_secret(provider, slot, expected_stamp=expected_stamp)

    def _resolve_dispatch_secret(
        self, provider: str, slot: str, *, expected_stamp: str | None
    ) -> Secret:
        """Internal reader shared by mock and independently fenced finite dispatch."""
        identity(provider, slot)
        if (provider, slot) in self.files:
            path = self.files[provider, slot]
            with directory(path.parent) as parent, self.db.transaction() as c:
                try:
                    if (
                        expected_stamp is not None
                        and self.stamp(c, provider, slot) != expected_stamp
                    ):
                        raise CredentialError("credential generation changed")
                    value = read_file(parent, path.name).decode("ascii").removesuffix("\n")
                    self._validate(value)
                    if (
                        expected_stamp is not None
                        and self.stamp(c, provider, slot) != expected_stamp
                    ):
                        raise CredentialError("credential generation changed")
                    return Secret(value)
                except UnicodeError:
                    raise CredentialError("secret file invalid") from None
        with self._lock() as parent, self.db.transaction() as c:
            if expected_stamp is not None and self.stamp(c, provider, slot) != expected_stamp:
                raise CredentialError("credential generation changed")
            keys = keyring(parent)
            row = c.execute(
                "SELECT * FROM provider_credentials WHERE provider=? AND identity=? "
                "AND ciphertext IS NOT NULL",
                (provider, slot),
            ).fetchone()
            if not row:
                raise CredentialError("not configured")
            current = active(c, keys)
            if row["key_id"] != current:
                raise CredentialError("key version mismatch")
            return decrypt(row, keys, validator=self._validate)


class ProtectedVault(Vault):
    """Production-capable storage, independent of operational provider authority.

    No route exposes secret readback and dispatch still requires the explicit mock
    boundary. Initial Phase5 verification uses invented inputs exclusively.
    """

    def __init__(
        self,
        db: Database,
        auth: Auth,
        path: Path,
        files: Mapping[tuple[str, str], Path] | None = None,
    ) -> None:
        if any(provider == "itad" for provider, _ in files or {}):
            raise CredentialError("retired provider")
        super().__init__(db, auth, path, files)

    def _validate(self, value: str) -> None:
        if (
            not isinstance(value, str)
            or not 1 <= len(value) <= 2048
            or not value.isascii()
            or any(ord(c) < 33 or ord(c) > 126 for c in value)
        ):
            raise CredentialError("invalid protected value")

    def replace(self, token: str, csrf: str, provider: str, slot: str, value: str) -> None:
        if provider == "itad" or (provider, slot) == ("steam", "share-token"):
            raise CredentialError("unqualified credential identity")
        super().replace(token, csrf, provider, slot, value)

    def _resolve_dispatch_secret(
        self, provider: str, slot: str, *, expected_stamp: str | None
    ) -> Secret:
        if provider == "itad":
            raise CredentialError("retired provider")
        return super()._resolve_dispatch_secret(provider, slot, expected_stamp=expected_stamp)


def _cancel_grants(c: sqlite3.Connection, now: float, *, key_only: bool) -> None:
    from steamcompass.stewardship import cancel_steam

    # Retire staged personal work even if no worker restarts to discover
    # the new generation. Anonymous summaries use a separate permission.
    for row in c.execute(
        "SELECT profile_id,operation FROM provider_activations WHERE provider='steam' AND enabled=1"
    ).fetchall():
        if not key_only or row["operation"] != "steam.reviews":
            cancel_steam(c, row["profile_id"], row["operation"], now)


def discard_unrecoverable(database: Database, path: Path, confirmation: str) -> None:
    """Trusted offline operator recovery; never called from a web route.

    Keep all key files untouched. The operator must restore or quarantine material
    before an explicitly requested initialization/re-entry. No new key is generated.
    """
    if confirmation != "DISCARD UNRECOVERABLE CREDENTIALS":
        raise CredentialError("explicit recovery confirmation required")
    from steamcompass.maintenance import service_lock

    vault = ProtectedVault(database, Auth(database), path)
    with service_lock(database.path, exclusive=True), vault._lock() as parent:
        with database.transaction(write=True) as c:
            if not c.execute("SELECT 1 FROM credential_state").fetchone():
                raise CredentialError("vault is not initialized")
            try:
                active(c, keyring(parent))
            except CredentialError:
                pass
            else:
                raise CredentialError("usable key must not be discarded")
            c.execute(
                "UPDATE provider_credentials SET ciphertext=NULL,revision=revision+1,changed=?",
                (vault.auth.clock(),),
            )
            c.execute("DELETE FROM credential_state")
            _cancel_grants(c, vault.auth.clock(), key_only=False)
            c.execute(
                "UPDATE provider_activations SET enabled=0,revision=revision+1 WHERE enabled=1"
            )
            c.execute("UPDATE operation_state SET epoch=epoch+1")
            c.execute("UPDATE notification_configuration SET enabled=0,revision=revision+1")
