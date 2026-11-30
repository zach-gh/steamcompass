"""Trusted local operator CLI; diagnostics disclose no paths or configuration values."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Never

import uvicorn

from steamcompass import __version__
from steamcompass.config import ConfigError, database_path, load_config
from steamcompass.database import Database, DatabaseError, DatabaseState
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
    commands.add_parser("serve", help="run the development health endpoint on loopback only")
    db = commands.add_parser("db", help="trusted local database lifecycle")
    db.add_argument("--path", type=Path, help="explicit absolute local database file")
    db_subparsers = db.add_subparsers(dest="db_command", required=True)
    db_subparsers.add_parser("init", help="initialize schema")
    db_subparsers.add_parser("migrate", help="apply supported migrations")
    db_subparsers.add_parser("status", help="read-only redacted schema status")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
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
        print("Providers: unavailable in Phase 1B; service readiness: not probed")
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
