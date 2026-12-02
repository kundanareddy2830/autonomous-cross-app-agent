"""SQLite persistence for agent observations and operation history."""

import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .database import migrate
from .records import (
    ArtifactObservation,
    AttemptRecord,
    Checkpoint,
    EffectVerification,
    IntentRecord,
    LoggedDecision,
    RestartState,
    VerifiedEffect,
)
from .schemas import (
    Artifact,
    ArtifactPresence,
    DependencyBasis,
    Evidence,
    ExecutionStatus,
    OperationIdentity,
    RecoveryDecision,
    RiskClassification,
    Schema,
    Task,
    ToolOutcome,
    ToolOutcomeStatus,
    ToolRequest,
    ValidityStatus,
    ValidityAssessment,
    Workflow,
)

_SECRET_KEY = re.compile(
    r"(?:password|passwd|secret|credentials?|authorization|api[_ -]?key|"
    r"(?:access|refresh|auth|id)[_ -]?token|private[_ -]?key)",
    re.IGNORECASE,
)
_SECRET_VALUE = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----|\bBearer\s+\S+|\b(?:gh[pousr]_|github_pat_|sk-)"
    r"[A-Za-z0-9_-]{20,}|\bAIza[A-Za-z0-9_-]{30,}|\bAKIA[A-Z0-9]{16}\b",
    re.IGNORECASE,
)

EffectVerifier = Callable[[AttemptRecord, tuple[Evidence, ...]], EffectVerification | None]


def _safe_json(record: Schema) -> str:
    def check(value: object) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if _SECRET_KEY.fullmatch(key) or _SECRET_VALUE.search(key):
                    raise ValueError("credential-like data cannot be persisted")
                check(item)
        elif isinstance(value, list):
            for item in value:
                check(item)
        elif isinstance(value, str) and _SECRET_VALUE.search(value):
            raise ValueError("credential-like data cannot be persisted")

    data = record.model_dump(mode="json")
    check(data)
    return json.dumps(data, allow_nan=False, sort_keys=True)


def _now() -> datetime:
    return datetime.now(UTC)


def _put_once(connection: sqlite3.Connection, sql: str, parameters: tuple[object, ...]) -> int:
    try:
        sequence = connection.execute(sql, parameters).lastrowid
    except sqlite3.IntegrityError as error:
        raise ValueError("record already exists or refers to an unknown runtime record") from error
    assert sequence is not None
    return sequence


def _settled(attempt: AttemptRecord) -> bool:
    return attempt.verification is not None or (
        attempt.outcome is not None and attempt.outcome.status == ToolOutcomeStatus.CONFIRMED_FAILURE
    )


class StateStore:
    """A file-backed store. Every public operation has its own transaction."""

    def __init__(self, path: Path | str, *, effect_verifier: EffectVerifier | None = None) -> None:
        if str(path) in {"", ":memory:"}:
            raise ValueError("the runtime store requires a database file")
        self._path = Path(path)
        self._effect_verifier = effect_verifier
        with self._transaction(write=True) as connection:
            migrate(connection)

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, isolation_level=None, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _workflow(connection: sqlite3.Connection, workflow_id: str) -> Workflow:
        row = connection.execute("SELECT snapshot FROM workflows WHERE id = ?", (workflow_id,)).fetchone()
        if row is None:
            raise KeyError(workflow_id)
        return Workflow.model_validate_json(row["snapshot"])

    @staticmethod
    def _save_workflow(connection: sqlite3.Connection, workflow: Workflow) -> None:
        connection.execute(
            "UPDATE workflows SET snapshot = ? WHERE id = ?", (_safe_json(workflow), workflow.id)
        )

    def create_workflow(self, workflow: Workflow) -> None:
        with self._transaction(write=True) as connection:
            _put_once(connection, "INSERT INTO workflows VALUES (?, ?)", (workflow.id, _safe_json(workflow)))

    def load_workflow(self, workflow_id: str) -> Workflow:
        with self._transaction() as connection:
            return self._workflow(connection, workflow_id)

    def workflow_ids(self) -> tuple[str, ...]:
        with self._transaction() as connection:
            return tuple(row["id"] for row in connection.execute("SELECT id FROM workflows ORDER BY id"))

    def _update_task(self, workflow_id: str, task_id: str, **changes: object) -> Task:
        with self._transaction(write=True) as connection:
            workflow = self._workflow(connection, workflow_id)
            task = next((item for item in workflow.tasks if item.id == task_id), None)
            if task is None:
                raise KeyError(task_id)
            updated = Task.model_validate(task.model_dump() | changes)
            tasks = tuple(updated if item.id == task_id else item for item in workflow.tasks)
            self._save_workflow(connection, workflow.model_copy(update={"tasks": tasks}))
            return updated

    def set_execution_status(self, workflow_id: str, task_id: str, status: ExecutionStatus) -> Task:
        return self._update_task(workflow_id, task_id, status=status)

    def set_validity_status(self, workflow_id: str, task_id: str, validity: ValidityStatus) -> Task:
        return self._update_task(workflow_id, task_id, validity=validity)

    def set_task_state(
        self, workflow_id: str, task_id: str, status: ExecutionStatus, validity: ValidityStatus,
    ) -> Task:
        return self._update_task(workflow_id, task_id, status=status, validity=validity)

    def begin_task(
        self, workflow_id: str, task_id: str, input_basis: tuple[DependencyBasis, ...], *,
        recovery_operation: OperationIdentity | None = None,
    ) -> Task:
        return self._update_task(
            workflow_id, task_id, status=ExecutionStatus.RUNNING, validity=ValidityStatus.UNCERTAIN,
            input_basis=input_basis, validity_assessment=None, output_evidence_id=None,
            active_recovery_operation=recovery_operation,
        )

    def complete_task(self, workflow_id: str, task_id: str, output_evidence_id: str) -> Task:
        return self._update_task(
            workflow_id, task_id, status=ExecutionStatus.COMPLETED, validity=ValidityStatus.VALID,
            output_evidence_id=output_evidence_id, validity_assessment=None,
        )

    def record_validity_assessments(
        self, snapshot: Workflow, assessments: dict[str, ValidityAssessment],
    ) -> None:
        with self._transaction(write=True) as connection:
            current = self._workflow(connection, snapshot.id)
            if current != snapshot:
                raise ValueError("workflow changed during validity assessment")
            if not assessments.keys() <= {task.id for task in current.tasks}:
                raise ValueError("assessment refers to an unknown task")
            tasks = tuple(
                Task.model_validate(task.model_dump() | {
                    "validity": assessments[task.id].validity, "validity_assessment": assessments[task.id],
                }) if task.id in assessments else task
                for task in current.tasks
            )
            self._save_workflow(connection, current.model_copy(update={"tasks": tasks}))

    @staticmethod
    def _append_evidence(connection: sqlite3.Connection, workflow_id: str, evidence: Evidence) -> int:
        return _put_once(
            connection, "INSERT INTO evidence(workflow_id, evidence_id, payload) VALUES (?, ?, ?)",
            (workflow_id, evidence.id, _safe_json(evidence)),
        )

    def append_evidence(self, workflow_id: str, evidence: Evidence) -> int:
        with self._transaction(write=True) as connection:
            return self._append_evidence(connection, workflow_id, evidence)

    def evidence_history(self, workflow_id: str) -> tuple[Evidence, ...]:
        with self._transaction() as connection:
            self._workflow(connection, workflow_id)
            rows = connection.execute(
                "SELECT payload FROM evidence WHERE workflow_id = ? ORDER BY sequence", (workflow_id,)
            )
            return tuple(Evidence.model_validate_json(row["payload"]) for row in rows)

    def record_artifact_observation(
        self, workflow_id: str, evidence: Evidence, artifact: Artifact | None = None
    ) -> int:
        if evidence.presence == ArtifactPresence.PRESENT:
            if artifact is None or artifact.id != evidence.artifact.artifact_id:
                raise ValueError("present observation requires the matching artifact revision")
            if artifact.observed_at != evidence.observed_at:
                raise ValueError("artifact revision and evidence must share an observation timestamp")
            if any(name not in artifact.fields or artifact.fields[name] != value
                   for name, value in evidence.observed_values.items()):
                raise ValueError("artifact revision and evidence disagree on observed fields")
        elif artifact is not None:
            raise ValueError("missing observation cannot contain an artifact revision")
        with self._transaction(write=True) as connection:
            sequence = self._append_evidence(connection, workflow_id, evidence)
            connection.execute(
                "INSERT INTO artifact_observations VALUES (?, ?)",
                (sequence, _safe_json(artifact) if artifact is not None else None),
            )
            return sequence

    def artifact_history(self, workflow_id: str, artifact_id: str) -> tuple[ArtifactObservation, ...]:
        with self._transaction() as connection:
            self._workflow(connection, workflow_id)
            rows = connection.execute(
                """SELECT e.payload, a.artifact FROM artifact_observations a
                   JOIN evidence e ON e.sequence = a.evidence_sequence
                   WHERE e.workflow_id = ? AND json_extract(e.payload, '$.artifact.artifact_id') = ?
                   ORDER BY e.sequence""",
                (workflow_id, artifact_id),
            )
            return tuple(
                ArtifactObservation(
                    evidence=Evidence.model_validate_json(row["payload"]),
                    artifact=Artifact.model_validate_json(row["artifact"]) if row["artifact"] else None,
                )
                for row in rows
            )

    def append_decision(self, workflow_id: str, decision: RecoveryDecision) -> int:
        with self._transaction(write=True) as connection:
            return _put_once(
                connection, "INSERT INTO decisions(workflow_id, recorded_at, payload) VALUES (?, ?, ?)",
                (workflow_id, _now().isoformat(), _safe_json(decision)),
            )

    def decision_history(self, workflow_id: str) -> tuple[LoggedDecision, ...]:
        with self._transaction() as connection:
            self._workflow(connection, workflow_id)
            rows = connection.execute(
                "SELECT sequence, recorded_at, payload FROM decisions WHERE workflow_id = ? ORDER BY sequence",
                (workflow_id,),
            )
            return tuple(
                LoggedDecision(
                    sequence=row["sequence"], recorded_at=row["recorded_at"],
                    decision=RecoveryDecision.model_validate_json(row["payload"]),
                )
                for row in rows
            )

    def record_intent(self, request: ToolRequest) -> None:
        operation = request.operation
        if operation.attempt != 1:
            raise ValueError("an intent starts with attempt 1")
        with self._transaction(write=True) as connection:
            workflow = self._workflow(connection, operation.workflow_id)
            task = next((task for task in workflow.tasks if task.id == operation.task_id), None)
            if task is None:
                raise KeyError(operation.task_id)
            self._require_effect_target(task, request)
            _put_once(
                connection, "INSERT INTO intents VALUES (?, ?, ?, ?)",
                (workflow.id, operation.logical_operation_id, _safe_json(request), _now().isoformat()),
            )

    @staticmethod
    def _require_effect_target(task: Task, request: ToolRequest) -> None:
        if task.risk == RiskClassification.EXTERNAL_EFFECT and request.effect_target is None:
            raise ValueError("external dispatch requires a canonical effect target")

    @staticmethod
    def _attempts(
        connection: sqlite3.Connection, workflow_id: str | None, operation_id: str | None = None,
        *, conflicting_only: bool = False,
    ) -> tuple[AttemptRecord, ...]:
        rows = connection.execute(
            """SELECT i.payload AS request, a.attempt, a.dispatched_at, a.outcome, v.payload AS verified
               FROM attempts a JOIN intents i USING (workflow_id, operation_id)
               LEFT JOIN verifications v USING (workflow_id, operation_id, attempt)
               WHERE (? IS NULL OR a.workflow_id = ?) AND (? IS NULL OR a.operation_id = ?)
                 AND (NOT ? OR json_extract(v.payload, '$.status') = ? OR
                      (v.payload IS NULL AND coalesce(json_extract(a.outcome, '$.status'), '') <> ?))
               ORDER BY a.workflow_id, a.operation_id, a.attempt""",
            (workflow_id, workflow_id, operation_id, operation_id,
             conflicting_only, EffectVerification.APPLIED, ToolOutcomeStatus.CONFIRMED_FAILURE),
        )
        records = []
        for row in rows:
            intent = ToolRequest.model_validate_json(row["request"])
            identity = intent.operation.model_copy(update={"attempt": row["attempt"]})
            records.append(AttemptRecord(
                request=intent.model_copy(update={"operation": identity}),
                dispatched_at=row["dispatched_at"],
                outcome=ToolOutcome.model_validate_json(row["outcome"]) if row["outcome"] else None,
                verification=VerifiedEffect.model_validate_json(row["verified"]) if row["verified"] else None,
            ))
        return tuple(records)

    def record_dispatch(self, request: ToolRequest) -> None:
        """Commit a dispatch marker before the adapter may be called."""
        identity = request.operation
        key = (identity.workflow_id, identity.logical_operation_id)
        with self._transaction(write=True) as connection:
            row = connection.execute(
                "SELECT payload FROM intents WHERE workflow_id = ? AND operation_id = ?", key
            ).fetchone()
            if row is None:
                raise ValueError("dispatch requires a durable intent")
            intent = ToolRequest.model_validate_json(row["payload"])
            first_attempt = identity.model_copy(update={"attempt": 1})
            if request.model_copy(update={"operation": first_attempt}) != intent:
                raise ValueError("dispatch must match recorded intent")
            attempts = self._attempts(connection, *key)
            if identity.attempt != len(attempts) + 1:
                raise ValueError("dispatch attempts must be consecutive")
            if attempts:
                previous = attempts[-1]
                if not _settled(previous) or (
                    previous.verification and previous.verification.status == EffectVerification.APPLIED
                ):
                    raise ValueError("prior dispatch must be confirmed to have had no effect")
            workflow = self._workflow(connection, identity.workflow_id)
            call_count = connection.execute(
                "SELECT COUNT(*) FROM attempts WHERE workflow_id = ?", (workflow.id,),
            ).fetchone()[0]
            if call_count >= workflow.budget.max_tool_calls:
                raise ValueError("tool call budget exhausted")
            task = next(task for task in workflow.tasks if task.id == identity.task_id)
            self._require_effect_target(task, request)
            if request.effect_target is not None:
                self._check_effect_conflicts(connection, request)
            connection.execute(
                "INSERT INTO attempts VALUES (?, ?, ?, ?, NULL)",
                (*key, identity.attempt, _now().isoformat()),
            )

    def _check_effect_conflicts(self, connection: sqlite3.Connection, request: ToolRequest) -> None:
        for attempt in self._attempts(connection, None, conflicting_only=True):
            prior = attempt.request
            if prior.effect_target == request.effect_target:
                if not _settled(attempt):
                    raise ValueError("effect target has an unresolved dispatch")
                raise ValueError("effect target already has a verified applied effect")
            if prior.effect_target is None:
                if _settled(attempt):
                    if (prior.operation.workflow_id, prior.operation.task_id) == (
                        request.operation.workflow_id, request.operation.task_id
                    ):
                        raise ValueError("task has a legacy verified applied effect")
                    continue
                # Pre-correction external records have no target. Their overlap cannot be ruled out.
                workflow = self._workflow(connection, prior.operation.workflow_id)
                if any(task.id == prior.operation.task_id and task.risk == RiskClassification.EXTERNAL_EFFECT
                       for task in workflow.tasks):
                    raise ValueError("legacy external dispatch has an unresolved effect target")

    def intent_history(self, workflow_id: str) -> tuple[IntentRecord, ...]:
        with self._transaction() as connection:
            self._workflow(connection, workflow_id)
            rows = connection.execute(
                "SELECT payload, recorded_at FROM intents WHERE workflow_id = ? ORDER BY rowid",
                (workflow_id,),
            )
            return tuple(
                IntentRecord(
                    request=ToolRequest.model_validate_json(row["payload"]), recorded_at=row["recorded_at"],
                )
                for row in rows
            )

    def attempt_history(self, workflow_id: str) -> tuple[AttemptRecord, ...]:
        with self._transaction() as connection:
            self._workflow(connection, workflow_id)
            return self._attempts(connection, workflow_id)

    def record_outcome(self, outcome: ToolOutcome) -> None:
        identity = outcome.operation
        with self._transaction(write=True) as connection:
            attempt = self._find_attempt(connection, identity)
            if attempt.outcome is not None or attempt.verification is not None:
                raise ValueError("dispatch already has an outcome or verification")
            for observation in outcome.observations:
                if observation.operation_id not in (None, identity.logical_operation_id):
                    raise ValueError("outcome evidence refers to a different operation")
                self._append_evidence(connection, identity.workflow_id, observation)
            connection.execute(
                "UPDATE attempts SET outcome = ? WHERE workflow_id = ? AND operation_id = ? AND attempt = ?",
                (_safe_json(outcome), identity.workflow_id, identity.logical_operation_id, identity.attempt),
            )

    def _find_attempt(self, connection: sqlite3.Connection, identity: OperationIdentity) -> AttemptRecord:
        attempts = self._attempts(connection, identity.workflow_id, identity.logical_operation_id)
        attempt = next((item for item in attempts if item.request.operation == identity), None)
        if attempt is None:
            raise ValueError("no matching dispatch")
        return attempt

    def _check_readback_origin(
        self, connection: sqlite3.Connection, attempt: AttemptRecord, evidence: Evidence,
    ) -> None:
        origin = evidence.readback_origin
        if origin is None:
            return
        identity = attempt.request.operation
        if (origin.workflow_id, origin.logical_operation_id) == (
            identity.workflow_id, identity.logical_operation_id,
        ):
            raise ValueError("effect requires an independent read-back operation")
        attempts = self._attempts(connection, origin.workflow_id)
        for probe in attempts:
            if (
                probe.request.operation.logical_operation_id != origin.logical_operation_id
                or probe.request.operation.attempt != origin.attempt or probe.request.tool != origin.tool
                or probe.outcome is None or probe.outcome.status != ToolOutcomeStatus.REPORTED_SUCCESS
                or probe.dispatched_at < attempt.dispatched_at
            ):
                continue
            if any(
                item.id == origin.evidence_id and item.readback_origin is None
                and item.model_copy(update={
                    "id": evidence.id, "operation_id": evidence.operation_id, "readback_origin": origin,
                }) == evidence
                for item in probe.outcome.observations
            ):
                if any(
                    candidate is not probe and candidate.request.tool == origin.tool
                    and candidate.request.arguments == probe.request.arguments
                    and candidate.dispatched_at >= probe.dispatched_at
                    for candidate in attempts
                ):
                    raise ValueError("effect read-back was superseded by another probe")
                return
        raise ValueError("effect evidence does not match a durable read-back")

    def record_verified_effect(
        self, identity: OperationIdentity, status: EffectVerification, evidence_ids: tuple[str, ...]
    ) -> None:
        status = EffectVerification(status)
        verifier = self._effect_verifier
        if verifier is None:
            raise ValueError("effect verification requires a trusted verifier")
        if not evidence_ids or len(set(evidence_ids)) != len(evidence_ids):
            raise ValueError("verification requires distinct evidence IDs")
        with self._transaction(write=True) as connection:
            attempt = self._find_attempt(connection, identity)
            if attempt.verification is not None:
                raise ValueError("dispatch already has an effect verification")
            if status == EffectVerification.APPLIED and attempt.outcome and (
                attempt.outcome.status == ToolOutcomeStatus.CONFIRMED_FAILURE
            ):
                raise ValueError("verified effect contradicts confirmed failure")
            now = _now()
            observations = []
            response_observations = attempt.outcome.observations if attempt.outcome else ()
            response_ids = {item.id for item in response_observations}
            response_sources = {(item.source, item.observation_id) for item in response_observations}
            for evidence_id in evidence_ids:
                if evidence_id in response_ids:
                    raise ValueError("dispatch response cannot verify its own effect")
                row = connection.execute(
                    "SELECT payload FROM evidence WHERE workflow_id = ? AND evidence_id = ?",
                    (identity.workflow_id, evidence_id),
                ).fetchone()
                if row is None:
                    raise ValueError("verification evidence is missing from this workflow")
                evidence = Evidence.model_validate_json(row["payload"])
                if (evidence.source, evidence.observation_id) in response_sources:
                    raise ValueError("dispatch response cannot verify its own effect")
                if evidence.operation_id != identity.logical_operation_id or not (
                    attempt.dispatched_at <= evidence.observed_at <= now
                ):
                    raise ValueError("verification requires evidence for this operation after dispatch")
                if evidence.fresh_until is not None and evidence.fresh_until <= now:
                    raise ValueError("verification evidence is stale")
                self._check_readback_origin(connection, attempt, evidence)
                observations.append(evidence)
            if verifier(attempt, tuple(observations)) is not status:
                raise ValueError("trusted verifier did not authorize the finding")
            verification = VerifiedEffect(status=status, evidence_ids=evidence_ids, verified_at=now)
            _put_once(
                connection, "INSERT INTO verifications VALUES (?, ?, ?, ?)",
                (identity.workflow_id, identity.logical_operation_id, identity.attempt, _safe_json(verification)),
            )

    @staticmethod
    def _unsafe_overlay(workflow: Workflow, blocked: set[str], reverify: set[str]) -> Workflow:
        tasks = []
        for task in workflow.tasks:
            if task.id in blocked:
                task = task.model_copy(update={"status": ExecutionStatus.BLOCKED, "validity": ValidityStatus.UNCERTAIN})
            elif task.id in reverify or task.status == ExecutionStatus.COMPLETED or task.validity == ValidityStatus.VALID:
                task = task.model_copy(update={"status": ExecutionStatus.VERIFYING, "validity": ValidityStatus.UNCERTAIN})
            tasks.append(task)
        return workflow.model_copy(update={"tasks": tuple(tasks)})

    def load_for_restart(self, workflow_id: str) -> RestartState:
        with self._transaction() as connection:
            workflow = self._workflow(connection, workflow_id)
            attempts = self._attempts(connection, workflow_id)
            unresolved = tuple(item for item in attempts if not _settled(item))
            blocked = {item.request.operation.task_id for item in unresolved}
            return RestartState(
                workflow=self._unsafe_overlay(workflow, blocked, self._applied_tasks(attempts)),
                unresolved_attempts=unresolved,
            )

    @staticmethod
    def _applied_tasks(attempts: tuple[AttemptRecord, ...]) -> set[str]:
        return {
            item.request.operation.task_id for item in attempts
            if item.verification is not None and item.verification.status == EffectVerification.APPLIED
        }

    def create_checkpoint(self, workflow_id: str) -> Checkpoint:
        with self._transaction(write=True) as connection:
            workflow = self._workflow(connection, workflow_id)
            return self._save_checkpoint(connection, workflow, self._attempts(connection, workflow_id))

    @staticmethod
    def _save_checkpoint(
        connection: sqlite3.Connection, workflow: Workflow, attempts: tuple[AttemptRecord, ...]
    ) -> Checkpoint:
        now = _now()
        sequence = _put_once(
            connection, """INSERT INTO checkpoints(workflow_id, snapshot, attempt_state, created_at)
                           VALUES (?, ?, ?, ?)""",
            (
                workflow.id, _safe_json(workflow),
                json.dumps([_safe_json(attempt) for attempt in attempts]), now.isoformat(),
            ),
        )
        return Checkpoint(sequence=sequence, workflow=workflow, created_at=now)

    def restore_checkpoint(self, workflow_id: str, sequence: int) -> RestartState:
        with self._transaction(write=True) as connection:
            row = connection.execute(
                "SELECT snapshot, attempt_state FROM checkpoints WHERE workflow_id = ? AND sequence = ?",
                (workflow_id, sequence),
            ).fetchone()
            if row is None:
                raise KeyError((workflow_id, sequence))
            snapshot = Workflow.model_validate_json(row["snapshot"])
            attempts = self._attempts(connection, workflow_id)
            checkpoint_attempts = (
                AttemptRecord.model_validate_json(value) for value in json.loads(row["attempt_state"])
            )
            previous = {
                item.request.operation.model_dump_json(): item for item in checkpoint_attempts
            }
            unresolved = tuple(item for item in attempts if not _settled(item))
            blocked = {item.request.operation.task_id for item in unresolved}
            changed = {
                item.request.operation.task_id for item in attempts
                if previous.get(item.request.operation.model_dump_json()) != item
            }
            restored = self._unsafe_overlay(snapshot, blocked, changed | self._applied_tasks(attempts))
            current = self._workflow(connection, workflow_id)
            if current != snapshot and current != restored:
                self._save_checkpoint(connection, current, attempts)
            self._save_workflow(connection, restored)
            return RestartState(workflow=restored, unresolved_attempts=unresolved)

    def checkpoint_history(self, workflow_id: str) -> tuple[Checkpoint, ...]:
        with self._transaction() as connection:
            self._workflow(connection, workflow_id)
            rows = connection.execute(
                "SELECT sequence, snapshot, created_at FROM checkpoints WHERE workflow_id = ? ORDER BY sequence",
                (workflow_id,),
            )
            return tuple(
                Checkpoint(
                    sequence=row["sequence"], workflow=Workflow.model_validate_json(row["snapshot"]),
                    created_at=row["created_at"],
                )
                for row in rows
            )
