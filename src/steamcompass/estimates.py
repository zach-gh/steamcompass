"""Conditional IGDB mock contract; no live transport, account, token or secret discovery."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx2 as httpx

from steamcompass.credentials import Secret, synthetic
from steamcompass.engine_models import bounded_json
from steamcompass.enrichment import moment
from steamcompass.records import ValidationError, integer
from steamcompass.repository import Store
from steamcompass.steam import RedactedRequest, retry_after


@dataclass(frozen=True)
class Estimate:
    appid: int
    game_id: int
    source_id: int
    quick_seconds: int | None
    normal_seconds: int | None
    full_seconds: int | None
    samples: int
    observed: float
    retrieved: float

    def __post_init__(self) -> None:
        integer(self.appid, 2**32 - 1)
        integer(self.game_id)
        integer(self.source_id)
        integer(self.samples, 100000000)
        moment(self.observed)
        moment(self.retrieved)
        if self.observed > self.retrieved:
            raise ValidationError("future completion observation")
        for value in (self.quick_seconds, self.normal_seconds, self.full_seconds):
            if value is not None:
                integer(value, 36000000)


@dataclass(frozen=True)
class Reply:
    state: str
    estimate: Estimate | None = None
    retry: float = 0


class IGDB:
    def __init__(
        self,
        transport: httpx.MockTransport | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.transport, self.clock = transport, clock
        self._token: Secret | None = None
        self._expires = 0.0
        self._client_stamp: tuple[str, str] | None = None

    def __repr__(self) -> str:
        return "IGDB(mock-only, credentials=redacted)"

    def fetch(self, appid: int, client_id: Secret, client_secret: Secret) -> Reply:
        if type(self.transport) is not httpx.MockTransport:
            return Reply("disabled")
        try:
            integer(appid, 2**32 - 1)
            synthetic(client_id.value)
            synthetic(client_secret.value)
            return asyncio.run(self._fetch(appid, client_id, client_secret))
        except (ValidationError, KeyError, TypeError, ValueError):
            return Reply("invalid")
        except Exception:
            return Reply("unavailable")

    async def _request(self, endpoint: str, body: str | dict[str, str], client_id: Secret) -> Any:
        now = self.clock()
        headers = {"accept": "application/json", "accept-encoding": "identity"}
        args: dict[str, Any] = {}
        if endpoint == "token":
            url = "https://id.twitch.tv/oauth2/token"
            args["data"] = body  # Form body; never a secret-bearing URL.
        else:
            url = "https://api.igdb.com/v4/" + endpoint
            if endpoint not in ("external_game_sources", "external_games", "game_time_to_beats"):
                raise ValidationError("unsupported estimate endpoint")
            if self._token is None:
                raise ValidationError("missing mock token")
            headers.update(
                {"Client-ID": client_id.value, "Authorization": "Bearer " + self._token.value}
            )
            args["content"] = body
        request = RedactedRequest(
            "POST",
            url,
            headers=headers,
            **args,
            extensions={"timeout": {"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 1.0}},
        )
        response = None
        try:
            async with asyncio.timeout(10):
                assert self.transport is not None
                response = await self.transport.handle_async_request(request)
                if response.status_code in (401, 403):
                    self._token = None
                    return Reply("denied")
                if response.status_code in (429, 503):
                    return Reply(
                        "rate_limited",
                        retry=retry_after(response.headers.get("retry-after"), self.clock()) or 60,
                    )
                if response.status_code != 200:
                    return Reply("unavailable")
                if (
                    response.headers.get("content-type", "").split(";")[0] != "application/json"
                    or response.headers.get("content-encoding", "identity") != "identity"
                ):
                    return Reply("invalid")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > 1024 * 1024:
                        return Reply("invalid")
                    data.extend(chunk)
                if self.clock() - now >= 10:
                    return Reply("timeout")
                return bounded_json(bytes(data))
        except (TimeoutError, httpx.TimeoutException):
            return Reply("timeout")
        finally:
            if response is not None:
                await response.aclose()

    async def _fetch(self, aid: int, cid: Secret, secret: Secret) -> Reply:
        current = (cid.value, secret.value)
        if self._client_stamp != current:
            self._token = None
        if self._token is None or self._expires <= self.clock() + 30:
            token = await self._request(
                "token",
                {
                    "client_id": cid.value,
                    "client_secret": secret.value,
                    "grant_type": "client_credentials",
                },
                cid,
            )
            if isinstance(token, Reply):
                return token
            value = token["access_token"]
            synthetic(value)
            if token["token_type"].lower() != "bearer":
                raise ValidationError("invalid token type")
            expires = integer(token["expires_in"], 90 * 86400)
            self._token, self._expires, self._client_stamp = (
                Secret(value),
                self.clock() + expires,
                current,
            )
        sources = await self._request(
            "external_game_sources", 'fields id,name; where name="Steam"; limit 10;', cid
        )
        if isinstance(sources, Reply):
            return sources
        if not isinstance(sources, list) or len(sources) != 1 or sources[0].get("name") != "Steam":
            return Reply("ambiguous_mapping")
        sid = integer(sources[0]["id"])
        external = await self._request(
            "external_games",
            "fields uid,game,external_game_source; "
            f'where external_game_source={sid} & uid="{aid}"; limit 10;',
            cid,
        )
        if isinstance(external, Reply):
            return external
        if not isinstance(external, list) or len(external) != 1:
            return Reply("ambiguous_mapping" if external else "not_found")
        row = external[0]
        if (
            type(row.get("external_game_source")) is not int
            or row.get("external_game_source") != sid
            or type(row.get("uid")) is not str
            or row["uid"] != str(aid)
        ):
            return Reply("ambiguous_mapping")
        gid = integer(row["game"])
        observations = await self._request(
            "game_time_to_beats",
            "fields game_id,hastily,normally,completely,count,updated_at; "
            f"where game_id={gid}; limit 10;",
            cid,
        )
        if isinstance(observations, Reply):
            return observations
        if not isinstance(observations, list) or len(observations) != 1:
            return Reply("unknown")
        row = observations[0]
        if (
            type(row.get("game_id")) is not int
            or row.get("game_id") != gid
            or type(row.get("count")) is not int
            or row["count"] <= 0
        ):
            return Reply("unknown")
        durations = []
        for k in ("hastily", "normally", "completely"):
            value = row.get(k)
            if value is not None:
                integer(value, 36000000, minimum=0)
            durations.append(value or None)
        if not any(durations):
            return Reply("unknown")
        return Reply(
            "available",
            Estimate(
                aid,
                gid,
                sid,
                durations[0],
                durations[1],
                durations[2],
                row["count"],
                row["updated_at"],
                self.clock(),
            ),
        )


def put_synthetic(store: Store, e: Estimate) -> None:
    """Trusted synthetic shared-data primitive. No provider job/activation path is installed."""
    with store.database.transaction(write=True) as c:
        prior = c.execute("SELECT * FROM completion_estimates WHERE appid=?", (e.appid,)).fetchone()
        if prior and (prior["game_id"] != e.game_id or prior["source_id"] != e.source_id):
            raise ValidationError("completion mapping conflict requires review")
        if prior and prior["observed"] > e.observed:
            return
        if prior and prior["observed"] == e.observed:
            fields = ("quick_seconds", "normal_seconds", "full_seconds", "samples")
            if any(prior[k] != getattr(e, k) for k in fields):
                raise ValidationError("equal-time completion observation conflict")
            c.execute(
                "UPDATE completion_estimates SET retrieved=max(retrieved,?) WHERE appid=?",
                (e.retrieved, e.appid),
            )
            return
        c.execute(
            "INSERT INTO completion_estimates "
            "VALUES(?,?,?,?,?,?,?,?,?,'synthetic-igdb','exact-external-id') ON "
            "CONFLICT(appid) DO UPDATE SET quick_seconds=excluded.quick_seconds"
            ",normal_seconds=excluded.normal_seconds,full_seconds=excluded.full"
            "_seconds,samples=excluded.samples,observed=excluded.observed,retri"
            "eved=excluded.retrieved",
            (
                e.appid,
                e.game_id,
                e.source_id,
                e.quick_seconds,
                e.normal_seconds,
                e.full_seconds,
                e.samples,
                e.observed,
                e.retrieved,
            ),
        )
