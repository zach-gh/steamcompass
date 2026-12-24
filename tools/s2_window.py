"""S-2 pair controls. No credential acquisition, network client or dispatch entry point."""

import json
import math
import re
import time
from contextlib import contextmanager
from pathlib import Path

from steamcompass.engine_models import bounded_json
from steamcompass.steam import ENDPOINTS, ORIGIN
from tools.execute_qualification import read_approval, reservation
from tools.qualification_runtime import Refused
from tools.qualification_transport import deadline

ORDER = ("owned", "recent")


def require(condition):
    if not condition:
        raise Refused()


def events(number, identity):
    """Exact receipt required before granting the next window."""
    yield {"state": "consumed", "purpose": f"S-2-{number}", "identity": identity}
    for kind in ORDER:
        yield {"operation": kind, "state": "dispatch_intent"}
        yield {"operation": kind, "state": "complete"}
    yield {"state": "complete"}


def ledger(folder, number, run):
    require(type(number) is int and number in (1, 2) and re.fullmatch(r"[0-9a-f]{32}", run))
    return folder / f"S-2-{number}-{run}.jsonl"


class Window:
    """Fresh private approvals for two independently consumed, ordered pairs."""

    def __init__(self, folder: Path, number, run, runtime, owner, clock):
        self.clock = clock
        self.runtime = runtime
        self.owner = owner
        self.last = 0
        self.watched = {}
        self.path = ledger(folder, number, run).with_suffix(".json")
        self.data = self._approval(self.path, run, number)
        if number == 2:
            first = ledger(folder, 1, run)
            previous = self._approval(first.with_suffix(".json"), run, 1)
            require(previous["expires"] <= self.data["issued"])
            require(self.data["expires"] <= previous["issued"] + 86400)
            lines = self._watch(first).splitlines()
            require([bounded_json(line) for line in lines] == list(events(1, runtime.identity)))
        self.check()

    def _watch(self, path):
        self.watched[path] = read_approval(path)
        return self.watched[path][0]

    def _owner_binding(self):
        return self.owner

    def _approval(self, path, run, number):
        data = bounded_json(self._watch(path))
        issued, expires = data["issued"], data["expires"]
        require(all(type(t) in (int, float) and math.isfinite(t) for t in (issued, expires)))
        require(0 < issued < expires <= issued + 3600)
        require(
            data
            == {
                "purpose": f"S-2-{number}",
                "authorization_id": run,
                "identity": self.runtime.identity,
                "approval_file": str(path),
                "issued": issued,
                "expires": expires,
                "owner": self._owner_binding(),
                "consent": "owned-appinfo-no-free+recent-100",
                "release": "attended-once",
                "comparison": "baseline" if number == 1 else "owner-observed-increase",
            }
        )
        return data

    def check(self):
        self.runtime.unchanged()
        now = self.clock()
        require(self.last <= now and self.data["issued"] <= now < self.data["expires"])
        require(all(read_approval(path) == value for path, value in self.watched.items()))
        self.last = now

    @contextmanager
    def reserve(self):
        self.check()
        with reservation(self.path.parent, self) as record:
            pair = Pair(self, record)
            yield pair
            self.check()
            require(pair.done == 2 and not pair.busy)
            record({"state": "complete"})


class Pair:
    """Check the exact application-generated request before debiting. Never replay."""

    def __init__(self, window, record):
        self.window = window
        self.record = record
        self.done = 0
        self.busy = False
        self.after = 0

    @contextmanager
    def intent(self, request, expected_key):
        require(not self.busy and self.done < len(ORDER))
        self.busy = True  # A failed attempt exhausts the pair even if a worker catches the error.
        self.window.check()
        require(self.window.clock() >= self.after)
        self.after = 0
        kind = ORDER[self.done]
        params = {"steamid": self.window.owner}
        if kind == "owned":
            params.update(include_appinfo=True, include_played_free_games=False)
        else:
            params["count"] = 100
        require(
            request.method == "GET"
            and str(request.url.copy_with(query=None)) == ORIGIN + ENDPOINTS[kind]
            and request.url.params.multi_items()
            == [("format", "json"), ("input_json", json.dumps(params))]
            and expected_key
            and request.headers.get("x-webapi-key") == expected_key
            and request.headers.get("host") == "api.steampowered.com"
            and request.headers.get("accept-encoding") == "identity"
            and "cookie" not in request.headers
            and "authorization" not in request.headers
            and not request.content
        )
        self.record({"operation": kind, "state": "dispatch_intent"})
        with deadline(time.monotonic() + 10):
            self.window.check()
            yield kind
            self.window.check()
        self.after = self.window.clock() + 5

    def accept(self, kind):
        self.window.check()
        require(self.busy and self.after > 0 and ORDER[self.done] == kind)
        self.record({"operation": kind, "state": "complete"})
        self.done += 1
        self.busy = False
