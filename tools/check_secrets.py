"""Offline scan of public source files; print counts and filenames, never findings."""

import hashlib
import json
import subprocess
import sys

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
# Exact public checksums from accepted Phase 2A, not arbitrary additions to a baseline.
release_fixture = "tests/fixtures/phase2a-migrations.json"
if release_fixture in findings:
    released = {
        hashlib.sha1(m.checksum.encode(), usedforsecurity=False).hexdigest() for m in MIGRATIONS[:5]
    }
    findings[release_fixture] = [
        item
        for item in findings[release_fixture]
        if not (item["type"] == "Hex High Entropy String" and item["hashed_secret"] in released)
    ]
    if not findings[release_fixture]:
        del findings[release_fixture]
if findings:
    print("Secret scan requires review in: " + ", ".join(sorted(findings)))
    sys.exit(1)
print(f"Secret scan passed: {len(files)} source files; no findings")
