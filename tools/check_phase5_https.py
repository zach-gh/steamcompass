"""Disposable loopback TLS proxy and actual Chromium; no host trust/DNS/proxy changes."""

import base64
import hashlib
import http.client
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from playwright.sync_api import expect, sync_playwright

from steamcompass.auth import Auth
from steamcompass.database import Database

ROOT = Path(__file__).resolve().parents[1]
HOST = "compass.example.test"
ORIGIN = "https://" + HOST
BACKEND = 18183
TLS_PORT = 18443


def certificate(root):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = root / "tls.pem", root / "tls-key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert_path.chmod(0o600)
    key_path.chmod(0o600)
    spki = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return cert_path, key_path, base64.b64encode(hashlib.sha256(spki).digest()).decode()


class QuietServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass  # Test intentionally aborts a TLS connection during wrong-identity validation.


class Proxy(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        if self.headers.get_all("Host") != [HOST]:
            self.send_error(400)
            return
        length = self.headers.get("Content-Length", "0")
        if not length.isdecimal() or int(length) > 16384:
            self.send_error(413)
            return
        headers = {
            k: v
            for k, v in self.headers.items()
            if k.lower()
            not in {
                "host",
                "forwarded",
                "connection",
                "transfer-encoding",
                "x-real-ip",
                "remote-user",
                "x-remote-user",
                "x-auth-request-user",
                "x-authenticated-user",
            }
            and not k.lower().startswith("x-forwarded-")
        }
        headers.update(
            {
                "Host": HOST,
                "X-Forwarded-Host": HOST,
                "X-Forwarded-Proto": "https",
                "X-Forwarded-For": self.client_address[0],
            }
        )
        backend = http.client.HTTPConnection("127.0.0.1", BACKEND, timeout=10)
        try:
            body = self.rfile.read(int(length)) if int(length) else None
            backend.request(self.command, self.path, body, headers)
            response = backend.getresponse()
            body = response.read()
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in {
                    "content-length",
                    "connection",
                    "transfer-encoding",
                    "server",
                    "date",
                }:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        finally:
            backend.close()


@contextmanager
def backend(config):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "tests/network_guard"))
    process = subprocess.Popen(
        [sys.executable, "-m", "steamcompass", "--config", str(config), "serve"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError("Synthetic HTTPS backend stopped")
            try:
                conn = http.client.HTTPConnection("127.0.0.1", BACKEND, timeout=1)
                conn.request("GET", "/health")
                if conn.getresponse().status == 200:
                    break
            except OSError:
                time.sleep(0.05)
            finally:
                conn.close()
        else:
            raise RuntimeError("Synthetic backend startup timeout")
        try:
            yield
        except BaseException:
            process.terminate()
            _, error = process.communicate(timeout=15)
            print(error.decode()[-2500:])
            raise
    finally:
        process.terminate()
        process.wait(timeout=15)
        assert process.returncode in (0, -15)


def main():
    output = Path(os.environ.get("SC_PHASE5_EVIDENCE_DIR", ROOT / "docs/phase-5-evidence"))
    output.mkdir(exist_ok=True)
    report = {
        "scope": "authored disposable TLS/proxy, no real credentials/data or deployment",
        "checks": [],
        "screenshots": [],
        "external_requests": 0,
        "browser_errors": 0,
    }
    with TemporaryDirectory(prefix="sc-phase5-https-") as temp:
        root = Path(temp)
        for name in ("data", "keys"):
            (root / name).mkdir(mode=0o700)
        db = Database(root / "data/app.sqlite3")
        db.initialize()
        config = root / "config.toml"
        config.write_text(f'''[server]
port={BACKEND}
runtime_mode="production"
canonical_origin="{ORIGIN}"
trusted_proxy="127.0.0.1"
[database]
path="{db.path}"
[credentials]
directory="{root / "keys"}"
''')
        config.chmod(0o600)
        cert, key, pin = certificate(root)
        proxy = QuietServer(("127.0.0.1", TLS_PORT), Proxy)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert, key)
        proxy.socket = context.wrap_socket(proxy.socket, server_side=True)
        thread = threading.Thread(target=proxy.serve_forever, daemon=True)
        password = secrets.token_urlsafe(32) + " invented"
        bootstrap = Auth(db).issue_bootstrap()
        try:
            with backend(config), sync_playwright() as pw:
                thread.start()
                trust = ssl.create_default_context(cafile=str(cert))
                with socket.create_connection(("127.0.0.1", TLS_PORT), timeout=3) as raw:
                    with trust.wrap_socket(raw, server_hostname=HOST) as secured:
                        assert secured.version() in ("TLSv1.2", "TLSv1.3")
                try:
                    with socket.create_connection(("127.0.0.1", TLS_PORT), timeout=3) as raw:
                        trust.wrap_socket(raw, server_hostname="wrong.example.test")
                    raise AssertionError("wrong TLS identity accepted")
                except ssl.SSLCertVerificationError:
                    pass
                report["checks"].append(
                    "TLS chain and exact hostname verified; wrong identity refused"
                )
                # Trust only this ephemeral key in this disposable browser process.
                # No blanket ignore_https_errors, global CA installation or system DNS edit.
                browser = pw.chromium.launch(
                    args=[
                        "--no-proxy-server",
                        "--host-resolver-rules=MAP " + HOST + ":443 127.0.0.1:" + str(TLS_PORT),
                        "--ignore-certificate-errors-spki-list=" + pin,
                    ]
                )
                for javascript in (True, False):
                    ctx = browser.new_context(
                        java_script_enabled=javascript, reduced_motion="reduce"
                    )
                    blocked, errors = [], []
                    ctx.route(
                        "**/*",
                        lambda route, blocked=blocked: (
                            route.continue_()
                            if route.request.url.startswith(ORIGIN + "/")
                            else (blocked.append(True), route.abort())
                        ),
                    )
                    page = ctx.new_page()
                    page.on("pageerror", lambda _, errors=errors: errors.append(True))
                    if javascript:
                        page.goto(ORIGIN + "/setup")
                        page.get_by_label("Bootstrap token").fill(bootstrap)
                        page.get_by_label("Username", exact=True).fill("operator")
                        page.get_by_label("Create a password", exact=True).fill(password)
                        page.get_by_role("button", name="Create administrator").click()
                        page.wait_for_url(ORIGIN + "/login")
                    page.goto(ORIGIN + "/login")
                    page.get_by_label("Username", exact=True).fill("operator")
                    page.get_by_label("Password", exact=True).fill(password)
                    page.get_by_role("button", name="Sign in", exact=True).click()
                    page.wait_for_url(ORIGIN + ("/onboarding" if javascript else "/"))
                    if javascript:
                        page.get_by_label("I understand administrator").check()
                        page.get_by_text("Optional: create a consenting Steam profile").click()
                        page.get_by_label("SteamID (optional)").fill("10001")
                        page.get_by_label("The profile owner explicitly").check()
                        page.get_by_label("Explicitly assign this profile").check()
                        page.get_by_role("button", name="Finish local setup").click()
                        page.wait_for_url(ORIGIN + "/login")
                        page.get_by_label("Username", exact=True).fill("operator")
                        page.get_by_label("Password", exact=True).fill(password)
                        page.get_by_role("button", name="Sign in", exact=True).click()
                        page.wait_for_url(ORIGIN + "/")
                    for width, height, label in (
                        (1440, 900, "desktop"),
                        (1280, 800, "handheld"),
                        (390, 844, "mobile"),
                    ):
                        page.set_viewport_size({"width": width, "height": height})
                        for route, name in (
                            ("/settings", "health"),
                            ("/privacy?profile=1", "privacy"),
                            ("/credentials", "credentials"),
                            ("/library?profile=1", "library"),
                        ):
                            response = page.goto(ORIGIN + route)
                            assert response.status == 200, (name, response.status)
                            expect(page.locator("h1")).to_be_visible()
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                            filename = f"https-{'js' if javascript else 'nojs'}-{name}-{label}.png"
                            page.screenshot(path=str(output / filename), animations="disabled")
                            report["screenshots"].append(filename)
                    page.goto(ORIGIN + "/privacy?profile=1")
                    with page.expect_download() as downloaded:
                        page.get_by_role("button", name="Download personal data").click()
                    download = downloaded.value
                    data = json.loads(Path(download.path()).read_bytes())
                    assert data["format"] == "steamcompass-personal-export-v1"
                    # Download is owned by this temporary context and removed on close.
                    cookies = ctx.cookies()
                    assert all(
                        c["secure"]
                        and c["httpOnly"]
                        and c["sameSite"] == "Lax"
                        and c["name"].startswith("__Host-")
                        for c in cookies
                    )
                    page.goto(ORIGIN + "/privacy?profile=1")
                    page.get_by_role("button", name="Revoke consent").click()
                    page.wait_for_url(ORIGIN + "/privacy?profile=1")
                    page.get_by_role("checkbox", name="The owner confirms").check()
                    page.get_by_role("button", name="Record consent").click()
                    page.wait_for_url(ORIGIN + "/privacy?profile=1")
                    # Capture confirmation and backup-status controls, including below-fold
                    # content, at every required viewport without destructive real data.
                    for width, height, label in (
                        (1440, 900, "desktop"),
                        (1280, 800, "handheld"),
                        (390, 844, "mobile"),
                    ):
                        page.set_viewport_size({"width": width, "height": height})
                        page.goto(ORIGIN + "/privacy?profile=1")
                        page.get_by_role(
                            "heading", name="Permanently purge this profile"
                        ).scroll_into_view_if_needed()
                        filename = (
                            f"https-{'js' if javascript else 'nojs'}-confirmation-{label}.png"
                        )
                        page.screenshot(path=str(output / filename), animations="disabled")
                        report["screenshots"].append(filename)
                        page.goto(ORIGIN + "/settings")
                        page.get_by_role(
                            "heading", name="Backup & maintenance health"
                        ).scroll_into_view_if_needed()
                        filename = f"https-{'js' if javascript else 'nojs'}-backup-{label}.png"
                        page.screenshot(path=str(output / filename), animations="disabled")
                        report["screenshots"].append(filename)
                    # Explicit invalid confirmation must leave the profile intact.
                    page.goto(ORIGIN + "/privacy?profile=1")
                    purge_form = page.locator("form").filter(
                        has=page.locator("input[name=kind][value=profile]")
                    )
                    purge_form.locator("input[name=confirmation]").fill("wrong")
                    # Native pattern validation prevents accidental submission.
                    assert not purge_form.locator("input[name=confirmation]").evaluate(
                        "e=>e.checkValidity()"
                    )
                    report["checks"].append(
                        "HTTPS setup/login/privacy/export/consent/cookies "
                        + ("JS" if javascript else "no-JS")
                    )
                    report["external_requests"] += len(blocked)
                    report["browser_errors"] += len(errors)
                    ctx.close()
                browser.close()
                assert report["external_requests"] == report["browser_errors"] == 0
        finally:
            if thread.is_alive():
                proxy.shutdown()
                thread.join(timeout=5)
            proxy.server_close()
    (output / "https-browser.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
