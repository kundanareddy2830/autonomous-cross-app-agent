"""Development-only durable provider emulator for one explicitly approved intent."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3

from .capabilities import EffectRead, Finding, Intent, Receipt


class SimulatedReceiptLedger:
    """Receipt and target indexes are separate read surfaces of one trusted emulator."""

    def __init__(self, path: Path, approved: Intent) -> None:
        self.path = path
        self.approved = approved
        with self._transaction() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS receipt (
                operation TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE,
                target TEXT NOT NULL, finding TEXT NOT NULL
            )""")
            connection.execute("""CREATE TABLE IF NOT EXISTS committed (
                target TEXT PRIMARY KEY, operation TEXT NOT NULL UNIQUE, token TEXT NOT NULL UNIQUE
            )""")

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path, timeout=2)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection

    def inject_initial_outcome(self, finding: Finding) -> None:
        """Fixture-only setup. Runtime recovery never receives this method."""
        intent = self.approved
        if finding not in {Finding.APPLIED, Finding.NOT_APPLIED}:
            raise ValueError("fixture requires a conclusive receipt")
        with self._transaction() as connection:
            connection.execute("INSERT INTO receipt VALUES (?, ?, ?, ?)",
                               (intent.operation, intent.idempotency_key, intent.target, finding.value))
            if finding is Finding.APPLIED:
                connection.execute("INSERT INTO committed VALUES (?, ?, ?)",
                                   (intent.target, intent.operation, intent.idempotency_key))

    def lookup(self, intent: Intent) -> Receipt | None:
        if intent != self.approved:
            return None
        with self._transaction() as connection:
            row = connection.execute("SELECT operation,token,target,finding FROM receipt WHERE operation=?",
                                     (intent.operation,)).fetchone()
        return Receipt(*row[:3], Finding(row[3])) if row else None

    def read_target(self, target: str) -> EffectRead:
        if target != self.approved.target:
            raise PermissionError("target outside approved scope")
        with self._transaction() as connection:
            row = connection.execute("SELECT operation FROM committed WHERE target=?", (target,)).fetchone()
        return EffectRead(target, row[0] if row else None)

    def retry(self, intent: Intent) -> bool:
        if intent != self.approved or intent.irreversible:
            return False
        with self._transaction() as connection:
            receipt = connection.execute("SELECT token,target,finding FROM receipt WHERE operation=?",
                                         (intent.operation,)).fetchone()
            if receipt != (intent.idempotency_key, intent.target, Finding.NOT_APPLIED.value):
                return False
            conflicting = connection.execute("SELECT 1 FROM committed WHERE target=? OR operation=? OR token=?",
                                             (intent.target, intent.operation, intent.idempotency_key)).fetchone()
            if conflicting:
                return False
            connection.execute("INSERT INTO committed VALUES (?, ?, ?)",
                               (intent.target, intent.operation, intent.idempotency_key))
            connection.execute("UPDATE receipt SET finding=? WHERE operation=?",
                               (Finding.APPLIED.value, intent.operation))
        return True
