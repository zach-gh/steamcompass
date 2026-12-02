"""Authored questionnaire fixture generator; never copies actual report content."""

import hashlib
import json
import tarfile
from pathlib import Path

from steamcompass.proton_cache import Source


def fixture(
    directory: Path, count: int = 12000, *, exclusions: bool = False
) -> tuple[Path, Source]:
    member = directory / "generated.json"
    with member.open("wb") as f:
        f.write(b"[")
        for i in range(count):
            if i:
                f.write(b",")
            response = {
                "variant": ("native", "official", "experimental", "ge", "older", "notListed")[
                    i % 6
                ],
                "verdict": "no" if i % 7 == 0 else "yes",
                "installs": "yes",
                "opens": "yes",
                "startsPlay": "yes",
            }
            if exclusions and i in (3, 4):
                response["type"] = "steamPlay"
            if exclusions and i == 5:
                response = {}
            if i % 6 == 4:
                response["protonVersion"] = "9.0-1"
            record = {
                "app": {"steam": {"appId": 3000000 + i % 10000}},
                "timestamp": 1796000000 + i,
                "responses": response,
                "systemInfo": {
                    "os": "Invented Linux",
                    "cpu": "Invented Intel",
                    "gpu": "Invented AMD",
                    "gpuDriver": "Mesa",
                },
                "notes": "authored text discarded " + ("x" * (200000 if i < 3 else 800)),
            }
            f.write(json.dumps(record, separators=(",", ":")).encode())
        f.write(b"]")
    p = directory / "generated.tar.gz"
    size = member.stat().st_size
    with tarfile.open(p, "w:gz", format=tarfile.USTAR_FORMAT) as t:
        info = tarfile.TarInfo("synthetic.json")
        info.size = size
        with member.open("rb") as f:
            t.addfile(info, f)
    member.unlink()
    with p.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return p, Source("synthetic:questionnaire-generated", digest, "synthetic.json", size)
