"""Mock-only documented read contracts. No live transport or credential discovery."""

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2 as httpx

from steamcompass.engine_models import bounded_json
from steamcompass.enrichment import PublicObservation
from steamcompass.records import ValidationError, integer, steamid, text
from steamcompass.steam import RedactedRequest, retry_after

ENDPOINTS = {
    "reviews": "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/",
    "schema": "https://api.steampowered.com/ISteamUserStats/GetSchemaForGame/v2/",
    "achievements": "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/",
}
MAX_ENRICHMENT_BODY = 1024 * 1024


@dataclass(frozen=True, repr=False)
class Reply:
    state: str
    observed: float
    data: dict[str, Any] = field(default_factory=dict, repr=False)
    retry: float = 0


def review_summary(appid: int, data: Any, observed: float) -> PublicObservation:
    try:
        wrapper = data["response"]
        if "appid" in wrapper and integer(wrapper["appid"], 2**32 - 1) != appid:
            raise ValidationError("review identity mismatch")
        summary = wrapper["query_summary"]
        counts = {
            f"review_{key}": summary[f"total_{key}" if key != "total" else "total_reviews"]
            for key in ("positive", "negative", "total")
        }
        # num_reviews describes this page, never the denominator. Raw reviews are discarded.
        return PublicObservation(appid, counts, observed, source="steam.reviews")
    except (KeyError, TypeError):
        raise ValidationError("missing review summary") from None


def achievement_schema(data: Any) -> dict[str, str]:
    try:
        rows = data["game"]["availableGameStats"]["achievements"]
        if not isinstance(rows, list) or len(rows) > 5000:
            raise ValidationError("invalid achievement schema")
        definitions = {}
        for row in rows:
            name = text(row["name"], 128)
            if name in definitions:
                raise ValidationError("duplicate achievement definition")
            definitions[name] = text(row["displayName"], 256)
        return definitions
    except (KeyError, TypeError):
        raise ValidationError("unavailable achievement schema") from None


def achievement_progress(
    appid: int, data: Any, definitions: dict[str, str]
) -> dict[str, tuple[bool, int | None]]:
    try:
        wrapper = data["playerstats"]
        if wrapper.get("success") is not True or (
            wrapper.get("gameID") is not None and integer(wrapper["gameID"], 2**32 - 1) != appid
        ):
            raise ValidationError("unavailable achievement progress")
        rows = wrapper["achievements"]
        if not isinstance(rows, list) or len(rows) > 5000:
            raise ValidationError("invalid achievement progress")
        progress = {}
        for row in rows:
            name = text(row["apiname"], 128)
            if name in progress:
                raise ValidationError("duplicate achievement progress")
            unlocked = integer(row["achieved"], 1, minimum=0)
            stamp = row.get("unlocktime")
            if stamp is not None:
                integer(stamp, 253402300799, minimum=0)
                if stamp and not unlocked:
                    raise ValidationError("locked achievement has an unlock time")
            progress[name] = (bool(unlocked), stamp if stamp else None)
        if set(progress) != set(definitions):
            raise ValidationError("incomplete achievement denominator")
        return progress
    except (KeyError, TypeError):
        raise ValidationError("unavailable achievement progress") from None


class EnrichmentAdapter:
    def __init__(
        self,
        transport: httpx.MockTransport | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ):
        self.transport = transport
        self.clock = clock

    @property
    def synthetic(self) -> bool:
        return type(self.transport) is httpx.MockTransport

    def fetch(self, kind: str, appid: int, *, sid: str = "", synthetic_key: str = "") -> Reply:
        if not self.synthetic:
            return Reply("disabled", self.clock())
        if kind not in ENDPOINTS:
            return Reply("unsupported", self.clock())
        try:
            integer(appid, 2**32 - 1)
            params: dict[str, Any] = {"appid": appid}
            if kind == "reviews":
                params.update(
                    languages=["all"],
                    filter=0,
                    display_language="english",
                    review_type=0,
                    purchase_type=0,
                    num_per_page=1,
                    filter_offtopic_activity=True,
                )
                params = {"input_json": json.dumps(params, separators=(",", ":"))}
            else:
                text(synthetic_key, 128)
                params.update(l="english")
                if kind == "achievements":
                    steamid(sid)
                    params["steamid"] = sid
            reply = asyncio.run(
                self._request(kind, params, "" if kind == "reviews" else synthetic_key)
            )
            if reply.state != "available":
                return reply
            if kind == "reviews":
                if not isinstance(reply.data.get("response"), dict) or not reply.data[
                    "response"
                ].get("query_summary"):
                    return Reply("unavailable", reply.observed)
                data = dict(review_summary(appid, reply.data, reply.observed).fields)
            elif kind == "schema":
                game = reply.data.get("game")
                if not isinstance(game, dict):
                    return Reply("unsupported_or_unavailable", reply.observed)
                if "appid" in game and integer(game["appid"], 2**32 - 1) != appid:
                    raise ValidationError("achievement schema identity mismatch")
                stats = game.get("availableGameStats")
                if stats == {}:
                    # Require the second, explicit successful empty result too.
                    data = {}
                elif isinstance(stats, dict) and "achievements" in stats:
                    data = achievement_schema(reply.data)
                else:
                    return Reply("unsupported_or_unavailable", reply.observed)
            else:
                wrapper = reply.data["playerstats"]
                if wrapper.get("steamID") not in (None, sid) or (
                    wrapper.get("gameID") is not None
                    and integer(wrapper["gameID"], 2**32 - 1) != appid
                ):
                    raise ValidationError("achievement identity mismatch")
                rows = wrapper.get("achievements")
                if wrapper.get("success") is not True:
                    return Reply("private_or_unavailable", reply.observed)
                if not isinstance(rows, list) or len(rows) > 5000:
                    raise ValidationError("invalid achievement rows")
                data = {
                    "playerstats": {
                        "success": True,
                        "gameID": wrapper.get("gameID"),
                        "achievements": [
                            {k: r[k] for k in ("apiname", "achieved", "unlocktime") if k in r}
                            for r in rows
                        ],
                    }
                }
            return Reply("available", reply.observed, data)
        except ValidationError:
            return Reply("invalid", self.clock())
        except Exception:
            return Reply("unavailable", self.clock())

    async def _request(self, kind: str, params: dict[str, Any], key: str) -> Reply:
        headers = {"accept": "application/json", "accept-encoding": "identity"}
        if key:
            headers["x-webapi-key"] = key
        request = RedactedRequest(
            "GET",
            ENDPOINTS[kind],
            params=params,
            headers=headers,
            extensions={"timeout": {"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 1.0}},
        )
        response = None
        started = self.clock()
        try:
            async with asyncio.timeout(10):
                assert self.transport is not None
                response = await self.transport.handle_async_request(request)
                now = self.clock()
                if now - started >= 10:
                    return Reply("timeout", now)
                if response.status_code in (401, 403):
                    return Reply("denied", now)
                if response.status_code == 429 or 500 <= response.status_code <= 599:
                    delay = retry_after(response.headers.get("retry-after"), now)
                    return Reply(
                        "rate_limited" if response.status_code == 429 else "transient",
                        now,
                        retry=max(60.0, delay or 60.0),
                    )
                if response.status_code == 404:
                    return Reply(
                        "unsupported" if kind == "reviews" else "unsupported_or_unavailable", now
                    )
                if response.status_code != 200:
                    return Reply("unavailable", now)
                if (
                    response.headers.get("content-type", "").split(";")[0] != "application/json"
                    or response.headers.get("content-encoding", "identity") != "identity"
                ):
                    return Reply("invalid", now)
                length = response.headers.get("content-length")
                if length is not None and (
                    len(length) > 10
                    or not length.isascii()
                    or not length.isdecimal()
                    or int(length) > MAX_ENRICHMENT_BODY
                ):
                    return Reply("invalid", now)
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > MAX_ENRICHMENT_BODY:
                        return Reply("invalid", self.clock())
                    body.extend(chunk)
                if length is not None and len(body) != int(length):
                    return Reply("invalid", self.clock())
                if self.clock() - started >= 10:
                    return Reply("timeout", self.clock())
                data = bounded_json(bytes(body))
                if not isinstance(data, dict):
                    return Reply("invalid", self.clock())
                return Reply("available", self.clock(), data)
        except (TimeoutError, httpx.TimeoutException):
            return Reply("timeout", self.clock())
        except Exception:
            return Reply("invalid", self.clock())
        finally:
            if response is not None:
                await response.aclose()
