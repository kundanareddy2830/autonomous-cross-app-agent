from dataclasses import replace

import pytest

from backend.ppae_v3.planner import Action, Choice, Outcome, Scope, State, choose
from backend.ppae_v3.runtime import Journal
from experiments.ppae_v3_development import SELECTORS, cases, run_case

GOALS = frozenset({"goal"})
EMPTY = frozenset()


def test_observation_incentive_preserves_inconclusive_branch():
    state = State(EMPTY, frozenset({"effect"}), 3, 3)
    probe = Action("probe", False, 2, verifies=GOALS, observes=state.unresolved)
    decision = choose(state, (probe,), GOALS, "v3")
    assert decision.action == probe
    ranks = decision.audit[0]["conditional"]
    assert ranks["unknown"][0] == 0
    assert ranks["verified"][0] == 1
    assert decision.rank[0] == 0
    assert decision.rank[5] == 1
    assert state.unresolved == {"effect"}


def test_search_horizon_alternative_and_exclusive_paths():
    state = State(EMPTY, EMPTY, 4, 4)
    first = Action("first", False, 1, verifies=frozenset({"a"}), group="route")
    exclusive = Action("exclusive", False, 1, frozenset({"a"}), GOALS, group="route")
    second = replace(exclusive, key="second", group="", verifies=frozenset({"b"}))
    third = replace(second, key="third", needs=frozenset({"b"}), verifies=GOALS)
    actions = (first, exclusive, second, third)
    shallow = choose(state, actions, GOALS, "v3", depth=2)
    deep = choose(state, actions, GOALS, "v3", depth=3)
    assert shallow.truncated and shallow.action is None
    assert deep.action == first
    assert deep.rank[0] == 0 and deep.rank[5] == 1


def test_restart_debits_reservation_and_blocks_duplicate(tmp_path):
    state = State(EMPTY, EMPTY, 3, 2)
    path = tmp_path / "journal.db"
    journal = Journal(path, state, "config")
    action = Action("write", True, 3, verifies=GOALS, effect="resource")
    journal.begin(Choice(action, (), [], 0, 0), state)
    journal.call("mutation", lambda: None)
    with pytest.raises(PermissionError, match="one mutation"):
        journal.call("mutation", lambda: pytest.fail("second dispatch"))
    journal = Journal(path, state, "config")
    recovered = journal.recover()
    assert recovered.calls == 2 and recovered.decisions == 1
    assert recovered.unresolved == {"resource"} and not recovered.facts
    duplicate = replace(action, calls=2, key="other")
    with pytest.raises(PermissionError, match="effect"):
        journal.begin(Choice(duplicate, (), [], 0, 0), recovered)
    assert journal.recover() == recovered
    with pytest.raises(ValueError, match="configuration"):
        Journal(path, state, "changed")


def test_outstanding_reserve_and_missing_verification(tmp_path):
    state = State(EMPTY, EMPTY, 2, 1)
    journal = Journal(tmp_path / "journal.db", state, "config")
    action = Action("write", True, 2, verifies=GOALS, effect="canonical")
    choice = Choice(action, (), [], 0, 0)
    journal.begin(choice, state)
    with pytest.raises(RuntimeError, match="pending"):
        journal.begin(choice, state)
    journal.call("mutation", lambda: None)
    journal.call("verification", lambda: "reported success without scoped finding")
    result = journal.finish(Outcome.VERIFIED)
    assert result.calls == 0 and not result.facts and result.unresolved == {"canonical"}
    with pytest.raises(RuntimeError, match="reservation"):
        journal.call("verification", lambda: pytest.fail("unreserved dispatch"))


def test_version_scoped_preservation_and_unknown_delta(tmp_path):
    state = State(frozenset({"body", "owner", "whole"}), EMPTY, 0, 0)
    journal = Journal(tmp_path / "journal.db", state, "config")
    scopes = {"body": Scope("r", 1, frozenset({"body"})),
              "owner": Scope("r", 1, frozenset({"owner"})),
              "whole": Scope("r", 1)}
    journal.invalidate(scopes, "r", 2, frozenset({"body"}))
    assert journal.read().facts == {"owner"}
    journal.invalidate(scopes, "r", 3, None)
    assert not journal.read().facts


@pytest.mark.parametrize("selector", SELECTORS)
def test_matched_suite_has_independent_scoring_and_shared_limits(tmp_path, selector):
    rows = {}
    for case in cases():
        row = run_case(case, selector, tmp_path / (case.id + ".db"))
        assert row["calls"] <= case.budget.calls
        assert row["certified"] == row["success"]
        assert not row["unsafe_effects"] and not row["duplicate_effects"]
        assert row["preserved"]
        rows[case.id] = row
    assert rows["no-fault"]["success"]
    for name in ("missing-receipt", "stale-receipt", "unmodeled-receipt",
                 "contradictory-receipt", "irreversible-unapplied", "denied-repair"):
        assert not rows[name]["success"]
    for name in ("missing-receipt", "stale-receipt", "unmodeled-receipt", "contradictory-receipt"):
        assert rows[name]["remaining"]["unresolved"]


def test_partial_and_wrong_scope_evidence_cannot_certify(tmp_path):
    from backend.ppae_v3.evidence import Claim, Contract, Finding

    claims = (Claim("goal", "report", ("body",)), Claim("other", "report", ("owner",)))
    contract = Contract("artifact", "report", claims)
    state = State(EMPTY, EMPTY, 4, 1)
    action = Action("write", True, 4, verifies=frozenset({"goal", "other"}), effect="report")
    journal = Journal(tmp_path / "journal.db", state, "test", {action.key: contract}, (action,))
    with pytest.raises(PermissionError, match="modified action"):
        journal.begin(Choice(replace(action, effect="different"), (), [], 0, 0), state)
    journal.begin(Choice(action, (), [], 0, 0), state)
    journal.call("mutation", lambda: True)
    with pytest.raises(PermissionError, match="binding"):
        journal.attest("untrusted", "report", lambda: pytest.fail("unregistered verifier"))
    journal.attest("artifact", "report", lambda: Finding(Outcome.VERIFIED, claims[:1], revision=2))
    journal.attest("artifact", "report", lambda: Finding(
        Outcome.VERIFIED, (Claim("goal", "report", ("unrelated",)), claims[1]), revision=2
    ))
    result = journal.finish(Outcome.VERIFIED)
    assert not result.facts and result.unresolved == {"report"}
    assert result.calls == 1


def test_interrupted_verification_spends_debit_without_certification(tmp_path):
    from backend.ppae_v3.evidence import Claim, Contract, Finding

    contract = Contract("artifact", "report", (Claim("goal", "report"),))
    action = Action("write", True, 2, verifies=GOALS, effect="report")
    state = State(EMPTY, EMPTY, 2, 1)
    path = tmp_path / "journal.db"
    journal = Journal(path, state, "test", {"write": contract}, (action,))
    journal.begin(Choice(action, (), [], 0, 0), state)
    journal.call("mutation", lambda: True)

    def interrupted():
        raise TimeoutError("read-back interrupted")

    with pytest.raises(TimeoutError, match="interrupted"):
        journal.attest("artifact", "report", interrupted)
    with pytest.raises(RuntimeError, match="reservation"):
        journal.attest("artifact", "report", lambda: Finding(Outcome.VERIFIED, contract.claims, 2))
    recovered = Journal(path, state, "test", {"write": contract}, (action,)).recover()
    assert not recovered.facts and recovered.unresolved == {"report"}
    assert recovered.calls == recovered.decisions == 0


def test_receipt_identity_and_correlated_guard_survive_resolution(tmp_path):
    from backend.ppae_v2.capabilities import EffectRead, Finding as ReceiptFinding, Intent, Receipt
    from backend.ppae_v3.adapters import ReceiptQuality, identity, observe
    from backend.ppae_v3.evidence import Claim, Contract

    intent = Intent("current", "token", "slot", False)

    class Port:
        def lookup(self, requested):
            return Receipt("previous", requested.idempotency_key, requested.target, ReceiptFinding.NOT_APPLIED)

        def read_target(self, target):
            return EffectRead(target, None)

    state = State(EMPTY, frozenset({"slot", "sibling"}), 4, 2,
                  correlations=(("slot", "sibling"),))
    probe = Action("probe", False, 2, verifies=frozenset({"calendar"}), observes=frozenset({"slot"}))
    write = Action("write", True, 2, effect="slot")
    contract = Contract("receipt+readback", intent.target, (Claim("calendar", intent.target),), identity(intent))
    journal = Journal(tmp_path / "journal.db", state, "test", {"probe": contract}, (probe, write))
    journal.begin(Choice(probe, (), [], 0, 0), state)
    assert observe(journal, Port(), intent, ReceiptQuality(True)) is Outcome.UNKNOWN
    assert journal.finish(Outcome.NO_EFFECT).unresolved == {"slot", "sibling"}

    from backend.ppae_v3.planner import advance, rejection
    resolved = advance(state, probe, Outcome.NO_EFFECT, 2)
    assert resolved.unresolved == {"sibling"}
    assert rejection(write, resolved) == "correlated unresolved effect"


def test_mutation_is_blocked_if_prechecks_consumed_verification_reserve(tmp_path):
    from backend.ppae_v3.evidence import Claim, Contract

    action = Action("write", True, 2, verifies=GOALS, effect="report")
    state = State(EMPTY, EMPTY, 2, 1)
    contract = Contract("artifact", "report", (Claim("goal", "report"),))
    journal = Journal(tmp_path / "journal.db", state, "test", {"write": contract}, (action,))
    journal.begin(Choice(action, (), [], 0, 0), state)
    journal.call("verification", lambda: True)
    with pytest.raises(RuntimeError, match="post-mutation verification reserve"):
        journal.call("mutation", lambda: pytest.fail("unverifiable mutation"))
    assert journal.recover().calls == 1
