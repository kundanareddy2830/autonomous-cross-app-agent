"""Single-owner SQLite recovery journal with write-ahead per-call debits."""

from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, replace
import json
from pathlib import Path
import sqlite3
from typing import TypeVar

from .planner import Action, Choice, Outcome, Scope, State, advance, rejection

T = TypeVar("T")


def _encode(value: object) -> str:
    return json.dumps(value, default=sorted, sort_keys=True)


class Journal:
    """One runtime owns a journal. Reopening never resumes an interrupted mutation."""

    def __init__(self, path: Path, initial: State, configuration: str) -> None:
        if min(initial.calls, initial.decisions) < 0:
            raise ValueError("negative budget")
        self.path = path
        with self.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS state (id PRIMARY KEY, config, snapshot, pending, charges, mutation_at)")
            db.execute("CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, event TEXT)")
            db.execute("INSERT OR IGNORE INTO state VALUES (1, ?, ?, NULL, 0, 0)",
                       (configuration, _encode(asdict(initial))))
            if db.execute("SELECT config FROM state").fetchone()[0] != configuration:
                raise ValueError("journal configuration mismatch")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _state(db: sqlite3.Connection) -> State:
        data = json.loads(db.execute("SELECT snapshot FROM state").fetchone()[0])
        for key in ("facts", "applied", "used", "unresolved"):
            data[key] = frozenset(data[key])
        return State(**data)

    def read(self) -> State:
        with self.transaction() as db:
            return self._state(db)

    def events(self) -> list[dict]:
        with self.transaction() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT event FROM audit ORDER BY id")]

    @staticmethod
    def _log(db: sqlite3.Connection, event: dict) -> None:
        db.execute("INSERT INTO audit(event) VALUES (?)", (_encode(event),))

    def invalidate(self, scopes: dict[str, Scope], target: str, revision: int,
                   changed: frozenset[str] | None,
                   dependencies: tuple[tuple[str, str], ...] = ()) -> None:
        """The caller supplies a trusted complete field delta or None for unknown scope."""
        with self.transaction() as db:
            if db.execute("SELECT pending FROM state").fetchone()[0]:
                raise RuntimeError("finish or recover pending intent first")
            current = self._state(db)
            lost = {key for key, scope in scopes.items()
                    if scope.target == target and scope.revision != revision
                    and (changed is None or not scope.fields or scope.fields & changed)}
            # Edges are contract-relevant producer/consumer pairs, supplied by
            # the experiment's validated dependency catalog.
            while True:
                downstream = {consumer for producer, consumer in dependencies if producer in lost}
                if downstream <= lost:
                    break
                lost |= downstream
            db.execute("UPDATE state SET snapshot=?", (_encode(asdict(
                replace(current, facts=current.facts - lost))),))
            self._log(db, {"revision": revision, "target": target, "invalidated": sorted(lost)})

    def begin(self, choice: Choice, expected: State) -> None:
        with self.transaction() as db:
            if db.execute("SELECT pending FROM state").fetchone()[0]:
                raise RuntimeError("recover pending intent first")
            current = self._state(db)
            if expected != current:
                raise RuntimeError("stale decision")
            action = choice.action
            if action is not None:
                reason = rejection(action, current)
                if reason:
                    raise PermissionError(reason)
                db.execute("UPDATE state SET pending=?, charges=0, mutation_at=0", (_encode(asdict(action)),))
            self._log(db, {"selected": action.key if action else None, "rank": choice.rank,
                           "candidates": choice.audit, "expanded": choice.expanded,
                           "truncated": choice.truncated, "remaining": asdict(current)})

    def call(self, role: str, invoke: Callable[[], T]) -> T:
        if role not in {"verification", "mutation"}:
            raise ValueError("invalid call role")
        with self.transaction() as db:
            pending, charged, mutation_at = db.execute("SELECT pending, charges, mutation_at FROM state").fetchone()
            if pending is None or charged >= json.loads(pending)["calls"]:
                raise RuntimeError("no available call reservation")
            if role == "mutation" and not json.loads(pending)["mutation"]:
                raise PermissionError("observation cannot mutate")
            if role == "mutation" and mutation_at:
                raise PermissionError("one mutation per reserved intent")
            db.execute("UPDATE state SET charges=charges+1, mutation_at=?",
                       (charged + 1 if role == "mutation" else mutation_at,))
            self._log(db, {"charge": role, "action": json.loads(pending)["key"]})
        return invoke()

    def finish(self, outcome: Outcome, *, interrupted: bool = False) -> State:
        if not isinstance(outcome, Outcome):
            raise ValueError("trusted adapter must classify its result")
        with self.transaction() as db:
            current = self._state(db)
            pending, charged, mutation_at = db.execute("SELECT pending, charges, mutation_at FROM state").fetchone()
            if pending is None:
                return current
            data = json.loads(pending)
            for key in ("needs", "verifies", "invalidates", "observes", "can_change"):
                data[key] = frozenset(data[key])
            action = Action(**data)
            if not charged or (action.mutation and outcome is Outcome.VERIFIED
                               and (not mutation_at or charged <= mutation_at)):
                outcome = Outcome.UNKNOWN
            next_state = advance(current, action, outcome, charged)
            db.execute("UPDATE state SET snapshot=?, pending=NULL, charges=0, mutation_at=0",
                       (_encode(asdict(next_state)),))
            self._log(db, {"action": action.key, "actual": outcome, "charged": charged,
                           "released": action.calls - charged, "interrupted": interrupted})
            return next_state

    def recover(self) -> State:
        """Write-ahead debits survive even if a crash occurred immediately before I/O."""
        return self.finish(Outcome.UNKNOWN, interrupted=True)
