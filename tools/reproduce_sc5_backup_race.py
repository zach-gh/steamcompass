"""Authored local adverse interleaving of the reviewed old code; no provider/network.

Requires the accepted checkpoint object in this same checkout (not a shallow copy).
The two functions are loaded only from that fixed trusted local Git object. This
never substitutes an application module, changes production state or restores data.
"""

import ast
import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import steamcompass.recovery as current
from steamcompass.database import Database

# Exact public accepted checkpoint, never a credential.
# pragma: allowlist nextline secret
BASELINE = "794d17e37eed130a3c531be17be74e440c50b116"


def main():
    source = subprocess.check_output(
        ["git", "show", BASELINE + ":src/steamcompass/recovery.py"], text=True
    )
    parsed = ast.parse(source)
    functions = [
        source.splitlines()[node.lineno - 1 : node.end_lineno]
        for node in parsed.body
        if isinstance(node, ast.FunctionDef) and node.name in ("backup", "_backup_health")
    ]
    assert len(functions) == 2
    namespace = dict(vars(current))
    # Own immutable prior source only; not arbitrary operator/request code.
    exec(compile("\n".join("\n".join(lines) for lines in functions), BASELINE, "exec"), namespace)
    published, inventoried = threading.Barrier(2, timeout=10), threading.Barrier(2, timeout=10)
    original_backup, original_glob = current._backup, Path.glob
    with TemporaryDirectory(prefix="sc5-race-authored-") as temp:
        root = Path(temp)
        data, old_copies, new_copies = (root / name for name in ("data", "old", "new"))
        for folder in (data, old_copies, new_copies):
            folder.mkdir(mode=0o700)
        db = Database(data / "app.sqlite3")
        db.initialize()

        def together(*args, **kwargs):
            result = original_backup(*args, **kwargs)
            published.wait()  # both snapshots exist before either verifies
            return result

        def inventory(path, pattern, *args, **kwargs):
            yield from original_glob(path, pattern, *args, **kwargs)
            if path == old_copies and pattern == "backup-*":
                inventoried.wait()  # both verified/captured both copies before either prunes

        namespace["_backup"] = together
        with patch.object(Path, "glob", inventory), ThreadPoolExecutor(2) as pool:
            old_results = list(
                pool.map(lambda _: namespace["backup"](db, old_copies, now=1800000000), range(2))
            )
        assert len(old_results) == 2 and not any(path.exists() for path in old_results)
        assert not list(old_copies.glob("backup-*"))
        with ThreadPoolExecutor(2) as pool:
            new_results = list(
                pool.map(lambda _: current.backup(db, new_copies, now=1800000000), range(2))
            )
        survivors = list(new_copies.glob("backup-*"))
        assert len(new_results) == 2 and len(survivors) == 1
        current.verify(survivors[0])
        report = {
            "scope": "authored DB; trusted prior functions on current additive schema",
            "baseline": "https://github.com/zach-gh/steamcompass/commit/" + BASELINE,
            "legacy_completed_success": 2,
            "legacy_returned_artifacts_still_exist": 0,
            "legacy_usable_copies": 0,
            "forced_order": "both published and inventoried before reciprocal same-day pruning",
            "corrected_completed_success": 2,
            "corrected_verified_daily_survivors": 1,
            "corrected_retention": "later serialized same-day copy supersedes earlier",
            "external_requests": 0,
        }
        output = Path(__file__).resolve().parents[1] / "docs/phase-5-focused-evidence"
        (output / "backup-race-reproduction.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report))


if __name__ == "__main__":
    main()
