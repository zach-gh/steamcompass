"""Strict loopback origin, bounded requests and browser response protections."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from starlette.responses import PlainTextResponse

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; object-src "
    "'none'; base-uri 'none'; form-action 'self'"
)


async def protect(
    request: Request, call_next: Callable[[Request], Awaitable[Response]], *, port: int
) -> Response:
    authority = request.headers.get("host", "")
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        allowed |= {"127.0.0.1", "localhost"}
    # Health retains the original minimal host contract; ordinary web uses exact port.
    valid = authority in allowed or (
        request.url.path == "/health" and authority in {"127.0.0.1", "localhost"}
    )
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
        or request.url.scheme != "http"
        or sum(k == b"host" for k, v in request.scope["headers"]) != 1
        or sum(k == b"origin" for k, v in request.scope["headers"]) > 1
    ):
        response = PlainTextResponse("Invalid host or transport", 400)
    elif any(
        h in request.headers
        for h in ("forwarded", "x-forwarded-host", "x-forwarded-proto", "x-forwarded-for")
    ):
        response = PlainTextResponse("Forwarded headers are not accepted", 400)
    elif request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        response = PlainTextResponse("Same-origin access required", 403)
    elif (
        request.headers.get("origin")
        and request.headers["origin"] != f"http://{authority}"
        and not navigation_origin
    ):
        response = PlainTextResponse("Same-origin access required", 403)
    elif request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path != "/health":
        if request.headers.get("origin") != f"http://{authority}" and not navigation_origin:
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
