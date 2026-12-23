"""Guarded household monitoring and populated upgrades from pre-maintenance schemas."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from steamcompass.config import Settings
from steamcompass.database import Database, DatabaseState
from steamcompass.migrations import MIGRATIONS
from steamcompass.recovery import backup, restore, verify
from steamcompass.web import create_app
from tools.household_soak import ORIGIN, options, require_guard


@pytest.mark.parametrize(
    "argv",
    [
        ["--week"],
        ["--confirm-week", "authorized-synthetic-week"],
        ["--week", "--confirm-week", "authorized-synthetic-week", "--seconds", "1"],
        ["--wall-smoke", "--week", "--confirm-week", "authorized-synthetic-week"],
        ["--wall-smoke", "--seconds", "1"],
        ["--size", "10001"],
        ["--seconds", "604800"],
    ],
)
def test_soak_cannot_accidentally_start_a_week(argv):
    with pytest.raises(SystemExit) as caught:
        options(argv)
    assert caught.value.code == 2


def test_soak_requires_the_network_guard(monkeypatch):
    monkeypatch.delitem(sys.modules, "sitecustomize", raising=False)
    with pytest.raises(RuntimeError, match="network guard"):
        require_guard()


@pytest.fixture
def guarded_children(tmp_path, monkeypatch):
    # Test subprocesses must also import the guard before application code.
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv(
        "PYTHONPATH",
        os.pathsep.join(
            (
                os.environ["PYTHONPATH"],
                str(Path(sys.modules["steamcompass"].__file__).resolve().parents[1]),
            )
        ),
    )


def test_short_household_soak_replays_daily_scenarios(tmp_path, guarded_children):
    child = subprocess.run(
        [sys.executable, "-m", "tools.household_soak", "--size", "100", "--seconds", "0"],
        timeout=60,
        capture_output=True,
        text=True,
        check=True,
    )
    reports = [json.loads(line) for line in child.stdout.splitlines()]
    assert {r["mode"] for r in reports} == {"accelerated"}
    assert [r["event"] for r in reports] == ["start"] + ["cycle"] * 7 + ["finished"]
    assert reports[-1]["restored_under_hold"] and reports[-1]["backup_bytes"] > 0
    last = reports[-2]
    for key in ("backups_verified", "forced_busy_recovered", "verified_alerts"):
        assert last[key] == 7
    assert last["expired"] == 12 and last["interrupted"] == 3
    assert last["partial_results"] == 2 and last["mock_retries"] == 2
    for r in reports[1:-1]:
        assert r["timings"]["denied"]["n"] >= 2
        assert r["timings"]["discover"]["n"] == r["timings"]["library"]["n"]
    assert "member1" not in child.stdout and "Private" not in child.stdout
    assert not list(tmp_path.glob("sc-soak-*"))


@pytest.mark.parametrize("version", [4, 19, 20])
def test_populated_overlap_upgrade_and_clean_restore_agree_under_hold(tmp_path, version):
    for folder in ("source", "copies", "clean"):
        (tmp_path / folder).mkdir(mode=0o700)
    source = Database(tmp_path / "source" / "demo.sqlite3")
    source.path.touch(mode=0o600)
    source._migrate(MIGRATIONS[:version], fresh=True)
    with source._transaction(write=True) as c:
        c.executemany(
            "INSERT INTO games VALUES(?,NULL,NULL,'synthetic','2026-10-01T00:00:00Z')",
            ((n,) for n in range(1, 1001)),
        )
        for pid in (1, 2):
            c.execute("INSERT INTO steam_profiles VALUES(?,?)", (pid, str(10000 + pid)))
            c.execute("INSERT INTO app_users VALUES(?,?,'standard',1)", (pid, f"member{pid}"))
            c.execute("INSERT INTO profile_assignments VALUES(?,?)", (pid, pid))
            c.execute(
                "INSERT INTO profile_consent VALUES(?,'local.profile','granted',"
                "'2026-10-01T00:00:00Z','fixture','synthetic')",
                (pid,),
            )
            c.execute(
                "INSERT INTO library(profile_id,appid,total_minutes,source,observed_at,"
                "snapshot_reference) SELECT ?,appid,appid+?,'synthetic',"
                "'2026-10-01T00:00:00Z','generated' FROM games",
                (pid, pid),
            )
            c.execute("INSERT INTO annotations VALUES(?,1,?)", (pid, f"Note {pid}"))
            if version >= 19:
                c.execute(
                    "INSERT INTO backlog(profile_id,appid,priority,excluded,status,"
                    "revision,changed)"
                    " VALUES(?,1,?,?,'in-progress',1,123)",
                    (pid, pid, pid - 1),
                )
                c.execute("INSERT INTO personal_tags VALUES(?,1,?)", (pid, f"tag{pid}"))
                c.execute(
                    "INSERT INTO wishlist(profile_id,appid,target_minor,alerts,note,changed)"
                    " VALUES(?,1010,?,1,?,123)",
                    (pid, pid * 100, f"Watch {pid}"),
                )
        if version == 20:
            c.execute("UPDATE maintenance_schedules SET cadence=43200 WHERE kind='backup'")
    copies = tmp_path / "copies"
    bundle = backup(source, copies)
    assert verify(bundle)["schema"] == version
    source.migrate()
    restored = Database(tmp_path / "clean" / "demo.sqlite3")
    restore(restored, bundle, copies)
    for db in (source, restored):
        assert db.status() == DatabaseState.INITIALIZED
        with db.transaction() as c:
            assert c.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
            assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == int(
                db is restored
            )
            assert c.execute("SELECT count(*) FROM library").fetchone()[0] == 2000
            assert c.execute(
                "SELECT cadence FROM maintenance_schedules WHERE kind='backup'"
            ).fetchone()[0] == (43200 if version == 20 else 86400)
            for pid in (1, 2):
                assert [
                    r[0]
                    for r in c.execute(
                        "SELECT profile_id FROM profile_assignments WHERE user_id=?", (pid,)
                    )
                ] == [pid]
                assert c.execute(
                    "SELECT status FROM profile_consent WHERE profile_id=?", (pid,)
                ).fetchone()[0] == ("revoked" if db is restored else "granted")
                assert tuple(
                    c.execute(
                        "SELECT total_minutes,note FROM library JOIN annotations "
                        "USING(profile_id,appid)"
                        " WHERE profile_id=? AND appid=1",
                        (pid,),
                    ).fetchone()
                ) == (1 + pid, f"Note {pid}")
                if version >= 19:
                    assert tuple(
                        c.execute(
                            "SELECT priority,excluded,status,tag FROM backlog JOIN personal_tags "
                            "USING(profile_id,appid) WHERE profile_id=? AND appid=1",
                            (pid,),
                        ).fetchone()
                    ) == (pid, pid - 1, "in-progress", f"tag{pid}")
                    assert tuple(
                        c.execute(
                            "SELECT target_minor,note,alerts FROM wishlist WHERE profile_id=?",
                            (pid,),
                        ).fetchone()
                    ) == (pid * 100, f"Watch {pid}", 1)
    with TestClient(create_app(Settings(database_path=restored.path)), base_url=ORIGIN) as client:
        assert client.get("/library").status_code == 503


def test_household_profile_markers_survive_between_sync_and_manual_reimport(
    tmp_path, monkeypatch, guarded_children
):
    from steamcompass.auth import Auth
    from steamcompass.repository import Store
    from tests.engine_support import Clock
    from tests.test_pricing import NOW
    from tests.test_web_security import SECRET
    from tools import measure_sustained as workload

    clock = Clock()
    clock.now = NOW
    db = Database(tmp_path / "household.sqlite3")
    tokens = workload.setup(db, clock, SECRET, 100)
    clock.advance(10)
    original = workload.batch
    observed = []

    def between(store, pid, size, clock, day):
        # Freeze this previously timing-dependent interval. The 100-game
        # simulation replaces every displayed name in the target profile.
        with db.transaction() as c:
            names = dict(
                c.execute(
                    "SELECT profile_id,name FROM profile_games WHERE appid=?", (workload.FIRST + 1,)
                )
            )
            assert names == {1: "Edition 1 game 1 refreshed", 2: "Edition 2 game 1"}
            observed.append(pid)
        original(store, pid, size, clock, day)

    monkeypatch.setattr(workload, "batch", between)
    workload.writes(Store(db), Auth(db, clock), tokens, clock, 1, 100)
    assert observed == [1]
