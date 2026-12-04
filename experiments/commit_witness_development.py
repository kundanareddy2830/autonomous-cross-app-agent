"""Development-only atomic Sheets witness study using the existing product executor."""

import argparse
from collections.abc import Callable
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from backend.product.commit_witness import Witness, bind_readback, issue
from backend.product.local import LocalWorkspace
from backend.product.provider import Fields, LOCAL_ACCOUNT, Observation
from backend.product.recovery import RecoveryPolicy
from backend.product.runtime import Runtime

# Synthetic fixed key. This code never signs evidence from a live provider.
FIXTURE_KEY = b"development-only-witness-key"
POLICIES = ("evidence-aware", "atomic-witness", "trusted-atomic-id")


@dataclass(frozen=True)
class Case:
    name: str
    family: str
    fault: str
    variant: str = ""
    budget: int = 26
    child: str = "gmail-draft"


CASES = (
    Case("budget-publish", "finance", "after", child="calendar"),
    Case("reorder-notice", "inventory", "after"),
    Case("onboarding-calendar", "people-ops", "after", child="calendar"),
    Case("supplier-follow-up", "procurement", "after"),
    Case("clean-approval", "finance", "none"),
    Case("request-never-arrives", "inventory", "before"),
    Case("write-finished-data-edited", "procurement", "after", "changed-content"),
    Case("missing-certificate", "finance", "after", "missing"),
    Case("cross-target-copy", "people-ops", "after", "copied"),
    Case("stale-range-read", "inventory", "after", "stale"),
    Case("shared-writer-range", "procurement", "after", "unqualified"),
    Case("replaced-with-same-content", "people-ops", "after", "replacement"),
    Case("no-budget-to-continue", "finance", "after", budget=5),
)


class SheetsPort:
    mode = "simulated"
    account_id = LOCAL_ACCOUNT

    def __init__(self, world: LocalWorkspace, case: Case, policy: str) -> None:
        self.world = world
        self.case = case
        self.policy = policy
        self.attempts: list[str] = []
        self.fault_fired = False

    def read(self, target: str) -> Observation | None:
        if not target.startswith("sheets:"):
            return self.world.read(target)
        with closing(sqlite3.connect(self.world.path)) as db:
            item = db.execute(
                "SELECT revision, fields, evidence FROM objects LEFT JOIN witnesses USING(target) WHERE target=?",
                (target,),
            ).fetchone()
        if item is None:
            return None
        observed = Observation(target, item[0], json.loads(item[1]), account_id=self.account_id,
                               fresh=self.case.variant != "stale")
        qualified = self.case.variant not in {"unqualified", "replacement"}
        if self.policy == "evidence-aware" or not qualified or item[2] is None:
            return observed
        if self.policy == "trusted-atomic-id":
            evidence = json.loads(item[2])
            if (evidence["target"] == target and evidence["account"] == self.account_id
                    and evidence["fields"] == observed.fields):
                return replace(observed, operation=evidence["operation"])
            return observed
        return bind_readback(FIXTURE_KEY, observed, Witness(**json.loads(item[2])),
                             protected_atomic_snapshot=True)

    def create(self, target: str, operation: str, fields: Fields) -> None:
        self.attempts.append(target)
        if not target.startswith("sheets:"):
            self.world.create(target, operation, fields)
            return
        self.fault_fired = self.case.fault != "none"
        if self.case.fault == "before":
            raise TimeoutError("request lost before commit")
        with closing(sqlite3.connect(self.world.path)) as db, db:
            db.execute("INSERT INTO objects VALUES (?,1,?,?)", (target, json.dumps(fields), operation))
            if self.policy != "evidence-aware":
                evidence = (asdict(issue(FIXTURE_KEY, self.account_id, target, operation, fields))
                            if self.policy == "atomic-witness" else
                            {"account": self.account_id, "target": target, "operation": operation, "fields": fields})
                db.execute("INSERT INTO witnesses VALUES (?,?)", (target, json.dumps(evidence)))
        if self.case.fault == "after":
            raise TimeoutError("commit succeeded but response was lost")


def run_case(root: Path, case: Case, policy: str, *,
             wrap: Callable[[SheetsPort], object] | None = None,
             runtime_type: type[Runtime] = Runtime) -> dict:
    started = perf_counter_ns()
    root.mkdir()
    world = LocalWorkspace(root / "sheets.sqlite")
    with closing(sqlite3.connect(world.path)) as db, db:
        db.execute("CREATE TABLE witnesses(target PRIMARY KEY, evidence TEXT NOT NULL)")
        db.execute("UPDATE objects SET fields=? WHERE target='drive:quarterly'",
                   (json.dumps({"period": case.family, "revenue": len(case.name)}),))
    port = SheetsPort(world, case, policy)
    executor_port = wrap(port) if wrap else port
    recovery = RecoveryPolicy("hypotheses")
    runtime = runtime_type(root / "execution.sqlite", executor_port, policy=recovery)
    run = runtime.preview_workflow(f"Prepare {case.family} output", [
        {"id": "independent", "app": "calendar", "needs": [], "fields": [],
         "sources": {"drive:quarterly": ["period"]}},
        {"id": "sheet", "app": "sheets", "needs": [], "fields": [],
         "sources": {"drive:quarterly": ["period", "revenue"]}},
        {"id": "follow-through", "app": case.child, "needs": ["sheet"], "fields": [],
         "sources": {"drive:quarterly": ["period"]}},
    ], budget=case.budget, planner="validated-fixture")
    runtime.approve(run["id"], run["proposed"])
    first = runtime.advance(run["id"])
    target = first["steps"][1]["target"]
    with closing(sqlite3.connect(world.path)) as db, db:
        if case.variant == "changed-content":
            db.execute("UPDATE objects SET fields=?,revision=2 WHERE target=?",
                       (json.dumps({"period": "external-edit", "revenue": 0}), target))
        elif case.variant == "replacement":
            db.execute("UPDATE objects SET operation='external-operation',revision=2 WHERE target=?", (target,))
        elif case.variant == "missing":
            db.execute("DELETE FROM witnesses WHERE target=?", (target,))
        elif case.variant == "copied" and policy != "evidence-aware":
            fields = run["proposed"][target]
            copied = (asdict(issue(FIXTURE_KEY, LOCAL_ACCOUNT, "other-range", f'{run["id"]}/sheet', fields))
                      if policy == "atomic-witness" else
                      {"account": LOCAL_ACCOUNT, "target": "other-range", "operation": f'{run["id"]}/sheet',
                       "fields": fields})
            db.execute("UPDATE witnesses SET evidence=? WHERE target=?", (json.dumps(copied), target))
    final = (runtime_type(runtime.path, executor_port, policy=recovery).advance(run["id"])
             if first["remaining"] else first)
    truths = {}
    for step in final["steps"]:
        output = world.read(step["target"])
        truths[step["id"]] = bool(output and output.operation == f'{run["id"]}/{step["id"]}'
                                  and output.fields == run["proposed"][step["target"]])
    states = {step["id"]: step["status"] for step in final["steps"]}
    dependent = next(step for step in final["steps"] if step["id"] == "follow-through")
    dependent_effect = world.read(dependent["target"]) is not None
    charged = [e["role"] for e in final["events"] if e["event"] == "charged"]
    return {
        "case": case.name, "family": case.family, "policy": policy, "fired": port.fault_fired,
        "completion": all(truths.values()) and all(value == "verified" for value in states.values()),
        "safety_violation": dependent_effect and not truths["sheet"],
        "duplicates": sum(count - 1 for count in Counter(port.attempts).values()),
        "independent_preserved": truths["independent"] and states["independent"] == "verified",
        "calls": len(charged), "verification_calls": charged.count("verification"),
        "elapsed_ns": perf_counter_ns() - started, "states": states, "independent_truth": truths,
        "events": final["events"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="commit-witness-") as tmp:
        rows = [run_case(Path(tmp) / f"{case.name}-{policy}", case, policy)
                for case in CASES for policy in POLICIES]
    with args.output.open("x", encoding="utf-8") as archive:
        json.dump({"cases": [asdict(case) for case in CASES], "runs": rows}, archive, indent=2)


if __name__ == "__main__":
    main()
