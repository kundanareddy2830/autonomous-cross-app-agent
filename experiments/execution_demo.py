"""Execute the quarterly review workflow in an isolated simulator."""

import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.agent.execution import ExecutionResult, WorkflowExecutor
from backend.agent.planning import WorkflowPlanner
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import SimulatorHarness
from backend.llm.planning_model import MockPlannerModel
from backend.state.schemas import (
    ArgumentBinding, ArtifactLocator, ArtifactReference, ExecutionBudget, ExecutionSetup,
)
from backend.state.store import StateStore
from backend.verification.runtime import RuntimeVerifier, authorize_simulated_effect
from experiments.planning_demo import TOOLS, example_proposal, example_request


def run_demo(directory: Path) -> ExecutionResult:
    request = example_request()
    request = request.model_copy(update={
        "objective": request.objective.replace("an empty Sheets workbook", "a Sheets workbook populated from the summary"),
        "budget": ExecutionBudget(max_tool_calls=40),
    })
    proposal = example_proposal(request)
    registry = simulator_registry()
    planning_grants = frozenset(
        grant for name in TOOLS for grant in registry.resolve(name).required_authorizations
    )
    grants = planning_grants | {"sim.sheets.read", "sim.calendar.read", "sim.gmail.read", "sim.python.read"}
    planner = WorkflowPlanner(
        MockPlannerModel((json.dumps(proposal),)), registry, grants=planning_grants, allowed_tools=TOOLS,
    )
    store = StateStore(directory / "execution.sqlite", effect_verifier=authorize_simulated_effect)
    runtime = SimulatorHarness(directory).runtime(store, grants=grants)
    executor = WorkflowExecutor(store, runtime, RuntimeVerifier())
    summary_id = proposal["tasks"][2]["arguments"]["source_ids"][0]
    workflow_id = executor.submit(planner.plan(request).plan, setup=ExecutionSetup(
        external_artifacts=(ArtifactLocator(app="drive", object_id="drive-report"),),
        argument_bindings=(ArgumentBinding(
            task_id="workbook", argument="rows", reference=ArtifactReference(artifact_id=summary_id), field="rows",
        ),),
    ))
    return executor.run(workflow_id)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="ppae-execution-") as directory:
        result = run_demo(Path(directory))
        print(json.dumps({
            "completed": result.completed,
            "tool_calls": result.tool_calls,
            "tasks": {task.id: task.status.value for task in result.tasks},
            "events": [asdict(event) for event in result.events],
        }, indent=2))
        raise SystemExit(0 if result.completed else 1)
