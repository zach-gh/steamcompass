"""Current noneditable environment checks; local synthetic evidence, no provider requests."""

import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

from tools.check_package_source import main as check_package


def main():
    check_package()
    root = Path(__file__).resolve().parents[1]
    version = ".".join(platform.python_version_tuple()[:2])
    commands = {
        "ruff": [sys.executable, "-m", "ruff", "check", "."],
        "format": [sys.executable, "-m", "ruff", "format", "--check", "."],
        "mypy": [
            sys.executable,
            "-m",
            "mypy",
            "--cache-dir",
            f"/tmp/sc-phase4-mypy-{version}",
            "--no-incremental",
        ],
        "pytest": [sys.executable, "-m", "pytest", "-q"],
        "version": [str(Path(sys.executable).parent / "steamcompass"), "--version"],
        "config": [
            str(Path(sys.executable).parent / "steamcompass"),
            "--config",
            "examples/config.toml",
            "config-check",
        ],
        "guarded_sync": [str(Path(sys.executable).parent / "steamcompass"), "sync", "exercise"],
    }
    report = {"python": platform.python_version(), "noneditable_equality": True, "checks": {}}
    for name, command in commands.items():
        env = dict(os.environ)
        if name == "guarded_sync":
            env["PYTHONPATH"] = str(root / "tests/network_guard")
        start = time.perf_counter()
        result = subprocess.run(command, capture_output=True, text=True, env=env, timeout=180)
        outcome = {
            "passed": result.returncode == 0,
            "seconds": round(time.perf_counter() - start, 3),
        }
        if name == "pytest":
            count = re.search(r"(\d+) passed", result.stdout)
            outcome["passed_cases"] = int(count[1]) if count else 0
            outcome["skipped_cases"] = sum(
                int(x) for x in re.findall(r"(\d+) skipped", result.stdout)
            )
        report["checks"][name] = outcome
        if result.returncode:
            print(result.stdout[-5000:])
            print(result.stderr[-1500:])
            break
    output = (
        root
        / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-4-evidence")
        / f"quality-{version}.json"
    )
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
    if not all(c["passed"] for c in report["checks"].values()) or len(report["checks"]) != len(
        commands
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
