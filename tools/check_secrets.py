"""Offline scan of public source files; print counts and filenames, never findings."""

import json
import subprocess
import sys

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
if findings:
    print("Secret scan requires review in: " + ", ".join(sorted(findings)))
    sys.exit(1)
print(f"Secret scan passed: {len(files)} source files; no findings")
