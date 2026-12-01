"""Application-owned tool metadata and argument validation."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from pydantic import BaseModel, JsonValue

from backend.state.schemas import ReversibilityClassification, RiskClassification


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    argument_schema: type[BaseModel]
    risk: RiskClassification
    reversibility: ReversibilityClassification
    required_authorizations: frozenset[str] = frozenset()
    description: str = ""
    artifact_arguments: frozenset[str] = frozenset()


class ToolRegistry:
    def __init__(
        self, tools: Iterable[ToolSpec], *, predicates: Iterable[str] = (),
        predicate_dependencies: Mapping[str, frozenset[str]] | None = None,
    ) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._predicates = frozenset(predicates)
        self._predicate_dependencies = dict(predicate_dependencies or {})
        if not self._predicate_dependencies.keys() <= self._predicates:
            raise ValueError("predicate dependencies require registered predicates")
        for tool in tools:
            if not tool.name or tool.name in self._tools:
                raise ValueError("registry tool names must be nonempty and unique")
            if tool.argument_schema.model_config.get("extra") != "forbid":
                raise ValueError("tool argument schemas must reject extra fields")
            if not tool.artifact_arguments <= tool.argument_schema.model_fields.keys():
                raise ValueError("artifact arguments must name declared tool fields")
            self._tools[tool.name] = tool

    def resolve(self, name: str) -> ToolSpec:
        return self._tools[name]

    def specifications(self) -> tuple[ToolSpec, ...]:
        return tuple(self._tools[name] for name in sorted(self._tools))

    def predicate_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._predicates))

    def for_planning(
        self, grants: frozenset[str], *, allowed_tools: frozenset[str] | None = None,
    ) -> "ToolRegistry":
        return ToolRegistry(
            (spec for spec in self.specifications()
             if spec.required_authorizations <= grants
             and (allowed_tools is None or spec.name in allowed_tools)),
            predicates=self._predicates, predicate_dependencies=self._predicate_dependencies,
        )

    def supports_predicate(self, name: str) -> bool:
        return name in self._predicates

    def predicate_fields(self, name: str) -> frozenset[str] | None:
        return self._predicate_dependencies.get(name)

    def validate_arguments(self, name: str, arguments: dict[str, JsonValue]) -> BaseModel:
        schema = self.resolve(name).argument_schema
        return schema.model_validate_json(json.dumps(arguments, allow_nan=False), strict=True)
