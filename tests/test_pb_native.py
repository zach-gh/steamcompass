"""Native PB-1/2 safety boundaries. No system certificates, mounts or listeners."""

import ssl
from dataclasses import replace
from pathlib import Path

import pytest
from cryptography import x509
from fastapi.testclient import TestClient

from steamcompass.config import ConfigError, load_config
from steamcompass.credentials import CredentialError
from steamcompass.database import Database
from steamcompass.native_tls import context, serve
from steamcompass.web import create_app
from tools.check_private_beta import check
from tools.pb_certificate import HOST, issue
from tools.pb_host import check_mapping, offline

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/private-beta.toml"


@pytest.fixture
def local(tmp_path):
    for name in ("data", "keys", "tls", "snapshots"):
        (tmp_path / name).mkdir(mode=0o700)
    file = tmp_path / "native.toml"
    file.write_text(EXAMPLE.read_text().replace("/var/lib/steamcompass", str(tmp_path)))
    return load_config(file).settings


def test_native_layout(local, tmp_path):
    check(local)
    offline(load_config(EXAMPLE).settings)
    with pytest.raises(ValueError):
        offline(local)
    with pytest.raises(ConfigError):
        check(replace(local, native_tls_directory=local.credential_directory))
    with pytest.raises(ConfigError):
        serve(local)
    for change in (
        {"canonical_origin": "https://localhost:8443"},
        {"canonical_origin": "https://steamcompass.localhost"},
        {"port": 9443},
        {"trusted_proxy": "127.0.0.1"},
        {"backend_bind": "0.0.0.0"},
        {"runtime_mode": "development"},
        {"native_tls_directory": tmp_path / ".." / "tls"},
        {"steam_key_file": tmp_path / "file"},
    ):
        with pytest.raises(ConfigError):
            replace(local, **change)
    invalid = tmp_path / "bad.toml"
    invalid.write_text(
        EXAMPLE.read_text().replace("[credentials]", '[credentials]\nitad_key_file = "/unused"')
    )
    with pytest.raises(ConfigError):
        load_config(invalid)


def test_private_identity_and_no_replacement(local, monkeypatch, tmp_path):
    tls = local.native_tls_directory
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "log"))
    assert len(issue(tls)) == 64
    assert sorted(p.name for p in tls.iterdir()) == ["ca.pem", "server.key", "server.pem"]
    cert = x509.load_pem_x509_certificate((tls / "server.pem").read_bytes())
    ca = x509.load_pem_x509_certificate((tls / "ca.pem").read_bytes())
    cert.verify_directly_issued_by(ca)
    assert cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value == (
        x509.SubjectAlternativeName([x509.DNSName(HOST)])
    )
    ctx = context(tls)
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2 and ctx.keylog_filename is None
    with pytest.raises(CredentialError):
        issue(tls)
    key = tls / "server.key"
    key.chmod(0o640)
    with pytest.raises(CredentialError):
        context(tls)
    key.chmod(0o600)
    key.rename(tls / "saved")
    key.symlink_to(tls / "saved")
    with pytest.raises(CredentialError):
        context(tls)


def test_native_https_ingress(local):
    Database(local.database_path).initialize()
    for peer in ("127.0.0.1", "192.0.2.1"):
        with TestClient(create_app(local), base_url=local.canonical_origin, client=(peer, 9)) as c:
            assert c.get("/setup").status_code == (200 if peer == "127.0.0.1" else 400)
            for header in ("X-Forwarded-Proto", "Forwarded", "X-Real-IP", "X-Remote-User", "Host"):
                assert c.get("/health", headers={header: "forged"}).status_code == 400
            assert c.get("http://127.0.0.1:8443/health").status_code == 400
            assert c.get("http://steamcompass.localhost:8443/setup").status_code == 400


def test_native_encrypted_mapping_only():
    values = dict(
        name="steamcompass",
        uuid="CRYPT-LUKS2-" + "1" * 32 + "-steamcompass",
        options="rw,nosuid,nodev,noexec",
        swaps="Filename Type\n/dev/zram0 partition",
        backing=lambda _: "none",
        resume="0:0",
    )
    check_mapping(**values)
    for change in (
        dict(name="wrong"),
        dict(uuid="plain"),
        dict(options="rw,nosuid"),
        dict(swaps="Filename Type\n/dev/sda partition"),
        dict(backing=lambda _: "disk"),
        dict(resume="8:1"),
        dict(swaps=""),
    ):
        with pytest.raises(ValueError):
            check_mapping(**(values | change))


def test_hot_journal_offline_restart_only(local):
    import subprocess
    import sys

    from steamcompass.maintenance import MaintenanceError, service_lock
    from tools.pb_host import resume_interrupted

    path = local.database_path
    Database(path).initialize()
    before = path.read_bytes()
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            """
import sqlite3,os,sys
c=sqlite3.connect(sys.argv[1])
c.execute('PRAGMA cache_size=4')
c.execute('BEGIN IMMEDIATE')
c.execute('UPDATE auth_state SET onboarding=1')
c.execute('CREATE TABLE uncommitted AS SELECT randomblob(1048576) AS payload')
os._exit(0)
""",
            str(path),
        ],
        check=True,
    )
    journal = path.with_name(path.name + "-journal")
    assert journal.stat().st_size and path.read_bytes() != before
    with service_lock(path), pytest.raises(MaintenanceError):
        resume_interrupted(path)
    journal.chmod(0o644)
    with pytest.raises(CredentialError):
        resume_interrupted(path)
    journal.chmod(0o600)
    resume_interrupted(path)
    assert path.read_bytes() == before and not journal.exists()
