"""Invented tiny enrichment sample for the explicitly isolated design demo only."""

import hashlib
import io
import json
import tarfile

from steamcompass.community import Archive, cache_path, import_archive
from steamcompass.database import Database
from steamcompass.enrichment import PublicObservation, write_public


def seed_facts(database: Database) -> None:
    with database.transaction(write=True) as c:
        appids = [
            r[0]
            for r in c.execute(
                "SELECT appid FROM library WHERE profile_id=1 ORDER BY appid LIMIT 12"
            )
        ]
        for i, appid in enumerate(appids):
            if i % 4 == 3:
                continue
            write_public(
                c,
                PublicObservation(
                    appid,
                    {
                        "app_type": "game",
                        "genres": ("Adventure", "Strategy") if i % 2 == 0 else ("Puzzle",),
                        "single_player": True,
                        "native_linux": i % 2 == 0,
                        "controller": "full",
                        "deck": ("verified", "playable", "unknown")[i % 3],
                        "review_positive": 90 if i else 0,
                        "review_negative": 10 if i else 0,
                        "review_total": 100 if i else 0,
                        "artwork": "local-placeholder",
                    },
                    1796030000.0,
                ),
            )
    if not appids:
        return
    records = [
        {
            "schema": "sc-synthetic-v1",
            "appid": appid,
            "timestamp": 1796030000 + i,
            "outcome": "works" if i % 2 == 0 else "problems",
            "os": "linux",
            "gpu": "unknown",
            "proton": "stable",
        }
        for appid in appids[:3]
        for i in range(4)
    ]
    raw = json.dumps(records).encode()
    archive = database.path.parent / "invented-demo.tar.gz"
    try:
        with tarfile.open(archive, "w:gz") as tar:
            member = tarfile.TarInfo("synthetic.json")
            member.size = len(raw)
            tar.addfile(member, io.BytesIO(raw))
        with archive.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        import_archive(
            archive, cache_path(database.path), Archive("synthetic:isolated-demo", digest)
        )
    finally:
        archive.unlink(missing_ok=True)
