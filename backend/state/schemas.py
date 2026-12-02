"""Validated workflow and execution records shared across core modules."""

from enum import StrEnum
from typing import Annotated, Self

import networkx as nx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator
from pydantic_core import PydanticCustomError

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PositiveCount = Annotated[int, Field(strict=True, gt=0)]
NonnegativeCount = Annotated[int, Field(strict=True, ge=0)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ExecutionStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    RECOVERING = "recovering"
    BLOCKED = "blocked"


class ValidityStatus(StrEnum):
    VALID = "VALID"
    INVALID = "INVALID"
    UNCERTAIN = "UNCERTAIN"


class RiskClassification(StrEnum):
    READ_ONLY = "read_only"
    LOCAL_WRITE = "local_write"
    EXTERNAL_EFFECT = "external_effect"


class ReversibilityClassification(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    REVERSIBLE = "reversible"
    COMPENSABLE = "compensable"
    IRREVERSIBLE = "irreversible"


class RecoveryStrategy(StrEnum):
    CONTINUE = "continue"
    PROBE = "probe"
    REPAIR = "repair"
    SELECTIVE_REEXECUTION = "selective_reexecution"
    REPLAN = "replan"
    ROLLBACK = "rollback"
    COMPENSATE = "compensate"
    HUMAN_INTERVENTION = "human_intervention"


class ArtifactReference(Schema):
    artifact_id: Identifier
    fields: tuple[Identifier, ...] = ()

    @model_validator(mode="after")
    def unique_fields(self) -> Self:
        if len(set(self.fields)) != len(self.fields):
            raise ValueError("artifact field references must be unique")
        return self


class Artifact(Schema):
    id: Identifier
    app: Identifier
    object_id: Identifier
    kind: Identifier
    version: Identifier | None = None
    fingerprint: Identifier | None = None
    fields: dict[Identifier, JsonValue] = Field(default_factory=dict)
    producer_task_id: Identifier | None = None
    consumer_task_ids: tuple[Identifier, ...] = ()
    observed_at: AwareDatetime

    @model_validator(mode="after")
    def has_revision(self) -> Self:
        if self.version is None and self.fingerprint is None:
            raise ValueError("artifact requires a version or fingerprint")
        return self


class DependencyContract(Schema):
    producer_task_id: Identifier
    consumer_task_id: Identifier
    reference: ArtifactReference
    condition: Identifier | None = None

    @model_validator(mode="after")
    def validate_dependency(self) -> Self:
        if self.producer_task_id == self.consumer_task_id:
            raise ValueError("a dependency must connect distinct tasks")
        if not self.reference.fields and self.condition is None:
            raise ValueError("dependency requires fields or a condition")
        return self


class DependencyBasis(Schema):
    reference: ArtifactReference
    app: Identifier
    object_id: Identifier
    producer_task_id: Identifier | None = None
    predicates: tuple[Identifier, ...] = ()
    evidence_id: Identifier


class ValidityAssessment(Schema):
    assessed_at: AwareDatetime
    validity: ValidityStatus
    reasons: tuple[Identifier, ...]
    evidence_ids: tuple[Identifier, ...] = ()
    permissible_actions: tuple[RecoveryStrategy, ...] = ()


class Task(Schema):
    id: Identifier
    objective: Identifier
    tool: Identifier
    arguments: dict[Identifier, JsonValue] = Field(default_factory=dict)
    inputs: tuple[ArtifactReference, ...] = ()
    outputs: tuple[ArtifactReference, ...] = ()
    preconditions: tuple[Identifier, ...] = ()
    postconditions: tuple[Identifier, ...] = ()
    status: ExecutionStatus = ExecutionStatus.PENDING
    validity: ValidityStatus = ValidityStatus.UNCERTAIN
    risk: RiskClassification
    reversibility: ReversibilityClassification
    input_basis: tuple[DependencyBasis, ...] | None = None
    output_evidence_id: Identifier | None = None
    validity_assessment: ValidityAssessment | None = None
    active_recovery_operation: "OperationIdentity | None" = None


class ExecutionBudget(Schema):
    max_tool_calls: PositiveCount
    max_recoveries_per_task: PositiveCount = 3
    max_recoveries_per_workflow: PositiveCount = 20


class ArtifactLocator(Schema):
    app: Identifier
    object_id: Identifier
    path: Identifier | None = None


class ArgumentBinding(Schema):
    task_id: Identifier
    argument: Identifier
    reference: ArtifactReference
    field: Identifier


class ExecutionSetup(Schema):
    external_artifacts: tuple[ArtifactLocator, ...] = ()
    argument_bindings: tuple[ArgumentBinding, ...] = ()


class Workflow(Schema):
    id: Identifier
    goal: Identifier
    tasks: Annotated[tuple[Task, ...], Field(min_length=1)]
    budget: ExecutionBudget
    contracts: tuple[DependencyContract, ...] = ()
    execution_setup: ExecutionSetup | None = None

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        self.build_dag()
        return self

    def build_dag(self) -> nx.DiGraph:
        """Build the structural DAG using the same rules as snapshot validation."""
        tasks = {task.id: task for task in self.tasks}
        if len(tasks) != len(self.tasks):
            seen: set[str] = set()
            for index, task in enumerate(self.tasks):
                if task.id in seen:
                    raise PydanticCustomError(
                        "duplicate_task_id", "task IDs must be unique", {"path": ("tasks", index, "id")}
                    )
                seen.add(task.id)

        graph = nx.DiGraph()
        graph.add_nodes_from(tasks)
        producers_by_artifact: dict[str, set[str]] = {}
        for task in self.tasks:
            for output in task.outputs:
                producers_by_artifact.setdefault(output.artifact_id, set()).add(task.id)

        contracted_inputs: set[tuple[str, str]] = set()
        for index, contract in enumerate(self.contracts):
            producer = tasks.get(contract.producer_task_id)
            consumer = tasks.get(contract.consumer_task_id)
            if producer is None or consumer is None:
                endpoint = "producer_task_id" if producer is None else "consumer_task_id"
                raise PydanticCustomError(
                    "unknown_task", "dependency references an unknown task",
                    {"path": ("contracts", index, endpoint)},
                )
            for references in (producer.outputs, consumer.inputs):
                reference = contract.reference
                if not any(
                    item.artifact_id == reference.artifact_id
                    and (
                        not item.fields
                        or (reference.fields and set(reference.fields).issubset(item.fields))
                    )
                    for item in references
                ):
                    raise PydanticCustomError(
                        "invalid_contract_scope",
                        "dependency reference must match producer outputs and consumer inputs",
                        {"path": ("contracts", index, "reference")},
                    )
            if not graph.has_edge(producer.id, consumer.id):
                graph.add_edge(producer.id, consumer.id, contracts=[])
            graph.edges[producer.id, consumer.id]["contracts"].append(contract)
            contracted_inputs.add((consumer.id, contract.reference.artifact_id))

        for task_index, task in enumerate(self.tasks):
            for input_index, reference in enumerate(task.inputs):
                producers = producers_by_artifact.get(reference.artifact_id, set())
                candidates = producers - {task.id}
                if candidates and (task.id, reference.artifact_id) not in contracted_inputs:
                    if len(candidates) > 1:
                        raise PydanticCustomError(
                            "ambiguous_producer",
                            "input produced by multiple tasks requires an explicit producer contract",
                            {"path": ("tasks", task_index, "inputs", input_index)},
                        )
                    raise PydanticCustomError(
                        "missing_contract", "input produced by another task requires a dependency contract",
                        {"path": ("tasks", task_index, "inputs", input_index)},
                    )

        if not nx.is_directed_acyclic_graph(graph):
            cycle = nx.find_cycle(graph)
            cycle_path = " -> ".join([source for source, _ in cycle] + [cycle[-1][1]])
            raise PydanticCustomError(
                "dependency_cycle", "workflow dependencies must form a DAG: {cycle}",
                {"path": ("contracts",), "cycle": cycle_path},
            )
        return graph


class ArtifactPresence(StrEnum):
    PRESENT = "present"
    MISSING = "missing"


class ObservedArtifactIdentity(Schema):
    app: Identifier
    object_id: Identifier
    version: Identifier | None = None
    fingerprint: Identifier | None = None


class ReadBackOrigin(Schema):
    workflow_id: Identifier
    logical_operation_id: Identifier
    attempt: PositiveCount
    evidence_id: Identifier
    tool: Identifier


class Evidence(Schema):
    id: Identifier
    source: Identifier
    observation_id: Identifier
    artifact: ArtifactReference
    observed_values: dict[Identifier, JsonValue] = Field(default_factory=dict)
    observed_at: AwareDatetime
    fresh_until: AwareDatetime | None = None
    operation_id: Identifier | None = None
    presence: ArtifactPresence = ArtifactPresence.PRESENT
    observed_identity: ObservedArtifactIdentity | None = None
    readback_origin: ReadBackOrigin | None = None

    @model_validator(mode="after")
    def validate_freshness(self) -> Self:
        if self.fresh_until is not None and self.fresh_until < self.observed_at:
            raise ValueError("freshness deadline precedes observation")
        if self.presence == ArtifactPresence.MISSING and self.observed_values:
            raise ValueError("missing artifacts cannot have observed field values")
        if self.observed_identity is not None:
            has_revision = bool(self.observed_identity.version or self.observed_identity.fingerprint)
            if has_revision != (self.presence == ArtifactPresence.PRESENT):
                raise ValueError("only present observations carry artifact revisions")
        return self


class OperationIdentity(Schema):
    workflow_id: Identifier
    task_id: Identifier
    logical_operation_id: Identifier
    attempt: PositiveCount
    idempotency_key: Identifier | None = None


class DispatchRole(StrEnum):
    PRIMARY = "primary"
    VERIFICATION = "verification"
    STANDARD_PROBE = "standard_probe"
    RECOVERY_ACTION = "recovery_action"
    RECOVERY_PROBE = "recovery_probe"


class ToolRequest(Schema):
    operation: OperationIdentity
    tool: Identifier
    arguments: dict[Identifier, JsonValue] = Field(default_factory=dict)
    effect_target: Identifier | None = None
    role: DispatchRole = DispatchRole.PRIMARY


class ToolOutcomeStatus(StrEnum):
    REPORTED_SUCCESS = "reported_success"
    CONFIRMED_FAILURE = "confirmed_failure"
    UNKNOWN = "unknown"


class ToolOutcome(Schema):
    operation: OperationIdentity
    status: ToolOutcomeStatus
    observations: tuple[Evidence, ...] = ()
    error: Identifier | None = None

    @model_validator(mode="after")
    def require_failure_detail(self) -> Self:
        if self.status != ToolOutcomeStatus.REPORTED_SUCCESS and self.error is None:
            raise ValueError("failure or unknown outcome requires an explanation")
        if self.status == ToolOutcomeStatus.REPORTED_SUCCESS and self.error is not None:
            raise ValueError("reported success cannot have an error")
        return self


class RecoveryDecision(Schema):
    strategy: RecoveryStrategy
    task_ids: tuple[Identifier, ...] = ()
    rationale: Identifier
    evidence_ids: tuple[Identifier, ...] = ()
    estimated_valid_tasks_discarded: NonnegativeCount | None = None
    estimated_tool_calls: NonnegativeCount | None = None
    estimated_unresolved_conditions: NonnegativeCount | None = None
    state_signature: Identifier | None = None
    supporting_operations: tuple[OperationIdentity, ...] = ()
