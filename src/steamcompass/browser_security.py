"""Strict loopback origin, bounded requests and browser response protections."""

import ipaddress
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from starlette.responses import PlainTextResponse

from steamcompass.config import Settings

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; object-src "
    "'none'; base-uri 'none'; form-action 'self'"
)


async def protect(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
    *,
    port: int,
    settings: Settings | None = None,
) -> Response:
    production = settings is not None and settings.runtime_mode == "production"
    native = production and settings is not None and settings.native_tls_directory is not None
    origin = f"http://{request.headers.get('host', '')}"
    forwarding = {"forwarded", "x-forwarded-host", "x-forwarded-proto", "x-forwarded-for"}
    if (
        production
        and not native
        and request.method == "GET"
        and request.scope["path"] == "/health"
        and request.client is not None
        and request.client.host == "127.0.0.1"
        and request.headers.getlist("host") == [f"127.0.0.1:{port}"]
        and not any(h in request.headers for h in forwarding)
    ):
        # Container-local liveness only: no database, setup, user or provider state.
        return secured(PlainTextResponse("ok"))
    if native:
        assert settings is not None and settings.canonical_origin is not None
        origin = settings.canonical_origin
        if (
            request.client is None
            or request.client.host != "127.0.0.1"
            or request.scope["scheme"] != "https"
            or any(
                k.startswith("x-forwarded-")
                or k
                in {
                    "forwarded",
                    "remote-user",
                    "x-remote-user",
                    "x-auth-request-user",
                    "x-authenticated-user",
                    "x-real-ip",
                }
                for k in request.headers
            )
        ):
            return secured(PlainTextResponse("Invalid local TLS request", 400))
    elif production:
        assert settings is not None and settings.canonical_origin is not None
        origin = settings.canonical_origin
        expected = {
            "x-forwarded-host": origin.removeprefix("https://"),
            "x-forwarded-proto": "https",
        }
        try:
            address = request.headers.getlist("x-forwarded-for")
            if len(address) != 1 or str(ipaddress.ip_address(address[0])) != address[0]:
                raise ValueError
            valid_peer = (
                request.client is not None and request.client.host == settings.trusted_proxy
            )
            if (
                not valid_peer
                or request.scope["scheme"] != "http"
                or request.headers.get("host") != expected["x-forwarded-host"]
                or "forwarded" in request.headers
                or any(request.headers.getlist(k) != [v] for k, v in expected.items())
                or any(
                    k.startswith("x-forwarded-") and k not in expected and k != "x-forwarded-for"
                    for k in request.headers
                )
                or any(
                    k in request.headers
                    for k in (
                        "remote-user",
                        "x-remote-user",
                        "x-auth-request-user",
                        "x-forwarded-user",
                        "x-authenticated-user",
                        "x-real-ip",
                    )
                )
            ):
                raise ValueError
        except ValueError:
            return secured(PlainTextResponse("Invalid proxy contract", 400))
        # Validate the immediate peer before changing the externally visible URL. Uvicorn's
        # own proxy-header middleware stays disabled. The client is not an identity input.
        request.scope["scheme"] = "https"
        request.scope["client"] = (address[0], 0)
    authority = request.headers.get("host", "")
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        allowed |= {"127.0.0.1", "localhost"}
    # Health retains the original minimal host contract; ordinary web uses exact port.
    valid = authority in allowed or (
        request.url.path == "/health" and authority in {"127.0.0.1", "localhost"}
    )
    if production:
        valid = authority == origin.removeprefix("https://")
    # Chromium suppresses Origin on ordinary POST navigation under no-referrer.
    # Accept only its explicit opaque-origin, same-origin document-navigation case;
    # session-bound CSRF remains mandatory in every form handler. Cross-site/same-site,
    # missing Origin, XHR and opaque embedded/sandboxed contexts cannot use this proof.
    navigation_origin = (
        request.method == "POST"
        and request.headers.get("origin") == "null"
        and request.headers.get("sec-fetch-site") == "same-origin"
        and request.headers.get("sec-fetch-mode") == "navigate"
        and request.headers.get("sec-fetch-dest") == "document"
    )
    metadata = {
        "sec-fetch-site": {"same-origin", "same-site", "cross-site", "none"},
        "sec-fetch-mode": {"navigate", "same-origin", "cors", "no-cors", "websocket"},
        "sec-fetch-dest": {
            "document",
            "empty",
            "iframe",
            "frame",
            "script",
            "style",
            "image",
            "font",
            "audio",
            "video",
            "track",
            "object",
            "embed",
            "manifest",
            "worker",
            "sharedworker",
            "serviceworker",
            "report",
            "audioworklet",
            "paintworklet",
            "xslt",
            "fencedframe",
            "webidentity",
        },
    }
    # Inspect all raw values before using Headers.get: proxies/ASGI must not select
    # a favorable first value from duplicated or comma-combined browser metadata.
    ambiguous = any(
        len(request.headers.getlist(key)) > 1
        or (key in request.headers and request.headers[key] not in values)
        for key, values in metadata.items()
    )
    response: Response
    if (
        ambiguous
        or not valid
        or request.url.scheme != ("https" if production else "http")
        or sum(k == b"host" for k, v in request.scope["headers"]) != 1
        or sum(k == b"origin" for k, v in request.scope["headers"]) > 1
    ):
        response = PlainTextResponse("Invalid host or transport", 400)
    elif not production and any(h in request.headers for h in forwarding):
        response = PlainTextResponse("Forwarded headers are not accepted", 400)
    elif request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        response = PlainTextResponse("Same-origin access required", 403)
    elif (
        request.headers.get("origin")
        and request.headers["origin"] != origin
        and not navigation_origin
    ):
        response = PlainTextResponse("Same-origin access required", 403)
    elif request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path != "/health":
        if request.headers.get("origin") != origin and not navigation_origin:
            response = PlainTextResponse("Same-origin access required", 403)
        elif (
            request.headers.get("content-type", "").split(";")[0]
            != "application/x-www-form-urlencoded"
        ):
            response = PlainTextResponse("Form required", 415)
        else:
            try:
                length = request.headers.get("content-length")
                if length is not None and (
                    not length.isascii() or not length.isdecimal() or int(length) > 16384
                ):
                    return secured(PlainTextResponse("Request too large", 413))
                body = bytearray()
                async for part in request.stream():
                    body.extend(part)
                    if len(body) > 16384:
                        return secured(PlainTextResponse("Request too large", 413))
                request._body = bytes(body)
                response = await call_next(request)
            except (ValueError, UnicodeError):
                response = PlainTextResponse("Invalid request", 400)
    else:
        response = await call_next(request)
    if response.status_code == 303 and request.headers.get("hx-request") == "true":
        response.headers["HX-Redirect"] = response.headers["location"]
        del response.headers["location"]
        response.status_code = 200
    if production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return secured(response)


def secured(response: Response) -> Response:
    response.headers.update(
        {
            "Content-Security-Policy": CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    return response
