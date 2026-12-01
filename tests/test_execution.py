import json

import pytest

from backend.agent.execution import WorkflowExecutor
from backend.agent.plans import validate_plan
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import FaultKind, SimulatorHarness
from backend.environments.simulated.world import provider_id
from backend.state.schemas import (
    ArgumentBinding, ArtifactLocator, ArtifactReference, ExecutionBudget, ExecutionSetup,
    ExecutionStatus, OperationIdentity, ValidityStatus,
)
from backend.state.store import StateStore
from backend.verification.runtime import RuntimeVerifier, authorize_simulated_effect
from experiments.planning_demo import example_proposal, example_request

REPORT = "drive-report"


class Session:
    def __init__(self, directory, *, denied=None, approval=None):
        self.path = directory / "execution.sqlite"
        self.harness = SimulatorHarness(directory)
        self.registry = simulator_registry()
        self.grants = frozenset(
            grant for spec in self.registry.specifications() for grant in spec.required_authorizations
            if grant != denied
        )
        self.approval = approval
        self.reopen()

    def reopen(self):
        self.store = StateStore(self.path, effect_verifier=authorize_simulated_effect)
        self.runtime = self.harness.runtime(self.store, grants=self.grants)
        self.executor = WorkflowExecutor(
            self.store, self.runtime, RuntimeVerifier(), approve_irreversible=self.approval,
        )

    def submit_review(self, *, budget=40, transform=None):
        request = example_request().model_copy(update={"budget": ExecutionBudget(max_tool_calls=budget)})
        raw = example_proposal(request)
        raw["goal"] = raw["goal"].replace("an empty Sheets workbook", "a populated Sheets workbook")
        summary = raw["tasks"][2]["arguments"]["source_ids"][0]
        if transform:
            transform(raw)
        return self.executor.submit(validate_plan(json.dumps(raw), self.registry), setup=ExecutionSetup(
            external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),),
            argument_bindings=(ArgumentBinding(
                task_id="workbook", argument="rows", reference=ArtifactReference(artifact_id=summary), field="rows",
            ),),
        ))

    def submit_mail(self, *, duplicate=False):
        draft = provider_id("gmail", "mail-fixture")
        output = {"artifact_id": draft}
        tasks = [{
            "id": "draft", "objective": "Prepare the draft", "tool": "gmail.draft",
            "arguments": {
                "creation_key": "mail-fixture", "title": "Review", "recipients": ["finance@example.test"],
                "body": "Fixture",
            }, "outputs": [output],
        }]
        contracts = []
        for task_id in (("send", "send-again") if duplicate else ("send",)):
            tasks.append({
                "id": task_id, "objective": "Send the draft", "tool": "gmail.send",
                "arguments": {"object_id": draft}, "inputs": [output], "outputs": [output],
            })
            contracts.append({
                "producer_task_id": "draft", "consumer_task_id": task_id, "reference": output,
                "condition": "exists",
            })
        proposed = {
            "id": "send-run", "goal": "Handle a test draft", "tasks": tasks, "contracts": contracts,
            "budget": {"max_tool_calls": 25},
        }
        return self.executor.submit(validate_plan(json.dumps(proposed), self.registry))

    def action_attempts(self, workflow_id):
        return tuple(
            record for record in self.store.attempt_history(workflow_id)
            if record.request.operation.logical_operation_id.startswith("exec:")
        )

    def inject(self, workflow_id, task_id, operation_id, fault):
        self.harness.inject_fault(OperationIdentity(
            workflow_id=workflow_id, task_id=task_id, logical_operation_id=operation_id, attempt=1,
        ), fault)


def states(result):
    return {task.id: (task.status, task.validity) for task in result.tasks}


def test_review_pipeline_schedules_dependencies_and_binds_verified_spreadsheet_rows(tmp_path):
    session = Session(tmp_path)
    workflow = session.submit_review()
    result = session.executor.run(workflow)
    assert result.completed
    assert result.tool_calls == 17
    assert len(session.store.attempt_history(workflow)) == result.tool_calls
    assert all(task.validity is ValidityStatus.VALID for task in result.tasks)

    actions = session.action_attempts(workflow)
    by_task = {item.request.operation.task_id: item for item in actions}
    assert set(by_task) == {"read", "meeting", "summarize", "workbook", "draft"}
    assert by_task["read"].dispatched_at <= by_task["meeting"].dispatched_at
    assert by_task["read"].dispatched_at <= by_task["summarize"].dispatched_at
    assert by_task["summarize"].dispatched_at <= by_task["workbook"].dispatched_at
    assert max(by_task["meeting"].dispatched_at, by_task["workbook"].dispatched_at) <= by_task["draft"].dispatched_at
    snapshot = session.store.load_workflow(workflow)
    assert {(item.producer_task_id, item.consumer_task_id) for item in snapshot.contracts} == {
        ("read", "meeting"), ("read", "summarize"), ("summarize", "workbook"),
        ("meeting", "draft"), ("workbook", "draft"),
    }

    summary, = by_task["summarize"].outcome.observations
    assert by_task["workbook"].request.arguments["rows"] == summary.observed_values["rows"]
    assert by_task["workbook"].request.arguments["rows"]
    draft, = by_task["draft"].outcome.observations
    assert draft.observed_values["status"] == "draft"
    assert {event.phase for event in result.events} >= {"dispatch", "outcome", "verifying", "completed"}


def test_missing_postcondition_readback_blocks_dependents_even_after_reported_success(tmp_path):
    session = Session(tmp_path)
    workflow = session.submit_review()
    session.inject(workflow, "__probe-drive", "probe:2", FaultKind.MISSING_OBSERVATION)
    result = session.executor.run(workflow)
    assert not result.completed
    read, = session.action_attempts(workflow)
    assert read.outcome.status.value == "reported_success"
    assert states(result)["read"] == (ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN)
    assert any(event.code == "no_readback" for event in result.events)
    assert any(event.code == "dependency_not_verified" for event in result.events)


def test_capability_denial_blocks_write_at_runtime(tmp_path):
    session = Session(tmp_path, denied="sim.gmail.write")
    workflow = session.submit_review()
    result = session.executor.run(workflow)
    assert states(result)["draft"] == (ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN)
    assert any(event.code == "capability_denied" and event.task_id == "draft" for event in result.events)
    assert "draft" not in {item.request.operation.task_id for item in session.action_attempts(workflow)}
    assert states(result)["workbook"][0] is ExecutionStatus.COMPLETED


def test_unapproved_irreversible_send_never_dispatches(tmp_path):
    session = Session(tmp_path)
    workflow = session.submit_mail()
    result = session.executor.run(workflow)
    assert not result.completed
    assert any(event.code == "irreversible_action_requires_approval" for event in result.events)
    assert [item.request.tool for item in session.action_attempts(workflow)] == ["gmail.draft"]


def test_action_requires_an_authorized_postcondition_probe(tmp_path):
    session = Session(tmp_path, denied="sim.gmail.read")
    workflow = session.submit_review()
    result = session.executor.run(workflow)
    assert states(result)["draft"][0] is ExecutionStatus.BLOCKED
    assert any(event.code == "capability_denied" and event.task_id == "draft" for event in result.events)
    assert all(item.request.tool != "gmail.draft" for item in session.action_attempts(workflow))


def test_approved_send_cannot_dispatch_twice_on_same_draft(tmp_path):
    session = Session(tmp_path, approval=lambda task, args: True)
    workflow = session.submit_mail(duplicate=True)
    result = session.executor.run(workflow)
    assert states(result)["send"][0] is ExecutionStatus.COMPLETED
    assert states(result)["send-again"][0] is ExecutionStatus.BLOCKED
    assert sum(item.request.tool == "gmail.send" for item in session.action_attempts(workflow)) == 1
    assert sum(item.tool == "gmail.send" and item.committed for item in session.harness.evaluator_effects()) == 1


@pytest.mark.parametrize("fault,committed", [
    (FaultKind.TIMEOUT_BEFORE_COMMIT, False), (FaultKind.TIMEOUT_AFTER_COMMIT, True),
])
def test_ambiguous_send_stays_blocked_after_restart_without_auto_retry(tmp_path, fault, committed):
    session = Session(tmp_path, approval=lambda task, args: True)
    workflow = session.submit_mail()
    session.inject(workflow, "send", "exec:send", fault)
    first = session.executor.run(workflow)
    assert states(first)["send"][0] is ExecutionStatus.BLOCKED
    prior = session.action_attempts(workflow)
    session.reopen()
    restarted = session.executor.run(workflow)
    assert states(restarted)["send"] == (ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN)
    assert session.action_attempts(workflow) == prior
    effect, = [item for item in session.harness.evaluator_effects() if item.tool == "gmail.send"]
    assert effect.committed is committed
    assert any(event.code == "unresolved_or_incomplete_dispatch" for event in restarted.events)


@pytest.mark.parametrize("dispatch_marker", [False, True])
def test_restart_distinguishes_unsubmitted_intent_from_uncertain_dispatch(tmp_path, dispatch_marker):
    session = Session(tmp_path)
    workflow = session.submit_review()
    identity = OperationIdentity(
        workflow_id=workflow, task_id="read", logical_operation_id="exec:read", attempt=1,
        idempotency_key="exec:read",
    )
    request = session.runtime.prepare_intent(identity, "drive.read", {"object_id": REPORT})
    if dispatch_marker:
        session.store.record_dispatch(request)
    session.reopen()
    result = session.executor.run(workflow)
    assert result.completed is (not dispatch_marker)
    attempts = [item for item in session.action_attempts(workflow) if item.request.operation.task_id == "read"]
    assert len(attempts) == 1
    assert (attempts[0].outcome is None) is dispatch_marker


def test_restart_of_verified_work_uses_only_additional_readback(tmp_path):
    session = Session(tmp_path)
    workflow = session.submit_review()
    first = session.executor.run(workflow)
    assert first.completed
    before = session.action_attempts(workflow)
    session.reopen()
    restarted = session.executor.run(workflow)
    assert restarted.completed
    assert restarted.tool_calls > first.tool_calls
    assert session.action_attempts(workflow) == before
    assert all(event.code != "action" for event in restarted.events)


def test_budget_counts_probes_and_persists_across_restart(tmp_path):
    session = Session(tmp_path)
    workflow = session.submit_review(budget=1)
    first = session.executor.run(workflow)
    assert first.tool_calls == 1
    assert not session.action_attempts(workflow)
    assert any(event.code == "tool_call_budget_exhausted" for event in first.events)
    session.reopen()
    again = session.executor.run(workflow)
    assert again.tool_calls == 1
    assert not again.completed


def test_does_not_dispatch_when_budget_cannot_cover_independent_verification(tmp_path):
    session = Session(tmp_path)
    workflow = session.submit_review(budget=2)
    result = session.executor.run(workflow)
    assert result.tool_calls == 1
    assert not session.action_attempts(workflow)
    assert any(event.code == "tool_call_budget_exhausted" for event in result.events)


def test_untrusted_output_claim_is_rejected_before_dispatch(tmp_path):
    def replace_output(proposal):
        proposal["tasks"][-1]["outputs"][0]["artifact_id"] = "made-up-mail-id"

    session = Session(tmp_path)
    workflow = session.submit_review(transform=replace_output)
    outcome = session.executor.run(workflow)
    assert any(event.code == "unexpected_output_identity" and event.task_id == "draft" for event in outcome.events)
    assert all(item.request.tool != "gmail.draft" for item in session.action_attempts(workflow))


def test_binding_requires_a_declared_input_field(tmp_path):
    session = Session(tmp_path)
    proposed = example_proposal(example_request())
    plan = validate_plan(json.dumps(proposed), session.registry)
    with pytest.raises(ValueError, match="in-scope declared input"):
        session.executor.submit(plan, setup=ExecutionSetup(
            external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),),
            argument_bindings=(ArgumentBinding(
                task_id="workbook", argument="rows",
                reference=ArtifactReference(artifact_id="not-a-declared-input"), field="rows",
            ),),
        ))
    assert not session.store.workflow_ids()
