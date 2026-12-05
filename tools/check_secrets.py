"""Offline scan of public source files; print counts and filenames, never findings."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from steamcompass.migrations import MIGRATIONS

files = (
    subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"])
    .decode()
    .split("\0")
)
# Lock hashes are public integrity values, not secrets. Scan every other source file.
files = [file for file in files if file and file != "uv.lock"]
result = subprocess.run(
    ["detect-secrets", "scan", "--no-verify", *files], capture_output=True, text=True, check=True
)
findings = json.loads(result.stdout)["results"]
# Reviewed public v1 migration checksum in the frozen upgrade fixture. Ignore only
# that exact derived hash; keep scanning every other finding in the same file.
public_checksum_hash = hashlib.sha1(
    MIGRATIONS[0].checksum.encode(), usedforsecurity=False
).hexdigest()
fixture_path = "tests/fixtures/phase1b-schema.json"
if fixture_path in findings:
    findings[fixture_path] = [
        item
        for item in findings[fixture_path]
        if not (
            item["type"] == "Hex High Entropy String"
            and item["hashed_secret"] == public_checksum_hash
        )
    ]
    if not findings[fixture_path]:
        del findings[fixture_path]
# Only exact checksums of the immutable accepted releases in their frozen fixtures.
for release_fixture, count in (
    ("tests/fixtures/phase2a-migrations.json", 5),
    ("tests/fixtures/phase2b-migrations.json", 6),
    ("tests/fixtures/phase3-reviewed-migrations.json", 12),
    ("tests/fixtures/phase3-bounded-migrations.json", 15),
    ("tests/fixtures/phase3-final-migrations.json", 16),
    ("tests/fixtures/phase4-final-migrations.json", 19),
):
    if release_fixture in findings:
        released = {
            hashlib.sha1(m.checksum.encode(), usedforsecurity=False).hexdigest()
            for m in MIGRATIONS[:count]
        }
        findings[release_fixture] = [
            item
            for item in findings[release_fixture]
            if not (item["type"] == "Hex High Entropy String" and item["hashed_secret"] in released)
        ]
        if not findings[release_fixture]:
            del findings[release_fixture]
# Individually reviewed public archive identities/digest, never arbitrary JSON hash fields.
public_archive_identities = {
    # Public immutable identity/digest, not a credential.
    # pragma: allowlist nextline secret
    "beb766004cd58e386e59e85e86f5212728f86a63",
    # Public immutable identity/digest, not a credential.
    # pragma: allowlist nextline secret
    "7464b5d6d382ca525b80bcbd20cefc16bb35f4ba",
    # Public immutable identity/digest, not a credential.
    # pragma: allowlist nextline secret
    "6f08003de88ede39f30c5040849072f59cb723ef9768851645edb34e4e45dbd6",
}
# New continuation values are exact reviewed public baseline / ledger digests.
continuation_public = {
    # Reviewed public baseline and accepted evidence-file hashes.
    # pragma: allowlist nextline secret
    "35d6a7bea2da001f6db3af505d55684e1d1cd184",
    # pragma: allowlist nextline secret
    "2cb627a1447df92d25711b403c04aa2bf39cf4cf35d4248817788840a3f9a292",
    # pragma: allowlist nextline secret
    "b140123a669a9e029a32c08a18649b9fbd1297ac1b04fa593544837271fb96c1",
}
quarantine_public = (
    continuation_public
    | public_archive_identities
    | {
        # Reviewed public checkpoint and unchanged diagnostic ledger hash.
        # pragma: allowlist nextline secret
        "ccf60011fc63f7e1b52a378d302322cd1a91a3e3",
        # pragma: allowlist nextline secret
        "d6936a239ea84ed7346d77e5fa614b6b37a4dc77c9bd366cfbae7e057de27424",
        # Established public November blob and digest.
        # pragma: allowlist nextline secret
        "f7cc83789b70458f5bae84fbce59fa14099db918",
        # pragma: allowlist nextline secret
        "1b32ce9a5a2a6568549109b11625fa27bab840060b1623a68c3ee6ab593f4101",
    }
)
semantic_public = quarantine_public | {
    # Reviewed public accepted checkpoint and unchanged quarantine ledger digest.
    # pragma: allowlist nextline secret
    "ed3f2e5e3bb1d07936cd16780346489212423c63",
    # pragma: allowlist nextline secret
    "932515957067b2f05c7edf56b337576cbbf8a28e9841f3a7271ff02c11cacd8c",
}
final_context_public = semantic_public | {
    # Accepted public baseline, unchanged evidence digest and immutable method revision.
    # pragma: allowlist nextline secret
    "fe0cb49c521ab2ca3a55c08ccfdd479e6c6ad6f4",
    # pragma: allowlist nextline secret
    "28fd9e0c4cb76740f4e62a2115e44b9658f9bbea138242d3df4805f8d78c325b",
    # pragma: allowlist nextline secret
    "da2afc782212e4b908258be20a973aba64085994",
}
for archive_evidence, identities in (
    (
        "docs/phase-5-evidence/preservation.json",
        {
            # Exact public merged Phase4 baseline verified before Phase5; no credential.
            # pragma: allowlist nextline secret
            "9f3ec86a367e0d14f4cb00d73a04ad06ddfed402",
        },
    ),
    (
        "docs/phase-4-independent-preflight/preservation.json",
        {
            # Verified public baseline; this exact file/value only.
            # pragma: allowlist nextline secret
            "2bd017f50982fa7d84cdf1f637e004db57c6eb35",
        },
    ),
    (
        "docs/phase-4-independent-preflight/full-scale.json",
        {
            # Reproducible authored archive SHA256/Git blob, no actual source or credential.
            # Exact fixture integrity values only; no arbitrary JSON-hash exception.
            # pragma: allowlist nextline secret
            "dc7abf8713d8a0f6dde04743dcb3e8a6ada388f777422c82cdd19f0fd2737e0b",
            # pragma: allowlist nextline secret
            "920de0682d3a0fa12be92ff60e018c1c7bb79221",
        },
    ),
    (
        "docs/phase-4-renewed-november/qualification.json",
        {
            # Exact reviewed public implementing/source commits and actual source integrity.
            # pragma: allowlist nextline secret
            "cd17affcfef653595bab42fcfe01ed9b6865b1bb",
            # pragma: allowlist nextline secret
            "beb766004cd58e386e59e85e86f5212728f86a63",
            # pragma: allowlist nextline secret
            "f7cc83789b70458f5bae84fbce59fa14099db918",
            # pragma: allowlist nextline secret
            "1b32ce9a5a2a6568549109b11625fa27bab840060b1623a68c3ee6ab593f4101",
        },
    ),
    (
        "docs/phase-4-final-evidence/full-scale.json",
        {
            # Exact reproducible authored input integrity values, not actual source credentials.
            # pragma: allowlist nextline secret
            "dc7abf8713d8a0f6dde04743dcb3e8a6ada388f777422c82cdd19f0fd2737e0b",
            # pragma: allowlist nextline secret
            "920de0682d3a0fa12be92ff60e018c1c7bb79221",
        },
    ),
    (
        "docs/phase-4-dispatch-corrections/full-scale.json",
        {
            # Exact reproducible authored input integrity values, never real credentials.
            # pragma: allowlist nextline secret
            "dc7abf8713d8a0f6dde04743dcb3e8a6ada388f777422c82cdd19f0fd2737e0b",
            # pragma: allowlist nextline secret
            "920de0682d3a0fa12be92ff60e018c1c7bb79221",
        },
    ),
    (
        "docs/phase-4-semantic-evidence/preservation.json",
        {
            # Verified public checkpoint; exception scoped to this exact evidence file/value.
            # pragma: allowlist nextline secret
            "55ebd56d8a80d0e6fbea596e4bf2f7c6fe4f48c4",
        },
    ),
    # Exact public immutable November source identities in unapproved operation templates.
    ("examples/qualification/c-1-acquire.approval.json.template", quarantine_public),
    ("examples/qualification/c-1-build.approval.json.template", quarantine_public),
    ("docs/phase-2b-qualification/protondb.json", public_archive_identities),
    ("docs/phase-2b-final-evidence/preflight.json", final_context_public),
    ("docs/phase-2b-final-evidence/context-final.json", final_context_public),
    ("docs/phase-2b-qualification/quarantine-preflight.json", quarantine_public),
    ("docs/phase-2b-qualification/quarantine.json", quarantine_public),
    ("docs/phase-2b-qualification/semantic-preflight.json", semantic_public),
    ("docs/phase-2b-qualification/semantic.json", semantic_public),
    ("docs/phase-2b-qualification/continuation-preflight.json", continuation_public),
    (
        "docs/phase-2b-qualification/continuation.json",
        public_archive_identities | continuation_public,
    ),
):
    if archive_evidence in findings:
        reviewed = {hashlib.sha1(v.encode(), usedforsecurity=False).hexdigest() for v in identities}
        findings[archive_evidence] = [
            item
            for item in findings[archive_evidence]
            if not (item["type"] == "Hex High Entropy String" and item["hashed_secret"] in reviewed)
        ]
        if not findings[archive_evidence]:
            del findings[archive_evidence]
# Reviewed public scanner package UIDs / advisory document fingerprints only.
# Pin the entire reviewed artifact; then filter only that field, entropy type,
# and exact derived value. Any changed artifact or other finding still fails.
for evidence, expected_digest, field in (
    (
        "docs/phase-5-focused-evidence/current-image-raw.json",
        # pragma: allowlist nextline secret
        "b09a3beffaef3a2fd9430c22494fe752b22b54a15d85a3d0b9042ef7f678eefa",
        "UID",
    ),
    (
        "docs/phase-5-focused-evidence/previous-image-raw.json",
        # pragma: allowlist nextline secret
        "c204722dbd63a930c620d41acf6b2fdf5ea854de99612de3e0673ef1e3f135f4",
        "UID",
    ),
    (
        "docs/phase-5-focused-evidence/primary-advisory-review.json",
        # pragma: allowlist nextline secret
        "b1452c20805745c591a0f404b14243913211f77d75da4aae33e4594cfa360586",
        "page_sha256",
    ),
):
    if evidence not in findings:
        continue
    body = Path(evidence).read_bytes()
    if hashlib.sha256(body).hexdigest() != expected_digest:
        continue
    lines = body.decode().splitlines()
    retained = []
    for item in findings[evidence]:
        match = re.fullmatch(
            r'\s*"' + field + r'": "([0-9a-f]+)"[,]?\s*', lines[item["line_number"] - 1]
        )
        if not (
            item["type"] == "Hex High Entropy String"
            and match
            and hashlib.sha1(match[1].encode(), usedforsecurity=False).hexdigest()
            == item["hashed_secret"]
        ):
            retained.append(item)
    if retained:
        findings[evidence] = retained
    else:
        del findings[evidence]
if findings:
    print("Secret scan requires review in: " + ", ".join(sorted(findings)))
    sys.exit(1)
print(f"Secret scan passed: {len(files)} source files; no findings")
