"""Explicit test-only foreground loopback process, launched by check_browser.py."""

import argparse
import json
import os
from contextlib import nullcontext
from pathlib import Path

import uvicorn

from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.demo_steam import demo_worker
from steamcompass.web import create_app

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("--port", type=int, default=18181)
    parser.add_argument("--normal", action="store_true")
    parser.add_argument("--steam-demo", action="store_true")
    args = parser.parse_args()
    if args.normal and args.steam_demo:
        parser.error("Steam fixtures require the disposable demo")
    key_directory = args.database.parent / "synthetic-keys"
    if not args.normal:
        key_directory.mkdir(mode=0o700, exist_ok=True)
    app = create_app(
        Settings(database_path=args.database, port=args.port, credential_directory=key_directory),
        _concept=not args.normal,
    )
    metadata_path = os.environ.get("SC_BROWSER_METADATA_EVIDENCE")
    if metadata_path:
        # Explicit disposable test process only. Never capture bodies, query strings,
        # cookies, CSRF, credentials or arbitrary headers.
        @app.middleware("http")
        async def observed_metadata(request, call_next):
            response = await call_next(request)
            if request.method == "POST":
                keys = ("origin", "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest")
                record = {
                    "path": request.url.path,
                    "status": response.status_code,
                    "metadata": {k: request.headers.getlist(k) for k in keys},
                }
                with Path(metadata_path).open("a") as handle:
                    handle.write(json.dumps(record) + "\n")
            return response

    with demo_worker(Database(args.database), key_directory) if args.steam_demo else nullcontext():
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            access_log=False,
            server_header=False,
            log_level="error",
        )
