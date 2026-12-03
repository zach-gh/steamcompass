"""Optional mock-only ntfy delivery. Fixed generic payload and exact pinned destinations.

No real resolver/HTTP transport is constructed here. A future qualified live transport
must connect to the validated IP while preserving the approved hostname for TLS/SNI;
validating DNS then allowing an ordinary client to resolve again is prohibited.
"""

import asyncio
import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx2 as httpx

from steamcompass.credentials import Secret, synthetic
from steamcompass.records import ValidationError
from steamcompass.steam import retry_after

PAYLOAD = b"A new SteamCompass alert is available"


@dataclass(frozen=True, repr=False)
class Destination:
    url: str = field(repr=False)
    addresses: tuple[str, ...] = field(repr=False)
    private_exception: tuple[str, ...] = field(default=(), repr=False)
    restricted: bool = False

    def __post_init__(self) -> None:
        try:
            u = urlsplit(self.url)
            if (
                u.scheme != "https"
                or not u.hostname
                or u.username is not None
                or u.password is not None
                or u.port not in (None, 443)
                or u.query
                or u.fragment
                or not self.restricted
                or not re.fullmatch(r"/[A-Za-z0-9_-]{1,64}", u.path)
                or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*[a-z0-9]", u.hostname)
                or not re.search(r"\.[a-z]{2,63}$", u.hostname)
                or not isinstance(self.addresses, tuple)
                or not 1 <= len(self.addresses) <= 8
                or len(set(self.addresses)) != len(self.addresses)
                or not isinstance(self.private_exception, tuple)
                or any(a not in self.addresses for a in self.private_exception)
            ):
                raise ValueError()
            for address in self.addresses:
                ip = ipaddress.ip_address(address)
                # Always deny metadata/link-local/loopback/unspecified/multicast/reserved,
                # including IPv4-mapped IPv6 representations. Exceptions allow only exact RFC1918.
                effective = (
                    ip.ipv4_mapped
                    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped
                    else ip
                )
                if (
                    effective.is_loopback
                    or effective.is_link_local
                    or effective.is_unspecified
                    or effective.is_multicast
                    or effective.is_reserved
                ):
                    raise ValueError()
                if not effective.is_global:
                    rfc1918 = isinstance(effective, ipaddress.IPv4Address) and any(
                        effective in ipaddress.ip_network(n)
                        for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
                    )
                    if not rfc1918 or address not in self.private_exception:
                        raise ValueError()
        except (ValueError, TypeError):
            raise ValidationError("unsafe notification destination") from None

    def __repr__(self) -> str:
        return "<protected approved notification destination>"

    def validate_dns(self, addresses: tuple[str, ...]) -> None:
        if not addresses or set(addresses) != set(self.addresses):
            raise ValidationError("notification destination DNS changed")
        # Revalidate the exact addresses on every dispatch, including persisted reloads.
        self.__post_init__()


class Request(httpx.Request):
    def __repr__(self) -> str:
        return "<redacted notification request>"


@dataclass(frozen=True)
class Delivery:
    state: str
    retry: float | None = None


class Ntfy:
    def __init__(self, transport: httpx.MockTransport | None = None) -> None:
        self.transport = transport

    @property
    def synthetic(self) -> bool:
        return type(self.transport) is httpx.MockTransport

    def send(
        self,
        destination: Destination,
        *,
        secret: Callable[[], Secret],
        resolve: Callable[[str], tuple[str, ...]],
        now: float,
    ) -> Delivery:
        if not self.synthetic:
            return Delivery("disabled")
        try:
            host = urlsplit(destination.url).hostname
            assert host is not None
            destination.validate_dns(resolve(host))
            token = secret()
            synthetic(token.value)
            request = Request(
                "POST",
                destination.url,
                content=PAYLOAD,
                headers={"authorization": "Bearer " + token.value, "content-type": "text/plain"},
                extensions={
                    "approved_connect_addresses": destination.addresses,
                    "tls_server_name": host,
                    "timeout": {"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 1.0},
                },
            )
            return asyncio.run(self._send(request, now))
        except ValidationError:
            return Delivery("destination_rejected")
        except Exception:
            return Delivery("unavailable")

    async def _send(self, request: Request, now: float) -> Delivery:
        response = None
        try:
            async with asyncio.timeout(10):
                assert self.transport is not None
                response = await self.transport.handle_async_request(request)
                if response.status_code in (401, 403):
                    return Delivery("denied")
                if response.status_code in (429, 503):
                    return Delivery(
                        "rate_limited" if response.status_code == 429 else "transient",
                        retry_after(response.headers.get("retry-after"), now),
                    )
                if 200 <= response.status_code < 300:
                    # We need no response identifiers/content for this generic delivery.
                    return Delivery("accepted")
                if response.status_code >= 500:
                    return Delivery("transient")
                return Delivery(
                    "invalid"
                )  # redirects never followed; auth stays at approved origin
        except (TimeoutError, httpx.TimeoutException, httpx.TransportError):
            return Delivery("ambiguous")  # may have been accepted before connection loss
        except Exception:
            return Delivery("unavailable")
        finally:
            if response is not None:
                await response.aclose()
