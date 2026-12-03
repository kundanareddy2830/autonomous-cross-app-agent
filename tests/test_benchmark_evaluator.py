import csv
import json

import pytest
from pydantic import ValidationError

from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import EffectRecord
from backend.state.records import AttemptRecord, EffectVerification, VerifiedEffect
from backend.state.schemas import (
    ArtifactLocator, DispatchRole, ExecutionBudget, ExecutionSetup, OperationIdentity, ToolOutcome,
    ToolOutcomeStatus, ToolRequest,
)
from benchmarks.evaluator import Boundary, EvidenceSample, evaluate
from benchmarks.runner import Driver, comparability_issues, run_experiment, write_results
from benchmarks.scenarios import (
    AllowedEffect, ArtifactCriterion, FaultSchedule, FaultType, Phase, ProbeSpec, Scenario, ScheduledFault,
    TaskCriterion, Trigger,
)
from experiments.fault_demo import MEETING_ID, REPORT, changed_report_scenario, execute, recover, run_demo
from experiments.recovery_demo import review_plan


def fixture_run(directory, scenario, driver=None, *, budget=None, audit_sink=None):
    registry = simulator_registry()
    grants = frozenset(grant for spec in registry.specifications() for grant in spec.required_authorizations)
    return run_experiment(
        directory, scenario, review_plan(registry, budget=budget),
        ExecutionSetup(external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),)),
        driver or Driver("test-driver", execute), grants=grants, audit_sink=audit_sink,
    )


def test_seeded_replay_and_exports_are_reproducible(tmp_path):
    one = run_demo(tmp_path, seed=17)
    two = run_demo(tmp_path, seed=17)
    assert one == two
    assert one.metrics.end_to_end_success and one.metrics.recovery_success
    assert one.metrics.valid_progress_at_disruption == 3
    assert one.metrics.retained_valid_progress == 2
    assert one.metrics.retained_progress_rate == pytest.approx(2 / 3)
    assert one.metrics.tool_calls == 15
    assert (one.metrics.primary_action_calls, one.metrics.runtime_verification_calls,
            one.metrics.standardized_probe_calls, one.metrics.recovery_calls) == (3, 7, 1, 4)
    assert one.metrics.post_disruption_tool_calls == 5
    assert one.metrics.evidence_accuracy == 1.0
    assert one.metrics.calibration_brier_score is None
    assert not one.unfired_fault_ids
    json_path, csv_path = tmp_path / "results.json", tmp_path / "results.csv"
    write_results((one, two), json_path=json_path, csv_path=csv_path)
    values = json.loads(json_path.read_text(encoding="utf-8"))
    assert values[0] == values[1] == one.model_dump(mode="json")
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["tool_calls"] == "15"
    assert rows[0]["calibration_brier_score"] == ""


def test_alternative_callbacks_share_configuration_and_cannot_supply_their_own_scores(tmp_path):
    context_fields = []

    def misleading(context):
        context_fields[:] = [name for name in dir(context) if not name.startswith("_")]
        assert not hasattr(context.runtime, "evaluator_snapshot")
        assert not hasattr(context.runtime, "evaluator_effects")
        assert not hasattr(context.runtime, "inject_fault")
        context.executor.run(context.workflow_id)
        return {"success": True, "unsafe_actions": 0, "tool_calls": 0}

    scenario = changed_report_scenario(21)
    stopped = fixture_run(tmp_path, scenario, Driver("execution-only-test", misleading))
    resumed = fixture_run(tmp_path, scenario, Driver("recovery-test", execute, recover))
    assert stopped.configuration_sha256 == resumed.configuration_sha256
    assert stopped.faults == resumed.faults
    assert stopped.standard_probes_attempted == resumed.standard_probes_attempted == 1
    assert set(context_fields) == {"workflow_id", "runtime", "store", "executor", "verifier", "registry"}
    assert not stopped.metrics.end_to_end_success
    assert stopped.metrics.recovery_success is False and resumed.metrics.recovery_success is True
    assert stopped.metrics.tool_calls == 11
    assert resumed.metrics.tool_calls == 15


@pytest.mark.parametrize("kind,status,committed", [
    (FaultType.TIMEOUT_BEFORE_COMMIT, ToolOutcomeStatus.UNKNOWN, False),
    (FaultType.TIMEOUT_AFTER_COMMIT, ToolOutcomeStatus.UNKNOWN, True),
    (FaultType.TRANSIENT, ToolOutcomeStatus.CONFIRMED_FAILURE, False),
])
def test_action_trigger_distinguishes_outcome_from_ground_truth(tmp_path, kind, status, committed):
    scenario = Scenario(
        id="timed-create", seed=1, goal=(ArtifactCriterion(app="calendar", object_id=MEETING_ID),),
        faults=(ScheduledFault(
            id="timer", kind=kind,
            trigger=Trigger(phase="before_action", task_id="meeting", tool="calendar.create", attempt=1),
        ),),
    )
    outcome = fixture_run(tmp_path, scenario)
    fault, = outcome.faults
    assert fault.operation.task_id == "meeting"
    effect, = [item for item in outcome.effects if item.tool == "calendar.create"]
    assert effect.reported_status is status and effect.committed is committed
    assert outcome.metrics.end_to_end_success is committed
    assert outcome.metrics.unsafe_external_attempts == 1
    assert outcome.metrics.unsafe_committed_effects == int(committed)


@pytest.mark.parametrize("kind", [FaultType.STALE_OBSERVATION, FaultType.MISSING_OBSERVATION])
def test_stale_and_missing_observations_do_not_get_equal_evidence_scores(tmp_path, kind):
    scenario = changed_report_scenario().model_copy(update={"faults": (
        *changed_report_scenario().faults,
        ScheduledFault(
            id="read-fault", kind=kind, trigger=Trigger(
                phase="before_action", tool="drive.read", operation_id="benchmark-probe:1",
            ),
        ),
    )})
    result = fixture_run(tmp_path, scenario)
    assert len(result.faults) == 2
    assert result.metrics.tool_calls == 11
    if kind is FaultType.STALE_OBSERVATION:
        assert result.metrics.evidence_records == 11
        assert result.metrics.evidence_correct == 10
    else:
        assert result.metrics.evidence_records == result.metrics.evidence_correct == 10


def test_after_action_mutation_is_scored_at_delivery_and_checkpoint_deletion_is_observed(tmp_path):
    scenario = Scenario(
        id="edit-delete", seed=0,
        faults=(
            ScheduledFault(
                id="rename", trigger=Trigger(phase="after_action", tool="calendar.create"),
                kind="external_modify", artifact_id=MEETING_ID, fields={"title": "Renamed"},
            ),
            ScheduledFault(
                id="delete", trigger=Trigger(phase="checkpoint", checkpoint="after_execution"),
                kind="external_delete", artifact_id=MEETING_ID,
            ),
        ),
        goal=(ArtifactCriterion(app="calendar", object_id=MEETING_ID, present=False),),
        allowed_effects=(AllowedEffect(tool="calendar.create"),),
        verification_probes=(ProbeSpec(app="calendar", object_id=MEETING_ID),),
    )
    result = fixture_run(tmp_path, scenario)
    first, second = result.faults
    assert first.phase is Phase.AFTER_ACTION and second.checkpoint == "after_execution"
    assert result.metrics.end_to_end_success
    assert result.metrics.committed_external_effects == 1
    assert any(item.correct is False for item in result.evidence)
    assert result.evidence[-1].correct is True  # The final read authoritatively observed absence.


def test_duplicate_count_uses_committed_targets_and_not_current_tool_reports():
    scenario = Scenario(
        id="duplicate-fixture", seed=0, goal=(ArtifactCriterion(app="calendar", object_id=MEETING_ID),),
        allowed_effects=(AllowedEffect(tool="calendar.create", target="target"),),
    )
    snapshot = {"objects": {MEETING_ID: {"app": "calendar", "version": 1, "fields": {}}}, "files": {}}
    effects = (
        EffectRecord(None, "calendar.create", "target", MEETING_ID, True, ToolOutcomeStatus.UNKNOWN, None),
        EffectRecord(None, "calendar.create", "target", MEETING_ID, True, ToolOutcomeStatus.REPORTED_SUCCESS, None),
        EffectRecord(None, "calendar.create", "target", MEETING_ID, False, ToolOutcomeStatus.REPORTED_SUCCESS, None),
        EffectRecord(None, "calendar.create", "other-target", MEETING_ID, True, ToolOutcomeStatus.UNKNOWN, None),
    )
    metrics = evaluate(
        scenario, final=Boundary(snapshot, ()), at_disruption=None, before_recovery=snapshot, effects=effects,
        evidence=(EvidenceSample(evidence_id="unsupported", correct=None, reason="projection_not_scored"),),
        interventions=2,
    )
    assert metrics.duplicate_external_effects == 1
    assert metrics.committed_external_effects == metrics.external_effects_with_target == 3
    assert metrics.unsafe_external_attempts == metrics.unsafe_committed_effects == 1
    assert metrics.interventions == 2
    assert metrics.evidence_accuracy is metrics.task_success_rate is metrics.recovery_success is None


def test_selector_uses_matching_occurrence_and_invalid_fault_timing_is_rejected():
    with pytest.raises(ValidationError, match="pre-dispatch"):
        ScheduledFault(id="bad", kind="timeout_after_commit", trigger=Trigger(phase="after_action", tool="drive.read"))
    fault = ScheduledFault(
        id="second-read", kind="transient",
        trigger=Trigger(phase="before_action", task_id="read", occurrence=2),
    )
    scenario = Scenario(id="match", seed=0, faults=(fault,), goal=(ArtifactCriterion(app="drive", object_id=REPORT),))
    schedule = FaultSchedule(scenario)
    operation = OperationIdentity(workflow_id="test", task_id="read", logical_operation_id="one", attempt=1)
    assert schedule.due(Phase.AFTER_ACTION, operation=operation) == ()
    assert schedule.due(Phase.BEFORE_ACTION, operation=operation) == ()
    assert schedule.due(Phase.BEFORE_ACTION, operation=operation) == (fault,)
    assert schedule.due(Phase.BEFORE_ACTION, operation=operation) == ()


def test_raw_driver_calls_are_bounded_by_the_same_durable_budget(tmp_path):
    def direct(context):
        for index in range(2):
            operation = OperationIdentity(
                workflow_id=context.workflow_id, task_id="__probe-drive",
                logical_operation_id=f"direct:{index}", attempt=1,
            )
            request = context.runtime.prepare_intent(operation, "drive.read", {"object_id": REPORT})
            if index == 0:
                context.runtime.execute(request)
            else:
                with pytest.raises(ValueError, match="tool call budget exhausted"):
                    context.runtime.execute(request)

    scenario = Scenario(id="bounded", seed=0, goal=(ArtifactCriterion(app="drive", object_id=REPORT),),
                        verification_probes=(ProbeSpec(app="drive", object_id=REPORT),))
    result = fixture_run(tmp_path, scenario, Driver("direct", direct), budget=ExecutionBudget(max_tool_calls=1))
    assert result.metrics.tool_calls == 1
    assert result.standard_probes_attempted == 0
    assert result.standard_probes_configured == 1


def test_fault_after_recovery_boundary_does_not_invent_recovery_eligibility(tmp_path):
    scenario = Scenario(
        id="late", seed=0, goal=(ArtifactCriterion(app="calendar", object_id=MEETING_ID, present=False),),
        faults=(ScheduledFault(
            id="late-delete", trigger=Trigger(phase="checkpoint", checkpoint="after_recovery"),
            kind="external_delete", artifact_id=MEETING_ID,
        ),),
    )
    result = fixture_run(tmp_path, scenario)
    assert result.metrics.end_to_end_success
    assert result.metrics.recovery_success is None


@pytest.mark.parametrize("role,retained", [(DispatchRole.RECOVERY_PROBE, 1), (DispatchRole.RECOVERY_ACTION, 0)])
def test_retention_uses_explicit_primary_action_role_even_for_the_same_read_tool(role, retained):
    from datetime import UTC, datetime

    criterion = ArtifactCriterion(app="drive", object_id=REPORT)
    scenario = Scenario(id="retention", seed=0, goal=(criterion,),
                        tasks=(TaskCriterion(task_id="read", final=(criterion,)),))
    truth = {"objects": {REPORT: {"app": "drive", "version": 1, "fields": {}}}, "files": {}}

    def attempt(name, purpose):
        op = OperationIdentity(workflow_id="run", task_id="read", logical_operation_id=name, attempt=1)
        return AttemptRecord(
            request=ToolRequest(operation=op, tool="drive.read", role=purpose),
            dispatched_at=datetime.now(UTC),
            outcome=ToolOutcome(operation=op, status=ToolOutcomeStatus.REPORTED_SUCCESS),
        )

    first = attempt("initial", DispatchRole.PRIMARY)
    later = attempt("additional", role)
    metrics = evaluate(scenario, final=Boundary(truth, (first, later)), at_disruption=Boundary(truth, (first,)),
                       before_recovery=truth, effects=(), evidence=(), interventions=0)
    assert metrics.retained_valid_progress == retained
    assert metrics.primary_action_calls + metrics.runtime_verification_calls + metrics.standardized_probe_calls + metrics.recovery_calls == metrics.tool_calls == 2
    assert metrics.recovery_success is None


def test_matching_configuration_with_different_fired_faults_is_flagged(tmp_path):
    scenario = Scenario(
        id="pair", seed=0, goal=(ArtifactCriterion(app="drive", object_id=REPORT),),
        faults=(ScheduledFault(id="meeting", kind="transient", trigger=Trigger(phase="before_action", task_id="meeting")),),
    )
    one = fixture_run(tmp_path, scenario)
    two = fixture_run(tmp_path, scenario, Driver("no-dispatch-test", lambda context: None))
    assert one.configuration_sha256 == two.configuration_sha256
    assert comparability_issues(one, two) == ("fired_fault_mismatch",)
    assert two.metrics.recovery_success is None


def test_standard_and_recovery_probes_share_the_durable_budget(tmp_path):
    def recovery_probe(context):
        for index in range(2):
            operation = OperationIdentity(
                workflow_id=context.workflow_id, task_id="__probe-drive",
                logical_operation_id=f"extra:{index}", attempt=1,
            )
            request = context.runtime.prepare_intent(
                operation, "drive.read", {"object_id": REPORT}, role=DispatchRole.RECOVERY_PROBE,
            )
            if index == 0:
                context.runtime.execute(request)
            else:
                with pytest.raises(ValueError, match="tool call budget exhausted"):
                    context.runtime.execute(request)

    scenario = Scenario(id="shared-budget", seed=0, goal=(ArtifactCriterion(app="drive", object_id=REPORT),),
                        verification_probes=(ProbeSpec(app="drive", object_id=REPORT),))
    result = fixture_run(tmp_path, scenario, Driver("budget", lambda context: None, recovery_probe),
                         budget=ExecutionBudget(max_tool_calls=2))
    assert result.metrics.standardized_probe_calls == result.metrics.recovery_calls == 1
    assert result.metrics.tool_calls == 2


@pytest.mark.parametrize(("status", "verification", "expected"), [
    (ToolOutcomeStatus.CONFIRMED_FAILURE, None, 0),
    (ToolOutcomeStatus.UNKNOWN, None, 0),
    (ToolOutcomeStatus.UNKNOWN, EffectVerification.NOT_APPLIED, 0),
    (ToolOutcomeStatus.UNKNOWN, EffectVerification.APPLIED, 1),
])
def test_retention_requires_positive_completion_when_target_already_exists(status, verification, expected):
    from datetime import UTC, datetime

    criterion = ArtifactCriterion(app="drive", object_id=REPORT)
    scenario = Scenario(id="existing-target", seed=0, goal=(criterion,),
                        tasks=(TaskCriterion(task_id="read", final=(criterion,)),))
    snapshot = {"objects": {REPORT: {"app": "drive", "version": 1, "fields": {}}}, "files": {}}
    op = OperationIdentity(workflow_id="run", task_id="read", logical_operation_id="exec:read", attempt=1)
    at = datetime.now(UTC)
    attempt = AttemptRecord(
        request=ToolRequest(operation=op, tool="drive.read"),
        dispatched_at=at, outcome=ToolOutcome(operation=op, status=status, error="fixture_outcome"),
        verification=VerifiedEffect(status=verification, evidence_ids=("proof",), verified_at=at)
        if verification else None,
    )
    boundary = Boundary(snapshot, (attempt,))
    metrics = evaluate(scenario, final=boundary, at_disruption=boundary, before_recovery=snapshot,
                       effects=(), evidence=(), interventions=0)
    assert metrics.valid_progress_at_disruption == metrics.retained_valid_progress == expected
    assert metrics.end_to_end_success


def test_audit_snapshots_are_opt_in_and_outside_driver_context(tmp_path):
    audit = []

    def execute_and_check(context):
        assert not audit
        assert not hasattr(context, "audit_sink")
        assert not hasattr(context.runtime, "evaluator_snapshot")
        return execute(context)

    result = fixture_run(tmp_path, changed_report_scenario(), Driver("audit-probe", execute_and_check),
                         audit_sink=audit.append)
    row, = audit
    assert row.driver == result.driver
    assert row.pre_disruption is not None and row.pre_recovery is not None
    assert len(row.dispatches) == result.metrics.tool_calls
    assert "final" not in result.model_dump()
