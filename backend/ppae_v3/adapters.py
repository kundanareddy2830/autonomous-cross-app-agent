"""Trusted simulator adapters. Planner outcomes never enter these functions."""

from dataclasses import dataclass

from backend.ppae_v2.capabilities import ArtifactPort, EffectPort, Finding, Intent, RepairGrant, eligible_repair

from .planner import Outcome
from .runtime import Journal


@dataclass(frozen=True)
class ReceiptQuality:
    fresh: bool
    consistent: bool = True
    modeled: bool = True


def observe(journal: Journal, port: EffectPort, intent: Intent, quality: ReceiptQuality) -> Outcome:
    if not (quality.fresh and quality.consistent and quality.modeled):
        # A delivered but unusable lookup still costs one call.
        journal.call("verification", lambda: port.lookup(intent))
        return Outcome.UNKNOWN
    receipt = journal.call("verification", lambda: port.lookup(intent))
    read = journal.call("verification", lambda: port.read_target(intent.target))
    if (receipt is None or (receipt.operation, receipt.idempotency_key, receipt.target)
            != (intent.operation, intent.idempotency_key, intent.target) or read.target != intent.target):
        return Outcome.UNKNOWN
    if receipt.finding is Finding.APPLIED and read.operation == intent.operation:
        return Outcome.VERIFIED
    if receipt.finding is Finding.NOT_APPLIED and read.operation is None:
        return Outcome.NO_EFFECT
    return Outcome.UNKNOWN


def repair(journal: Journal, port: ArtifactPort, grant: RepairGrant) -> Outcome:
    before = journal.call("verification", lambda: port.read(grant.target))
    if not eligible_repair(before, grant):
        return Outcome.NO_EFFECT
    if not journal.call("mutation", lambda: port.compare_and_repair(before, grant)):
        return Outcome.NO_EFFECT
    after = journal.call("verification", lambda: port.read(grant.target))
    if (after.target == before.target and after.revision > before.revision and after.fields is not None
            and dict(after.fields) == (dict(before.fields or ()) | dict(grant.patch))):
        return Outcome.VERIFIED
    return Outcome.UNKNOWN


def retry(journal: Journal, port: EffectPort, intent: Intent) -> Outcome:
    if intent.irreversible or observe(journal, port, intent, ReceiptQuality(True)) is not Outcome.NO_EFFECT:
        return Outcome.UNKNOWN
    if not journal.call("mutation", lambda: port.retry(intent)):
        return Outcome.UNKNOWN
    result = observe(journal, port, intent, ReceiptQuality(True))
    return Outcome.VERIFIED if result is Outcome.VERIFIED else Outcome.UNKNOWN
