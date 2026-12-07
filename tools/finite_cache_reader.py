"""One consumed, offline finite reader qualification; never an ordinary selection command."""

import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path

from steamcompass.auth import Auth
from steamcompass.credentials import directory
from steamcompass.database import Database
from steamcompass.devices import Devices
from steamcompass.proton_cache import Source
from steamcompass.qualification_reader import _open_reader
from steamcompass.repository import Store
from steamcompass.restricted_outcomes import END, METHOD, START
from tools.execute_qualification import Authority, read_approval, reservation
from tools.qualification_deadlines import hard_deadlines
from tools.qualification_runtime import Refused, attest
from tools.qualification_transport import deadline, termination_scope
from tools.reader_acceptance import exercise, verify_result
from tools.reader_namespace import run as namespace_run

OPERATIONS = ["library", "detail", "recommendations", "attribution", "readonly-probe", "rollback"]
LIMITS = {"seconds": 600, "max_reads": 1024, "max_requests": 512, "memory_bytes": 536870912}
FIXTURE = "finite-reader-public-examples-v2"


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
            or d["format"] != "steamcompass-finite-reader-v2"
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
                "execution",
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
        x = scope["execution"]
        if (
            not isinstance(x, dict)
            or set(x)
            != {
                "mode",
                "original_source",
                "view",
                "source_directory_identity",
                "owner_uid",
                "owner_gid",
                "host_namespaces",
                "host_user_namespace",
                "helper_files",
                "setup_sha256",
                "operator_exclusive",
                "rehearsal_fault",
            }
            or x["mode"] != "private-mount-net-pid-v1"
            or x["original_source"] != str(generation)
            or x["operator_exclusive"] is not True
            or x["rehearsal_fault"] not in ("none", "after-offline-proof", "wait-for-owner-cancel")
            or scope["source_choice"] == "G1"
            and x["rehearsal_fault"] != "none"
            or type(x["owner_uid"]) is not int
            or x["owner_uid"] != os.getuid()
            or type(x["owner_gid"]) is not int
            or x["owner_gid"] != os.getgid()
            or not isinstance(x["source_directory_identity"], list)
            or len(x["source_directory_identity"]) != 5
            or any(type(n) is not int or n < 0 for n in x["source_directory_identity"])
            or x["source_directory_identity"][2:] != [os.getuid(), os.getgid(), 0o700]
            or not isinstance(x["host_namespaces"], dict)
            or set(x["host_namespaces"]) != {"mnt", "net", "pid"}
            or any(not isinstance(v, str) for v in x["host_namespaces"].values())
            or not isinstance(x["host_user_namespace"], str)
            or not isinstance(x["helper_files"], dict)
            or not x["helper_files"]
            or any(
                not Path(k).is_absolute()
                or not isinstance(v, str)
                or re.fullmatch(r"[0-9a-f]{64}", v) is None
                for k, v in x["helper_files"].items()
            )
            or not isinstance(x["setup_sha256"], str)
            or re.fullmatch(r"[0-9a-f]{64}", x["setup_sha256"]) is None
            or not generation.is_absolute()
            or generation.resolve() != generation
        ):
            raise Refused()
        view = Path(x["view"])
        if (
            not view.is_absolute()
            or view.resolve() != view
            or view.parent != path.parent
            or view == application
            or view == path
            or view == generation
            or view.is_relative_to(generation)
            or generation.is_relative_to(view)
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
                scope["library_appids"] != [620, 440, 3000000]
                or source.identity != "protondb:2026-11"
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
    from steamcompass.records import Consent

    db.initialize()
    auth, store = Auth(db), Store(db)
    auth.bootstrap(auth.issue_bootstrap(), "explorer", password, "authored-host")
    for index in range(2):
        store.host_operator().create_profile(
            str(90000000000000001 + index),
            Consent(
                "local.profile",
                "granted",
                "2026-12-06T00:00:00+00:00",
                "privacy-v1",
                "authored-owner-confirmation",
            ),
        )
    with db.transaction(write=True) as c:
        c.execute("UPDATE auth_state SET onboarding=1")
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


def execute_body(
    authorization, generation, application, operation, *, http_factory=None, confinement_check=None
):
    from steamcompass.community import cache_path
    from steamcompass.library import joins
    from steamcompass.qualification_reader import ReaderRefused
    from tools.reader_namespace import file_state

    scope = authorization.data["scope"]
    created = False
    owned = None
    result = None
    before = file_state(generation)
    try:
        authorization.check()
        with directory(application.parent):
            if os.path.lexists(application):
                raise Refused()
            application.mkdir(mode=0o700)
            owned = (application.stat().st_dev, application.stat().st_ino)
            created = True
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
            if operation is exercise:
                kwargs = {"execution_scope": scope["execution"]}
                if http_factory is not None:
                    kwargs["http_factory"] = http_factory
                if confinement_check is not None:
                    kwargs["confinement_check"] = confinement_check
                result = operation(
                    reader, db, auth, token, csrf, did, scope["library_appids"], **kwargs
                )
            else:
                result = operation(reader, db, auth, token, csrf, did, scope["library_appids"])
        try:
            reader.check()
        except ReaderRefused:
            pass
        else:
            raise Refused()
        if not isinstance(result, dict) or not isinstance(result.get("checks"), dict):
            raise Refused()
        result["checks"]["capability_closed"] = True
        ordinary = Store(db)
        with db.transaction() as c:
            if "report_cache.app_summary" in joins(c, ordinary) or cache_path(db.path).exists():
                raise Refused()
        result["checks"]["ordinary_rollback"] = True
        after = file_state(generation)
        if before != after:
            raise Refused()
        result["checks"]["source_unchanged"] = True
        result["source_before_after"] = {"before": before, "after": after, "source_unchanged": True}
        authorization.check()
    finally:
        if (
            created
            and not application.is_symlink()
            and application.exists()
            and (application.stat().st_dev, application.stat().st_ino) == owned
        ):
            shutil.rmtree(application)
    if os.path.lexists(application) or result is None:
        raise Refused()
    result["checks"]["cleanup"] = True
    verify_result(result, teardown=False)
    return result


def qualify(path, generation, application, *, identity=attest, operation=exercise):
    authorization = ReaderAuthority(path, identity(), generation, application)
    if authorization.data["scope"]["source_choice"] == "G1" and (
        operation is not exercise or namespace_run.__module__ != "tools.reader_namespace"
    ):
        raise Refused()
    with (
        hard_deadlines(),
        deadline(time.monotonic() + 600),
        termination_scope(),
        reservation(path.parent, authorization) as record,
    ):
        authorization.check()
        result = namespace_run(authorization, generation, application, operation, record)
        verify_result(result)
        authorization.check()
        result.update(
            state="complete",
            selection_enabled=False,
            rollback_to_no_selected_cache=True,
            disposable_cleanup_verified=True,
        )
        record(result)
    return result


def inside(path, generation, application, intent_path):
    from tools.reader_namespace import identity as file_identity
    from tools.reader_namespace import verify

    body, _ = read_approval(path)
    data = json.loads(body)
    expected = path.parent / (data["authorization_id"] + ".namespace-intent.json")
    if intent_path != expected or intent_path.is_symlink():
        raise Refused()
    intent = json.loads(intent_path.read_text())
    clean = (
        data["scope"]["source_choice"] != "authored" or intent.get("attestation_clean") is not False
    )
    authorization = ReaderAuthority(path, attest(clean=clean), generation, application)
    scope = authorization.data["scope"]
    if (
        intent["execution"] != scope["execution"]
        or intent["approval"] != str(path)
        or intent["application"] != str(application)
    ):
        raise Refused()
    ledger = path.parent / ("C-1-reader-" + authorization.data["authorization_id"] + ".jsonl")
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    if (
        rows[0]["state"] != "consumed"
        or rows[-1]["state"] != "namespace-started"
        or rows[0]["identity"] != authorization.data["identity"]
    ):
        raise Refused()
    with directory(path.parent) as parent:
        fd = os.open(
            authorization.data["authorization_id"] + ".namespace-used",
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=parent,
        )
        try:
            os.write(fd, b"consumed child intent\n")
            os.fsync(fd)
            os.fsync(parent)
        finally:
            os.close(fd)
    proof = verify(scope["execution"])
    proof_path = path.parent / (authorization.data["authorization_id"] + ".isolation-proof.json")
    with proof_path.open("x") as output:
        os.chmod(proof_path, 0o600)
        json.dump(proof, output)
        output.flush()
        os.fsync(output.fileno())
    if scope["execution"]["rehearsal_fault"] == "after-offline-proof":
        raise Refused()
    if scope["execution"]["rehearsal_fault"] == "wait-for-owner-cancel":
        end = time.monotonic() + 10
        while time.monotonic() < end:
            authorization.permission()
            time.sleep(0.1)
        raise Refused()
    view = Path(scope["execution"]["view"])
    if file_identity(view) != scope["execution"]["source_directory_identity"]:
        raise Refused()
    result = execute_body(authorization, view, application, exercise)
    result["state"] = "acceptance_passed"
    return result
