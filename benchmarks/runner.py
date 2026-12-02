"""Isolated experiment runner. Driver callbacks receive only the runtime surface."""

import csv
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp

from pydantic import Field

from backend.agent.execution import WorkflowExecutor
from backend.agent.plans import ValidatedPlan
from backend.environments.simulated.runtime import AdapterResult, EffectRecord, FaultKind, SimulatorHarness, SimulatorRuntime
from backend.environments.simulated.world import fingerprint, provider_id
from backend.state.schemas import DispatchRole, ExecutionSetup, Identifier, OperationIdentity, RecoveryStrategy, Schema
from backend.state.store import StateStore
from backend.verification.runtime import RuntimeVerifier, authorize_simulated_effect

from .evaluator import Boundary, EvidenceSample, RunMetrics, evaluate, score_evidence
from .scenarios import CheckpointName, FaultSchedule, FaultType, Phase, Scenario


@dataclass(frozen=True, slots=True)
class AgentContext:
    workflow_id: str
    executor: WorkflowExecutor
    runtime: SimulatorRuntime
    store: StateStore
    verifier: RuntimeVerifier


@dataclass(frozen=True, slots=True)
class Driver:
    name: str
    execute: Callable[[AgentContext], object]
    recover: Callable[[AgentContext], object] | None = None


class FaultEvent(Schema):
    fault_id: Identifier
    kind: FaultType
    phase: Phase
    checkpoint: CheckpointName | None = None
    operation: OperationIdentity | None = None
    applied: bool
    reason: str | None = None


class ExperimentResult(Schema):
    scenario_id: Identifier
    configuration_sha256: Identifier
    driver: Identifier
    seed: int
    metrics: RunMetrics
    faults: tuple[FaultEvent, ...]
    unfired_fault_ids: tuple[str, ...]
    effects: tuple[EffectRecord, ...]
    evidence: tuple[EvidenceSample, ...]
    standard_probes_attempted: int = Field(ge=0)
    standard_probes_configured: int = Field(ge=0)


def comparability_issues(left: ExperimentResult, right: ExperimentResult) -> tuple[str, ...]:
    issues = []
    if left.configuration_sha256 != right.configuration_sha256:
        issues.append("configuration_mismatch")
    if tuple(item.fault_id for item in left.faults if item.applied) != tuple(
        item.fault_id for item in right.faults if item.applied
    ):
        issues.append("fired_fault_mismatch")
    if left.standard_probes_attempted != right.standard_probes_attempted:
        issues.append("standardized_probe_count_mismatch")
    return tuple(issues)


class _RunObserver:
    def __init__(self, scenario: Scenario, store: StateStore, workflow_id: str, directory: Path) -> None:
        self.store = store
        self.workflow_id = workflow_id
        self.schedule = FaultSchedule(scenario)
        self.events: list[FaultEvent] = []
        self.evidence: list[EvidenceSample] = []
        self.disruption: Boundary | None = None
        self.harness = SimulatorHarness(directory, seed=scenario.seed, action_hook=self.on_action)

    def boundary(self) -> Boundary:
        return Boundary(self.harness.evaluator_snapshot(), self.store.attempt_history(self.workflow_id))

    def dispatch(
        self, phase: Phase, *, operation: OperationIdentity | None = None,
        tool: str | None = None, checkpoint: CheckpointName | None = None,
    ) -> None:
        due = self.schedule.due(phase, operation=operation, tool=tool, checkpoint=checkpoint)
        if sum(not item.kind.is_external for item in due) > 1:
            raise RuntimeError("multiple transport faults matched the same action")
        for fault in due:
            snapshot = self.boundary() if self.disruption is None else None
            applied = True
            reason = None
            try:
                if fault.kind is FaultType.MODIFY:
                    self.harness.modify_artifact(fault.artifact_id, fault.fields)
                elif fault.kind is FaultType.DELETE:
                    self.harness.delete_artifact(fault.artifact_id)
                else:
                    assert operation is not None
                    self.harness.inject_fault(operation, FaultKind(fault.kind.value))
            except KeyError:
                applied, reason = False, "artifact_missing_at_trigger"
            except ValueError as error:
                raise RuntimeError(f"fault {fault.id} does not match simulator capabilities") from error
            if applied and self.disruption is None:
                self.disruption = snapshot
            self.events.append(FaultEvent(
                fault_id=fault.id, kind=fault.kind, phase=phase, checkpoint=checkpoint,
                operation=operation, applied=applied, reason=reason,
            ))

    def on_action(self, operation: OperationIdentity, tool: str, result: AdapterResult | None) -> None:
        phase = Phase.BEFORE_ACTION if result is None else Phase.AFTER_ACTION
        self.dispatch(phase, operation=operation, tool=tool)
        if result is not None and result.outcome.observations:
            truth = self.harness.evaluator_snapshot()
            self.evidence.extend(score_evidence(truth, tool, item) for item in result.outcome.observations)

    def checkpoint(self, name: CheckpointName) -> None:
        self.dispatch(Phase.CHECKPOINT, checkpoint=name)


def run_experiment(
    directory: Path, scenario: Scenario, plan: ValidatedPlan, setup: ExecutionSetup,
    driver: Driver, *, grants: frozenset[str],
    approved_irreversible_tasks: frozenset[str] = frozenset(),
) -> ExperimentResult:
    task_ids = {item.id for item in plan.workflow.tasks}
    if not approved_irreversible_tasks <= task_ids:
        raise ValueError("approval names an unknown planned task")
    approvals = {
        task.id: (task.tool, task.arguments)
        for task in plan.workflow.tasks if task.id in approved_irreversible_tasks
    }
    if any(item.task_id not in task_ids for item in scenario.tasks):
        raise ValueError("scenario criterion names an unknown planned task")
    if any(item.path is not None and provider_id("files", item.path) != item.object_id
           for item in scenario.verification_probes):
        raise ValueError("file probe object identity does not match its path")
    root = Path(mkdtemp(prefix="ppae-experiment-", dir=directory))
    store = StateStore(root / "runtime.sqlite", effect_verifier=authorize_simulated_effect)
    workflow_id = plan.workflow.id
    observer = _RunObserver(scenario, store, workflow_id, root)
    verifier = RuntimeVerifier()
    runtime = observer.harness.runtime(store, grants=grants)
    executor = WorkflowExecutor(
        store, runtime, verifier,
        approve_irreversible=lambda task, args: approvals.get(task.id) == (task.tool, args),
    )
    executor.submit(plan, setup=setup)
    context = AgentContext(workflow_id, executor, runtime, store, verifier)

    observer.checkpoint(CheckpointName.BEFORE_EXECUTION)
    driver.execute(context)
    observer.checkpoint(CheckpointName.AFTER_EXECUTION)
    observer.checkpoint(CheckpointName.BEFORE_RECOVERY)
    probes_attempted = 0
    for index, probe in enumerate(scenario.verification_probes, start=1):
        if len(store.attempt_history(workflow_id)) >= plan.workflow.budget.max_tool_calls:
            break
        tool = f"{probe.app}.read"
        runtime.require_capability(tool)
        operation = OperationIdentity(
            workflow_id=workflow_id, task_id=f"__probe-{probe.app}",
            logical_operation_id=f"benchmark-probe:{index}", attempt=1,
        )
        args = {"path": probe.path} if probe.path is not None else {"object_id": probe.object_id}
        runtime.execute(runtime.prepare_intent(operation, tool, args, role=DispatchRole.STANDARD_PROBE))
        probes_attempted += 1
    before_recovery = observer.harness.evaluator_snapshot() if observer.disruption is not None else None
    if driver.recover is not None:
        driver.recover(context)
    observer.checkpoint(CheckpointName.AFTER_RECOVERY)

    final = observer.boundary()
    effects = observer.harness.evaluator_effects()
    evidence = tuple(observer.evidence)
    interventions = sum(
        item.decision.strategy is RecoveryStrategy.HUMAN_INTERVENTION
        for item in store.decision_history(workflow_id)
    )
    metrics = evaluate(
        scenario, final=final, at_disruption=observer.disruption, before_recovery=before_recovery,
        effects=effects, evidence=evidence, interventions=interventions,
    )
    digest = fingerprint({
        "scenario": scenario.model_dump(mode="json"), "workflow": plan.workflow.model_dump(mode="json"),
        "setup": setup.model_dump(mode="json"), "grants": sorted(grants),
        "approved_irreversible_tasks": sorted(approved_irreversible_tasks),
    })
    triggered = {item.fault_id for item in observer.events if item.applied}
    return ExperimentResult(
        scenario_id=scenario.id, configuration_sha256=digest, driver=driver.name, seed=scenario.seed,
        metrics=metrics, faults=tuple(observer.events),
        unfired_fault_ids=tuple(item.id for item in scenario.faults if item.id not in triggered),
        effects=effects, evidence=evidence,
        standard_probes_attempted=probes_attempted, standard_probes_configured=len(scenario.verification_probes),
    )


def write_results(results: tuple[ExperimentResult, ...], *, json_path: Path, csv_path: Path) -> None:
    json_path.write_text(json.dumps([row.model_dump(mode="json") for row in results], indent=2) + "\n",
                         encoding="utf-8")
    fieldnames = ["scenario_id", "configuration_sha256", "driver", "seed", *RunMetrics.model_fields]
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames)
        writer.writeheader()
        for row in results:
            writer.writerow({
                "scenario_id": row.scenario_id, "configuration_sha256": row.configuration_sha256,
                "driver": row.driver, "seed": row.seed, **row.metrics.model_dump(),
            })
