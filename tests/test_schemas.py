from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from backend.state.schemas import (
    Artifact, ArtifactReference, DependencyContract, Evidence, ExecutionBudget,
    ExecutionStatus, OperationIdentity, RecoveryDecision, RecoveryStrategy, Task,
    ToolOutcome, ToolOutcomeStatus, ToolRequest, ValidityStatus, Workflow,
)

NOW = datetime(2026, 12, 1, tzinfo=UTC)
REPORT = ArtifactReference(artifact_id="report", fields=("revenue",))


def task(task_id, **kwargs):
    return Task(
        id=task_id, objective="Process report", tool="drive.read",
        risk="read_only", reversibility="not_applicable", **kwargs,
    )


def operation(**kwargs):
    return OperationIdentity(
        workflow_id="run", task_id="read", logical_operation_id="op", **kwargs,
    )


def test_workflow_round_trip():
    contract = DependencyContract(
        producer_task_id="read", consumer_task_id="analyze", reference=REPORT,
    )
    workflow = Workflow(
        id="run", goal="Analyze revenue", budget=ExecutionBudget(max_tool_calls=10),
        tasks=(task("read", outputs=(REPORT,)), task("analyze", inputs=(REPORT,))),
        contracts=(contract,),
    )
    assert Workflow.model_validate_json(workflow.model_dump_json()) == workflow


def test_completed_task_can_have_uncertain_validity():
    completed = task("read", status=ExecutionStatus.COMPLETED)
    assert completed.validity is ValidityStatus.UNCERTAIN
    assert task("read", status="completed", validity="INVALID").validity is ValidityStatus.INVALID


@pytest.mark.parametrize("task_id", ["", "  "])
def test_invalid_task_id(task_id):
    with pytest.raises(ValidationError, match="at least 1 character"):
        task(task_id)


def test_contract_requires_fields_or_condition():
    with pytest.raises(ValidationError, match="fields or a condition"):
        DependencyContract(
            producer_task_id="read", consumer_task_id="analyze",
            reference={"artifact_id": "report"},
        )


def test_contract_rejects_unknown_task():
    with pytest.raises(ValidationError, match="unknown task"):
        Workflow(
            id="run", goal="Analyze report", budget={"max_tool_calls": 10},
            tasks=(task("read", outputs=(REPORT,)),),
            contracts=({"producer_task_id": "read", "consumer_task_id": "missing", "reference": REPORT},),
        )


def test_workflow_rejects_missing_contract_for_produced_input():
    with pytest.raises(ValidationError, match="requires a dependency contract"):
        Workflow(
            id="run", goal="Analyze report", budget={"max_tool_calls": 10},
            tasks=(task("read", outputs=(REPORT,)), task("analyze", inputs=(REPORT,))),
        )


def test_contract_rejects_field_outside_declared_scope():
    contract = DependencyContract(
        producer_task_id="read", consumer_task_id="analyze",
        reference=ArtifactReference(artifact_id="report", fields=("title",)),
    )
    with pytest.raises(ValidationError, match="must match producer outputs and consumer inputs"):
        Workflow(
            id="run", goal="Analyze report", budget={"max_tool_calls": 10},
            tasks=(task("read", outputs=(REPORT,)), task("analyze", inputs=(REPORT,))),
            contracts=(contract,),
        )


def test_workflow_rejects_cycle():
    with pytest.raises(ValidationError, match="form a DAG"):
        Workflow(
            id="run", goal="Analyze report", budget={"max_tool_calls": 10},
            tasks=(task("a", inputs=(REPORT,), outputs=(REPORT,)),
                   task("b", inputs=(REPORT,), outputs=(REPORT,))),
            contracts=(
                DependencyContract(producer_task_id="a", consumer_task_id="b", reference=REPORT),
                DependencyContract(producer_task_id="b", consumer_task_id="a", reference=REPORT),
            ),
        )


@pytest.mark.parametrize("revision", [{"version": "etag-2"}, {"fingerprint": "sha256:abc"}])
def test_artifact_revision_round_trip(revision):
    artifact = Artifact(id="report", app="drive", object_id="42", kind="file", observed_at=NOW, **revision)
    assert Artifact.model_validate_json(artifact.model_dump_json()) == artifact


def test_artifact_requires_revision():
    with pytest.raises(ValidationError, match="version or fingerprint"):
        Artifact(id="report", app="drive", object_id="42", kind="file", observed_at=NOW)


def test_evidence_serializes_provenance():
    evidence = Evidence(
        id="e", source="drive.read", observation_id="obs", artifact=REPORT,
        observed_values={"revenue": 12}, observed_at=NOW, operation_id="op",
    )
    assert Evidence.model_validate_json(evidence.model_dump_json()) == evidence


def test_request_retries_can_share_logical_operation_and_key():
    first = operation(attempt=1, idempotency_key="key")
    retry = operation(attempt=2, idempotency_key="key")
    request = ToolRequest(operation=retry, tool="drive.read")
    assert request.operation.logical_operation_id == first.logical_operation_id
    assert request.operation.idempotency_key == first.idempotency_key
    assert request.operation != first
    with pytest.raises(ValidationError, match="greater than 0"):
        operation(attempt=0)


def test_unknown_tool_outcome_is_distinct_from_confirmed_failure():
    unknown = ToolOutcome(operation=operation(attempt=1), status="unknown", error="time out")
    failed = ToolOutcome(operation=operation(attempt=1), status="confirmed_failure", error="rejected")
    assert unknown.status is ToolOutcomeStatus.UNKNOWN
    assert failed.status is ToolOutcomeStatus.CONFIRMED_FAILURE
    with pytest.raises(ValidationError, match="requires an explanation"):
        ToolOutcome(operation=operation(attempt=1), status="unknown")


@pytest.mark.parametrize("strategy", ["probe", "rollback", "compensate"])
def test_recovery_strategy_round_trip(strategy):
    decision = RecoveryDecision(strategy=strategy, rationale="Inspect prior effect")
    assert decision.strategy is RecoveryStrategy(strategy)
    assert RecoveryDecision.model_validate_json(decision.model_dump_json()) == decision


@pytest.mark.parametrize("limits", [
    {"max_tool_calls": 0},
    {"max_tool_calls": True},
    {"max_tool_calls": 1, "max_recoveries_per_task": -1},
    {"max_tool_calls": 1, "max_recoveries_per_workflow": 0},
])
def test_budget_rejects_invalid_limits(limits):
    with pytest.raises(ValidationError):
        ExecutionBudget(**limits)
