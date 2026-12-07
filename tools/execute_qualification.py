"""Standalone finite execution runner; actual dispatch needs subsequent exact-tree approval.

No app imports this tool. Do not invoke execute against providers during preparation.
The same runner/transport is verified through private injected local TLS fixtures.
"""

import argparse
import getpass
import json
import math
import os
import re
import sys
import time
import warnings
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode

from steamcompass.credentials import directory, regular
from steamcompass.engine_models import Outcome, Scope, bounded_json
from steamcompass.enrichment_provider import (
    achievement_progress,
    achievement_schema,
    review_summary,
)
from steamcompass.records import steamid
from steamcompass.steam import ENDPOINTS, normalize
from tools.prepare_phase5_qualification import REVIEW_PATH, REVIEW_SCOPE
from tools.qualification_deadlines import hard_deadlines
from tools.qualification_runtime import Refused, attest
from tools.qualification_transport import FixedTLS, deadline, termination_scope

PURPOSES = {"S-1": (2, 30, 16 * 1024**2), "R-1": (2, 30, 2 * 1024**2), "A-1": (4, 60, 2 * 1024**2)}


def read_approval(path):
    with directory(path.parent) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            regular(fd)
            body = os.read(fd, 65537)
            if len(body) > 65536:
                raise Refused()
            s = os.fstat(fd)
            return body, (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        finally:
            os.close(fd)


class Authority:
    def __init__(self, path, attestation, clock=time.time):
        self.path, self.attestation, self.clock = path, attestation, clock
        self.body, self.stamp = read_approval(path)
        self.data = bounded_json(self.body)
        if (
            not isinstance(self.data, dict)
            or set(self.data)
            != {
                "format",
                "authorization_id",
                "purpose",
                "issued",
                "expires",
                "identity",
                "scope",
                "approved",
                "approval_file",
                "ledger_root",
            }
            or self.data["format"] != "steamcompass-finite-approval-v1"
            or self.data["approved"] is not True
            or not isinstance(self.data["authorization_id"], str)
            or re.fullmatch(r"[0-9a-f]{32}", self.data["authorization_id"]) is None
            or self.data["purpose"] not in PURPOSES
            or self.data["identity"] != attestation.identity
        ):
            raise Refused()
        if self.data.get("approval_file") != str(path) or self.data.get("ledger_root") != str(
            path.parent
        ):
            raise Refused()
        self.last = 0
        self.check()
        scope = self.data["scope"]
        purpose = self.data["purpose"]
        expected = (
            {"appids"}
            if purpose == "R-1"
            else (
                {"owner_confirmed", "steamid", "include_free"}
                if purpose == "S-1"
                else {"owner_confirmed", "steamid", "appids"}
            )
        )
        if not isinstance(scope, dict) or set(scope) != expected:
            raise Refused()
        if purpose != "S-1" and scope["appids"] != [620, 440]:
            raise Refused()
        if purpose != "R-1":
            steamid(scope["steamid"])
            if scope["owner_confirmed"] is not True:
                raise Refused()
        if purpose == "S-1" and type(scope["include_free"]) is not bool:
            raise Refused()

    def check(self):
        self.attestation.unchanged()
        self.permission()

    def permission(self):
        now = self.clock()
        issued, expires = self.data["issued"], self.data["expires"]
        if (
            any(type(n) not in (int, float) or not math.isfinite(n) for n in (now, issued, expires))
            or not issued <= now < expires <= issued + 86400
            or now < self.last
            or read_approval(self.path) != (self.body, self.stamp)
        ):
            raise Refused()
        self.last = now


@contextmanager
def reservation(folder, authority):
    # A purpose/authorization-id derived ledger name prevents alternate ledger paths
    # inside the approved protected root; root is bound by the private approval inode.
    if folder != authority.path.parent:
        raise Refused()
    name = authority.data["purpose"] + "-" + authority.data["authorization_id"] + ".jsonl"
    with directory(folder) as parent:
        fd = os.open(
            name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent
        )
        try:
            regular(fd)

            def record(row):
                body = (json.dumps(row, sort_keys=True) + "\n").encode()
                while body:
                    body = body[os.write(fd, body) :]
                os.fsync(fd)

            record(
                {
                    "state": "consumed",
                    "purpose": authority.data["purpose"],
                    "identity": authority.data["identity"],
                }
            )
            os.fsync(parent)
            yield record
        except BaseException:
            try:
                os.write(fd, b'{"state":"stopped"}\n')
                os.fsync(fd)
            except OSError:
                pass
            raise Refused() from None
        finally:
            os.close(fd)


class Terminal:
    def __init__(self):
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise Refused()

    def key(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            return getpass.getpass("Separately approved finite Steam key (hidden): ")

    def compare(self, private):
        # Private identity/counts must never reach stdout, logs or public result files.
        with open("/dev/tty", "w") as tty:
            tty.write("\x1b[?1049h\x1b[2J\x1b[H")
            tty.flush()
            try:
                tty.write("PRIVATE operator comparison; no provider activation\n")
                tty.write(json.dumps(private, sort_keys=True) + "\n")
                tty.flush()
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    return (
                        getpass.getpass(
                            "Owner confirms requested identity/coverage/counts? Type CONFIRM: ",
                            stream=tty,
                        )
                        == "CONFIRM"
                    )
            finally:
                tty.write("\x1b[2J\x1b[H\x1b[?1049l")
                tty.flush()


def requests(authority, key):
    data = authority.data
    purpose = data["purpose"]
    scope = data["scope"]
    if purpose == "S-1":
        for kind in ("owned", "recent"):
            params = {"key": key, "steamid": scope["steamid"], "format": "json"}
            if kind == "owned":
                params.update(
                    include_appinfo="true",
                    include_played_free_games=str(scope["include_free"]).lower(),
                )
            else:
                params["count"] = "100"
            yield kind, ENDPOINTS[kind], params, None
    elif purpose == "R-1":
        for appid in (620, 440):
            yield (
                "reviews",
                REVIEW_PATH,
                {"input_json": json.dumps({"appid": appid, **REVIEW_SCOPE}, separators=(",", ":"))},
                appid,
            )
    else:
        for appid in (620, 440):
            yield (
                "schema",
                "/ISteamUserStats/GetSchemaForGame/v2/",
                {"key": key, "appid": appid, "l": "english"},
                appid,
            )
            yield (
                "achievements",
                "/ISteamUserStats/GetPlayerAchievements/v1/",
                {"key": key, "appid": appid, "steamid": scope["steamid"], "l": "english"},
                appid,
            )


def execute(
    approval,
    ledger_root,
    *,
    identity=attest,
    terminal=Terminal,
    transport=FixedTLS,
    clock=time.time,
    monotonic=time.monotonic,
    pause=time.sleep,
    request_seconds=10,
):
    # The public CLI has no transport/host/CA/deadline override. These explicit
    # private dependencies exercise this exact path with authored local TLS only.
    authority = Authority(approval, identity(), clock)
    purpose = authority.data["purpose"]
    limit, total, maximum = PURPOSES[purpose]
    operator = terminal()
    key = ""
    private = {"requested_identity": authority.data["scope"].get("steamid"), "observations": []}
    public = {
        "format": "steamcompass-finite-result-v1",
        "purpose": purpose,
        "state": "stopped",
        "attempts": [],
    }
    definitions = {}
    body = None
    try:
        with hard_deadlines(), reservation(ledger_root, authority) as record, termination_scope():
            # Consume before input, so interruption/EOF cannot resume authorization.
            if purpose != "R-1":
                with deadline(monotonic() + 120):
                    key = operator.key()
                if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,512}", key):
                    raise Refused()
            authority.check()
            end = monotonic() + total
            with deadline(end):
                sender = transport()
                if isinstance(sender, FixedTLS):
                    sender.guard = authority.permission
                for number, (kind, path, params, appid) in enumerate(requests(authority, key), 1):
                    if number > limit:
                        raise Refused()
                    if number > 1:
                        pause(5)
                    authority.check()
                    # Durable intent before any socket/DNS/TLS activity. Attempt budget
                    # includes any request that may have reached the remote peer.
                    row = {"number": number, "operation": kind, "state": "dispatch_intent"}
                    if purpose != "S-1":
                        row["appid"] = appid
                    record(row)
                    public["attempts"].append(row)
                    with deadline(min(end, monotonic() + request_seconds)):
                        body = sender.fetch(
                            path,
                            urlencode(params),
                            maximum,
                            min(end, monotonic() + request_seconds),
                        )
                        authority.check()
                        data = bounded_json(bytes(body))
                        if kind in ("owned", "recent"):
                            result = normalize(
                                bytes(body),
                                Scope(kind, authority.data["scope"]["include_free"], 100),
                                clock(),
                            )
                            row["outcome"] = result.outcome.value
                            if result.outcome not in (Outcome.COMPLETE, Outcome.EMPTY):
                                record(row)
                                raise Refused()
                            private["observations"].append(
                                {
                                    "operation": kind,
                                    "count": len(result.entries),
                                    "coverage": result.outcome.value,
                                }
                            )
                        elif kind == "reviews":
                            row["aggregate"] = dict(review_summary(appid, data, clock()).fields)
                            row["observed"] = clock()
                            row["cache_uncertainty_seconds"] = 600
                        elif kind == "schema":
                            try:
                                definitions[appid] = achievement_schema(data)
                            except Exception:
                                # Explicit present empty schema is no-achievement evidence,
                                # absent/error schemas remain unavailable, never zero.
                                if data.get("game", {}).get("availableGameStats") == {}:
                                    definitions[appid] = {}
                                else:
                                    row["outcome"] = "unsupported_or_unavailable"
                                    record(row)
                                    raise Refused() from None
                        else:
                            wrapper = data.get("playerstats", {})
                            if wrapper.get("steamID") not in (
                                None,
                                authority.data["scope"]["steamid"],
                            ):
                                raise Refused()
                            if wrapper.get("success") is not True:
                                row["outcome"] = "private_or_unavailable"
                                record(row)
                                raise Refused()
                            progress = achievement_progress(appid, data, definitions[appid])
                            row["outcome"] = "supported" if progress else "no_achievement_evidence"
                            private["observations"].append(
                                {
                                    "appid": appid,
                                    "unlocked": sum(v[0] for v in progress.values()),
                                    "total": len(progress),
                                }
                            )
                        body.clear()
                        del data
                    authority.check()
                    row["state"] = "complete"
                    record(row)
            # Provider wall budget is finished. Separate bounded protected human
            # comparison cannot spend another request or reopen the consumed ledger.
            if purpose != "R-1":
                authority.check()
                with deadline(monotonic() + 120):
                    if not operator.compare(private):
                        raise Refused()
                authority.check()
            public["state"] = "complete"
            record({"state": "complete"})
    except BaseException as exc:
        public["state"] = "stopped"
        if public["attempts"] and public["attempts"][-1]["state"] == "dispatch_intent":
            public["attempts"][-1].setdefault(
                "outcome", getattr(exc, "outcome", "failed_or_ambiguous")
            )
    finally:
        key = ""
        private.clear()
        definitions.clear()
        if isinstance(body, bytearray):
            body.clear()
    return public


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid finite-run arguments; do not pass credentials in arguments\n")


def main():
    parser = SafeParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=(
            "identity",
            "preflight",
            "execute",
            "cache-build",
            "cache-acquire",
            "cache-qualify",
            "cache-qualify-inner",
        ),
    )
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--ledger-root", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--isolation", type=Path)
    args = parser.parse_args()
    from tools import operational_acquisition, operational_cache

    try:
        if args.command == "preflight":
            import resource

            from steamcompass.filesystem import local_filesystem

            if args.ledger_root is None or args.approval is not None:
                raise Refused()
            identity = attest().identity
            local_filesystem(args.ledger_root)
            with directory(args.ledger_root):
                pass
            if resource.getrlimit(resource.RLIMIT_CORE) != (0, 0):
                raise Refused()
            print(
                json.dumps(
                    {
                        "identity": identity,
                        "protected_storage": True,
                        "core_dumps_disabled": True,
                        "reservation_created": False,
                        "network_requests": 0,
                    },
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "identity":
            print(json.dumps(attest().identity, sort_keys=True))
            return 0
        if args.approval is None or args.ledger_root != args.approval.parent:
            raise Refused()
        if args.command == "cache-acquire":
            if args.source is None:
                raise Refused()
            result = operational_acquisition.acquire(args.approval, args.source)
        elif args.command == "cache-qualify-inner":
            if args.source is None or args.store is None or args.isolation is None:
                raise Refused()
            from tools.finite_cache_reader import inside

            result = inside(args.approval, args.source, args.store, args.isolation)
            print(json.dumps(result, sort_keys=True))
            return 0 if result["state"] == "acceptance_passed" else 2
        elif args.command == "cache-qualify":
            if args.source is None or args.store is None:
                raise Refused()
            from tools.finite_cache_reader import qualify

            result = qualify(args.approval, args.source, args.store)
        elif args.command == "cache-build":
            if args.source is None or args.store is None:
                raise Refused()
            result = operational_cache.build(args.approval, args.source, args.store)
        else:
            result = execute(args.approval, args.ledger_root)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["state"] == "complete" else 2
    except BaseException:
        print("Finite operation refused; retain consumed ledger; no retry", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
