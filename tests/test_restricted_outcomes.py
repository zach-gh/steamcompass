"""Independently restricted semantics and one-shot isolated harness, invented data only."""

import json
import sqlite3
from dataclasses import replace

import pytest

from steamcompass.community import cache_path
from steamcompass.compatibility_alerts import CompatibilityAlerts
from steamcompass.outcomes import Outcome, classify
from steamcompass.proton_cache import build_generation, disposable_area, ordinary_cache_allowed
from steamcompass.proton_normalize import normalize as context
from steamcompass.proton_outcomes import Answer, SyntheticObservation, build_synthetic, summarize
from steamcompass.recommendations import Query, Recommendations
from steamcompass.restricted_outcomes import END, START, build_restricted, normalize, validate
from tests.test_phase4_evidence import AID, enable
from tests.test_proton_normalization import archive
from tools.qualify_restricted import FixtureResponse, Pin, Reservation, exercise
from tools.restricted_fixture import NOW, fixture, record

pytest_plugins = ["tests.test_phase4_evidence"]


def r(**changes):
    values = dict(install=Answer.YES, menu=Answer.YES, start=Answer.YES, configured=Answer.YES)
    values.update(changes)
    return SyntheticObservation(AID, int(NOW) - 100, **values)


@pytest.mark.parametrize("field", ["install", "menu", "start"])
@pytest.mark.parametrize(
    "answer", [Answer.NO, Answer.UNKNOWN, Answer.CONFLICT, Answer.INAPPLICABLE]
)
def test_positive_verdict_cannot_overcome_unqualified_prerequisites(field, answer):
    rows = [(vars(replace(r(**{field: answer}), stamp=int(NOW) - 100 + i)), 1) for i in range(3)]
    ev = summarize(rows, NOW)
    assert ev["favorable"] == ev["unfavorable"] == 0
    assert ev["questions"]["configured"]["answers"]["yes"] == 3
    assert ev["questions"]["configured"]["qualified"] == 0
    assert classify(ev) != Outcome.FAVORABLE
    assert ev["latest_qualified"] == 0


def test_cross_record_adverse_and_conflict_block_uniform_favorable():
    good = [(vars(replace(r(), stamp=int(NOW) - 100 + i)), 1) for i in range(3)]
    bad = vars(
        r(install=Answer.NO, menu=Answer.UNKNOWN, start=Answer.UNKNOWN, configured=Answer.UNKNOWN)
    )
    ev = summarize([*good, (bad, 1)], NOW)
    assert ev["unfavorable"] == 0 and ev["adverse_prerequisites"] == 1
    assert classify(ev) == Outcome.MIXED
    bad["configured"] = "yes"
    ev = summarize([*good, (bad, 1)], NOW)
    assert ev["conflicts"] and classify(ev) == Outcome.INSUFFICIENT
    assert ev["questions"]["install"]["answers"]["no"] == 1


@pytest.mark.parametrize(
    "value", [True, False, 1, 0, "YES", "Yes", " yes", "no ", None, ["yes"], {"yes": True}]
)
def test_exact_literals_only(value):
    raw = record(0)
    raw["responses"]["verdict"] = value
    o, _ = context(raw, NOW)
    result = normalize(raw, o)
    assert result["configured"] == result["subjective"] == "unknown"


@pytest.mark.parametrize("stamp,supported", [(START - 1, 0), (START, 1), (END - 1, 1), (END, 0)])
def test_affirmative_generation_and_conservative_interval(stamp, supported):
    raw = record(0)
    raw["timestamp"] = stamp
    o, _ = context(raw, NOW)
    assert normalize(raw, o)["supported"] == supported
    raw["responses"] = {
        "type": "steamPlay",
        "verdict": "yes",
        "installs": "yes",
        "opens": "yes",
        "startsPlay": "yes",
    }
    o, _ = context(raw, NOW)
    assert normalize(raw, o)["subjective"] == "unknown"


def test_untinkered_literal_never_positive_or_chronological():
    ev = summarize(
        [
            (
                vars(
                    replace(r(configured=Answer.UNKNOWN, untinkered=Answer.YES), stamp=int(NOW) - i)
                ),
                1,
            )
            for i in range(3)
        ],
        NOW,
    )
    assert ev["questions"]["untinkered"]["answers"]["yes"] == 3
    assert ev["questions"]["untinkered"]["qualified"] == 0
    assert ev["latest_qualified"] == ev["latest"] == 0
    assert classify(ev) == Outcome.INSUFFICIENT


def test_indexed_cache_canonical_source_equality_and_isolation(tmp_path):
    raw = record(0)
    values = [
        raw,
        raw,
        {**raw, "notes": "other authored content"},
        {**raw, "notes": "another authored content"},
    ]
    path, source = archive(tmp_path, values)
    with disposable_area() as area:
        m = build_restricted(path, area, source, now=NOW)
        cache = area.path / "licensed-cache/reports.sqlite3"
        with sqlite3.connect(cache) as c:
            validate(c, m, full=True)
            assert c.execute("SELECT sum(n),sum(d),count(*) FROM observations").fetchone() == (
                4,
                3,
                1,
            )
            assert m["coverage"]["questions"]["configured"]["qualified"] == {
                "occurrences": 4,
                "canonical": 3,
            }
            assert m["coverage"]["questions"]["untinkered"]["qualified"]["occurrences"] == 0
            assert ordinary_cache_allowed(c)
            assert {
                row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")
            } == {"observations", "app_summary", "manifest", "source_context"}
        with pytest.raises(Exception, match="active isolated"):
            build_restricted(path, tmp_path, source, now=NOW)
    assert not area.path.exists()


def test_actual_synthetic_projection_detail_rank_scope(ready, tmp_path):
    db, store, auth, token, _, _, did = ready
    raw = record(0)
    raw["app"]["steam"]["appId"] = AID
    path, source = archive(tmp_path, [{**raw, "timestamp": raw["timestamp"] + i} for i in range(3)])
    with disposable_area() as area:
        build_restricted(path, area, source, now=NOW)
        import shutil

        shutil.copytree(area.path / "licensed-cache", cache_path(db.path), dirs_exist_ok=True)
        service = Recommendations(store, auth)
        result = service.browse(token, "1", Query(device=did, retained=True))
        assert result["count"] == 1
        ev = result["games"][0]["evidence"]
        assert ev["favorable"] == 3 and ev["latest_qualified"] == raw["timestamp"] + 2
        assert service.browse(token, "2", Query(retained=True))["count"] == 0
        with db.transaction() as c:
            c.execute(
                "ATTACH DATABASE ? AS report_cache", (str(cache_path(db.path) / "reports.sqlite3"),)
            )
            plan = c.execute(
                "EXPLAIN QUERY PLAN SELECT sum(n) FROM report_cache.observations "
                "WHERE os='linux' AND gpu='amd' "
                "AND execution='proton' AND variant='official'"
            ).fetchall()
            assert any("contextual" in str(tuple(row)) for row in plan)


def test_chronology_unknown_new_dataset_transform_restart_and_aging(ready):
    db, store, auth, token, _, _, did = ready
    cache = cache_path(db.path)
    now = int(auth.clock())
    original = [replace(r(), stamp=now - 300 + i) for i in range(3)]
    build_synthetic(original, cache)
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        watermark = c.execute("SELECT last_observed FROM compatibility_rules").fetchone()[0]
    # New context/unknown or an untinkered-only response cannot advance the watermark.
    unknown = replace(r(configured=Answer.UNKNOWN, untinkered=Answer.YES), stamp=now - 1)
    build_synthetic([*original, unknown], cache)
    assert CompatibilityAlerts(store, auth).evaluate(token, 1) == 0
    with db.transaction() as c:
        assert c.execute("SELECT last_observed FROM compatibility_rules").fetchone()[0] == watermark
    # Different dataset with old outcomes missing cannot claim changed source evidence.
    build_synthetic([replace(x, configured=Answer.NO) for x in original], cache)
    assert rules.evaluate(token, 1) == 0
    # A genuinely newer qualified negative supports a material mixed/unfavorable change.
    build_synthetic([*original, replace(r(configured=Answer.NO), stamp=now - 1)], cache)
    assert rules.evaluate(token, 1) == 1
    assert CompatibilityAlerts(store, auth).evaluate(token, 1) == 0
    with db.transaction(write=True) as c:
        c.execute("UPDATE compatibility_rules SET contract='prior-policy'")
    assert rules.evaluate(token, 1) == 0


def test_aging_negative_out_and_new_unknown_never_emits(ready):
    db, store, auth, token, _, _, did = ready
    clock = [auth.clock()]
    auth.clock = lambda: clock[0]
    now = int(clock[0])
    old = replace(r(configured=Answer.NO), stamp=now - 365 * 86400 + 2)
    good = [replace(r(), stamp=now - 100 + i) for i in range(3)]
    build_synthetic([old, *good], cache_path(db.path))
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    clock[0] += 10
    build_synthetic(
        [old, *good, replace(r(configured=Answer.UNKNOWN), stamp=now + 5)], cache_path(db.path)
    )
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        assert (
            c.execute("SELECT baseline,last_observed FROM compatibility_rules").fetchone()[0]
            == "mixed"
        )


def test_one_shot_fixture_harness_and_spent_ledger(tmp_path):
    source, manifest, blob = fixture(tmp_path, 1000)
    pin = Pin(manifest, source.stat().st_size, blob)
    calls = []
    ledger = tmp_path / "spent.json"

    def transport(url, timeout):
        assert json.loads(ledger.read_text())["request_count"] == 1
        calls.append(url)
        return FixtureResponse(source)

    result = exercise(pin, transport, ledger)
    assert result["status"] == "complete" and result["cleanup_verified"]
    assert result["ordinary_real_selection_refused"] and result["old_reader_preserved"]
    assert len(calls) == 1
    second = exercise(pin, transport, ledger)
    assert second["status"] == "stopped" and len(calls) == 1
    assert json.loads(ledger.read_text())["status"] == "complete"


@pytest.mark.parametrize("failure", ["transport", "identity", "parse", "readback"])
def test_harness_failures_spend_once_preserve_prior_and_cleanup(tmp_path, failure):
    source, manifest, blob = fixture(tmp_path, 1000)
    pin = Pin(manifest, source.stat().st_size, blob)
    ledger = tmp_path / "spent.json"
    calls = []
    if failure == "identity":
        pin = replace(pin, blob="0" * 40)
    if failure == "parse":
        pin = replace(pin, source=replace(pin.source, member_bytes=2))

    def transport(url, timeout):
        calls.append(1)
        if failure == "transport":
            raise TimeoutError("authored payload must be omitted")
        return FixtureResponse(source)

    def readback(*args):
        if failure == "readback":
            raise RuntimeError("authored secret-bearing diagnostic must be omitted")

    result = exercise(pin, transport, ledger, after_publication=readback)
    assert result["status"] == "stopped" and result["cleanup_verified"]
    assert len(calls) == 1
    assert "authored" not in result["failure"]
    assert json.loads(ledger.read_text())["request_count"] == 1
    assert exercise(pin, transport, ledger)["status"] == "stopped" and len(calls) == 1


@pytest.mark.parametrize("stage", ["before-publication", "directory-fsync"])
def test_restricted_publication_failure_preserves_prior_inode(tmp_path, monkeypatch, stage):
    import stat

    from steamcompass import proton_cache

    raw = record(0)
    path, source = archive(tmp_path, [raw, {**raw, "notes": "second"}, {**raw, "notes": "third"}])
    with disposable_area() as area:
        build_generation(path, area, source, now=NOW)
        cache = area.path / "licensed-cache/reports.sqlite3"
        before = cache.read_bytes()
        reader = sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True)
        original = reader.execute("SELECT value FROM manifest").fetchone()[0]
        if stage == "directory-fsync":
            fsync = proton_cache.os.fsync

            def fail_directory(fd):
                if stat.S_ISDIR(__import__("os").fstat(fd).st_mode):
                    raise OSError("authored fsync failure")
                return fsync(fd)

            monkeypatch.setattr(proton_cache.os, "fsync", fail_directory)

        def fail_checkpoint(n):
            if stage == "before-publication":
                raise RuntimeError("authored prepublication failure")

        with pytest.raises((OSError, RuntimeError)):
            build_restricted(path, area, source, now=NOW, checkpoint=fail_checkpoint)
        assert cache.read_bytes() == before
        assert reader.execute("SELECT value FROM manifest").fetchone()[0] == original
        reader.close()
        assert not list(area.path.glob("restricted-stage-*"))
        assert not list((area.path / "licensed-cache").glob(".stage-*"))


def test_generation_conflict_and_prerequisite_failure_remain_distinct():
    raw = record(0)
    raw["responses"].update(installs="no", opens="unknown", startsPlay="unknown")
    o, _ = context(raw, NOW)
    result = normalize(raw, o)
    assert result["configured"] == "yes" and result["subjective"] == "unknown"
    assert result["adverse"] == result["conflict"] == 1
    raw["responses"]["verdict"] = "no"
    o, _ = context(raw, NOW)
    result = normalize(raw, o)
    assert result["configured"] == "no" and result["subjective"] == "unknown"
    assert result["adverse"] == 1 and result["conflict"] == 0
    raw["responses"].update(installs="yes", opens="yes", startsPlay="yes", type="steamPlay")
    o, _ = context(raw, NOW)
    result = normalize(raw, o)
    assert not result["supported"] and result["conflict"] and result["subjective"] == "unknown"


def test_actual_cli_without_fresh_approval_never_dispatches(tmp_path, monkeypatch):
    from tools import qualify_restricted

    calls = []
    monkeypatch.setattr(qualify_restricted, "open_response", lambda *args: calls.append(args))
    monkeypatch.setattr(
        "sys.argv", ["qualify_restricted", "--evidence", str(tmp_path / "evidence.json")]
    )
    with pytest.raises(SystemExit, match="Fresh external approval"):
        qualify_restricted.main()
    assert not calls and not (tmp_path / "evidence.json").exists()


def test_durable_corrupt_ledger_and_unsafe_parent_refuse_reservation(tmp_path):
    from steamcompass.records import ValidationError

    ledger = tmp_path / "spent.json"
    ledger.write_text("incomplete pre-dispatch state")
    with pytest.raises(FileExistsError):
        Reservation(ledger, {"request_count": 1})
    parent = tmp_path / "unsafe"
    parent.mkdir(mode=0o755)
    with pytest.raises(ValidationError, match="protected durable"):
        Reservation(parent / "ledger.json", {"request_count": 1})


def test_indexed_actual_policy_ignores_new_context_and_dataset_replacement(ready, tmp_path):
    import shutil

    db, store, auth, token, _, _, _ = ready
    raw = record(0)
    raw["app"]["steam"]["appId"] = AID
    originals = [{**raw, "timestamp": raw["timestamp"] + i} for i in range(3)]

    def publish_rows(rows):
        path, source = archive(tmp_path, rows)
        with disposable_area() as area:
            build_restricted(path, area, source, now=NOW)
            cache_path(db.path).mkdir(exist_ok=True)
            shutil.copyfile(
                area.path / "licensed-cache/reports.sqlite3",
                cache_path(db.path) / "reports.sqlite3",
            )

    publish_rows(originals)
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        last = c.execute("SELECT last_observed FROM compatibility_rules").fetchone()[0]
    unknown = {
        **raw,
        "timestamp": raw["timestamp"] + 50,
        "responses": {**raw["responses"], "verdict": "unknown"},
    }
    publish_rows([*originals, unknown])
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        assert c.execute("SELECT last_observed FROM compatibility_rules").fetchone()[0] == last
    publish_rows([{**r, "responses": {**r["responses"], "verdict": "no"}} for r in originals])
    assert rules.evaluate(token, 1) == 0
    publish_rows([*originals, {**unknown, "responses": {**raw["responses"], "verdict": "no"}}])
    assert rules.evaluate(token, 1) == 1
    assert CompatibilityAlerts(store, auth).evaluate(token, 1) == 0


@pytest.mark.parametrize(
    "initial,newer,older",
    [
        (Answer.YES, Answer.YES, Answer.NO),
        (Answer.NO, Answer.NO, Answer.YES),
    ],
)
def test_mixed_change_requires_new_opposing_source_evidence(ready, initial, newer, older):
    db, store, auth, token, _, _, _ = ready
    now = int(auth.clock())
    originals = [replace(r(configured=initial), stamp=now - 300 + i) for i in range(3)]
    cache = cache_path(db.path)
    build_synthetic(originals, cache)
    rules = enable(ready)
    assert rules.evaluate(token, 1) == 0
    # A newly published old opposing answer plus a newer supporting answer does
    # not provide newer opposing evidence for a mixed-compatibility event.
    old_opposite = replace(r(configured=older), stamp=now - 400)
    new_support = replace(r(configured=newer), stamp=now - 10)
    build_synthetic([*originals, old_opposite, new_support], cache)
    assert rules.evaluate(token, 1) == 0
    with db.transaction() as c:
        assert c.execute("SELECT baseline FROM compatibility_rules").fetchone()[0] == (
            "favorable" if initial == Answer.YES else "unfavorable"
        )

    with db.transaction() as c:
        assert c.execute("SELECT last_observed FROM compatibility_rules").fetchone()[0] == now - 10
    # A newer dataset containing intermediate old opposing evidence still cannot notify.
    build_synthetic([*originals, new_support, replace(old_opposite, stamp=now - 20)], cache)
    assert CompatibilityAlerts(store, auth).evaluate(token, 1) == 0
    build_synthetic([*originals, new_support, replace(old_opposite, stamp=now - 1)], cache)
    assert rules.evaluate(token, 1) == 1
