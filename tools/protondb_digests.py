"""Ephemeral exact-content identity once, with separate per-export eligibility counts.

No stable report/reporter identity is asserted. Only aggregate statistics are exported.
"""


class Digests:
    def __init__(self, c):
        self.c = c
        c.execute(
            "CREATE TABLE exact(digest BLOB PRIMARY KEY,oct INTEGER NOT NULL,nov INTEGER NOT NULL,"
            "eligible_oct INTEGER NOT NULL,eligible_nov INTEGER NOT NULL) "
            "WITHOUT ROWID"
        )
        c.execute(
            "CREATE TABLE coarse(digest BLOB PRIMARY KEY,oct INTEGER NOT NULL,"
            "nov INTEGER NOT NULL) "
            "WITHOUT ROWID"
        )

    def add(self, kind, digest, mask):
        if mask not in (1, 2) or kind not in (0, 1, 2):
            raise ValueError("invalid digest category")
        oct_count, nov_count = int(mask == 1), int(mask == 2)
        if kind == 0:
            self.c.execute(
                "INSERT INTO exact VALUES(?,?,?,0,0) ON CONFLICT(digest) "
                "DO UPDATE SET oct=oct+excluded.oct,nov=nov+excluded.nov",
                (digest, oct_count, nov_count),
            )
        elif kind == 1:
            self.c.execute(
                "INSERT INTO coarse VALUES(?,?,?) ON CONFLICT(digest) "
                "DO UPDATE SET oct=oct+excluded.oct,nov=nov+excluded.nov",
                (digest, oct_count, nov_count),
            )
        else:
            col = "eligible_oct" if mask == 1 else "eligible_nov"
            source = "oct" if mask == 1 else "nov"
            updated = self.c.execute(
                f"UPDATE exact SET {col}={col}+1 WHERE digest=? AND {col}<{source}", (digest,)
            )
            if updated.rowcount != 1:
                raise ValueError("eligibility requires a matching counted observation")

    def duplicates(self, mask):
        col = "oct" if mask == 1 else "nov"
        return {
            name: {
                "distinct": self.c.execute(
                    f"SELECT count(*) FROM {table} WHERE {column}>0"
                ).fetchone()[0],
                "duplicate_occurrences": self.c.execute(
                    f"SELECT coalesce(sum({column}-1),0) FROM {table} WHERE {column}>0"
                ).fetchone()[0],
            }
            for name, table, column in (
                ("exact_content", "exact", col),
                ("coarse_equivalent", "coarse", col),
                ("eligible_exact_content", "exact", "eligible_" + col),
            )
        }

    def overlap(self):
        return {
            name: {
                "both_exports": self.c.execute(
                    f"SELECT count(*) FROM {table} WHERE {oct_col}>0 AND {nov_col}>0"
                ).fetchone()[0],
                "only_october": self.c.execute(
                    f"SELECT count(*) FROM {table} WHERE {oct_col}>0 AND {nov_col}=0"
                ).fetchone()[0],
                "only_november": self.c.execute(
                    f"SELECT count(*) FROM {table} WHERE {oct_col}=0 AND {nov_col}>0"
                ).fetchone()[0],
            }
            for name, table, oct_col, nov_col in (
                ("exact_content", "exact", "oct", "nov"),
                ("coarse_equivalent", "coarse", "oct", "nov"),
                ("eligible_exact_content", "exact", "eligible_oct", "eligible_nov"),
            )
        }
