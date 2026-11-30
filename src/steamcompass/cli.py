"""Trusted local operator CLI; diagnostics disclose no paths or configuration values."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from steamcompass import __version__
from steamcompass.config import ConfigError, load_config
from steamcompass.web import create_app


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="steamcompass", description="SteamCompass foundation CLI")
    parser.add_argument("--version", action="version", version=f"SteamCompass {__version__}")
    parser.add_argument("--config", type=Path, help="select a non-secret TOML file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("config-check", help="validate non-secret configuration")
    commands.add_parser("status", help="show local foundation status (no server probe)")
    commands.add_parser("serve", help="run the development health endpoint on loopback only")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    if args.command == "config-check":
        print(f"Configuration valid (source: {config.source})")
    elif args.command == "status":
        print(f"SteamCompass {__version__}; foundation only; configuration: {config.source}")
        print("Providers: unavailable in Phase 1A; service readiness: not probed")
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
