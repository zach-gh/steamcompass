"""Conservative normalized ITAD contracts for US/USD pricing."""

import asyncio
import ipaddress
import json
import math
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx2 as httpx

from steamcompass.credentials import Secret, synthetic
from steamcompass.engine_models import bounded_json
from steamcompass.records import ValidationError, integer, text
from steamcompass.steam import retry_after

if TYPE_CHECKING:
    from steamcompass.private_itad import PrivateITAD

ORIGIN = "https://api.isthereanydeal.com"
PATHS = {
    "shops": ("GET", "/service/shops/v1"),
    "shop_map": ("GET", "/service/shops/map/v1"),
    "lookup": ("GET", "/games/lookup/v1"),
    "prices": ("POST", "/games/prices/v3"),
    "history_low": ("POST", "/games/historylow/v1"),
    "store_low": ("POST", "/games/storelow/v2"),
    "history": ("GET", "/games/history/v2"),
}
MAX_BODY = 2 * 1024 * 1024
FRESH_SECONDS = 4 * 3600
OBSERVED_POPULATION = "US:USD:observed-qualified-series-v1"
PRIVATE_STEAM_POPULATION = "US:USD:observed-direct-steam:61"


def gid(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 36:
        raise ValidationError("invalid ITAD identity")
    try:
        if str(UUID(value)) != value:
            raise ValueError()
        return value
    except ValueError:
        raise ValidationError("invalid ITAD identity") from None


def moment(value: Any) -> float:
    try:
        if not isinstance(value, str) or len(value) > 40:
            raise ValueError()
        d = datetime.fromisoformat(value)
        if d.tzinfo is None:
            raise ValueError()
        stamp = d.timestamp()
        if not math.isfinite(stamp) or stamp < 0:
            raise ValueError()
        return stamp
    except (ValueError, TypeError, OverflowError):
        raise ValidationError("invalid provider timestamp") from None


def safe_link(value: Any) -> str:
    text(value, 2048)
    try:
        u = urlsplit(value)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username is not None
            or u.password is not None
            or u.port not in (None, 443)
            or u.fragment
            or any(ord(c) <= 32 or ord(c) >= 127 for c in value)
            or "\\" in value
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", u.hostname)
            or not re.search(r"\.[a-z]{2,63}$", u.hostname)
            or u.hostname.endswith((".local", ".localhost", ".internal"))
        ):
            raise ValueError()
        try:
            ipaddress.ip_address(u.hostname)
        except ValueError:
            pass
        else:
            raise ValueError()
        return str(value)  # original string, including all affiliate parameters
    except ValueError:
        raise ValidationError("unsafe offer link") from None


@dataclass(frozen=True)
class Money:
    minor: int
    currency: str = "USD"

    def __post_init__(self) -> None:
        integer(self.minor, 999999999, minimum=0)
        if self.currency != "USD":
            raise ValidationError("unqualified currency")

    @classmethod
    def parse(cls, value: Any) -> "Money":
        try:
            if not isinstance(value, dict) or value["currency"] != "USD":
                raise ValueError()
            amount = value["amount"]
            # The JSON parser must preserve decimals. No binary floating monetary comparison.
            if type(amount) not in (Decimal, int):
                raise ValueError()
            decimal = Decimal(amount)
            minor = integer(value["amountInt"], 999999999, minimum=0)
            if not decimal.is_finite() or decimal < 0 or decimal * 100 != minor:
                raise ValueError()
            return cls(minor)
        except (KeyError, TypeError, ValueError, InvalidOperation):
            raise ValidationError("invalid or inconsistent USD price") from None

    def display(self) -> str:
        return f"USD {self.minor // 100}.{self.minor % 100:02d}"


@dataclass(frozen=True)
class Mapping:
    appid: int
    state: str
    uuid: str | None
    observed: float
    app_type: str | None = None
    source: str = "itad.lookup.appid.v1"


def mapping(appid: int, raw: Any, observed: float) -> Mapping:
    integer(appid, 2**32 - 1)
    if not isinstance(raw, dict) or type(raw.get("found")) is not bool:
        raise ValidationError("invalid ITAD mapping")
    if not raw["found"]:
        if raw.get("game") is not None:
            raise ValidationError("conflicting ITAD mapping")
        return Mapping(appid, "not_found", None, observed)
    try:
        game = raw["game"]
        uuid = gid(game["id"])
        kind = text(game["type"], 64)
        # Mapping establishes game identity, never comparability of every offer/edition.
        return Mapping(appid, "found" if kind == "game" else "unsupported", uuid, observed, kind)
    except (KeyError, TypeError):
        raise ValidationError("invalid ITAD mapping") from None


@dataclass(frozen=True)
class Retailer:
    id: int
    name: str
    country: str
    classification: str = "provider-listed"
    evidence: str | None = None


def retailers(raw: Any, country: str = "US") -> tuple[Retailer, ...]:
    if country != "US" or not isinstance(raw, list) or len(raw) > 500:
        raise ValidationError("invalid retailer discovery")
    result = []
    seen = set()
    for r in raw:
        try:
            rid = integer(r["id"], 2**31 - 1)
            if rid in seen:
                raise ValidationError("duplicate retailer identity")
            seen.add(rid)
            integer(r["deals"], minimum=0)
            integer(r["games"], minimum=0)
            if r["update"] is not None:
                moment(r["update"])
            result.append(Retailer(rid, text(r["title"], 128), country))
        except (KeyError, TypeError):
            raise ValidationError("invalid retailer discovery") from None
    return tuple(result)


@dataclass(frozen=True)
class Offer:
    uuid: str
    shop: int
    retailer: str
    price: Money
    regular: Money
    discount: int
    observed: float
    retrieved: float
    expiry: float | None
    url: str
    drm: tuple[str, ...]
    voucher: str | None
    country: str = "US"
    edition: str = "unknown"
    activation: str = "unknown"
    eligible_retailer: bool = False
    evidence: str | None = None

    def __post_init__(self) -> None:
        gid(self.uuid)
        integer(self.shop, 2**31 - 1)
        text(self.retailer, 128)
        integer(self.discount, 100, minimum=0)
        if not isinstance(self.price, Money) or not isinstance(self.regular, Money):
            raise ValidationError("invalid offer money")
        if (
            self.price.minor > self.regular.minor
            or not re.fullmatch("[A-Z]{2}", self.country)
            or not isinstance(self.drm, tuple)
            or len(self.drm) > 32
            or type(self.eligible_retailer) is not bool
            or self.edition not in ("unknown", "base-game", "deluxe", "dlc", "upgrade", "bundle")
            or self.activation not in ("unknown", "direct-steam", "steam-key", "drm-free")
        ):
            raise ValidationError("invalid offer scope")
        for value in (self.observed, self.retrieved):
            if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
                raise ValidationError("invalid offer time")
        if self.observed > self.retrieved or (
            self.expiry is not None
            and (type(self.expiry) not in (float, int) or not math.isfinite(self.expiry))
        ):
            raise ValidationError("invalid offer time")
        for drm_name in self.drm:
            text(drm_name, 128)
        if self.voucher is not None:
            text(self.voucher, 128)
        if self.evidence is not None:
            text(self.evidence, 256)
        safe_link(self.url)

    def qualification_issues(self, now: float, *, vouchers: bool = False) -> tuple[str, ...]:
        """Explain the same conditions used by strict price and alert evaluation."""
        issues = []
        if self.country != "US" or self.price.currency != "USD":
            issues.append("Region or currency outside the tracked scope")
        if not self.eligible_retailer:
            issues.append("Retailer eligibility unverified")
        if self.edition != "base-game":
            issues.append(
                "Edition unverified"
                if self.edition == "unknown"
                else "Edition differs from the tracked base game"
            )
        if self.activation not in ("direct-steam", "steam-key"):
            issues.append("Steam activation unverified")
        if self.evidence is None:
            issues.append("Qualifying offer evidence missing")
        if not (
            0 <= now - self.observed <= FRESH_SECONDS and 0 <= now - self.retrieved <= FRESH_SECONDS
        ):
            issues.append("Price observation or retrieval is outside the freshness window")
        if self.expiry is not None and self.expiry <= now:
            issues.append("Offer expired")
        if self.voucher is not None and not vouchers:
            issues.append("Voucher required")
        return tuple(issues)

    def qualifies(self, now: float, *, vouchers: bool = False) -> bool:
        return not self.qualification_issues(now, vouchers=vouchers)


def offer(uuid: str, row: Any, retrieved: float) -> Offer:
    try:
        price, regular = Money.parse(row["price"]), Money.parse(row["regular"])
        cut = integer(row["cut"], 100, minimum=0)
        observed = moment(row["timestamp"])
        expiry = moment(row["expiry"]) if row["expiry"] is not None else None
        if (
            price.minor > regular.minor
            or observed > retrieved
            or (expiry is not None and expiry < observed)
        ):
            raise ValueError()
        # Provider cut is retained; avoid reconstructing rounded discounts as independent facts.
        if row["voucher"] is not None:
            text(row["voucher"], 128)
        if row["storeLow"] is not None:
            Money.parse(row["storeLow"])  # broad retailer low, never strict activation evidence
        if row["flag"] not in (None, "H", "N", "S"):
            raise ValueError()
        drm = row["drm"]
        platforms = row["platforms"]
        if (
            not isinstance(drm, list)
            or len(drm) > 32
            or not isinstance(platforms, list)
            or len(platforms) > 32
        ):
            raise ValueError()
        for r in [*drm, *platforms]:
            integer(r["id"], 2**31 - 1)
            text(r["name"], 128)
        return Offer(
            gid(uuid),
            integer(row["shop"]["id"], 2**31 - 1),
            text(row["shop"]["name"], 128),
            price,
            regular,
            cut,
            observed,
            retrieved,
            expiry,
            safe_link(row["url"]),
            tuple(r["name"] for r in drm),
            row["voucher"],
        )
    except (KeyError, TypeError, ValueError):
        raise ValidationError("invalid current offer") from None


@dataclass(frozen=True)
class Prices:
    uuid: str
    offers: tuple[Offer, ...]
    all_low: Money | None
    year_low: Money | None
    quarter_low: Money | None
    # These provider lows lack edition/activation scope and cannot enable strict historical rules.
    historical_scope: str = "provider-all-covered-retailers; activation/edition unqualified"
    coverage: str = "observed-series"
    population: str = OBSERVED_POPULATION
    as_of: float | None = None


def prices(requested: tuple[str, ...], raw: Any, retrieved: float) -> tuple[Prices, ...]:
    batch(requested)
    if not isinstance(raw, list) or len(raw) > len(requested):
        raise ValidationError("invalid price batch")
    seen = set()
    result = []
    for r in raw:
        try:
            uuid = gid(r["id"])
            if uuid not in requested or uuid in seen:
                raise ValueError()
            seen.add(uuid)
            deals = r["deals"]
            if not isinstance(deals, list) or len(deals) > 500:
                raise ValueError()
            history = r["historyLow"]
            lows = [
                Money.parse(history[k]) if history[k] is not None else None
                for k in ("all", "y1", "m3")
            ]
            offers = tuple(offer(uuid, d, retrieved) for d in deals)
            if len({(o.shop, o.url, o.voucher) for o in offers}) != len(offers):
                raise ValueError()
            result.append(Prices(uuid, offers, lows[0], lows[1], lows[2]))
        except (KeyError, TypeError, ValueError):
            raise ValidationError("invalid price batch") from None
    # Missing IDs are intentionally absent, distinguished by caller from present empty deals.
    return tuple(result)


def batch(ids: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(ids, tuple) or not 1 <= len(ids) <= 200 or len(set(ids)) != len(ids):
        raise ValidationError("price batch must contain 1–200 unique UUIDs")
    for value in ids:
        gid(value)
    return ids


def batches(ids: Iterable[str]) -> tuple[tuple[str, ...], ...]:
    unique = tuple(dict.fromkeys(gid(i) for i in ids))
    if len(unique) > 10000:
        raise ValidationError("tracked population exceeds bounded run")
    return tuple(unique[i : i + 200] for i in range(0, len(unique), 200))


def decimal_number(raw: str) -> Decimal:
    value = Decimal(raw)
    if not value.is_finite() or (value != 0 and not -12 <= value.adjusted() <= 12):
        raise ValidationError("provider decimal outside bounded range")
    return value


class Request(httpx.Request):
    def __repr__(self) -> str:
        return "<redacted pricing request>"


@dataclass(frozen=True, repr=False)
class Reply:
    state: str
    retrieved: float
    data: Any = field(default=None, repr=False)
    retry: float | None = None


class ITAD:
    def __init__(
        self,
        transport: httpx.MockTransport | None = None,
        *,
        clock: Callable[[], float] = time.time,
        private: "PrivateITAD | None" = None,
    ) -> None:
        if transport is not None and private is not None:
            raise ValidationError("pricing adapter cannot combine mock and private transports")
        self.transport, self.clock, self.private = transport, clock, private

    @property
    def synthetic(self) -> bool:
        return type(self.transport) is httpx.MockTransport

    def fetch(
        self,
        kind: str,
        *,
        secret: Callable[[], Secret],
        ids: tuple[str, ...] = (),
        appid: int | None = None,
        shops: tuple[int, ...] = (),
        country: str = "US",
        private_check: Callable[[], None] | None = None,
    ) -> Reply:
        if not self.synthetic and (
            self.private is None or private_check is None or self.private.closed
        ):
            return Reply("disabled", self.clock())
        try:
            if self.private is not None:
                assert private_check is not None
                private_check()
            if kind not in PATHS or country != "US":
                raise ValidationError("unsupported pricing scope")
            params: dict[str, Any] = {}
            if kind in ("shops", "prices", "history_low", "store_low", "history"):
                params["country"] = country
            if shops:
                if len(shops) > 500 or len(set(shops)) != len(shops):
                    raise ValidationError("invalid shop selection")
                for shop in shops:
                    integer(shop, 2**31 - 1)
                params["shops"] = ",".join(str(s) for s in shops)
            if kind == "lookup":
                params["appid"] = integer(appid, 2**32 - 1)  # type: ignore[arg-type]
            if PATHS[kind][0] == "POST":
                batch(ids)
            if kind == "history":
                if len(ids) != 1:
                    raise ValidationError("history requires one identity")
                params["id"] = gid(ids[0])
            if kind == "prices":
                params.update(deals="false", vouchers="false", capacity=0)
            # Only API identity and region/policy leave this boundary, never profile or preferences.
            headers = {"accept": "application/json", "accept-encoding": "identity"}
            if kind not in ("shops", "shop_map"):
                key = secret()
                if self.private is None or self.private.loopback:
                    synthetic(key.value)
                headers["ITAD-API-Key"] = key.value
            method, path = PATHS[kind]
            request = Request(
                method,
                (self.private.origin if self.private is not None else ORIGIN) + path,
                params=params,
                headers=headers,
                json=list(ids) if method == "POST" else None,
                extensions={"timeout": {"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 1.0}},
            )
            if self.private is not None:
                return self.private.dispatch(self, request, private_check)
            return asyncio.run(self._send(request))
        except (ValidationError, ValueError, TypeError):
            return Reply("invalid", self.clock())
        except Exception:
            return Reply("unavailable", self.clock())

    async def _send(
        self,
        request: httpx.Request,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        count_bytes: Callable[[int], None] | None = None,
        max_body: int = MAX_BODY,
    ) -> Reply:
        started = self.clock()
        response = None
        try:
            async with asyncio.timeout(10):
                transport = transport if transport is not None else self.transport
                assert transport is not None
                response = await transport.handle_async_request(request)
                now = self.clock()
                # Retain uncapped Retry-After even if this response arrived too late to commit.
                if response.status_code in (429, 503):
                    delay = retry_after(response.headers.get("retry-after"), now)
                    return Reply(
                        "rate_limited" if response.status_code == 429 else "transient",
                        now,
                        retry=delay,
                    )
                if now - started >= 10:
                    return Reply("timeout", now)
                if response.status_code in (401, 403):
                    return Reply("denied", now)
                if response.status_code == 404:
                    return Reply("unsupported", now)
                if response.status_code in (408, 500, 502, 504):
                    return Reply("transient", now)
                if response.status_code != 200:
                    return Reply("invalid", now)  # includes redirects, never followed
                if (
                    response.headers.get("content-type", "").split(";")[0] != "application/json"
                    or response.headers.get("content-encoding", "identity") != "identity"
                ):
                    raise ValidationError("invalid pricing encoding")
                length = response.headers.get("content-length")
                if length is not None and (
                    not re.fullmatch(r"[0-9]{1,8}", length) or int(length) > max_body
                ):
                    raise ValidationError("invalid pricing length")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if count_bytes is not None:
                        count_bytes(len(chunk))
                    if len(body) + len(chunk) > max_body:
                        raise ValidationError("pricing body exceeds limit")
                    body.extend(chunk)
                if length is not None and len(body) != int(length):
                    raise ValidationError("pricing length mismatch")
                bounded_json(bytes(body))  # existing depth/token/duplicate-key guards
                raw = json.loads(body, parse_float=decimal_number)
                if self.clock() - started >= 10:
                    return Reply("timeout", self.clock())
                return Reply("available", self.clock(), raw)
        except (TimeoutError, httpx.TimeoutException):
            return Reply("timeout", self.clock())
        except httpx.TransportError:
            return Reply("transient", self.clock())
        except Exception:
            return Reply("invalid", self.clock())
        finally:
            if response is not None:
                await response.aclose()


@dataclass(frozen=True)
class Historical:
    uuid: str
    scope: str
    shop: int | None
    price: Money | None
    observed: float | None
    activation: str = "unqualified"
    edition: str = "unqualified"


def historical(kind: str, requested: tuple[str, ...], raw: Any) -> tuple[Historical, ...]:
    """Provider-reported broad/retailer lows and history gaps, never strict offer evidence."""
    if (
        kind not in ("history_low", "store_low", "history")
        or not isinstance(raw, list)
        or len(raw) > 3000
    ):
        raise ValidationError("invalid historical price response")
    if kind == "history":
        if len(requested) != 1:
            raise ValidationError("historical log requires one identity")
        gid(requested[0])
    else:
        batch(requested)
    result = []
    seen = set()
    try:
        for row in raw:
            if kind == "history":
                uuid = requested[0]
                records = [row]
            else:
                uuid = gid(row["id"])
                if uuid not in requested or uuid in seen:
                    raise ValueError()
                seen.add(uuid)
                records = [row["low"]] if kind == "history_low" else row["lows"]
            if not isinstance(records, list) or len(records) > 500:
                raise ValueError()
            shops = set()
            for record in records:
                if record is None:
                    if kind != "history_low":
                        raise ValueError()
                    result.append(Historical(uuid, "provider-all", None, None, None))
                    continue
                shop = integer(record["shop"]["id"], 2**31 - 1)
                text(record["shop"]["name"], 128)
                observed = moment(record["timestamp"])
                if kind == "store_low" and shop in shops:
                    raise ValueError()
                shops.add(shop)
                data = record["deal"] if kind == "history" else record
                if data is None:
                    price = None  # explicit no-offer gap, never zero
                else:
                    price = Money.parse(data["price"])
                    regular = Money.parse(data["regular"])
                    cut = data["cut"]
                    if type(cut) not in (int, Decimal) or not Decimal(0) <= Decimal(cut) <= Decimal(
                        100
                    ):
                        raise ValueError()
                    if price.minor > regular.minor:
                        raise ValueError()
                result.append(
                    Historical(
                        uuid,
                        {
                            "history_low": "provider-all",
                            "store_low": "provider-retailer",
                            "history": "provider-history",
                        }[kind],
                        shop,
                        price,
                        observed,
                    )
                )
        return tuple(result)
    except (KeyError, TypeError, ValueError, InvalidOperation):
        raise ValidationError("invalid historical price scope or value") from None
