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
            self._tools[tool.name] = tool

    def resolve(self, name: str) -> ToolSpec:
        return self._tools[name]

    def supports_predicate(self, name: str) -> bool:
        return name in self._predicates

    def predicate_fields(self, name: str) -> frozenset[str] | None:
        return self._predicate_dependencies.get(name)

    def validate_arguments(self, name: str, arguments: dict[str, JsonValue]) -> BaseModel:
        schema = self.resolve(name).argument_schema
        return schema.model_validate_json(json.dumps(arguments, allow_nan=False), strict=True)
