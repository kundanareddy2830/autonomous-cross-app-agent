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
    result = journal.finish(Outcome.VERIFIED)
    assert result.calls == 1 and not result.facts and result.unresolved == {"canonical"}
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
