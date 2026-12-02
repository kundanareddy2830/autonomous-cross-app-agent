"""Offline comparison drivers sharing the same safe executor and observer."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from backend.agent.dependencies import DependencyGraph
from backend.agent.execution import recovery_locations
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.world import fingerprint
from backend.ppae.validity import TaskAssessment, ValidityAnalyzer, ValidityReport
from backend.state.records import AttemptRecord, EffectVerification, confirmed_no_effect, selected_task_attempt
from backend.state.schemas import (
    RecoveryDecision, RecoveryStrategy as Strategy, ReversibilityClassification, RiskClassification,
    Task, ToolOutcomeStatus, ValidityStatus,
)
from benchmarks.runner import AgentContext


@dataclass(frozen=True, slots=True)
class Baseline:
    id: str
    description: str
    execute: Callable[[AgentContext], object] | None
    recover: Callable[[AgentContext], object] | None = None
    unavailable_reason: str | None = None


def execute_once(context: AgentContext) -> object:
    return context.executor.run(context.workflow_id)


def checkpoint_execute(context: AgentContext) -> object:
    result = execute_once(context)
    context.store.create_checkpoint(context.workflow_id)
    return result


def checkpoint_resume(context: AgentContext) -> object:
    report = _analyzer(context).assess(context.workflow_id, as_of=datetime.now(UTC), persist=False)
    if len(report.retained_completed_task_ids) == len(report.tasks):
        return report
    checkpoints = context.store.checkpoint_history(context.workflow_id)
    context.store.restore_checkpoint(context.workflow_id, checkpoints[-1].sequence)
    return context.executor.run(context.workflow_id, recovery_phase=True)


def _analyzer(context: AgentContext) -> ValidityAnalyzer:
    return ValidityAnalyzer(context.store, context.verifier, registry=context.registry or simulator_registry())


def _attempt(task: Task, attempts: tuple[AttemptRecord, ...]) -> AttemptRecord | None:
    return selected_task_attempt(task, tuple(item for item in attempts if item.request.operation.task_id == task.id))


def _remaining(context: AgentContext, task: Task, calls: int) -> bool:
    store = context.store
    budget = store.load_workflow(context.workflow_id).budget
    prior = tuple(item.decision for item in store.decision_history(context.workflow_id)
                  if item.decision.task_ids and item.decision.strategy is not Strategy.HUMAN_INTERVENTION)
    return (
        len(prior) < budget.max_recoveries_per_workflow
        and sum(task.id in item.task_ids for item in prior) < budget.max_recoveries_per_task
        and len(store.attempt_history(context.workflow_id)) + calls <= budget.max_tool_calls
    )


def _read_tools(task: Task) -> tuple[str, ...]:
    app = task.tool.split(".", 1)[0]
    return (f"{app}.read", "drive.read") if task.tool == "python.summarize" else (f"{app}.read",)


def _calls(task: Task, *, include_action: bool = True) -> int:
    return len({ref.artifact_id for ref in task.inputs}) + len(_read_tools(task)) + int(include_action)


def _execute_step(
    context: AgentContext, task: Task, strategy: Strategy, prior: AttemptRecord | None,
    evidence_ids: tuple[str, ...], signature: str, rationale: str,
) -> None:
    decision = RecoveryDecision(
        strategy=strategy, task_ids=(task.id,), rationale=rationale, evidence_ids=evidence_ids,
        supporting_operations=(prior.request.operation,) if prior else (), state_signature=signature,
    )
    sequence = context.store.append_decision(context.workflow_id, decision)
    context.executor.recover_step(context.workflow_id, task.id, sequence)


def _unapplied_retry(task: Task, attempt: AttemptRecord | None) -> bool:
    return (
        attempt is not None and confirmed_no_effect(attempt)
        and task.reversibility is not ReversibilityClassification.IRREVERSIBLE
    )


def simple_retry(context: AgentContext) -> None:
    store = context.store
    workflow = store.load_workflow(context.workflow_id)
    graph = DependencyGraph.from_workflow(workflow)
    tasks = {task.id: task for task in workflow.tasks}
    prior_history = store.decision_history(workflow.id)
    retried = {task_id for row in prior_history if row.decision.rationale == "b3_confirmed_failure_retry"
               for task_id in row.decision.task_ids}
    changed = False
    for task_id in graph.topological_order():
        if task_id.startswith("__probe-") or task_id in retried:
            continue
        task = tasks[task_id]
        attempt = _attempt(task, store.attempt_history(workflow.id))
        if (
            _unapplied_retry(task, attempt) and _remaining(context, task, _calls(task))
            and context.executor.permits(task.tool, *_read_tools(task))
        ):
            _execute_step(context, task, Strategy.SELECTIVE_REEXECUTION, attempt,
                          attempt.verification.evidence_ids if attempt.verification else (),
                          f"b3:{task.id}:{attempt.request.operation.attempt}", "b3_confirmed_failure_retry")
            changed = True
    if changed:
        context.executor.run(workflow.id, recovery_phase=True)


def _field_signature(report: ValidityReport) -> str:
    return fingerprint({
        "tasks": [(row.task_id, row.execution_status.value, row.assessment.validity.value,
                   row.assessment.reasons) for row in report.tasks],
        "deltas": [(row.change.artifact_id, row.change.producer_task_id, row.change.kind.value,
                    row.current_version, row.change.changed_fields) for row in report.deltas],
    })


def _selective_option(
    context: AgentContext, task: Task, row: TaskAssessment, attempt: AttemptRecord | None,
    *, parents_ready: bool, shared_output: bool,
) -> tuple[Strategy, int] | None:
    status = row.assessment.validity
    irreversible = task.reversibility is ReversibilityClassification.IRREVERSIBLE
    action_allowed = context.executor.permits(task.tool, *_read_tools(task))
    pending = set(row.assessment.reasons) & {"not_dispatched", "recovery_dispatch_pending"}
    reported = attempt is not None and attempt.outcome is not None and (
        attempt.outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS
    )
    applied = attempt is not None and attempt.verification is not None and (
        attempt.verification.status is EffectVerification.APPLIED
    )
    if parents_ready:
        if pending and not irreversible and action_allowed:
            return Strategy.CONTINUE, _calls(task)
        if status is ValidityStatus.VALID and ((reported and not irreversible) or applied):
            if context.executor.permits(*_read_tools(task)):
                return Strategy.CONTINUE, _calls(task, include_action=False)
        if status is ValidityStatus.INVALID and action_allowed and not irreversible:
            if _unapplied_retry(task, attempt) or (reported and task.risk is RiskClassification.READ_ONLY):
                return Strategy.SELECTIVE_REEXECUTION, _calls(task)
            if reported and task.tool == "python.summarize" and not shared_output:
                return Strategy.REPAIR, _calls(task)
    if status is ValidityStatus.UNCERTAIN and not pending and (
        row.assessment.reasons != ("upstream_revalidation_required",)
    ):
        locations = recovery_locations(task, attempt)
        if locations and context.executor.permits(*(f"{item.app}.read" for item in locations)):
            return Strategy.PROBE, len(locations)
    return None


def field_selective(context: AgentContext) -> None:
    """B5 traverses verified dependency scopes with a fixed topological policy."""
    store = context.store
    workflow_id = context.workflow_id
    analyzer = _analyzer(context)
    while True:
        report = analyzer.assess(workflow_id, as_of=datetime.now(UTC))
        reusable = set(report.retained_completed_task_ids)
        if len(reusable) == len(report.tasks):
            return
        workflow = store.load_workflow(workflow_id)
        graph = DependencyGraph.from_workflow(workflow)
        tasks = {task.id: task for task in workflow.tasks}
        attempts = store.attempt_history(workflow_id)
        history = tuple(item.decision for item in store.decision_history(workflow_id))
        signature = "b5:" + _field_signature(report)
        for row in report.tasks:
            if row.reusable:
                continue
            task = tasks[row.task_id]
            attempt = _attempt(task, attempts)
            own = {ref.artifact_id for ref in task.outputs}
            shared_output = any(own & {ref.artifact_id for ref in tasks[key].outputs} for key in reusable)
            option = _selective_option(
                context, task, row, attempt, parents_ready=set(graph.parents(task.id)) <= reusable,
                shared_output=shared_output,
            )
            if option is None:
                continue
            strategy, calls = option
            if not _remaining(context, task, calls) or any(
                item.state_signature == signature and item.task_ids == (task.id,) and item.strategy is strategy
                for item in history
            ):
                continue
            _execute_step(context, task, strategy, attempt, row.assessment.evidence_ids, signature,
                          f"b5_topological_{strategy.value}")
            break
        else:
            unresolved = tuple(row for row in report.tasks if not row.reusable)
            store.append_decision(workflow_id, RecoveryDecision(
                strategy=Strategy.HUMAN_INTERVENTION, task_ids=tuple(row.task_id for row in unresolved),
                rationale="b5_no_safe_progress", state_signature=signature,
                evidence_ids=tuple(sorted({key for row in unresolved for key in row.assessment.evidence_ids})),
            ))
            return


def run_ppae(context: AgentContext) -> object:
    from backend.ppae.recovery import RecoveryController

    return RecoveryController(context.store, _analyzer(context), context.executor).run(context.workflow_id)


BASELINES = (
    Baseline("B1", "Live LLM/direct-planning baseline", None,
             unavailable_reason="live model and reproducible cached outputs are not configured"),
    Baseline("B2", "Basic planned tool execution", execute_once),
    Baseline("B3", "Cached plan with one conclusive no-effect retry per task", execute_once, simple_retry),
    Baseline("B4", "Checkpoint restore with a full scheduler pass", checkpoint_execute, checkpoint_resume),
    Baseline("B5", "Field-aware topological selective recovery", execute_once, field_selective),
    Baseline("P1", "PPAE lexicographic recovery", execute_once, run_ppae),
)
