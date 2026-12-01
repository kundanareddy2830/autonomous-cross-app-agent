from datetime import UTC, datetime
import sqlite3

import pytest
from pydantic import ValidationError

from backend.state.database import APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION
from backend.state.schemas import (
    Artifact,
    ArtifactReference,
    DependencyContract,
    Evidence,
    ExecutionStatus,
    OperationIdentity,
    RecoveryDecision,
    Task,
    ToolOutcome,
    ToolRequest,
    ValidityStatus,
    Workflow,
)
from backend.state.store import StateStore


def workflow(workflow_id="run"):
    return Workflow(
        id=workflow_id,
        goal="Notify the team",
        budget={"max_tool_calls": 10},
        tasks=(Task(
            id="send", objective="Send update", tool="gmail.send",
            risk="external_effect", reversibility="irreversible",
        ),),
    )


@pytest.fixture
def state(tmp_path):
    path = tmp_path / "runtime.sqlite"
    store = StateStore(path)
    store.create_workflow(workflow())
    return store, path


def request(attempt=1, operation_id="op", key="dedupe"):
    return ToolRequest(
        operation=OperationIdentity(
            workflow_id="run", task_id="send", logical_operation_id=operation_id,
            attempt=attempt, idempotency_key=key,
        ),
        tool="gmail.send",
    )


def evidence(evidence_id, *, values=None, presence="present", operation_id="op"):
    return Evidence(
        id=evidence_id, source="gmail.read", observation_id=f"obs-{evidence_id}",
        artifact={"artifact_id": "message"}, observed_values=values or {},
        observed_at=datetime.now(UTC), operation_id=operation_id, presence=presence,
    )


def test_snapshot_and_independent_updates_survive_reopen(state):
    store, path = state
    store.set_execution_status("run", "send", ExecutionStatus.COMPLETED)
    assert store.load_workflow("run").tasks[0].validity is ValidityStatus.UNCERTAIN
    store.set_validity_status("run", "send", ValidityStatus.INVALID)
    reopened = StateStore(path)
    assert reopened.workflow_ids() == ("run",)
    task = reopened.load_workflow("run").tasks[0]
    assert task.status is ExecutionStatus.COMPLETED
    assert task.validity is ValidityStatus.INVALID


@pytest.mark.parametrize("narrow_end", ["producer", "consumer", None])
def test_whole_artifact_contract_requires_whole_scope_at_both_ends(narrow_end):
    whole = ArtifactReference(artifact_id="report")
    narrow = ArtifactReference(artifact_id="report", fields=("total",))
    source = workflow().tasks[0]
    tasks = (
        source.model_copy(update={"id": "producer", "outputs": (narrow if narrow_end == "producer" else whole,)}),
        source.model_copy(update={"id": "consumer", "inputs": (narrow if narrow_end == "consumer" else whole,)}),
    )
    contract = DependencyContract(
        producer_task_id="producer", consumer_task_id="consumer", reference=whole, condition="exists",
    )
    plan = workflow().model_dump() | {"tasks": tasks, "contracts": (contract,)}
    if narrow_end:
        with pytest.raises(ValidationError, match="must match producer outputs and consumer inputs"):
            Workflow.model_validate(plan)
    else:
        assert Workflow.model_validate(plan).contracts == (contract,)


def test_artifact_history_distinguishes_revisions_field_changes_and_missing(state):
    store, path = state
    for version, subject, category in [("1", "a", "old"), ("2", "a", "new"), ("3", "b", "new")]:
        observation = evidence(version, values={"subject": subject, "category": category})
        artifact = Artifact(
            id="message", app="gmail", object_id="123", kind="message",
            version=version, fields=observation.observed_values, observed_at=observation.observed_at,
        )
        store.record_artifact_observation("run", observation, artifact)
    store.record_artifact_observation("run", evidence("missing", presence="missing"))
    with pytest.raises(ValidationError, match="missing artifacts cannot have"):
        evidence("invalid", values={"subject": "a"}, presence="missing")
    first, second, third, missing = StateStore(path).artifact_history("run", "message")
    assert second.artifact.version == "2"
    assert second.changed_fields(first, ("subject",)) == frozenset()
    assert third.changed_fields(second, ("subject",)) == {"subject"}
    assert third.changed_fields(second, ("unsupported",)) is None
    assert missing.artifact is None
    assert missing.changed_fields(third, ("subject",)) is None


def test_evidence_and_decisions_are_append_only_and_scoped(state):
    store, path = state
    item = evidence("first")
    store.append_evidence("run", item)
    with pytest.raises(ValueError, match="already exists"):
        store.append_evidence("run", item)
    decision = RecoveryDecision(strategy="probe", rationale="Read sent state", evidence_ids=(item.id,))
    store.append_decision("run", decision)
    store.create_workflow(workflow("other"))
    reopened = StateStore(path)
    assert reopened.evidence_history("run") == (item,)
    assert reopened.decision_history("run")[0].decision == decision
    assert reopened.evidence_history("other") == ()


def test_intent_survives_restart_and_attempt_identity_is_enforced(state):
    store, path = state
    with pytest.raises(ValueError, match="requires a durable intent"):
        store.record_dispatch(request())
    store.record_intent(request())
    reopened = StateStore(path)
    intent, = reopened.intent_history("run")
    assert intent.request == request()
    assert intent.recorded_at.utcoffset() is not None
    assert not reopened.load_for_restart("run").unresolved_attempts
    with pytest.raises(ValueError, match="match recorded intent"):
        reopened.record_dispatch(request(key="other"))
    with pytest.raises(ValueError, match="must be consecutive"):
        reopened.record_dispatch(request(2))
    reopened.record_dispatch(request())
    restart = StateStore(path).load_for_restart("run")
    assert restart.unresolved_attempts[0].outcome is None
    assert restart.workflow.tasks[0].status is ExecutionStatus.BLOCKED
    assert restart.workflow.tasks[0].validity is ValidityStatus.UNCERTAIN


def test_unknown_outcome_requires_readback_before_any_same_task_retry(state):
    store, path = state
    store.record_intent(request())
    store.record_dispatch(request())
    store.record_outcome(ToolOutcome(operation=request().operation, status="unknown", error="timeout"))
    reopened = StateStore(path)
    assert reopened.load_for_restart("run").unresolved_attempts[0].outcome.status == "unknown"
    with pytest.raises(ValueError, match="confirmed to have had no effect"):
        reopened.record_dispatch(request(2))
    fresh = request(operation_id="fresh")
    reopened.record_intent(fresh)
    with pytest.raises(ValueError, match="unresolved dispatch"):
        reopened.record_dispatch(fresh)
    with pytest.raises(ValueError, match="verification evidence is missing"):
        reopened.record_verified_effect(request().operation, "not_applied", ("missing",))
    reopened.append_evidence("run", evidence("probe", presence="missing"))
    reopened.record_verified_effect(request().operation, "not_applied", ("probe",))
    reopened.record_dispatch(request(2))
    assert reopened.attempt_history("run")[1].request.operation.idempotency_key == "dedupe"


def test_verified_effect_can_resolve_missing_outcome_after_restart(state):
    store, path = state
    store.record_intent(request())
    store.record_dispatch(request())
    store = StateStore(path)
    store.append_evidence("run", evidence("sent", values={"sent": True}))
    store.record_verified_effect(request().operation, "applied", ("sent",))
    attempt = store.attempt_history("run")[0]
    assert attempt.outcome is None
    assert attempt.verification.status == "applied"
    assert store.load_for_restart("run").unresolved_attempts == ()
    with pytest.raises(ValueError, match="confirmed to have had no effect"):
        store.record_dispatch(request(2))


def test_checkpoint_restore_does_not_remove_attempts_evidence_or_effects(state):
    store, path = state
    checkpoint = store.create_checkpoint("run")
    assert StateStore(path).checkpoint_history("run") == (checkpoint,)
    store.record_intent(request())
    store.record_dispatch(request())
    store.record_outcome(ToolOutcome(operation=request().operation, status="reported_success"))
    restored = StateStore(path).restore_checkpoint("run", checkpoint.sequence)
    assert restored.workflow.tasks[0].status is ExecutionStatus.BLOCKED
    item = evidence("sent", values={"sent": True})
    store.append_evidence("run", item)
    store.record_verified_effect(request().operation, "applied", ("sent",))
    restored = StateStore(path).restore_checkpoint("run", checkpoint.sequence)
    assert restored.workflow.tasks[0].status is ExecutionStatus.VERIFYING
    assert restored.workflow.tasks[0].validity is ValidityStatus.UNCERTAIN
    assert store.evidence_history("run") == (item,)
    assert store.attempt_history("run")[0].verification.status == "applied"


def test_checkpoint_restores_snapshot_without_operations(state):
    store, _ = state
    checkpoint = store.create_checkpoint("run")
    store.set_execution_status("run", "send", ExecutionStatus.RUNNING)
    assert store.restore_checkpoint("run", checkpoint.sequence).workflow == checkpoint.workflow
    assert store.load_workflow("run") == checkpoint.workflow


def test_outcome_and_its_evidence_commit_atomically(state):
    store, _ = state
    store.record_intent(request())
    store.record_dispatch(request())
    duplicate = evidence("duplicate")
    store.append_evidence("run", duplicate)
    with pytest.raises(ValueError, match="already exists"):
        store.record_outcome(ToolOutcome(
            operation=request().operation, status="reported_success",
            observations=(evidence("new"), duplicate),
        ))
    assert store.evidence_history("run") == (duplicate,)
    assert store.attempt_history("run")[0].outcome is None


def test_credential_fields_rejected_before_persistence(state):
    store, _ = state
    with pytest.raises(ValueError, match="credential-like"):
        store.append_evidence("run", evidence("secret", values={"api_key": "sensitive"}))
    assert not store.evidence_history("run")


def test_runtime_store_does_not_open_evaluator_database(tmp_path):
    path = tmp_path / "evaluator.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE ground_truth (value TEXT)")
        connection.execute("INSERT INTO ground_truth VALUES ('hidden')")
    with pytest.raises(ValueError, match="not a PPAE runtime"):
        StateStore(path)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT value FROM ground_truth").fetchone() == ("hidden",)
        assert connection.execute("PRAGMA application_id").fetchone() == (0,)


def test_runtime_schema_upgrade_preserves_existing_workflows(tmp_path):
    path = tmp_path / "v1.sqlite"
    original = workflow()
    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        for ddl in MIGRATIONS[0]:
            connection.execute(ddl)
        connection.execute("PRAGMA user_version = 1")
        connection.execute("INSERT INTO workflows VALUES (?, ?)", (original.id, original.model_dump_json()))
    store = StateStore(path)
    assert store.load_workflow("run") == original
    store.record_intent(request())
    store.record_dispatch(request())
    assert len(store.load_for_restart("run").unresolved_attempts) == 1
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)


def test_future_runtime_schema_is_rejected(tmp_path):
    path = tmp_path / "future.sqlite"
    StateStore(path)
    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(ValueError, match="unsupported runtime state schema version"):
        StateStore(path)
