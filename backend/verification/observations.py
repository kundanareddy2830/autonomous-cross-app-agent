"""Trusted selection of fresh simulator read-back from durable runtime attempts."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from backend.environments.simulated.world import fingerprint, provider_id
from backend.state.records import AttemptRecord
from backend.state.schemas import ArtifactPresence, Evidence, OperationIdentity, ToolOutcomeStatus

_READ_TO_APP = {f"{app}.read": app for app in ("drive", "sheets", "calendar", "gmail", "files", "python")}


class VerificationReason(StrEnum):
    VERIFIED = "verified"
    NO_READBACK = "no_readback"
    STALE = "stale_observation"
    CONFLICTING = "conflicting_observations"
    PROVENANCE = "untrusted_observation_provenance"
    INSUFFICIENT = "insufficient_evidence"
    MISSING = "artifact_missing"
    PRESENCE_MISMATCH = "presence_mismatch"
    REVISION_MISMATCH = "revision_mismatch"
    FIELD_MISMATCH = "field_mismatch"
    PREDICATE_FALSE = "predicate_false"
    PREDICATE_UNKNOWN = "predicate_unknown"
    OUTPUT_MISMATCH = "unexpected_output_identity"
    UNSUPPORTED_OUTPUT = "unsupported_output"


@dataclass(frozen=True, slots=True)
class ReadBack:
    evidence: Evidence
    operation: OperationIdentity
    tool: str


def _requested_object(attempt: AttemptRecord) -> str | None:
    arguments = attempt.request.arguments
    if attempt.request.tool == "files.read":
        path = arguments.get("path")
        return provider_id("files", path) if isinstance(path, str) else None
    object_id = arguments.get("object_id")
    return object_id if isinstance(object_id, str) else None


def readback_matches(evidence: Evidence, *, app: str, object_id: str) -> bool:
    identity = evidence.observed_identity
    if (
        identity is None or evidence.artifact.artifact_id != object_id
        or (identity.app, identity.object_id) != (app, object_id)
        or evidence.artifact.fields
    ):
        return False
    if evidence.presence is ArtifactPresence.MISSING:
        return not evidence.observed_values and not (identity.version or identity.fingerprint)
    return bool(identity.version and identity.fingerprint == fingerprint(evidence.observed_values))


def _inspect(
    attempt: AttemptRecord, app: str, object_id: str, as_of: datetime,
) -> tuple[ReadBack | None, VerificationReason]:
    outcome = attempt.outcome
    if outcome is None or outcome.status is not ToolOutcomeStatus.REPORTED_SUCCESS or not outcome.observations:
        return None, VerificationReason.NO_READBACK
    if len(outcome.observations) != 1:
        return None, VerificationReason.CONFLICTING
    item = outcome.observations[0]
    operation = attempt.request.operation
    if (
        outcome.operation != operation or item.source != f"sim:{attempt.request.tool}"
        or item.operation_id != operation.logical_operation_id or item.readback_origin is not None
        or not readback_matches(item, app=app, object_id=object_id)
    ):
        return None, VerificationReason.PROVENANCE
    read = ReadBack(item, operation, attempt.request.tool)
    if (
        item.fresh_until is None or not item.observed_at <= as_of < item.fresh_until
        or item.observed_at < attempt.dispatched_at
    ):
        return read, VerificationReason.STALE
    return read, VerificationReason.VERIFIED


def select_readback(
    attempts: tuple[AttemptRecord, ...], *, app: str, object_id: str, as_of: datetime,
    after: AttemptRecord | None = None,
) -> tuple[ReadBack | None, VerificationReason]:
    if as_of.utcoffset() is None:
        raise ValueError("verification requires a timezone-aware time")

    relevant = sorted(
        (
            item for item in attempts
            if _READ_TO_APP.get(item.request.tool) == app and _requested_object(item) == object_id
            and (after is None or (
                item.request.operation.logical_operation_id != after.request.operation.logical_operation_id
                and item.dispatched_at >= after.dispatched_at
            ))
        ),
        key=lambda item: (item.dispatched_at, item.request.operation.logical_operation_id, item.request.operation.attempt),
    )
    if not relevant:
        return None, VerificationReason.NO_READBACK

    latest = relevant[-1]
    result, reason = _inspect(latest, app, object_id, as_of)
    if result is None or reason is not VerificationReason.VERIFIED:
        return None, reason
    current = result.evidence
    for item in reversed(relevant[:-1]):
        other, other_reason = _inspect(item, app, object_id, as_of)
        if other is None or other_reason is not VerificationReason.VERIFIED:
            if item.dispatched_at == latest.dispatched_at:
                return result, VerificationReason.CONFLICTING
            continue
        prior = other.evidence
        identity, prior_identity = current.observed_identity, prior.observed_identity
        if (
            prior.observed_at >= current.observed_at
            and (prior.presence != current.presence or prior_identity != identity)
        ) or (
            prior.presence is ArtifactPresence.PRESENT and current.presence is ArtifactPresence.PRESENT
            and prior_identity.version == identity.version and prior_identity.fingerprint != identity.fingerprint
        ):
            return result, VerificationReason.CONFLICTING
    return result, reason
