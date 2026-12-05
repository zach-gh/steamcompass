"""One fixed-origin TLS request, no proxies, redirects, retries or implicit replays."""

import http.client
import ipaddress
import os
import signal
import socket
import ssl
import threading
import time
from contextlib import contextmanager

import certifi

from tools.qualification_deadlines import check_deadline, cooperative_delay, native_boundary
from tools.qualification_runtime import Refused

HOST = "api.steampowered.com"
PATHS = frozenset(
    (
        "/IPlayerService/GetOwnedGames/v1/",
        "/IPlayerService/GetRecentlyPlayedGames/v1/",
        "/IUserReviewsService/GetAppReviews/v1/",
        "/ISteamUserStats/GetSchemaForGame/v2/",
        "/ISteamUserStats/GetPlayerAchievements/v1/",
    )
)


@contextmanager
def deadline(end):
    if threading.current_thread() is not threading.main_thread():
        raise Refused()
    remaining = end - time.monotonic()
    if remaining <= 0:
        raise Refused()
    old_handler = signal.getsignal(signal.SIGALRM)
    old_delay, old_interval = signal.getitimer(signal.ITIMER_REAL)
    started = time.monotonic()

    def expired(signum, frame):
        raise Refused()

    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(
        signal.ITIMER_REAL,
        min(cooperative_delay(remaining), old_delay) if old_delay else cooperative_delay(remaining),
    )
    try:
        with native_boundary(end):
            yield
        if time.monotonic() > end:
            raise Refused()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)
        if old_delay:
            signal.setitimer(
                signal.ITIMER_REAL,
                max(0.000001, old_delay - (time.monotonic() - started)),
                old_interval,
            )


def connect_public(host, address, timeout):
    if address != (host, 443):
        raise Refused()
    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not answers or len(answers) > 32:
        raise Refused()
    for family, _kind, _proto, _canon, peer in answers:
        ip = ipaddress.ip_address(peer[0])
        if family not in (socket.AF_INET, socket.AF_INET6) or not ip.is_global or ip.is_multicast:
            raise Refused()
    check_deadline()
    family, kind, proto, canon, peer = answers[0]
    raw = socket.socket(family, kind, proto)
    try:
        raw.settimeout(timeout)
        raw.connect(peer)  # one address only, no fallback/retry across DNS answers
        return raw
    except BaseException:
        raw.close()
        raise


def fixed_connect(address, timeout):
    return connect_public(HOST, address, timeout)


@contextmanager
def termination_scope():
    old = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGHUP)}

    def interrupted(signum, frame):
        raise Refused()

    try:
        for sig in old:
            signal.signal(sig, interrupted)
        yield
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


class TransportRefused(Refused):
    def __init__(self, outcome):
        super().__init__()
        self.outcome = outcome


def verified_context():
    # Explicit construction never reads SSLKEYLOGFILE or default CA environment.
    if any(name in os.environ for name in ("OPENSSL_CONF", "OPENSSL_MODULES")):
        raise Refused()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=certifi.where())
    context.keylog_filename = None
    return context


class FixedTLS:
    def __init__(self, *, context=None, connect=fixed_connect):
        self.context = context if context is not None else verified_context()
        self.context.keylog_filename = None
        if self.context.verify_mode != ssl.CERT_REQUIRED or not self.context.check_hostname:
            raise Refused()
        self.guard = lambda: None
        self.connect = connect  # private fixture injection, never CLI/config endpoint selection

    @property
    def host(self):
        return HOST

    @property
    def paths(self):
        return PATHS

    def fetch(self, path, query, maximum, end):
        body = bytearray()
        self.transfer(path, query, maximum, end, body.extend, ("application/json",))
        return body

    def transfer(self, path, query, maximum, end, sink, content_types):
        if path not in self.paths or not isinstance(query, str) or "\r" in query or "\n" in query:
            raise Refused()
        connection = http.client.HTTPConnection(self.host, 443, timeout=10)
        raw = None
        try:
            with deadline(end):
                self.guard()
                if self.context.keylog_filename is not None:
                    raise Refused()
                raw = self.connect((self.host, 443), timeout=max(0.001, end - time.monotonic()))
                connection.sock = self.context.wrap_socket(raw, server_hostname=self.host)
                raw = None
                self.guard()
                check_deadline()
                # Preconnected HTTPConnection does not reconnect/retry after failure.
                connection.request(
                    "GET",
                    path + ("?" + query if query else ""),
                    headers={
                        "Host": self.host,
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                        "Connection": "close",
                        "User-Agent": "SteamCompass-finite/1",
                    },
                )
                response = connection.getresponse()
                if response.status != 200:
                    outcome = (
                        "rate_limited"
                        if response.status == 429
                        else "redirect_refused"
                        if 300 <= response.status < 400
                        else "private_or_permission_denied"
                        if response.status in (401, 403)
                        else "unavailable"
                    )
                    raise TransportRefused(outcome)
                headers = response.getheaders()
                if (
                    response.status != 200
                    or sum(len(k) + len(v) for k, v in headers) > 32768
                    or any(
                        len(response.headers.get_all(k, [])) > 1
                        for k in (
                            "Content-Type",
                            "Content-Encoding",
                            "Content-Length",
                            "Transfer-Encoding",
                        )
                    )
                    or response.headers.get("Content-Encoding", "identity") != "identity"
                    or response.headers.get("Content-Type", "").split(";")[0] not in content_types
                    or (
                        response.headers.get("Transfer-Encoding")
                        and response.headers.get("Content-Length")
                    )
                ):
                    raise Refused()
                length = response.headers.get("Content-Length")
                if length is not None and (
                    not length.isascii() or not length.isdigit() or int(length) > maximum
                ):
                    raise Refused()
                count = 0
                while chunk := response.read(min(16384, maximum + 1 - count)):
                    self.guard()
                    count += len(chunk)
                    if count > maximum:
                        raise Refused()
                    sink(chunk)
                if length is not None and count != int(length):
                    raise Refused()
                self.guard()
                return count
        except Refused:
            raise
        except BaseException:
            raise Refused() from None
        finally:
            connection.close()
            if raw is not None:
                raw.close()
