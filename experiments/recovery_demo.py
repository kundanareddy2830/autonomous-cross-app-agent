"""Controlled recovery and full-restart comparison on separate simulator worlds."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.agent.execution import WorkflowExecutor
from backend.agent.plans import ValidatedPlan, validate_plan
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import SimulatorHarness
from backend.ppae.recovery import RecoveryController
from backend.ppae.validity import ValidityAnalyzer
from backend.state.schemas import ArtifactLocator, ExecutionBudget, ExecutionSetup, OperationIdentity
from backend.state.store import StateStore
from backend.tools.registry import ToolRegistry
from backend.verification.runtime import RuntimeVerifier, authorize_simulated_effect
from experiments.planning_demo import example_proposal, example_request

REPORT = "drive-report"
EDITED_REPORT = "category,revenue\nHardware,42\nSoftware,18"


def review_plan(registry: ToolRegistry, *, budget: ExecutionBudget | None = None) -> ValidatedPlan:
    request = example_request().model_copy(update={"budget": budget or ExecutionBudget(max_tool_calls=45)})
    proposal = example_proposal(request)
    proposal["goal"] = "Read the quarterly report, summarize its rows, and schedule an independent review meeting."
    proposal["tasks"] = [task for task in proposal["tasks"] if task["id"] in {"read", "meeting", "summarize"}]
    scopes = {
        "read": {"artifact_id": REPORT, "fields": ["title"]},
        "meeting": {"artifact_id": REPORT, "fields": ["title"]},
        "summarize": {"artifact_id": REPORT, "fields": ["text"]},
    }
    for task in proposal["tasks"]:
        task["inputs"] = [scopes[task["id"]]]
    proposal["contracts"] = [edge | {"reference": scopes[edge["consumer_task_id"]]}
                             for edge in proposal["contracts"] if edge["producer_task_id"] == "read"]
    return validate_plan(json.dumps(proposal), registry)


def build_review(directory: Path, *, budget: ExecutionBudget | None = None):
    directory.mkdir(exist_ok=True)
    harness = SimulatorHarness(directory)
    registry = simulator_registry()
    store = StateStore(directory / "recovery.sqlite", effect_verifier=authorize_simulated_effect)
    grants = frozenset(grant for spec in registry.specifications() for grant in spec.required_authorizations)
    runtime = harness.runtime(store, grants=grants)
    verifier = RuntimeVerifier()
    executor = WorkflowExecutor(store, runtime, verifier)
    controller = RecoveryController(store, ValidityAnalyzer(store, verifier, registry=registry), executor)
    workflow_id = executor.submit(review_plan(registry, budget=budget), setup=ExecutionSetup(
        external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),),
    ))
    return workflow_id, harness, store, runtime, executor, controller


def observe_edit(workflow_id, harness, runtime):
    harness.modify_artifact(REPORT, {"text": EDITED_REPORT})
    request = runtime.prepare_intent(OperationIdentity(
        workflow_id=workflow_id, task_id="__probe-drive", logical_operation_id="trigger-read", attempt=1,
    ), "drive.read", {"object_id": REPORT})
    runtime.execute(request)


def run_demo(directory: Path) -> dict:
    workflow_id, harness, store, runtime, executor, controller = build_review(directory / "preserving")
    initial = executor.run(workflow_id)
    if not initial.completed:
        raise RuntimeError("initial review did not complete")
    observe_edit(workflow_id, harness, runtime)
    before = len(store.attempt_history(workflow_id))
    result = controller.run(workflow_id)
    attempts = store.attempt_history(workflow_id)

    # The full restart uses an isolated simulator so it cannot duplicate a live effect.
    baseline_id, baseline_harness, baseline_store, _, baseline_executor, _ = build_review(directory / "full-restart")
    baseline_harness.modify_artifact(REPORT, {"text": EDITED_REPORT})
    baseline = baseline_executor.run(baseline_id)
    actual_tasks = [item for item in attempts if item.request.operation.logical_operation_id.startswith("recover:")]
    baseline_tasks = [item for item in baseline_store.attempt_history(baseline_id)
                      if item.request.operation.logical_operation_id.startswith("exec:")]
    total = actual_tasks[0].outcome.observations[0].observed_values["total"] if actual_tasks else None
    return {
        "recovery_status": result.reason,
        "recovery_strategies": [item.strategy.value for item in result.decisions],
        "recovery_tool_calls_after_trigger_read": len(attempts) - before,
        "recovery_primary_actions": len(actual_tasks),
        "preserved_tasks": [item for item in result.report.retained_completed_task_ids
                            if item not in {action.request.operation.task_id for action in actual_tasks}],
        "recovered_summary_total": total,
        "full_restart_completed": baseline.completed,
        "full_restart_primary_actions": len(baseline_tasks),
        "full_restart_tool_calls": baseline.tool_calls,
    }


if __name__ == "__main__":
    with TemporaryDirectory(prefix="ppae-recovery-") as directory:
        print(json.dumps(run_demo(Path(directory)), indent=2))
