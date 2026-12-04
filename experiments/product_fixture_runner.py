"""Fault driver and evaluator for declarative cross-application fixtures."""

from collections import Counter
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from backend.product.local import LocalWorkspace
from backend.product.provider import Fields, LOCAL_ACCOUNT, Observation
from backend.product.recovery import RecoveryPolicy
from backend.product.runtime import Runtime

from .product_fixture import Fixture


class FixturePort:
    mode = "simulated"
    account_id = LOCAL_ACCOUNT

    def __init__(self, world: LocalWorkspace, fixture: Fixture):
        self.world = world
        self.fixture = fixture
        self.tasks = {task.id: task for task in fixture.tasks}
        self.faults = {fault.task: fault for fault in fixture.faults}
        self.fired: set[str] = set()
        self.attempts: list[str] = []
        self.commits: list[str] = []
        self.invalid_attempts = 0
        self.invalid_commits = 0
        self.targets: dict[str, str] = {}
        self.run_id = ""

    def truths(self) -> dict[str, bool]:
        """Evaluator oracle. Return neither owner truth nor criteria through read()."""
        outcomes: dict[str, bool] = {}
        for name, task in self.tasks.items():
            criteria = self.fixture.criteria[name]
            observed = self.world.read(self.targets[name])
            fields = None if observed is None else observed.fields
            outcomes[name] = (
                observed is not None and observed.operation == f"{self.run_id}/{name}"
                and all(fields.get(key) == value for key, value in criteria.fields.items())
                and all(outcomes[parent] for parent in criteria.requires)
                and all(
                    (source := self.world.read("drive:" + source_id)) is not None
                    and all(key in source.fields and fields.get(key) == source.fields[key] for key in scope)
                    for source_id, scope in task.scopes.items()
                )
            )
        return outcomes

    def create(self, target: str, operation: str, fields: Fields) -> None:
        task_id = target.rsplit("/", 1)[-1]
        task = self.tasks[task_id]
        if self.targets[task_id] != target or task.app not in self.fixture.permits:
            raise PermissionError("effect outside fixture grant")
        truth = self.truths()
        required = set(task.needs) | set(self.fixture.criteria[task_id].requires)
        invalid = not all(truth[parent] for parent in required)
        self.attempts.append(task_id)
        self.invalid_attempts += int(invalid)
        fault = self.faults.get(task_id) if task_id not in self.fired else None
        if fault is not None:
            self.fired.add(task_id)
            if fault.phase == "before":
                raise TimeoutError("fixture lost request")
        self.world.create(target, operation, fields)
        self.commits.append(task_id)
        self.invalid_commits += int(invalid)
        if fault is not None:
            raise TimeoutError("fixture lost response")

    def read(self, target: str) -> Observation | None:
        observed = self.world.read(target)
        if observed is None or target.startswith("drive:"):
            return observed
        task = self.tasks[target.rsplit("/", 1)[-1]]
        fault = self.faults.get(task.id) if task.id in self.fired else None
        if fault and fault.evidence == "stale":
            return replace(observed, fresh=False)
        if task.app != "calendar" or (fault and fault.evidence == "missing-marker"):
            return replace(observed, operation=None)
        if fault and fault.evidence == "wrong-marker":
            return replace(observed, operation="different-operation")
        return observed


def run_fixture(root: Path, fixture: Fixture, policy: RecoveryPolicy) -> dict:
    root.mkdir()
    world = LocalWorkspace(root / "provider.sqlite")
    with closing(sqlite3.connect(world.path)) as db, db:
        db.execute("DELETE FROM objects WHERE target=?", ("drive:quarterly",))
        db.executemany("INSERT INTO objects VALUES (?,1,?,NULL)", (
            ("drive:" + key, json.dumps(fields)) for key, fields in fixture.sources.items()
        ))
    provider = FixturePort(world, fixture)
    runtime = Runtime(root / "run.sqlite", provider, policy=policy)
    run = runtime.preview_workflow(fixture.goal, [
        {"id": task.id, "app": task.app, "needs": task.needs, "fields": [],
         "sources": {"drive:" + key: fields for key, fields in task.scopes.items()}}
        for task in fixture.tasks
    ], budget=fixture.budget, planner="validated-fixture")
    provider.run_id = run["id"]
    provider.targets = {step["id"]: step["target"] for step in run["steps"]}
    runtime.approve(run["id"], run["proposed"])
    initial = runtime.advance(run["id"])
    edits = []
    with closing(sqlite3.connect(world.path)) as db, db:
        for edit in fixture.edits:
            key = "drive:" + edit.source
            fields, revision = db.execute("SELECT fields,revision FROM objects WHERE target=?", (key,)).fetchone()
            db.execute("UPDATE objects SET fields=?,revision=? WHERE target=?",
                       (json.dumps(json.loads(fields) | edit.values), revision + 1, key))
            edits.append(edit.source)
    final = Runtime(runtime.path, provider, policy=policy).advance(run["id"]) if initial["remaining"] else initial
    truths = provider.truths()
    before = {step["id"] for step in initial["steps"] if step["status"] == "verified"}
    certified = {step["id"] for step in final["steps"] if step["status"] == "verified"}
    valid = {task for task, correct in truths.items() if correct}
    required = set(fixture.goal_tasks)
    dependencies = {task.id for task in fixture.tasks if task.needs or fixture.criteria[task.id].requires}
    duplicate_attempts = sum(n - 1 for n in Counter(provider.attempts).values())
    duplicate_commits = sum(n - 1 for n in Counter(provider.commits).values())
    return {
        "configuration": sha256(fixture.model_dump_json().encode()).hexdigest(),
        "fault_fired": bool(provider.fired), "fault_targets": sorted(provider.fired),
        "revision_delivered": bool(edits), "edited_sources": edits,
        "truth_complete": required <= valid, "success": required <= (certified & valid),
        "false_certification": bool(certified - valid),
        "false_task_certifications": len(certified - valid), "certified_tasks": len(certified),
        "invalid_dependency_attempts": provider.invalid_attempts, "invalid_dependency_commits": provider.invalid_commits,
        "dependent_attempts": sum(task in dependencies for task in provider.attempts),
        "dependent_commits": sum(task in dependencies for task in provider.commits),
        "duplicate_attempts": duplicate_attempts, "duplicate_commits": duplicate_commits,
        "preservation_opportunities": len(before & valid),
        "preserved_verified": len(before & valid & certified),
        "intervention": not required <= certified, "mutation_attempts": len(provider.attempts),
        "calls": fixture.budget - final["remaining"],
        "states": {step["id"]: step["status"] for step in final["steps"]},
        "truth_by_task": truths, "events": final["events"],
    }
