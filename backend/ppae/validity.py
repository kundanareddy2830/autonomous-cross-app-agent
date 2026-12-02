"""Evidence-backed PPAE validity and impact inputs without recovery execution."""

from dataclasses import dataclass
from datetime import datetime

from backend.agent.dependencies import DependencyGraph
from backend.environments.simulated.world import fingerprint
from backend.state.records import AttemptRecord, EffectVerification, selected_task_attempt
from backend.state.schemas import (
    ArtifactPresence, ArtifactReference, DependencyBasis, Evidence, ExecutionStatus, RecoveryStrategy,
    RiskClassification, Task, ToolOutcomeStatus, ValidityAssessment, ValidityStatus, Workflow,
)
from backend.state.store import StateStore
from backend.tools.registry import ToolRegistry
from backend.verification.dependencies import dependency_expectation
from backend.verification.observations import VerificationReason, select_readback
from backend.verification.runtime import RuntimeVerifier

from .impact import ArtifactChange, ChangeKind, ImpactReport, analyze_impact


@dataclass(frozen=True, slots=True)
class ObservedDelta:
    change: ArtifactChange
    prior_version: str | None
    current_version: str | None
    evidence_ids: tuple[str, ...]
    observation_reason: VerificationReason


@dataclass(frozen=True, slots=True)
class TaskAssessment:
    task_id: str
    execution_status: ExecutionStatus
    assessment: ValidityAssessment

    @property
    def reusable(self) -> bool:
        return self.execution_status is ExecutionStatus.COMPLETED and self.assessment.validity is ValidityStatus.VALID


@dataclass(frozen=True, slots=True)
class ValidityReport:
    workflow_id: str
    tasks: tuple[TaskAssessment, ...]
    deltas: tuple[ObservedDelta, ...]
    impact: ImpactReport

    @property
    def completed_count(self) -> int:
        return sum(task.execution_status is ExecutionStatus.COMPLETED for task in self.tasks)

    @property
    def retained_completed_task_ids(self) -> tuple[str, ...]:
        return tuple(task.task_id for task in self.tasks if task.reusable)


def _delta(
    basis: DependencyBasis, before: Evidence, attempts: tuple[AttemptRecord, ...], as_of: datetime,
) -> ObservedDelta | None:
    observed, reason = select_readback(attempts, app=basis.app, object_id=basis.object_id, as_of=as_of)
    current = observed.evidence if observed is not None else None
    old_identity = before.observed_identity
    new_identity = current.observed_identity if current is not None else None
    fields = None
    if reason is not VerificationReason.VERIFIED or current is None:
        kind = ChangeKind.UNKNOWN
    elif current.presence is ArtifactPresence.MISSING:
        if before.presence is ArtifactPresence.MISSING:
            return None
        kind = ChangeKind.MISSING
    elif current.presence != before.presence or new_identity != old_identity:
        kind = ChangeKind.CHANGED
        if before.presence is ArtifactPresence.PRESENT:
            names = before.observed_values.keys() | current.observed_values.keys()
            fields = tuple(
                name for name in sorted(names)
                if name not in before.observed_values or name not in current.observed_values
                or fingerprint(before.observed_values[name]) != fingerprint(current.observed_values[name])
            )
    else:
        return None
    return ObservedDelta(
        ArtifactChange(
            artifact_id=basis.reference.artifact_id, producer_task_id=basis.producer_task_id,
            kind=kind, changed_fields=fields,
        ),
        old_identity.version if old_identity is not None else None,
        new_identity.version if new_identity is not None else None,
        tuple(dict.fromkeys((before.id, current.id) if current is not None else (before.id,))),
        reason,
    )


def _expected_scopes(graph: DependencyGraph, task: Task) -> set[tuple[ArtifactReference, str | None, tuple[str, ...]]]:
    scopes = {(ref, None, ()) for ref in graph.external_inputs(task.id)}
    scopes.update(
        (contract.reference, contract.producer_task_id, (contract.condition,) if contract.condition else ())
        for contract in graph.incoming_contracts(task.id)
    )
    if len(task.inputs) == 1:
        scopes.update((task.inputs[0], None, (predicate,)) for predicate in task.preconditions)
    return scopes


class ValidityAnalyzer:
    def __init__(
        self, store: StateStore, verifier: RuntimeVerifier, *, registry: ToolRegistry | None = None,
        field_scoped_validity: bool = True,
    ) -> None:
        self._store = store
        self._verifier = verifier
        self._registry = registry
        self._field_scoped_validity = field_scoped_validity

    def assess(self, workflow_id: str, *, as_of: datetime, persist: bool = True) -> ValidityReport:
        if as_of.utcoffset() is None:
            raise ValueError("validity assessment requires a timezone-aware time")
        snapshot = self._store.load_workflow(workflow_id)
        graph = DependencyGraph.from_workflow(snapshot)
        tasks = {task.id: task for task in snapshot.tasks}
        order = tuple(task_id for task_id in graph.topological_order() if not task_id.startswith("__probe-"))
        attempts = self._store.attempt_history(workflow_id)
        evidence = {item.id: item for item in self._store.evidence_history(workflow_id)}
        deltas = self._collect_deltas(snapshot, attempts, evidence, as_of)
        impacts = [analyze_impact(graph, item.change, registry=self._registry) for item in deltas]
        direct = {task_id for impact in impacts for task_id in impact.directly_affected}
        uncertain = {task_id for impact in impacts for task_id in impact.uncertain} - direct
        potential = {task_id for impact in impacts for task_id in impact.potentially_affected} - direct - uncertain
        assessments = {}
        for task_id in order:
            task = tasks[task_id]
            history = tuple(item for item in attempts if item.request.operation.task_id == task_id)
            parents_valid = all(assessments[parent].validity is ValidityStatus.VALID for parent in graph.parents(task_id))
            assessments[task_id] = self._assess_task(
                snapshot, graph, task, history, evidence, parents_valid, as_of, len(attempts),
            )
        if persist:
            self._store.record_validity_assessments(snapshot, assessments)
        return ValidityReport(
            workflow_id, tuple(TaskAssessment(task_id, tasks[task_id].status, assessments[task_id]) for task_id in order),
            deltas, ImpactReport(
                directly_affected=tuple(task_id for task_id in order if task_id in direct),
                uncertain=tuple(task_id for task_id in order if task_id in uncertain),
                potentially_affected=tuple(task_id for task_id in order if task_id in potential),
            ),
        )

    def _assess_task(
        self, workflow: Workflow, graph: DependencyGraph, task: Task, history: tuple[AttemptRecord, ...],
        evidence: dict[str, Evidence], parents_valid: bool, as_of: datetime, calls: int,
    ) -> ValidityAssessment:
        has_budget = calls < workflow.budget.max_tool_calls
        inspected: set[str] = set()
        problems: list[tuple[ValidityStatus, str]] = []

        def record(validity: ValidityStatus, reason: str) -> None:
            if validity is not ValidityStatus.VALID:
                problems.append((validity, reason))

        attempt = selected_task_attempt(task, history)
        if attempt is None and task.active_recovery_operation is not None:
            record(ValidityStatus.UNCERTAIN, "recovery_dispatch_pending")
        elif not history:
            record(ValidityStatus.UNCERTAIN, "not_dispatched")
        elif attempt is None:
            record(ValidityStatus.UNCERTAIN, "unexpected_attempt_history")
        else:
            outcome = attempt.outcome
            if outcome is not None:
                inspected.update(item.id for item in outcome.observations)
            if attempt.verification is not None:
                inspected.update(attempt.verification.evidence_ids)
            effect = attempt.verification.status if attempt.verification is not None else None
            if effect is EffectVerification.NOT_APPLIED or (
                outcome is not None and outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE
            ):
                record(ValidityStatus.INVALID, "effect_confirmed_not_applied")
            elif effect is not EffectVerification.APPLIED and (
                outcome is None or outcome.status is ToolOutcomeStatus.UNKNOWN
            ):
                record(ValidityStatus.UNCERTAIN, "ambiguous_dispatch")
            else:
                expected = _expected_scopes(graph, task)
                actual = {(basis.reference, basis.producer_task_id, basis.predicates) for basis in task.input_basis or ()}
                if actual != expected:
                    record(ValidityStatus.UNCERTAIN, "missing_execution_input_basis")
                for basis in task.input_basis or ():
                    historic = evidence.get(basis.evidence_id)
                    expectation = dependency_expectation(basis, historic)
                    if expectation is None:
                        record(ValidityStatus.UNCERTAIN, "missing_execution_input_basis")
                        continue
                    if not self._field_scoped_validity and basis.reference.fields and historic is not None:
                        identity = historic.observed_identity
                        if identity is None or not (identity.version or identity.fingerprint):
                            record(ValidityStatus.UNCERTAIN, "missing_whole_artifact_identity")
                            continue
                        expectation = expectation.model_copy(update={
                            "expected_version": identity.version, "expected_fingerprint": identity.fingerprint,
                        })
                    inspected.add(basis.evidence_id)
                    finding = self._verifier.verify_artifact(self._store, workflow.id, expectation, as_of=as_of)
                    inspected.update(finding.evidence_ids)
                    record(finding.validity, f"input:{basis.reference.artifact_id}:{finding.reason.value}")
                finding = self._verifier.verify_postconditions(self._store, attempt.request.operation, as_of=as_of)
                inspected.update(finding.evidence_ids)
                record(finding.validity, f"postconditions:{finding.reason.value}")

        if not parents_valid:
            record(ValidityStatus.UNCERTAIN, "upstream_revalidation_required")
        if not problems:
            validity = ValidityStatus.VALID
        elif any(status is ValidityStatus.INVALID for status, _ in problems):
            validity = ValidityStatus.INVALID
        else:
            validity = ValidityStatus.UNCERTAIN

        if validity is ValidityStatus.VALID and task.status is ExecutionStatus.COMPLETED:
            options = (RecoveryStrategy.CONTINUE,)
        else:
            options = (RecoveryStrategy.HUMAN_INTERVENTION,)
            if has_budget:
                options = (RecoveryStrategy.PROBE, *options)
            if (
                has_budget and validity is ValidityStatus.INVALID and parents_valid
                and task.risk is RiskClassification.READ_ONLY
            ):
                options = (RecoveryStrategy.SELECTIVE_REEXECUTION, *options)
        return ValidityAssessment(
            assessed_at=as_of, validity=validity,
            reasons=tuple(dict.fromkeys(reason for _, reason in problems)) or ("inputs_and_postconditions_verified",),
            evidence_ids=tuple(sorted(inspected)), permissible_actions=options,
        )

    @staticmethod
    def _collect_deltas(
        workflow: Workflow, attempts: tuple[AttemptRecord, ...], evidence: dict[str, Evidence], as_of: datetime,
    ) -> tuple[ObservedDelta, ...]:
        deltas = []
        seen = set()
        for task in workflow.tasks:
            bases = list(task.input_basis or ())
            output = evidence.get(task.output_evidence_id)
            if output is not None and output.observed_identity is not None:
                identity = output.observed_identity
                bases.append(DependencyBasis(
                    reference=output.artifact, object_id=identity.object_id, app=identity.app,
                    producer_task_id=task.id, evidence_id=output.id,
                ))
            for basis in bases:
                key = (basis.reference.artifact_id, basis.producer_task_id, basis.evidence_id)
                before = evidence.get(basis.evidence_id)
                if before is None or before.observed_identity is None or key in seen:
                    continue
                seen.add(key)
                delta = _delta(basis, before, attempts, as_of)
                if delta is not None:
                    deltas.append(delta)
        return tuple(deltas)
