"""Standalone verification service. Callers perform adapter reads before invoking it."""

from collections.abc import Mapping
from datetime import datetime

from pydantic import ValidationError

from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.world import SimulatedRejection, fingerprint, provider_id, summarize_report
from backend.state.records import AttemptRecord, EffectVerification
from backend.state.schemas import (
    ArtifactPresence, ArtifactReference, Evidence, OperationIdentity, ReadBackOrigin, ToolOutcomeStatus,
    ValidityStatus,
)
from backend.state.store import StateStore

from .checks import ArtifactCheck, DEFAULT_PREDICATES, PredicateRule, VerificationFinding, evaluate
from .observations import ReadBack, VerificationReason, readback_matches, select_readback

_CREATES = {"drive.create", "sheets.create", "calendar.create", "gmail.draft"}
_UPDATES = {"drive.update", "sheets.update", "calendar.update"}
_OBJECT_READS = {"drive.read", "sheets.read", "calendar.read", "gmail.read", "python.read"}


def _unknown(reason: VerificationReason) -> VerificationFinding:
    return VerificationFinding(ValidityStatus.UNCERTAIN, reason)


def _find(attempts: tuple[AttemptRecord, ...], operation: OperationIdentity) -> AttemptRecord:
    for attempt in attempts:
        if attempt.request.operation == operation:
            return attempt
    raise ValueError("no durable attempt matches the operation")


def authorize_simulated_effect(
    attempt: AttemptRecord, observations: tuple[Evidence, ...],
) -> EffectVerification | None:
    """StateStore callback. Only accept simulator send findings backed by linked reads."""
    request = attempt.request
    draft_id = request.arguments.get("object_id")
    if (
        request.tool != "gmail.send" or not isinstance(draft_id, str)
        or request.effect_target != f"sim/gmail.send/{draft_id}" or not observations
    ):
        return None
    interpretations = set()
    for item in observations:
        origin = item.readback_origin
        if (
            origin is None or origin.tool != "gmail.read"
            or origin.workflow_id != request.operation.workflow_id
            or item.source != "sim:gmail.read" or item.fresh_until is None
            or item.presence is not ArtifactPresence.PRESENT
            or not readback_matches(item, app="gmail", object_id=draft_id)
        ):
            return None
        status = item.observed_values.get("status")
        if status == "sent":
            interpretations.add(EffectVerification.APPLIED)
        elif status == "draft":
            interpretations.add(EffectVerification.NOT_APPLIED)
        else:
            return None
    return next(iter(interpretations)) if len(interpretations) == 1 else None


class RuntimeVerifier:
    def __init__(self, predicates: Mapping[str, PredicateRule] | None = None) -> None:
        self._predicates = DEFAULT_PREDICATES | (predicates or {})
        self._registry = simulator_registry()

    def verify_artifact(
        self, store: StateStore, workflow_id: str, check: ArtifactCheck, *, as_of: datetime,
    ) -> VerificationFinding:
        attempts = store.attempt_history(workflow_id)
        return self._verify(workflow_id, check, attempts, as_of=as_of)

    def _verify(
        self, workflow_id: str, check: ArtifactCheck, attempts: tuple[AttemptRecord, ...], *,
        as_of: datetime, after: AttemptRecord | None = None,
    ) -> VerificationFinding:
        if check.reference.artifact_id != check.object_id:
            return VerificationFinding(ValidityStatus.INVALID, VerificationReason.OUTPUT_MISMATCH)
        observed, reason = select_readback(attempts, app=check.app, object_id=check.object_id, as_of=as_of, after=after)
        if observed is None:
            return _unknown(reason)
        evidence = observed.evidence
        if reason is not VerificationReason.VERIFIED:
            return VerificationFinding(
                ValidityStatus.UNCERTAIN, reason, (evidence.id,), evidence.observed_at, evidence.fresh_until,
            )
        return evaluate(workflow_id, check, evidence, self._predicates)

    def verify_postconditions(
        self, store: StateStore, operation: OperationIdentity, *, as_of: datetime,
    ) -> VerificationFinding:
        attempts = store.attempt_history(operation.workflow_id)
        attempt = _find(attempts, operation)
        task = next(
            item for item in store.load_workflow(operation.workflow_id).tasks if item.id == operation.task_id
        )
        expected = self._expected_output(attempt, attempts, as_of)
        if expected is None:
            return _unknown(VerificationReason.UNSUPPORTED_OUTPUT)
        if task.tool != attempt.request.tool or len(task.outputs) != 1 or task.outputs[0].artifact_id != expected.object_id:
            return VerificationFinding(ValidityStatus.INVALID, VerificationReason.OUTPUT_MISMATCH)
        # The tool's observed response, and the planner's output declaration, cannot supply expected values.
        check = ArtifactCheck.model_validate(expected.model_dump() | {
            "reference": task.outputs[0], "producer_task_id": task.id, "predicates": task.postconditions,
        })
        return self._verify(operation.workflow_id, check, attempts, as_of=as_of, after=attempt)

    def _expected_output(
        self, attempt: AttemptRecord, attempts: tuple[AttemptRecord, ...], as_of: datetime,
    ) -> ArtifactCheck | None:
        request = attempt.request
        tool = request.tool
        try:
            args = self._registry.validate_arguments(tool, request.arguments).model_dump(mode="json")
        except (KeyError, ValidationError):
            return None
        app = tool.split(".", 1)[0]
        version = None
        presence = ArtifactPresence.PRESENT
        values = {}
        if tool in _CREATES:
            object_id = provider_id(app, args["creation_key"])
            values = {name: value for name, value in args.items() if name != "creation_key"}
            if tool == "gmail.draft":
                values["status"] = "draft"
            elif tool == "calendar.create":
                values["status"] = "scheduled"
        elif tool in _UPDATES:
            object_id = args["object_id"]
            values = {name: value for name, value in args.items()
                      if name not in {"object_id", "expected_version"} and value is not None}
        elif tool in {"drive.delete", "calendar.cancel", "gmail.send"}:
            object_id = args["object_id"]
            if tool == "drive.delete":
                presence = ArtifactPresence.MISSING
            else:
                values["status"] = "canceled" if tool == "calendar.cancel" else "sent"
        elif tool in {"files.read", "files.write"}:
            object_id = provider_id("files", args["path"])
            values["path"] = args["path"]
            if tool == "files.write":
                values["text"] = args["text"]
        elif tool in _OBJECT_READS:
            object_id = args["object_id"]
        elif tool == "python.summarize":
            report_id = args["report_id"]
            source, reason = select_readback(attempts, app="drive", object_id=report_id, as_of=as_of, after=attempt)
            if source is None or reason is not VerificationReason.VERIFIED or (
                source.evidence.presence is not ArtifactPresence.PRESENT
            ):
                return None
            text = source.evidence.observed_values.get("text")
            title = source.evidence.observed_values.get("title")
            if not isinstance(text, str) or not isinstance(title, str):
                return None
            try:
                rows, total = summarize_report(text)
            except SimulatedRejection:
                return None
            object_id = provider_id("python", f"summary:{report_id}")
            version = source.evidence.observed_identity.version
            values = {"title": f"Summary of {title}", "rows": rows, "total": total, "source_ids": [report_id]}
        else:
            return None
        return ArtifactCheck(
            reference=ArtifactReference(artifact_id=object_id), app=app, object_id=object_id,
            expected_presence=presence, expected_values=values, expected_version=version,
        )

    def reconcile_effect(
        self, store: StateStore, operation: OperationIdentity, *, as_of: datetime,
    ) -> EffectVerification | None:
        """Record a conclusive Gmail send read-back. Never dispatches or schedules retry."""
        attempts = store.attempt_history(operation.workflow_id)
        attempt = _find(attempts, operation)
        draft_id = attempt.request.arguments.get("object_id")
        if (
            attempt.request.tool != "gmail.send" or not isinstance(draft_id, str)
            or attempt.verification is not None
            or (attempt.outcome is not None and attempt.outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE)
        ):
            return None
        observed, reason = select_readback(attempts, app="gmail", object_id=draft_id, as_of=as_of, after=attempt)
        if observed is None or reason is not VerificationReason.VERIFIED:
            return None
        return self._persist_effect(store, attempt, observed)

    @staticmethod
    def _persist_effect(store: StateStore, attempt: AttemptRecord, observed: ReadBack) -> EffectVerification | None:
        operation = attempt.request.operation
        origin = ReadBackOrigin(
            workflow_id=observed.operation.workflow_id, tool=observed.tool,
            logical_operation_id=observed.operation.logical_operation_id, attempt=observed.operation.attempt,
            evidence_id=observed.evidence.id,
        )
        linked = observed.evidence.model_copy(update={
            "id": "verify-e-" + fingerprint([operation.model_dump(mode="json"), origin.model_dump(mode="json")]),
            "operation_id": operation.logical_operation_id, "readback_origin": origin,
        })
        decision = authorize_simulated_effect(attempt, (linked,))
        if decision is None:
            return None
        existing = next((item for item in store.evidence_history(operation.workflow_id) if item.id == linked.id), None)
        if existing is None:
            store.append_evidence(operation.workflow_id, linked)
        elif existing != linked:
            raise ValueError("linked read-back evidence does not match its stored record")
        store.record_verified_effect(operation, decision, (linked.id,))
        return decision
