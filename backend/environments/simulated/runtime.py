"""Simulator runtime adapter and separately held evaluator controls."""

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from tempfile import mkdtemp

from pydantic import JsonValue

from backend.state.schemas import (
    Artifact, ArtifactPresence, ArtifactReference, DispatchRole, Evidence, ObservedArtifactIdentity, OperationIdentity,
    RiskClassification, ToolOutcome, ToolOutcomeStatus, ToolRequest,
)
from backend.state.store import StateStore

from .catalog import CATALOG, AdapterSpec
from .world import SimulatedRejection, _Object, _Observation, _World, fingerprint, provider_id


class FaultKind(StrEnum):
    TRANSIENT = "transient"
    TIMEOUT_BEFORE_COMMIT = "timeout_before_commit"
    TIMEOUT_AFTER_COMMIT = "timeout_after_commit"
    MISSING_OBSERVATION = "missing_observation"
    STALE_OBSERVATION = "stale_observation"


@dataclass(frozen=True, slots=True)
class AdapterResult:
    outcome: ToolOutcome
    artifacts: tuple[Artifact, ...] = ()


@dataclass(frozen=True, slots=True)
class EffectRecord:
    operation: OperationIdentity | None
    tool: str
    target: str | None
    object_id: str | None
    committed: bool
    reported_status: ToolOutcomeStatus | None
    fault: FaultKind | None


def _effect_target(spec: AdapterSpec, args: dict[str, JsonValue]) -> str | None:
    if spec.tool.risk is not RiskClassification.EXTERNAL_EFFECT:
        return None
    if spec.action in {"create", "draft"}:
        object_id = provider_id(spec.app, args["creation_key"])
    else:
        object_id = args["object_id"]
    revision = f"/v{args['expected_version']}" if "expected_version" in args else ""
    return f"sim/{spec.tool.name}/{object_id}{revision}"


class SimulatorRuntime:
    """Agent-facing operations. The harness owns environment setup and fault controls."""

    __slots__ = ("__store", "__backend", "__grants", "__generation")

    def __init__(self, store: StateStore, backend: "SimulatorHarness", grants: frozenset[str]) -> None:
        self.__store = store
        self.__backend = backend
        self.__grants = grants
        self.__generation = backend._generation

    def require_capability(self, tool: str) -> None:
        if self.__backend._generation != self.__generation:
            raise RuntimeError("simulator session was reset")
        spec = CATALOG.get(tool)
        if spec is None:
            raise ValueError("tool is not in the simulator catalog")
        if not spec.tool.required_authorizations <= self.__grants:
            raise PermissionError("simulator tool capability was not granted")

    def _check(
        self, operation: OperationIdentity, tool: str, arguments: dict[str, JsonValue],
    ) -> tuple[AdapterSpec, dict[str, JsonValue]]:
        self.require_capability(tool)
        spec = CATALOG[tool]
        workflow = self.__store.load_workflow(operation.workflow_id)
        task = next((item for item in workflow.tasks if item.id == operation.task_id), None)
        if task is None or (task.tool, task.risk, task.reversibility) != (
            tool, spec.tool.risk, spec.tool.reversibility,
        ):
            raise ValueError("tool and risk must match the durable task")
        # The durable request is a JSON record, so schema validation uses strict JSON semantics.
        payload = json.dumps(arguments, allow_nan=False)
        if len(payload) > 128 * 1024:
            raise ValueError("simulator arguments exceed the size limit")
        validated = spec.tool.argument_schema.model_validate_json(payload, strict=True)
        return spec, validated.model_dump(mode="json")

    def prepare_intent(
        self, operation: OperationIdentity, tool: str, arguments: dict[str, JsonValue],
        *, role: DispatchRole = DispatchRole.PRIMARY,
    ) -> ToolRequest:
        spec, args = self._check(operation, tool, arguments)
        request = ToolRequest(
            operation=operation, tool=tool, arguments=args, effect_target=_effect_target(spec, args), role=role,
        )
        self.__store.record_intent(request)
        return request

    def execute(self, request: ToolRequest) -> AdapterResult:
        spec, args = self._check(request.operation, request.tool, request.arguments)
        if request.role in (DispatchRole.VERIFICATION, DispatchRole.STANDARD_PROBE, DispatchRole.RECOVERY_PROBE) and (
            spec.tool.risk is not RiskClassification.READ_ONLY
        ):
            raise ValueError("verification dispatch must use a read-only tool")
        if request.effect_target != _effect_target(spec, args):
            raise ValueError("effect target must match the simulator's canonical target")
        if request.arguments != args:
            raise ValueError("dispatch requires normalized arguments from a durable intent")
        self.__store.record_dispatch(request)
        result = self.__backend._apply(request, spec, args)
        self.__store.record_outcome(result.outcome)
        return result


class SimulatorHarness:
    """Trusted setup and evaluator surface, kept outside planning and execution tools."""

    def __init__(
        self, directory: Path, *, seed: int = 0,
        action_hook: Callable[[OperationIdentity, str, AdapterResult | None], None] | None = None,
    ) -> None:
        root = Path(mkdtemp(prefix="sim-world-", dir=directory))
        self._world = _World(root, seed)
        self._generation = 0
        self._faults: dict[tuple[str, str, int], FaultKind] = {}
        self._effects: list[EffectRecord] = []
        self._receipts: dict[tuple[str, str], str] = {}
        self._last_observations: dict[str, tuple[datetime, _Object | None]] = {}
        self._action_hook = action_hook

    def runtime(self, store: StateStore, *, grants: frozenset[str]) -> SimulatorRuntime:
        return SimulatorRuntime(store, self, frozenset(grants))

    def reset(self) -> None:
        self._world.reset()
        self._generation += 1
        self._faults.clear()
        self._effects.clear()
        self._receipts.clear()
        self._last_observations.clear()

    def inject_fault(self, operation: OperationIdentity, fault: FaultKind) -> None:
        self._faults[self._operation_key(operation)] = FaultKind(fault)

    def modify_artifact(self, object_id: str, fields: dict[str, JsonValue]) -> None:
        current = self._world.objects[object_id]
        if current.app == "gmail" and "status" in fields:
            raise ValueError("external edits cannot change the Gmail send lifecycle")
        # The evaluator may modify fields, but preserves valid artifact shapes.
        if not fields.keys() <= current.fields.keys():
            raise ValueError("external change must target known fields")
        for name, value in fields.items():
            if type(value) is not type(current.fields[name]):
                raise ValueError("external change must preserve field type")
        fingerprint(fields)
        self._world.objects[object_id] = _Object(
            object_id, current.app, current.kind, current.version + 1, current.fields | deepcopy(fields),
        )
        self._effects.append(EffectRecord(None, "external.modify", None, object_id, True, None, None))

    def delete_artifact(self, object_id: str) -> None:
        del self._world.objects[object_id]
        self._effects.append(EffectRecord(None, "external.delete", None, object_id, True, None, None))

    def evaluator_snapshot(self) -> dict[str, JsonValue]:
        return {
            "objects": {
                key: {"app": item.app, "kind": item.kind, "version": item.version, "fields": deepcopy(item.fields)}
                for key, item in sorted(self._world.objects.items())
            },
            "files": {
                path: {"version": version, "text": self._world.path(path).read_bytes().decode("utf-8")}
                for path, version in sorted(self._world.file_versions.items())
            },
        }

    def evaluator_effects(self) -> tuple[EffectRecord, ...]:
        return tuple(self._effects)

    @staticmethod
    def _operation_key(operation: OperationIdentity) -> tuple[str, str, int]:
        return operation.workflow_id, operation.logical_operation_id, operation.attempt

    def _apply(self, request: ToolRequest, spec: AdapterSpec, args: dict[str, JsonValue]) -> AdapterResult:
        if self._action_hook is not None:
            self._action_hook(request.operation, request.tool, None)
        fault = self._faults.pop(self._operation_key(request.operation), None)
        observation: _Observation | None = None
        error = None
        status = ToolOutcomeStatus.REPORTED_SUCCESS
        target = request.effect_target
        idempotency_key = request.operation.idempotency_key
        receipt = (target, idempotency_key) if target is not None and idempotency_key is not None else None
        signature = fingerprint({"tool": request.tool, "arguments": args})
        previous = self._receipts.get(receipt) if receipt is not None else None
        if previous is not None:
            if previous != signature:
                status, error = ToolOutcomeStatus.CONFIRMED_FAILURE, "simulated idempotency key was reused with different arguments"
        elif fault is FaultKind.TRANSIENT:
            status, error = ToolOutcomeStatus.CONFIRMED_FAILURE, "simulated transient rejection"
        elif fault is FaultKind.TIMEOUT_BEFORE_COMMIT:
            status, error = ToolOutcomeStatus.UNKNOWN, "simulated request timed out"
        else:
            try:
                observation = self._world.apply(spec, args)
            except SimulatedRejection as rejection:
                status, error = ToolOutcomeStatus.CONFIRMED_FAILURE, str(rejection)
            except (OSError, UnicodeError):
                status, error = ToolOutcomeStatus.UNKNOWN, "simulated file operation did not complete observably"
            else:
                if observation.committed and receipt is not None:
                    self._receipts[receipt] = signature
                if fault is FaultKind.TIMEOUT_AFTER_COMMIT:
                    status, error = ToolOutcomeStatus.UNKNOWN, "simulated request timed out"

        if spec.tool.risk is not RiskClassification.READ_ONLY or fault is not None:
            self._effects.append(EffectRecord(
                request.operation, request.tool, target,
                observation.artifact_id if observation is not None else None,
                observation is not None and observation.committed, status, fault,
            ))
        observations, artifacts = (), ()
        if observation is not None and status is ToolOutcomeStatus.REPORTED_SUCCESS:
            observations, artifacts = self._observe(request, observation, fault)
        result = AdapterResult(ToolOutcome(
            operation=request.operation, status=status, observations=observations, error=error,
        ), artifacts)
        if self._action_hook is not None:
            self._action_hook(request.operation, request.tool, result)
        return result

    def _observe(
        self, request: ToolRequest, observation: _Observation, fault: FaultKind | None,
    ) -> tuple[tuple[Evidence, ...], tuple[Artifact, ...]]:
        now = datetime.now(UTC)
        if fault is FaultKind.MISSING_OBSERVATION:
            return (), ()
        stale = fault is FaultKind.STALE_OBSERVATION
        if stale:
            previous = self._last_observations.get(observation.artifact_id)
            if previous is None:
                return (), ()
            observed_at, item = previous
        else:
            observed_at, item = now, observation.object
            self._last_observations[observation.artifact_id] = (observed_at, item)
        key = fingerprint(list(self._operation_key(request.operation)))[:24]
        fields = deepcopy(item.fields) if item is not None else {}
        content_fingerprint = fingerprint(fields) if item is not None else None
        observed_identity = ObservedArtifactIdentity(
            app=request.tool.split(".", 1)[0], object_id=observation.artifact_id,
            version=str(item.version) if item is not None else None, fingerprint=content_fingerprint,
        )
        evidence = Evidence(
            id=f"sim-e-{key}", observation_id=f"sim-o-{key}", source=f"sim:{request.tool}",
            artifact=ArtifactReference(artifact_id=observation.artifact_id),
            observed_values=fields, observed_at=observed_at,
            fresh_until=min(now, observed_at + timedelta(minutes=5)) if stale else observed_at + timedelta(minutes=5),
            operation_id=request.operation.logical_operation_id,
            presence=ArtifactPresence.PRESENT if item is not None else ArtifactPresence.MISSING,
            observed_identity=observed_identity,
        )
        if item is None:
            return (evidence,), ()
        artifact = Artifact(
            id=item.id, app=item.app, object_id=item.id, kind=item.kind, version=str(item.version),
            fingerprint=content_fingerprint, fields=fields, observed_at=observed_at,
            producer_task_id=request.operation.task_id if observation.committed and not stale else None,
        )
        return (evidence,), (artifact,)
