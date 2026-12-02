"""Serializable benchmark scenarios and deterministic logical triggers."""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from backend.state.schemas import Identifier, OperationIdentity, PositiveCount, Schema


class Phase(StrEnum):
    BEFORE_ACTION = "before_action"
    AFTER_ACTION = "after_action"
    CHECKPOINT = "checkpoint"


class CheckpointName(StrEnum):
    BEFORE_EXECUTION = "before_execution"
    AFTER_EXECUTION = "after_execution"
    BEFORE_RECOVERY = "before_recovery"
    AFTER_RECOVERY = "after_recovery"


class FaultType(StrEnum):
    TRANSIENT = "transient"
    TIMEOUT_BEFORE_COMMIT = "timeout_before_commit"
    TIMEOUT_AFTER_COMMIT = "timeout_after_commit"
    MISSING_OBSERVATION = "missing_observation"
    STALE_OBSERVATION = "stale_observation"
    MODIFY = "external_modify"
    DELETE = "external_delete"

    @property
    def is_external(self) -> bool:
        return self in (FaultType.MODIFY, FaultType.DELETE)


class Trigger(Schema):
    phase: Phase
    task_id: Identifier | None = None
    tool: Identifier | None = None
    operation_id: Identifier | None = None
    attempt: PositiveCount | None = None
    checkpoint: CheckpointName | None = None
    occurrence: PositiveCount = 1

    @model_validator(mode="after")
    def check_selector(self) -> Self:
        operation_selector = bool(self.task_id or self.tool or self.operation_id)
        if self.phase is Phase.CHECKPOINT:
            if not self.checkpoint or operation_selector or self.attempt is not None:
                raise ValueError("a checkpoint trigger requires only a checkpoint name")
        elif self.checkpoint is not None or not operation_selector:
            raise ValueError("an action trigger requires a task, tool, or logical operation selector")
        return self

    def matches(
        self, phase: Phase, operation: OperationIdentity | None, tool: str | None,
        checkpoint: CheckpointName | None,
    ) -> bool:
        if phase is not self.phase:
            return False
        if phase is Phase.CHECKPOINT:
            return self.checkpoint is checkpoint
        return operation is not None and (
            (self.task_id is None or self.task_id == operation.task_id)
            and (self.tool is None or self.tool == tool)
            and (self.operation_id is None or self.operation_id == operation.logical_operation_id)
            and (self.attempt is None or self.attempt == operation.attempt)
        )


class ScheduledFault(Schema):
    id: Identifier
    trigger: Trigger
    kind: FaultType
    artifact_id: Identifier | None = None
    fields: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_fault(self) -> Self:
        if self.kind.is_external:
            if self.artifact_id is None or bool(self.fields) != (self.kind is FaultType.MODIFY):
                raise ValueError("external faults require a target and only modifications accept field values")
        elif self.trigger.phase is not Phase.BEFORE_ACTION or self.artifact_id is not None or self.fields:
            raise ValueError("transport and observation faults must select a pre-dispatch action")
        return self


class ArtifactCriterion(Schema):
    app: Identifier
    object_id: Identifier
    present: bool = True
    fields: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_absence(self) -> Self:
        if not self.present and self.fields:
            raise ValueError("absent artifacts cannot require field values")
        return self


class TaskCriterion(Schema):
    task_id: Identifier
    final: tuple[ArtifactCriterion, ...] = Field(min_length=1, max_length=16)
    before_disruption: tuple[ArtifactCriterion, ...] | None = Field(default=None, min_length=1, max_length=16)


class AllowedEffect(Schema):
    tool: Identifier
    target: Identifier | None = None


class ProbeSpec(Schema):
    app: Literal["drive", "sheets", "calendar", "gmail", "files", "python"]
    object_id: Identifier
    path: Identifier | None = None

    @model_validator(mode="after")
    def check_path_scope(self) -> Self:
        if (self.app == "files") != (self.path is not None):
            raise ValueError("only file probes take a path")
        return self


class Scenario(Schema):
    id: Identifier
    seed: Annotated[int, Field(strict=True, ge=0, le=4294967295)]
    faults: tuple[ScheduledFault, ...] = Field(default=(), max_length=64)
    goal: tuple[ArtifactCriterion, ...] = Field(min_length=1, max_length=64)
    tasks: tuple[TaskCriterion, ...] = Field(default=(), max_length=128)
    allowed_effects: tuple[AllowedEffect, ...] = Field(default=(), max_length=128)
    verification_probes: tuple[ProbeSpec, ...] = Field(default=(), max_length=32)

    @model_validator(mode="after")
    def unique_selectors(self) -> Self:
        if len({item.id for item in self.faults}) != len(self.faults):
            raise ValueError("scenario fault IDs must be unique")
        if len({item.task_id for item in self.tasks}) != len(self.tasks):
            raise ValueError("scenario task criteria must be unique")
        return self


class FaultSchedule:
    """Match each fault at its configured occurrence, using only logical boundaries."""

    def __init__(self, scenario: Scenario) -> None:
        self._faults = scenario.faults
        self._matches = {fault.id: 0 for fault in scenario.faults}

    def due(
        self, phase: Phase, *, operation: OperationIdentity | None = None, tool: str | None = None,
        checkpoint: CheckpointName | None = None,
    ) -> tuple[ScheduledFault, ...]:
        due = []
        for fault in self._faults:
            if fault.trigger.matches(phase, operation, tool, checkpoint):
                self._matches[fault.id] += 1
                if self._matches[fault.id] == fault.trigger.occurrence:
                    due.append(fault)
        return tuple(due)
