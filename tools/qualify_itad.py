"""Standalone bounded Category A qualification; ordinary app transports remain closed.

`preflight` is synthetic. `prepare`/`run` require an independently approved protected
permit for this exact clean Git head. Do not invoke them before maintainer approval.
"""

import asyncio
import getpass
import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2 as httpx

from steamcompass.cli import SafeParser
from steamcompass.credentials import CredentialError, Secret, directory, publish, read_file
from steamcompass.engine_models import bounded_json
from steamcompass.pricing import (
    MAX_BODY,
    ORIGIN,
    PATHS,
    Request,
    decimal_number,
    historical,
    mapping,
    prices,
    retailers,
)
from steamcompass.records import ValidationError, integer, text

PROJECT = Path(__file__).resolve().parents[1]
PLAN = "sc-phase3-itad-a-v1"
APPIDS = (220, 620, 413150)
BUDGET = 10
CREDENTIAL = "credential.secret"
LEDGER = "category-a-ledger.jsonl"


class Stop(Exception):
    """Fixed sanitized classification only; never wrap a request/provider exception string."""


@dataclass
class Ledger:
    parent: int
    plan_id: str = PLAN
    budget: int = BUDGET
    name: str = LEDGER
    descriptor: int = field(init=False, repr=False, default=-1)
    attempts: int = 0

    def __post_init__(self) -> None:
        if self.name not in (LEDGER, "category-c-ledger.jsonl") or self.budget not in (1, 10):
            raise Stop("unsupported qualification ledger scope")
        try:
            self.descriptor = os.open(
                self.name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=self.parent,
            )
            self.record(dict(event="claimed", plan=self.plan_id, budget=self.budget))
            os.fsync(self.parent)
        except (OSError, Stop):
            if self.descriptor >= 0:
                os.close(self.descriptor)
                self.descriptor = -1
            raise Stop("ledger already consumed or unavailable") from None

    def record(self, record: dict[str, Any]) -> None:
        body = (json.dumps(record, sort_keys=True) + "\n").encode()
        offset = 0
        while offset < len(body):
            written = os.write(self.descriptor, body[offset:])
            if written <= 0:
                raise Stop("ledger write failed")
            offset += written
        os.fsync(self.descriptor)

    def intent(self, kind: str, appid: int | None = None) -> None:
        if self.attempts >= self.budget:
            raise Stop("request budget exhausted")
        self.attempts += 1
        self.record(dict(event="dispatch-intent", request=self.attempts, kind=kind, appid=appid))

    def close(self) -> None:
        os.close(self.descriptor)


def credential(value: str) -> Secret:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 2048
        or not value.isascii()
        or any(ord(c) < 33 or ord(c) > 126 for c in value)
    ):
        raise Stop("invalid protected credential input")
    return Secret(value)


async def fetch(
    transport: httpx.AsyncBaseTransport,
    key: Secret,
    ledger: Ledger,
    kind: str,
    *,
    params: dict[str, Any] | None = None,
    ids: tuple[str, ...] = (),
) -> Any:
    if kind not in ("shops", "shop_map", "lookup", "prices", "history_low", "store_low", "history"):
        raise Stop("unsupported qualification operation")
    method, path = PATHS[kind]
    headers = {
        "accept": "application/json",
        "accept-encoding": "identity",
        "user-agent": "SteamCompass-bounded-qualification/1",
    }
    if kind not in ("shops", "shop_map"):
        headers["ITAD-API-Key"] = key.value
    request = Request(
        method,
        ORIGIN + path,
        params=params or {},
        headers=headers,
        json=list(ids) if method == "POST" else None,
        extensions={"timeout": {"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 1.0}},
    )
    response = None
    started = time.monotonic()
    ledger.intent(kind, (params or {}).get("appid"))
    try:
        async with asyncio.timeout(10):
            response = await transport.handle_async_request(request)
            ledger.record(
                dict(event="http-status", request=ledger.attempts, status=response.status_code)
            )
            if time.monotonic() - started >= 10:
                raise Stop("late response; no retry")
            if response.status_code in (401, 403):
                raise Stop("authorization or permission denied; no retry")
            if response.status_code in (429, 503):
                raise Stop("rate limit or service failure; no retry")
            if response.status_code != 200:
                raise Stop("unexpected HTTP status; no redirect or retry")
            if (
                response.headers.get("content-type", "").split(";")[0] != "application/json"
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise Stop("unexpected response encoding")
            length = response.headers.get("content-length")
            if length is not None and (
                not re.fullmatch("[0-9]{1,8}", length) or int(length) > MAX_BODY
            ):
                raise Stop("response size rejected")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > MAX_BODY:
                    raise Stop("response size rejected")
                body.extend(chunk)
            if length is not None and len(body) != int(length):
                raise Stop("response length mismatch")
            bounded_json(bytes(body))
            result = json.loads(body, parse_float=decimal_number)
            if time.monotonic() - started >= 10:
                raise Stop("late response validation; no retry")
            return result
    except Stop:
        raise
    except (TimeoutError, httpx.TimeoutException):
        raise Stop("request deadline; no retry") from None
    except Exception:
        raise Stop("transport or response validation failure; no retry") from None
    finally:
        if response is not None:
            await response.aclose()


async def plan(
    transport: httpx.AsyncBaseTransport, key: Secret, ledger: Ledger, *, spacing: float = 1.0
) -> dict[str, Any]:
    """Exactly ten fixed small requests if every preceding guard passes; otherwise stop."""
    summary: dict[str, Any] = {
        "plan": PLAN,
        "region": "US",
        "currency": "USD",
        "public_example_appids": APPIDS,
        "strict_offer_comparability": "unqualified",
        "enabled_distribution": "closed",
    }

    async def get(kind, **args):
        if ledger.attempts:
            await asyncio.sleep(spacing)
        return await fetch(transport, key, ledger, kind, **args)

    active = retailers(await get("shops", params={"country": "US"}))
    steam = [r.id for r in active if r.name.casefold() == "steam"]
    if len(steam) != 1:
        raise Stop("direct Steam retailer identity not unique")
    shop_rows = await get("shop_map")
    if not isinstance(shop_rows, list) or not 1 <= len(shop_rows) <= 1000:
        raise Stop("invalid historical shop map")
    shop_map = {}
    for row in shop_rows:
        rid = integer(row["id"], 2**31 - 1)
        title = text(row["title"], 128)
        if rid in shop_map:
            raise Stop("duplicate historical shop identity")
        shop_map[rid] = title
    if shop_map.get(steam[0], "").casefold() != "steam":
        raise Stop("retailer discovery and map disagree")
    summary["active_retailer_count"] = len(active)
    ids = []
    for aid in APPIDS:
        m = mapping(aid, await get("lookup", params={"appid": aid}), time.time())
        if m.state != "found" or m.uuid is None or m.uuid in ids:
            raise Stop("mapping not found, unsupported or ambiguous")
        ids.append(m.uuid)
    requested = tuple(ids)
    params = {"country": "US", "deals": "false", "vouchers": "false", "capacity": 5}
    for label, query in [
        ("general_current", params),
        ("direct_steam_current", {**params, "shops": str(steam[0])}),
    ]:
        parsed = prices(requested, await get("prices", params=query, ids=requested), time.time())
        if {p.uuid for p in parsed} != set(requested):
            raise Stop("price response missing requested identities")
        offers = [o for p in parsed for o in p.offers]
        if any(o.shop not in {r.id for r in active} for o in offers):
            raise Stop("current offer retailer outside regional discovery")
        if label == "direct_steam_current" and any(o.shop != steam[0] for o in offers):
            raise Stop("direct retailer filter scope mismatch")
        summary[label] = dict(
            games=len(parsed),
            offers=len(offers),
            valid_empty_games=sum(not p.offers for p in parsed),
            drm_present=sum(bool(o.drm) for o in offers),
            voucher_present=sum(o.voucher is not None for o in offers),
            expiry_present=sum(o.expiry is not None for o in offers),
            strict_comparable=0,
        )
    for kind, query in [
        ("history_low", {"country": "US"}),
        ("store_low", {"country": "US", "shops": str(steam[0])}),
    ]:
        raw = await get(kind, params=query, ids=requested)
        if not isinstance(raw, list) or {r.get("id") for r in raw} != set(requested):
            raise Stop("historical response missing requested identities")
        parsed = historical(kind, requested, raw)
        if kind == "store_low" and any(r.shop != steam[0] for r in parsed):
            raise Stop("historical retailer filter scope mismatch")
        summary[kind] = dict(
            records=len(parsed),
            null_prices=sum(r.price is None for r in parsed),
            scope="provider-reported; activation/edition unqualified",
        )
    log = historical(
        "history",
        (requested[1],),
        await get("history", params={"id": requested[1], "country": "US", "shops": str(steam[0])}),
    )
    if any(r.shop != steam[0] for r in log):
        raise Stop("history retailer filter scope mismatch")
    summary["history"] = dict(
        records=len(log),
        no_offer_gaps=sum(r.price is None for r in log),
        scope="returned default time window; not all-time completeness",
    )
    summary.update(requests=ledger.attempts, result="PASS_LIMITED_SHAPE")
    ledger.record(dict(event="complete", summary=summary))
    return summary


def permit(
    parent: int, *, plan_id: str = PLAN, extra: frozenset[str] = frozenset()
) -> dict[str, Any]:
    try:
        value = bounded_json(read_file(parent, "permit.json"))
        if (
            not isinstance(value, dict)
            or set(value)
            != {
                "plan",
                "reviewed_commit",
                "terms_reviewed",
                "use_permitted",
                "qualification_directory",
            }
            | set(extra)
            or value["plan"] != plan_id
            or value["terms_reviewed"] is not True
            or value["use_permitted"] is not True
        ):
            raise Stop("explicit terms/use approval permit required")
        if value["qualification_directory"] != os.readlink(f"/proc/self/fd/{parent}"):
            raise Stop("permit is bound to a different qualification directory")
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        dirty = subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=PROJECT, text=True, stderr=subprocess.DEVNULL
        )
        if value["reviewed_commit"] != head or dirty:
            raise Stop("permit must identify the exact clean reviewed head")
        return value
    except (ValueError, KeyError, TypeError, CredentialError, subprocess.SubprocessError):
        raise Stop("protected approval permit unavailable or invalid") from None


@contextmanager
def deadline(seconds: int = 150) -> Iterator[None]:
    def stop(_signum, _frame):
        raise Stop("total qualification deadline; no retry")

    old = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def run_live(parent: int) -> dict[str, Any]:
    permit(parent)
    ledger = Ledger(parent)
    old_logging = logging.root.manager.disable
    old_keylog = os.environ.pop("SSLKEYLOGFILE", None)
    logging.disable(logging.CRITICAL)
    try:
        with deadline():
            key = credential(read_file(parent, CREDENTIAL).decode("ascii").removesuffix("\n"))

            async def run():
                async with httpx.AsyncHTTPTransport(
                    verify=True,
                    trust_env=False,
                    retries=0,
                    limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
                ) as transport:
                    return await plan(transport, key, ledger)

            return asyncio.run(run())
    except Stop:
        raise
    except (CredentialError, UnicodeError, ValidationError):
        raise Stop("protected input or provider contract rejected; no retry") from None
    except Exception:
        raise Stop("qualification failed; no retry") from None
    finally:
        try:
            os.unlink(CREDENTIAL, dir_fd=parent)
            os.fsync(parent)
            ledger.record(dict(event="credential-file-removed", attempts=ledger.attempts))
        finally:
            ledger.close()
            logging.disable(old_logging)
            if old_keylog is not None:
                os.environ["SSLKEYLOGFILE"] = old_keylog


def fixture(request: httpx.Request) -> httpx.Response:
    """Invented response values, shaped from the pinned provider-owned contracts."""
    path = request.url.path
    stamp = datetime.now(UTC).isoformat()
    low = dict(
        shop=dict(id=777, name="Steam"),
        price=dict(amount=10, amountInt=1000, currency="USD"),
        regular=dict(amount=20, amountInt=2000, currency="USD"),
        cut=50,
        timestamp=stamp,
    )
    if path == "/service/shops/v1":
        data = [dict(id=777, title="Steam", deals=3, games=3, update=None)]
    elif path == "/service/shops/map/v1":
        data = [dict(id=777, title="Steam")]
    elif path == "/games/lookup/v1":
        data = dict(
            found=True, game=dict(id=str(UUID(int=int(request.url.params["appid"]))), type="game")
        )
    elif path == "/games/prices/v3":
        current = {
            **low,
            "voucher": None,
            "storeLow": None,
            "flag": None,
            "drm": [],
            "platforms": [],
            "expiry": None,
            "url": "https://itad.link/invented?affiliate=retained",
        }
        data = [
            dict(id=gid, deals=[current], historyLow=dict(all=None, y1=None, m3=None))
            for gid in json.loads(request.content)
        ]
    elif path == "/games/historylow/v1":
        data = [dict(id=gid, low=low) for gid in json.loads(request.content)]
    elif path == "/games/storelow/v2":
        data = [dict(id=gid, lows=[low]) for gid in json.loads(request.content)]
    else:
        data = [dict(timestamp=stamp, shop=low["shop"], deal=None)]
    return httpx.Response(200, json=data)


def preflight() -> dict[str, Any]:
    with (
        tempfile.TemporaryDirectory(prefix="sc-phase3-itad-preflight-") as temp,
        directory(Path(temp)) as parent,
    ):
        ledger = Ledger(parent)
        try:
            summary = asyncio.run(
                plan(
                    httpx.MockTransport(fixture),
                    Secret("synthetic-qualification-key"),
                    ledger,
                    spacing=0,
                )
            )
            summary["mode"] = "synthetic-preflight; actual provider requests zero"
            return summary
        finally:
            ledger.close()


def main() -> int:
    parser = SafeParser(description=__doc__)
    parser.add_argument("operation", choices=["preflight", "prepare", "run"])
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "preflight":
            print(json.dumps(preflight(), indent=2))
            return 0
        if args.directory is None or args.directory.is_relative_to(PROJECT):
            raise Stop("explicit protected qualification directory outside checkout required")
        with directory(args.directory) as parent:
            permit(parent)
            if args.operation == "prepare":
                try:
                    os.stat(LEDGER, dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise Stop("qualification already consumed; no new credential input")
                if not sys.stdin.isatty() or not sys.stdout.isatty():
                    raise Stop("protected interactive terminal required")
                key = credential(getpass.getpass("Existing installation ITAD key (hidden): "))
                publish(parent, CREDENTIAL, key.value.encode(), initial=True)
                print("Protected temporary input prepared; no provider request made")
            else:
                print(json.dumps(run_live(parent), indent=2))
        return 0
    except (Stop, CredentialError, ValidationError, OSError, KeyboardInterrupt):
        print(
            "HOLD: qualification stopped; inspect protected aggregate ledger; no automatic retry",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
