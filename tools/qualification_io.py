"""Explicit qualification-only I/O; never imported by application provider construction."""

import json
import signal
import ssl
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener


class QualificationStop(Exception):
    """Fixed safe labels only; never upstream bodies, queries or report content."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise QualificationStop("redirect forbidden")


@contextmanager
def deadline(seconds):
    def expired(signum, frame):
        raise QualificationStop("wall deadline exceeded")

    old = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def opener():
    return build_opener(
        ProxyHandler({}), NoRedirect(), HTTPSHandler(context=ssl.create_default_context())
    )


def open_response(url, timeout):
    request = Request(
        url,
        headers={
            "Accept": "application/json,application/octet-stream",
            "Accept-Encoding": "identity",
            "User-Agent": "SteamCompass-bounded-qualification/1",
        },
    )
    try:
        return opener().open(request, timeout=timeout)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        raise QualificationStop("HTTP " + str(status)) from None


def save(path, data):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def utc():
    return datetime.now(UTC).isoformat()


def spacing(last, seconds=5):
    if last is not None:
        remaining = seconds - (time.monotonic() - last)
        if remaining > 0:
            time.sleep(remaining)
