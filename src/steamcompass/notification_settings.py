"""Protected staged synthetic destination, separate from enabled delivery and provider tokens."""

import hashlib
import json
import os
from dataclasses import asdict
from typing import Any
from urllib.parse import urlsplit

from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, Vault, directory, publish, read_file
from steamcompass.engine_models import bounded_json
from steamcompass.ntfy import Destination
from steamcompass.records import ValidationError, integer
from steamcompass.repository import Store


class NotificationSettings:
    def __init__(self, store: Store, auth: Auth, vault: Vault) -> None:
        self.store, self.auth, self.vault = store, auth, vault

    def stage(
        self, token: str, csrf: str, destination: Destination, expected_revision: int
    ) -> None:
        integer(expected_revision, 2**31 - 1, minimum=0)
        if type(destination) is not Destination or destination.restricted is not True:
            raise ValidationError("restricted synthetic destination required")
        host = urlsplit(destination.url).hostname or ""
        if not host.endswith(".example"):
            raise ValidationError("invented .example destination required; actual entry closed")
        body = json.dumps(asdict(destination), sort_keys=True).encode()
        digest = hashlib.sha256(body).hexdigest()
        name = "notification-" + digest + ".json"
        with self.store.database.transaction(write=True) as c:
            session = self.auth._session(c, token, admin=True, recent=True)
            self.auth.check_csrf(csrf, csrf, session)
            prior = c.execute("SELECT revision FROM notification_destination WHERE id=1").fetchone()
            if (prior[0] if prior else 0) != expected_revision:
                raise ValidationError("notification destination changed")
            # Immutable protected generations precede the database pointer commit. An orphan
            # after interruption is safe; never overwrite the only referenced usable generation.
            with directory(self.vault.path) as parent:
                files = [n for n in os.listdir(parent) if n.startswith("notification-")]
                if name in files:
                    if read_file(parent, name) != body:
                        raise CredentialError("protected destination content mismatch")
                else:
                    if len(files) >= 32:
                        raise CredentialError("destination generation capacity reached")
                    publish(parent, name, body, initial=True)
            c.execute(
                "INSERT INTO notification_destination VALUES(1,?,?,?) ON CONFLICT(id) "
                "DO UPDATE SET digest=excluded.digest,revision=excluded.revision,"
                "changed=excluded.changed",
                (digest, expected_revision + 1, self.auth.clock()),
            )
            c.execute(
                "UPDATE notification_configuration SET enabled=0,revision=revision+1,"
                "destination_digest='disabled'"
            )
            c.execute(
                "UPDATE delivery_outbox SET state=CASE WHEN state='running' THEN 'ambiguous' "
                "ELSE 'cancelled' END,fence=fence+1,"
                "outcome='destination changed; possible prior acceptance' "
                "WHERE state IN ('pending','running')"
            )

    def load(self) -> Destination | None:
        """Trusted explicit synthetic-worker configuration read; no DNS or provider-token read."""
        with self.store.database.transaction() as c:
            row = c.execute("SELECT digest FROM notification_destination WHERE id=1").fetchone()
            if not row:
                return None
            digest = row[0]
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(ch not in "0123456789abcdef" for ch in digest)
            ):
                raise CredentialError("invalid protected destination reference")
            with directory(self.vault.path) as parent:
                body = read_file(parent, "notification-" + digest + ".json")
            if hashlib.sha256(body).hexdigest() != digest:
                raise CredentialError("protected destination content mismatch")
            raw = bounded_json(body)
            try:
                if not isinstance(raw, dict) or set(raw) != {
                    "url",
                    "addresses",
                    "private_exception",
                    "restricted",
                }:
                    raise ValueError()
                if raw["restricted"] is not True:
                    raise ValueError()
                result = Destination(
                    raw["url"],
                    tuple(raw["addresses"]),
                    tuple(raw["private_exception"]),
                    raw["restricted"],
                )
                if not (urlsplit(result.url).hostname or "").endswith(".example"):
                    raise ValueError()
                return result
            except (ValueError, TypeError, KeyError):
                raise CredentialError("invalid protected destination") from None

    def status(self, token: str) -> dict[str, Any]:
        with self.store.database.transaction() as c:
            self.auth._session(c, token, admin=True)
            row = c.execute(
                "SELECT revision,changed FROM notification_destination WHERE id=1"
            ).fetchone()
            return dict(
                configured=row is not None,
                revision=row["revision"] if row else 0,
                changed=row["changed"] if row else None,
                state="staged synthetic destination; live delivery closed"
                if row
                else "not configured; live delivery closed",
                delivery=[
                    dict(r)
                    for r in c.execute(
                        "SELECT state,count(*) AS count FROM delivery_outbox "
                        "GROUP BY state ORDER BY state"
                    )
                ],
            )
