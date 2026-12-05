"""Trusted isolated entry: python -I tools/qualification_entry.py identity|execute ..."""

import os
import resource
import sys

# Never load stale app/dependency/tool pyc files instead of the reviewed source.
# /proc/self cannot contain this cache directory; no path/trust changes are made.
sys.dont_write_bytecode = True
sys.pycache_prefix = "/proc/self/steamcompass-no-bytecode"
if not sys.flags.isolated:
    raise SystemExit("Isolated interpreter (-I) required")

# These OpenSSL settings can load external configuration/modules. Refuse without echoing.
if any(name in os.environ for name in ("OPENSSL_CONF", "OPENSSL_MODULES")):
    raise SystemExit("Finite runtime environment refused")
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import time  # noqa: E402

from tools.execute_qualification import main  # noqa: E402
from tools.qualification_deadlines import hard_deadlines  # noqa: E402
from tools.qualification_transport import deadline  # noqa: E402

if __name__ == "__main__":
    with hard_deadlines(), deadline(time.monotonic() + 1900):
        raise SystemExit(main())
