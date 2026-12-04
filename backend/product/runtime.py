"""Single-owner durable product execution and independent simulator read-back."""

from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .plans import model_plan, plan
from .provider import LOCAL_ACCOUNT, Provider
from .recovery import RecoveryPolicy


def encode(data: object) -> str:
    return json.dumps(data, sort_keys=True)


class Runtime:
    def __init__(self, path: Path, provider: Provider, *,
                 policy: RecoveryPolicy = RecoveryPolicy(),
                 propose: Callable[[str, tuple[str, ...]], str] | None = None) -> None:
        self.path = path
        self.provider = provider
        self.policy = policy
        self.propose = propose
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, snapshot TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, run TEXT, detail TEXT);
            """)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _save(self, run: dict, event: str, **detail: object) -> None:
        with self._db() as db:
            db.execute("INSERT INTO runs VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET snapshot=excluded.snapshot",
                       (run["id"], encode(run)))
            db.execute("INSERT INTO events(run, detail) VALUES (?, ?)",
                       (run["id"], encode({"event": event, **detail})))

    def preview(self, goal: str, *, budget: int = 40) -> dict:
        steps = plan(goal) if self.propose is None else model_plan(goal, self.propose)
        return self.preview_workflow(
            goal, [dict(asdict(step), id=step.app, sources={"drive:quarterly": list(step.fields)})
                   for step in steps], budget=budget,
            planner="offline-catalog" if self.propose is None else "model-catalog",
        )

    def preview_workflow(self, goal: str, steps: list[dict], *, budget: int, planner: str) -> dict:
        """Accept application-validated plans, never caller JSON from the HTTP surface."""
        if not 1 <= budget <= 100:
            raise ValueError("Tool-call budget must be between 1 and 100.")
        run_id = uuid4().hex
        run = {"id": run_id, "goal": goal, "mode": self.provider.mode, "remaining": budget, "approved": None,
               "policy": asdict(self.policy), "account_id": self.provider.account_id, "planner": planner,
               "steps": [dict(step, target=f"{step['app']}:{run_id}" +
                              (f"/{step['id']}" if planner == "validated-fixture" else ""), status="pending")
                         for step in steps]}
        self._save(run, "plan-preview")
        sources = self._read_sources(run)
        if any(source is None for source in sources.values()):
            raise ValueError("A configured source is unavailable.")
        targets = {step["id"]: step["target"] for step in run["steps"]}
        run["proposed"] = {step["target"]: self._payload(
            step, sources, [targets[name] for name in step["needs"]]
        ) for step in run["steps"]}
        run["source_revisions"] = {key: source.revision for key, source in sources.items()}
        self._save(run, "write-preview")
        return self.get(run_id)

    def get(self, run_id: str) -> dict:
        with self._db() as db:
            row = db.execute("SELECT snapshot FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise ValueError("Unknown run.")
            events = db.execute("SELECT detail FROM events WHERE run=? ORDER BY id", (run_id,)).fetchall()
        return dict(json.loads(row[0]), events=[json.loads(event[0]) for event in events])

    def _load(self, run_id: str) -> dict:
        run = self.get(run_id)
        del run["events"]
        if run.get("account_id", LOCAL_ACCOUNT) != self.provider.account_id:
            raise ValueError("Provider account does not match the stored run.")
        if run["mode"] != self.provider.mode:
            raise ValueError("Provider mode does not match the stored run.")
        if run.get("policy", asdict(RecoveryPolicy())) != asdict(self.policy):
            raise ValueError("Recovery policy does not match the stored run.")
        return run

    def _charge(self, run: dict, role: str, target: str) -> None:
        if run["remaining"] <= 0:
            raise ValueError("Tool-call budget exhausted.")
        run["remaining"] -= 1
        self._save(run, "charged", role=role, target=target)

    def _read(self, run: dict, target: str):
        self._charge(run, "verification", target)
        observed = self.provider.read(target)
        if (observed is None or observed.account_id != self.provider.account_id
                or observed.target != target or not observed.fresh):
            return None
        return observed

    @staticmethod
    def _scopes(step: dict) -> dict:
        return step.get("sources", {"drive:quarterly": step["fields"]})

    def _read_sources(self, run: dict) -> dict:
        targets = sorted({target for step in run["steps"] for target in self._scopes(step)})
        return {target: self._read(run, target) if run["remaining"] else None for target in targets}

    @classmethod
    def _payload(cls, step: dict, sources: dict, dependencies: list[str]) -> dict:
        data = {field: sources[target].fields[field]
                for target, fields in cls._scopes(step).items() for field in fields}
        if dependencies:
            data["source_outputs"] = ", ".join(dependencies)
        return data

    def approve(self, run_id: str, writes: dict) -> dict:
        run = self._load(run_id)
        if run["mode"] != "simulated":
            raise PermissionError("Real writes require a separate account-bound grant.")
        if encode(writes) != encode(run.get("proposed")):
            raise ValueError("Approval must match the displayed writes.")
        run["approved"] = writes
        self._save(run, "exact-simulated-write-grant", writes=writes)
        return self.get(run_id)

    def advance(self, run_id: str, *, interrupt: bool = False) -> dict:
        run = self._load(run_id)
        if self.provider.mode != "simulated":
            raise PermissionError("Live execution is not enabled in this product checkpoint.")
        if run["approved"] is None:
            raise ValueError("Review and approve the exact simulated writes first.")
        if run["remaining"] < 1:
            raise ValueError("Tool-call budget exhausted.")
        sources = self._read_sources(run)
        original = run.get("source_revisions", {"drive:quarterly": run.get("source_revision")})
        verified: dict[str, str] = {}
        for step in run["steps"]:
            target = step["target"]
            task_id = step.get("id", step["app"])
            operation = f'{run["id"]}/{task_id}'
            scopes = self._scopes(step)
            if not all(name in verified for name in step["needs"]):
                step["status"] = "blocked"
                continue
            if any(sources[key] is None or not set(fields) <= sources[key].fields.keys()
                   for key, fields in scopes.items()):
                step["status"] = "source-unverified"
                continue
            expected = self._payload(step, sources, [verified[name] for name in step["needs"]])
            revision_changed = any(sources[key].revision != original.get(key) for key in scopes)
            if expected != run["approved"][target] or (revision_changed and not self.policy.field_scoped):
                step["status"] = "approval-stale"
                continue
            if step.get("dispatched"):
                if run["remaining"] < 1:
                    step["status"] = "uncertain"
                    continue
                observed = self._read(run, target)
            else:
                if run["remaining"] < 2:
                    step["status"] = "budget-blocked"
                    continue
                step.update(dispatched=True, status="uncertain")
                # Persist intent and debit before the provider call. A crash never
                # changes the durable replay guard back to unattempted.
                self._charge(run, "mutation", target)
                try:
                    self.provider.create(target, operation, expected)
                except (TimeoutError, ConnectionError):
                    self._save(run, "provider-outcome-unknown", target=target, operation=operation)
                    continue
                if interrupt:
                    self._save(run, "simulated-interruption", target=target, operation=operation)
                    break
                step["acknowledged"] = True
                self._save(run, "provider-acknowledgment", target=target, operation=operation)
                observed = self._read(run, target)
            if self.policy.confirms(observed, target=target, operation=operation, expected=expected,
                                    acknowledged=step.get("acknowledged", False),
                                    account_id=run.get("account_id", LOCAL_ACCOUNT)):
                assert observed is not None
                step["status"] = "verified"
                verified[task_id] = target
                self._save(run, "verified", target=target, revision=observed.revision, operation=operation,
                           source_revisions={key: sources[key].revision for key in scopes}, source_fields=scopes)
            else:
                step["status"] = "uncertain"
                self._save(run, "needs-intervention", target=target, operation=operation)
        self._save(run, "advance-finished")
        return self.get(run_id)
