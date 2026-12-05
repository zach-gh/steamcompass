"""Trusted isolated entry: python -I tools/qualification_entry.py identity|execute ..."""

import sys

# Never load stale app/dependency/tool pyc files instead of the reviewed source.
# /proc/self cannot contain this cache directory; no path/trust changes are made.
sys.dont_write_bytecode = True
sys.pycache_prefix = "/proc/self/steamcompass-no-bytecode"
if not sys.flags.isolated:
    raise SystemExit("Isolated interpreter (-I) required")

from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.execute_qualification import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
