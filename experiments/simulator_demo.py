"""Illustrative adapter-level report workflow. Run with python -m experiments.simulator_demo."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import SimulatorHarness
from backend.state.schemas import Artifact, ExecutionBudget, OperationIdentity, Task, ToolOutcomeStatus, Workflow
from backend.state.store import StateStore


def run_demo(directory: Path, *, seed: int = 23) -> dict[str, object]:
    registry = simulator_registry()
    steps = ("drive.read", "python.summarize", "sheets.create", "calendar.create", "gmail.draft")
    specs = tuple(registry.resolve(name) for name in steps)
    store = StateStore(directory / "demo.sqlite")
    store.create_workflow(Workflow(
        id="demo", goal="Prepare the quarterly review",
        tasks=tuple(Task(
            id=f"step-{index}", objective=spec.name, tool=spec.name, risk=spec.risk,
            reversibility=spec.reversibility,
        ) for index, spec in enumerate(specs, start=1)),
        budget=ExecutionBudget(max_tool_calls=10),
    ))
    harness = SimulatorHarness(directory, seed=seed)
    runtime = harness.runtime(store, grants=frozenset(
        grant for spec in specs for grant in spec.required_authorizations
    ))

    def run(step: int, **arguments) -> Artifact:
        task_id = f"step-{step}"
        request = runtime.prepare_intent(OperationIdentity(
            workflow_id="demo", task_id=task_id, logical_operation_id=task_id, attempt=1,
            idempotency_key=task_id,
        ), steps[step - 1], arguments)
        result = runtime.execute(request)
        if result.outcome.status is not ToolOutcomeStatus.REPORTED_SUCCESS or len(result.artifacts) != 1:
            raise RuntimeError(f"demonstration step {step} failed")
        return result.artifacts[0]

    report = run(1, object_id="drive-report")
    summary = run(2, report_id=report.object_id)
    sheet = run(3, creation_key="quarterly-review-sheet", title="Quarterly sales summary",
                rows=summary.fields["rows"], source_ids=[report.id, summary.id])
    event = run(4, creation_key="quarterly-review-meeting", title="Quarterly review",
                start_at="2026-12-15T10:00:00Z", attendees=["Finance Team"], source_ids=[sheet.id])
    draft = run(5, creation_key="quarterly-review-draft", title="Quarterly review materials",
                recipients=["finance@example.test"], body=f"Total revenue: {summary.fields['total']}",
                source_ids=[sheet.id, event.id])
    return {
        "report": report.id, "total": summary.fields["total"], "spreadsheet": sheet.id,
        "event": event.id, "draft": draft.id, "draft_status": draft.fields["status"],
    }


if __name__ == "__main__":
    with TemporaryDirectory(prefix="ppae-demo-") as directory:
        print(json.dumps(run_demo(Path(directory)), indent=2))
