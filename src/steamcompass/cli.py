"""Trusted local operator CLI; diagnostics disclose no paths or configuration values."""

import argparse
import getpass
import os
import stat
import sys
import time
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Never

import uvicorn

from steamcompass import __version__
from steamcompass.config import ConfigError, database_path, load_config
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.engine_models import Outcome
from steamcompass.imports import commit, preview, read_import
from steamcompass.jobs import Jobs
from steamcompass.maintenance import MaintenanceError, service_lock
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Store
from steamcompass.web import create_app


class SafeParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        # argparse may include unrecognized argument values in its error message.
        self.exit(2, "Invalid command arguments; run steamcompass --help\n")


def _database_status(state: DatabaseState) -> None:
    print(f"Database: {state.value}")
    guidance = {
        DatabaseState.ABSENT: "Check config and mounts. Use db init only for a new install.",
        DatabaseState.OUTDATED: (
            "Verify a backup and rollback package. Stop web and worker before db migrate."
        ),
        DatabaseState.NEWER: "Use a compatible newer package. Never downgrade in place.",
        DatabaseState.INVALID: (
            "Preserve the original. Check the selected file and verify a backup "
            "before isolated recovery."
        ),
        DatabaseState.BUSY: "Wait for active writes or maintenance to finish and retry.",
        DatabaseState.UNAVAILABLE: "Check the selected local storage and owner permissions.",
    }
    if state in guidance:
        print(guidance[state])


def main(argv: Sequence[str] | None = None) -> int:
    parser = SafeParser(prog="steamcompass", description="SteamCompass local operator CLI")
    parser.add_argument("--version", action="version", version=f"SteamCompass {__version__}")
    parser.add_argument("--config", type=Path, help="select a non-secret TOML file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("config-check", help="validate non-secret configuration")
    commands.add_parser("status", help="redacted local status (no server probe)")
    commands.add_parser("serve", help="run the explicitly configured protected web application")
    commands.add_parser(
        "credential-recovery", help="offline explicit lost-key discard; protected terminal"
    )
    worker_parser = commands.add_parser(
        "worker", help="explicit supervised local maintenance process"
    )
    worker_parser.add_argument("--once", action="store_true", help="one bounded maintenance tick")
    snapshots = commands.add_parser("backup", help="protected local consistent SQLite snapshots")
    snapshots.add_argument("operation", choices=["create", "verify"])
    snapshots.add_argument("--destination", type=Path)
    snapshots.add_argument("--bundle", type=Path)
    restore_parser = commands.add_parser(
        "restore", help="offline restore; starts in maintenance review"
    )
    restore_parser.add_argument("--bundle", type=Path, required=True)
    restore_parser.add_argument("--rollback-directory", type=Path, required=True)
    maintenance = commands.add_parser("maintenance", help="offline deletion/consent reconciliation")
    maintenance.add_argument("operation", choices=["status", "review"])
    maintenance.add_argument("--purge-profile", type=int, action="append", default=[])
    maintenance.add_argument("--purge-user", type=int, action="append", default=[])
    auth_parser = commands.add_parser("auth", help="trusted terminal bootstrap and recovery")
    auth_parser.add_argument("operation", choices=["bootstrap", "recover"])
    demo = commands.add_parser("design-demo", help="foreground isolated synthetic design concept")
    demo.add_argument(
        "--port",
        type=int,
        default=8765,
        help="IPv4 loopback port, 1024–65535 (default: 8765; no automatic fallback)",
    )
    db = commands.add_parser("db", help="trusted local database lifecycle")
    db.add_argument("--path", type=Path, help="explicit absolute local database file")
    db_subparsers = db.add_subparsers(dest="db_command", required=True)
    db_subparsers.add_parser("init", help="initialize schema")
    db_subparsers.add_parser("migrate", help="apply supported migrations")
    db_subparsers.add_parser("status", help="read-only redacted schema status")
    imports = commands.add_parser("import", help="trusted local manual import")
    imports.add_argument(
        "--operator-user",
        type=int,
        required=True,
        help="persisted execution identity; trusted host only",
    )
    imports.add_argument("--profile", type=int, required=True)
    imports.add_argument("--file", type=Path, required=True)
    imports.add_argument(
        "--commit", action="store_true", help="explicitly apply; default preview only"
    )
    wishlist = commands.add_parser("wishlist", help="trusted local versioned Wishlist import")
    wishlist.add_argument("operation", choices=["import"])
    wishlist.add_argument("--operator-user", type=int, required=True)
    wishlist.add_argument("--profile", type=int, required=True)
    wishlist.add_argument("--file", type=Path, required=True)
    wishlist.add_argument(
        "--commit", action="store_true", help="explicitly commit add/update after validation"
    )
    sync = commands.add_parser("sync", help="redacted synchronization foundation")
    sync.add_argument("operation", choices=["status", "inspect", "recover", "tick", "exercise"])
    sync.add_argument("--operator-user", type=int)
    sync.add_argument("--profile", type=int)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    if args.command == "credential-recovery":
        from steamcompass.credentials import CredentialError, discard_unrecoverable

        if not sys.stdin.isatty() or not sys.stdout.isatty():
            print("Protected interactive terminal required", file=sys.stderr)
            return 2
        if config.settings.credential_directory is None:
            print("Explicit protected credential directory required", file=sys.stderr)
            return 2
        print("Stop web and worker. Prefer restoring the correct separate key recovery copy.")
        print("Discard clears inaccessible ciphertext; existing key files are kept unchanged.")
        confirmation = input("Type DISCARD UNRECOVERABLE CREDENTIALS to explicitly discard: ")
        try:
            discard_unrecoverable(
                Database(database_path(config.settings)),
                config.settings.credential_directory,
                confirmation,
            )
        except (CredentialError, MaintenanceError, DatabaseError):
            print("Protected credential recovery refused", file=sys.stderr)
            return 3
        print("Ciphertext revoked. Restore or quarantine old material before explicit re-entry.")
        return 0
    if args.command == "worker":
        import signal
        import threading

        from steamcompass.operations import Operations, worker_lock
        from steamcompass.owner_steam import owner_worker

        operation_db = Database(database_path(config.settings))
        stopped = threading.Event()
        previous = {
            sig: signal.signal(sig, lambda *_: stopped.set())
            for sig in (signal.SIGINT, signal.SIGTERM)
        }
        try:
            with worker_lock(operation_db.path):
                operations = Operations(
                    operation_db,
                    config.settings.backup_directory,
                    backup_copies=config.settings.backup_copies,
                )
                owner = owner_worker(operation_db, config.settings)
                while not stopped.is_set():
                    operations.tick()
                    if owner is not None and not stopped.is_set():
                        owner.tick()
                    if args.once:
                        break
                    stopped.wait(5)
            return 0
        except (MaintenanceError, DatabaseError):
            print("Worker refused; check protected state and existing worker", file=sys.stderr)
            return 3
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    if args.command in ("backup", "restore", "maintenance"):
        from steamcompass.recovery import RecoveryError, backup, restore, verify
        from steamcompass.stewardship import purge

        operation_db = Database(database_path(config.settings))
        try:
            if args.command == "backup":
                if args.operation == "create" and args.destination:
                    bundle = backup(
                        operation_db, args.destination, retain=config.settings.backup_copies
                    )
                    print("Verified private backup published: " + bundle.name)
                    print(
                        "Same-disk backups do not protect against disk loss. Keep keys separately."
                    )
                elif args.operation == "verify" and args.bundle:
                    manifest = verify(args.bundle)
                    print(
                        f"Backup verified; schema {manifest['schema']}; no keys or active sessions"
                    )
                else:
                    return 2
                return 0
            if args.command == "maintenance" and args.operation == "status":
                with operation_db.transaction() as c:
                    held = c.execute("SELECT maintenance FROM operation_state").fetchone()[0]
                print("Maintenance: " + ("review required" if held else "released"))
                return 0
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                print("Protected interactive terminal required", file=sys.stderr)
                return 2
            if args.command == "restore":
                print(
                    "Stop web and worker. Restore revokes sessions/consent and holds outbound work."
                )
                if (
                    input("Type RESTORE to replace local state with this verified snapshot: ")
                    != "RESTORE"
                ):
                    return 2
                restore(operation_db, args.bundle, args.rollback_directory)
                print("Restored under HOLD. Reconcile later deletion and consent before access.")
                return 0
            print("Compare this snapshot with later operator-held deletion and consent records.")
            print("Purge identities/profiles that must stay deleted. Backups may retain remnants.")
            print("Reconcile changed keys, later spending and longer provider cooldowns.")
            print("Restored consent stays revoked. Providers need fresh reviewed activation.")
            if input("Type RECONCILED only after completing that review: ") != "RECONCILED":
                return 2
            with (
                service_lock(operation_db.path, exclusive=True),
                operation_db.transaction(write=True) as c,
            ):
                if not c.execute("SELECT maintenance FROM operation_state").fetchone()[0]:
                    raise RecoveryError()
                for pid in args.purge_profile:
                    purge(c, "profile", pid, time.time())
                for uid in args.purge_user:
                    purge(c, "user", uid, time.time())
                c.execute(
                    "UPDATE operation_state SET maintenance=0,epoch=epoch+1,reconciled=?",
                    (time.time(),),
                )
            print("Local review completed; all provider/delivery activation remains disabled.")
            return 0
        except (RecoveryError, MaintenanceError, DatabaseError, AccessDenied, ValidationError):
            print(
                "Protected maintenance operation refused; live state was not accepted",
                file=sys.stderr,
            )
            return 3
    if args.command in ("auth", "design-demo"):
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            print("Protected interactive terminal required", file=sys.stderr)
            return 2
        from steamcompass.auth import Auth, AuthError, PasswordPolicy
        from steamcompass.design_demo import DemoStartupError, demo_listener, serve_demo

        try:
            if args.command == "design-demo":
                try:
                    with demo_listener(args.port) as listener:
                        print(
                            f"Reserved IPv4 loopback port {args.port}; isolated synthetic demo.",
                            flush=True,
                        )
                        print(
                            "Choose an uncommon synthetic passphrase; input will be hidden.",
                            flush=True,
                        )
                        secret = getpass.getpass("Synthetic demo password (15+ characters): ")
                        serve_demo(secret, listener)
                except KeyboardInterrupt:
                    # Both context managers have unwound before reporting a clean stop.
                    # Do not catch CancelledError or unexpected application exceptions.
                    print("Demo stopped; reserved socket closed and temporary data removed.")
                return 0
            target_database = Database(database_path(config.settings))
            auth_service = Auth(target_database)
            if args.operation == "bootstrap":
                if (
                    input(
                        "Display a one-time bootstrap token in this trusted terminal? "
                        "Type DISPLAY: "
                    )
                    != "DISPLAY"
                ):
                    return 2
                with service_lock(target_database.path):
                    print(auth_service.issue_bootstrap())
            else:
                name = input("Local username to explicitly recover/activate: ")
                secret = getpass.getpass("New password: ")
                if secret != getpass.getpass("Confirm password: "):
                    raise AuthError()
                with service_lock(target_database.path):
                    auth_service.recover(name, secret)
                print("Password recovered; existing sessions revoked")
            return 0
        except DemoStartupError as exc:
            print(str(exc), file=sys.stderr)
            return 4
        except ConfigError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        except MaintenanceError as exc:
            print(str(exc), file=sys.stderr)
            return 4
        except (AuthError, PasswordPolicy, DatabaseError) as exc:
            print(str(exc), file=sys.stderr)
            return 3
    if args.command == "wishlist":
        from steamcompass.auth import Auth
        from steamcompass.wishlist import MAX_IMPORT, Wishlist, parse_notes

        try:
            store = Store(Database(database_path(config.settings)))
            with service_lock(store.database.path) if args.commit else nullcontext():
                actor = store.trusted_actor(args.operator_user)
                # Authorize before reading an input file, then again in the commit transaction.
                with store.database.transaction() as c:
                    store._authorize(c, actor, args.profile)
                descriptor = os.open(args.file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(descriptor, "rb") as stream:
                    st = os.fstat(stream.fileno())
                    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_IMPORT:
                        raise ValidationError("invalid bounded wishlist input file")
                    body = stream.read(MAX_IMPORT + 1)
                rows = parse_notes(body, args.file.suffix.lower().removeprefix("."))
                if args.commit:
                    Wishlist(store, Auth(store.database)).commit_trusted(actor, args.profile, rows)
            if args.commit:
                print(f"Committed {len(rows)} local Wishlist add/update records")
            else:
                print(f"Validated {len(rows)} local Wishlist records; no changes committed")
            return 0
        except (ValidationError, AccessDenied, OSError):
            print("Wishlist input or profile access rejected", file=sys.stderr)
            return 2
        except MaintenanceError as exc:
            print(str(exc), file=sys.stderr)
            return 4
        except DatabaseError as exc:
            print(str(exc), file=sys.stderr)
            return 4 if exc.state in (DatabaseState.UNAVAILABLE, DatabaseState.BUSY) else 3
    if args.command in ("import", "sync"):
        try:
            if args.command == "sync" and args.operation == "exercise":
                from steamcompass.synthetic import exercise

                print(exercise())
                return 0
            store = Store(Database(database_path(config.settings)))
            if args.command == "sync" and args.operation in ("recover", "tick"):
                with service_lock(store.database.path):
                    jobs = Jobs(store, settings=config.settings)
                    count = jobs.recover() if args.operation == "recover" else jobs.tick()
                print(f"Synchronization operations: {count}; live dispatch disabled")
                return 0
            if args.operator_user is None or args.profile is None:
                raise ValidationError(
                    "explicit host execution identity and target profile required"
                )
            if args.command == "import":
                with service_lock(store.database.path) if args.commit else nullcontext():
                    actor = store.trusted_actor(args.operator_user)
                    result = read_import(args.file, time.time())
                    summary = preview(store, actor, args.profile, result)
                    if (
                        args.commit
                        and commit(store, actor, args.profile, result) == Outcome.PARTIAL
                    ):
                        print(
                            "Manual import committed with conflicts (partial): "
                            f"{summary['valid_records']} valid records; review profile evidence"
                        )
                        return 5
                print(
                    f"Manual import {'committed' if args.commit else 'preview'}: "
                    f"{summary['valid_records']} valid records"
                )
            else:
                actor = store.trusted_actor(args.operator_user)
                jobs = Jobs(store, settings=config.settings)
                print(
                    jobs.health(actor, args.profile)
                    if args.operation == "status"
                    else jobs.inspect(actor, args.profile)
                )
            return 0
        except (ValidationError, AccessDenied):
            print("Operation rejected: check input, identity and profile access", file=sys.stderr)
            return 2
        except MaintenanceError as exc:
            print(str(exc), file=sys.stderr)
            return 4
        except DatabaseError as exc:
            print(str(exc), file=sys.stderr)
            return 4 if exc.state in (DatabaseState.BUSY, DatabaseState.UNAVAILABLE) else 3
    if args.command == "db":
        try:
            database = Database(database_path(config.settings, args.path))
            if args.db_command == "status":
                state = database.status()
                _database_status(state)
                return 0 if state == DatabaseState.INITIALIZED else 3
            if args.db_command == "init":
                database.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            else:
                database.path.lstat()  # An absent database must not create a lock or parent.
            with service_lock(database.path, exclusive=True):
                if args.db_command == "init":
                    database.initialize()
                else:
                    database.migrate()
            print("Database: initialized")
        except ConfigError as exc:
            print(f"Configuration error: {exc}", file=sys.stderr)
            return 2
        except DatabaseError as exc:
            print(str(exc), file=sys.stderr)
            return 4 if exc.state in (DatabaseState.BUSY, DatabaseState.UNAVAILABLE) else 3
        except FileNotFoundError:
            print("Database absent", file=sys.stderr)
            return 3
        except MaintenanceError as exc:
            print(str(exc), file=sys.stderr)
            return 4
        except OSError:
            print("Database unavailable", file=sys.stderr)
            return 4
    elif args.command == "config-check":
        print(f"Configuration valid (source: {config.source})")
    elif args.command == "status":
        print(f"SteamCompass {__version__}; configuration: {config.source}")
        print("Runtime mode: " + config.settings.runtime_mode)
        print("Providers: actual transport closed; service readiness: not probed")
        try:
            operation_db = Database(database_path(config.settings))
        except ConfigError:
            print("Check the configured database path and XDG_DATA_HOME.", file=sys.stderr)
            return 2
        state = operation_db.status()
        if state != DatabaseState.INITIALIZED:
            _database_status(state)
            # A fresh installation can inspect the effective config before db init.
            if state == DatabaseState.ABSENT:
                return 0
            return 4 if state in (DatabaseState.BUSY, DatabaseState.UNAVAILABLE) else 3
        try:
            with operation_db.transaction() as c:
                held = c.execute("SELECT maintenance FROM operation_state").fetchone()[0]
                schedules = list(
                    c.execute("SELECT kind,outcome,last_success FROM maintenance_schedules")
                )
        except DatabaseError as exc:
            _database_status(exc.state)
            return 4 if exc.state in (DatabaseState.BUSY, DatabaseState.UNAVAILABLE) else 3
        _database_status(state)
        print("Maintenance: " + ("review required" if held else "released"))
        if held:
            print("Review restored data and deletions offline with maintenance status.")
        outcomes = {
            "pending",
            "unconfigured",
            "configured",
            "running",
            "successful",
            "failed",
            "interrupted",
            "restored",
        }
        for row in schedules:
            print(
                row["kind"]
                + ": "
                + (row["outcome"] if row["outcome"] in outcomes else "unknown")
                + "; verified success: "
                + ("recorded" if row["last_success"] is not None else "none")
            )
            if row["kind"] == "backup" and row["outcome"] in ("failed", "unconfigured"):
                print(
                    "Check separate backup storage, permissions and free space. Keep prior copies."
                )
    elif config.settings.native_tls_directory is not None:
        from steamcompass.credentials import CredentialError
        from steamcompass.native_tls import serve

        try:
            serve(config.settings)
        except (OSError, ConfigError, CredentialError, MaintenanceError, DatabaseError):
            print(
                "Native startup refused. Check the database, certificate and service status.",
                file=sys.stderr,
            )
            return 3
    else:
        uvicorn.run(
            create_app(config.settings),
            host=config.settings.backend_bind,
            port=config.settings.port,
            proxy_headers=False,
            server_header=False,
            access_log=False,
        )
    return 0
