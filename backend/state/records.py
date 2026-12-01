"""Typed runtime records for durable state and restart inspection."""

import json
from enum import StrEnum

from pydantic import AwareDatetime

from .schemas import (
    Artifact,
    Evidence,
    Identifier,
    PositiveCount,
    RecoveryDecision,
    Schema,
    ToolOutcome,
    ToolRequest,
    Workflow,
)


class EffectVerification(StrEnum):
    APPLIED = "applied"
    NOT_APPLIED = "not_applied"


class VerifiedEffect(Schema):
    status: EffectVerification
    evidence_ids: tuple[Identifier, ...]
    verified_at: AwareDatetime


class IntentRecord(Schema):
    request: ToolRequest
    recorded_at: AwareDatetime


class AttemptRecord(Schema):
    request: ToolRequest
    dispatched_at: AwareDatetime
    outcome: ToolOutcome | None = None
    verification: VerifiedEffect | None = None


class ArtifactObservation(Schema):
    evidence: Evidence
    artifact: Artifact | None = None

    def changed_fields(
        self, previous: "ArtifactObservation", fields: tuple[str, ...]
    ) -> frozenset[str] | None:
        """Compare observed values for one object. None means insufficient evidence."""
        if self.artifact is None or previous.artifact is None:
            return None
        current = self.artifact
        prior = previous.artifact
        if (current.id, current.app, current.object_id) != (prior.id, prior.app, prior.object_id):
            return None
        before = previous.evidence.observed_values
        after = self.evidence.observed_values
        if not fields or any(field not in before or field not in after for field in fields):
            return None
        return frozenset(
            field for field in fields
            if json.dumps(before[field], sort_keys=True) != json.dumps(after[field], sort_keys=True)
        )


class Checkpoint(Schema):
    sequence: PositiveCount
    workflow: Workflow
    created_at: AwareDatetime


class RestartState(Schema):
    workflow: Workflow
    unresolved_attempts: tuple[AttemptRecord, ...]


class LoggedDecision(Schema):
    sequence: PositiveCount
    recorded_at: AwareDatetime
    decision: RecoveryDecision
