"""Attended S-2 integration of the finite exchange and real SQLite job lifecycle.

Never imported by the application. Only the active authorized operator session
binds the encrypted handoff, terminal and peer. No credential is persisted between windows.
"""

import secrets
import struct

from steamcompass.auth import Auth
from steamcompass.backlog import Backlog, personal
from steamcompass.credentials import CredentialError, directory, publish, read_file
from steamcompass.engine_models import Outcome, Scope, iso
from steamcompass.jobs import Gate, Jobs
from steamcompass.records import Consent
from steamcompass.repository import AccessDenied, Store
from steamcompass.steam import library_request, normalize
from steamcompass.stewardship import NOTICE_VERSION, cancel_steam
from tools.qualification_runtime import Refused
from tools.s2_exchange import Comparison, attended
from tools.s2_memory import HEADER, MemoryStore
from tools.s2_window import ORDER, require

EDIT = {"note": "Temporary comparison", "status": "in-progress", "priority": 2, "tags": ["quiet"]}


def _workspace(window):
    from tools.s2_operator import session

    return session(window).database


class _Finite:
    def __init__(self, exchange):
        self.exchange = exchange
        self.window = exchange.pair.window

    def key(self):
        self.window.check()
        return self.exchange.key

    def fetch(self, scope, steam_id, credentials, *, budget_seconds):
        require(credentials is self and budget_seconds == 10 and self.key())
        require(steam_id == self.window.owner and scope in (Scope(), Scope("recent")))
        response = self.exchange.send(library_request(scope, steam_id, self.key()))
        result = normalize(response.content, scope, self.window.clock())
        require(result.outcome == Outcome.COMPLETE)
        return result


class _AttendedJobs(Jobs):
    """The only transport is the pre-debited, terminal-confirmed exchange."""

    def __init__(self, store, exchange):
        wire = _Finite(exchange)
        self.window = wire.window
        super().__init__(
            store, wire, Gate(configured=True, credentials=wire), clock=self.window.clock
        )

    def _retry(self, c, row):
        return False

    def _prerequisites(self, c, actor, profile, scope):
        self.store._authorize(c, actor, profile)
        self.window.check()
        require(self.adapter.key() and actor.user_id == profile == 1)
        require(scope in (Scope(), Scope("recent")))
        require(c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 0)
        require(
            c.execute("SELECT steamid FROM steam_profiles WHERE id=1").fetchone()[0]
            == self.window.owner
        )
        for permission in ("local.profile", scope.consent):
            require(
                c.execute(
                    "SELECT 1 FROM profile_consent WHERE profile_id=1 AND scope=? "
                    "AND status='granted' "
                    "AND notice_version=? AND confirmation=?",
                    (permission, NOTICE_VERSION, self.window.data["authorization_id"]),
                ).fetchone()
            )


def _initialize(store, window):
    store.database.initialize()
    auth = Auth(store.database, clock=window.clock)
    secret = secrets.token_urlsafe(32)
    auth.bootstrap(auth.issue_bootstrap(), "comparison", secret, "local")
    token, _ = auth.login("comparison", secret, "local")
    host = store.host_operator()
    host.create_user("unassigned")
    for scope in ("local.profile", Scope().consent, Scope("recent").consent):
        consent = Consent(
            scope, "granted", iso(window.clock()), NOTICE_VERSION, window.data["authorization_id"]
        )
        if scope == "local.profile":
            require(host.create_profile(window.owner, consent).id == 1)
        else:
            host.set_consent(1, consent)
    return Backlog(store, auth), token


def _verify(store, appid, baseline=None):
    observer = store.trusted_actor(2)
    try:
        store.personal(observer).count(1)
    except AccessDenied:
        pass
    else:
        raise Refused()
    with store.database.transaction() as c:
        require(not c.execute("PRAGMA foreign_key_check").fetchone())
        require(c.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
        require(c.execute("SELECT count(*) FROM steam_profiles").fetchone()[0] == 1)
        require(not c.execute("SELECT 1 FROM sync_jobs WHERE state<>'successful'").fetchone())
        fields = personal(c, 1, appid)
        require(
            fields["revision"] == 1 and all(fields[key] == value for key, value in EDIT.items())
        )
        if baseline:
            require(
                tuple(
                    c.execute(
                        "SELECT total_minutes,recent_minutes FROM library "
                        "WHERE profile_id=1 AND appid=?",
                        (appid,),
                    ).fetchone()
                )
                == (baseline.total, baseline.recent)
            )
            require(c.execute("SELECT count(*) FROM sync_jobs").fetchone()[0] == 2)


def _run(jobs, exchange, second):
    actor = jobs.store.trusted_actor(1)
    if second:
        require(jobs.tick() == 2)
    else:
        for kind in ORDER:
            jobs.schedule(actor, 1, Scope(kind), 3600)
            jobs.submit(actor, 1, Scope(kind))
    for kind in ORDER:
        scope = Scope(kind)
        pending = [
            row
            for row in jobs.inspect(actor, 1)
            if row["state"] == "pending" and row["scope"] == scope.key
        ]
        require(len(pending) == 1 and pending[0]["attempts"] == 0)
        jobs.run(pending[0]["id"])
        with jobs.store.database.transaction() as c:
            health = c.execute(
                "SELECT * FROM sync_health WHERE profile_id=1 AND scope=?", (scope.key,)
            ).fetchone()
            require(
                health
                and health["outcome"] == "complete"
                and health["last_success"] >= health["last_attempt"] >= jobs.window.data["issued"]
            )
            minutes = c.execute(
                "SELECT total_minutes,recent_minutes FROM library WHERE profile_id=1 AND appid=?",
                (exchange.appid,),
            ).fetchone()
        if kind == "recent":
            # Recent replies may also carry a lifetime total. A disagreement
            # leaves this comparison inconclusive, even with two good counts.
            require(tuple(minutes) == (exchange.minutes["owned"], exchange.minutes["recent"]))
        exchange.accept(kind, minutes[0 if kind == "owned" else 1])


# Contains private minutes, not encrypted by this file format. The mandatory
# outer workspace handles encryption, expiry and destruction after either exit.
_HANDOFF = HEADER
_NAME = "s2-comparison.bin"


def _baseline(database):
    try:
        if isinstance(database, MemoryStore):
            data = database.handoff
            require(data is not None)
        else:
            with directory(database.path.parent) as parent:
                data = read_file(parent, _NAME)
        version, appid, total, recent, seal = _HANDOFF.unpack(data)
        require(version == b"SC02" and 0 < recent <= total and appid > 0)
        return Comparison(appid, total, recent, seal)
    except (CredentialError, struct.error):
        raise Refused() from None


def observe(window):
    """Return a private sealed comparison only. Failure requires external disposal."""
    database = _workspace(window)
    store = Store(database)
    second = window.data["purpose"] == "S-2-2"
    baseline = None
    # _workspace must attest exclusive disposable ownership before cleanup is
    # possible. Even a failed restart check retires that workspace's authority.
    created = second
    succeeded = False
    try:
        if second:
            baseline = _baseline(database)
            _verify(store, baseline.appid, baseline)
        else:
            require(not database.path.exists())
        with attended(window, baseline) as exchange:
            if not second:
                backlog, token = _initialize(store, window)
                created = True
            _run(_AttendedJobs(store, exchange), exchange, second)
            if not second:
                backlog.edit(token, 1, exchange.appid, 0, EDIT)
            _verify(store, exchange.appid)
        if not second:
            # Publish only after the operator comparison and final receipt.
            item = exchange.comparison
            data = _HANDOFF.pack(b"SC02", item.appid, item.total, item.recent, item.seal)
            if isinstance(database, MemoryStore):
                database.handoff = data
            else:  # legacy disposable fixture adapter only
                with directory(database.path.parent) as parent:
                    publish(parent, _NAME, data, initial=True)
        succeeded = True
        return exchange.comparison
    finally:
        if created and (second or not succeeded):
            with database.transaction(write=True) as c:
                for kind in ORDER:
                    cancel_steam(c, 1, Scope(kind).consent, window.clock())
                c.execute("UPDATE profile_consent SET status='revoked'")
                c.execute("UPDATE app_users SET enabled=0")
