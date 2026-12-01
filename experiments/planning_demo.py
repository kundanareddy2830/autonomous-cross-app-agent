"""Offline planning demonstration. It uses scripted model output and runs no tools."""

import json

from backend.agent.planning import PlanningRequest, PlanningResult, WorkflowPlanner
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.world import provider_id
from backend.llm.planning_model import MockPlannerModel
from backend.state.schemas import ArtifactReference, ExecutionBudget

OBJECTIVE = (
    "Read and summarize the quarterly sales report in Drive. Create an empty Sheets workbook linked "
    "to the summary, schedule a review on December 15 at 10:00 UTC with Finance linked to the report, "
    "and prepare an email draft for finance@example.test linking the workbook and review. Do not send it."
)

TOOLS = frozenset({"drive.read", "python.summarize", "sheets.create", "calendar.create", "gmail.draft"})


def example_request() -> PlanningRequest:
    return PlanningRequest(
        workflow_id="quarterly-review", objective=OBJECTIVE, budget=ExecutionBudget(max_tool_calls=10),
        available_inputs=(ArtifactReference(artifact_id="drive-report"),),
    )


def example_proposal(request: PlanningRequest) -> dict:
    report = {"artifact_id": "drive-report"}
    summary_id = provider_id("python", "summary:drive-report")
    summary = {"artifact_id": summary_id}
    sheet_id = provider_id("sheets", "quarterly-workbook")
    sheet = {"artifact_id": sheet_id}
    event_id = provider_id("calendar", "quarterly-meeting")
    event = {"artifact_id": event_id}
    draft = {"artifact_id": provider_id("gmail", "quarterly-draft")}

    def task(task_id, tool, objective, arguments, inputs, outputs):
        return {
            "id": task_id, "tool": tool, "objective": objective, "arguments": arguments,
            "inputs": inputs, "outputs": outputs,
        }

    def dependency(producer, consumer, reference):
        return {
            "producer_task_id": producer, "consumer_task_id": consumer,
            "reference": reference, "condition": "exists",
        }

    return {
        "id": request.workflow_id,
        "goal": request.objective,
        "budget": request.budget.model_dump(mode="json"),
        "tasks": [
            task(
                "read", "drive.read", "Read the quarterly report", {"object_id": "drive-report"},
                [report], [report],
            ),
            task(
                "summarize", "python.summarize", "Summarize the report", {"report_id": "drive-report"},
                [report], [summary],
            ),
            task("workbook", "sheets.create", "Create the workbook linked to the summary", {
                "creation_key": "quarterly-workbook", "title": "Quarterly review", "rows": [],
                "source_ids": [summary_id],
            }, [summary], [sheet]),
            task("meeting", "calendar.create", "Schedule the review with Finance", {
                "creation_key": "quarterly-meeting", "title": "Quarterly review",
                "start_at": "2026-12-15T10:00:00Z", "attendees": ["Finance"],
                "source_ids": ["drive-report"],
            }, [report], [event]),
            task("draft", "gmail.draft", "Prepare the review email", {
                "creation_key": "quarterly-draft", "title": "Quarterly review materials",
                "recipients": ["finance@example.test"], "body": "The workbook and meeting are linked.",
                "source_ids": [sheet_id, event_id],
            }, [sheet, event], [draft]),
        ],
        "contracts": [
            dependency("read", "summarize", report),
            dependency("read", "meeting", report),
            dependency("summarize", "workbook", summary),
            dependency("workbook", "draft", sheet),
            dependency("meeting", "draft", event),
        ],
    }


def run_demo() -> PlanningResult:
    request = example_request()
    registry = simulator_registry()
    grants = frozenset(
        grant for name in TOOLS for grant in registry.resolve(name).required_authorizations
    )
    model = MockPlannerModel((json.dumps(example_proposal(request)),))
    return WorkflowPlanner(model, registry, grants=grants, allowed_tools=TOOLS).plan(request)


if __name__ == "__main__":
    result = run_demo()
    graph = result.plan.graph
    print(json.dumps({
        "mode": "scripted mock; planning only",
        "objective": result.plan.workflow.goal,
        "parents": {task: graph.parents(task) for task in graph.topological_order()},
        "attempts": [attempt.model_dump(mode="json") for attempt in result.attempts],
    }, indent=2))
