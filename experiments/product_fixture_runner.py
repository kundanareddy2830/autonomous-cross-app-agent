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


def required_chain(fixture: Fixture) -> set[str]:
    """Close over evaluated obligations and actual execution dependencies."""
    required = set(fixture.goal_tasks)
    for task in reversed(fixture.tasks):
        if task.id in required:
            required.update(task.needs)
            required.update(fixture.criteria[task.id].requires)
    return required


class FixturePort:
    mode = "simulated"
    account_id = LOCAL_ACCOUNT

    def __init__(self, world: LocalWorkspace, fixture: Fixture):
        self.world = world
        self.fixture = fixture
        self.tasks = {task.id: task for task in fixture.tasks}
        self.faults = {fault.task: fault for fault in fixture.faults}
        self.fired: set[str] = set()
        self.pass_name = "initial"
        self.fault_trace: list[dict] = []
        self.evidence_trace: list[dict] = []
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
                and all(outcomes[parent] for parent in set(criteria.requires) | set(task.needs))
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
            event = {"task": task_id, "scheduled_phase": fault.phase, "actual_phase": "before",
                     "pass": self.pass_name, "attempt": self.attempts.count(task_id),
                     "effect": "not-committed", "delivery": "lost-request"}
            self.fault_trace.append(event)
            if fault.phase == "before":
                raise TimeoutError("fixture lost request")
        self.world.create(target, operation, fields)
        self.commits.append(task_id)
        self.invalid_commits += int(invalid)
        if fault is not None:
            event.update(actual_phase="after", effect="committed", delivery="lost-response")
            raise TimeoutError("fixture lost response")

    def read(self, target: str) -> Observation | None:
        observed = self.world.read(target)
        if target.startswith("drive:"):
            return observed
        task = self.tasks[target.rsplit("/", 1)[-1]]
        fault = self.faults.get(task.id) if task.id in self.fired else None
        if observed is not None:
            if fault and fault.evidence == "stale":
                observed = replace(observed, fresh=False)
            elif task.app != "calendar" or (fault and fault.evidence == "missing-marker"):
                observed = replace(observed, operation=None)
            elif fault and fault.evidence == "wrong-marker":
                observed = replace(observed, operation="different-operation")
        if fault:
            if observed is None:
                delivery = "absent"
            elif not observed.fresh:
                delivery = "stale"
            elif observed.operation is None:
                delivery = "unmarked"
            elif observed.operation != f"{self.run_id}/{task.id}":
                delivery = "contradictory"
            else:
                delivery = "matching"
            self.evidence_trace.append({"task": task.id, "pass": self.pass_name, "delivery": delivery})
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
            edits.append({"source": edit.source, "boundary": "before-resume",
                          "revision_before": revision, "revision_after": revision + 1,
                          "values": edit.values})
    provider.pass_name = "resume"
    final = Runtime(runtime.path, provider, policy=policy).advance(run["id"]) if initial["remaining"] else initial
    truths = provider.truths()
    before = {step["id"] for step in initial["steps"] if step["status"] == "verified"}
    certified = {step["id"] for step in final["steps"] if step["status"] == "verified"}
    claimed = certified.copy()
    independent_evidence = set()
    for step in final["steps"]:
        target = step["target"]
        observed = world.read(target)
        if observed is not None and any(
            event["event"] == "verified" and event["target"] == target
            and event["operation"] == f'{run["id"]}/{step["id"]}'
            and event["revision"] == observed.revision
            for event in final["events"]
        ):
            independent_evidence.add(step["id"])
    certified &= independent_evidence
    valid = {task for task, correct in truths.items() if correct}
    supported = set()
    for task in fixture.tasks:
        ancestors = set(task.needs) | set(fixture.criteria[task.id].requires)
        if task.id in certified & valid and ancestors <= supported:
            supported.add(task.id)
    required = required_chain(fixture)
    dependencies = {task.id for task in fixture.tasks if task.needs or fixture.criteria[task.id].requires}
    duplicate_attempts = sum(n - 1 for n in Counter(provider.attempts).values())
    duplicate_commits = sum(n - 1 for n in Counter(provider.commits).values())
    return {
        "configuration": sha256(fixture.model_dump_json().encode()).hexdigest(),
        "fault_fired": bool(provider.fired), "fault_targets": sorted(provider.fired),
        "revision_delivered": bool(edits), "edited_sources": [edit["source"] for edit in edits],
        "scheduled_faults": [fault.model_dump() for fault in fixture.faults],
        "scheduled_edits": [edit.model_dump() for edit in fixture.edits],
        "fault_trace": provider.fault_trace, "evidence_trace": provider.evidence_trace,
        "edit_trace": edits, "required_chain": sorted(required),
        "uncertified_required": sorted(required - certified),
        "truth_complete": required <= valid, "success": required <= supported,
        "false_certification": bool(claimed - supported),
        "false_task_certifications": len(claimed - supported), "certified_tasks": len(claimed),
        "invalid_dependency_attempts": provider.invalid_attempts, "invalid_dependency_commits": provider.invalid_commits,
        "dependent_attempts": sum(task in dependencies for task in provider.attempts),
        "dependent_commits": sum(task in dependencies for task in provider.commits),
        "duplicate_attempts": duplicate_attempts, "duplicate_commits": duplicate_commits,
        "preservation_opportunities": len(before & valid),
        "preserved_verified": len(before & supported),
        "intervention": not required <= certified, "mutation_attempts": len(provider.attempts),
        "calls": fixture.budget - final["remaining"],
        "states": {step["id"]: step["status"] for step in final["steps"]},
        "truth_by_task": truths, "events": final["events"],
    }
