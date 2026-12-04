"""Conservative, simulator-only contracts for experimental recovery adapters."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

Value = str | int | bool
Fields = tuple[tuple[str, Value], ...]


@dataclass(frozen=True)
class ArtifactRead:
    target: str
    revision: int
    fields: Fields | None
    damage_marker: str | None


@dataclass(frozen=True)
class RepairGrant:
    target: str
    damage_marker: str
    expected_damaged: Fields
    patch: Fields
    reconstruct_deleted: bool = False


class ArtifactPort(Protocol):
    def read(self, target: str) -> ArtifactRead: ...
    def compare_and_repair(self, observed: ArtifactRead, grant: RepairGrant) -> bool: ...


def eligible_repair(observed: ArtifactRead, grant: RepairGrant) -> bool:
    damaged = dict(grant.expected_damaged)
    patch = dict(grant.patch)
    if (observed.target != grant.target or not grant.damage_marker
            or observed.damage_marker != grant.damage_marker or not patch
            or len(patch) != len(grant.patch) or len(damaged) != len(grant.expected_damaged)):
        return False
    if observed.fields is None:
        return grant.reconstruct_deleted and not damaged
    current = dict(observed.fields)
    return set(patch) <= damaged.keys() and all(
        key in current and current[key] == value for key, value in damaged.items()
    )


def repair(port: ArtifactPort, grant: RepairGrant) -> bool:
    before = port.read(grant.target)
    if not eligible_repair(before, grant) or not port.compare_and_repair(before, grant):
        return False
    after = port.read(grant.target)
    expected = dict(before.fields or ()) | dict(grant.patch)
    return (after.target == before.target and after.revision > before.revision and after.fields is not None
            and dict(after.fields) == expected)


class Finding(StrEnum):
    APPLIED = "applied"
    NOT_APPLIED = "not_applied"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Intent:
    operation: str
    idempotency_key: str
    target: str
    irreversible: bool


@dataclass(frozen=True)
class Receipt:
    operation: str
    idempotency_key: str
    target: str
    finding: Finding


@dataclass(frozen=True)
class EffectRead:
    target: str
    operation: str | None


class EffectPort(Protocol):
    def lookup(self, intent: Intent) -> Receipt | None: ...
    def read_target(self, target: str) -> EffectRead: ...
    def retry(self, intent: Intent) -> bool: ...


def reconcile(port: EffectPort, intent: Intent) -> Finding:
    receipt = port.lookup(intent)
    readback = port.read_target(intent.target)
    if (receipt is None or (receipt.operation, receipt.idempotency_key, receipt.target)
            != (intent.operation, intent.idempotency_key, intent.target) or readback.target != intent.target):
        return Finding.UNKNOWN
    if receipt.finding is Finding.APPLIED and readback.operation == intent.operation:
        return Finding.APPLIED
    if receipt.finding is Finding.NOT_APPLIED and readback.operation is None:
        return Finding.NOT_APPLIED
    return Finding.UNKNOWN


def safe_retry(port: EffectPort, intent: Intent) -> bool:
    # Confirm the same operation afresh. The adapter must atomically check
    # the receipt, authorization and idempotency key again at the write.
    if intent.irreversible or reconcile(port, intent) is not Finding.NOT_APPLIED:
        return False
    if not port.retry(intent):
        return False
    return reconcile(port, intent) is Finding.APPLIED
