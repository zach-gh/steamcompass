"""Explicit installed-CLI smoke: temporary PTY, guarded child, IPv4 loopback only.

No credentials/tokens/terminal transcript are saved. Never touches port 8000.
"""

import argparse
import json
import os
import pty
import select
import signal
import socket
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener

PROJECT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--executable", type=Path, default=PROJECT / ".venv/bin/steamcompass")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        raise RuntimeError("Choose an unprivileged port")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as preflight:
        preflight.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        preflight.bind(("127.0.0.1", args.port))
    opener = build_opener(ProxyHandler({}))
    secret = "synthetic violet compass preview"  # pragma: allowlist secret - synthetic smoke
    with TemporaryDirectory(prefix="sc-demo-cli-") as directory:
        pid, terminal = pty.fork()
        if pid == 0:
            environment = {
                **os.environ,
                "PYTHONPATH": str(PROJECT / "tests/network_guard"),
                "XDG_CONFIG_HOME": directory,
                "XDG_DATA_HOME": directory,
                "TMPDIR": directory,
            }
            environment.pop("STEAMCOMPASS_CONFIG", None)
            os.execve(
                str(args.executable),
                [str(args.executable), "design-demo", "--port", str(args.port)],
                environment,
            )
        transcript = b""
        sent = False
        exited = False
        login_url = f"http://127.0.0.1:{args.port}/login"
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if select.select([terminal], [], [], 0.1)[0]:
                    try:
                        transcript += os.read(terminal, 16384)
                    except OSError:
                        raise RuntimeError("Installed CLI exited before ready") from None
                    if b"Synthetic demo password (15+ characters):" in transcript and not sent:
                        os.write(terminal, secret.encode() + b"\n")
                        sent = True
                    if b"Application startup complete." in transcript:
                        break
            else:
                raise RuntimeError("Installed CLI startup timed out")
            assert sent and login_url.encode() in transcript
            assert secret.encode() not in transcript
            assert b"Ctrl-C" in transcript and b"Username: explorer" in transcript
            with opener.open(login_url, timeout=3) as result:
                html = result.read().decode()
                assert result.status == 200 and "Welcome back." in html
                assert 'autocomplete="current-password"' in html
            with opener.open(login_url.replace("/login", "/health"), timeout=3) as result:
                assert result.status == 200
            assert list(Path(directory).glob("steamcompass-design-*/concept.sqlite3"))
            os.kill(pid, signal.SIGINT)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                finished, status = os.waitpid(pid, os.WNOHANG)
                if finished:
                    exited = True
                    assert os.waitstatus_to_exitcode(status) == 0
                    break
                time.sleep(0.05)
            assert exited, "Demo did not stop after Ctrl-C signal"
            # Drain remaining PTY output, including any shutdown traceback.
            while select.select([terminal], [], [], 0.1)[0]:
                try:
                    part = os.read(terminal, 16384)
                except OSError:
                    break
                if not part:
                    break
                transcript += part
            assert b"Demo stopped;" in transcript
            assert not any(
                marker in transcript
                for marker in (
                    b"Traceback (most recent call last)",
                    b"CancelledError",
                    b"KeyboardInterrupt",
                )
            )
            assert not list(Path(directory).glob("steamcompass-design-*"))
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as verify:
                # Child's listener is closed; no fallback listener remains.
                verify.settimeout(0.2)
                assert verify.connect_ex(("127.0.0.1", args.port)) != 0
            print(
                json.dumps(
                    {
                        "installed_entry_point": True,
                        "login_url": login_url,
                        "login_http_status": 200,
                        "health_http_status": 200,
                        "hidden_password_prompt": True,
                        "temporary_database_removed": True,
                        "foreground_shutdown": True,
                        "intentional_interrupt_exit_code": 0,
                        "shutdown_traceback": False,
                        "provider_guard": "retained",
                    },
                    indent=2,
                )
            )
        finally:
            if not exited:
                os.kill(pid, signal.SIGTERM)
                os.waitpid(pid, 0)
            os.close(terminal)


if __name__ == "__main__":
    main()
