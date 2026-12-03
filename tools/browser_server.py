"""Explicit test-only foreground loopback process, launched by check_browser.py."""

import argparse
from pathlib import Path

import uvicorn

from steamcompass.config import Settings
from steamcompass.web import create_app

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("--port", type=int, default=18181)
    parser.add_argument("--normal", action="store_true")
    args = parser.parse_args()
    key_directory = args.database.parent / "synthetic-keys"
    if not args.normal:
        key_directory.mkdir(mode=0o700, exist_ok=True)
    uvicorn.run(
        create_app(
            Settings(
                database_path=args.database, port=args.port, credential_directory=key_directory
            ),
            _concept=not args.normal,
        ),
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
        server_header=False,
        log_level="error",
    )
