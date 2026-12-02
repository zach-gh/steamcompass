"""Trusted local operator CLI; diagnostics disclose no paths or configuration values."""

import argparse
import getpass
import os
import stat
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Never

import uvicorn

from steamcompass import __version__
from steamcompass.config import ConfigError, database_path, load_config
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.engine_models import Outcome
from steamcompass.imports import commit, preview, read_import
from steamcompass.jobs import Jobs
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Store
from steamcompass.web import create_app


class SafeParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        # argparse may include unrecognized argument values in its error message.
        self.exit(2, "Invalid command arguments; run steamcompass --help\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = SafeParser(prog="steamcompass", description="SteamCompass foundation CLI")
    parser.add_argument("--version", action="version", version=f"SteamCompass {__version__}")
    parser.add_argument("--config", type=Path, help="select a non-secret TOML file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("config-check", help="validate non-secret configuration")
    commands.add_parser("status", help="show local foundation status (no server probe)")
    commands.add_parser("serve", help="run protected development application on loopback only")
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
            auth_service = Auth(Database(database_path(config.settings)))
            if args.operation == "bootstrap":
                if (
                    input(
                        "Display a one-time bootstrap token in this trusted terminal? "
                        "Type DISPLAY: "
                    )
                    != "DISPLAY"
                ):
                    return 2
                print(auth_service.issue_bootstrap())
            else:
                name = input("Local username to explicitly recover/activate: ")
                secret = getpass.getpass("New password: ")
                if secret != getpass.getpass("Confirm password: "):
                    raise AuthError()
                auth_service.recover(name, secret)
                print("Password recovered; existing sessions revoked")
            return 0
        except DemoStartupError as exc:
            print(str(exc), file=sys.stderr)
            return 4
        except ConfigError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        except (AuthError, PasswordPolicy, DatabaseError) as exc:
            print(str(exc), file=sys.stderr)
            return 3
    if args.command == "wishlist":
        from steamcompass.auth import Auth
        from steamcompass.wishlist import MAX_IMPORT, Wishlist, parse_import

        try:
            store = Store(Database(database_path(config.settings)))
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
            rows = parse_import(body, args.file.suffix.lower().removeprefix("."))
            if args.commit:
                Wishlist(store, Auth(store.database)).commit_trusted(actor, args.profile, rows)
                print(f"Committed {len(rows)} local Wishlist add/update records")
            else:
                print(f"Validated {len(rows)} local Wishlist records; no changes committed")
            return 0
        except (ValidationError, AccessDenied, OSError):
            print("Wishlist input or profile access rejected", file=sys.stderr)
            return 2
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
                jobs = Jobs(store, settings=config.settings)
                count = jobs.recover() if args.operation == "recover" else jobs.tick()
                print(f"Synchronization operations: {count}; live dispatch disabled")
                return 0
            if args.operator_user is None or args.profile is None:
                raise ValidationError(
                    "explicit host execution identity and target profile required"
                )
            actor = store.trusted_actor(args.operator_user)
            if args.command == "import":
                result = read_import(args.file, time.time())
                summary = preview(store, actor, args.profile, result)
                if args.commit:
                    outcome = commit(store, actor, args.profile, result)
                    if outcome == Outcome.PARTIAL:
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
        except DatabaseError as exc:
            print(str(exc), file=sys.stderr)
            return 4 if exc.state in (DatabaseState.BUSY, DatabaseState.UNAVAILABLE) else 3
    if args.command == "db":
        try:
            database = Database(database_path(config.settings, args.path))
            if args.db_command == "status":
                state = database.status()
                print(f"Database: {state.value}")
                return 0 if state == DatabaseState.INITIALIZED else 3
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
    elif args.command == "config-check":
        print(f"Configuration valid (source: {config.source})")
    elif args.command == "status":
        print(f"SteamCompass {__version__}; foundation only; configuration: {config.source}")
        print("Providers: live dispatch disabled in Phase 1C; service readiness: not probed")
    else:
        uvicorn.run(
            create_app(config.settings),
            host="127.0.0.1",
            port=config.settings.port,
            proxy_headers=False,
            server_header=False,
            access_log=False,
        )
    return 0
