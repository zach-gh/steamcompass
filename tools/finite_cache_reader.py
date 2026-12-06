"""One consumed, offline finite reader qualification; never an ordinary selection command."""

import json
import os
import re
import secrets
import shutil
import sqlite3
import time
from pathlib import Path

from steamcompass.auth import Auth
from steamcompass.credentials import directory
from steamcompass.database import Database
from steamcompass.design_demo import seed
from steamcompass.devices import Devices
from steamcompass.library import Browse, browse_data, detail_data
from steamcompass.proton_cache import Source
from steamcompass.qualification_reader import _open_reader
from steamcompass.recommendations import Query, Recommendations
from steamcompass.repository import Store
from steamcompass.restricted_outcomes import END, METHOD, START
from tools.execute_qualification import Authority, read_approval, reservation
from tools.qualification_deadlines import hard_deadlines
from tools.qualification_runtime import Refused, attest
from tools.qualification_transport import deadline, termination_scope

OPERATIONS = ["library", "detail", "recommendations", "attribution", "readonly-probe", "rollback"]
LIMITS = {"seconds": 600, "max_reads": 1024, "max_requests": 512, "memory_bytes": 536870912}
FIXTURE = "reviewed-design-demo-v1"


class ReaderAuthority:
    check = Authority.check
    permission = Authority.permission

    def __init__(self, path, identity, generation, application):
        self.path, self.attestation, self.clock = path, identity, time.time
        self.body, self.stamp = read_approval(path)
        from steamcompass.engine_models import bounded_json

        self.data = bounded_json(self.body)
        d = self.data
        if (
            not isinstance(d, dict)
            or set(d)
            != {
                "format",
                "authorization_id",
                "purpose",
                "issued",
                "expires",
                "identity",
                "scope",
                "approved",
                "approval_file",
                "ledger_root",
            }
            or d["format"] != "steamcompass-finite-reader-v1"
            or d["purpose"] != "C-1-reader"
            or d["approved"] is not True
            or d["identity"] != identity.identity
            or not isinstance(d["authorization_id"], str)
            or re.fullmatch(r"[0-9a-f]{32}", d["authorization_id"]) is None
            or d["approval_file"] != str(path)
            or d["ledger_root"] != str(path.parent)
        ):
            raise Refused()
        scope = d["scope"]
        if (
            not isinstance(scope, dict)
            or set(scope)
            != {
                "generation",
                "binding",
                "source_choice",
                "source_contract_reviewed",
                "semantic_interval",
                "method",
                "application_directory",
                "application_fixture",
                "library_appids",
                "operations",
                "limits",
            }
            or scope["generation"] != str(generation)
            or scope["application_directory"] != str(application)
            or scope["application_fixture"] != FIXTURE
            or scope["source_contract_reviewed"] is not True
            or scope["semantic_interval"] != [START, END]
            or scope["method"] != METHOD
            or scope["operations"] != OPERATIONS
            or scope["limits"] != LIMITS
            or application.parent != path.parent
            or not application.is_absolute()
            or application.resolve() != application
            or os.path.lexists(application)
            or generation == application
            or generation.is_relative_to(application)
            or not isinstance(scope["library_appids"], list)
            or not 1 <= len(scope["library_appids"]) <= 32
            or any(type(x) is not int or not 1 <= x <= 2**32 - 1 for x in scope["library_appids"])
            or len(set(scope["library_appids"])) != len(scope["library_appids"])
        ):
            raise Refused()
        b = scope["binding"]
        if (
            not isinstance(b, dict)
            or set(b)
            != {
                "database_bytes",
                "database_sha256",
                "receipt_sha256",
                "manifest_sha256",
                "source",
                "build_commit",
            }
            or type(b["database_bytes"]) is not int
            or not 0 < b["database_bytes"] <= 256 * 1024**2
            or any(
                not isinstance(b[k], str) or re.fullmatch(r"[0-9a-f]{64}", b[k]) is None
                for k in ("database_sha256", "receipt_sha256", "manifest_sha256")
            )
            or not isinstance(b["build_commit"], str)
            or re.fullmatch(r"[0-9a-f]{40}", b["build_commit"]) is None
        ):
            raise Refused()
        source = Source(**b["source"])
        source.validate()
        if scope["source_choice"] == "authored":
            if not source.identity.startswith(("synthetic:", "authored:")):
                raise Refused()
        elif scope["source_choice"] == "G1":
            from tools.qualify_restricted import ARCHIVE, COMMIT, MEMBER_SIZE, SHA

            accepted = json.loads(
                (
                    Path(__file__).resolve().parents[1]
                    / "docs/phase-5-c1-build-i1b-results/generation-binding.json"
                ).read_text()
            )
            if (
                source.identity != "protondb:2026-11"
                or source.commit != COMMIT
                or source.archive != ARCHIVE
                or source.sha256 != SHA
                or source.member_bytes != MEMBER_SIZE
                or b["database_bytes"] != accepted["database_bytes"]
                or b["database_sha256"]
                != accepted["database_sha256_hex_groups_of_8"].replace(" ", "")
                or b["receipt_sha256"]
                != accepted["receipt_sha256_hex_groups_of_8"].replace(" ", "")
                or b["manifest_sha256"]
                != accepted["manifest_value_sha256_hex_groups_of_8"].replace(" ", "")
                or b["build_commit"] != accepted["implementing_commit"].rsplit("/", 1)[1]
            ):
                raise Refused()
        else:
            raise Refused()
        self.last = 0
        self.check()


def application_fixture(path, appids):
    """Only fresh authored users/profiles; specified public AppIDs are invented ownership."""
    path.mkdir(mode=0o700)
    db = Database(path / "application.sqlite3")
    password = secrets.token_urlsafe(32) + " authored"
    seed(db, password)
    auth, store = Auth(db), Store(db)
    token, csrf = auth.login("explorer", password, "synthetic")
    with db.transaction(write=True) as c:
        for aid in appids:
            c.execute(
                "INSERT OR IGNORE INTO games VALUES(?,? ,NULL,'synthetic',"
                "'2026-12-06T00:00:00+00:00')",
                (aid, "Invented qualification game"),
            )
            c.execute(
                "INSERT OR IGNORE INTO library(profile_id,appid,source,"
                "observed_at,snapshot_reference) "
                "VALUES(?,?,'synthetic','2026-12-06T00:00:00+00:00','finite-authored')",
                (1, aid),
            )
    from steamcompass.enrichment import Enrichment, PublicObservation

    for aid in appids:
        Enrichment(store).public(PublicObservation(aid, {"app_type": "game"}, time.time()))
    devices = Devices(store, auth)
    did = devices.put(
        token,
        1,
        "Invented selected host",
        "linux-desktop",
        {"os": "linux", "gpu": "amd", "execution": "proton", "variant": "official"},
    )
    activation = auth.invite(token, "finite-reader", "standard")
    auth.activate(activation, password, "synthetic")
    token, csrf = auth.login("finite-reader", password, "synthetic")
    store.host_operator().assign(auth.resolve(token).user_id, 1)
    token, csrf = auth.login("finite-reader", password, "synthetic")
    return db, auth, token, csrf, did


def exercise(reader, db, auth, token, csrf, did, appids):
    store = Store(db, _qualification=reader)
    browse_data(store, auth, token, "1", Browse())
    for aid in appids:
        detail_data(store, auth, token, "1", aid, Browse())
    Recommendations(store, auth).browse(
        token, "1", Query(device=did, retained=True, uncertainty="explore")
    )
    # Same application-facing connection enforces SQLite read-only before mutation.
    with db.transaction() as c:
        reader.attach(c, db.path)
        try:
            c.execute("UPDATE report_cache.manifest SET value=value")
        except sqlite3.OperationalError as e:
            if "readonly" not in str(e).replace("-", "").lower():
                raise Refused() from None
        else:
            raise Refused()
    from starlette.testclient import TestClient

    from steamcompass.config import Settings
    from steamcompass.web import create_app

    with TestClient(
        create_app(Settings(database_path=db.path), _qualification=reader),
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 1),
        cookies={"sc_session": token, "sc_csrf": csrf},
    ) as client:
        r = client.get("/library?profile=1")
        if (
            r.status_code != 200
            or "Licensed community evidence" not in r.text
            or METHOD not in r.text
        ):
            raise Refused()
        if client.post("/library/1/notes").status_code != 403:
            raise Refused()
    return {
        "library_detail_rank_shared_paths": True,
        "readonly_mutation_rejected": True,
        "attribution_rendered": True,
        "network_requests": 0,
        "notification_deliveries": 0,
    }


def qualify(path, generation, application, *, identity=attest, operation=exercise):
    authorization = ReaderAuthority(path, identity(), generation, application)
    scope = authorization.data["scope"]
    created = False
    owned = None
    with (
        hard_deadlines(),
        deadline(time.monotonic() + 600),
        termination_scope(),
        reservation(path.parent, authorization) as record,
    ):
        try:
            authorization.check()
            with directory(path.parent):
                if os.path.lexists(application):
                    raise Refused()
                application.mkdir(mode=0o700)
                owned = application.stat().st_dev, application.stat().st_ino
                created = True
                # fixture helper requires create-only; reserve parent identity first.
                db, auth, token, csrf, did = application_fixture(
                    application / "authored", scope["library_appids"]
                )
            with _open_reader(
                generation,
                scope["binding"],
                db.path,
                guard=authorization.check,
                permission=authorization.permission,
                seconds=600,
                max_reads=1024,
                max_requests=512,
            ) as reader:
                result = operation(reader, db, auth, token, csrf, did, scope["library_appids"])
            # A new ordinary Store cannot retain the expired capability or source locator.
            ordinary = Store(db)
            with db.transaction() as c:
                from steamcompass.library import joins

                if "report_cache.app_summary" in joins(c, ordinary):
                    raise Refused()
            authorization.check()
        finally:
            if (
                created
                and not application.is_symlink()
                and application.exists()
                and (application.stat().st_dev, application.stat().st_ino) == owned
            ):
                shutil.rmtree(application)
        if os.path.lexists(application):
            raise Refused()
        authorization.check()
        result.update(
            state="complete",
            selection_enabled=False,
            rollback_to_no_selected_cache=True,
            disposable_cleanup_verified=True,
        )
        record(result)
    return result
