"""TLS transport construction behind an unfulfilled, non-configurable live gate."""

from collections.abc import AsyncIterator

import httpx2 as httpx

from steamcompass.records import ValidationError


def _live_authorized() -> bool:
    # No environment, setting, credential or CLI switch can fulfill this gate in 1C.
    return False


class _ClosingStream(httpx.AsyncByteStream):
    def __init__(self, response: httpx.Response, transport: httpx.AsyncHTTPTransport) -> None:
        self.response = response
        self.transport = transport

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self.response.aiter_raw():
            yield chunk

    async def aclose(self) -> None:
        try:
            await self.response.aclose()
        finally:
            await self.transport.aclose()


class GatedHTTPTransport(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not _live_authorized():
            raise ValidationError("live provider dispatch is not authorized")
        if (
            request.method != "GET"
            or request.url.scheme != "https"
            or request.url.host != "api.steampowered.com"
            or request.url.port not in (None, 443)
            or request.url.path
            not in (
                "/IPlayerService/GetOwnedGames/v1/",
                "/IPlayerService/GetRecentlyPlayedGames/v1/",
            )
        ):
            raise ValidationError("unsupported provider destination")
        transport = httpx.AsyncHTTPTransport(
            verify=True,
            trust_env=False,
            retries=0,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
        )
        try:
            response = await transport.handle_async_request(request)
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                stream=_ClosingStream(response, transport),
            )
        except BaseException:
            await transport.aclose()
            raise
