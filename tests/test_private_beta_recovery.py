"""PB-2/3/4 manual-only worker and clean restore with invented data and isolated test keys."""

import json
import shutil

import pytest

from steamcompass import owner_https
from steamcompass.auth import Auth
from steamcompass.credentials import CredentialError, ProtectedVault
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.migrations import MIGRATIONS, Migration
from steamcompass.recovery import backup, restore, verify
from steamcompass.repository import AccessDenied, Store
from steamcompass.wishlist import Wishlist
from tests.test_daily_use_readiness import confirm_cli
from tests.test_offline_recovery import guarded_subprocess as guarded_subprocess
from tests.test_owner_steam import KEY, connect, restart
from tests.test_owner_steam import owner as owner
from tests.test_owner_steam import transport as transport
from tests.test_phase5_operations import SECRET
from tests.test_phase5_operations import ready as ready


def test_manual_library_reopen_and_recover(
    owner, transport, monkeypatch, tmp_path_factory, guarded_subprocess
):
    tmp_path = tmp_path_factory.mktemp("recovery")
    flow, token, _, clock = owner
    policy = owner_https.OwnerPolicy("offline-manual", clock() + 172800)
    monkeypatch.setattr(owner_https, "reviewed_policy", lambda: policy)
    db = flow.store.database
    wishes = Wishlist(flow.store, flow.auth)
    wishes.add(token, 1, 3100123, {"note": "Restore this note", "tracking": False})
    for kind in ("owned", "recent"):
        connect(owner, kind)
        assert restart(flow).tick() == 1
        clock.advance(3)
    assert len(transport) == 2
    assert restart(flow).tick() == 0
    assert all(s["result"] == "Complete" for s in flow.status(token, 1)["services"][:2])

    snapshots = tmp_path / "snapshots"
    recovered = tmp_path / "recovered"
    rollback = tmp_path / "rollback"
    keys = tmp_path / "separate"
    for folder in (snapshots, recovered, rollback, keys):
        folder.mkdir(mode=0o700)
    with db.transaction() as c:
        library = list(c.execute("SELECT appid FROM library WHERE profile_id=1 ORDER BY appid"))
        assert library
    bundle = backup(db, snapshots)
    verify(bundle)
    assert not (bundle / "keyring.json").exists()
    # A failed upgrade must roll back DDL and leave the previous release usable.
    candidate = Migration(
        len(MIGRATIONS) + 1,
        ("CREATE TABLE beta_probe(id INTEGER)", "SELECT synthetic_failure()"),
    )
    with pytest.raises(DatabaseError):
        db._migrate((*MIGRATIONS, candidate))
    assert db.status() == DatabaseState.INITIALIZED
    assert wishes.detail(token, "1", 3100123)["w"]["note"] == "Restore this note"
    ring = flow.coordinator.vault.path / "keyring.json"
    shutil.copy2(ring, keys / "keyring.json")
    ring.rename(ring.with_suffix(".offline"))
    db.path.rename(db.path.with_suffix(".offline"))

    target = Database(recovered / "library.sqlite3")
    restore(target, bundle, rollback)
    with target.transaction() as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("SELECT maintenance FROM operation_state").fetchone()[0] == 1
        assert not c.execute("SELECT 1 FROM sessions").fetchone()
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        assert not c.execute("SELECT 1 FROM provider_activations WHERE enabled=1").fetchone()
        assert not c.execute("PRAGMA foreign_key_check").fetchone()
        query = "SELECT appid FROM library WHERE profile_id=1 ORDER BY appid"
        assert list(c.execute(query)) == library
    auth = Auth(target, clock=clock)
    with pytest.raises(CredentialError):
        ProtectedVault(target, auth, rollback).dispatch_secret("steam", "api-key", mock=True)
    vault = ProtectedVault(target, auth, keys)
    assert vault.dispatch_secret("steam", "api-key", mock=True).value == KEY
    held, _ = auth.login("explorer", SECRET, "invented")
    with pytest.raises(AccessDenied):
        Wishlist(Store(target), auth).detail(held, "1", 3100123)
    # The fixture has no intervening deletions. Exercise the real offline review path.
    config = tmp_path / "recovered.toml"
    config.write_text(f"[database]\npath = {json.dumps(str(target.path))}\n")
    assert "Local review completed" in confirm_cli(
        ["--config", str(config), "maintenance", "review"], "RECONCILED"
    )
    fresh, _ = auth.login("explorer", SECRET, "invented")
    restored = Wishlist(Store(target), auth).detail(fresh, "1", 3100123)
    assert restored["w"]["note"] == "Restore this note"
    followup = tmp_path / "followup"
    followup.mkdir(mode=0o700)
    verify(backup(target, followup))
    assert len(transport) == 2
