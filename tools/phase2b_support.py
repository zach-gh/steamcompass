"""Synthetic evidence generation only; no provider documents or records are embedded."""

import hashlib
import json
import tarfile
from pathlib import Path

from steamcompass.community import Archive, cache_path, import_archive
from steamcompass.database import Database
from steamcompass.enrichment import PublicObservation, write_public


def metadata(database: Database, size: int = 12) -> None:
    with database.transaction(write=True) as c:
        if size > 8:
            c.execute(
                "UPDATE games SET name=? WHERE appid=3000008",
                ("Synthetic expedition beyond the quiet horizon · " * 5,),
            )
        for i in range(size):
            if i % 7 == 6:
                continue
            write_public(
                c,
                PublicObservation(
                    3000000 + i,
                    {
                        "app_type": "future_app_kind"
                        if i == 8
                        else ("game", "game", "game", "demo", "dlc", "tool")[i % 6],
                        "genres": ("Adventure", "Strategy") if i % 2 == 0 else ("Puzzle",),
                        "single_player": i % 3 != 0,
                        "local_multiplayer": i % 3 == 0,
                        "online_multiplayer": i % 2 == 0,
                        "local_coop": i % 4 == 0,
                        "online_coop": i % 3 == 0,
                        "controller": ("full", "partial", "none")[i % 3],
                        "native_linux": i % 2 == 0,
                        "deck": ("verified", "playable", "unsupported", "unknown", "future")[i % 5],
                        "review_positive": 0 if i % 11 == 0 else i % 99 + 1,
                        "review_negative": 0 if i % 11 == 0 else 99 - i % 99,
                        "review_total": 0 if i % 11 == 0 else 100,
                    },
                    1796030000.0,
                ),
            )
        c.execute(
            "INSERT INTO achievement_status VALUES(1,3000000,'supported',1796030000,10,4) "
            "ON CONFLICT DO NOTHING"
        )


def reports(directory: Path, count: int = 10000) -> tuple[Path, Archive]:
    source = directory / "synthetic.json"
    with source.open("wb") as f:
        f.write(b"[")
        for i in range(count):
            if i:
                f.write(b",")
            record = {
                "schema": "sc-synthetic-v1",
                "appid": 3000000 + i % 10000,
                "timestamp": 1796020000 + i,
                "outcome": "works" if i % 5 else "problems",
                "os": "linux",
                "gpu": ("amd", "intel", "nvidia")[i % 3],
                "proton": ("stable", "experimental", "native")[i % 3],
            }
            f.write(json.dumps(record, separators=(",", ":")).encode())
        f.write(b"]")
    archive = directory / "synthetic.tar.gz"
    with tarfile.open(archive, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
        tar.add(source, arcname="synthetic.json", recursive=False)
    source.unlink()
    digest = hashlib.file_digest(archive.open("rb"), "sha256").hexdigest()
    return archive, Archive("synthetic:phase2b-evidence", digest)


def community(database: Database, directory: Path, count: int = 10000):
    path, pinned = reports(directory, count)
    return import_archive(path, cache_path(database.path), pinned)
