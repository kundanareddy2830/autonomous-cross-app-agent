"""Pure contract-aware impact analysis over observed artifact changes."""

from enum import StrEnum
from typing import Self

from pydantic import model_validator

from backend.agent.dependencies import DependencyGraph
from backend.state.schemas import ArtifactReference, Identifier, Schema
from backend.tools.registry import ToolRegistry


class ChangeKind(StrEnum):
    CHANGED = "changed"
    UNCHANGED = "unchanged"
    MISSING = "missing"
    UNKNOWN = "unknown"


class ArtifactChange(Schema):
    artifact_id: Identifier
    producer_task_id: Identifier | None = None
    kind: ChangeKind
    changed_fields: tuple[Identifier, ...] | None = None

    @model_validator(mode="after")
    def validate_field_delta(self) -> Self:
        if self.changed_fields is not None and (
            self.kind is not ChangeKind.CHANGED
            or not self.changed_fields
            or len(set(self.changed_fields)) != len(self.changed_fields)
        ):
            raise ValueError("a field delta requires a confirmed change and distinct nonempty fields")
        return self


class ImpactReport(Schema):
    directly_affected: tuple[str, ...] = ()
    uncertain: tuple[str, ...] = ()
    potentially_affected: tuple[str, ...] = ()


def _relevant(reference: ArtifactReference, change: ArtifactChange) -> bool:
    return (
        change.kind is not ChangeKind.CHANGED
        or not reference.fields
        or change.changed_fields is None
        or not set(reference.fields).isdisjoint(change.changed_fields)
    )


def analyze_impact(
    graph: DependencyGraph, artifact_change: ArtifactChange, *, registry: ToolRegistry | None = None,
) -> ImpactReport:
    """Classify direct matches and possible propagation without changing task state."""
    change = artifact_change
    producers = graph.producers(change.artifact_id)
    if change.producer_task_id is not None and change.producer_task_id not in producers:
        raise ValueError("change names a task that does not produce this artifact")
    if change.kind is ChangeKind.UNCHANGED:
        return ImpactReport()

    direct: set[str] = set()
    uncertain: set[str] = set()
    order = graph.topological_order()
    for task_id in order:
        scoped_refs = [
            (contract.reference, contract.condition, change.producer_task_id is None and len(producers) > 1)
            for contract in graph.incoming_contracts(task_id)
            if change.producer_task_id in (None, contract.producer_task_id)
        ]
        if change.producer_task_id is None:
            scoped_refs.extend((ref, None, False) for ref in graph.external_inputs(task_id))
        for reference, condition, ambiguous_source in scoped_refs:
            if reference.artifact_id != change.artifact_id:
                continue
            relevant_fields = _relevant(reference, change)
            predicate_fields = registry.predicate_fields(condition) if registry and condition else None
            predicate_uncertain = condition is not None and (
                predicate_fields is None
                or bool(predicate_fields and (
                    change.changed_fields is None or not predicate_fields.isdisjoint(change.changed_fields)
                ))
            )
            if not relevant_fields and not predicate_uncertain:
                continue
            if (
                ambiguous_source or change.kind is ChangeKind.UNKNOWN
                or (change.kind is ChangeKind.CHANGED and reference.fields and change.changed_fields is None)
                or not relevant_fields
            ):
                uncertain.add(task_id)
            else:
                direct.add(task_id)

    uncertain.difference_update(direct)
    reachable = direct | uncertain
    for task_id in order:
        if task_id in reachable:
            reachable.update(graph.children(task_id))
    potential = reachable - direct - uncertain
    return ImpactReport(
        directly_affected=tuple(task for task in order if task in direct),
        uncertain=tuple(task for task in order if task in uncertain),
        potentially_affected=tuple(task for task in order if task in potential),
    )
