"""Reconstruct an input expectation from its durable, previously verified evidence."""

from backend.state.schemas import ArtifactPresence, DependencyBasis, Evidence

from .checks import ArtifactCheck
from .observations import readback_matches


def dependency_expectation(basis: DependencyBasis, evidence: Evidence | None) -> ArtifactCheck | None:
    if (
        evidence is None or evidence.presence is not ArtifactPresence.PRESENT
        or not readback_matches(evidence, app=basis.app, object_id=basis.object_id)
        or not set(basis.reference.fields) <= evidence.observed_values.keys()
    ):
        return None
    revision = evidence.observed_identity
    whole = not basis.reference.fields
    return ArtifactCheck(
        reference=basis.reference, app=basis.app, object_id=basis.object_id, producer_task_id=basis.producer_task_id,
        expected_version=revision.version if whole else None,
        expected_fingerprint=revision.fingerprint if whole else None,
        expected_values={name: evidence.observed_values[name] for name in basis.reference.fields},
        predicates=basis.predicates,
    )
