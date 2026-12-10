"""One finite direct-Steam Wishlist transport. Provider approval is closed."""

import asyncio
import hashlib
import json
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx2 as httpx

from steamcompass.credentials import CredentialError, directory, regular
from steamcompass.pricing import ITAD, MAX_BODY, ORIGIN, PATHS, Reply, mapping, prices, retailers
from steamcompass.records import ValidationError

APPIDS = (620, 440)
DISPOSABLE_STEAM_ID = "90000000000000001"
SHOP = 61
STEPS = (("shops", None), ("shop_map", None), ("lookup", 620), ("lookup", 440), ("prices", None))
ATTEMPTS = 5
WINDOW = 75.0
SPACING = 2.0
TOTAL_BODY = 10 * 1024 * 1024

# A separately reviewed release of the exact provider binding is required.
# No CLI, environment variable or config file can populate this pin.
APPROVED_PROVIDER_BINDING: str | None = None


@dataclass(frozen=True)
class PrivateBinding:
    database: Path
    device: int
    inode: int
    principal: int
    profile: int
    authority: str
    credential_stamp: str = field(repr=False)
    quota_evidence: str
    quota_remaining: int
    expires: float
    expected_uuids: tuple[str, str] | None = None

    def digest(self) -> str:
        return hashlib.sha256(
            json.dumps(asdict(self), default=str, sort_keys=True).encode()
        ).hexdigest()


class PrivateITAD:
    def __init__(self, binding: PrivateBinding, *, loopback_port: int | None = None):
        if loopback_port is None and (
            APPROVED_PROVIDER_BINDING is None
            or binding.digest() != APPROVED_PROVIDER_BINDING
            or binding.expected_uuids is None
        ):
            raise ValidationError("private ITAD provider dispatch closed")
        if (
            not binding.database.is_absolute()
            or binding.principal <= 0
            or binding.profile <= 0
            or type(binding.quota_remaining) is not int
            or binding.quota_remaining < ATTEMPTS
            or not re.fullmatch(r"[0-9a-f]{64}", binding.quota_evidence)
            or not time.time() < binding.expires <= time.time() + 86400
        ):
            raise ValidationError("private ITAD binding or quota evidence unavailable")
        if loopback_port is not None and not 1 <= loopback_port <= 65535:
            raise ValidationError("invalid loopback port")
        self.binding = binding
        self.loopback = loopback_port is not None
        self.origin = ORIGIN if not self.loopback else f"http://127.0.0.1:{loopback_port}"
        self.attempts = 0
        self.bytes = 0
        self.mappings: dict[int, str] = {}
        self.closed = False
        self.started: float | None = None
        self.next_attempt = 0.0
        self.stop_reason: str | None = None
        self._lock = threading.Lock()

    def close(self) -> None:
        self.closed = True

    def begin(self) -> None:
        if self.closed or self.started is not None or time.time() + WINDOW > self.binding.expires:
            raise ValidationError("private ITAD approval cannot cover the validation window")
        self.started = time.monotonic()

    def expired(self) -> bool:
        return time.time() >= self.binding.expires or (
            self.started is not None and time.monotonic() >= self.started + WINDOW
        )

    def _record(self, attempt: int, step: str) -> None:
        # A durable create-only ledger on the exact disposable DB root is spent
        # before dispatch. A second in-memory permit cannot replay the run.
        with directory(self.binding.database.parent) as parent:
            flags = os.O_WRONLY | os.O_NOFOLLOW
            flags |= os.O_CREAT | os.O_EXCL if attempt == 1 else os.O_APPEND
            fd = os.open("private-itad.once", flags, 0o600, dir_fd=parent)
            try:
                regular(fd)
                line = f"{attempt} {step}\n".encode()
                if os.write(fd, line) != len(line):
                    raise ValidationError("incomplete private ITAD ledger write")
                os.fsync(fd)
            finally:
                os.close(fd)
            os.fsync(parent)

    def _check_request(self, request: httpx.Request) -> tuple[str, int | None]:
        if self.attempts >= ATTEMPTS or self.closed or time.time() >= self.binding.expires:
            raise ValidationError("private ITAD budget or approval expired")
        step, appid = STEPS[self.attempts]
        method, path = PATHS[step]
        if request.method != method or str(request.url.copy_with(query=None)) != self.origin + path:
            raise ValidationError("private ITAD request outside the exact sequence")
        params = {
            "shops": {"country": "US"},
            "shop_map": {},
            "lookup": {"appid": str(appid)},
            "prices": {
                "country": "US",
                "shops": "61",
                "vouchers": "false",
                "deals": "false",
                "capacity": "0",
            },
        }[step]
        if sorted(request.url.params.multi_items()) != sorted(params.items()):
            raise ValidationError("private ITAD request parameters differ")
        if step == "prices":
            ids = json.loads(request.content)
            if len(self.mappings) != 2 or ids != sorted(self.mappings.values()):
                raise ValidationError("private ITAD request identities differ")
        elif request.content:
            raise ValidationError("unexpected private ITAD request body")
        if ("ITAD-API-Key" in request.headers) != (step in ("lookup", "prices")):
            raise ValidationError("unexpected private ITAD credential binding")
        return step, appid

    def _check_reply(self, step: str, aid: int | None, reply: Reply) -> None:
        if reply.state != "available":
            raise ValidationError("private ITAD response stopped the run")
        if step == "shops":
            candidates = [r.id for r in retailers(reply.data) if r.name.casefold() == "steam"]
            if candidates != [SHOP]:
                raise ValidationError("US discovery did not uniquely match Steam shop 61")
        elif step == "shop_map":
            if not isinstance(reply.data, list) or len(reply.data) > 1000:
                raise ValidationError("invalid private ITAD shop map")
            candidates = [
                r["id"]
                for r in reply.data
                if isinstance(r, dict)
                and isinstance(r.get("title"), str)
                and r["title"].casefold() == "steam"
            ]
            if (
                candidates != [SHOP]
                or sum(isinstance(r, dict) and r.get("id") == SHOP for r in reply.data) != 1
            ):
                raise ValidationError("shop map did not uniquely match Steam shop 61")
        elif aid is not None:
            m = mapping(aid, reply.data, reply.retrieved)
            expected = self.binding.expected_uuids
            if (
                m.state != "found"
                or m.uuid is None
                or m.uuid in self.mappings.values()
                or (expected is not None and m.uuid != expected[APPIDS.index(aid)])
            ):
                raise ValidationError("private ITAD AppID mapping mismatch")
            self.mappings[aid] = m.uuid
        else:
            ids = tuple(sorted(self.mappings.values()))
            normalized = prices(ids, reply.data, reply.retrieved)
            if {p.uuid for p in normalized} != set(ids) or any(
                o.shop != SHOP or o.retailer.casefold() != "steam" or o.voucher is not None
                for p in normalized
                for o in p.offers
            ):
                raise ValidationError("private ITAD price response scope differs")

    def _count(self, size: int) -> None:
        self.bytes += size
        if self.bytes > TOTAL_BODY:
            raise ValidationError("private ITAD aggregate response limit reached")

    def dispatch(
        self, adapter: ITAD, request: httpx.Request, check: Callable[[], None] | None
    ) -> Reply:
        """One direct transport dispatch. No redirects, retries, proxies or pooling."""
        if not self._lock.acquire(blocking=False):
            self.close()
            return Reply("private-stopped", adapter.clock())
        try:
            if check is None or self.started is None or os.environ.get("SSLKEYLOGFILE"):
                raise ValidationError("private ITAD final dispatch check unavailable")
            step, aid = self._check_request(request)
            now = time.monotonic()
            if self.started + WINDOW <= now:
                raise ValidationError("private ITAD overall deadline reached")
            # The explicit queue runner spaces requests; a premature direct
            # invocation must fail closed rather than consume a second attempt.
            if now < self.next_attempt:
                raise ValidationError("private ITAD request spacing not satisfied")
            check()
            step, aid = self._check_request(request)
            now = time.monotonic()
            remaining = min(self.started + WINDOW - now, self.binding.expires - time.time())
            if remaining <= 0:
                raise ValidationError("private ITAD overall deadline reached")
            self._record(self.attempts + 1, step)
            self.attempts += 1

            async def exchange() -> Reply:
                assert self.started is not None
                remaining_at_send = min(
                    self.started + WINDOW - time.monotonic(),
                    self.binding.expires - time.time(),
                )
                if remaining_at_send <= 0 or self.closed:
                    raise ValidationError("private ITAD deadline reached before send")
                async with asyncio.timeout(min(10.0, remaining_at_send)):
                    async with httpx.AsyncHTTPTransport(
                        trust_env=False,
                        verify=True,
                        retries=0,
                        limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
                    ) as transport:
                        if self.expired() or self.closed:
                            raise ValidationError("private ITAD deadline reached before send")
                        return await adapter._send(
                            request,
                            transport=transport,
                            count_bytes=self._count,
                            max_body=min(MAX_BODY, TOTAL_BODY - self.bytes),
                        )

            reply = asyncio.run(exchange())
            self.next_attempt = time.monotonic() + SPACING
            self._check_reply(step, aid, reply)
            if time.monotonic() >= self.started + WINDOW or self.closed:
                raise ValidationError("private ITAD run closed")
            return reply
        except ValidationError as exc:
            self.stop_reason = str(exc)
            self.close()
            return Reply("private-stopped", adapter.clock())
        except (OSError, TimeoutError, ValueError, TypeError, CredentialError):
            self.stop_reason = "private ITAD transport, ledger, response or deadline rejected"
            self.close()
            return Reply("private-stopped", adapter.clock())
        finally:
            self._lock.release()
