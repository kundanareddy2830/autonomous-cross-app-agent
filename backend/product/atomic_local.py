"""Qualified, single-writer Sheets commit evidence for the localhost simulator."""

from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3

from .commit_witness import Witness, bind_readback, issue
from .local import LocalWorkspace
from .provider import Fields, Observation

# Synthetic fixture material. Live adapters require separately provisioned keys
# and provider-specific qualification of the writer and read-back scope.
_SIMULATOR_KEY = b"ppae-local-simulation-witness-v1"


class AtomicLocalWorkspace(LocalWorkspace):
    def __init__(self, path: Path) -> None:
        super().__init__(path)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS app_witnesses (target TEXT PRIMARY KEY, evidence TEXT NOT NULL)")

    def create(self, target: str, operation: str, fields: Fields) -> None:
        if not target.startswith("sheets:"):
            super().create(target, operation, fields)
            return
        witness = issue(_SIMULATOR_KEY, self.account_id, target, operation, fields)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO objects VALUES (?, 1, ?, ?)", (target, json.dumps(fields), operation))
            db.execute("INSERT INTO app_witnesses VALUES (?, ?)", (target, json.dumps(asdict(witness))))

    def read(self, target: str) -> Observation | None:
        if not target.startswith("sheets:"):
            return super().read(target)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT revision, fields, operation, evidence FROM objects "
                "LEFT JOIN app_witnesses USING (target) WHERE target=?", (target,),
            ).fetchone()
        if row is None:
            return None
        observation = Observation(target, row[0], json.loads(row[1]), account_id=self.account_id)
        try:
            witness = Witness(**json.loads(row[3])) if row[3] else None
        except (TypeError, ValueError):
            witness = None
        if witness is not None and witness.operation != row[2]:
            witness = None
        return bind_readback(_SIMULATOR_KEY, observation, witness, protected_atomic_snapshot=True)
