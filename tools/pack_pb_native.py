"""Stage only committed offline beta files and the verified runtime, as an ordinary user."""

import hashlib
import io
import json
import os
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pb_native as builder  # noqa: E402

FILES = {
    "beta.toml": "examples/private-beta.toml",
    "steamcompass@.service": "deploy/native/steamcompass@.service",
    "pbctl": "deploy/native/pbctl",
    "open-browser": "deploy/native/open-browser",
}


def pack(folder):
    folder.mkdir(mode=0o700)
    runtime = folder / "runtime"
    report = builder.build(runtime)
    bundle = folder / "offline.tar"
    with tarfile.open(bundle, "x") as archive:

        def add(name, data, mode=0o644):
            item = tarfile.TarInfo(name)
            item.size = len(data)
            item.mode = mode
            archive.addfile(item, io.BytesIO(data))

        for name, path in FILES.items():
            data = builder._git("show", report["commit"] + ":" + path)
            add(name, data, 0o755 if name in ("pbctl", "open-browser") else 0o644)
        for file in (runtime, *sorted(runtime.rglob("*"))):
            if file.is_dir():
                directory = tarfile.TarInfo(str(file.relative_to(folder)))
                directory.type = tarfile.DIRTYPE
                directory.mode = 0o755
                archive.addfile(directory)
            elif file.is_file():
                add(str(file.relative_to(folder)), file.read_bytes())
    report["archive"] = hashlib.sha256(bundle.read_bytes()).hexdigest()
    return report


if __name__ == "__main__":
    if (
        len(sys.argv) != 2
        or not sys.flags.isolated
        or not sys.flags.no_site
        or not sys.dont_write_bytecode
        or os.geteuid() == 0
        or not Path(sys.argv[1]).is_absolute()
    ):
        raise SystemExit("Use python3 -I -S -B tools/pack_pb_native.py /absolute/new-directory")
    print(json.dumps(pack(Path(sys.argv[1])), sort_keys=True))
