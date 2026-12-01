"""Deterministic checks that produce findings compatible with dependency readiness."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Self

from pydantic import JsonValue, Field, model_validator

from backend.agent.dependencies import InputVerification, StateIdentity
from backend.environments.simulated.world import fingerprint
from backend.state.schemas import ArtifactPresence, ArtifactReference, Evidence, Identifier, Schema, ValidityStatus

from .observations import VerificationReason

Predicate = Callable[[Evidence], bool | None]


@dataclass(frozen=True, slots=True)
class PredicateRule:
    evaluate: Predicate
    fields: frozenset[str] | None = None


class ArtifactCheck(Schema):
    reference: ArtifactReference
    app: Identifier
    object_id: Identifier
    producer_task_id: Identifier | None = None
    expected_presence: ArtifactPresence = ArtifactPresence.PRESENT
    expected_version: Identifier | None = None
    expected_fingerprint: Identifier | None = None
    expected_values: dict[Identifier, JsonValue] = Field(default_factory=dict)
    predicates: tuple[Identifier, ...] = ()

    @model_validator(mode="after")
    def validate_expectation(self) -> Self:
        if self.expected_presence is ArtifactPresence.MISSING and (
            self.expected_values or self.expected_version or self.expected_fingerprint
        ):
            raise ValueError("absence cannot require a revision or field values")
        return self


@dataclass(frozen=True, slots=True)
class VerificationFinding:
    validity: ValidityStatus
    reason: VerificationReason
    evidence_ids: tuple[str, ...] = ()
    observed_at: datetime | None = None
    fresh_until: datetime | None = None
    state: StateIdentity | None = None

    def as_input(self) -> InputVerification | None:
        if not self.evidence_ids or self.observed_at is None or self.fresh_until is None:
            return None
        return InputVerification(
            validity=self.validity, evidence_ids=self.evidence_ids, observed_at=self.observed_at,
            fresh_until=self.fresh_until, state=self.state,
        )


def _present(evidence: Evidence) -> bool:
    return evidence.presence is ArtifactPresence.PRESENT


DEFAULT_PREDICATES = {
    "exists": PredicateRule(_present, frozenset()),
    "is_current": PredicateRule(_present),
}


def evaluate(
    workflow_id: str, check: ArtifactCheck, evidence: Evidence, predicates: Mapping[str, PredicateRule],
) -> VerificationFinding:
    observed = evidence.observed_identity

    def finding(
        validity: ValidityStatus, reason: VerificationReason, state: StateIdentity | None = None,
    ) -> VerificationFinding:
        return VerificationFinding(
            validity, reason, (evidence.id,), evidence.observed_at, evidence.fresh_until, state,
        )

    if evidence.presence is not check.expected_presence:
        reason = VerificationReason.MISSING if not _present(evidence) else VerificationReason.PRESENCE_MISMATCH
        return finding(ValidityStatus.INVALID, reason)
    if observed is None:
        return finding(ValidityStatus.UNCERTAIN, VerificationReason.PROVENANCE)

    scope = set(check.reference.fields) | set(check.expected_values)
    use_revision = not check.reference.fields or bool(check.expected_version or check.expected_fingerprint)
    applicable_rules = []
    for name in check.predicates:
        rule = predicates.get(name)
        if rule is None:
            return finding(ValidityStatus.UNCERTAIN, VerificationReason.PREDICATE_UNKNOWN)
        if rule.fields is None:
            use_revision = True
        else:
            scope.update(rule.fields)
        applicable_rules.append(rule)

    if not scope <= evidence.observed_values.keys():
        return finding(ValidityStatus.UNCERTAIN, VerificationReason.INSUFFICIENT)
    answers = [rule.evaluate(evidence) for rule in applicable_rules]
    state = StateIdentity(
        subject=fingerprint({
            "workflow": workflow_id, "artifact": check.reference.artifact_id, "app": check.app,
            "object": check.object_id, "producer": check.producer_task_id,
            "scope": sorted(scope), "predicates": list(check.predicates),
            "expected_presence": check.expected_presence.value, "expected_values": check.expected_values,
            "expected_version": check.expected_version, "expected_fingerprint": check.expected_fingerprint,
        }),
        fingerprint=fingerprint({
            "presence": evidence.presence.value, "values": {name: evidence.observed_values[name] for name in scope},
            "version": observed.version if use_revision else None,
            "fingerprint": observed.fingerprint if use_revision else None, "predicates": answers,
        }),
    )
    if (
        (check.expected_version is not None and observed.version != check.expected_version)
        or (check.expected_fingerprint is not None and observed.fingerprint != check.expected_fingerprint)
    ):
        return finding(ValidityStatus.INVALID, VerificationReason.REVISION_MISMATCH, state)
    if any(fingerprint(evidence.observed_values[name]) != fingerprint(value)
           for name, value in check.expected_values.items()):
        return finding(ValidityStatus.INVALID, VerificationReason.FIELD_MISMATCH, state)
    if any(answer is False for answer in answers):
        return finding(ValidityStatus.INVALID, VerificationReason.PREDICATE_FALSE, state)
    if any(answer is not True for answer in answers):
        return finding(ValidityStatus.UNCERTAIN, VerificationReason.PREDICATE_UNKNOWN)
    return finding(ValidityStatus.VALID, VerificationReason.VERIFIED, state)
