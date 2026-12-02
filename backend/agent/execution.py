"""Deterministic, sequential orchestration of validated simulator workflows."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import JsonValue, ValidationError

from backend.agent.dependencies import CurrentInputStates, DependencyGraph
from backend.agent.plans import ValidatedPlan
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import SimulatorRuntime
from backend.environments.simulated.world import provider_id
from backend.state.records import AttemptRecord, EffectVerification, confirmed_no_effect, selected_task_attempt
from backend.state.schemas import (
    ArtifactLocator, ArtifactPresence, ArtifactReference, DependencyBasis, DispatchRole, Evidence, ExecutionSetup,
    ExecutionStatus,
    OperationIdentity, RecoveryStrategy, ReversibilityClassification, RiskClassification,
    Task, ToolOutcomeStatus, ToolRequest,
    ValidityStatus, Workflow,
)
from backend.state.store import StateStore
from backend.verification.checks import ArtifactCheck, VerificationFinding
from backend.verification.dependencies import dependency_expectation
from backend.verification.runtime import RuntimeVerifier

_PROBE_PREFIX = "__probe-"
_APPS = ("drive", "sheets", "calendar", "gmail", "files", "python")
Approval = Callable[[Task, dict[str, JsonValue]], bool]


@dataclass(frozen=True, slots=True)
class ExecutionEvent:
    task_id: str
    phase: str
    code: str
    tool: str | None = None
    call_count: int = 0


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    workflow_id: str
    tasks: tuple[Task, ...]
    events: tuple[ExecutionEvent, ...]
    tool_calls: int

    @property
    def completed(self) -> bool:
        return all(task.status is ExecutionStatus.COMPLETED and task.validity is ValidityStatus.VALID
                   for task in self.tasks)


@dataclass(frozen=True, slots=True)
class _Fact:
    locator: ArtifactLocator
    evidence: Evidence


class _Blocked(ValueError):
    """A controlled scheduling or dispatch refusal with a safe event code."""


def _now() -> datetime:
    return datetime.now(UTC)


def _output_location(tool: str, arguments: dict[str, JsonValue]) -> ArtifactLocator:
    app, action = tool.split(".", 1)
    if action in {"create", "draft"}:
        return ArtifactLocator(app=app, object_id=provider_id(app, arguments["creation_key"]))
    if tool == "python.summarize":
        return ArtifactLocator(app="python", object_id=provider_id("python", f"summary:{arguments['report_id']}"))
    if tool in {"files.read", "files.write"}:
        path = arguments["path"]
        return ArtifactLocator(app="files", object_id=provider_id("files", path), path=path)
    object_id = arguments.get("object_id")
    if isinstance(object_id, str) and app in _APPS:
        return ArtifactLocator(app=app, object_id=object_id)
    raise _Blocked("unsupported_output")


def recovery_locations(task: Task, attempt: AttemptRecord | None) -> tuple[ArtifactLocator, ...]:
    output = None
    if attempt is not None:
        try:
            output = _output_location(attempt.request.tool, attempt.request.arguments)
        except _Blocked:
            pass
    if attempt is not None and (attempt.outcome is None or attempt.outcome.status is ToolOutcomeStatus.UNKNOWN):
        return (output,) if output is not None else ()
    locations = [
        ArtifactLocator(app=basis.app, object_id=basis.object_id)
        for basis in task.input_basis or () if basis.app != "files"
    ]
    if output is not None:
        locations.append(output)
    return tuple(dict.fromkeys(locations))


class WorkflowExecutor:
    def __init__(
        self, store: StateStore, runtime: SimulatorRuntime, verifier: RuntimeVerifier, *,
        approve_irreversible: Approval | None = None,
    ) -> None:
        self._store = store
        self._runtime = runtime
        self._verifier = verifier
        self._approve_irreversible = approve_irreversible
        self._registry = simulator_registry()

    def submit(self, plan: ValidatedPlan, *, setup: ExecutionSetup | None = None) -> str:
        workflow = Workflow.model_validate(plan.workflow.model_dump())
        graph = DependencyGraph.from_workflow(workflow)
        setup = setup or ExecutionSetup()
        if plan.workflow.execution_setup is not None:
            raise ValueError("execution configuration must come from application wiring")
        for task in workflow.tasks:
            if (
                task.id.startswith(_PROBE_PREFIX) or task.status is not ExecutionStatus.PENDING
                or task.validity is not ValidityStatus.UNCERTAIN
                or task.input_basis is not None or task.output_evidence_id is not None
                or task.validity_assessment is not None
                or task.active_recovery_operation is not None
            ):
                raise ValueError("execution requires a fresh validated workflow")
        external = {item.object_id: item for item in setup.external_artifacts}
        if len(external) != len(setup.external_artifacts):
            raise ValueError("duplicate external artifact locator")
        for artifact in external.values():
            if artifact.app not in _APPS or (artifact.app == "files") != (artifact.path is not None):
                raise ValueError("invalid external artifact locator")
            if artifact.path is not None and provider_id("files", artifact.path) != artifact.object_id:
                raise ValueError("file locator does not match its path")
        for task in workflow.tasks:
            if any(ref.artifact_id not in external for ref in graph.external_inputs(task.id)):
                raise ValueError("external inputs require trusted artifact locators")
        tasks = {task.id: task for task in workflow.tasks}
        bound: set[tuple[str, str]] = set()
        for binding in setup.argument_bindings:
            task = tasks.get(binding.task_id)
            key = (binding.task_id, binding.argument)
            if (
                task is None or key in bound or binding.reference not in task.inputs
                or (binding.reference.fields and binding.field not in binding.reference.fields)
                or binding.argument not in self._registry.resolve(task.tool).argument_schema.model_fields
            ):
                raise ValueError("argument binding requires a unique target and an in-scope declared input")
            bound.add(key)
        probes = []
        for app in _APPS:
            spec = self._registry.resolve(f"{app}.read")
            probes.append(Task(
                id=_PROBE_PREFIX + app, objective="Independent runtime observation", tool=spec.name,
                risk=spec.risk, reversibility=spec.reversibility,
            ))
        snapshot = Workflow.model_validate(workflow.model_dump() | {
            "tasks": (*workflow.tasks, *probes), "execution_setup": setup,
        })
        self._store.create_workflow(snapshot)
        return workflow.id

    def run(self, workflow_id: str, *, recovery_phase: bool = False) -> ExecutionResult:
        snapshot = self._store.load_workflow(workflow_id)
        if snapshot.execution_setup is None:
            raise ValueError("workflow was not submitted to the executor")
        run = _Run(self, snapshot)
        run.in_recovery = recovery_phase
        return run.execute()

    def permits(self, *tools: str) -> bool:
        try:
            for tool in tools:
                self._runtime.require_capability(tool)
        except (PermissionError, ValueError):
            return False
        return True

    def recover_step(self, workflow_id: str, task_id: str, decision_sequence: int) -> ExecutionResult:
        snapshot = self._store.load_workflow(workflow_id)
        if snapshot.execution_setup is None:
            raise ValueError("workflow was not submitted to the executor")
        history = self._store.decision_history(workflow_id)
        decision = history[-1].decision if history and history[-1].sequence == decision_sequence else None
        if decision is None or decision.task_ids != (task_id,) or decision.state_signature is None:
            raise ValueError("recovery requires a persisted single-task decision")
        run = _Run(self, snapshot)
        run.in_recovery = True
        task = run.tasks.get(task_id)
        if task is None or task_id not in run.order:
            raise ValueError("recovery target must be a planned task")
        prior = tuple(item for item in run.attempts if item.request.operation.task_id == task_id)
        attempt = selected_task_attempt(task, prior)
        supporting = (attempt.request.operation,) if attempt is not None else ()
        if supporting != decision.supporting_operations:
            raise ValueError("recovery decision no longer matches the active attempt")
        run.recover(task_id, decision.strategy, decision_sequence)
        return run.result()


class _Run:
    def __init__(self, executor: WorkflowExecutor, workflow: Workflow) -> None:
        self._executor = executor
        self.in_recovery = False
        self.store = executor._store
        self.runtime = executor._runtime
        self.verifier = executor._verifier
        self.registry = executor._registry
        self.workflow = workflow
        self.graph = DependencyGraph.from_workflow(workflow)
        self.tasks = {task.id: task for task in workflow.tasks}
        self.order = tuple(task for task in self.graph.topological_order() if not task.startswith(_PROBE_PREFIX))
        self.attempts = self.store.attempt_history(workflow.id)
        self.calls = len(self.attempts)
        intents = self.store.intent_history(workflow.id)
        self.intents = {item.request.operation.logical_operation_id: item.request for item in intents}
        self.probe_sequence = len(intents)
        self.events: list[ExecutionEvent] = []
        self.facts: dict[str, _Fact] = {}
        setup = workflow.execution_setup
        assert setup is not None
        self.external = {item.object_id: item for item in setup.external_artifacts}
        self.bindings = setup.argument_bindings

    def _event(self, task: str, phase: str, code: str, tool: str | None = None) -> None:
        self.events.append(ExecutionEvent(task, phase, code, tool, self.calls))

    def _status(
        self, task_id: str, status: ExecutionStatus, validity: ValidityStatus, code: str,
    ) -> None:
        self.tasks[task_id] = self.store.set_task_state(self.workflow.id, task_id, status, validity)
        self._event(task_id, status.value, code)

    def _dispatch(
        self, task_id: str, operation_id: str, tool: str, arguments: dict[str, JsonValue], owner: str,
        *, identity: OperationIdentity | None = None,
    ) -> AttemptRecord:
        if self.calls >= self.workflow.budget.max_tool_calls:
            raise _Blocked("tool_call_budget_exhausted")
        identity = identity or OperationIdentity(
            workflow_id=self.workflow.id, task_id=task_id, logical_operation_id=operation_id, attempt=1,
            idempotency_key=operation_id,
        )
        previous = self.intents.get(operation_id)
        first = identity.model_copy(update={"attempt": 1})
        if previous is None:
            if identity.attempt != 1:
                raise _Blocked("missing_retry_intent")
            if task_id != owner:
                role = DispatchRole.RECOVERY_PROBE if self.in_recovery else DispatchRole.VERIFICATION
            else:
                role = DispatchRole.RECOVERY_ACTION if self.in_recovery else DispatchRole.PRIMARY
            request = self.runtime.prepare_intent(first, tool, arguments, role=role)
            self.intents[operation_id] = request
        elif (previous.operation, previous.tool, previous.arguments) == (first, tool, arguments):
            request = previous.model_copy(update={"operation": identity})
        else:
            raise _Blocked("durable_intent_mismatch")
        self.runtime.execute(request)
        self.attempts = self.store.attempt_history(self.workflow.id)
        self.calls = len(self.attempts)
        attempt = next(item for item in self.attempts if item.request.operation == identity)
        self._event(owner, "dispatch", "probe" if task_id != owner else "action", tool)
        self._event(owner, "outcome", attempt.outcome.status.value, tool)
        return attempt

    def _probe(self, owner: str, location: ArtifactLocator) -> None:
        self.probe_sequence += 1
        arguments = {"path": location.path} if location.path is not None else {"object_id": location.object_id}
        self._dispatch(
            _PROBE_PREFIX + location.app, f"probe:{self.probe_sequence}", f"{location.app}.read", arguments, owner,
        )

    def _evidence(self, finding: VerificationFinding) -> Evidence:
        by_id = {entry.id: entry for entry in self.store.evidence_history(self.workflow.id)}
        if finding.validity is not ValidityStatus.VALID or len(finding.evidence_ids) != 1:
            raise _Blocked(finding.reason.value)
        evidence = by_id.get(finding.evidence_ids[0])
        if evidence is None or evidence.fresh_until is None or evidence.fresh_until <= _now():
            raise _Blocked("expired_evidence")
        return evidence

    def _verify(self, task: Task, attempt: AttemptRecord) -> None:
        outcome = attempt.outcome
        verified = attempt.verification
        if outcome is not None and outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE:
            self._status(task.id, ExecutionStatus.FAILED, ValidityStatus.UNCERTAIN, "confirmed_failure")
            return
        if (outcome is None or outcome.status is ToolOutcomeStatus.UNKNOWN) and (
            verified is None or verified.status is not EffectVerification.APPLIED
        ):
            raise _Blocked("unresolved_or_incomplete_dispatch")
        location = _output_location(attempt.request.tool, attempt.request.arguments)
        if attempt.request.tool == "python.summarize":
            source = ArtifactLocator(app="drive", object_id=attempt.request.arguments["report_id"])
            self._probe(task.id, source)
        self._status(task.id, ExecutionStatus.VERIFYING, ValidityStatus.UNCERTAIN, "independent_readback")
        self._probe(task.id, location)
        finding = self.verifier.verify_postconditions(self.store, attempt.request.operation, as_of=_now())
        if finding.validity is not ValidityStatus.VALID:
            self._status(task.id, ExecutionStatus.BLOCKED, finding.validity, finding.reason.value)
            return
        evidence = self._evidence(finding)
        if evidence.presence is ArtifactPresence.PRESENT:
            self.facts[task.id] = _Fact(location, evidence)
        self.tasks[task.id] = self.store.complete_task(
            self.workflow.id, task.id, task.output_evidence_id or evidence.id,
        )
        self._event(task.id, ExecutionStatus.COMPLETED.value, "postconditions_verified")

    def _input_arguments(self, task: Task) -> tuple[dict[str, JsonValue], tuple[DependencyBasis, ...]]:
        contract_checks = {}
        input_checks = {}
        precondition_checks = {}
        artifacts: dict[str, _Fact] = {}
        observed: set[ArtifactLocator] = set()
        input_basis = []

        def check(
            reference: ArtifactReference, location: ArtifactLocator, *,
            baseline: Evidence | None = None, producer: str | None = None, predicates: tuple[str, ...] = (),
        ) -> VerificationFinding:
            if location not in observed:
                self._probe(task.id, location)
                observed.add(location)
            values = {}
            revision = digest = None
            if baseline is not None:
                if any(field not in baseline.observed_values for field in reference.fields):
                    raise _Blocked("unverified_producer_fields")
                values = {field: baseline.observed_values[field] for field in reference.fields}
                if not reference.fields:
                    if baseline.observed_identity is None:
                        raise _Blocked("unverified_producer_revision")
                    revision = baseline.observed_identity.version
                    digest = baseline.observed_identity.fingerprint
            expectation = ArtifactCheck(
                reference=reference, app=location.app, object_id=location.object_id, producer_task_id=producer,
                expected_version=revision, expected_fingerprint=digest, expected_values=values, predicates=predicates,
            )
            finding = self.verifier.verify_artifact(self.store, self.workflow.id, expectation, as_of=_now())
            evidence = self._evidence(finding)
            artifacts[reference.artifact_id] = _Fact(location, evidence)
            input_basis.append(DependencyBasis(
                reference=reference, app=location.app, object_id=location.object_id,
                producer_task_id=producer, predicates=predicates, evidence_id=evidence.id,
            ))
            return finding

        if any(parent not in self.facts for parent in self.graph.parents(task.id)):
            raise _Blocked("dependency_not_verified")
        for contract in self.graph.incoming_contracts(task.id):
            fact = self.facts[contract.producer_task_id]
            result = check(
                contract.reference, fact.locator, baseline=fact.evidence, producer=contract.producer_task_id,
                predicates=(contract.condition,) if contract.condition is not None else (),
            )
            contract_checks[contract] = result.as_input()
        for ref in self.graph.external_inputs(task.id):
            result = check(ref, self.external[ref.artifact_id])
            input_checks[task.id, ref] = result.as_input()
        if task.preconditions:
            if len(task.inputs) != 1:
                raise _Blocked("unsupported_precondition_scope")
            ref = task.inputs[0]
            for predicate in task.preconditions:
                result = check(ref, artifacts[ref.artifact_id].locator, predicates=(predicate,))
                precondition_checks[task.id, predicate] = result.as_input()

        state = CurrentInputStates(
            contracts={key: value.state for key, value in contract_checks.items()},
            inputs={key: value.state for key, value in input_checks.items()},
            preconditions={key: value.state for key, value in precondition_checks.items()},
        )
        if task.id not in self.graph.ready_tasks(
            self.tasks, contract_checks=contract_checks, input_checks=input_checks,
            precondition_checks=precondition_checks, current_states=state, as_of=_now(),
        ):
            raise _Blocked("dependency_not_verified")
        arguments = deepcopy(task.arguments)
        for binding in self.bindings:
            if binding.task_id == task.id:
                fields = artifacts[binding.reference.artifact_id].evidence.observed_values
                if binding.field not in fields:
                    raise _Blocked("binding_field_unavailable")
                arguments[binding.argument] = deepcopy(fields[binding.field])
        spec = self.registry.resolve(task.tool)
        normalized = self.registry.validate_arguments(task.tool, arguments).model_dump(mode="json")
        for argument in spec.artifact_arguments:
            value = normalized.get(argument)
            references = value if isinstance(value, list) else ([] if value is None else [value])
            if any(not isinstance(item, str) or item not in artifacts for item in references):
                raise _Blocked("artifact_argument_not_verified")
        return normalized, tuple(input_basis)

    def _check_prior_basis(self, task: Task, current: tuple[DependencyBasis, ...]) -> None:
        historic = task.input_basis or ()
        old_scopes = {(item.reference, item.producer_task_id, item.predicates) for item in historic}
        current_scopes = {(item.reference, item.producer_task_id, item.predicates) for item in current}
        if old_scopes != current_scopes:
            raise _Blocked("historical_input_basis_missing")
        if not historic:
            return
        evidence = {item.id: item for item in self.store.evidence_history(self.workflow.id)}
        for basis in historic:
            expectation = dependency_expectation(basis, evidence.get(basis.evidence_id))
            if expectation is None:
                raise _Blocked("historical_input_basis_missing")
            finding = self.verifier.verify_artifact(self.store, self.workflow.id, expectation, as_of=_now())
            if finding.validity is not ValidityStatus.VALID:
                raise _Blocked("historical_input_" + finding.reason.value)

    def _run_task(self, task: Task) -> None:
        prior = tuple(item for item in self.attempts if item.request.operation.task_id == task.id)
        self.tasks[task.id] = task.model_copy(update={"status": ExecutionStatus.PENDING})
        original = selected_task_attempt(task, prior)
        if task.active_recovery_operation is not None and original is None:
            raise _Blocked("recovery_dispatch_pending")
        if prior and original is None:
            raise _Blocked("unexpected_attempt_history")
        if original is not None:
            may_be_complete = (
                original.outcome is not None and original.outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS
            ) or (original.verification is not None and original.verification.status is EffectVerification.APPLIED)
            if may_be_complete:
                arguments, current_basis = self._input_arguments(task)
                self._check_prior_basis(task, current_basis)
                if arguments != original.request.arguments:
                    raise _Blocked("verified_arguments_changed")
            self._verify(task, original)
            return

        args, basis = self._input_arguments(task)
        self._authorize_action(task, args)
        self.tasks[task.id] = self.store.begin_task(self.workflow.id, task.id, basis)
        self._event(task.id, ExecutionStatus.RUNNING.value, "authorized")
        attempt = self._dispatch(task.id, f"exec:{task.id}", task.tool, args, task.id)
        self._verify(task, attempt)

    def _authorize_action(self, task: Task, args: dict[str, JsonValue]) -> None:
        spec = self.registry.resolve(task.tool)
        if (task.risk, task.reversibility) != (spec.risk, spec.reversibility):
            raise _Blocked("untrusted_tool_classification")
        location = _output_location(task.tool, args)
        if len(task.outputs) != 1 or task.outputs[0].artifact_id != location.object_id:
            raise _Blocked("unexpected_output_identity")
        self.runtime.require_capability(task.tool)
        self.runtime.require_capability(f"{location.app}.read")
        if task.tool == "python.summarize":
            self.runtime.require_capability("drive.read")
        verification_calls = 2 if task.tool == "python.summarize" else 1
        if self.calls + 1 + verification_calls > self.workflow.budget.max_tool_calls:
            raise _Blocked("tool_call_budget_exhausted")
        approve = self._executor._approve_irreversible
        if spec.reversibility is ReversibilityClassification.IRREVERSIBLE and (
            approve is None or approve(task, deepcopy(args)) is not True
        ):
            raise _Blocked("irreversible_action_requires_approval")

    def _recover_one(self, task: Task, strategy: RecoveryStrategy, sequence: int) -> None:
        prior = tuple(item for item in self.attempts if item.request.operation.task_id == task.id)
        attempt = selected_task_attempt(task, prior)
        if strategy is RecoveryStrategy.PROBE:
            for location in recovery_locations(task, attempt):
                self._probe(task.id, location)
            if attempt is not None and attempt.request.tool == "gmail.send" and attempt.verification is None:
                finding = self.verifier.reconcile_effect(self.store, attempt.request.operation, as_of=_now())
                if finding is not None:
                    self._event(task.id, "reconciliation", finding.value, task.tool)
            return

        pending = task.active_recovery_operation if attempt is None else None
        if task.reversibility is ReversibilityClassification.IRREVERSIBLE and not (
            strategy is RecoveryStrategy.CONTINUE and attempt is not None
            and attempt.verification is not None and attempt.verification.status is EffectVerification.APPLIED
        ):
            raise _Blocked("irreversible_recovery_dispatch_denied")
        if strategy is RecoveryStrategy.CONTINUE and pending is None:
            self._run_task(task)
            return

        self.tasks[task.id] = task.model_copy(update={"status": ExecutionStatus.PENDING})
        args, basis = self._input_arguments(task)
        self._authorize_action(task, args)
        if strategy is RecoveryStrategy.CONTINUE and pending is not None:
            self._check_prior_basis(task, basis)
            operation = pending
        elif strategy is RecoveryStrategy.SELECTIVE_REEXECUTION and attempt is not None and confirmed_no_effect(attempt):
            prior_operation = attempt.request.operation
            if args != attempt.request.arguments:
                raise _Blocked("retry_arguments_changed")
            operation = prior_operation.model_copy(update={"attempt": prior_operation.attempt + 1})
        elif (
            strategy is RecoveryStrategy.REPAIR and task.tool == "python.summarize"
            or strategy is RecoveryStrategy.SELECTIVE_REEXECUTION and task.risk is RiskClassification.READ_ONLY
        ):
            if (
                attempt is None or attempt.outcome is None
                or attempt.outcome.status is not ToolOutcomeStatus.REPORTED_SUCCESS
                or task.validity is not ValidityStatus.INVALID
            ):
                raise _Blocked("reexecution_not_supported_by_evidence")
            if strategy is RecoveryStrategy.REPAIR:
                outputs = {ref.artifact_id for ref in task.outputs}
                if any(
                    other.id != task.id and other.status is ExecutionStatus.COMPLETED
                    and other.validity is ValidityStatus.VALID
                    and any(ref.artifact_id in outputs for ref in other.outputs)
                    for other in self.tasks.values()
                ):
                    raise _Blocked("repair_overlaps_verified_output")
            logical_id = f"recover:{task.id}:{sequence}"
            operation = OperationIdentity(
                workflow_id=self.workflow.id, task_id=task.id, logical_operation_id=logical_id,
                attempt=1, idempotency_key=logical_id,
            )
        else:
            raise _Blocked("unsupported_recovery_dispatch")

        if pending is None:
            self.tasks[task.id] = self.store.begin_task(
                self.workflow.id, task.id, basis, recovery_operation=operation,
            )
        result = self._dispatch(
            task.id, operation.logical_operation_id, task.tool, args, task.id, identity=operation,
        )
        self._verify(self.tasks[task.id], result)

    def recover(self, task_id: str, strategy: RecoveryStrategy, sequence: int) -> None:
        if task_id not in self.order:
            raise ValueError("recovery target must be a planned task")
        evidence = {item.id: item for item in self.store.evidence_history(self.workflow.id)}
        for parent in self.graph.parents(task_id):
            task = self.tasks[parent]
            if task.status is not ExecutionStatus.COMPLETED or task.validity is not ValidityStatus.VALID:
                continue
            history = tuple(item for item in self.attempts if item.request.operation.task_id == parent)
            prior = selected_task_attempt(task, history)
            if prior is None:
                continue
            finding = self.verifier.verify_postconditions(self.store, prior.request.operation, as_of=_now())
            if finding.validity is not ValidityStatus.VALID or len(finding.evidence_ids) != 1:
                continue
            item = evidence.get(finding.evidence_ids[0])
            if (
                item is not None and item.observed_identity is not None
                and item.presence is ArtifactPresence.PRESENT
            ):
                identity = item.observed_identity
                self.facts[parent] = _Fact(ArtifactLocator(
                    app=identity.app, object_id=identity.object_id,
                    path=item.observed_values.get("path") if identity.app == "files" else None,
                ), item)
        self._checked(task_id, lambda: self._recover_one(self.tasks[task_id], strategy, sequence))

    def _checked(self, task_id: str, action: Callable[[], None]) -> None:
        try:
            action()
        except _Blocked as error:
            self._status(task_id, ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN, str(error))
        except PermissionError:
            self._status(task_id, ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN, "capability_denied")
        except ValidationError:
            self._status(task_id, ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN, "invalid_tool_arguments")
        except KeyError:
            self._status(task_id, ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN, "unsupported_tool")
        except ValueError:
            self._status(task_id, ExecutionStatus.BLOCKED, ValidityStatus.UNCERTAIN, "durable_safety_rejection")

    def execute(self) -> ExecutionResult:
        for task_id in self.order:
            self._checked(task_id, lambda: self._run_task(self.tasks[task_id]))
        return self.result()

    def result(self) -> ExecutionResult:
        return ExecutionResult(
            self.workflow.id, tuple(self.tasks[name] for name in self.order), tuple(self.events), self.calls,
        )
