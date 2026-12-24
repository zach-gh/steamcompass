"""G-2 reader rehearsal and interpretation guards, wholly authored inputs."""

import os
import shutil
import sqlite3
import stat
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from steamcompass.community import cache_path
from steamcompass.config import Settings
from steamcompass.devices import execution, get_device
from steamcompass.library import Browse, detail_data, joins
from steamcompass.outcomes import Outcome, classify
from steamcompass.proton_cache import DBCL, ODBL, SOURCE, disposable_area
from steamcompass.qualification_reader import ReaderRefused
from steamcompass.recommendations import community_projection
from steamcompass.repository import Store
from steamcompass.restricted_outcomes import END, METHOD, build_restricted
from steamcompass.web import create_app
from tests.test_finite_cache_reader import BUILD, digest, opened
from tests.test_phase4_evidence import AID, enable
from tests.test_proton_normalization import archive
from tools.restricted_fixture import NOW, record

pytest_plugins = [
    "tests.test_finite_cache_reader",
    "tests.test_phase4_evidence",
    "tests.test_reader_acceptance_closure",
]


def install_fixture(ready, tmp_path, samples):
    data = []
    for stamp, verdict in samples:
        item = record(0)
        item["timestamp"] = stamp
        item["responses"]["verdict"] = verdict
        data.append(item)
    path, source = archive(tmp_path, data)
    cache = cache_path(ready[0].path)
    with disposable_area() as area:
        build_restricted(path, area, source, now=NOW)
        shutil.copytree(area.path / "licensed-cache", cache, dirs_exist_ok=True)
    return cache / "reports.sqlite3"


def project(ready, now=NOW):
    db, store, _, _, _, _, did = ready
    with db.transaction() as c:
        joins(c, store)
        host = execution(c, 1, get_device(c, 1, did))
        return community_projection(c, 1, host, now, appids=[AID])


@pytest.mark.parametrize(
    "count,expected",
    [(0, Outcome.CONTEXT_ONLY), (2, Outcome.INSUFFICIENT), (3, Outcome.FAVORABLE)],
)
def test_cutoff_keeps_newer_answers_visible_and_out_of_support(ready, tmp_path, count, expected):
    older = [(END - i - 1, "yes") for i in range(count)]
    newer = [(END + i, "no") for i in range(3)]
    install_fixture(ready, tmp_path, older + newer)
    ev = project(ready)[AID]
    assert classify(ev) == expected
    assert ev["after_cutoff"] == 3 and ev["latest_context"] == END + 2
    assert ev["latest"] == (END - 1 if count else 0)
    assert ev["questions"]["configured"]["answers"]["no"] == 3
    assert ev["questions"]["configured"]["qualified_answers"]["no"] == 0
    assert ev["distinct_support"] == ev["retained_count"] == count
    assert ev["unfavorable"] == 0


def test_clock_rollback_cannot_hide_stale_support(ready, tmp_path):
    install_fixture(ready, tmp_path, [(END - 366 * 86400, "yes"), (END - 1, "yes")])
    ev = project(ready, END - 60)[AID]
    assert ev["latest_context"] == END - 366 * 86400
    assert ev["retained_count"] == 0 and classify(ev) == Outcome.OBSOLETE


@pytest.mark.parametrize(
    "change",
    ["stamp=stamp+1000", "generation='questionnaire_2019'", "supported=0"],
)
def test_untrusted_projection_cannot_promote_misclassified_rows(ready, tmp_path, change):
    cache = install_fixture(ready, tmp_path, [(END - i - 1, "yes") for i in range(3)])
    assert classify(project(ready)[AID]) == Outcome.FAVORABLE
    with closing(sqlite3.connect(cache)) as c:
        c.execute("UPDATE observations SET " + change)
        c.commit()
    assert project(ready) == {}


def test_later_reports_cannot_generate_change_or_advance_baseline(ready, tmp_path):
    db, _, auth, *_ = ready
    auth.clock = lambda: NOW
    earlier = [(END - i - 1, "yes") for i in range(3)]
    install_fixture(ready, tmp_path, earlier)
    rules = enable(ready)
    assert rules.evaluate(ready[3], 1) == 0
    install_fixture(ready, tmp_path, [(END + i, "no") for i in range(3)])
    assert rules.evaluate(ready[3], 1) == 0
    with db.transaction() as c:
        assert tuple(
            c.execute("SELECT baseline,last_observed FROM compatibility_rules").fetchone()
        ) == ("favorable", END - 1)
        assert c.execute("SELECT count(*) FROM notification_events").fetchone()[0] == 0


def test_mixed_window_explained_in_rendered_detail(ready, tmp_path):
    db, _, _, token, csrf, _, did = ready
    install_fixture(ready, tmp_path, [(END - 1, "yes"), (END, "no"), (END + 1, "no")])
    app = create_app(Settings(database_path=db.path))
    app.state.auth.clock = lambda: NOW
    with TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        cookies={"sc_session": token, "sc_csrf": csrf},
    ) as client:
        response = client.get(f"/library/{AID}?profile=1&device={did}")
        assert response.status_code == 200
        assert "Recent matching observations on or after 2026-11-01 UTC · 2" in response.text
        assert "carry no weight in recommendations or alerts" in response.text
        assert "1 recent relevant occurrence ·" in response.text


@pytest.mark.parametrize("kind", ["request", "read"])
def test_caught_budget_stop_invalidates_the_entire_lease(authored, kind):
    with pytest.raises(ReaderRefused), opened(authored, max_reads=1, max_requests=1) as reader:

        def once():
            return reader.request() if kind == "request" else reader.read(authored[2].path)

        with once():
            pass
        with pytest.raises(ReaderRefused), once():
            pytest.fail("overrun")
        with pytest.raises(ReaderRefused):
            reader.notice()
        with pytest.raises(ReaderRefused), reader.connection():
            pytest.fail("lease must stay closed")


def test_g2_authored_lease_revised_detail_and_no_selection_after_exit(authored):
    generation, binding, db, auth, token, csrf, did = authored
    before = {path.name: digest(path) for path in generation.iterdir()}
    with opened(authored) as reader:
        # A consumer's report and input dictionaries cannot rewrite the reader's source.
        binding["build_commit"] = "2" * 40
        reader.manifest["source"]["identity"] = "changed"
        reader.manifest["interval"][1] += 86400
        notice = reader.notice()
        assert notice["identity"] == "authored:finite-reader" and not notice["source_revision"]
        assert notice["implementation"].endswith(BUILD)
        app = create_app(Settings(database_path=db.path), _qualification=reader)
        app.state.auth.clock = lambda: NOW
        with TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=("127.0.0.1", 1),
            cookies={"sc_session": token, "sc_csrf": csrf},
        ) as client:
            response = client.get(f"/library/{AID}?profile=1&device={did}")
            assert response.status_code == 200
            for value in (
                SOURCE,
                DBCL,
                ODBL,
                METHOD,
                notice["implementation"],
                notice["lock"],
                "2022-03-01T00:00:00+00:00",
                "2026-11-01T00:00:00+00:00",
                "Later reports provide context only",
                "3 recent relevant occurrences",
                "latest qualified subjective",
                "Community reports cannot verify Steam Deck",
            ):
                assert value in response.text
            assert "carry no weight" not in response.text
            assert client.get(f"/library/{AID}?profile=2&device={did}").status_code == 403
    with pytest.raises(ReaderRefused):
        reader.notice()
    auth.clock = lambda: NOW
    assert not cache_path(db.path).exists()
    assert detail_data(Store(db), auth, token, "1", AID, Browse())["community"] is None
    assert {path.name: digest(path) for path in generation.iterdir()} == before


@pytest.mark.parametrize("existing", [True, False])
def test_interrupt_immediately_after_rename_syncs_rollback(tmp_path, monkeypatch, existing):
    from steamcompass.proton_cache import _publish

    cache, stage = tmp_path / "cache", tmp_path / "stage"
    cache.mkdir()
    stage.mkdir()
    target, candidate = cache / "reports.sqlite3", stage / "reports.sqlite3"
    if existing:
        target.write_bytes(b"previous")
        previous = target.stat().st_ino
    candidate.write_bytes(b"replacement")
    replace, fsync = os.replace, os.fsync
    flushed = []

    def interrupted(src, dest):
        replace(src, dest)
        if src == candidate:
            raise KeyboardInterrupt()

    def observe(fd):
        fsync(fd)
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            flushed.append(target.read_bytes() if target.exists() else None)

    monkeypatch.setattr(os, "replace", interrupted)
    monkeypatch.setattr(os, "fsync", observe)
    with pytest.raises(KeyboardInterrupt):
        _publish(candidate, cache)
    assert flushed == [b"previous" if existing else None]
    if existing:
        assert target.stat().st_ino == previous
    else:
        assert not target.exists()


def test_g2_disallows_context_appearing_in_missing_device_result():
    from tools.qualification_runtime import Refused
    from tools.reader_acceptance import _verify_selected

    missing = "Selected device · compatibility remains unknown"
    _verify_selected(missing, None)
    with pytest.raises(Refused):
        _verify_selected(missing + " Latest context 24 Dec 2026", None)


@pytest.mark.parametrize("problem", ["omitted", "replaced", "wrong-device", "unconfirmed"])
def test_g2_requires_device_detail_series(measured_result, problem):
    from copy import deepcopy

    from tools.qualification_runtime import Refused
    from tools.reader_acceptance import verify_result

    result = deepcopy(measured_result)
    if problem == "omitted":
        result["http"].pop()
    elif problem == "replaced":
        result["http"][-1] = result["http"][1]
    elif problem == "wrong-device":
        result["selected_device"] += 1
    elif problem == "unconfirmed":
        result["checks"]["selected_detail"] = False
    with pytest.raises(Refused):
        verify_result(result)
