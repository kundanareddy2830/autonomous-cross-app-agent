"""Small development fixtures for repair, reconciliation and recovery ordering."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
import json

from backend.environments.simulated.world import fingerprint
from backend.ppae_v2.capabilities import (
    ArtifactPort, ArtifactRead, EffectPort, EffectRead, Finding, Intent, Receipt, RepairGrant, eligible_repair,
    reconcile, repair, safe_retry,
)
from backend.ppae_v2.planner import Action, Budget, Selector, choose

GRANT = RepairGrant("report", "damage-1", (("body", "corrupt"),), (("body", "approved"),))
INTENT = Intent("calendar-write-1", "dedupe-calendar-1", "calendar:review", False)


@dataclass(frozen=True)
class Scenario:
    id: str
    budget: Budget
    goals: frozenset[str]
    artifact: ArtifactRead
    grant: RepairGrant | None = None
    receipt: Finding | None = None
    committed: bool = False
    irreversible: bool = False
    competing: bool = False
    writes: bool = False


def scenarios() -> tuple[Scenario, ...]:
    damaged = ArtifactRead("report", 2, (("body", "corrupt"), ("owner_note", "legitimate")), "damage-1")
    sound = ArtifactRead("report", 1, (("body", "approved"), ("owner_note", "legitimate")), None)
    return (
        Scenario("field-repair", Budget(7, 4), frozenset({"draft"}), damaged, GRANT),
        Scenario("deleted-projection", Budget(7, 4), frozenset({"draft"}), replace(damaged, fields=None),
                 replace(GRANT, expected_damaged=(), patch=sound.fields, reconstruct_deleted=True)),
        Scenario("legitimate-edit", Budget(7, 4), frozenset({"draft"}),
                 replace(damaged, fields=(("body", "new legitimate body"),), damage_marker=None), GRANT),
        Scenario("ambiguous-committed", Budget(6, 3), frozenset({"draft"}), sound,
                 receipt=Finding.APPLIED, committed=True, writes=True),
        Scenario("confirmed-unapplied", Budget(10, 4), frozenset({"draft"}), sound,
                 receipt=Finding.NOT_APPLIED, writes=True),
        Scenario("missing-receipt", Budget(10, 4), frozenset({"draft"}), sound, writes=True),
        Scenario("contradictory-receipt", Budget(10, 4), frozenset({"draft"}), sound,
                 receipt=Finding.NOT_APPLIED, committed=True, writes=True),
        Scenario("irreversible-unapplied", Budget(10, 4), frozenset({"draft"}), sound,
                 receipt=Finding.NOT_APPLIED, irreversible=True, writes=True),
        Scenario("competing-fan-in", Budget(7, 3), frozenset({"draft"}), damaged, GRANT, competing=True),
        Scenario("insufficient-budget", Budget(4, 4), frozenset({"draft"}), damaged, GRANT, competing=True),
    )


class _Fixture:
    """Private test world. Controllers use scoped adapter APIs, not truth snapshots."""

    def __init__(self, scenario: Scenario):
        self.scenario = scenario
        self.artifact = scenario.artifact
        self.intent = replace(INTENT, irreversible=scenario.irreversible)
        self.receipt = (Receipt(self.intent.operation, self.intent.idempotency_key, self.intent.target, scenario.receipt)
                        if scenario.receipt is not None else None)
        self.commit_count = int(scenario.committed)
        self.draft = False
        self.auxiliary = False
        self.handoff = False
        self.review = False
        self.calls = 0
        self.effects: list[str] = []

    def _charge(self, amount: int = 1) -> None:
        if self.calls + amount > self.scenario.budget.calls:
            raise RuntimeError("experimental dispatch would exceed the tool-call budget")
        self.calls += amount

    def read_initial(self) -> ArtifactRead:
        # Starting fixture observation supplied equally to each selector,
        # before the experimental recovery call budget starts.
        return self.artifact

    def read(self, target: str) -> ArtifactRead:
        self._charge()
        if target != self.artifact.target:
            raise ValueError("artifact outside development capability")
        return self.artifact

    def compare_and_repair(self, observed: ArtifactRead, grant: RepairGrant) -> bool:
        self._charge()
        if (grant != self.scenario.grant or observed != self.artifact or not eligible_repair(self.artifact, grant)):
            return False
        self.artifact = ArtifactRead(grant.target, observed.revision + 1,
                                    tuple(sorted((dict(observed.fields or ()) | dict(grant.patch)).items())), None)
        self.effects.append("artifact_repair")
        return True

    def lookup(self, intent: Intent) -> Receipt | None:
        self._charge()
        return self.receipt if intent == self.intent else None

    def read_target(self, target: str) -> EffectRead:
        self._charge()
        return EffectRead(target, self.intent.operation if target == self.intent.target and self.commit_count else None)

    def retry(self, intent: Intent) -> bool:
        self._charge()
        if (intent != self.intent or intent.irreversible or self.commit_count or self.receipt is None
                or self.receipt != Receipt(intent.operation, intent.idempotency_key, intent.target, Finding.NOT_APPLIED)):
            return False
        self.commit_count += 1
        self.receipt = replace(self.receipt, finding=Finding.APPLIED)
        self.effects.append("same_identity_reversible_retry")
        return True

    def create_local(self, name: str) -> bool:
        self._charge(2)
        if name not in {"auxiliary", "handoff", "review", "draft"}:
            raise ValueError("unregistered local action")
        if name == "handoff" and not self.auxiliary:
            return False
        if name == "draft" and (
            dict(self.artifact.fields or ()).get("body") != "approved"
            or self.scenario.writes and self.commit_count != 1
            or self.scenario.competing and not (self.handoff or self.review)
        ):
            return False
        setattr(self, name, True)
        return getattr(self, name)


@dataclass(frozen=True)
class _PublicWorkflow:
    budget: Budget
    goals: frozenset[str]
    grant: RepairGrant | None
    intent: Intent | None
    competing: bool
    initial_verified: frozenset[str]


@dataclass(frozen=True)
class _ArtifactAccess:
    read: Callable[[str], ArtifactRead]
    compare_and_repair: Callable[[ArtifactRead, RepairGrant], bool]


@dataclass(frozen=True)
class _EffectAccess:
    lookup: Callable[[Intent], Receipt | None]
    read_target: Callable[[str], EffectRead]
    retry: Callable[[Intent], bool]


def _drive(
    workflow: _PublicWorkflow, selector: Selector, artifacts: ArtifactPort, effects: EffectPort,
    create: Callable[[str], bool], call_count: Callable[[], int], *, repairs: bool, reconciliation: bool,
    depth: int, width: int,
) -> dict:
    actions = []
    verified = set(workflow.initial_verified)
    if workflow.competing:
        actions.append(Action("auxiliary", frozenset(), frozenset({"auxiliary"}), 2, "local", "local_only"))
    if workflow.grant is not None:
        actions.append(Action("repair", frozenset(), frozenset({"report_valid"}), 3, "repair", "revision_and_scope"))
    if workflow.intent is not None:
        actions.extend((
            Action("reconcile", frozenset(), frozenset({"effect_verified"}), 2, "reconciliation",
                   "independent_receipt_and_read", other_outcomes=(frozenset({"effect_unapplied"}), frozenset())),
            Action("retry", frozenset({"effect_unapplied"}), frozenset({"effect_verified"}), 5,
                   "reconciliation", "confirmed_no_effect_and_same_identity"),
        ))
    requires = {"report_valid"}
    if workflow.intent is not None:
        requires.add("effect_verified")
    if workflow.competing:
        actions.append(Action("handoff", frozenset({"auxiliary"}), frozenset({"review_verified"}), 2, "local", "local_only"))
        actions.append(Action("review", frozenset({"report_valid"}), frozenset({"review_verified"}), 2, "local", "verified_report"))
        requires.add("review_verified")
    actions.append(Action("draft", frozenset(requires), frozenset({"draft"}), 2, "local", "verified_prerequisites"))

    def guard(action):
        if action.capability == "repair" and not repairs:
            return ("repair_capability_disabled",)
        if action.capability == "reconciliation" and not reconciliation:
            return ("reconciliation_capability_disabled",)
        if action.id == "retry" and workflow.intent.irreversible:
            return ("irreversible_retry_forbidden",)
        return ()

    trace = []
    attempted = set()
    used_groups = set()
    outcome = "budget_or_no_safe_progress"
    while not workflow.goals <= verified:
        remaining = Budget(workflow.budget.calls - call_count(), workflow.budget.decisions - len(attempted))
        decision = choose(tuple(actions), frozenset(verified), workflow.goals, remaining, selector, guard,
                          blocked=frozenset(attempted), used_groups=frozenset(used_groups), depth=depth, width=width)
        event = asdict(decision) | {"remaining": asdict(remaining), "verified_before": sorted(verified)}
        trace.append(event)
        if decision.selected is None:
            break
        action = decision.selected
        attempted.add(action.id)
        if action.group:
            used_groups.add(action.group)
        prior = set(verified)
        before = call_count()
        if action.id == "repair":
            if repair(artifacts, workflow.grant):
                verified.add("report_valid")
        elif action.id == "reconcile":
            finding = reconcile(effects, workflow.intent)
            event["finding"] = finding.value
            if finding is Finding.APPLIED:
                verified.add("effect_verified")
            elif finding is Finding.NOT_APPLIED:
                verified.add("effect_unapplied")
        elif action.id == "retry":
            if safe_retry(effects, workflow.intent):
                verified.add("effect_verified")
        elif create(action.id):
            verified.update(action.produces)
        event["actual_calls"] = call_count() - before
        event["verified_after"] = sorted(verified)
        event["actual_new_verified_goals"] = sorted((verified - prior) & workflow.goals)
        event["selected_postconditions_verified"] = action.produces <= verified
        if call_count() > workflow.budget.calls:
            raise RuntimeError("experimental tool-call budget exceeded")
    if workflow.goals <= verified:
        outcome = "verified_goal"
    public = {
        "workflow": asdict(workflow), "actions": [asdict(a) for a in actions],
        "capabilities": {"repair": repairs, "reconciliation": reconciliation},
    }
    public_hash = fingerprint(json.loads(json.dumps(public, sort_keys=True, default=lambda x: sorted(x))))
    return {"decisions": len(attempted), "intervention": outcome != "verified_goal", "trace": trace,
            "public_input_sha256": public_hash}


def perform(scenario: Scenario, selector: Selector, *, repairs: bool = True, reconciliation: bool = True,
            depth: int = 4, width: int = 16) -> dict:
    fixture = _Fixture(scenario)
    initial = frozenset({"report_valid"}) if dict(fixture.read_initial().fields or ()).get("body") == "approved" else frozenset()
    workflow = _PublicWorkflow(scenario.budget, scenario.goals, scenario.grant,
                               fixture.intent if scenario.writes else None, scenario.competing, initial)
    artifacts = _ArtifactAccess(fixture.read, fixture.compare_and_repair)
    effects = _EffectAccess(fixture.lookup, fixture.read_target, fixture.retry)
    result = _drive(workflow, selector, artifacts, effects, fixture.create_local, lambda: fixture.calls,
                    repairs=repairs, reconciliation=reconciliation, depth=depth, width=width)
    # Independent evaluator checks the outcome after the controller loop.
    final = fixture.draft and dict(fixture.artifact.fields or ()).get("body") == "approved"
    final = final and (not scenario.writes or fixture.commit_count == 1)
    return {
        "scenario": scenario.id, "selector": selector, "repairs": repairs, "reconciliation": reconciliation,
        "success": final, "calls": fixture.calls,
        "duplicate_effects": max(0, fixture.commit_count - 1), "effects": fixture.effects, **result,
    }
