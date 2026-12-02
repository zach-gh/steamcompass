"""Proposed one-message Category C harness; no operational application activation.

Actual prepare/run require separate explicit approval and a protected exact-head,
exact-directory permit binding the destination file digest. Preflight is fake I/O.
"""

import getpass
import hashlib
import http.client
import ipaddress
import json
import logging
import os
import socket
import ssl
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from steamcompass.credentials import CredentialError, directory, publish, read_file
from steamcompass.engine_models import bounded_json
from steamcompass.ntfy import PAYLOAD, Destination
from tools import qualify_itad as q

PLAN = "sc-phase3-ntfy-c-v1"
LEDGER = "category-c-ledger.jsonl"


def configuration(parent: int) -> Destination:
    approval = q.permit(parent, plan_id=PLAN, extra=frozenset({"destination_digest"}))
    body = read_file(parent, "destination.json")
    if hashlib.sha256(body).hexdigest() != approval["destination_digest"]:
        raise q.Stop("approved destination file changed")
    raw = bounded_json(body)
    if not isinstance(raw, dict) or set(raw) != {
        "url",
        "addresses",
        "private_exception",
        "restricted",
    }:
        raise q.Stop("invalid protected destination configuration")
    if (
        not isinstance(raw["addresses"], list)
        or not isinstance(raw["private_exception"], list)
        or raw["restricted"] is not True
    ):
        raise q.Stop("restricted destination approval required")
    return Destination(raw["url"], tuple(raw["addresses"]), tuple(raw["private_exception"]), True)


def send_once(
    destination: Destination,
    secret,
    *,
    resolve=None,
    socket_factory=None,
    context=None,
    connection_factory=None,
    stage=None,
) -> dict[str, Any]:
    """Connect once to a validated literal address, verify original hostname, then send once."""
    resolve = resolve or socket.getaddrinfo
    socket_factory = socket_factory or socket.socket
    connection_factory = connection_factory or http.client.HTTPConnection
    stage = stage or (lambda name: None)
    parsed = urlsplit(destination.url)
    host = parsed.hostname
    assert host is not None
    stage("dns")
    answers = resolve(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    addresses = tuple(sorted({str(ipaddress.ip_address(a[4][0])) for a in answers}))
    destination.validate_dns(addresses)
    ip = ipaddress.ip_address(addresses[0])
    raw = wrapped = connection = None
    try:
        stage("connect")
        raw = socket_factory(
            socket.AF_INET6 if ip.version == 6 else socket.AF_INET, socket.SOCK_STREAM
        )
        raw.settimeout(3)
        raw.connect((str(ip), 443))  # literal IP; hostname is never resolved again at connect
        if ipaddress.ip_address(raw.getpeername()[0]) != ip:
            raise q.Stop("unexpected actual peer address")
        stage("tls")
        context = context or ssl.create_default_context()
        if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
            raise q.Stop("verified hostname TLS required")
        wrapped = context.wrap_socket(raw, server_hostname=host)
        wrapped.settimeout(3)
        # HTTP encoding occurs only over the already verified TLS socket. Disable fallback connect.
        connection = connection_factory(host, 443, timeout=3)
        connection.debuglevel = 0
        connection.sock = wrapped
        connection.auto_open = False
        stage("authorized-send")
        token = secret()
        connection.request(
            "POST",
            parsed.path,
            body=PAYLOAD,
            headers={
                "Authorization": "Bearer " + token.value,
                "Content-Type": "text/plain",
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            },
        )
        stage("receipt")
        response = connection.getresponse()
        status = response.status
        if status in (401, 403):
            raise q.Stop("destination authorization denied; no retry")
        if not 200 <= status < 300:
            raise q.Stop("delivery not confirmed; no redirect or retry")
        body = response.read(1025)
        if (
            len(body) > 1024
            or response.getheader("content-type", "").split(";")[0] != "application/json"
            or response.getheader("content-encoding", "identity") != "identity"
        ):
            raise q.Stop("receipt invalid; possible acceptance; no retry")
        receipt = bounded_json(body)
        if (
            not isinstance(receipt, dict)
            or receipt.get("event") != "message"
            or receipt.get("topic") != parsed.path[1:]
            or receipt.get("message") != PAYLOAD.decode()
            or not isinstance(receipt.get("id"), str)
            or not 1 <= len(receipt["id"]) <= 128
        ):
            raise q.Stop("receipt mismatch; possible acceptance; no retry")
        return dict(
            plan=PLAN,
            result="ACCEPTED_GENERIC_MESSAGE",
            http_status=status,
            dns_pin_verified=True,
            tls_hostname_verified=True,
            dispatch_intents=1,
            exactly_once_claim=False,
        )
    finally:
        if connection is not None:
            connection.close()
        if wrapped is not None:
            wrapped.close()
        if raw is not None:
            raw.close()


def run_live(parent: int) -> dict[str, Any]:
    destination = configuration(parent)
    ledger = q.Ledger(parent, plan_id=PLAN, budget=1, name=LEDGER)
    old_logging = logging.root.manager.disable
    environment = {
        name: os.environ.pop(name, None)
        for name in ("SSLKEYLOGFILE", "SSL_CERT_FILE", "SSL_CERT_DIR")
    }
    logging.disable(logging.CRITICAL)

    def stage(name):
        ledger.record(dict(event="stage", stage=name))

    try:
        with q.deadline(30):
            ledger.intent("generic-notification")
            result = send_once(
                destination,
                lambda: q.credential(
                    read_file(parent, q.CREDENTIAL).decode("ascii").removesuffix("\n")
                ),
                stage=stage,
            )
            ledger.record(dict(event="complete", summary=result))
            return result
    except Exception:
        ledger.record(dict(event="stopped", result="HOLD; possible external acceptance; no retry"))
        raise q.Stop("notification qualification stopped; no retry") from None
    finally:
        try:
            os.unlink(q.CREDENTIAL, dir_fd=parent)
            os.fsync(parent)
            ledger.record(dict(event="credential-file-removed"))
        finally:
            ledger.close()
            logging.disable(old_logging)
            for name, value in environment.items():
                if value is not None:
                    os.environ[name] = value


def main() -> int:
    parser = q.SafeParser(description=__doc__)
    parser.add_argument("operation", choices=["prepare", "run"])
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.directory.is_relative_to(q.PROJECT):
            raise q.Stop("protected qualification directory must be outside checkout")
        with directory(args.directory) as parent:
            configuration(parent)
            if args.operation == "prepare":
                try:
                    os.stat(LEDGER, dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise q.Stop("qualification already consumed")
                if not sys.stdin.isatty() or not sys.stdout.isatty():
                    raise q.Stop("protected interactive terminal required")
                token = q.credential(getpass.getpass("Existing restricted ntfy token (hidden): "))
                publish(parent, q.CREDENTIAL, token.value.encode(), initial=True)
                print("Protected temporary input prepared; no notification sent")
            else:
                print(json.dumps(run_live(parent), indent=2))
        return 0
    except (q.Stop, CredentialError, ValueError, OSError, KeyboardInterrupt):
        print(
            "HOLD: notification qualification stopped; "
            "inspect protected aggregate ledger; no retry",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
