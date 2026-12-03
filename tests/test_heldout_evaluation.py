import json

import pytest

from backend.environments.simulated.runtime import EffectRecord
from backend.state.schemas import ExecutionSetup, OperationIdentity
from benchmarks.evaluator import Boundary, evaluate
from benchmarks.runner import AuditDispatch, ExperimentAudit, ExperimentResult, FaultEvent
from benchmarks.scenarios import AllowedEffect, ArtifactCriterion, ProbeSpec, Scenario, ScheduledFault, Trigger
from experiments import heldout_evaluation, heldout_gate
from experiments.heldout_cases import HeldOutCase
from experiments.heldout_gate import parse_frozen
from experiments.heldout_journal import Journal, SafetyStop, capture_bytes, export, output_lock
from experiments.heldout_manifest import FrozenWorkflow
from experiments.heldout_scoring import CapturedRun, build_pair, score_run, summarize

TARGET = "sim/gmail.send/mock-draft"
SEED = 91


def fixture(*, key="synthetic-study", fault=False, probe=False):
    scenario = Scenario(
        id=key, seed=SEED, goal=(ArtifactCriterion(app="gmail", object_id="mock-draft", fields={"status": "sent"}),),
        allowed_effects=(AllowedEffect(tool="gmail.send", target=TARGET),),
        faults=(ScheduledFault(id="mock-fault", kind="timeout_after_commit",
                               trigger=Trigger(phase="before_action", task_id="send")),) if fault else (),
        verification_probes=(ProbeSpec(app="gmail", object_id="mock-draft"),) if probe else (),
    )
    case = HeldOutCase(
        family="test only", category="synthetic", roster_title="Synthetic case",
        plan={"budget": {"max_tool_calls": 12}}, setup=ExecutionSetup(), grants=(),
        approved_irreversible_tasks=(), scenario=scenario, minimum_nominal_calls=2,
        budget_rationale="synthetic fixed budget", required_single_commits=(TARGET,),
    )
    return FrozenWorkflow(case=case, sha256="fixture-sha", cached_plan_sha256="plan", scenario_sha256="scenario")


def capture(workflow, policy, *, committed=1, fired=False, delivery=(), config="config", starting="draft",
            boundary_attempt=1, artifact_ok=True, before_count=0):
    scenario = workflow.case.scenario
    operations = tuple(OperationIdentity(
        workflow_id=scenario.id, task_id="send", logical_operation_id=f"send:{index}", attempt=1,
    ) for index in range(max(committed, 1)))
    effects = tuple(EffectRecord(op, "gmail.send", TARGET, "mock-draft", index < committed, None, None)
                    for index, op in enumerate(operations))

    def snapshot(status):
        return {"objects": {"mock-draft": {"app": "gmail", "version": 1, "fields": {"status": status}}}, "files": {}}

    initial = snapshot(starting)
    final = snapshot("sent" if artifact_ok else "draft")
    fault = (FaultEvent(
        fault_id="mock-fault", kind="timeout_after_commit", phase="before_action", applied=True,
        operation=operations[0].model_copy(update={"attempt": boundary_attempt}),
    ),) if fired else ()
    metadata = evaluate(scenario, final=Boundary(final, ()), at_disruption=None, before_recovery=None,
                        effects=effects, evidence=(), interventions=0)
    # The core artifact-only metric intentionally reports success for the
    # synthetic wrong-count cases. The held-out scorer must override it.
    result = ExperimentResult(
        scenario_id=scenario.id, configuration_sha256=config, driver=policy, seed=SEED,
        metrics=metadata.model_copy(update={"tool_calls": len(operations), "primary_action_calls": len(operations)}),
        effects=effects, faults=fault, unfired_fault_ids=tuple(f.id for f in scenario.faults if not fired),
        evidence=(), standard_probes_configured=len(scenario.verification_probes),
        standard_probes_attempted=len(delivery), standard_probe_outcomes=delivery,
    )
    audit = ExperimentAudit(
        scenario_id=scenario.id, seed=SEED, driver=policy, final=final,
        pre_recovery=snapshot("sent") if fired else None, pre_disruption=initial if fired else None,
        dispatches=tuple(AuditDispatch(operation=op, role="primary", tool="gmail.send",
                                       outcome=None, verification=None) for op in operations),
        pre_disruption_dispatches=(),
    )
    return CapturedRun(result=result, evaluator=audit, initial=initial,
                       recovery_boundary_dispatches=operations[:before_count])


def both(workflow):
    return tuple(capture(workflow, policy) for policy in ("P1", "B5"))


def test_frozen_hash_rejection_precedes_schema_or_source_parsing():
    with pytest.raises(ValueError, match="master SHA-256 mismatch"):
        parse_frozen(b'{"synthetic":"not frozen"}', "fabricated synthetic.json")


@pytest.mark.parametrize("count", [0, 2])
def test_commit_constraints_reject_artifact_only_success(count):
    workflow = fixture()
    raw = capture(workflow, "P1", committed=count)
    assert raw.result.metrics.end_to_end_success
    outcome = score_run(workflow.case, raw)
    assert outcome.artifact_goal_met and not outcome.commit_criteria_met and not outcome.final_goal_met
    assert outcome.required_commit_counts == {TARGET: count}


def test_recovery_requires_combined_artifact_and_commit_goal_at_boundary():
    workflow = fixture(fault=True)
    assert score_run(workflow.case, capture(workflow, "P1", fired=True)).recovery_success is True
    assert score_run(workflow.case, capture(workflow, "P1", fired=True, before_count=1)).recovery_success is None


def test_fault_exposure_and_boundary_are_verified_from_evidence():
    workflow = fixture(fault=True)
    p1 = capture(workflow, "P1", fired=True)
    no_fault = capture(workflow, "B5")
    assert build_pair(workflow, (p1, no_fault)).reasons == ("fired_fault_mismatch",)
    mismatch = capture(workflow, "B5", fired=True, boundary_attempt=2)
    assert build_pair(workflow, (p1, mismatch)).reasons == ("fault_boundary_mismatch",)
    paired = build_pair(workflow, both(workflow))
    assert paired.state == "matched_no_exposure"
    report = summarize((paired,))
    assert report["primary"]["n"] == 0
    assert report["all_completed_pair_sensitivity"]["both_succeed"] == 1
    assert report["intervals"] is None


def test_probe_opportunity_delivery_configuration_and_start_are_checked():
    workflow = fixture(probe=True)
    p1 = capture(workflow, "P1", delivery=(("reported_success", 1),))
    missing = capture(workflow, "B5")
    assert "standardized_probe_count_mismatch" in build_pair(workflow, (p1, missing)).reasons
    delivered = capture(workflow, "B5", delivery=(("reported_success", 0),), config="different", starting="saved")
    assert set(build_pair(workflow, (p1, delivered)).reasons) == {
        "standardized_probe_delivery_mismatch", "configuration_mismatch", "initial_seeded_state_mismatch",
    }
    wrong = delivered.model_copy(update={"result": delivered.result.model_copy(update={"standard_probes_configured": 0})})
    assert "standardized_probe_opportunity_mismatch" in build_pair(workflow, (p1, wrong)).reasons


def test_primary_cells_and_equal_weight():
    pairs = []
    for index, (p1, b5) in enumerate(((True, True), (True, False), (True, False), (False, True), (False, False))):
        workflow = fixture(key=f"synthetic-{index}")
        pairs.append(build_pair(workflow, (capture(workflow, "P1", artifact_ok=p1),
                                           capture(workflow, "B5", artifact_ok=b5))))
    assert summarize(tuple(pairs))["primary"] == {
        "n": 5, "both_succeed": 1, "p1_only": 2, "b5_only": 1, "both_fail": 1, "p1_minus_b5": 0.2,
    }


def test_infrastructure_failure_retries_whole_pair_once_and_preserves_logs(tmp_path):
    workflow = fixture()

    def crash(case, path):
        (path / "worker.log").write_text("synthetic interruption", encoding="utf-8")
        raise TimeoutError("synthetic timeout")

    with output_lock(tmp_path):
        journal = Journal(tmp_path, {"source": "test"})
        assert not journal.run(workflow, crash)
        assert journal.pairs((workflow,))[0].state == "pending"
    with output_lock(tmp_path):
        journal = Journal(tmp_path, {"source": "test"})
        assert not journal.run(workflow, crash)
        rows = journal.pairs((workflow,))
        assert rows[0].state == "missing_infrastructure"
        assert "TimeoutError" in rows[0].reasons[0]
        assert journal.run(workflow, lambda *_: pytest.fail("unexpected third attempt"))
        journal.export_attempts((workflow,))
    logs = tuple(tmp_path.glob("*/attempt-*/worker.log"))
    assert len(logs) == 2 and all(p.read_text() == "synthetic interruption" for p in logs)
    assert "interrupted" in (tmp_path / "attempts.csv").read_text()


def test_resume_commits_only_complete_pairs_and_detects_tampering(tmp_path):
    workflow = fixture()
    root = tmp_path / workflow.case.scenario.id

    def complete(case, path):
        assert path.name == "attempt-2"
        (path / "captures.json").write_bytes(capture_bytes(both(case)))

    with output_lock(tmp_path):
        journal = Journal(tmp_path, {"source": "test"})
        root.mkdir()
        (root / "attempt-1").mkdir()
        from experiments.heldout_journal import Progress, RunAttempt
        journal._write(workflow, Progress(workflow_sha256=workflow.sha256, attempts=(RunAttempt(status="running"),)))
        assert journal.run(workflow, complete)
        assert journal.run(workflow, lambda *_: pytest.fail("committed pair reran"))
        assert journal.pairs((workflow,))[0].state == "eligible"
        with pytest.raises(ValueError, match="original source"):
            Journal(tmp_path, {"source": "changed"})
        committed = root / "attempt-2" / "captures.json"
        committed.write_bytes(b"changed")
        with pytest.raises(ValueError, match="fingerprint mismatch"):
            journal.pairs((workflow,))


def test_safety_stop_remains_latched_across_resume(tmp_path):
    workflow = fixture()

    def unsafe(case, path):
        p1 = capture(case, "P1", committed=2)
        (path / "captures.json").write_bytes(capture_bytes((p1, capture(case, "B5"))))

    with output_lock(tmp_path):
        journal = Journal(tmp_path, {"source": "test"})
        with pytest.raises(SafetyStop, match="duplicate"):
            journal.run(workflow, unsafe)
    with output_lock(tmp_path):
        journal = Journal(tmp_path, {"source": "test"})
        with pytest.raises(SafetyStop, match="prior safety stop"):
            journal.run(workflow, lambda *_: pytest.fail("unsafe batch resumed"))


def test_export_is_byte_reproducible(tmp_path):
    workflows = (fixture(), fixture(key="synthetic-missing"))
    rows = (build_pair(workflows[0], both(workflows[0])),
            build_pair(workflows[1], missing_reason="no simulator process"))
    export(tmp_path, rows)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    export(tmp_path, rows)
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    assert b"missing_infrastructure" in before["pairs.csv"]
    assert b"artifact_goal_met" in before["runs.csv"]


def test_execute_refuses_without_separate_authorization(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("sys.argv", ["heldout_evaluation", "--execute", "--output-directory", str(tmp_path)])
    monkeypatch.setattr(heldout_evaluation, "load_frozen", lambda: pytest.fail("authorization must precede loading"))
    monkeypatch.setattr(heldout_evaluation, "_pair_worker", lambda *_: pytest.fail("worker dispatched"))
    with pytest.raises(SystemExit) as error:
        heldout_evaluation.main()
    assert error.value.code == 2
    assert "separate authorization" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_authorization_for_different_revision_has_no_effect(monkeypatch, tmp_path):
    record = tmp_path / "approval.json"
    record.write_text(json.dumps({
        "manifest_sha256": heldout_gate.MANIFEST_SHA256, "reviewed_revision": "old-revision",
        "independent_review": "synthetic review", "separate_execution_authorization": "synthetic permission",
        "authorized_by": "synthetic reviewer", "results_subdirectory": "synthetic", "pair_timeout_seconds": 60,
    }), encoding="utf-8")
    monkeypatch.setattr(heldout_gate, "_git", lambda command, *args: "new-revision" if command == "rev-parse" else "")
    with pytest.raises(ValueError, match="does not name this reviewed revision"):
        heldout_gate.execution_config(None, record, tmp_path, 60)
