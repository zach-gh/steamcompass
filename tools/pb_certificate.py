"""Create a fresh native loopback identity. Never installs trust or stores a signing key."""

import argparse
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from steamcompass.credentials import CredentialError, directory, publish

HOST = "steamcompass.localhost"


def issue(folder: Path) -> str:
    with directory(folder) as parent:
        if os.listdir(parent):
            raise CredentialError("new directory required")
        now = datetime.now(UTC)
        authority, leaf = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
        issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "SteamCompass local beta")])
        name = x509.DNSName(HOST)
        fingerprint = ""
        for signing, key in ((True, authority), (False, leaf)):
            subject = (
                issuer if signing else x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])
            )
            cert = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(issuer)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=5))
                .not_valid_after(now + timedelta(days=365 if signing else 180))
                .add_extension(x509.BasicConstraints(signing, 0 if signing else None), True)
                .add_extension(
                    x509.KeyUsage(
                        not signing, False, False, False, False, signing, signing, False, False
                    ),
                    True,
                )
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
                .add_extension(
                    x509.AuthorityKeyIdentifier.from_issuer_public_key(authority.public_key()),
                    False,
                )
            )
            if signing:
                cert = cert.add_extension(x509.NameConstraints([name], None), True)
            else:
                cert = cert.add_extension(x509.SubjectAlternativeName([name]), False).add_extension(
                    x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False
                )
            signed = cert.sign(authority, hashes.SHA256())
            if signing:
                fingerprint = signed.fingerprint(hashes.SHA256()).hex()
            publish(
                parent,
                "ca.pem" if signing else "server.pem",
                signed.public_bytes(serialization.Encoding.PEM),
                initial=True,
            )
        publish(
            parent,
            "server.key",
            leaf.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
            initial=True,
        )
        return fingerprint


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        folder = parser.parse_args().directory
        if os.geteuid() == 0:
            raise CredentialError("service owner required")
        print("Local CA SHA-256", issue(folder))
    except (OSError, ValueError, CredentialError):
        print("Certificate creation refused. Use a fresh protected directory as service owner.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
