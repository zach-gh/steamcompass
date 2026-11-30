"""Explicit test-only foreground loopback process, launched by check_browser.py."""

import sys
from pathlib import Path

import uvicorn

from steamcompass.config import Settings
from steamcompass.web import create_app

if __name__ == "__main__":
    uvicorn.run(
        create_app(Settings(database_path=Path(sys.argv[1]), port=18181), _concept=True),
        host="127.0.0.1",
        port=18181,
        proxy_headers=False,
        access_log=False,
        server_header=False,
        log_level="error",
    )
