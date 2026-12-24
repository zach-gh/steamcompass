"""Finite wire and comparison contract. Only the attended operator binds a session."""

import getpass
import hashlib
import hmac
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
import warnings
from contextlib import closing, contextmanager
from dataclasses import dataclass
from time import sleep

import httpx2 as httpx

from steamcompass.engine_models import MAX_BODY, Outcome, Scope
from steamcompass.steam import library_request, normalize
from tools.execute_qualification import Terminal
from tools.qualification_deadlines import check_deadline, hard_deadlines
from tools.qualification_runtime import Refused
from tools.qualification_transport import HOST, deadline, termination_scope, verified_context
from tools.s2_entry import MAX_ENTRY
from tools.s2_window import require


def _binding(window):
    from tools.s2_operator import session

    return session(window).binding()


class OwnerTerminal(Terminal):
    def identify(self, read=None):
        read = read or getpass.getpass
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            owner = read("Your SteamID64 (hidden): ")
            require(owner == read("Repeat SteamID64 (hidden): "))
            appid = read("Owned, recently played comparison AppID (hidden): ")
            require(re.fullmatch(r"[1-9][0-9]{0,9}", appid))
            return owner, int(appid)


@dataclass(frozen=True, repr=False)
class Comparison:
    """Only for encrypted disposable state. Never include in a receipt or diagnostic."""

    appid: int
    total: int
    recent: int
    seal: bytes


def _seal(key, window, appid, total, recent):
    values = ["S-2", window.data["authorization_id"], window.owner, appid, total, recent]
    return hmac.digest(key.encode("ascii"), json.dumps(values).encode("ascii"), hashlib.sha256)


def _address(window):
    _, network = _binding(window)
    answers = network.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    require(answers and len(answers) <= 32)
    for family, kind, protocol, _, peer in answers:
        ip = ipaddress.ip_address(peer[0])
        require(
            family == (socket.AF_INET if ip.version == 4 else socket.AF_INET6)
            and kind == socket.SOCK_STREAM
            and protocol == socket.IPPROTO_TCP
            and peer[1] == 443
            and ip.is_global
            and not ip.is_multicast
            and not ip.is_reserved
        )
        if isinstance(ip, ipaddress.IPv6Address):
            require(
                len(peer) == 4
                and not peer[3]
                and not ip.scope_id
                and not ip.ipv4_mapped
                and not ip.sixtofour
                and not ip.teredo
                and ip not in ipaddress.ip_network("64:ff9b::/96")
            )
    family, kind, protocol, _, peer = answers[0]
    return (family, kind, protocol), peer


def _read(response, body):
    headers = response.headers
    require(
        response.status == 200
        and sum(len(k) + len(v) for k, v in response.getheaders()) <= 32768
        and not headers.defects
        and headers.get_content_type() == "application/json"
        and headers.get("Content-Encoding", "identity").lower() == "identity"
        and all(
            len(headers.get_all(field, [])) <= 1
            for field in ("Content-Type", "Content-Encoding", "Content-Length", "Transfer-Encoding")
        )
    )
    length = headers.get("Content-Length")
    transfer = headers.get("Transfer-Encoding")
    if length is None:
        require(transfer and transfer.lower() == "chunked")
    else:
        require(transfer is None and re.fullmatch("[0-9]{1,10}", length))
        require(int(length) <= MAX_BODY)
    while chunk := response.read(min(16384, MAX_BODY + 1 - len(body))):
        check_deadline()
        body.extend(chunk)
        require(len(body) <= MAX_BODY)
    require(length is None or len(body) == int(length))


def _transfer(window, kind, key, body):
    """Called only inside the pre-debited request deadline. No arbitrary URLs."""
    _, network = _binding(window)
    if network is None:
        from tools.s2_operator import session

        body.extend(session(window).fixture(kind))
        return
    context = verified_context()
    require(
        context.verify_mode == ssl.CERT_REQUIRED
        and context.check_hostname
        and context.keylog_filename is None
    )
    target = library_request(Scope(kind), window.owner, key).url.raw_path.decode("ascii")
    parameters, peer = _address(window)
    window.check()
    with closing(network.socket(*parameters)) as raw:
        raw.settimeout(10)
        raw.connect(peer)
        require(raw.getpeername() == peer)
        with closing(http.client.HTTPConnection(HOST, 443, timeout=10)) as connection:
            connection.auto_open = 0
            connection.sock = context.wrap_socket(raw, server_hostname=HOST)
            require(connection.sock.getpeername() == peer and context.keylog_filename is None)
            window.check()
            check_deadline()
            connection.request(
                "GET",
                target,
                headers={
                    "Host": HOST,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                    "User-Agent": "SteamCompass-finite/S-2",
                    "x-webapi-key": key,
                },
            )
            with connection.getresponse() as response:
                _read(response, body)


class _Exchange:
    def __init__(self, pair, key, appid):
        self.pair, self.key, self.appid = pair, key, appid
        self.minutes = {}
        self.counts = {}
        self.comparison = None

    def send(self, request):
        """Application request in, strictly complete and bounded body out."""
        require(self.key)
        body = bytearray()
        try:
            with self.pair.intent(request, self.key) as kind:
                window = self.pair.window
                _transfer(window, kind, self.key, body)
                result = normalize(bytes(body), Scope(kind), window.clock())
                require(result.outcome == Outcome.COMPLETE)
                entry = next(e.library for e in result.entries if e.game.appid == self.appid)
                minutes = entry.total_minutes if kind == "owned" else entry.recent_minutes
                require(minutes is not None)
                self.minutes[kind] = minutes
                self.counts[kind] = len(result.entries)
                return httpx.Response(
                    200, content=bytes(body), headers={"Content-Type": "application/json"}
                )
        except BaseException:
            raise Refused() from None
        finally:
            body.clear()

    def accept(self, kind, persisted_minutes):
        """Call after the worker commits and the caller verifies completion and health."""
        require(self.minutes[kind] == persisted_minutes)
        self.pair.accept(kind)
        if kind == "owned":
            sleep(5)

    def review(self, operator, baseline):
        window = self.pair.window
        window.check()
        require(self.pair.done == 2)
        total, recent = self.minutes["owned"], self.minutes["recent"]
        require(0 < recent <= total)
        if baseline is not None:
            require(total > baseline.total and recent > baseline.recent)
        require(
            operator.compare(
                {
                    "requested_identity": window.owner,
                    "chosen_appid": self.appid,
                    "observations": self.counts,
                    "minutes": self.minutes,
                    "previous_minutes": [baseline.total, baseline.recent] if baseline else None,
                }
            )
        )
        window.check()
        self.comparison = Comparison(
            self.appid, total, recent, _seal(self.key, window, self.appid, total, recent)
        )


@contextmanager
def attended(window, baseline=None):
    """Consume before hidden key entry. Release at most one pair with manual confirmation."""
    operator, _ = _binding(window)
    with hard_deadlines(), termination_scope(), window.reserve() as pair:
        with deadline(time.monotonic() + MAX_ENTRY + 15):
            owner, appid = operator.identify()
            require(
                owner == window.owner
                and re.fullmatch("[0-9]{17}", owner)
                and int(owner) >> 32 == 0x01100001
                and int(owner) & 0xFFFFFFFF
                and type(appid) is int
                and 0 < appid < 2**32
            )
            second = window.data["purpose"] == "S-2-2"
            require(second == (baseline is not None))

            def release_and_read():
                require(
                    operator.compare(
                        {
                            "owner": owner,
                            "chosen_appid": appid,
                            "attended_release": window.data["purpose"],
                            "scope": window.data["consent"],
                            "comparison": window.data["comparison"],
                        }
                    )
                )
                return operator.key()

            # Only this input group is repeatable, inside the original reservation.
            if isinstance(operator, OwnerTerminal):
                key = operator.entry.collect(release_and_read)
            else:
                key = release_and_read()
            require(isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9]{1,128}", key))
            if second:
                require(
                    baseline.appid == appid
                    and hmac.compare_digest(
                        baseline.seal, _seal(key, window, appid, baseline.total, baseline.recent)
                    )
                )
        window.check()
        exchange = _Exchange(pair, key, appid)
        key = ""
        try:
            with deadline(time.monotonic() + 30):
                yield exchange
            with deadline(time.monotonic() + 120):
                exchange.review(operator, baseline)
        finally:
            exchange.key = ""
            exchange.minutes.clear()
            exchange.counts.clear()
