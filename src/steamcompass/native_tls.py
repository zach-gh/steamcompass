"""Single-process direct HTTPS. No HTTP socket, proxy trust or environment key logging."""

import fcntl
import os
import ssl
from contextlib import ExitStack
from pathlib import Path

import uvicorn

from steamcompass.config import ConfigError, Settings, database_path
from steamcompass.credentials import directory, regular
from steamcompass.database import Database, DatabaseState
from steamcompass.maintenance import service_lock


def context(folder: Path) -> ssl.SSLContext:
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    with ExitStack() as stack:
        parent = stack.enter_context(directory(folder))
        paths = []
        for name in ("server.pem", "server.key"):
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            stack.callback(os.close, fd)
            regular(fd)
            paths.append(f"/proc/self/fd/{fd}")
        tls.load_cert_chain(paths[0], paths[1], password=lambda: b"")
    return tls


def serve(settings: Settings) -> None:
    from steamcompass.web import create_app

    if settings.native_tls_directory is None:
        raise ConfigError("missing native TLS configuration")
    path = database_path(settings)
    with service_lock(path), directory(path.parent) as parent:
        # Separate from the worker and shared maintenance lock. No second web
        # instance on a different port can issue sessions for this installation.
        fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if Database(path).status() != DatabaseState.INITIALIZED:
            raise ConfigError("database requires offline review")
        tls = context(settings.native_tls_directory)
        uvicorn.run(
            create_app(settings),
            host="127.0.0.1",
            port=settings.port,
            workers=1,
            timeout_graceful_shutdown=8,
            proxy_headers=False,
            server_header=False,
            access_log=False,
            log_level="critical",
            ws="none",
            ssl_context_factory=lambda _config, _default: tls,
        )
