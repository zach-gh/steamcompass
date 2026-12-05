"""Local authentication. Raw inputs and token values never enter diagnostics."""

import gzip
import hashlib
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from argon2 import PasswordHasher, extract_parameters
from argon2.exceptions import VerificationError

from steamcompass.database import Database
from steamcompass.repository import AccessDenied

IDLE = 86400
ABSOLUTE = 7 * IDLE
RECENT = 600
_HASH_CONCURRENCY = threading.BoundedSemaphore(2)
PH = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
# Hashes are deliberately not part of object repr or exception data.
DUMMY = PH.hash(secrets.token_urlsafe(32))
with gzip.open(Path(__file__).parent / "data/common-passwords.txt.gz", "rt") as _stream:
    BLOCKLIST = frozenset(line.strip() for line in _stream)


class AuthError(Exception):
    def __init__(self) -> None:
        super().__init__("Unable to authenticate or complete this operation")


class AuthBusy(AuthError):
    pass


class SessionRequired(AccessDenied):
    def __init__(self, reason: str = "expired") -> None:
        self.reason = reason
        super().__init__()


class ReauthenticationRequired(AccessDenied):
    pass


class CSRFRejected(AccessDenied):
    pass


class PasswordPolicy(Exception):
    def __init__(self) -> None:
        super().__init__(
            "Use 15–256 characters, at most 1024 UTF-8 bytes, and an uncommon password"
        )


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def username(value: str) -> str:
    value = value.casefold()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", value):
        raise AuthError()
    return value


def password(value: str) -> str:
    # NFC consistently at creation and verification; never strip whitespace.
    if len(value) > 1024 or len(value.encode("utf-8")) > 1024:
        raise PasswordPolicy()
    value = unicodedata.normalize("NFC", value)
    if not 15 <= len(value) <= 256 or value.casefold().strip() in BLOCKLIST:
        raise PasswordPolicy()
    return value


@dataclass(frozen=True)
class Session:
    user_id: int
    username: str
    role: str
    token_digest: str = field(repr=False)
    csrf_digest: str = field(repr=False)
    reauthenticated: float


class Auth:
    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self.db = database
        self.clock = clock

    @staticmethod
    def _event(c: sqlite3.Connection, now: float, event: str) -> None:
        c.execute("DELETE FROM security_events WHERE occurred<?", (now - 30 * IDLE,))
        c.execute("INSERT INTO security_events(occurred,event) VALUES(?,?)", (now, event))
        c.execute(
            "DELETE FROM security_events WHERE id NOT IN (SELECT id FROM "
            "security_events ORDER BY id DESC LIMIT 10000)"
        )

    def initialized(self) -> bool:
        with self.db.transaction() as c:
            return bool(c.execute("SELECT initialized FROM auth_state").fetchone()[0])

    @contextmanager
    def _hash_slot(self) -> Iterator[None]:
        # The supported foreground server has one process. The semaphore remains
        # authoritative even if an OS pause outlasts a database recovery lease.
        if not _HASH_CONCURRENCY.acquire(blocking=False):
            raise AuthBusy()
        lease = secrets.token_hex(16)
        reserved = False
        try:
            with self.db.transaction(write=True) as c:
                c.execute("DELETE FROM hash_slots WHERE expires<=?", (self.clock(),))
                used = {r[0] for r in c.execute("SELECT slot FROM hash_slots")}
                free = next((s for s in (1, 2) if s not in used), None)
                if free is None:
                    raise AuthBusy()
                c.execute("INSERT INTO hash_slots VALUES(?,?,?)", (free, lease, self.clock() + 120))
                reserved = True
            yield
        finally:
            try:
                if reserved:
                    with self.db.transaction(write=True) as c:
                        c.execute("DELETE FROM hash_slots WHERE lease=?", (lease,))
            finally:
                _HASH_CONCURRENCY.release()

    def encode(self, value: str) -> str:
        value = password(value)
        with self._hash_slot():
            return PH.hash(value)

    def issue_bootstrap(self) -> str:
        token = secrets.token_urlsafe(32)
        with self.db.transaction(write=True) as c:
            if c.execute("SELECT initialized FROM auth_state").fetchone()[0]:
                raise AuthError()
            c.execute("DELETE FROM auth_tokens WHERE purpose='bootstrap'")
            c.execute(
                "INSERT INTO auth_tokens VALUES(?,'bootstrap',NULL,?)",
                (digest(token), self.clock() + 900),
            )
        return token

    def csrf(self) -> str:
        token = secrets.token_urlsafe(32)
        with self.db.transaction(write=True) as c:
            c.execute("DELETE FROM browser_csrf WHERE expires<=?", (self.clock(),))
            if c.execute("SELECT count(*) FROM browser_csrf").fetchone()[0] >= 2048:
                raise AuthError()
            c.execute("INSERT INTO browser_csrf VALUES(?,?)", (digest(token), self.clock() + 1800))
        return token

    def check_csrf(self, cookie: str, submitted: str, session: Session | None) -> None:
        if not cookie or not secrets.compare_digest(digest(cookie), digest(submitted)):
            raise CSRFRejected()
        hashed = digest(cookie)
        if session:
            if not secrets.compare_digest(hashed, session.csrf_digest):
                raise CSRFRejected()
        else:
            with self.db.transaction() as c:
                if (
                    c.execute(
                        "SELECT 1 FROM browser_csrf WHERE digest=? AND expires>?",
                        (hashed, self.clock()),
                    ).fetchone()
                    is None
                ):
                    raise CSRFRejected()

    def _reserve(self, keys: tuple[str, ...]) -> None:
        now = self.clock()
        with self.db.transaction(write=True) as c:
            c.execute("DELETE FROM auth_throttle WHERE window<=?", (now - 900,))
            if c.execute("SELECT count(*) FROM auth_throttle").fetchone()[0] > 10000:
                raise AuthBusy()
            for key in keys:
                row = c.execute("SELECT * FROM auth_throttle WHERE bucket=?", (key,)).fetchone()
                if row and row["eligible"] > now:
                    raise AuthBusy()
            # Reserve attempts before hashing, including parallel requests. Successful
            # accounts reset only their own bucket; global/source limits still apply.
            for key in keys:
                row = c.execute("SELECT * FROM auth_throttle WHERE bucket=?", (key,)).fetchone()
                attempts = (row["failures"] if row else 0) + 1
                delay = min(900, 2 ** min(10, attempts - 5)) if attempts >= 5 else 0
                if key == "global":
                    delay = 1 if attempts >= 30 else 0
                c.execute(
                    "INSERT INTO auth_throttle VALUES(?,?,?,?) ON CONFLICT(bucket) DO UPDATE "
                    "SET failures=excluded.failures,eligible=excluded.eligible",
                    (key, attempts, row["window"] if row else now, now + delay),
                )

    def bootstrap(self, token: str, name: str, value: str, source: str) -> None:
        self._reserve(("setup", "source:" + digest(source)))
        name = username(name)
        encoded = self.encode(value)
        with self.db.transaction(write=True) as c:
            if c.execute("SELECT initialized FROM auth_state").fetchone()[0]:
                raise AuthError()
            if (
                c.execute(
                    "SELECT 1 FROM auth_tokens WHERE digest=? AND purpose='bootstrap' AND "
                    "expires>?",
                    (digest(token), self.clock()),
                ).fetchone()
                is None
            ):
                raise AuthError()
            if c.execute("SELECT 1 FROM app_users WHERE username=?", (name,)).fetchone():
                raise AuthError()
            uid = c.execute(
                "INSERT INTO app_users(username,role,enabled) VALUES(?,'admin',1)", (name,)
            ).lastrowid
            c.execute("INSERT INTO passwords VALUES(?,?)", (uid, encoded))
            c.execute("UPDATE auth_state SET initialized=1")
            c.execute("DELETE FROM auth_tokens WHERE purpose='bootstrap'")
            self._event(c, self.clock(), "setup")

    def _verify(self, encoded: str, value: str) -> bool:
        try:
            if len(value) > 1024 or len(value.encode("utf-8")) > 1024:
                raise PasswordPolicy()
            value = unicodedata.normalize("NFC", value)
        except PasswordPolicy:
            encoded = DUMMY
            value = "invalid synthetic input"
            invalid = True
        else:
            invalid = False
        with self._hash_slot():
            try:
                return PH.verify(encoded, value) and not invalid
            except VerificationError:
                return False

    def login(self, name: str, value: str, source: str, old_token: str = "") -> tuple[str, str]:
        canonical = name.casefold() if len(name) <= 64 else "!invalid"
        keys = ("account:" + digest(canonical), "source:" + digest(source), "global")
        self._reserve(keys)
        with self.db.transaction() as c:
            row = c.execute(
                (
                    "SELECT u.id,u.enabled,p.encoded FROM app_users u LEFT JOIN passwords p ON "
                    "p.user_id=u.id WHERE username=?"
                ),
                (canonical,),
            ).fetchone()
            initialized = c.execute("SELECT initialized FROM auth_state").fetchone()[0]
            revision = self._revision(c, row["id"] if row else -1)
        encoded = row["encoded"] if row and row["encoded"] else DUMMY
        verified = self._verify(encoded, value)
        parameters = extract_parameters(encoded)
        upgrade = (
            parameters.memory_cost <= PH.memory_cost
            and parameters.time_cost <= PH.time_cost
            and PH.check_needs_rehash(encoded)
        )
        replacement = self.encode(value) if verified and upgrade else None
        with self.db.transaction(write=True) as c:
            current = c.execute(
                (
                    "SELECT u.enabled,p.encoded FROM app_users u JOIN passwords p ON "
                    "u.id=p.user_id WHERE u.id=?"
                ),
                (row["id"] if row else -1,),
            ).fetchone()
            if (
                not initialized
                or not verified
                or not current
                or not current["enabled"]
                or current["encoded"] != encoded
                or self._revision(c, row["id"] if row else -1) != revision
            ):
                self._event(c, self.clock(), "login_failed")
                result = None
            else:
                if replacement:
                    c.execute(
                        "UPDATE passwords SET encoded=? WHERE user_id=?", (replacement, row["id"])
                    )
                c.execute("UPDATE sessions SET revoked=1 WHERE digest=?", (digest(old_token),))
                token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                now = self.clock()
                c.execute("DELETE FROM sessions WHERE expires<=? OR activity<=?", (now, now - IDLE))
                c.execute(
                    "UPDATE sessions SET revoked=1 WHERE user_id=? AND digest IN (SELECT digest "
                    "FROM sessions WHERE user_id=? AND revoked=0 ORDER BY created DESC LIMIT -1 "
                    "OFFSET 19)",
                    (row["id"], row["id"]),
                )
                c.execute(
                    "INSERT INTO sessions VALUES(?,?,?,?,?,?,0,?)",
                    (digest(token), row["id"], now, now, now + ABSOLUTE, now, digest(csrf)),
                )
                c.execute("DELETE FROM auth_throttle WHERE bucket=?", (keys[0],))
                self._event(c, now, "login_ok")
                result = (token, csrf)
        if result is None:
            raise AuthError()
        return result

    @staticmethod
    def _revision(c: sqlite3.Connection, uid: int) -> int:
        row = c.execute(
            "SELECT revision FROM authorization_revisions WHERE kind='identity' "
            "AND principal=? AND profile_id=0 AND scope=''",
            (uid,),
        ).fetchone()
        return int(row[0]) if row else 0

    def resolve(self, token: str) -> Session:
        with self.db.transaction(write=True) as c:
            return self._session(c, token, touch=True)

    def _session(
        self,
        c: sqlite3.Connection,
        token: str,
        *,
        touch: bool = False,
        recent: bool = False,
        admin: bool = False,
    ) -> Session:
        now = self.clock()
        row = c.execute(
            (
                "SELECT s.*,u.username,u.role,u.enabled FROM sessions s JOIN app_users u ON "
                "u.id=s.user_id JOIN passwords p ON p.user_id=u.id WHERE s.digest=?"
            ),
            (digest(token),),
        ).fetchone()
        if not row:
            raise SessionRequired("missing")
        if row["revoked"] or not row["enabled"]:
            raise SessionRequired("revoked")
        if row["expires"] <= now or row["activity"] + IDLE <= now:
            raise SessionRequired("expired")
        if admin and row["role"] != "admin":
            raise AccessDenied()
        if recent and row["reauthenticated"] + RECENT <= now:
            raise ReauthenticationRequired()
        if touch:
            c.execute("UPDATE sessions SET activity=? WHERE digest=?", (now, digest(token)))
        return Session(
            row["user_id"],
            row["username"],
            row["role"],
            row["digest"],
            row["csrf_digest"],
            row["reauthenticated"],
        )

    def logout(self, token: str) -> None:
        with self.db.transaction(write=True) as c:
            c.execute("UPDATE sessions SET revoked=1 WHERE digest=?", (digest(token),))
            self._event(c, self.clock(), "logout")

    def reauthenticate(self, token: str, value: str, source: str) -> None:
        session = self.resolve(token)
        self._reserve(("reauth:" + str(session.user_id), "source:" + digest(source), "global"))
        with self.db.transaction() as c:
            encoded = c.execute(
                "SELECT encoded FROM passwords WHERE user_id=?", (session.user_id,)
            ).fetchone()[0]
        if not self._verify(encoded, value):
            raise AuthError()
        with self.db.transaction(write=True) as c:
            self._session(c, token)
            if (
                c.execute(
                    "SELECT encoded FROM passwords WHERE user_id=?", (session.user_id,)
                ).fetchone()[0]
                != encoded
            ):
                raise AuthError()
            c.execute(
                "UPDATE sessions SET reauthenticated=? WHERE digest=?",
                (self.clock(), digest(token)),
            )

    def change_password(self, token: str, value: str) -> None:
        encoded = self.encode(value)
        with self.db.transaction(write=True) as c:
            s = self._session(c, token, recent=True)
            c.execute("UPDATE passwords SET encoded=? WHERE user_id=?", (encoded, s.user_id))
            self._event(c, self.clock(), "password")

    def recover(self, name: str, value: str) -> None:
        encoded = self.encode(value)
        with self.db.transaction(write=True) as c:
            row = c.execute(
                "SELECT id,role,enabled FROM app_users WHERE username=?", (username(name),)
            ).fetchone()
            if not row or not row["enabled"]:
                raise AuthError()
            # Deliberate trusted host activation of a legacy identity, never implicit.
            c.execute(
                (
                    "INSERT INTO passwords VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET "
                    "encoded=excluded.encoded"
                ),
                (row["id"], encoded),
            )
            c.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (row["id"],))
            c.execute("DELETE FROM auth_tokens WHERE user_id=?", (row["id"],))
            if row["role"] == "admin":
                c.execute("UPDATE auth_state SET initialized=1")
                c.execute("DELETE FROM auth_tokens WHERE purpose='bootstrap'")
            # Advance the existing identity fence: pending and in-flight jobs from before
            # local recovery may not commit even if access/consent were unchanged.
            c.execute("UPDATE app_users SET enabled=enabled WHERE id=?", (row["id"],))
            self._event(c, self.clock(), "recovery")

    def invite(self, token: str, name: str, role: str) -> str:
        name = username(name)
        if role not in ("admin", "standard"):
            raise AuthError()
        activation = secrets.token_urlsafe(32)
        with self.db.transaction(write=True) as c:
            self._session(c, token, recent=True, admin=True)
            if c.execute("SELECT 1 FROM app_users WHERE username=?", (name,)).fetchone():
                raise AuthError()
            uid = c.execute(
                "INSERT INTO app_users(username,role,enabled) VALUES(?,?,1)", (name, role)
            ).lastrowid
            c.execute(
                "INSERT INTO auth_tokens VALUES(?,'activation',?,?)",
                (digest(activation), uid, self.clock() + IDLE),
            )
            self._event(c, self.clock(), "account")
        return activation

    def reissue(self, token: str, uid: int) -> str:
        activation = secrets.token_urlsafe(32)
        with self.db.transaction(write=True) as c:
            self._session(c, token, recent=True, admin=True)
            row = c.execute(
                "SELECT 1 FROM app_users u WHERE id=? AND enabled=1 "
                "AND NOT EXISTS(SELECT 1 FROM passwords p WHERE p.user_id=u.id)",
                (uid,),
            ).fetchone()
            if not row:
                raise AuthError()
            c.execute("DELETE FROM auth_tokens WHERE user_id=? AND purpose='activation'", (uid,))
            c.execute(
                "INSERT INTO auth_tokens VALUES(?,'activation',?,?)",
                (digest(activation), uid, self.clock() + IDLE),
            )
            self._event(c, self.clock(), "account")
        return activation

    def activate(self, token: str, value: str, source: str) -> None:
        self._reserve(("activation", "source:" + digest(source)))
        encoded = self.encode(value)
        with self.db.transaction(write=True) as c:
            row = c.execute(
                (
                    "SELECT user_id FROM auth_tokens WHERE digest=? AND purpose='activation' "
                    "AND expires>?"
                ),
                (digest(token), self.clock()),
            ).fetchone()
            if (
                not row
                or c.execute("SELECT enabled FROM app_users WHERE id=?", (row[0],)).fetchone()[0]
                != 1
            ):
                raise AuthError()
            c.execute("INSERT INTO passwords VALUES(?,?)", (row[0], encoded))
            c.execute("DELETE FROM auth_tokens WHERE digest=?", (digest(token),))
            self._event(c, self.clock(), "account")

    def manage(self, token: str, uid: int, role: str, enabled: bool) -> None:
        if role not in ("admin", "standard"):
            raise AuthError()
        with self.db.transaction(write=True) as c:
            self._session(c, token, recent=True, admin=True)
            target = c.execute("SELECT * FROM app_users WHERE id=?", (uid,)).fetchone()
            if not target:
                raise AccessDenied()
            if (
                target["enabled"]
                and target["role"] == "admin"
                and c.execute("SELECT 1 FROM passwords WHERE user_id=?", (uid,)).fetchone()
                and (not enabled or role != "admin")
                and c.execute(
                    "SELECT count(*) FROM app_users u JOIN passwords p ON p.user_id=u.id WHERE "
                    "u.enabled=1 AND u.role='admin'"
                ).fetchone()[0]
                <= 1
            ):
                raise AuthError()
            c.execute("UPDATE app_users SET role=?,enabled=? WHERE id=?", (role, int(enabled), uid))
            self._event(c, self.clock(), "account")

    def assign(self, token: str, uid: int, pid: int, grant: bool) -> None:
        with self.db.transaction(write=True) as c:
            self._session(c, token, recent=True, admin=True)
            if grant:
                c.execute(
                    "INSERT INTO profile_assignments VALUES(?,?) ON CONFLICT DO NOTHING", (uid, pid)
                )
            else:
                c.execute(
                    "DELETE FROM profile_assignments WHERE user_id=? AND profile_id=?", (uid, pid)
                )
            self._event(c, self.clock(), "account")

    def revoke(self, token: str, uid: int) -> None:
        with self.db.transaction(write=True) as c:
            s = self._session(c, token, recent=True)
            if s.role != "admin" and s.user_id != uid:
                raise AccessDenied()
            c.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (uid,))
            self._event(c, self.clock(), "account")
