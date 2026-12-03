import json
from dataclasses import replace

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
            boundary_attempt=1, artifact_ok=True, before_count=0, pre_status=None, fault_count=None):
    scenario = workflow.case.scenario
    operations = tuple(OperationIdentity(
        workflow_id=scenario.id, task_id="send", logical_operation_id=f"send:{index}", attempt=1,
    ) for index in range(max(committed, 1) + int(fired and before_count > 0 and pre_status == "draft")))
    effects = tuple(EffectRecord(op, "gmail.send", TARGET, "mock-draft", index >= len(operations) - committed, None, None)
                    for index, op in enumerate(operations))

    def snapshot(status):
        return {"objects": {"mock-draft": {"app": "gmail", "version": 1, "fields": {"status": status}}}, "files": {}}

    initial = snapshot(starting)
    final = snapshot("sent" if artifact_ok else "draft")
    exposed = scenario.faults[:fault_count] if fault_count is not None else scenario.faults if fired else ()
    fault = tuple(FaultEvent(
        fault_id=item.id, kind="timeout_after_commit", phase="before_action", applied=True,
        operation=operations[0].model_copy(update={"attempt": boundary_attempt}),
    ) for item in exposed)
    metadata = evaluate(scenario, final=Boundary(final, ()), at_disruption=None, before_recovery=None,
                        effects=effects, evidence=(), interventions=0)
    # The core artifact-only metric intentionally reports success for the
    # synthetic wrong-count cases. The held-out scorer must override it.
    result = ExperimentResult(
        scenario_id=scenario.id, configuration_sha256=config, driver=policy, seed=SEED,
        metrics=metadata.model_copy(update={"tool_calls": len(operations), "primary_action_calls": len(operations)}),
        effects=effects, faults=fault, unfired_fault_ids=tuple(f.id for f in scenario.faults if f not in exposed),
        evidence=(), standard_probes_configured=len(scenario.verification_probes),
        standard_probes_attempted=len(delivery), standard_probe_outcomes=delivery,
    )
    audit = ExperimentAudit(
        scenario_id=scenario.id, seed=SEED, driver=policy, final=final,
        pre_recovery=snapshot(pre_status or "sent") if fired or pre_status else None,
        pre_disruption=initial if exposed else None,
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
    assert score_run(workflow.case, capture(workflow, "P1", fired=True, before_count=1)).recovery_success is None
    assert score_run(workflow.case, capture(workflow, "P1", fired=True, before_count=1,
                                           pre_status="draft")).recovery_success is True
    assert score_run(workflow.case, capture(workflow, "P1", pre_status="draft")).recovery_success is None
    assert score_run(workflow.case, capture(workflow, "P1", fired=True)).recovery_success is None


def test_required_commit_missing_before_recovery_despite_satisfied_artifact():
    workflow = fixture(fault=True)
    run = capture(workflow, "P1", fired=True, before_count=1, pre_status="draft")
    run = run.model_copy(update={"evaluator": run.evaluator.model_copy(update={"pre_recovery": run.evaluator.final})})
    assert score_run(workflow.case, run).recovery_success is True


def interleaved_capture(workflow):
    run = capture(workflow, "P1", fired=True, before_count=1, pre_status="draft")
    first, retry = (row.operation for row in run.evaluator.dispatches)
    retry = retry.model_copy(update={"logical_operation_id": first.logical_operation_id, "attempt": 2})
    probe = first.model_copy(update={"task_id": "__probe-gmail", "logical_operation_id": "probe:2"})
    later_probe = probe.model_copy(update={"logical_operation_id": "probe:15"})
    dispatches = tuple(
        AuditDispatch(operation=op, role="verification" if op.task_id == "__probe-gmail" else "primary",
                      tool="gmail.read" if op.task_id == "__probe-gmail" else "gmail.send",
                      outcome=None, verification=None)
        for op in (later_probe, probe, first, retry)
    )
    return run.model_copy(update={
        "recovery_boundary_dispatches": (probe, first),
        "evaluator": run.evaluator.model_copy(update={"dispatches": dispatches, "pre_recovery": run.evaluator.final}),
        "result": run.result.model_copy(update={
            "effects": (run.result.effects[0], replace(run.result.effects[1], operation=retry)),
            "metrics": run.result.metrics.model_copy(update={"tool_calls": 4, "runtime_verification_calls": 2}),
        }),
    })


def test_recovery_boundary_accepts_interleaved_operation_ids_and_distinguishes_attempts():
    workflow = fixture(fault=True)
    run = interleaved_capture(workflow)
    scored = score_run(workflow.case, run)
    assert scored.final_goal_met and scored.required_commit_counts == {TARGET: 1}
    # Artifact criteria are satisfied at the boundary. Only the failed first
    # attempt is present there, so the later commit makes recovery eligible.
    assert scored.recovery_success is True
    retry = run.evaluator.dispatches[-1].operation
    with_prior_commit = run.model_copy(update={"recovery_boundary_dispatches": (*run.recovery_boundary_dispatches, retry)})
    assert score_run(workflow.case, with_prior_commit).recovery_success is None


@pytest.mark.parametrize("invalid", ["duplicate", "absent", "wrong_task", "duplicate_final"])
def test_recovery_boundary_rejects_invalid_durable_identities(invalid):
    workflow = fixture(fault=True)
    run = interleaved_capture(workflow)
    first = run.recovery_boundary_dispatches[0]
    if invalid == "duplicate_final":
        rows = run.evaluator.dispatches
        candidate = run.model_copy(update={"evaluator": run.evaluator.model_copy(update={"dispatches": (*rows, rows[0])}),
                                          "result": run.result.model_copy(update={
                                              "metrics": run.result.metrics.model_copy(update={"tool_calls": 5}),
                                          })})
    else:
        extra = {
            "duplicate": first,
            "absent": first.model_copy(update={"attempt": 9}),
            "wrong_task": first.model_copy(update={"task_id": "different-task"}),
        }[invalid]
        boundary = (*run.recovery_boundary_dispatches, extra) if invalid != "wrong_task" else (extra,)
        candidate = run.model_copy(update={"recovery_boundary_dispatches": boundary})
    with pytest.raises(ValueError, match="dispatch identity"):
        score_run(workflow.case, candidate)


def test_recovery_fault_on_later_attempt_is_not_at_boundary():
    workflow = fixture(fault=True)
    run = interleaved_capture(workflow)
    fault, = run.result.faults
    after = fault.model_copy(update={"operation": run.evaluator.dispatches[-1].operation})
    candidate = run.model_copy(update={"result": run.result.model_copy(update={"faults": (after,)})})
    assert score_run(workflow.case, candidate).recovery_success is None


@pytest.mark.parametrize(("count", "state", "exposure"), [
    (0, "matched_no_exposure", "none"),
    (1, "matched_partial_exposure", "partial"),
    (2, "eligible", "complete"),
])
def test_multi_fault_exposure(count, state, exposure):
    workflow = fixture(fault=True)
    case = workflow.case
    faults = case.scenario.faults
    scenario = case.scenario.model_copy(update={"faults": (*faults, faults[0].model_copy(update={"id": "second"}))})
    workflow = workflow.model_copy(update={"case": case.model_copy(update={"scenario": scenario})})
    pair = build_pair(workflow, tuple(capture(workflow, policy, fault_count=count) for policy in ("P1", "B5")))
    assert pair.state == state and pair.p1.fault_exposure == exposure
    assert summarize((pair,))["all_completed_pair_sensitivity"]["n"] == 1
    mismatch = build_pair(workflow, (pair.p1.capture, capture(workflow, "B5", fault_count=(count + 1) % 3)))
    assert mismatch.state == "ineligible"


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


@pytest.mark.parametrize("record", ["partial", "empty_marker", "corrupt"])
def test_lost_worker_preserves_incomplete_safety_records(tmp_path, record):
    from experiments.heldout_journal import Progress, RunAttempt

    workflow = fixture()
    with output_lock(tmp_path):
        journal = Journal(tmp_path, {"source": "test"})
        old = tmp_path / workflow.case.scenario.id / "attempt-1"
        old.mkdir(parents=True)
        journal._write(workflow, Progress(workflow_sha256=workflow.sha256,
                                         attempts=(RunAttempt(status="running"),)))
        raw = old / ("safety-stop.txt" if record == "empty_marker" else "P1.json")
        original = b"" if record == "empty_marker" else b"[" if record == "corrupt" else capture_bytes(
            (capture(workflow, "P1"),)
        )
        raw.write_bytes(original)
        assert journal.pairs((workflow,))[0].state == "pending"
        if record == "partial":
            def complete(case, path):
                assert path.name == "attempt-2"
                (path / "captures.json").write_bytes(capture_bytes(both(case)))

            assert journal.run(workflow, complete)
            journal.export_attempts((workflow,))
            assert "incomplete_effects_unknown" in (tmp_path / "attempts.csv").read_text()
        else:
            with pytest.raises(SafetyStop, match="safety"):
                journal.run(workflow, lambda *_: pytest.fail("incomplete safety record was ignored"))
        assert raw.read_bytes() == original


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
