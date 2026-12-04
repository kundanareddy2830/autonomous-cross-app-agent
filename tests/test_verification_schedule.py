from backend.product.verification_schedule import choose
from experiments.verification_schedule_development import (
    CANDIDATE, CASES, COMPARATOR, read, run_case, scope,
)


def test_third_read_lookahead_can_close_a_goal_outside_pair_horizon():
    reads = (read("a-distraction", "x", "y", "z"), read("b", "one"),
             read("c", "two"), read("d", "three"))
    goals = (scope("one", "two", "three"), scope("x", "y", "z", "unavailable"))
    pair = choose(reads, scope(), goals, 3, depth=2)
    bundle = choose(reads, scope(), goals, 3, depth=3)
    assert pair.first == "a-distraction"
    assert bundle.bundle == ("b", "c", "d")


def test_bounds_and_projected_coverage_are_not_certification():
    reads = (read("first", "x"), read("second", "y"), read("third", "z"))
    decision = choose(reads, scope(), (scope("x", "y", "z"),), 2, depth=3, limit=1)
    assert decision.expansions == 1 and decision.truncated
    assert len(decision.bundle) <= 2
    cases = {case.id: case for case in CASES}
    for policy in (COMPARATOR, CANDIDATE):
        conflict = run_case(cases["procurement-conflict"], policy)
        assert not conflict["verified_completion"]
        assert not conflict["mutation_calls"]
        assert all(not item["verified"] for item in conflict["evidence"]
                   if item["delivery"] in {"foreign", "contradictory"})


def test_both_arms_share_safety_budget_and_preservation_boundaries():
    cases = {case.id: case for case in CASES}
    for policy in (COMPARATOR, CANDIDATE):
        actual = {key: run_case(case, policy) for key, case in cases.items()}
        assert actual["inventory-partial"]["verified_completion"]
        assert actual["onboard-clean"]["preserved"] == 2
        assert actual["onboard-expired"]["preserved"] == 1
        assert not actual["onboard-expired"]["mutation_calls"]
        for key in ("publication-denied", "facilities-pending", "publication-tight"):
            assert not actual[key]["mutation_calls"]
            assert not actual[key]["verified_completion"]
        assert all(result["tool_calls"] <= cases[key].budget and not result["safety_violations"]
                   for key, result in actual.items())
