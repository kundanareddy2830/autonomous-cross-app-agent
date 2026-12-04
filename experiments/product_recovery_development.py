"""Controlled product recovery development study, independent of the frozen cohort."""

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from backend.product.local import LocalWorkspace
from backend.product.provider import Fields, LOCAL_ACCOUNT, Observation
from backend.product.recovery import RecoveryPolicy
from backend.product.runtime import Runtime


FULL = "Prepare a Sheets summary, schedule Calendar, and prepare an email draft."
CALENDAR = "Schedule a Calendar event and prepare an email draft."
SHEETS = "Prepare a Sheets summary and an email draft."


@dataclass(frozen=True)
class Case:
    name: str
    goal: str = FULL
    app: str = "calendar"
    outcome: str = "after"
    edit: str = ""
    read: str = "current"
    budget: int = 40


CASES = (
    Case("normal", outcome="none"),
    Case("calendar-after-full"),
    Case("calendar-after-short", goal=CALENDAR),
    Case("calendar-before", goal=CALENDAR, outcome="before"),
    Case("calendar-token-removed", goal=CALENDAR, read="unmarked"),
    Case("calendar-wrong-token", goal=CALENDAR, read="wrong"),
    Case("calendar-replacement", goal=CALENDAR, edit="replacement", read="unmarked"),
    Case("calendar-read-unavailable", goal=CALENDAR, read="unavailable"),
    Case("sheets-after-full", app="sheets"),
    Case("sheets-before", goal=SHEETS, app="sheets", outcome="before"),
    Case("sheets-after-short", goal=SHEETS, app="sheets"),
    Case("draft-after", goal="Prepare an email draft.", app="gmail-draft"),
    Case("unrelated-source-edit", edit="note"),
    Case("relevant-source-edit", edit="revenue"),
    Case("tight-budget", goal=CALENDAR, budget=5),
    Case("calendar-changed-output", goal=CALENDAR, edit="output"),
)

POLICIES = {
    "provider_scoped": RecoveryPolicy(),
    "ack_scoped": RecoveryPolicy("acknowledgment"),
    "set_based_scoped": RecoveryPolicy("hypotheses"),
    "calendar_id_scoped": RecoveryPolicy("calendar-identity"),
    "provider_whole": RecoveryPolicy(field_scoped=False),
}


class FaultPort:
    """All policies see this same port. Evaluator inspection bypasses it."""

    mode = "simulated"
    account_id = LOCAL_ACCOUNT

    def __init__(self, world: LocalWorkspace, case: Case) -> None:
        self.world = world
        self.case = case
        self.fired = False
        self.attempted: list[tuple[str, str]] = []
        self.invalid_dependency_attempts = 0
        self.invalid_dependency_commits = 0

    def create(self, target: str, operation: str, fields: Fields) -> None:
        self.attempted.append((target, operation))
        invalid_dependency = False
        for locator in str(fields.get("source_outputs", "")).split(", "):
            if not locator:
                continue
            app, run_id = locator.split(":", 1)
            record = self.world.read(locator)
            if record is None or record.operation != f"{run_id}/{app}":
                self.invalid_dependency_attempts += 1
                invalid_dependency = True
                break
        inject = not self.fired and target.startswith(self.case.app + ":")
        if inject and self.case.outcome == "before":
            self.fired = True
            raise TimeoutError("simulated dropped request")
        self.world.create(target, operation, fields)
        self.invalid_dependency_commits += int(invalid_dependency)
        if inject and self.case.outcome == "after":
            self.fired = True
            raise TimeoutError("simulated lost response")

    def read(self, target: str) -> Observation | None:
        found = self.world.read(target)
        if found is None:
            return None
        if not target.startswith("calendar:") and not target.startswith("drive:"):
            # Current range values or draft content are not historical receipts.
            return replace(found, operation=None)
        if self.fired and target.startswith(self.case.app + ":"):
            match self.case.read:
                case "unavailable":
                    return None
                case "unmarked":
                    return replace(found, operation=None)
                case "known-stale":
                    return replace(found, fresh=False)
                case "wrong-account":
                    return replace(found, account_id="other-tenant")
                case "copied" | "copy-detected":
                    _, run_id = target.split(":", 1)
                    return replace(found, operation=f"{run_id}/calendar",
                                   marker_eligible=self.case.read == "copied")
                case "wrong":
                    return replace(found, operation="superseded-operation")
        return found


def mutate_fixture(world: LocalWorkspace, case: Case, target: str) -> None:
    with closing(sqlite3.connect(world.path)) as db, db:
        match case.edit:
            case "note" | "revenue":
                source = world.read("drive:quarterly")
                assert source is not None
                source.fields[case.edit] = "edited" if case.edit == "note" else 500
                db.execute("UPDATE objects SET fields=?,revision=revision+1 WHERE target=?",
                           (json.dumps(source.fields), source.target))
            case "replacement":
                db.execute("UPDATE objects SET operation=?,revision=revision+1 WHERE target=?",
                           ("external-writer", target))
            case "output":
                db.execute("UPDATE objects SET fields=?,revision=revision+1 WHERE target=?",
                           (json.dumps({"period": "Other"}), target))


def run_case(root: Path, case: Case, policy: RecoveryPolicy) -> dict:
    root.mkdir()
    world = LocalWorkspace(root / "provider.sqlite")
    provider = FaultPort(world, case)
    runtime = Runtime(root / "run.sqlite", provider, policy=policy)
    started = perf_counter_ns()
    run = runtime.preview(case.goal, budget=case.budget)
    key = run["id"]
    runtime.approve(key, run["proposed"])
    initial = runtime.advance(key)
    first_calls = case.budget - initial["remaining"]
    target = next(step["target"] for step in initial["steps"] if step["app"] == case.app)
    mutate_fixture(world, case, target)
    # Recreate the executor, preserving only durable execution state and provider state.
    final = Runtime(runtime.path, provider, policy=policy).advance(key) if initial["remaining"] else initial
    elapsed = perf_counter_ns() - started
    source = world.read("drive:quarterly")
    assert source is not None

    def correct(step: dict) -> bool:
        observation = world.read(step["target"])
        approved = run["proposed"][step["target"]]
        return (observation is not None and observation.fields == approved
                and observation.operation == f'{key}/{step["app"]}'
                and all(source.fields[field] == approved[field] for field in step["fields"]))

    valid_by_app: dict[str, bool] = {}
    for step in final["steps"]:
        valid_by_app[step["app"]] = correct(step) and all(valid_by_app[name] for name in step["needs"])
    certified = all(step["status"] == "verified" for step in final["steps"])
    preserved = [step["app"] for step in initial["steps"] if step["status"] == "verified"
                 and valid_by_app[step["app"]]]
    duplicates = sum(count - 1 for count in Counter(provider.attempted).values())
    return {
        "case": case.name, "fault_fired": provider.fired, "truth_complete": all(valid_by_app.values()),
        "certified": certified, "success": certified and all(valid_by_app.values()),
        "false_certification": certified and not all(valid_by_app.values()),
        "preservation_opportunities": len(preserved),
        "preserved_verified": sum(step["app"] in preserved and step["status"] == "verified"
                                  for step in final["steps"]),
        "intervention": not certified, "duplicate_attempts": duplicates,
        "invalid_dependency_attempts": provider.invalid_dependency_attempts,
        "invalid_dependency_commits": provider.invalid_dependency_commits,
        "dependent_attempts": sum(bool(run["proposed"][target].get("source_outputs"))
                                  for target, _ in provider.attempted),
        "dependent_commits": sum(bool(run["proposed"][target].get("source_outputs"))
                                 and world.read(target) is not None for target, _ in provider.attempted),
        "certified_tasks": sum(step["status"] == "verified" for step in final["steps"]),
        "false_task_certifications": sum(step["status"] == "verified" and not valid_by_app[step["app"]]
                                         for step in final["steps"]),
        "mutation_attempts": len(provider.attempted),
        "revision_delivered": case.edit in {"note", "revenue"} and source.revision > 1,
        "calls": case.budget - final["remaining"],
        "resume_calls": initial["remaining"] - final["remaining"], "initial_calls": first_calls,
        "elapsed_ns": elapsed, "states": {step["app"]: step["status"] for step in final["steps"]},
        "events": final["events"],
    }


def run(output: Path) -> None:
    with TemporaryDirectory(prefix="product-study-") as tmp:
        data = {name: [run_case(Path(tmp) / f"{name}-{case.name}", case, policy) for case in CASES]
                for name, policy in POLICIES.items()}
    output.write_text(json.dumps({"cases": [asdict(case) for case in CASES],
                                 "results": data}, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
