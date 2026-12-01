"""Deterministic dependency queries over a structurally validated workflow."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Self

import networkx as nx
from pydantic import AwareDatetime, Field, ValidationError, model_validator

from backend.state.schemas import (
    ArtifactReference,
    DependencyContract,
    ExecutionStatus,
    Identifier,
    Schema,
    Task,
    ValidityStatus,
    Workflow,
)

from .validation_errors import PlanIssue, PlanValidationError

InputKey = tuple[str, ArtifactReference]
PredicateKey = tuple[str, str]


class StateIdentity(Schema):
    """Identity and fingerprint of the exact state relevant to a check."""

    subject: Identifier
    fingerprint: Identifier


@dataclass(frozen=True, slots=True)
class CurrentInputStates:
    contracts: Mapping[DependencyContract, StateIdentity] = field(default_factory=dict)
    inputs: Mapping[InputKey, StateIdentity] = field(default_factory=dict)
    preconditions: Mapping[PredicateKey, StateIdentity] = field(default_factory=dict)


class InputVerification(Schema):
    """A trusted verifier's finding for one input, contract, or precondition."""

    validity: ValidityStatus
    observed_at: AwareDatetime
    fresh_until: AwareDatetime
    evidence_ids: tuple[Identifier, ...] = Field(min_length=1)
    state: StateIdentity | None = None

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if self.fresh_until < self.observed_at:
            raise ValueError("freshness deadline precedes observation")
        return self

    def supports_readiness(self, as_of: datetime, current_state: StateIdentity | None) -> bool:
        return (
            self.validity is ValidityStatus.VALID
            and self.observed_at <= as_of < self.fresh_until
            and current_state is not None
            and self.state == current_state
        )


class DependencyGraph:
    def __init__(self, workflow: Workflow, dag: nx.DiGraph) -> None:
        self._dag = dag
        self._tasks = {task.id: task for task in workflow.tasks}
        self._incoming: dict[str, tuple[DependencyContract, ...]] = {}
        self._external: dict[str, tuple[ArtifactReference, ...]] = {}
        self._producers: dict[str, set[str]] = {}
        for task in workflow.tasks:
            for output in task.outputs:
                self._producers.setdefault(output.artifact_id, set()).add(task.id)
        for task_index, task in enumerate(workflow.tasks):
            contracts = tuple(
                contract for parent in self.parents(task.id)
                for contract in self.contracts_between(parent, task.id)
            )
            self._incoming[task.id] = contracts
            external = []
            for input_index, reference in enumerate(task.inputs):
                matching = tuple(
                    contract for contract in contracts
                    if contract.reference.artifact_id == reference.artifact_id
                )
                if not matching:
                    external.append(reference)
                    continue
                path = ("tasks", task_index, "inputs", input_index)
                if len({contract.producer_task_id for contract in matching}) > 1:
                    raise PlanValidationError(PlanIssue(
                        "ambiguous_producer", path, "an input must bind to exactly one producer",
                    ))
                self._check_input_coverage(reference, matching, path)
            self._external[task.id] = tuple(external)

    @classmethod
    def from_workflow(cls, workflow: Workflow) -> Self:
        try:
            validated = Workflow.model_validate(workflow.model_dump())
        except ValidationError as error:
            raise PlanValidationError.from_schema(error) from None
        return cls(validated, validated.build_dag())

    @staticmethod
    def _check_input_coverage(
        reference: ArtifactReference, contracts: tuple[DependencyContract, ...],
        path: tuple[str | int, ...],
    ) -> None:
        if any(not contract.reference.fields for contract in contracts):
            return
        covered = {field for contract in contracts for field in contract.reference.fields}
        if not reference.fields or not set(reference.fields).issubset(covered):
            raise PlanValidationError(PlanIssue(
                "incomplete_contract_scope", path, "contracts must cover the declared input scope",
            ))

    def parents(self, task_id: str) -> tuple[str, ...]:
        return tuple(sorted(self._dag.predecessors(task_id)))

    def children(self, task_id: str) -> tuple[str, ...]:
        return tuple(sorted(self._dag.successors(task_id)))

    def topological_order(self) -> tuple[str, ...]:
        return tuple(nx.lexicographical_topological_sort(self._dag))

    def contracts_between(self, producer: str, consumer: str) -> tuple[DependencyContract, ...]:
        edge = self._dag.get_edge_data(producer, consumer)
        return tuple(edge["contracts"]) if edge is not None else ()

    def incoming_contracts(self, task_id: str) -> tuple[DependencyContract, ...]:
        return self._incoming[task_id]

    def external_inputs(self, task_id: str) -> tuple[ArtifactReference, ...]:
        return self._external[task_id]

    def producers(self, artifact_id: str) -> frozenset[str]:
        return frozenset(self._producers.get(artifact_id, ()))

    def ready_tasks(
        self, task_states: Mapping[str, Task], *,
        contract_checks: Mapping[DependencyContract, InputVerification],
        input_checks: Mapping[InputKey, InputVerification],
        as_of: datetime,
        current_states: CurrentInputStates | None = None,
        precondition_checks: Mapping[PredicateKey, InputVerification] | None = None,
    ) -> tuple[str, ...]:
        """Return candidates for scheduling using only current, trusted findings."""
        if as_of.utcoffset() is None:
            raise ValueError("readiness requires a timezone-aware time")
        precondition_checks = precondition_checks or {}
        current_states = current_states or CurrentInputStates()

        def current(check: InputVerification | None, state: StateIdentity | None) -> bool:
            return check is not None and check.supports_readiness(as_of, state)

        ready = []
        for task_id in self.topological_order():
            task = task_states.get(task_id)
            if (
                task is None or task.id != task_id
                or task.status not in (ExecutionStatus.PENDING, ExecutionStatus.READY)
            ):
                continue
            if not all(
                (parent := task_states.get(parent_id)) is not None and parent.id == parent_id
                and parent.status is ExecutionStatus.COMPLETED
                and parent.validity is ValidityStatus.VALID
                for parent_id in self.parents(task_id)
            ):
                continue
            if not all(
                current(contract_checks.get(contract), current_states.contracts.get(contract))
                for contract in self._incoming[task_id]
            ):
                continue
            if not all(
                current(input_checks.get((task_id, ref)), current_states.inputs.get((task_id, ref)))
                for ref in self._external[task_id]
            ):
                continue
            if all(
                current(
                    precondition_checks.get((task_id, predicate)),
                    current_states.preconditions.get((task_id, predicate)),
                )
                for predicate in self._tasks[task_id].preconditions
            ):
                ready.append(task_id)
        return tuple(ready)
