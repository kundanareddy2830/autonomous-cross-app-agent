"""Strict, bounded input boundary for planner-generated workflows."""

import json
import math
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, JsonValue, StringConstraints, ValidationError

from backend.state.schemas import (
    ArtifactReference, DependencyContract, ExecutionBudget, Identifier, Schema, Task, Workflow,
)
from backend.tools.registry import ToolRegistry

from .dependencies import DependencyGraph
from .validation_errors import PlanIssue, PlanValidationError

MAX_PLAN_BYTES = 128 * 1024
MAX_JSON_DEPTH = 32
TaskId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]
ToolName = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class PlannerTask(Schema):
    id: TaskId
    objective: Identifier
    tool: ToolName
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    inputs: tuple[ArtifactReference, ...] = Field(default=(), max_length=32)
    outputs: tuple[ArtifactReference, ...] = Field(default=(), max_length=32)
    preconditions: tuple[Identifier, ...] = Field(default=(), max_length=32)
    postconditions: tuple[Identifier, ...] = Field(default=(), max_length=32)


class PlannerContract(DependencyContract):
    producer_task_id: TaskId
    consumer_task_id: TaskId


class PlannerPayload(Schema):
    id: Identifier
    goal: Identifier
    tasks: tuple[PlannerTask, ...] = Field(min_length=1, max_length=128)
    budget: ExecutionBudget
    contracts: tuple[PlannerContract, ...] = Field(default=(), max_length=512)


@dataclass(frozen=True, slots=True)
class ValidatedPlan:
    workflow: Workflow
    graph: DependencyGraph


def _fail(code: str, message: str) -> PlanValidationError:
    return PlanValidationError(PlanIssue(code, (), message))


def _strict_json(raw: str | bytes) -> str:
    if not isinstance(raw, (str, bytes)):
        raise _fail("invalid_json", "a plan must be JSON text or UTF-8 bytes")
    if len(raw) > MAX_PLAN_BYTES:
        raise _fail("plan_too_large", "plan exceeds the byte limit")
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        if len(text.encode("utf-8")) > MAX_PLAN_BYTES:
            raise _fail("plan_too_large", "plan exceeds the byte limit")
    except UnicodeError:
        raise _fail("invalid_json", "plan must be valid UTF-8") from None

    def unique_keys(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
        result: dict[str, JsonValue] = {}
        for key, value in pairs:
            if key in result:
                raise _fail("duplicate_json_key", "JSON object contains a duplicate key")
            result[key] = value
        return result

    def finite_number(value: str) -> float:
        number = float(value)
        if not math.isfinite(number):
            raise _fail("invalid_json", "plan numbers must be finite")
        return number

    try:
        decoded = json.loads(
            text, object_pairs_hook=unique_keys, parse_constant=finite_number, parse_float=finite_number,
        )
    except PlanValidationError:
        raise
    except (ValueError, RecursionError):
        raise _fail("invalid_json", "plan is malformed JSON") from None

    stack = [(decoded, 1)]
    while stack:
        value, depth = stack.pop()
        if depth > MAX_JSON_DEPTH:
            raise _fail("plan_too_deep", "plan exceeds the JSON nesting limit")
        if isinstance(value, dict):
            stack.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, list):
            stack.extend((item, depth + 1) for item in value)
    return text


def validate_plan(raw: str | bytes, registry: ToolRegistry) -> ValidatedPlan:
    text = _strict_json(raw)
    try:
        payload = PlannerPayload.model_validate_json(text, strict=True)
    except ValidationError as error:
        raise PlanValidationError.from_schema(error) from None

    tasks = []
    issues: list[PlanIssue] = []
    for index, proposed in enumerate(payload.tasks):
        path = ("tasks", index)
        try:
            spec = registry.resolve(proposed.tool)
        except KeyError:
            issues.append(PlanIssue("unknown_tool", (*path, "tool"), "tool is not registered"))
            continue
        try:
            arguments = registry.validate_arguments(proposed.tool, proposed.arguments)
        except ValidationError as error:
            issues.extend(PlanValidationError.from_schema(
                error, prefix=(*path, "arguments"), code="invalid_arguments",
            ).issues)
            continue
        for category in ("preconditions", "postconditions"):
            for predicate_index, predicate in enumerate(getattr(proposed, category)):
                if not registry.supports_predicate(predicate):
                    issues.append(PlanIssue(
                        "unsupported_predicate", (*path, category, predicate_index),
                        "predicate is not registered",
                    ))
        tasks.append(Task.model_validate(proposed.model_dump() | {
            "arguments": arguments.model_dump(mode="json", by_alias=True),
            "risk": spec.risk,
            "reversibility": spec.reversibility,
        }))

    for index, contract in enumerate(payload.contracts):
        if contract.condition is not None and not registry.supports_predicate(contract.condition):
            issues.append(PlanIssue(
                "unsupported_predicate", ("contracts", index, "condition"), "predicate is not registered",
            ))
    if issues:
        raise PlanValidationError(*issues)

    try:
        workflow = Workflow(
            id=payload.id, goal=payload.goal, budget=payload.budget, tasks=tuple(tasks),
            contracts=tuple(DependencyContract.model_validate(item.model_dump()) for item in payload.contracts),
        )
    except ValidationError as error:
        raise PlanValidationError.from_schema(error) from None
    return ValidatedPlan(workflow=workflow, graph=DependencyGraph.from_workflow(workflow))
