from datetime import UTC, datetime, timedelta

import pytest

from backend.agent.dependencies import CurrentInputStates, DependencyGraph
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import FaultKind, SimulatorHarness
from backend.environments.simulated.world import fingerprint, provider_id
from backend.state.records import EffectVerification
from backend.state.schemas import (
    ArtifactPresence, ArtifactReference, DependencyContract, Evidence, ExecutionStatus,
    ObservedArtifactIdentity, OperationIdentity, ReadBackOrigin, Task, ToolOutcome, ToolOutcomeStatus,
    ValidityStatus, Workflow,
)
from backend.state.store import StateStore
from backend.verification.checks import ArtifactCheck, PredicateRule
from backend.verification.observations import VerificationReason
from backend.verification.runtime import RuntimeVerifier, authorize_simulated_effect

REPORT = "drive-report"
DRAFT = provider_id("gmail", "verification-draft")
SUMMARY = provider_id("python", f"summary:{REPORT}")


def now():
    return datetime.now(UTC)


def ref(object_id, *fields):
    return ArtifactReference(artifact_id=object_id, fields=fields)


class Session:
    def __init__(self, directory, *, wrong_output=False):
        self.path = directory / "verification.sqlite"
        self.store = StateStore(self.path, effect_verifier=authorize_simulated_effect)
        self.harness = SimulatorHarness(directory)
        registry = simulator_registry()
        tools = {
            "probe": ("drive.read", (), ()),
            "summarize": ("python.summarize", (ref(REPORT, "text"),), (ref(SUMMARY),)),
            "summary-probe": ("python.read", (), ()),
            "draft": ("gmail.draft", (), (ref("fabricated" if wrong_output else DRAFT),)),
            "send": ("gmail.send", (), (ref(DRAFT),)),
            "mail-probe": ("gmail.read", (), ()),
            "consumer": ("drive.read", (ref(REPORT, "text"),), ()),
            "parent": ("drive.read", (), (ref(REPORT, "text"),)),
        }
        tasks = []
        for task_id, (tool, inputs, outputs) in tools.items():
            spec = registry.resolve(tool)
            tasks.append(Task(
                id=task_id, objective=task_id, tool=tool, inputs=inputs, outputs=outputs,
                postconditions=("exists",) if task_id == "draft" else (),
                risk=spec.risk, reversibility=spec.reversibility,
            ))
        self.workflow = Workflow(
            id="verification", goal="Verify simulator results", budget={"max_tool_calls": 20},
            tasks=tuple(tasks),
            contracts=(
                DependencyContract(
                    producer_task_id="parent", consumer_task_id="consumer", reference=ref(REPORT, "text"),
                ),
                DependencyContract(
                    producer_task_id="parent", consumer_task_id="summarize", reference=ref(REPORT, "text"),
                ),
            ),
        )
        self.store.create_workflow(self.workflow)
        self.tools = tools
        self.runtime = self.harness.runtime(self.store, grants=frozenset(
            grant for tool, _, _ in tools.values() for grant in registry.resolve(tool).required_authorizations
        ))
        self.verifier = RuntimeVerifier()

    def prepare(self, task_id, label, **arguments):
        return self.runtime.prepare_intent(
            OperationIdentity(workflow_id=self.workflow.id, task_id=task_id, logical_operation_id=label, attempt=1),
            self.tools[task_id][0], arguments,
        )

    def run(self, task_id, label, *, fault=None, **arguments):
        request = self.prepare(task_id, label, **arguments)
        if fault is not None:
            self.harness.inject_fault(request.operation, fault)
        return self.runtime.execute(request)

    def check(self, *, app="drive", object_id=REPORT, reference=None, **expectation):
        return self.verifier.verify_artifact(
            self.store, self.workflow.id,
            ArtifactCheck(reference=reference or ref(object_id), app=app, object_id=object_id, **expectation),
            as_of=now(),
        )

    def draft(self):
        return self.run("draft", "draft", creation_key="verification-draft", title="Draft",
                        recipients=["finance@example.test"], body="fixture")


@pytest.fixture
def session(tmp_path):
    return Session(tmp_path)


def test_presence_version_and_fingerprint_are_verified_from_independent_reads(session):
    result = session.run("probe", "read", object_id=REPORT)
    artifact, = result.artifacts
    finding = session.check(expected_version=artifact.version, expected_fingerprint=artifact.fingerprint)
    assert finding.validity is ValidityStatus.VALID
    assert finding.reason is VerificationReason.VERIFIED
    assert finding.evidence_ids == (result.outcome.observations[0].id,)
    assert finding.as_input().state == finding.state
    assert session.check(expected_version="2").reason is VerificationReason.REVISION_MISMATCH
    assert session.check(expected_fingerprint="wrong").reason is VerificationReason.REVISION_MISMATCH
    assert session.check(reference=ref("wrong-reference")).reason is VerificationReason.OUTPUT_MISMATCH


def test_missing_artifact_is_invalid_for_required_presence_but_valid_for_expected_absence(session):
    session.harness.delete_artifact(REPORT)
    session.run("probe", "read", object_id=REPORT)
    missing = session.check()
    assert (missing.validity, missing.reason) == (ValidityStatus.INVALID, VerificationReason.MISSING)
    assert session.check(expected_presence=ArtifactPresence.MISSING).validity is ValidityStatus.VALID


@pytest.mark.parametrize("fault,reason", [
    (FaultKind.STALE_OBSERVATION, VerificationReason.STALE),
    (FaultKind.MISSING_OBSERVATION, VerificationReason.NO_READBACK),
])
def test_newest_stale_or_missing_observation_blocks_reuse_without_falling_back(session, fault, reason):
    session.run("probe", "original", object_id=REPORT)
    assert session.check().validity is ValidityStatus.VALID
    session.harness.modify_artifact(REPORT, {"title": "New title"})
    session.run("probe", "latest", fault=fault, object_id=REPORT)
    finding = session.check()
    assert (finding.validity, finding.reason, finding.state) == (ValidityStatus.UNCERTAIN, reason, None)


def test_registered_predicates_and_insufficient_fields(session):
    session.verifier = RuntimeVerifier({
        "title_is_sales": PredicateRule(
            lambda evidence: evidence.observed_values["title"] == "Quarterly sales", frozenset({"title"}),
        ),
    })
    session.run("probe", "read", object_id=REPORT)
    assert session.check(predicates=("title_is_sales", "exists", "is_current")).validity is ValidityStatus.VALID
    assert session.check(predicates=("unknown",)).reason is VerificationReason.PREDICATE_UNKNOWN
    assert session.check(reference=ref(REPORT, "not-observed")).reason is VerificationReason.INSUFFICIENT
    session.harness.modify_artifact(REPORT, {"title": "Unrelated"})
    session.run("probe", "changed", object_id=REPORT)
    finding = session.check(predicates=("title_is_sales",))
    assert (finding.validity, finding.reason) == (ValidityStatus.INVALID, VerificationReason.PREDICATE_FALSE)


def test_scoped_identity_survives_unrelated_edits_and_blocks_dependency_after_relevant_edit(session):
    session.run("probe", "original", object_id=REPORT)
    original = session.check(reference=ref(REPORT, "text"), producer_task_id="parent")
    whole = session.check()
    graph = DependencyGraph.from_workflow(session.workflow)
    states = {item.id: item for item in session.workflow.tasks}
    states["parent"] = states["parent"].model_copy(update={
        "status": ExecutionStatus.COMPLETED, "validity": ValidityStatus.VALID,
    })
    contract, = graph.incoming_contracts("consumer")

    session.harness.modify_artifact(REPORT, {"title": "An unrelated edit"})
    session.run("probe", "unrelated", object_id=REPORT)
    unchanged = session.check(reference=ref(REPORT, "text"), producer_task_id="parent")
    assert unchanged.state == original.state
    assert session.check().state != whole.state
    assert "consumer" in graph.ready_tasks(
        states, contract_checks={contract: original.as_input()}, input_checks={}, as_of=now(),
        current_states=CurrentInputStates(contracts={contract: unchanged.state}),
    )

    session.harness.modify_artifact(REPORT, {"text": "category,revenue\nTools,42"})
    session.run("probe", "relevant", object_id=REPORT)
    current = session.check(reference=ref(REPORT, "text"), producer_task_id="parent")
    assert current.state != original.state
    assert "consumer" not in graph.ready_tasks(
        states, contract_checks={contract: original.as_input()}, input_checks={}, as_of=now(),
        current_states=CurrentInputStates(contracts={contract: current.state}),
    )
    assert session.check(expected_values={"text": "old text"}).reason is VerificationReason.FIELD_MISMATCH


def _malformed_read(session, label, *, bad=None, values=None):
    request = session.prepare("probe", label, object_id=REPORT)
    session.store.record_dispatch(request)
    fields = values if values is not None else {"title": "Quarterly sales"}
    observed_at = now()
    evidence = Evidence(
        id=f"e-{label}", observation_id=f"o-{label}", source="sim:gmail.read" if bad == "source" else "sim:drive.read",
        operation_id=request.operation.logical_operation_id, artifact=ref(REPORT), observed_values=fields,
        observed_identity=ObservedArtifactIdentity(
            app="drive", object_id="other-id" if bad == "object" else REPORT,
            version="1", fingerprint="wrong-digest" if bad == "digest" else fingerprint(fields),
        ),
        observed_at=observed_at, fresh_until=observed_at + timedelta(minutes=5),
    )
    session.store.record_outcome(ToolOutcome(
        operation=request.operation, status=ToolOutcomeStatus.REPORTED_SUCCESS, observations=(evidence,),
    ))


@pytest.mark.parametrize("bad", ["source", "object", "digest"])
def test_mismatched_observation_provenance_and_artifact_identity_fail_closed(session, bad):
    _malformed_read(session, "malformed", bad=bad)
    finding = session.check()
    assert (finding.validity, finding.reason) == (ValidityStatus.UNCERTAIN, VerificationReason.PROVENANCE)


def test_conflicting_contents_at_the_same_revision_fail_closed(session):
    session.run("probe", "original", object_id=REPORT)
    _malformed_read(session, "conflict", values={"title": "Conflict"})
    assert session.check().reason is VerificationReason.CONFLICTING


def test_reported_success_requires_a_separate_matching_read_and_freshness_after_restart(session):
    result = session.draft()
    assert result.outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS
    operation = result.outcome.operation
    assert session.verifier.verify_postconditions(session.store, operation, as_of=now()).reason is VerificationReason.NO_READBACK
    session.run("mail-probe", "verify-draft", object_id=DRAFT)
    restarted = StateStore(session.path, effect_verifier=authorize_simulated_effect)
    assert RuntimeVerifier().verify_postconditions(restarted, operation, as_of=now()).validity is ValidityStatus.VALID
    future = now() + timedelta(minutes=6)
    assert RuntimeVerifier().verify_postconditions(restarted, operation, as_of=future).reason is VerificationReason.STALE
    tasks = restarted.load_for_restart(session.workflow.id).workflow.tasks
    assert next(item for item in tasks if item.id == "draft").status is not ExecutionStatus.COMPLETED


def test_planner_output_claim_is_rejected_even_when_the_intended_artifact_exists(tmp_path):
    session = Session(tmp_path, wrong_output=True)
    made = session.draft()
    session.run("mail-probe", "verify-draft", object_id=DRAFT)
    finding = session.verifier.verify_postconditions(session.store, made.outcome.operation, as_of=now())
    assert (finding.validity, finding.reason) == (ValidityStatus.INVALID, VerificationReason.OUTPUT_MISMATCH)


def test_postconditions_recompute_summary_from_independent_source_and_output_reads(session):
    result = session.run("summarize", "summarize", report_id=REPORT)
    session.run("probe", "verify-source", object_id=REPORT)
    session.run("summary-probe", "verify-output", object_id=SUMMARY)
    assert session.verifier.verify_postconditions(session.store, result.outcome.operation, as_of=now()).validity is ValidityStatus.VALID
    session.harness.modify_artifact(SUMMARY, {"total": -1})
    session.run("summary-probe", "verify-bad-output", object_id=SUMMARY)
    assert session.verifier.verify_postconditions(
        session.store, result.outcome.operation, as_of=now(),
    ).reason is VerificationReason.REVISION_MISMATCH


@pytest.mark.parametrize("fault,decision", [
    (FaultKind.TIMEOUT_BEFORE_COMMIT, EffectVerification.NOT_APPLIED),
    (FaultKind.TIMEOUT_AFTER_COMMIT, EffectVerification.APPLIED),
])
def test_unknown_send_reconciles_only_from_independent_readback_and_never_dispatches(session, fault, decision):
    session.draft()
    send = session.prepare("send", "send", object_id=DRAFT)
    session.harness.inject_fault(send.operation, fault)
    assert session.runtime.execute(send).outcome.status is ToolOutcomeStatus.UNKNOWN
    retry = send.model_copy(update={"operation": send.operation.model_copy(update={"attempt": 2})})
    with pytest.raises(ValueError, match="prior dispatch"):
        session.runtime.execute(retry)
    assert session.verifier.reconcile_effect(session.store, send.operation, as_of=now()) is None
    session.run("mail-probe", "read-sent-state", object_id=DRAFT)
    restarted = StateStore(session.path, effect_verifier=authorize_simulated_effect)
    assert RuntimeVerifier().reconcile_effect(restarted, send.operation, as_of=now()) is decision
    attempts = [item for item in restarted.attempt_history(session.workflow.id) if item.request.tool == "gmail.send"]
    assert len(attempts) == 1
    assert attempts[0].verification.status is decision
    if decision is EffectVerification.APPLIED:
        with pytest.raises(ValueError, match="prior dispatch"):
            session.runtime.execute(retry)
    else:
        assert session.runtime.execute(retry).outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS


def test_missing_readback_leaves_irreversible_send_blocked_and_no_gmail_status_reversal(session):
    session.draft()
    send = session.run("send", "send", fault=FaultKind.TIMEOUT_AFTER_COMMIT, object_id=DRAFT)
    with pytest.raises(ValueError, match="send lifecycle"):
        session.harness.modify_artifact(DRAFT, {"status": "draft"})
    session.harness.delete_artifact(DRAFT)
    session.run("mail-probe", "read-after-deletion", object_id=DRAFT)
    assert session.verifier.reconcile_effect(session.store, send.outcome.operation, as_of=now()) is None
    state = session.store.load_for_restart(session.workflow.id)
    assert any(item.request.operation == send.outcome.operation for item in state.unresolved_attempts)


def test_forged_linked_readback_cannot_resolve_unknown_effect(session):
    session.draft()
    send = session.run("send", "send", fault=FaultKind.TIMEOUT_AFTER_COMMIT, object_id=DRAFT)
    read = session.run("mail-probe", "read-sent-state", object_id=DRAFT)
    actual, = read.outcome.observations
    values = actual.observed_values | {"status": "draft"}
    forged = actual.model_copy(update={
        "id": "forged-observation", "operation_id": send.outcome.operation.logical_operation_id,
        "observed_values": values,
        "observed_identity": actual.observed_identity.model_copy(update={"fingerprint": fingerprint(values)}),
        "readback_origin": ReadBackOrigin(
            workflow_id=session.workflow.id, logical_operation_id="read-sent-state",
            attempt=1, evidence_id=actual.id, tool="gmail.read",
        ),
    })
    session.store.append_evidence(session.workflow.id, forged)
    with pytest.raises(ValueError, match="durable read-back"):
        session.store.record_verified_effect(send.outcome.operation, "not_applied", (forged.id,))
    assert session.verifier.reconcile_effect(session.store, send.outcome.operation, as_of=now()) is EffectVerification.APPLIED


def test_verifier_has_no_evaluator_dependency(session, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("runtime verification accessed evaluator state")

    monkeypatch.setattr(SimulatorHarness, "evaluator_snapshot", forbidden)
    monkeypatch.setattr(SimulatorHarness, "evaluator_effects", forbidden)
    session.draft()
    effect = session.run("send", "send", fault=FaultKind.TIMEOUT_AFTER_COMMIT, object_id=DRAFT)
    session.run("mail-probe", "read-sent-state", object_id=DRAFT)
    assert session.verifier.reconcile_effect(session.store, effect.outcome.operation, as_of=now()) is EffectVerification.APPLIED


def test_superseded_readback_cannot_resolve_unknown_effect(session):
    session.draft()
    send = session.run("send", "send", fault=FaultKind.TIMEOUT_BEFORE_COMMIT, object_id=DRAFT)
    original, = session.run("mail-probe", "saw-draft", object_id=DRAFT).outcome.observations
    session.run("mail-probe", "latest", fault=FaultKind.MISSING_OBSERVATION, object_id=DRAFT)
    assert session.verifier.reconcile_effect(session.store, send.outcome.operation, as_of=now()) is None
    linked = original.model_copy(update={
        "id": "superseded-observation", "operation_id": send.outcome.operation.logical_operation_id,
        "readback_origin": ReadBackOrigin(
            workflow_id=session.workflow.id, logical_operation_id="saw-draft", attempt=1,
            evidence_id=original.id, tool="gmail.read",
        ),
    })
    session.store.append_evidence(session.workflow.id, linked)
    with pytest.raises(ValueError, match="superseded"):
        session.store.record_verified_effect(send.outcome.operation, "not_applied", (linked.id,))


def test_replaced_draft_cannot_disprove_send_after_timeout(session):
    session.draft()
    session.run("mail-probe", "before-send", object_id=DRAFT)
    send = session.run("send", "send", fault=FaultKind.TIMEOUT_AFTER_COMMIT, object_id=DRAFT)
    with pytest.raises(ValueError, match="send lifecycle"):
        session.harness.modify_artifact(DRAFT, {"status": "draft"})
    session.harness.delete_artifact(DRAFT)
    replacement = session.prepare(
        "draft", "replace-draft", creation_key="verification-draft", title="Replacement",
        recipients=["finance@example.test"], body="fixture",
    )
    with pytest.raises(ValueError, match="unresolved dispatch"):
        session.runtime.execute(replacement)
    session.run("mail-probe", "after-delete", object_id=DRAFT)
    assert session.verifier.reconcile_effect(session.store, send.outcome.operation, as_of=now()) is None
    assert any(item.request.operation == send.outcome.operation
               for item in session.store.load_for_restart(session.workflow.id).unresolved_attempts)
