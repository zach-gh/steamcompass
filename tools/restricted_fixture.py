"""Streaming authored archive with representative contexts and exact structural populations."""

import gzip
import hashlib
import json
import tarfile
from datetime import UTC, datetime
from pathlib import Path

from steamcompass.proton_cache import Source

NOW = datetime(2026, 12, 3, 12, tzinfo=UTC).timestamp()
STAMP = int(datetime(2026, 10, 1, tzinfo=UTC).timestamp())
VARIANTS = ("official", "experimental", "ge", "older", "native", "notListed")
GPUS = ("AMD", "Intel", "NVIDIA")


def record(j, *, apps=34767):
    app = j % apps
    bucket = app % 10
    response = {
        "variant": VARIANTS[(app // 10) % 6],
        "installs": "yes",
        "opens": "yes",
        "startsPlay": "yes",
        "verdict": "yes",
        "verdictOob": "yes",
    }
    if response["variant"] == "older":
        response["protonVersion"] = "9.0-1"
    if bucket == 1 or (bucket == 2 and j // apps % 2):
        response["verdict"] = "no"
    if bucket == 3:
        response.update(installs="no", opens="unknown", startsPlay="unknown", verdict="unknown")
    if bucket == 4:
        response["verdict"] = "unknown"
    if bucket == 5:
        response["startsPlay"] = "unknown"
    if bucket == 6 and j // apps >= 2:
        response["verdict"] = "unknown"
    if bucket == 8:
        response = {
            "type": "steamPlay",
            "protonVersion": "5.0-1",
            "installs": "yes",
            "opens": "yes",
            "startsPlay": "yes",
            "verdict": "yes",
        }
    return {
        "app": {"steam": {"appId": 3000000 + app}},
        "timestamp": STAMP + j // apps * 3600 if bucket != 7 else STAMP - 366 * 86400 + j // apps,
        "responses": response,
        "systemInfo": {
            "os": "Invented Linux" if bucket != 9 else "Invented unknown",
            "gpu": "Invented " + GPUS[(app // 60) % 3],
            "cpu": "Invented Intel",
            "gpuDriver": "Mesa",
        },
        "notes": "authored discarded " + str(j) + "x" * 800,
    }


def fixture(directory: Path, count=400906):
    member = directory / "authored.json"
    full = count == 400906
    with member.open("wb") as f:
        f.write(b"[")
        for i in range(count):
            if i:
                f.write(b",")
            j = max(0, i - 240) if full else i
            if full and j >= 400499:
                j -= 400499
            r = record(j, apps=34767 if full else min(100, count))
            if full and i < 3:
                r["notes"] = "x" * 200000
            elif full and i < 175:
                r["responses"] = {}
                r["notes"] += str(i)
            elif full and i < 240:
                r["responses"]["variant"] = "official"
                r["responses"]["type"] = "steamPlay"
                r["notes"] += str(i)
            f.write(json.dumps(r, separators=(",", ":")).encode())
        f.write(b"]")
    path = directory / "authored.tar.gz"
    size = member.stat().st_size
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w|", format=tarfile.USTAR_FORMAT) as tar:
            info = tarfile.TarInfo("reports_piiremoved.json")
            info.size = size
            with member.open("rb") as f:
                tar.addfile(info, f)
    member.unlink()
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    with path.open("rb") as f:
        git = hashlib.sha1(
            b"blob " + str(path.stat().st_size).encode() + b"\0", usedforsecurity=False
        )
        for block in iter(lambda: f.read(65536), b""):
            git.update(block)
    return (
        path,
        Source("synthetic:restricted-full-scale", digest, "reports_piiremoved.json", size),
        git.hexdigest(),
    )


def prior_archive(directory, record):
    import io

    raw = json.dumps([record]).encode()
    path = directory / "prior.tar.gz"
    with tarfile.open(path, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
        info = tarfile.TarInfo("synthetic.json")
        info.size = len(raw)
        tar.addfile(info, io.BytesIO(raw))
    return path, Source(
        "synthetic:prior", hashlib.sha256(path.read_bytes()).hexdigest(), "synthetic.json", len(raw)
    )
