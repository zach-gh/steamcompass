"""Public advisory audit of an exported local candidate; never mounts the Docker socket."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

SCANNER = "aquasec/trivy@sha256:2549d88efbca87517ad102cbd43e741624b5ecd04cb86fa17798774f5a80844c"
ROOT = Path(__file__).resolve().parents[1]


def run(args, *, input=None):
    return subprocess.run(
        args, input=input, text=True, capture_output=True, check=True, timeout=300
    ).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cache", type=Path, required=True, help="disposable writable scanner cache"
    )
    parser.add_argument(
        "--offline", action="store_true", help="use already downloaded public advisory database"
    )
    args = parser.parse_args()
    cache = args.cache.absolute()
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    (cache / "tmp").mkdir(mode=0o700, exist_ok=True)
    image = "steamcompass:phase5-local"
    inspected = json.loads(run(["docker", "image", "inspect", image]))[0]
    with TemporaryDirectory(prefix="sc-phase5-image-export-") as temp:
        archive = Path(temp) / "image.tar"
        run(["docker", "image", "save", "--output", str(archive), image])
        digest = hashlib.file_digest(archive.open("rb"), "sha256").hexdigest()
        command = [
            "docker",
            "run",
            "--rm",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=128",
            "--memory=3g",
            "--cpus=2",
            "--user=" + str(os.getuid()) + ":" + str(os.getgid()),
            "--env=TMPDIR=/cache/tmp",
            "--tmpfs=/tmp:rw,nosuid,nodev,size=32m",
            "--mount=type=bind,src=" + temp + ",dst=/input,readonly",
            "--mount=type=bind,src=" + str(cache) + ",dst=/cache",
            SCANNER,
            "image",
            "--input",
            "/input/image.tar",
            "--cache-dir",
            "/cache",
            "--scanners",
            "vuln",
            "--skip-version-check",
            "--format",
            "json",
            "--output",
            "/cache/final.json",
        ]
        if args.offline:
            command.append("--skip-db-update")
        run(command)
        scanned = json.loads((cache / "final.json").read_text())
        assert scanned["Metadata"]["DiffIDs"] == inspected["RootFS"]["Layers"]
        reachability = json.loads(
            run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "-i",
                    "--network=none",
                    "--read-only",
                    "--cap-drop=ALL",
                    "--security-opt=no-new-privileges",
                    "--user=10001:10001",
                    "--pids-limit=128",
                    "--memory=512m",
                    "--entrypoint=python",
                    image,
                    "-",
                ],
                input="""
import json,sqlite3
from pathlib import Path
from steamcompass.migrations import MIGRATIONS
assert not any('virtual table' in s.lower() or 'fts5' in s.lower()
 for m in MIGRATIONS for s in m.statements)
assert not any('changeset' in s.lower() for s in dir(sqlite3.Connection))
print(json.dumps({'sqlite_version':sqlite3.sqlite_version,
 'reviewed_schema_has_no_fts5':True,'python_wrapper_has_no_changeset_api':True,
 'systemd_homed_binary_absent':not Path('/usr/lib/systemd/systemd-homed').exists(),
 'setuid_setgid_files_absent':not any(p.stat().st_mode&0o6000
  for p in Path('/usr').rglob('*') if p.is_file())}))
""",
            )
        )
        report = {
            "scope": "public OS/Python advisory metadata; no provider/personal data",
            "image": inspected["Id"],
            "archive_sha256": "sha256:" + digest,
            "scanner": SCANNER,
            "scanner_config_digest": scanned["Metadata"]["ImageID"],
            "exported_layers_match_image": True,
            "advisory_metadata": json.loads((cache / "db/metadata.json").read_text()),
            "results": [],
            "reachability_checks": reachability,
            "disposition": "HOLD: independent applicability review required; no CVE waiver",
        }
        for result in scanned["Results"]:
            findings = result.get("Vulnerabilities", [])
            report["results"].append(
                {
                    "type": result["Type"],
                    "counts": dict(Counter(i["Severity"] for i in findings)),
                    "high_critical": [
                        {
                            k: i.get(k)
                            for k in (
                                "VulnerabilityID",
                                "PkgName",
                                "InstalledVersion",
                                "FixedVersion",
                                "Severity",
                                "Status",
                                "PrimaryURL",
                            )
                        }
                        for i in findings
                        if i["Severity"] in ("HIGH", "CRITICAL")
                    ],
                }
            )
        output = ROOT / "docs/phase-5-evidence/image-audit.json"
        output.write_text(json.dumps(report, indent=2) + "\n")
        print(
            json.dumps(
                {
                    "image": report["image"],
                    "results": [
                        {"type": r["type"], "counts": r["counts"]} for r in report["results"]
                    ],
                    "reachability": reachability,
                    "disposition": report["disposition"],
                }
            )
        )


if __name__ == "__main__":
    main()
