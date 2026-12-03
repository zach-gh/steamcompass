"""Profile tracking intervals; shared observations never establish another profile's start."""

import sqlite3

COMBINED = "US:USD:Steam-activatable:base:unconditional"
DIRECT = "US:USD:direct-Steam:base:unconditional"


def reconcile(
    c: sqlite3.Connection, pid: int, aid: int, now: float, *, source: bool = False
) -> None:
    row = c.execute(
        "SELECT tracking AND (manual=1 OR EXISTS(SELECT 1 FROM wishlist_sources s "
        "WHERE s.profile_id=w.profile_id AND s.appid=w.appid AND s.present=1)) "
        "FROM wishlist w WHERE profile_id=? AND appid=?",
        (pid, aid),
    ).fetchone()
    current = c.execute(
        "SELECT id,started FROM tracking_periods WHERE profile_id=? AND appid=? AND ended IS NULL",
        (pid, aid),
    ).fetchone()
    boundary = c.execute(
        "SELECT max(coalesce(ended,started)) FROM tracking_periods WHERE profile_id=? AND appid=?",
        (pid, aid),
    ).fetchone()[0]
    if boundary is not None:
        now = max(now, boundary)
    active = bool(row and row[0])
    changed = active != bool(current)
    if current and not active:
        c.execute("UPDATE tracking_periods SET ended=max(started,?) WHERE id=?", (now, current[0]))
    elif active and not current:
        c.execute(
            "INSERT INTO tracking_periods(profile_id,appid,started,origin) VALUES(?,?,?,'local')",
            (pid, aid, now),
        )
    if source and changed:
        c.execute(
            "UPDATE wishlist SET revision=revision+1,changed=? WHERE profile_id=? AND appid=?",
            (now, pid, aid),
        )
