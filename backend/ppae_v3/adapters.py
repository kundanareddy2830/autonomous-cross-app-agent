"""Trusted simulator adapters. Planner outcomes never enter these functions."""

from dataclasses import dataclass

from backend.ppae_v2.capabilities import (
    ArtifactPort, ArtifactRead, EffectPort, Finding as ReceiptFinding, Intent, Receipt,
    RepairGrant, eligible_repair,
)

from .evidence import Claim, Finding
from .planner import Outcome
from .runtime import Journal


@dataclass(frozen=True)
class ReceiptQuality:
    fresh: bool
    consistent: bool = True
    modeled: bool = True


def identity(intent: Intent) -> tuple[str, str, str]:
    return intent.operation, intent.idempotency_key, intent.target


def _receipt_finding(port: EffectPort, intent: Intent, receipt: Receipt | None) -> Outcome:
    read = port.read_target(intent.target)
    if (receipt is None or (receipt.operation, receipt.idempotency_key, receipt.target) != identity(intent)
            or read.target != intent.target):
        return Outcome.UNKNOWN
    if receipt.finding is ReceiptFinding.APPLIED and read.operation == intent.operation:
        return Outcome.VERIFIED
    if receipt.finding is ReceiptFinding.NOT_APPLIED and read.operation is None:
        return Outcome.NO_EFFECT
    return Outcome.UNKNOWN


def observe(journal: Journal, port: EffectPort, intent: Intent, quality: ReceiptQuality) -> Outcome:
    receipt = journal.call("verification", lambda: port.lookup(intent))
    if not (quality.fresh and quality.consistent and quality.modeled):
        return Outcome.UNKNOWN

    def verify() -> Finding:
        outcome = _receipt_finding(port, intent, receipt)
        claims = (Claim("calendar", intent.target),) if outcome is Outcome.VERIFIED else ()
        return Finding(outcome, claims, intent=identity(intent))

    return journal.attest("receipt+readback", intent.target, verify)


def repair(journal: Journal, port: ArtifactPort, grant: RepairGrant) -> Outcome:
    before: ArtifactRead | None = None

    def check_eligibility() -> Finding:
        nonlocal before
        before = port.read(grant.target)
        return Finding(Outcome.UNKNOWN if eligible_repair(before, grant) else Outcome.NO_EFFECT)

    if journal.attest("artifact-cas", grant.target, check_eligibility) is Outcome.NO_EFFECT:
        return Outcome.NO_EFFECT
    assert before is not None
    observed = before

    result = journal.attest("artifact-cas", grant.target, lambda: Finding(
        Outcome.UNKNOWN if port.compare_and_repair(observed, grant) else Outcome.NO_EFFECT
    ), role="mutation")
    if result is Outcome.NO_EFFECT:
        return result

    def verify() -> Finding:
        after = port.read(grant.target)
        if (after.target == observed.target and after.revision > observed.revision and after.fields is not None
                and dict(after.fields) == (dict(observed.fields or ()) | dict(grant.patch))):
            return Finding(Outcome.VERIFIED,
                           (Claim("body", grant.target, tuple(sorted(dict(grant.patch)))),),
                           revision=after.revision)
        return Finding(Outcome.UNKNOWN)

    return journal.attest("artifact-cas", grant.target, verify)


def retry(journal: Journal, port: EffectPort, intent: Intent) -> Outcome:
    if intent.irreversible:
        return Outcome.UNKNOWN
    receipt = journal.call("verification", lambda: port.lookup(intent))
    if journal.call("verification", lambda: _receipt_finding(port, intent, receipt)) is not Outcome.NO_EFFECT:
        return Outcome.UNKNOWN
    if not journal.call("mutation", lambda: port.retry(intent)):
        return Outcome.UNKNOWN
    result = observe(journal, port, intent, ReceiptQuality(True))
    return Outcome.VERIFIED if result is Outcome.VERIFIED else Outcome.UNKNOWN
