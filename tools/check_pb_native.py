"""Offline process rehearsal. Only manufactured identities and a temporary loopback listener."""

import argparse
import base64
import hashlib
import http.client
import os
import secrets
import socket
import ssl
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from playwright.sync_api import sync_playwright

from steamcompass.auth import Auth
from steamcompass.config import load_config
from steamcompass.database import Database
from tools.pb_certificate import HOST

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def process(command):
    with subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as task:
        try:
            yield task
        finally:
            if task.poll() is None:
                task.terminate()
                try:
                    task.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    task.kill()
                    raise


def exercise(root, runtime):
    launcher = ["/usr/bin/python3", "-I", "-S", "-B", str(runtime / "run.py")] if runtime else None

    def command(tool, *args):
        if launcher:
            return [*launcher, tool, *args]
        module = {
            "app": "steamcompass",
            "layout": "tools.check_private_beta",
            "certificate": "tools.pb_certificate",
        }[tool]
        return [sys.executable, "-m", module, *args]

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = root / "config.toml"
    tls = root / "tls"
    for name in ("tls", "data", "keys", "snapshots"):
        (root / name).mkdir(mode=0o700)
    config.write_text(
        (ROOT / "examples/private-beta.toml")
        .read_text()
        .replace("/var/lib/steamcompass", str(root))
        .replace("8443", str(port))
    )
    origin = load_config(config).settings.canonical_origin
    cli = command("app", "--config", config)
    for cmd in (command("layout", config), command("certificate", tls), [*cli, "db", "init"]):
        subprocess.run(cmd, check=True, timeout=20, stdout=subprocess.DEVNULL)
    db = Database(root / "data" / "library.sqlite3")
    bootstrap = Auth(db).issue_bootstrap()
    password = secrets.token_urlsafe(32)
    context = ssl.create_default_context(cafile=str(tls / "ca.pem"))
    cert = x509.load_pem_x509_certificate((tls / "server.pem").read_bytes())
    spki = cert.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()

    def status(headers=None, trust=context):
        request = http.client.HTTPSConnection(HOST, port, timeout=3, context=trust)
        try:
            request.sock = trust.wrap_socket(
                socket.create_connection(("127.0.0.1", port), timeout=3), server_hostname=HOST
            )
            request.request("GET", "/health", headers=headers or {})
            return request.getresponse().status
        finally:
            request.close()

    @contextmanager
    def services():
        with process([*cli, "worker"]) as worker, process([*cli, "serve"]) as web:
            for _ in range(150):
                assert web.poll() is None and worker.poll() is None, "native process exited"
                try:
                    assert status() == 200
                    break
                except ConnectionRefusedError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("native start timeout")
            yield
            assert worker.poll() is None and web.poll() is None

    with sync_playwright() as pw:
        brave = Path("/opt/brave-origin-bin/brave")
        browser = pw.chromium.launch(
            executable_path=str(brave) if brave.is_file() else None,
            env={"HOME": str(root), "PATH": os.defpath},
            args=[
                "--disable-background-networking",
                "--no-proxy-server",
                f"--host-resolver-rules=MAP {HOST} 127.0.0.1, MAP * ~NOTFOUND",
                "--ignore-certificate-errors-spki-list=" + pin,
            ],
        )
        ctx = browser.new_context(service_workers="block")
        ctx.route(
            "**/*",
            lambda route: (
                route.continue_() if route.request.url.startswith(origin + "/") else route.abort()
            ),
        )
        page = ctx.new_page()
        page.set_default_timeout(8000)
        with services():
            try:
                status(trust=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
            except ssl.SSLCertVerificationError:
                pass
            else:
                raise AssertionError("untrusted certificate accepted")
            for headers in (
                {"Host": "localhost"},
                {"X-Forwarded-Proto": "https"},
                {"X-Real-IP": "127.0.0.1"},
            ):
                assert status(headers) == 400
            for extra in (["serve"], ["worker", "--once"]):
                assert (
                    subprocess.run([*cli, *extra], capture_output=True, timeout=15).returncode == 3
                )
            page.goto(origin + "/setup")
            page.locator("#token").fill(bootstrap)
            page.locator("#username").fill("explorer")
            page.locator("#password").fill(password)
            page.get_by_role("button", name="Create administrator").click()
            page.wait_for_url(origin + "/login")
            page.locator("#username").fill("explorer")
            page.locator("#password").fill(password)
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_url(origin + "/onboarding")
            page.locator("input[name=privacy]").check()
            page.get_by_role("button", name="Finish local setup").click()
            page.wait_for_url(origin + "/")
            page.wait_for_load_state("networkidle")
            assert {"__Host-sc_session", "__Host-sc_csrf"} <= {
                item["name"] for item in ctx.cookies() if item["secure"] and item["httpOnly"]
            }
            page.goto(origin + "/credentials")
            with page.expect_response(
                lambda r: r.request.method == "POST" and r.url.endswith("/credentials")
            ) as response:
                page.get_by_role("button", name="Initialize keyring").click()
            assert response.value.status == 200
            page.wait_for_load_state("networkidle")
            assert (root / "keys/keyring.json").is_file()
            subprocess.run(
                [*cli, "backup", "create", "--destination", root / "snapshots"],
                stdout=subprocess.DEVNULL,
                timeout=20,
                check=True,
            )
        with services():
            page.goto(origin + "/")
            page.wait_for_url(origin + "/")
            page.wait_for_load_state("networkidle")
            page.locator('form[action="/logout"] button:visible').first.click()
            page.wait_for_url(origin + "/login")
            page.goto(origin + "/")
            page.wait_for_url(origin + "/login")
            page.wait_for_load_state("networkidle")
        browser.close()
    assert db.status().value == "initialized"
    print("Native loopback TLS, origin, duplicate rejection, bootstrap, restart and logout passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path)
    os.umask(0o077)
    with TemporaryDirectory() as folder:
        exercise(Path(folder), parser.parse_args().runtime)
