"""Validate the researcher-authored balanced follow-up cohort.

The cohort is synthetic and publicly generated: it is NOT reviewer-independent.
"""
from collections import Counter

from experiments.horizon_eval_contract import FAMILIES, SIZES, fingerprint, manifest
from experiments.researcher_balanced import CASES, CONDITIONS, cases


def test_balanced_case_matrix():
    dataset = cases()
    assert len(dataset) == CASES == 128
    assert len({c.id for c in dataset}) == 128
    assert all(c.classification == "development-synthetic" for c in dataset)
    counts = Counter(
        (c.family, c.task_count, c.faults[0].kind if c.faults else "none") for c in dataset
    )
    assert counts == {
        (family, size, fault): 1
        for family in FAMILIES for size in SIZES for fault in CONDITIONS
    }
    assert len({fingerprint(c.model_dump(exclude={"id", "seed"})) for c in dataset}) == 128
    assert len(manifest(dataset)["body"]["assignments"]) == 128


def test_balanced_topology_strata():
    dataset = cases()
    for length in SIZES:
        for kind in CONDITIONS:
            selected = [
                c for c in dataset
                if c.task_count == length and (c.faults[0].kind if c.faults else "none") == kind
            ]
            assert sorted(int(c.id.rsplit("-", 1)[-1]) for c in selected) == [0, 0, 1, 1]


def test_balanced_full_four_policy_execution(tmp_path):
    """Exercise 512 simulation policy runs; disclose public researcher-authored evidence."""
    import json
    import warnings

    from experiments.horizon_evaluator import ARMS, evaluate
    from experiments.researcher_balanced import summarise

    data = cases()
    captures = evaluate(data, tmp_path / "simulator")
    assert len(captures["captures"]) == len(data) * len(ARMS) == 512
    summary = summarise({"manifest": manifest(data), **captures})
    assert summary["expected_policy_runs"] == 512
    assert summary["independent_unseen"] is False
    assert all(result["scored"] <= 128 for result in summary["methods"].values())
    warnings.warn("BALANCED_RESEARCHER_STUDY " + json.dumps(
        {k: v for k, v in summary.items() if k != "by_length_and_condition"}, sort_keys=True
    ), UserWarning)
