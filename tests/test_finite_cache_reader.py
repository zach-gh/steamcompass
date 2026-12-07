"""Finite capability tests use only independently authored schema5 records."""

import hashlib
import json
import os
import shutil
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import asdict, replace

import pytest
from fastapi.testclient import TestClient

from steamcompass.community import cache_path
from steamcompass.config import Settings
from steamcompass.credentials import CredentialError
from steamcompass.library import Browse, browse_data, detail_data
from steamcompass.outcomes import Outcome, classify
from steamcompass.proton_cache import DBCL, ODBL, disposable_area, ordinary_cache_allowed
from steamcompass.qualification_reader import ReaderRefused, _open_reader
from steamcompass.recommendations import Query, Recommendations
from steamcompass.repository import AccessDenied, Store
from steamcompass.restricted_outcomes import END, METHOD, START, build_restricted
from steamcompass.web import create_app
from tests.test_proton_normalization import archive
from tests.test_qualification_execution import Identity
from tools.finite_cache_reader import (
    FIXTURE,
    LIMITS,
    OPERATIONS,
    ReaderAuthority,
    application_fixture,
    qualify,
)
from tools.qualification_runtime import Refused
from tools.restricted_fixture import NOW, record

BUILD = "1" * 40


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rebind(generation, binding):
    binding.update(
        database_bytes=(generation / "reports.sqlite3").stat().st_size,
        database_sha256=digest(generation / "reports.sqlite3"),
        receipt_sha256=digest(generation / "receipt.json"),
    )
    with sqlite3.connect((generation / "reports.sqlite3").as_uri() + "?mode=ro", uri=True) as c:
        binding["manifest_sha256"] = hashlib.sha256(
            c.execute("SELECT value FROM manifest").fetchone()[0].encode()
        ).hexdigest()


@pytest.fixture
def authored(tmp_path):
    raw = record(0)
    raw["app"]["steam"]["appId"] = 3000000
    values = [
        {**raw, "timestamp": raw["timestamp"] + i, "notes": "invented content " + str(i)}
        for i in range(3)
    ]
    path, source = archive(tmp_path, values)
    # Explicit authored identity deliberately exercises ordinary real-shaped refusal.
    source = replace(source, identity="authored:finite-reader")
    g = tmp_path / "generation"
    g.mkdir(mode=0o700)
    with disposable_area() as area:
        build_restricted(path, area, source, now=NOW)
        shutil.copyfile(area.path / "licensed-cache/reports.sqlite3", g / "reports.sqlite3")
    receipt = {
        "source": asdict(source),
        "recipient": {
            "database_license": ODBL,
            "contents_license": DBCL,
            "method_url": METHOD,
            "free_source_and_method_access": True,
            "attribution_visible": True,
            "no_extra_restrictions": True,
            "recipient_process_reviewed": True,
        },
        "selection_enabled": False,
        "schema": 5,
        "reproduction_commit": BUILD,
        "method_access": (
            "Public complete transformation/source method; "
            "no private approval needed for recipient reproduction"
        ),
        "verified": True,
    }
    (g / "receipt.json").write_text(json.dumps(receipt))
    b = {"source": asdict(source), "build_commit": BUILD}
    rebind(g, b)
    for p in g.iterdir():
        p.chmod(0o400)
    db, auth, token, csrf, did = application_fixture(tmp_path / "app", [3000000])
    return g, b, db, auth, token, csrf, did


@contextmanager
def opened(a, **kw):
    g, b, db, *_ = a
    with _open_reader(
        g,
        b,
        db.path,
        guard=kw.pop("guard", lambda: None),
        permission=kw.pop("permission", lambda: None),
        seconds=kw.pop("seconds", 600),
        max_reads=kw.pop("max_reads", 1024),
        max_requests=kw.pop("max_requests", 512),
    ) as reader:
        yield reader


def test_readonly_shared_queries_retention_restart_and_rollback(authored):
    g, b, db, auth, token, _, did = authored
    before = {p.name: digest(p) for p in g.iterdir()}
    for _ in range(2):
        with opened(authored) as reader:
            store = Store(db, _qualification=reader)
            assert browse_data(store, auth, token, "1", Browse())["count"]
            assert (
                detail_data(store, auth, token, "1", 3000000, Browse())["community"]["generation"]
                == "sc-proton-restricted-2022-v1"
            )
            result = Recommendations(store, auth).browse(
                token, "1", Query(device=did, retained=True)
            )
            assert result["count"] == 1
            assert classify(result["games"][0]["evidence"]) == Outcome.FAVORABLE
            with db.transaction() as c:
                reader.attach(c, db.path)
                assert c.execute("PRAGMA report_cache.trusted_schema").fetchone()[0] == 0
                assert not ordinary_cache_allowed(c, "report_cache.")
                with pytest.raises(sqlite3.OperationalError, match="readonly"):
                    c.execute("UPDATE report_cache.manifest SET value=value")
            reader.check()
        with pytest.raises(ReaderRefused):
            store._qualification.check()
    assert detail_data(Store(db), auth, token, "1", 3000000, Browse())["community"] is None
    assert not cache_path(db.path).exists()
    assert {p.name: digest(p) for p in g.iterdir()} == before


@pytest.mark.parametrize(
    "field",
    [
        "database_sha256",
        "receipt_sha256",
        "manifest_sha256",
        "database_bytes",
        "build_commit",
        "source",
    ],
)
def test_exact_binding_refused(authored, field):
    b = authored[1]
    b[field] = 0 if field == "database_bytes" else {} if field == "source" else "0" * len(b[field])
    with pytest.raises(ReaderRefused), opened(authored):
        pass


@pytest.mark.parametrize(
    "field",
    [
        "selection_enabled",
        "schema",
        "verified",
        "source",
        "reproduction_commit",
        "method_access",
        "recipient",
        "extra",
    ],
)
def test_changed_receipt_semantics_even_with_matching_hash(authored, field):
    g, b, *_ = authored
    p = g / "receipt.json"
    r = json.loads(p.read_text())
    p.chmod(0o600)
    r[field] = True if field == "selection_enabled" else "changed"
    p.write_text(json.dumps(r))
    p.chmod(0o400)
    rebind(g, b)
    with pytest.raises(ReaderRefused), opened(authored):
        pass


@pytest.mark.parametrize(
    "problem",
    [
        "missing-database",
        "missing-receipt",
        "symlink-database",
        "symlink-receipt",
        "writable-database",
        "writable-receipt",
        "shared-dir",
        "corrupt",
        "view",
        "index",
        "domain",
        "summary",
        "manifest",
    ],
)
def test_source_path_catalog_and_domain_refusal(authored, problem):
    g, b, *_ = authored
    name = "receipt.json" if problem.endswith("receipt") else "reports.sqlite3"
    p = g / name
    if problem.startswith("missing"):
        p.unlink()
    elif problem.startswith("symlink"):
        target = g.parent / ("moved-" + name)
        p.rename(target)
        p.symlink_to(target)
    elif problem.startswith("writable"):
        p.chmod(0o600)
    elif problem == "shared-dir":
        g.chmod(0o750)
    elif problem == "corrupt":
        p.chmod(0o600)
        p.write_bytes(b"not sqlite")
        p.chmod(0o400)
        b["database_sha256"] = digest(p)
    else:
        p.chmod(0o600)
        with sqlite3.connect(p) as c:
            if problem == "view":
                c.execute("CREATE VIEW extra AS SELECT * FROM observations")
            if problem == "index":
                c.execute("DROP INDEX contextual")
            if problem == "domain":
                c.execute("UPDATE observations SET configured='invalid'")
            if problem == "summary":
                c.execute("UPDATE app_summary SET total=total+1")
            if problem == "manifest":
                c.execute("UPDATE manifest SET value='{}'")
        p.chmod(0o400)
        rebind(g, b)
    with pytest.raises(ReaderRefused), opened(authored):
        pass


@pytest.mark.parametrize(
    "stage",
    [
        "permission",
        "guard",
        "path-replacement",
        "application-replacement",
        "cancel",
        "read-budget",
        "request-budget",
    ],
)
def test_live_authority_loss_cancellation_and_substitution(authored, stage):
    active = [True]

    def guard():
        if not active[0]:
            raise RuntimeError("authored private failure")

    with pytest.raises((ReaderRefused, KeyboardInterrupt)):
        with opened(
            authored,
            guard=guard if stage == "guard" else lambda: None,
            permission=guard if stage == "permission" else lambda: None,
            max_reads=1,
            max_requests=1,
        ) as reader:
            g, b, db, *_ = authored
            if stage in ("permission", "guard"):
                active[0] = False
            elif stage == "path-replacement":
                p = g / "receipt.json"
                saved = p.read_bytes()
                p.unlink()
                p.write_bytes(saved)
                p.chmod(0o400)
            elif stage == "application-replacement":
                old = db.path.with_suffix(".saved")
                db.path.rename(old)
                shutil.copyfile(old, db.path)
                db.path.chmod(0o600)
            elif stage == "cancel":
                raise KeyboardInterrupt
            elif stage == "read-budget":
                with reader.read(db.path):
                    pass
                with reader.read(db.path):
                    pass
            elif stage == "request-budget":
                with reader.request():
                    pass
                with reader.request():
                    pass
            reader.check()
    with pytest.raises(ReaderRefused):
        reader.check()


def test_ui_attribution_profile_isolation_and_no_writes(authored):
    g, b, db, auth, token, csrf, did = authored
    with opened(authored) as reader:
        store = Store(db, _qualification=reader)
        with pytest.raises(AccessDenied):
            browse_data(store, auth, token, "2", Browse())
        with TestClient(
            create_app(Settings(database_path=db.path), _qualification=reader),
            base_url="http://127.0.0.1:8000",
            client=("127.0.0.1", 1),
            cookies={"sc_session": token, "sc_csrf": csrf},
        ) as client:
            for route in (
                "/library?profile=1",
                "/library/3000000?profile=1",
                f"/discover?profile=1&device={did}&retained=yes",
            ):
                r = client.get(route)
                assert r.status_code == 200
                for text in (
                    "Authored qualification fixture",
                    ODBL,
                    DBCL,
                    METHOD,
                    "Dependency lock",
                    "No additional licensed-data restrictions",
                    "statistical confidence",
                    "imported",
                ):
                    assert text in r.text
                assert str(g) not in r.text and str(db.path) not in r.text
            assert client.post("/library/3000000/notes").status_code == 403
            assert client.get("/settings").status_code == 403
        assert reader.notice()["identity"] == "authored:finite-reader"
    with pytest.raises(ReaderRefused):
        create_app(Settings(database_path=db.path), _qualification=reader)


def approval(a, tmp_path):
    g, b, *_ = a
    folder = tmp_path / "authority"
    folder.mkdir(mode=0o700)
    path = folder / "approval.json"
    app = folder / "fresh"
    identity = Identity({"runtime": "authored-reader"})
    d = {
        "format": "steamcompass-finite-reader-v2",
        "authorization_id": "1" * 32,
        "purpose": "C-1-reader",
        "issued": time.time() - 1,
        "expires": time.time() + 3600,
        "identity": identity.identity,
        "scope": {
            "generation": str(g),
            "binding": b,
            "source_choice": "authored",
            "source_contract_reviewed": True,
            "semantic_interval": [START, END],
            "method": METHOD,
            "application_directory": str(app),
            "application_fixture": FIXTURE,
            "library_appids": [3000000],
            "operations": OPERATIONS,
            "limits": LIMITS,
            "execution": {
                "mode": "private-mount-net-pid-v1",
                "original_source": str(g),
                "view": str(folder / "view"),
                "source_directory_identity": [
                    g.stat().st_dev,
                    g.stat().st_ino,
                    os.getuid(),
                    os.getgid(),
                    0o700,
                ],
                "owner_uid": os.getuid(),
                "owner_gid": os.getgid(),
                "host_namespaces": {
                    k: os.readlink("/proc/self/ns/" + k) for k in ("mnt", "net", "pid")
                },
                "host_user_namespace": os.readlink("/proc/self/ns/user"),
                "helper_files": {"/usr/bin/true": "1" * 64},
                "setup_sha256": "1" * 64,
                "operator_exclusive": True,
                "rehearsal_fault": "none",
            },
        },
        "approved": True,
        "approval_file": str(path),
        "ledger_root": str(folder),
    }
    path.write_text(json.dumps(d))
    path.chmod(0o600)
    return path, app, identity, d


def test_durable_consumption_success_and_repeat_refusal(authored, tmp_path):
    p, app, i, d = approval(authored, tmp_path)
    r = qualify(p, authored[0], app, identity=lambda: i)
    assert r["state"] == "complete" and r["rollback_to_no_selected_cache"]
    assert not app.exists()
    with pytest.raises(CredentialError):
        qualify(p, authored[0], app, identity=lambda: i)
    rows = [json.loads(x) for x in next(p.parent.glob("*.jsonl")).read_text().splitlines()]
    assert [x["state"] for x in rows] == ["consumed", "complete"]


@pytest.mark.parametrize("failure", ["operation", "cancel", "authority-loss", "corrupt-source"])
def test_post_consumption_failure_is_permanently_spent(authored, tmp_path, failure):
    p, app, i, d = approval(authored, tmp_path)
    if failure == "corrupt-source":
        q = authored[0] / "receipt.json"
        q.chmod(0o600)
        q.write_text("{}")
        q.chmod(0o400)

    def fail(*args):
        if failure == "authority-loss":
            p.write_text("{}")
            args[0].check()
        if failure == "cancel":
            raise KeyboardInterrupt
        raise RuntimeError("authored private failure")

    with pytest.raises(Refused):
        qualify(p, authored[0], app, identity=lambda: i, operation=fail)
    assert not app.exists()
    rows = next(p.parent.glob("*.jsonl")).read_text()
    assert "consumed" in rows and "stopped" in rows and "private failure" not in rows


@pytest.mark.parametrize(
    "field",
    [
        "identity",
        "approved",
        "purpose",
        "limits",
        "operations",
        "method",
        "semantic_interval",
        "source_choice",
        "application_fixture",
        "library_appids",
    ],
)
def test_approval_scope_refused_without_consumption(authored, tmp_path, field):
    p, app, i, d = approval(authored, tmp_path)
    if field in d:
        d[field] = "changed"
    else:
        d["scope"][field] = "changed"
    p.write_text(json.dumps(d))
    with pytest.raises(Refused):
        ReaderAuthority(p, i, authored[0], app)
    assert not list(p.parent.glob("*.jsonl")) and not app.exists()


def rebuild_authored(a, records):
    g, b, *_ = a
    path, source = archive(g.parent, records)
    source = replace(source, identity="authored:finite-reader")
    with disposable_area() as area:
        build_restricted(path, area, source, now=NOW)
        (g / "reports.sqlite3").chmod(0o600)
        shutil.copyfile(area.path / "licensed-cache/reports.sqlite3", g / "reports.sqlite3")
        (g / "reports.sqlite3").chmod(0o400)
    p = g / "receipt.json"
    r = json.loads(p.read_text())
    r["source"] = asdict(source)
    p.chmod(0o600)
    p.write_text(json.dumps(r))
    p.chmod(0o400)
    b["source"] = asdict(source)
    rebind(g, b)


@pytest.mark.parametrize(
    "case,expected",
    [
        ("favorable", Outcome.FAVORABLE),
        ("negative", Outcome.UNFAVORABLE),
        ("unknown", Outcome.INSUFFICIENT),
        ("limited", Outcome.INSUFFICIENT),
        ("obsolete", Outcome.OBSOLETE),
        ("adverse", Outcome.MIXED),
        ("contradictory", Outcome.INSUFFICIENT),
        ("unsupported", Outcome.CONTEXT_ONLY),
        ("mixed", Outcome.MIXED),
        ("other-gpu", Outcome.MISSING),
        ("variant", Outcome.MISSING),
        ("exact-version", Outcome.MISSING),
    ],
)
def test_capability_reuses_restricted_classifications(authored, case, expected):
    from steamcompass.devices import Devices

    g, b, db, auth, token, csrf, did = authored
    rows = [record(0) for _ in range(3)]
    for i, r in enumerate(rows):
        r["timestamp"] += i
        r["notes"] = "authored distinct " + str(i)
        if case == "negative":
            r["responses"]["verdict"] = "no"
        if case == "unknown":
            r["responses"]["verdict"] = "unknown"
        if case == "limited" and i > 0:
            r["responses"]["verdict"] = "unknown"
        if case == "obsolete":
            r["timestamp"] -= 366 * 86400
        if case == "unsupported":
            r["timestamp"] = START - 1
        if case == "mixed" and i == 2:
            r["responses"]["verdict"] = "no"
    if case in ("adverse", "contradictory"):
        extra = record(0)
        extra["timestamp"] += 10
        extra["responses"].update(
            installs="no",
            opens="unknown",
            startsPlay="unknown",
            verdict="unknown" if case == "adverse" else "yes",
        )
        rows.append(extra)
    rebuild_authored(authored, rows)
    if case in ("other-gpu", "variant", "exact-version"):
        values = {
            "os": "linux",
            "gpu": "nvidia" if case == "other-gpu" else "amd",
            "execution": "proton",
            "variant": "experimental" if case == "variant" else "official",
        }
        if case == "exact-version":
            values["proton_version"] = "9.0-1"
        did = Devices(Store(db), auth).put(
            token, 1, "Different selected host", "linux-desktop", values
        )
    with opened(authored) as reader:
        result = Recommendations(Store(db, _qualification=reader), auth).browse(
            token, "1", Query(device=did, retained=True, uncertainty="explore")
        )
        game = (
            next(x for x in result["games"] if x["appid"] == 3000000) if result["games"] else None
        )
        # Adverse/mixed paths can be excluded by the existing ranking policy.
        with db.transaction() as c:
            from steamcompass.devices import execution, get_device
            from steamcompass.library import joins
            from steamcompass.recommendations import community_projection

            joins(c, Store(db, _qualification=reader))
            ev = community_projection(
                c, 1, execution(c, 1, get_device(c, 1, did)), auth.clock(), _qualification=reader
            ).get(3000000)
        assert classify(ev) == expected
        if expected == Outcome.FAVORABLE:
            assert game and game["components"]["community"] == 25


def test_personal_precedence_host_selection_aging_and_no_alerts(authored):
    from steamcompass.compatibility_alerts import CompatibilityAlerts
    from steamcompass.devices import Devices, execution, get_device, stamp

    g, b, db, auth, token, csrf, did = authored
    service = Devices(Store(db), auth)
    stream = service.put(token, 1, "Invented stream", "streaming", {}, did)
    hand = service.put(token, 1, "Invented handheld", "handheld", {"os": "linux", "gpu": "amd"})
    with opened(authored) as reader:
        store = Store(db, _qualification=reader)
        rank = Recommendations(store, auth)
        assert rank.browse(token, "1", Query(device=stream, retained=True))["count"] == 1
        assert rank.browse(token, "1", Query(device=hand, retained=True))["count"] == 0
        with db.transaction(write=True) as c:
            current = stamp(get_device(c, 1, did), execution(c, 1, get_device(c, 1, did)))
            c.execute(
                "INSERT INTO device_experience VALUES(?,?,?,?,?,?,?,?)",
                (
                    1,
                    3000000,
                    did,
                    "avoid",
                    "authored note",
                    "2026-12-06T00:00:00+00:00",
                    current,
                    1,
                ),
            )
        assert rank.browse(token, "1", Query(device=did, retained=True))["count"] == 0
        saved = reader.manifest["coverage"]
        auth.clock = lambda: NOW + 500 * 86400
        with db.transaction() as c:
            reader.attach(c, db.path)
            from steamcompass.recommendations import community_projection

            ev = community_projection(
                c, 1, execution(c, 1, get_device(c, 1, did)), auth.clock(), _qualification=reader
            )[3000000]
            assert classify(ev) == Outcome.OBSOLETE
        assert reader.manifest["coverage"] == saved
        with pytest.raises(ReaderRefused):
            CompatibilityAlerts(store, auth).evaluate(token, 1)
        with db.transaction() as c:
            assert c.execute("SELECT count(*) FROM notification_events").fetchone()[0] == 0


def test_retained_sqlite_connection_closed_after_lease(authored):
    db = authored[2]
    c = sqlite3.connect(db.path.as_uri() + "?mode=ro", uri=True)
    with opened(authored) as reader:
        reader.attach(c, db.path)
        assert c.execute("SELECT count(*) FROM report_cache.observations").fetchone()[0]
    with pytest.raises(sqlite3.ProgrammingError):
        c.execute("SELECT * FROM report_cache.manifest")


@pytest.mark.parametrize(
    "clockcase", ["expired", "future", "nan", "too-long", "rollback", "runtime-loss"]
)
def test_clock_and_runtime_fail_closed(authored, tmp_path, clockcase):
    p, app, i, d = approval(authored, tmp_path)
    if clockcase == "expired":
        d["expires"] = time.time() - 1
    if clockcase == "future":
        d["issued"] = time.time() + 10
    if clockcase == "nan":
        d["issued"] = float("nan")
    if clockcase == "too-long":
        d["expires"] = time.time() + 90000
    p.write_text(json.dumps(d))
    if clockcase in ("rollback", "runtime-loss"):
        a = ReaderAuthority(p, i, authored[0], app)
        if clockcase == "rollback":
            a.last = time.time() + 5
        else:
            i.unchanged = lambda: (_ for _ in ()).throw(Refused())
        with pytest.raises(Refused):
            a.check()
    else:
        with pytest.raises((Refused, ValueError)):
            ReaderAuthority(p, i, authored[0], app)
    assert not list(p.parent.glob("*.jsonl"))


def test_cleanup_failure_never_records_completion(authored, tmp_path, monkeypatch):
    p, app, identity, _ = approval(authored, tmp_path)

    def blocked_cleanup(path):
        raise OSError("authored cleanup failure")

    monkeypatch.setattr("tools.finite_cache_reader.shutil.rmtree", blocked_cleanup)
    with pytest.raises(Refused):
        qualify(p, authored[0], app, identity=lambda: identity)
    rows = [json.loads(x) for x in next(p.parent.glob("*.jsonl")).read_text().splitlines()]
    assert [x["state"] for x in rows] == ["consumed", "stopped"]
    assert app.exists()  # Retained for precise review; never report completed cleanup.


@pytest.mark.parametrize("mixed", [False, True])
def test_licensed_display_labels_preserve_negative_ranking_policy(authored, monkeypatch, mixed):
    from steamcompass import recommendations

    rows = [record(0) for _ in range(3)]
    for index, row in enumerate(rows):
        row["timestamp"] += index
        row["notes"] = "authored distinct " + str(index)
        row["responses"]["verdict"] = "yes" if mixed and index == 0 else "no"
    rebuild_authored(authored, rows)
    original = recommendations.assess

    def licensed_display(row, evidence, current_stamp, **kwargs):
        return original(row, evidence, current_stamp, _licensed=True)

    monkeypatch.setattr(recommendations, "assess", licensed_display)
    _, _, db, auth, token, _, did = authored
    with opened(authored) as reader:
        result = Recommendations(Store(db, _qualification=reader), auth).browse(
            token, "1", Query(device=did, retained=True, uncertainty="explore")
        )
        assert 3000000 not in [game["appid"] for game in result["games"]]


@pytest.fixture(autouse=True)
def authored_unit_runner(monkeypatch):
    """Mock enclosure only for unit tests; actual kernel rehearsal is separate evidence."""
    from contextlib import contextmanager

    from tools.finite_cache_reader import execute_body

    @contextmanager
    def asgi(app, token, csrf):
        with TestClient(
            app,
            base_url="http://127.0.0.1:18182",
            client=("127.0.0.1", 1),
            cookies={"sc_session": token, "sc_csrf": csrf},
        ) as client:

            def get(route):
                response = client.get(route)
                return response.status_code, response.text

            yield get

    def unit_run(authorization, source, application, operation, record):
        assert authorization.data["scope"]["source_choice"] == "authored"

        def proof(scope):
            return {
                "kernel_verified": True,
                "authored_unit_mock": True,
                "mode": "unit-ASGI-network-guard",
            }

        result = execute_body(
            authorization,
            source,
            application,
            operation,
            http_factory=asgi,
            confinement_check=proof,
        )
        result["source_before_after"].update(namespace_exited=True, view_teardown_verified=True)
        result["http_transport"] = "authored unit ASGI; kernel enclosure mocked"
        return result

    monkeypatch.setattr("tools.finite_cache_reader.namespace_run", unit_run)
