"""Bounded PPAE candidate selection and trusted executor recovery."""

from dataclasses import dataclass
from datetime import UTC, datetime

from backend.agent.dependencies import DependencyGraph
from backend.agent.execution import ExecutionEvent, WorkflowExecutor, recovery_locations
from backend.environments.simulated.world import fingerprint
from backend.state.records import AttemptRecord, EffectVerification, confirmed_no_effect, selected_task_attempt
from backend.state.schemas import (
    OperationIdentity, RecoveryDecision, RecoveryStrategy as Strategy, ReversibilityClassification,
    RiskClassification, Task, ToolOutcomeStatus, ValidityStatus,
)
from backend.state.store import StateStore

from .validity import TaskAssessment, ValidityAnalyzer, ValidityReport


@dataclass(frozen=True, order=True, slots=True)
class RecoveryCost:
    valid_work_discarded: int
    tool_calls: int
    unresolved_conditions: int


@dataclass(frozen=True, slots=True)
class RecoveryCandidate:
    strategy: Strategy
    task_ids: tuple[str, ...]
    cost: RecoveryCost
    feasible: bool
    reason: str
    evidence_ids: tuple[str, ...] = ()
    supporting_operations: tuple[OperationIdentity, ...] = ()


@dataclass(frozen=True, slots=True)
class RecoveryResult:
    report: ValidityReport
    decisions: tuple[RecoveryDecision, ...]
    events: tuple[ExecutionEvent, ...]
    reason: str


def select_candidate(candidates: tuple[RecoveryCandidate, ...]) -> RecoveryCandidate | None:
    return min(
        (item for item in candidates if item.feasible),
        key=lambda item: (item.cost, item.strategy.value, item.task_ids),
        default=None,
    )


def _signature(report: ValidityReport) -> str:
    # Evidence IDs, timestamps and attempt counters change during even a futile probe.
    return fingerprint({
        "tasks": [[item.task_id, item.execution_status.value, item.assessment.validity.value,
                   list(item.assessment.reasons)] for item in report.tasks],
        "deltas": sorted({
            (item.change.artifact_id, item.change.producer_task_id or "", item.change.kind.value,
             item.current_version or "", item.change.changed_fields is not None, item.change.changed_fields or ())
            for item in report.deltas
        }),
    })


def _may_verify(attempt: AttemptRecord | None) -> bool:
    return attempt is not None and (
        (attempt.outcome is not None and attempt.outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS)
        or (attempt.verification is not None and attempt.verification.status is EffectVerification.APPLIED)
    )


class RecoveryController:
    def __init__(
        self, store: StateStore, analyzer: ValidityAnalyzer, executor: WorkflowExecutor, *,
        adaptive_selection: bool = True,
    ) -> None:
        self._store = store
        self._analyzer = analyzer
        self._executor = executor
        self._adaptive_selection = adaptive_selection

    def candidates(self, report: ValidityReport) -> tuple[RecoveryCandidate, ...]:
        workflow = self._store.load_workflow(report.workflow_id)
        graph = DependencyGraph.from_workflow(workflow)
        tasks = {task.id: task for task in workflow.tasks}
        reusable = set(report.retained_completed_task_ids)
        unresolved = len(report.tasks) - len(reusable)
        attempts = self._store.attempt_history(workflow.id)
        history = tuple(item.decision for item in self._store.decision_history(workflow.id)
                        if item.decision.task_ids and item.decision.strategy is not Strategy.HUMAN_INTERVENTION)
        available_calls = workflow.budget.max_tool_calls - len(attempts)
        signature = _signature(report)
        candidates = []

        for item in report.tasks:
            if item.reusable:
                continue
            task = tasks[item.task_id]
            prior = tuple(entry for entry in attempts if entry.request.operation.task_id == task.id)
            attempt = selected_task_attempt(task, prior)
            for choice in self._task_candidates(
                task, item, attempt, set(graph.parents(task.id)) <= reusable, reusable, tasks,
            ):
                strategy, calls, allowed, reason = choice
                if allowed and (
                    len(history) >= workflow.budget.max_recoveries_per_workflow
                    or sum(task.id in entry.task_ids for entry in history) >= workflow.budget.max_recoveries_per_task
                ):
                    allowed, reason = False, "recovery_budget_exhausted"
                if allowed and calls > available_calls:
                    allowed, reason = False, "tool_call_budget_exhausted"
                if allowed and any(
                    entry.state_signature == signature and entry.task_ids == (task.id,) and entry.strategy is strategy
                    for entry in history
                ):
                    allowed, reason = False, "no_progress"
                candidates.append(RecoveryCandidate(
                    strategy, (task.id,), RecoveryCost(0, calls, max(0, unresolved - 1)),
                    allowed, reason, item.assessment.evidence_ids,
                    (attempt.request.operation,) if attempt is not None else (),
                ))

        for strategy in (Strategy.REPLAN, Strategy.ROLLBACK, Strategy.COMPENSATE):
            candidates.append(RecoveryCandidate(
                strategy, (), RecoveryCost(0, 0, unresolved), False, "strategy_not_implemented",
            ))
        return tuple(candidates)

    def _task_candidates(
        self, task: Task, item: TaskAssessment, attempt: AttemptRecord | None, parents_valid: bool,
        reusable: set[str], tasks: dict[str, Task],
    ) -> tuple[tuple[Strategy, int, bool, str], ...]:
        assessment = item.assessment
        risk = task.reversibility
        reversible_execution = risk is not ReversibilityClassification.IRREVERSIBLE
        input_calls = len({ref.artifact_id for ref in task.inputs})
        post_calls = 2 if task.tool == "python.summarize" else 1
        app = task.tool.split(".", 1)[0]
        probes = (f"{app}.read", "drive.read") if task.tool == "python.summarize" else (f"{app}.read",)
        action_capable = self._executor.permits(task.tool, *probes)
        result = []

        pending = "recovery_dispatch_pending" in assessment.reasons or "not_dispatched" in assessment.reasons
        if pending or assessment.validity is ValidityStatus.VALID:
            verify_only = not pending and _may_verify(attempt)
            permitted = parents_valid and (
                (verify_only and self._executor.permits(*probes) and (
                    reversible_execution or (attempt.verification is not None
                                              and attempt.verification.status is EffectVerification.APPLIED)
                ))
                or (pending and reversible_execution and action_capable)
            )
            result.append((
                Strategy.CONTINUE, input_calls + post_calls + int(not verify_only), permitted,
                "continue_pending_or_verified_work" if permitted else "continuation_unsafe_or_unavailable",
            ))
        if assessment.validity is ValidityStatus.UNCERTAIN and not pending:
            locations = recovery_locations(task, attempt)
            can_probe = bool(locations) and self._executor.permits(*(f"{item.app}.read" for item in locations))
            # Pure downstream propagation is handled at the first affected ancestor.
            allowed = can_probe and assessment.reasons != ("upstream_revalidation_required",)
            result.append((
                Strategy.PROBE, len(locations), allowed,
                "independent_readback_required" if allowed else "no_authorized_observation_scope",
            ))
        if assessment.validity is ValidityStatus.INVALID and attempt is not None:
            retry = confirmed_no_effect(attempt)
            conclusive_success = (
                attempt.outcome is not None and attempt.outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS
            )
            selective = retry or (task.risk is RiskClassification.READ_ONLY and conclusive_success)
            permitted = selective and parents_valid and reversible_execution and action_capable
            result.append((
                Strategy.SELECTIVE_REEXECUTION, input_calls + 1 + post_calls, permitted,
                "retry_confirmed_no_effect" if permitted and retry else (
                    "reexecute_invalid_read" if permitted else "reexecution_unsafe_or_unavailable"
                ),
            ))
            own = {ref.artifact_id for ref in task.outputs}
            overlaps = any(own & {ref.artifact_id for ref in tasks[key].outputs} for key in reusable)
            repair = (
                task.tool == "python.summarize" and task.risk is RiskClassification.LOCAL_WRITE
                and not overlaps and parents_valid and action_capable and conclusive_success and bool(own)
            )
            result.append((
                Strategy.REPAIR, input_calls + 1 + post_calls, repair,
                "recompute_verified_local_projection" if repair else "repair_unsafe_or_unavailable",
            ))
        return tuple(result)

    def run(self, workflow_id: str) -> RecoveryResult:
        decisions = []
        events = []
        while True:
            report = self._analyzer.assess(workflow_id, as_of=datetime.now(UTC))
            signature = _signature(report)
            remaining = tuple(item for item in report.tasks if not item.reusable)
            if not remaining:
                reason = "verified_complete"
                candidate = RecoveryCandidate(Strategy.CONTINUE, (), RecoveryCost(0, 0, 0), True, reason)
                break
            candidates = self.candidates(report)
            chosen = (
                select_candidate(candidates) if self._adaptive_selection
                else next((item for item in candidates if item.feasible), None)
            )
            if chosen is None:
                blockers = {item.reason for item in candidates}
                reason = next((code for code in (
                    "recovery_budget_exhausted", "tool_call_budget_exhausted", "no_progress",
                ) if code in blockers), "no_safe_recovery")
                candidate = RecoveryCandidate(
                    Strategy.HUMAN_INTERVENTION, tuple(item.task_id for item in remaining),
                    RecoveryCost(0, 0, len(remaining)), True, reason,
                    tuple(sorted({entry for item in remaining for entry in item.assessment.evidence_ids})),
                )
                break
            decision = self._decision(chosen, signature)
            sequence = self._store.append_decision(workflow_id, decision)
            decisions.append(decision)
            step = self._executor.recover_step(workflow_id, chosen.task_ids[0], sequence)
            events.extend(step.events)

        terminal = self._decision(candidate, signature)
        self._store.append_decision(workflow_id, terminal)
        decisions.append(terminal)
        return RecoveryResult(report, tuple(decisions), tuple(events), reason)

    @staticmethod
    def _decision(candidate: RecoveryCandidate, signature: str) -> RecoveryDecision:
        return RecoveryDecision(
            strategy=candidate.strategy, task_ids=candidate.task_ids, rationale=candidate.reason,
            evidence_ids=candidate.evidence_ids, estimated_valid_tasks_discarded=candidate.cost.valid_work_discarded,
            estimated_tool_calls=candidate.cost.tool_calls,
            estimated_unresolved_conditions=candidate.cost.unresolved_conditions, state_signature=signature,
            supporting_operations=candidate.supporting_operations,
        )
