"""Persistent local Workspace simulation. This database represents provider objects."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .provider import Fields, LOCAL_ACCOUNT, Observation


class LocalWorkspace:
    mode = "simulated"
    account_id = LOCAL_ACCOUNT

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS objects (
                target TEXT PRIMARY KEY, revision INTEGER, fields TEXT, operation TEXT UNIQUE
            )""")
            db.execute("INSERT OR IGNORE INTO objects VALUES (?, 1, ?, NULL)",
                       ("drive:quarterly", json.dumps({"revenue": 120000, "period": "Q4", "note": "Internal"})))

    def read(self, target: str) -> Observation | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT revision, fields, operation FROM objects WHERE target=?", (target,)).fetchone()
        return Observation(target, row[0], json.loads(row[1]), row[2]) if row else None

    def create(self, target: str, operation: str, fields: Fields) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO objects VALUES (?, 1, ?, ?)", (target, json.dumps(fields), operation))
