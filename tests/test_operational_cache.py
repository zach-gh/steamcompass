"""Authored-only operational cache build, retention and publication fault checks."""

import json
import sqlite3
import time
from dataclasses import asdict

import pytest

from steamcompass.proton_cache import DBCL, ODBL
from steamcompass.restricted_outcomes import END, METHOD, START
from tests.test_qualification_execution import Identity
from tools.operational_cache import build
from tools.qualification_runtime import Refused
from tools.restricted_fixture import fixture


@pytest.fixture
def prepared(tmp_path):
    store = tmp_path / "store"
    store.mkdir(mode=0o700)

    def make(index):
        folder = tmp_path / str(index)
        folder.mkdir(mode=0o700)
        archive, source, _ = fixture(folder, count=30)
        archive.chmod(0o600)
        identity = Identity({"complete": "authored-cache-runtime"})
        approval = folder / "approval.json"
        data = {
            "format": "steamcompass-operational-cache-v1",
            "authorization_id": f"{index:032x}",
            "purpose": "C-1-build",
            "issued": time.time() - 1,
            "expires": time.time() + 3600,
            "identity": identity.identity,
            "source": asdict(source),
            "archive_bytes": archive.stat().st_size,
            "source_choice": "authored",
            "source_contract_reviewed": True,
            "semantic_interval": [START, END],
            "recipient": {
                "database_license": ODBL,
                "contents_license": DBCL,
                "method_url": METHOD,
                "free_source_and_method_access": True,
                "attribution_visible": True,
                "no_extra_restrictions": True,
                "recipient_process_reviewed": True,
            },
            "approved": True,
            "approval_file": str(approval),
            "ledger_root": str(folder),
            "source_file": str(archive),
            "store": str(store),
            "source_cleanup": True,
        }
        approval.write_text(json.dumps(data))
        approval.chmod(0o600)
        return approval, archive, identity

    return store, make


def test_current_rollback_retention_and_old_reader(prepared):
    store, make = prepared
    old_reader = None
    try:
        for index in range(1, 4):
            approval, archive, identity = make(index)
            result = build(approval, archive, store, identity=lambda identity=identity: identity)
            assert result["state"] == "complete" and result["selection_enabled"] is False
            assert not archive.exists()
            state = json.loads((store / "state.json").read_text())
            assert state["selection_enabled"] is False
            assert len(list(store.glob("gen-*"))) == min(index, 2)
            if index == 1:
                old_reader = sqlite3.connect(
                    (store / state["current"] / "reports.sqlite3").as_uri() + "?mode=ro", uri=True
                )
            assert old_reader.execute("SELECT value FROM manifest").fetchone()
        assert not list(store.glob(".pending-*"))
    finally:
        if old_reader:
            old_reader.close()


@pytest.mark.parametrize("phase", ["before_build", "after_build", "before_publish", "sigterm"])
def test_faults_preserve_current_and_consume_build_ledger(prepared, phase):
    store, make = prepared
    approval, archive, identity = make(1)
    build(approval, archive, store, identity=lambda identity=identity: identity)
    before = (store / "state.json").read_bytes()
    approval, archive, identity = make(2)

    def interrupted(current):
        if phase == "sigterm" and current == "after_build":
            import os
            import signal

            os.kill(os.getpid(), signal.SIGTERM)
        if current == phase:
            raise KeyboardInterrupt

    with pytest.raises(Refused):
        build(
            approval,
            archive,
            store,
            identity=lambda identity=identity: identity,
            checkpoint=interrupted,
        )
    assert (store / "state.json").read_bytes() == before
    assert not archive.exists() and len(list(store.glob("gen-*"))) == 1
    ledger = next(approval.parent.glob("C-1-build-*.jsonl"))
    assert ledger.read_text().endswith('{"state":"stopped"}\n')
    with pytest.raises((OSError, Refused)):
        build(approval, archive, store, identity=lambda identity=identity: identity)


@pytest.mark.parametrize("change", ["rights", "interval", "source", "runtime"])
def test_unreviewed_source_rights_interval_runtime_refused(prepared, change):
    store, make = prepared
    approval, archive, identity = make(1)
    data = json.loads(approval.read_text())
    if change == "rights":
        data["recipient"]["free_source_and_method_access"] = False
    elif change == "interval":
        data["semantic_interval"][1] += 86400
    elif change == "source":
        data["source_choice"] = "November ledger reused"
    else:
        data["identity"] = {"other": "implementation"}
    approval.write_text(json.dumps(data))
    with pytest.raises(Refused):
        build(approval, archive, store, identity=lambda identity=identity: identity)
    assert archive.exists() and not list(store.glob("gen-*"))


def test_atomic_state_publication_failure_restores_previous(prepared, monkeypatch):
    import tools.operational_cache as module

    store, make = prepared
    approval, archive, identity = make(1)
    build(approval, archive, store, identity=lambda: identity)
    previous = (store / "state.json").read_bytes()
    approval, archive, identity = make(2)
    publish = module.publish
    failed = []

    def failure(parent, name, *args, **kwargs):
        if name == "state.json" and not failed:
            failed.append(True)
            raise OSError("authored pointer publication fault")
        return publish(parent, name, *args, **kwargs)

    monkeypatch.setattr(module, "publish", failure)
    with pytest.raises(Refused):
        build(approval, archive, store, identity=lambda: identity)
    assert failed and (store / "state.json").read_bytes() == previous
    assert len(list(store.glob("gen-*"))) == 1 and not archive.exists()
