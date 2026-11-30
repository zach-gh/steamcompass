import json

import httpx2 as httpx
import pytest

from steamcompass.engine_models import Scope, iso
from steamcompass.imports import commit, parse_import
from steamcompass.records import Consent
from tests.engine_support import body, build
from tests.measure_engine import rows


@pytest.mark.parametrize("size", [5000, 10000])
def test_full_processing_large_libraries(tmp_path, size):
    db, store, host, user, profile, actor, clock, jobs = build(
        tmp_path,
        lambda req: httpx.Response(
            200, content=body(rows(size)), headers={"content-type": "application/json"}
        ),
    )
    jobs.run(jobs.submit(actor, profile.id))
    assert store.personal(actor).count(profile.id) == size
    store.personal(actor).annotate(profile.id, 1, "synthetic annotation")
    clock.advance(2)
    jobs.run(jobs.submit(actor, profile.id))
    assert store.personal(actor).count(profile.id) == size
    assert store.personal(actor).library(profile.id)[0].note == "synthetic annotation"
    for format in ("json", "csv"):
        payload = (
            json.dumps(
                {
                    "schema_version": 1,
                    "games": [{"appid": i, "recent_minutes": 0} for i in range(1, size + 1)],
                }
            ).encode()
            if format == "json"
            else (
                "schema_version,appid,recent_minutes\n"
                + "".join(f"1,{i},0\n" for i in range(1, size + 1))
            ).encode()
        )
        clock.advance(2)
        result = parse_import(payload, format, clock())
        commit(store, actor, profile.id, result)
        commit(store, actor, profile.id, result)
        assert store.personal(actor).count(profile.id) == size
    other_user = host.create_user("synthetic-other")
    other = host.create_profile(
        "10002", Consent(Scope().consent, "granted", iso(clock()), "v1", "synthetic owner")
    )
    host.assign(other_user.id, other.id)
    other_actor = store.trusted_actor(other_user.id)
    jobs.adapter._transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200, content=body(rows(size, 2)), headers={"content-type": "application/json"}
        )
    )
    clock.advance(2)
    jobs.run(jobs.submit(other_actor, other.id))
    assert store.personal(other_actor).count(other.id) == size
    assert store.personal(other_actor).library(other.id)[0].observation.linux_minutes == 2
    assert store.personal(other_actor).library(other.id)[0].note is None
    with db.transaction() as c:
        assert c.execute("SELECT count(*) FROM games").fetchone()[0] == size
        assert c.execute("SELECT count(*) FROM library").fetchone()[0] == size * 2
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
