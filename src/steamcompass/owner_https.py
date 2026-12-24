"""Single-owner library transport. No approved deployment policy ships in this build."""

import asyncio
import ipaddress
import socket
import threading
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass

import httpx2 as httpx

from steamcompass.engine_models import Scope
from steamcompass.http_transport import _ClosingStream
from steamcompass.records import ValidationError

HOST = "api.steampowered.com"


@dataclass(frozen=True)
class OwnerPolicy:
    revision: str
    expires: float
    scheduled: bool = False


def reviewed_policy() -> OwnerPolicy | None:
    # Independent release gate. No environment, database, CLI or TOML override.
    return None


_resolver = threading.BoundedSemaphore(1)


async def _address() -> str:
    # asyncio.run waits for the default executor on shutdown, even on timeout.
    # Isolate one resolver. A stuck libc lookup cannot accumulate threads or
    # outlive its authority to connect (the thread only returns a literal IP).
    if not _resolver.acquire(blocking=False):
        raise ValidationError("resolver busy")
    result: Future[str] = Future()

    def lookup() -> None:
        try:
            if result.set_running_or_notify_cancel():
                try:
                    result.set_result(_resolve())
                except Exception:
                    result.set_exception(ValidationError("Steam destination unavailable"))
        finally:
            _resolver.release()

    try:
        threading.Thread(target=lookup, daemon=True).start()
    except RuntimeError:
        _resolver.release()
        raise
    return await asyncio.wrap_future(result)


def _resolve() -> str:
    answers = socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not answers or len(answers) > 32:
        raise ValidationError("Steam destination unavailable")
    addresses = []
    for family, _, _, _, address in answers:
        ip = ipaddress.ip_address(address[0])
        if (
            family not in (socket.AF_INET, socket.AF_INET6)
            or address[1] != 443
            or not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or (
                isinstance(ip, ipaddress.IPv6Address)
                and (
                    ip.ipv4_mapped
                    or ip.sixtofour
                    or ip.teredo
                    or ip.scope_id
                    or len(address) != 4
                    or address[3]
                    or ip in ipaddress.ip_network("64:ff9b::/96")
                )
            )
        ):
            raise ValidationError("Steam destination refused")
        addresses.append(str(ip))
    return addresses[0]


class OwnerHTTPS(httpx.AsyncBaseTransport):
    def __init__(self, scope: Scope, reserve: Callable[[str], None]) -> None:
        self.scope, self.reserve = scope, reserve

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        from steamcompass.steam import library_request

        if reviewed_policy() is None or self.scope not in (Scope(), Scope("recent")):
            raise ValidationError("owner dispatch closed")
        # Rebuild the wire request from the two permitted contracts, never forwarding
        # caller extensions, cookies, arbitrary headers, credentials in URLs or bodies.
        import json

        try:
            sid = json.loads(request.url.params["input_json"])["steamid"]
            key = request.headers["x-webapi-key"]
            if (
                not isinstance(sid, str)
                or not sid.isascii()
                or not sid.isdecimal()
                or len(sid) != 17
                or not 1 <= len(key) <= 128
                or not key.isalnum()
                or not key.isascii()
            ):
                raise ValueError
            wire = library_request(self.scope, sid, key)
            if (
                request.method != "GET"
                or request.url != wire.url
                or sorted(request.headers.multi_items()) != sorted(wire.headers.multi_items())
                or request.content
            ):
                raise ValueError
        except (ValueError, KeyError, TypeError, httpx.RequestNotRead):
            raise ValidationError("invalid Steam request") from None

        async with asyncio.timeout(3):
            address = await _address()
        # Literal peer, original Host and TLS name. There is no second hostname
        # resolution, environment proxy, shared connection, redirect or retry.
        wire.url = wire.url.copy_with(host=address)
        wire.extensions["sni_hostname"] = HOST
        transport = httpx.AsyncHTTPTransport(
            verify=True,
            trust_env=False,
            retries=0,
            http2=False,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
        )
        try:
            self.reserve(sid)
            response = await transport.handle_async_request(wire)
            if "transfer-encoding" in response.headers and (
                "content-length" in response.headers
                or response.headers["transfer-encoding"].lower() != "chunked"
            ):
                await response.aclose()
                raise ValidationError("invalid Steam response framing")
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                stream=_ClosingStream(response, transport),
            )
        except BaseException:
            await transport.aclose()
            raise
