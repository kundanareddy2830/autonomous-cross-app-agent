from datetime import UTC, datetime

import pytest

from backend.agent.execution import WorkflowExecutor
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import FaultKind, SimulatorHarness, SimulatorRuntime
from backend.environments.simulated.world import provider_id
from backend.ppae.recovery import RecoveryCandidate, RecoveryController, RecoveryCost, select_candidate
from backend.ppae.validity import ValidityAnalyzer
from backend.state.records import EffectVerification
from backend.state.schemas import ExecutionBudget, OperationIdentity, RecoveryDecision, RecoveryStrategy as Strategy
from backend.state.store import StateStore
from backend.verification.runtime import RuntimeVerifier, authorize_simulated_effect
from experiments.recovery_demo import build_review, observe_edit, run_demo

from test_execution import Session


def test_controlled_recovery_preserves_branches_and_uses_less_work_than_full_restart(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("recovery accessed evaluator ground truth")

    monkeypatch.setattr(SimulatorHarness, "evaluator_snapshot", forbidden)
    monkeypatch.setattr(SimulatorHarness, "evaluator_effects", forbidden)
    result = run_demo(tmp_path)
    assert result["recovery_status"] == "verified_complete"
    assert result["recovery_strategies"] == ["repair", "continue"]
    assert result["recovered_summary_total"] == 60
    assert set(result["preserved_tasks"]) == {"meeting", "read"}
    assert result["full_restart_completed"]
    assert result["recovery_primary_actions"] == 1 < result["full_restart_primary_actions"] == 3
    assert result["recovery_tool_calls_after_trigger_read"] == 4 < result["full_restart_tool_calls"] == 10


def test_selection_filters_safety_before_lexicographic_cost_and_breaks_ties():
    def candidate(name, cost, feasible=True):
        return RecoveryCandidate(Strategy.REPAIR, (name,), RecoveryCost(*cost), feasible, "test")

    unsafe = candidate("unsafe", (0, 0, 0), False)
    discard = candidate("discard", (1, 0, 0))
    expensive = candidate("expensive", (0, 4, 0))
    unresolved = candidate("unresolved", (0, 3, 2))
    best = candidate("a", (0, 3, 1))
    tied = candidate("z", (0, 3, 1))
    cases = (unsafe, discard, expensive, unresolved, best, tied)
    assert select_candidate(cases) is best
    assert select_candidate(tuple(reversed(cases))) is best


@pytest.mark.parametrize("exhaust", [False, True])
def test_confirmed_no_effect_retries_preserve_canonical_effect_and_lifetime_budget(tmp_path, exhaust):
    workflow, harness, store, _, executor, controller = build_review(
        tmp_path, budget=ExecutionBudget(max_tool_calls=35, max_recoveries_per_workflow=1),
    )
    identity = OperationIdentity(
        workflow_id=workflow, task_id="meeting", logical_operation_id="exec:meeting", attempt=1,
    )
    harness.inject_fault(identity, FaultKind.TRANSIENT)
    if exhaust:
        harness.inject_fault(identity.model_copy(update={"attempt": 2}), FaultKind.TRANSIENT)
    assert not executor.run(workflow).completed
    result = controller.run(workflow)
    assert result.reason == ("recovery_budget_exhausted" if exhaust else "verified_complete")
    assert result.decisions[0].strategy is Strategy.SELECTIVE_REEXECUTION
    assert result.decisions[0].evidence_ids == ()  # The durable adapter rejection had no observations.
    assert result.decisions[0].rationale == "retry_confirmed_no_effect"
    attempts = [item for item in store.attempt_history(workflow) if item.request.tool == "calendar.create"]
    first, second = attempts
    assert result.decisions[0].supporting_operations == (first.request.operation,)
    assert first.request.effect_target == second.request.effect_target
    assert first.request.arguments == second.request.arguments
    assert first.request.operation.idempotency_key == second.request.operation.idempotency_key
    assert second.request.operation.attempt == 2
    assert first.outcome.status.value == "confirmed_failure"
    if exhaust:
        assert controller.run(workflow).reason == "recovery_budget_exhausted"
        assert len([item for item in store.attempt_history(workflow) if item.request.tool == "calendar.create"]) == 2


@pytest.mark.parametrize("fault,expected", [
    (FaultKind.TIMEOUT_BEFORE_COMMIT, EffectVerification.NOT_APPLIED),
    (FaultKind.TIMEOUT_AFTER_COMMIT, EffectVerification.APPLIED),
])
def test_unknown_irreversible_send_probes_first_and_never_retries(tmp_path, fault, expected):
    session = Session(tmp_path, approval=lambda task, args: True)
    workflow = session.submit_mail()
    session.inject(workflow, "send", "exec:send", fault)
    assert not session.executor.run(workflow).completed
    verifier = RuntimeVerifier()
    controller = RecoveryController(session.store, ValidityAnalyzer(session.store, verifier), session.executor)
    result = controller.run(workflow)
    send_decisions = [item for item in result.decisions if "send" in item.task_ids]
    assert send_decisions[0].strategy is Strategy.PROBE
    assert all(item.strategy not in (Strategy.REPAIR, Strategy.SELECTIVE_REEXECUTION) for item in send_decisions)
    attempt, = [item for item in session.store.attempt_history(workflow) if item.request.tool == "gmail.send"]
    assert attempt.verification.status is expected
    assert attempt.verification.evidence_ids


def test_no_progress_stops_repeated_probes_of_an_unresolved_irreversible_send(tmp_path):
    session = Session(tmp_path, approval=lambda task, args: True)
    workflow = session.submit_mail()
    session.inject(workflow, "send", "exec:send", FaultKind.TIMEOUT_AFTER_COMMIT)
    session.executor.run(workflow)
    session.harness.delete_artifact(provider_id("gmail", "mail-fixture"))
    verifier = RuntimeVerifier()
    controller = RecoveryController(session.store, ValidityAnalyzer(session.store, verifier), session.executor)
    result = controller.run(workflow)
    assert result.reason == "no_progress"
    assert result.decisions[-1].strategy is Strategy.HUMAN_INTERVENTION
    send_probes = [item for item in result.decisions if item.strategy is Strategy.PROBE
                   and item.task_ids == ("send",)]
    assert len(send_probes) == 2
    assert send_probes[0].state_signature != send_probes[1].state_signature
    assert result.decisions[-1].state_signature == send_probes[-1].state_signature
    sends = [item for item in session.store.attempt_history(workflow) if item.request.tool == "gmail.send"]
    assert len(sends) == 1 and sends[0].verification is None


@pytest.mark.parametrize("recorded_dispatch", [False, True])
def test_recovery_restart_distinguishes_reserved_intent_from_ambiguous_dispatch(tmp_path, monkeypatch, recorded_dispatch):
    workflow, harness, store, runtime, executor, controller = build_review(tmp_path)
    assert executor.run(workflow).completed
    observe_edit(workflow, harness, runtime)
    original = SimulatorRuntime.execute

    def crash(adapter, request):
        if request.operation.logical_operation_id.startswith("recover:"):
            if recorded_dispatch:
                store.record_dispatch(request)
            raise RuntimeError("simulated process loss")
        return original(adapter, request)

    with monkeypatch.context() as patch:
        patch.setattr(SimulatorRuntime, "execute", crash)
        with pytest.raises(RuntimeError, match="process loss"):
            controller.run(workflow)

    registry = simulator_registry()
    verifier = RuntimeVerifier()
    restarted = StateStore(tmp_path / "recovery.sqlite", effect_verifier=authorize_simulated_effect)
    grants = frozenset(grant for spec in registry.specifications() for grant in spec.required_authorizations)
    next_runtime = harness.runtime(restarted, grants=grants)
    resume_executor = WorkflowExecutor(restarted, next_runtime, verifier)
    resume = RecoveryController(restarted, ValidityAnalyzer(restarted, verifier), resume_executor)
    assert restarted.decision_history(workflow)[0].decision.strategy is Strategy.REPAIR
    assert restarted.decision_history(workflow)[0].decision.evidence_ids
    task = next(item for item in restarted.load_workflow(workflow).tasks if item.id == "summarize")
    assert task.active_recovery_operation is not None
    result = resume.run(workflow)
    repairs = [item for item in restarted.attempt_history(workflow)
               if item.request.operation.logical_operation_id.startswith("recover:")]
    assert len(repairs) == 1
    assert (repairs[0].outcome is None) is recorded_dispatch
    assert result.reason == ("no_progress" if recorded_dispatch else "verified_complete")


def test_unsupported_recovery_strategies_are_visible_and_infeasible(tmp_path):
    workflow, harness, _, runtime, executor, controller = build_review(tmp_path)
    executor.run(workflow)
    observe_edit(workflow, harness, runtime)
    report = controller._analyzer.assess(workflow, as_of=datetime.now(UTC))
    candidates = controller.candidates(report)
    unsupported = {item.strategy for item in candidates if item.reason == "strategy_not_implemented" and not item.feasible}
    assert unsupported == {Strategy.REPLAN, Strategy.ROLLBACK, Strategy.COMPENSATE}


def test_underestimated_multi_contract_probe_respects_durable_call_budget(tmp_path):
    session = Session(tmp_path)
    workflow = session.submit_review(budget=19)
    assert session.executor.run(workflow).tool_calls == 17
    draft, = [item for item in session.action_attempts(workflow) if item.request.operation.task_id == "draft"]
    object_id = provider_id("gmail", draft.request.arguments["creation_key"])
    identity = OperationIdentity(
        workflow_id=workflow, task_id="__probe-gmail", logical_operation_id="budget-missing-read", attempt=1,
    )
    session.harness.inject_fault(identity, FaultKind.MISSING_OBSERVATION)
    request = session.runtime.prepare_intent(identity, "gmail.read", {"object_id": object_id})
    session.runtime.execute(request)
    analyzer = ValidityAnalyzer(session.store, RuntimeVerifier())
    report = analyzer.assess(workflow, as_of=datetime.now(UTC))
    target = next(item for item in report.tasks if item.task_id == "draft")
    assert not target.reusable
    assert len([edge for edge in session.store.load_workflow(workflow).contracts
                if edge.consumer_task_id == "draft"]) == 2
    sequence = session.store.append_decision(workflow, RecoveryDecision(
        strategy=Strategy.PROBE, task_ids=("draft",), rationale="deliberately underestimated probe estimate",
        state_signature="budget-regression", estimated_tool_calls=1,
        supporting_operations=(draft.request.operation,),
    ))
    partial = session.executor.recover_step(workflow, "draft", sequence)
    assert partial.tool_calls == 19
    assert not partial.completed
    assert any(event.code == "tool_call_budget_exhausted" for event in partial.events)
    session.reopen()
    restarted = RecoveryController(
        session.store, ValidityAnalyzer(session.store, RuntimeVerifier()), session.executor,
    ).run(workflow)
    assert restarted.reason == "tool_call_budget_exhausted"
    assert restarted.decisions[-1].strategy is Strategy.HUMAN_INTERVENTION
    assert len(session.store.attempt_history(workflow)) == 19
    assert sum(row.tool == "gmail.draft" and row.committed for row in session.harness.evaluator_effects()) == 1
