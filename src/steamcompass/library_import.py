"""Small, consented manual imports through the existing local snapshot writer."""

import hmac
import json
import secrets
import sqlite3
from typing import Any
from urllib.parse import urlencode

from steamcompass.activation import authority
from steamcompass.auth import Auth, Session
from steamcompass.imports import parse_import
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.snapshots import Snapshots


class LibraryImport:
    """Preview receipts are process-local. No files, raw drafts or sessions are stored here."""

    def __init__(self, store: Store, auth: Auth) -> None:
        self.store, self.auth = store, auth
        self._key = secrets.token_bytes(32)

    def access(self, c: sqlite3.Connection, token: str, pid: int) -> tuple[Session, str]:
        session = self.auth._session(c, token, admin=True, recent=True)
        self.store._authorize(c, Actor(session.user_id, self.store._authority), pid)
        consent = c.execute(
            "SELECT p.steamid,a.changed_at FROM steam_profiles p JOIN profile_consent a "
            "ON a.profile_id=p.id WHERE p.id=? AND a.scope='local.profile' AND a.status='granted'",
            (pid,),
        ).fetchone()
        if not consent:
            raise AccessDenied()
        revision = authority(c, session.user_id, pid, "local.profile")
        return session, json.dumps([session.token_digest, pid, *consent, revision])

    def review(self, token: str, pid: int, form: dict[str, str] | None = None) -> dict[str, Any]:
        with self.store.database.transaction() as c:
            session, binding = self.access(c, token, pid)
        page: dict[str, Any] = {"s": session, "pid": pid}
        if form is None:
            return page
        intent = form.get("intent")
        if intent not in ("preview", "commit"):
            raise ValidationError("choose preview or commit")
        body = form.get("body", "").replace("\r\n", "\n").replace("\r", "\n")
        format = form.get("format", "")
        # Reserve space for form encoding, CSRF and the confirmation receipt on resubmission.
        encoded = urlencode({"body": body.replace("\n", "\r\n")}, safe="*").replace("~", "%7E")
        if len(encoded) > 15000:
            raise ValidationError("use the local CLI for larger imports")
        now = self.auth.clock()
        if intent == "preview":
            # A rounded float product can land on the next microsecond.
            # Floor the exact ratio so the receipt cannot be dated in the future.
            numerator, denominator = now.as_integer_ratio()
            stamp = str(numerator * 1_000_000 // denominator)
        else:
            stamp = form.get("stamp", "")
        if not stamp.isascii() or not stamp.isdecimal() or len(stamp) > 18:
            raise ValidationError("invalid preview timestamp")
        observed = int(stamp) / 1000000
        if not 0 <= now - observed < 600:
            raise ValidationError("expired preview")
        payload = json.dumps([binding, stamp, format, body]).encode()
        receipt = hmac.digest(self._key, payload, "sha256").hex()
        if intent == "commit" and not secrets.compare_digest(
            receipt.encode(), form.get("receipt", "").encode()
        ):
            raise ValidationError("preview changed")
        result = parse_import(body.encode(), format, observed)
        if len(result.entries) > 100:
            raise ValidationError("preview limit exceeded")
        for entry in result.entries:
            try:
                (entry.game.name or "").encode()
                (entry.game.icon_reference or "").encode()
            except UnicodeError:
                raise ValidationError("invalid text in library import") from None
        if intent == "preview":
            return dict(page, result=result, body=body, format=format, stamp=stamp, receipt=receipt)
        if not result.entries or form.get("confirm") != "yes":
            raise ValidationError("confirm a nonempty preview")

        def guard(c: sqlite3.Connection) -> None:
            # Recheck identity, consent and session inside the exact snapshot transaction.
            _, current = self.access(c, token, pid)
            if current != binding or not 0 <= self.auth.clock() - observed < 600:
                raise AccessDenied()

        outcome = Snapshots(self.store).apply(
            Actor(session.user_id, self.store._authority), pid, result, guard=guard
        )
        return dict(page, outcome=outcome.value, count=len(result.entries))
