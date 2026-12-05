"""Standalone S-1/R-1 finite engine. Explicit injected mock transport only at this checkpoint.

No CLI/network/credential discovery or application activation. Future actual dispatch
requires independent exact-tree/private-authorization review and a separately reviewed
transport adapter; there is no flag that opens it here.
"""

import getpass
import hashlib
import json
import math
import os
import sys
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2 as httpx

from steamcompass.credentials import directory, regular
from steamcompass.engine_models import MAX_BODY, Outcome, Scope, bounded_json
from steamcompass.enrichment_provider import review_summary
from steamcompass.records import steamid
from steamcompass.steam import ENDPOINTS, ORIGIN, RedactedRequest, normalize

REVIEW_PATH = "/IUserReviewsService/GetAppReviews/v1/"
REVIEW_SCOPE = dict(
    languages=["all"],
    review_type=0,
    purchase_type=0,
    num_per_page=1,
    filter_offtopic_activity=True,
    filter=0,
    display_language="english",
)


class Stop(Exception):
    def __init__(self) -> None:
        super().__init__("Finite qualification stopped; retain the consumed private ledger")


def protected_key() -> str:
    """Future reviewed operator entry; never argv/env/config or fallback echoed input."""
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Stop()
    return getpass.getpass("Approved finite Steam key (hidden): ")


def code_identity() -> str:
    root = Path(__file__).resolve().parents[1]
    files = [
        Path(__file__),
        *(
            root / "src/steamcompass" / name
            for name in (
                "steam.py",
                "engine_models.py",
                "enrichment_provider.py",
                "enrichment.py",
                "records.py",
                "credentials.py",
            )
        ),
    ]
    return hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()


@dataclass(frozen=True, repr=False)
class Authorization:
    purpose: str
    expires: float
    code: str
    consent: str
    identity: str = field(default="", repr=False)
    include_free: bool = False
    scope_confirmed: bool = False

    def validate(self, now: float) -> None:
        if (
            self.purpose not in ("S-1", "R-1")
            or self.code != code_identity()
            or type(self.expires) not in (int, float)
            or not math.isfinite(self.expires)
            or not now < self.expires <= now + 86400
            or self.consent != "owner-confirmed-finite-exercise"
            or type(self.include_free) is not bool
            or self.scope_confirmed is not True
        ):
            raise Stop()
        if self.purpose == "S-1":
            steamid(self.identity)
        elif self.identity or self.include_free:
            raise Stop()


def run(
    authorization: Authorization,
    ledger: Path,
    transport: httpx.MockTransport,
    *,
    key: str = "",
    clock=time.time,
) -> dict[str, Any]:
    # Check before key use, ledger creation, or client construction. Actual stays closed.
    if type(transport) is not httpx.MockTransport:
        raise Stop()
    authorization.validate(clock())
    if authorization.purpose == "S-1":
        if not key or len(key) > 512 or not key.isascii() or any(ord(c) < 33 for c in key):
            raise Stop()
    elif key:
        raise Stop()
    fd = -1
    report: dict[str, Any] = {
        "purpose": authorization.purpose,
        "synthetic": True,
        "limit": 2,
        "attempts": [],
        "state": "consumed",
    }
    try:
        with directory(ledger.parent) as parent:
            fd = os.open(
                ledger.name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent,
            )
            regular(fd)
            os.fsync(parent)

            def record(item):
                encoded = (json.dumps(item, sort_keys=True) + "\n").encode()
                while encoded:
                    encoded = encoded[os.write(fd, encoded) :]
                os.fsync(fd)

            # O_EXCL permanently consumes the complete authorization before dispatch.
            record(
                {
                    "purpose": authorization.purpose,
                    "code": authorization.code,
                    "state": "consumed",
                    "limit": 2,
                    "synthetic": True,
                }
            )
            started = time.monotonic()
            with httpx.Client(
                transport=transport, trust_env=False, timeout=10, follow_redirects=False
            ) as client:
                for index in range(2):
                    authorization.validate(clock())
                    if time.monotonic() - started >= 30:
                        raise Stop()
                    if authorization.purpose == "S-1":
                        scope = Scope(
                            "owned" if index == 0 else "recent", authorization.include_free, 100
                        )
                        params = {"key": key, "steamid": authorization.identity, "format": "json"}
                        if index == 0:
                            params.update(
                                include_appinfo="true",
                                include_played_free_games=str(authorization.include_free).lower(),
                            )
                        else:
                            params.update(count="100")
                        url = ORIGIN + ENDPOINTS[scope.kind]
                        max_body = MAX_BODY
                        public_scope = scope.key
                    else:
                        appid = (620, 440)[index]
                        url = ORIGIN + REVIEW_PATH
                        params = {
                            "input_json": json.dumps(
                                {"appid": appid, **REVIEW_SCOPE}, separators=(",", ":")
                            )
                        }
                        max_body = 2 * 1024**2
                        public_scope = "aggregate:" + str(appid)
                    row = {"number": index + 1, "scope": public_scope, "state": "dispatch_intent"}
                    record(row)
                    report["attempts"].append(row)
                    request = RedactedRequest(
                        "GET",
                        url,
                        params=params,
                        headers={"accept": "application/json", "accept-encoding": "identity"},
                    )
                    tick = time.monotonic()
                    with closing(client.send(request, stream=True)) as response:
                        if (
                            response.status_code != 200
                            or str(response.url).split("?")[0] != url
                            or response.headers.get("content-encoding", "identity") != "identity"
                            or response.headers.get("content-type", "").split(";")[0]
                            != "application/json"
                        ):
                            raise Stop()
                        body = bytearray()
                        for chunk in response.iter_bytes():
                            if (
                                len(body) + len(chunk) > max_body
                                or time.monotonic() - tick > 10
                                or time.monotonic() - started > 30
                            ):
                                raise Stop()
                            body.extend(chunk)
                        if authorization.purpose == "S-1":
                            result = normalize(bytes(body), scope, clock())
                            # Do not publish identity, titles, AppIDs, counts or response digests.
                            row["outcome"] = result.outcome.value
                            if result.outcome not in (Outcome.COMPLETE, Outcome.EMPTY):
                                record(row)
                                raise Stop()
                        else:
                            summary = review_summary(appid, bounded_json(bytes(body)), clock())
                            row["aggregate"] = dict(summary.fields)
                            row["observed"] = clock()
                            row["freshness"] = "anonymous response may be cached up to 600 seconds"
                        body.clear()  # no response/individual review persistence
                    authorization.validate(clock())
                    row["state"] = "complete"
                    record(row)
            report["state"] = "complete"
            record({"state": "complete"})
            return report
    except BaseException:
        if fd >= 0:
            try:
                os.write(fd, b'{"state":"stopped"}\n')
                os.fsync(fd)
            except OSError:
                pass
        raise Stop() from None
    finally:
        if fd >= 0:
            os.close(fd)


if __name__ == "__main__":
    raise SystemExit(
        "Preparation-only engine; run its injected synthetic pytest preflight. "
        "Actual dispatch is closed."
    )
