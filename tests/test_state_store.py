from datetime import UTC, datetime, timedelta
import sqlite3

import pytest
from pydantic import ValidationError

from backend.state.database import APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION
from backend.state.records import EffectVerification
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


def request(attempt=1, operation_id="op", key="dedupe", *, task_id="send",
            workflow_id="run", target="gmail/account-1/send/update-1"):
    return ToolRequest(
        operation=OperationIdentity(
            workflow_id=workflow_id, task_id=task_id, logical_operation_id=operation_id,
            attempt=attempt, idempotency_key=key,
        ),
        tool="gmail.send",
        effect_target=target,
    )


def evidence(evidence_id, *, values=None, presence="present", operation_id="op", fresh_until=None):
    return Evidence(
        id=evidence_id, source="gmail.read", observation_id=f"obs-{evidence_id}",
        artifact={"artifact_id": "message"}, observed_values=values or {},
        observed_at=datetime.now(UTC), operation_id=operation_id, presence=presence, fresh_until=fresh_until,
    )


def fixture_verifier(_attempt, observations):
    if len(observations) != 1:
        return None
    observation = observations[0]
    if observation.presence == "missing":
        return EffectVerification.NOT_APPLIED
    if observation.observed_values.get("sent") is True:
        return EffectVerification.APPLIED
    return None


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
    reopened = StateStore(path, effect_verifier=fixture_verifier)
    assert reopened.load_for_restart("run").unresolved_attempts[0].outcome.status == "unknown"
    with pytest.raises(ValueError, match="confirmed to have had no effect"):
        reopened.record_dispatch(request(2))
    fresh = request(operation_id="fresh")
    reopened.record_intent(fresh)
    with pytest.raises(ValueError, match="effect target has an unresolved dispatch"):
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
    store = StateStore(path, effect_verifier=fixture_verifier)
    store.append_evidence("run", evidence("sent", values={"sent": True}))
    store.record_verified_effect(request().operation, "applied", ("sent",))
    attempt = store.attempt_history("run")[0]
    assert attempt.outcome is None
    assert attempt.verification.status == "applied"
    assert store.load_for_restart("run").unresolved_attempts == ()
    task = store.load_for_restart("run").workflow.tasks[0]
    assert (task.status, task.validity) == (ExecutionStatus.VERIFYING, ValidityStatus.UNCERTAIN)
    with pytest.raises(ValueError, match="confirmed to have had no effect"):
        store.record_dispatch(request(2))
    duplicate = request(operation_id="new-id")
    store.record_intent(duplicate)
    with pytest.raises(ValueError, match="already has a verified applied effect"):
        store.record_dispatch(duplicate)


def test_checkpoint_restore_does_not_remove_attempts_evidence_or_effects(state):
    store, path = state
    store = StateStore(path, effect_verifier=fixture_verifier)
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

@pytest.mark.parametrize("same_effect", [True, False])
def test_effect_conflicts_use_targets_across_tasks(state, same_effect):
    store, _ = state
    plan = workflow("two-tasks")
    store.create_workflow(plan.model_copy(update={
        "tasks": (*plan.tasks, plan.tasks[0].model_copy(update={"id": "another"})),
    }))
    first = request(workflow_id=plan.id)
    target = first.effect_target if same_effect else "gmail/account-1/send/update-2"
    second = request(
        operation_id="another-op", task_id="another", workflow_id=plan.id, target=target,
    )
    store.record_intent(first)
    store.record_intent(second)
    store.record_dispatch(first)
    store.record_outcome(ToolOutcome(operation=first.operation, status="unknown", error="timeout"))
    if same_effect:
        with pytest.raises(ValueError, match="effect target has an unresolved dispatch"):
            store.record_dispatch(second)
    else:
        store.record_dispatch(second)
        assert len(store.attempt_history(plan.id)) == 2


def test_effect_conflict_spans_workflows_within_one_database(state):
    store, _ = state
    store.create_workflow(workflow("other"))
    first = request()
    second = request(workflow_id="other")
    store.record_intent(first)
    store.record_intent(second)
    store.record_dispatch(first)
    with pytest.raises(ValueError, match="effect target has an unresolved dispatch"):
        store.record_dispatch(second)


def test_confirmed_no_effect_failure_permits_retry_after_restart(state):
    store, path = state
    first = request()
    store.record_intent(first)
    store.record_dispatch(first)
    store.record_outcome(ToolOutcome(
        operation=first.operation, status="confirmed_failure", error="rejected before execution",
    ))
    reopened = StateStore(path)
    assert reopened.load_for_restart("run").unresolved_attempts == ()
    retry = request(2)
    reopened.record_dispatch(retry)
    assert tuple(attempt.request for attempt in reopened.attempt_history("run")) == (first, retry)


@pytest.mark.parametrize("other_workflow", [False, True])
def test_applied_effect_blocks_other_tasks_and_allows_distinct_targets(state, other_workflow):
    _, path = state
    store = StateStore(path, effect_verifier=fixture_verifier)
    plan = workflow("two-tasks")
    store.create_workflow(plan.model_copy(update={
        "tasks": (*plan.tasks, plan.tasks[0].model_copy(update={"id": "another"})),
    }))
    first = request(workflow_id=plan.id)
    store.record_intent(first)
    store.record_dispatch(first)
    store.append_evidence(plan.id, evidence("read-back", values={"sent": True}))
    store.record_verified_effect(first.operation, "applied", ("read-back",))

    workflow_id = "other" if other_workflow else plan.id
    task_id = "send" if other_workflow else "another"
    if other_workflow:
        store.create_workflow(workflow(workflow_id))

    reopened = StateStore(path)
    duplicate = request(
        operation_id="duplicate", key="other-key", task_id=task_id, workflow_id=workflow_id,
        target=first.effect_target,
    )
    reopened.record_intent(duplicate)
    with pytest.raises(ValueError, match="effect target already has a verified applied effect"):
        reopened.record_dispatch(duplicate)

    independent = request(
        operation_id="independent", key="independent-key", task_id=task_id, workflow_id=workflow_id,
        target="gmail/account-1/send/update-2",
    )
    reopened.record_intent(independent)
    reopened.record_dispatch(independent)
    dispatched = [attempt.request for attempt in reopened.attempt_history(workflow_id)]
    assert independent in dispatched
    assert duplicate not in dispatched


def test_external_intent_requires_an_effect_target(state):
    store, _ = state
    with pytest.raises(ValueError, match="canonical effect target"):
        store.record_intent(request(target=None))


def test_legacy_unresolved_dispatch_is_conservative(state):
    store, path = state
    store.record_intent(request())
    store.record_dispatch(request())
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE intents SET payload = json_remove(payload, '$.effect_target')")
    reopened = StateStore(path)
    independent = request(operation_id="new", target="gmail/account-1/send/update-2")
    reopened.record_intent(independent)
    with pytest.raises(ValueError, match="legacy external dispatch"):
        reopened.record_dispatch(independent)


@pytest.mark.parametrize("status,validity", [("completed", "UNCERTAIN"), ("pending", "VALID")])
def test_restart_revalidates_historical_completed_or_valid_tasks(state, status, validity):
    store, path = state
    store.set_execution_status("run", "send", ExecutionStatus(status))
    store.set_validity_status("run", "send", ValidityStatus(validity))
    reopened = StateStore(path)
    restart = reopened.load_for_restart("run")
    assert restart.unresolved_attempts == ()
    task = restart.workflow.tasks[0]
    assert (task.status, task.validity) == (ExecutionStatus.VERIFYING, ValidityStatus.UNCERTAIN)
    historical = reopened.load_workflow("run").tasks[0]
    assert (historical.status, historical.validity) == (status, validity)


def test_checkpoint_revalidates_completed_work_with_stale_evidence(state):
    store, path = state
    stale = evidence("old", values={"sent": True})
    store.append_evidence("run", stale.model_copy(update={"fresh_until": stale.observed_at}))
    store.set_execution_status("run", "send", ExecutionStatus.COMPLETED)
    store.set_validity_status("run", "send", ValidityStatus.VALID)
    checkpoint = store.create_checkpoint("run")
    store.set_execution_status("run", "send", ExecutionStatus.FAILED)
    reopened = StateStore(path)
    restart = reopened.restore_checkpoint("run", checkpoint.sequence)
    assert restart.unresolved_attempts == ()
    task = restart.workflow.tasks[0]
    assert (task.status, task.validity) == (ExecutionStatus.VERIFYING, ValidityStatus.UNCERTAIN)
    original, displaced = reopened.checkpoint_history("run")
    assert original.workflow.tasks[0].status is ExecutionStatus.COMPLETED
    assert displaced.workflow.tasks[0].status is ExecutionStatus.FAILED
    assert reopened.evidence_history("run")[0].id == "old"


def test_linked_evidence_cannot_verify_without_trusted_verifier(state):
    store, _ = state
    store.record_intent(request())
    store.record_dispatch(request())
    store.append_evidence("run", evidence("probe", values={"sent": True}))
    with pytest.raises(ValueError, match="requires a trusted verifier"):
        store.record_verified_effect(request().operation, "applied", ("probe",))
    assert len(store.load_for_restart("run").unresolved_attempts) == 1


@pytest.mark.parametrize("case,pattern", [
    ("response", "cannot verify its own effect"),
    ("copied_response", "cannot verify its own effect"),
    ("expired", "verification evidence is stale"),
    ("wrong_operation", "after dispatch"),
    ("future", "after dispatch"),
    ("unsupported", "did not authorize"),
    ("contradictory", "contradicts confirmed failure"),
])
def test_invalid_verification_transitions_are_rejected(state, case, pattern):
    _, path = state
    store = StateStore(path, effect_verifier=fixture_verifier)
    store.record_intent(request())
    store.record_dispatch(request())
    observation = evidence("probe", values={"sent": case != "unsupported"})
    if case in ("response", "copied_response"):
        store.record_outcome(ToolOutcome(
            operation=request().operation, status="reported_success", observations=(observation,),
        ))
        if case == "copied_response":
            observation = observation.model_copy(update={"id": "copied"})
            store.append_evidence("run", observation)
    else:
        if case == "expired":
            observation = observation.model_copy(update={"fresh_until": observation.observed_at})
        if case == "wrong_operation":
            observation = observation.model_copy(update={"operation_id": "other"})
        if case == "future":
            observation = observation.model_copy(update={"observed_at": observation.observed_at + timedelta(days=1)})
        if case == "contradictory":
            store.record_outcome(ToolOutcome(
                operation=request().operation, status="confirmed_failure", error="rejected",
            ))
        store.append_evidence("run", observation)
    with pytest.raises(ValueError, match=pattern):
        store.record_verified_effect(request().operation, "applied", (observation.id,))
    assert store.attempt_history("run")[0].verification is None


def test_trusted_finding_cannot_be_overwritten(state):
    _, path = state
    store = StateStore(path, effect_verifier=fixture_verifier)
    store.record_intent(request())
    store.record_dispatch(request())
    store.append_evidence("run", evidence("probe", values={"sent": True}))
    store.record_verified_effect(request().operation, "applied", ("probe",))
    with pytest.raises(ValueError, match="already has an effect verification"):
        store.record_verified_effect(request().operation, "not_applied", ("probe",))
