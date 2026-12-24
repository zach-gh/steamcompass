"""Official read-only Steam contracts. Live dispatch is deliberately unfulfilled."""

import asyncio
import json
import math
import time
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx2 as httpx

from steamcompass.engine_models import (
    MAX_BODY,
    MAX_ROWS,
    STEAM_FIELDS,
    Entry,
    Outcome,
    Result,
    Scope,
    bounded_json,
    iso,
)
from steamcompass.records import Game, LibraryObservation, ValidationError, integer, steamid

ORIGIN = "https://api.steampowered.com"
ENDPOINTS = {
    "owned": "/IPlayerService/GetOwnedGames/v1/",
    "recent": "/IPlayerService/GetRecentlyPlayedGames/v1/",
}
REQUEST_SECONDS = 10.0


class SyntheticCredentials(Protocol):
    """Only injected test implementations exist. No file/env/CLI credential discovery."""

    def key(self) -> str | None: ...


class RedactedRequest(httpx.Request):
    def __repr__(self) -> str:
        return "<redacted Steam request>"


def retry_after(value: str | None, now: float) -> float | None:
    if value is None or len(value) > 128:
        return None
    try:
        if value.isascii() and value.isdigit():
            return float(int(value))
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            return None
        return max(0.0, date.timestamp() - now)
    except (ValueError, OverflowError, TypeError):
        return None


def normalize(body: bytes, scope: Scope, observed: float) -> Result:
    try:
        data = bounded_json(body)
        if (
            not isinstance(data, dict)
            or "response" not in data
            or not isinstance(data["response"], dict)
        ):
            raise ValidationError("missing response wrapper")
        wrapper = data["response"]
        if not wrapper:
            return Result(Outcome.AMBIGUOUS, scope, observed)
        count = wrapper.get("game_count" if scope.kind == "owned" else "total_count")
        if count is not None:
            integer(count, MAX_ROWS, minimum=0)
        rows = wrapper.get("games")
        if "games" not in wrapper and count == 0:
            rows = []
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            raise ValidationError("invalid games array")
        if not rows:
            return Result(Outcome.EMPTY if count == 0 else Outcome.AMBIGUOUS, scope, observed)
        entries = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValidationError("invalid game record")
            appid = integer(row.get("appid", 0), 2**32 - 1)
            metrics = {name: row.get(provider) for name, provider in STEAM_FIELDS.items()}
            game = Game(appid, "steam", iso(observed), row.get("name"), row.get("img_icon_url"))
            library = LibraryObservation(appid, "steam", iso(observed), "pending", **metrics)
            entries.append(Entry(game, library))
        outcome = Outcome.COMPLETE if count == len(rows) else Outcome.PARTIAL
        if scope.kind == "recent" and len(rows) > scope.recent_count:
            raise ValidationError("response exceeds requested scope")
        return Result(outcome, scope, observed, tuple(entries))
    except (ValidationError, TypeError, OverflowError):
        return Result(Outcome.INVALID, scope, observed)


def library_request(scope: Scope, steam_id: str, key: str) -> RedactedRequest:
    parameters: dict[str, Any] = {"steamid": steam_id}
    if scope.kind == "owned":
        parameters.update(include_appinfo=True, include_played_free_games=scope.include_free)
    else:
        parameters["count"] = scope.recent_count
    return RedactedRequest(
        "GET",
        ORIGIN + ENDPOINTS[scope.kind],
        params={"format": "json", "input_json": json.dumps(parameters)},
        headers={
            "x-webapi-key": key,
            "accept": "application/json",
            "accept-encoding": "identity",
        },
        extensions={"timeout": {"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 1.0}},
    )


class SteamAdapter:
    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._transport = transport
        self.clock = clock

    @property
    def synthetic(self) -> bool:
        return type(self._transport) is httpx.MockTransport

    @property
    def owner(self) -> bool:
        from steamcompass.owner_https import OwnerHTTPS, reviewed_policy

        return type(self._transport) is OwnerHTTPS and reviewed_policy() is not None

    def fetch(
        self,
        scope: Scope,
        steam_id: str,
        credentials: SyntheticCredentials,
        *,
        budget_seconds: float = REQUEST_SECONDS,
    ) -> Result:
        now = self.clock()
        if not (self.synthetic or self.owner):
            return Result(Outcome.DISABLED, scope, now)
        if scope.kind not in ENDPOINTS:
            return Result(Outcome.UNSUPPORTED, scope, now)
        try:
            if (
                type(budget_seconds) not in (int, float)
                or not math.isfinite(budget_seconds)
                or budget_seconds <= 0
            ):
                return Result(Outcome.INVALID, scope, now)
            steamid(steam_id)
            key = credentials.key()
            if not isinstance(key, str) or not key or len(key) > 128 or not key.isascii():
                return Result(Outcome.UNCONFIGURED, scope, now)
            return asyncio.run(
                self._request(scope, steam_id, key, min(REQUEST_SECONDS, budget_seconds))
            )
        except ValidationError:
            return Result(Outcome.INVALID, scope, self.clock())
        except Exception:
            # No transport exception/request/response or credential source error escapes.
            return Result(Outcome.UNKNOWN, scope, self.clock())

    async def _request(self, scope: Scope, steam_id: str, key: str, budget: float) -> Result:
        request = library_request(scope, steam_id, key)
        response = None
        start = self.clock()
        try:
            async with asyncio.timeout(budget):
                assert self._transport is not None
                response = await self._transport.handle_async_request(request)
                now = self.clock()
                status = response.status_code
                if status in (401, 403):
                    return Result(Outcome.DENIED, scope, now)
                if status == 429:
                    return Result(
                        Outcome.RATE_LIMITED,
                        scope,
                        now,
                        retry_after=retry_after(response.headers.get("retry-after"), now),
                    )
                if status == 503:
                    return Result(
                        Outcome.TRANSIENT,
                        scope,
                        now,
                        retry_after=retry_after(response.headers.get("retry-after"), now),
                    )
                if now - start >= budget:
                    return Result(Outcome.TIMEOUT, scope, now)
                if status in (408, 500, 502, 504):
                    return Result(Outcome.TRANSIENT, scope, now)
                if status == 404:
                    return Result(Outcome.UNSUPPORTED, scope, now)
                if status != 200:  # Includes redirects: never follow them.
                    return Result(Outcome.INVALID, scope, now)
                if (
                    response.headers.get("content-type", "").split(";", 1)[0].lower()
                    != "application/json"
                ):
                    return Result(Outcome.INVALID, scope, now)
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    return Result(Outcome.INVALID, scope, now)
                length = response.headers.get("content-length")
                if length is not None and (
                    len(length) > 12
                    or not length.isascii()
                    or not length.isdigit()
                    or int(length) > MAX_BODY
                ):
                    return Result(Outcome.INVALID, scope, now)
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if self.clock() - start >= budget:
                        return Result(Outcome.TIMEOUT, scope, self.clock())
                    if len(body) + len(chunk) > MAX_BODY:
                        return Result(Outcome.INVALID, scope, self.clock())
                    body.extend(chunk)
                if length is not None and len(body) != int(length):
                    return Result(Outcome.INVALID, scope, self.clock())
                result = normalize(bytes(body), scope, self.clock())
                return (
                    Result(Outcome.TIMEOUT, scope, self.clock())
                    if self.clock() - start >= budget
                    else result
                )
        except asyncio.CancelledError:
            return Result(Outcome.CANCELLED, scope, self.clock())
        except (TimeoutError, httpx.TimeoutException):
            return Result(Outcome.TIMEOUT, scope, self.clock())
        except httpx.DecodingError:
            return Result(Outcome.INVALID, scope, self.clock())
        except httpx.TransportError:
            return Result(Outcome.TRANSIENT, scope, self.clock())
        except Exception:
            return Result(Outcome.UNKNOWN, scope, self.clock())
        finally:
            if response is not None:
                await response.aclose()


def live_adapter() -> SteamAdapter:
    """No live-enablement capability exists; later authorization/qualification required."""
    return SteamAdapter()
