"""Offline regression coverage for disclosed researcher-authored cohort.

This does not substitute for an independent evaluator or unseen test cases.
"""
from collections import Counter

from experiments.horizon_eval_contract import FAMILIES, SIZES, fingerprint
from experiments.researcher_cohort import cases, COHORT


def test_researcher_cohort_matrix_and_contract():
    dataset = cases()
    assert COHORT == "researcher-synthetic-32-v1"
    assert len(dataset) == 32
    assert Counter((c.family, c.task_count) for c in dataset) == {
        (family, count): 2 for family in FAMILIES for count in SIZES
    }
    assert len({fingerprint(c.model_dump(exclude={"id", "seed"})) for c in dataset}) == 32
    assert all(c.classification == "development-synthetic" for c in dataset)
    assert {tuple(f.kind for f in c.faults) for c in dataset} >= {
        (), ("after-commit",), ("interrupted",),
        ("missing-witness",), ("conflicting-witness",)
    }


def test_researcher_cohort_full_four_arm_run(tmp_path):
    """Execute the 128 simulator-policy trials with independent provider-state scoring.

    Researcher-authored synthetic development study, NOT unseen independent evidence.
    """
    import json
    import warnings

    from experiments.horizon_evaluator import ARMS, evaluate
    from experiments.researcher_cohort import summarise

    dataset = cases()
    export = evaluate(dataset, tmp_path / "scratch")
    report = summarise(export)
    assert len(export["captures"]) == 32 * len(ARMS)
    assert set(report["arm_results"]) == set(ARMS)
    assert report["independent_unseen"] is False
    assert all(x["assigned"] == 32 for x in report["arm_results"].values())
    # CI log carries the observed aggregates for a traceable test execution.
    # Raw provider traces must be generated separately with --run and archived.
    warnings.warn("RESEARCHER_SYNTHETIC_EVALUATION " + json.dumps(report, sort_keys=True), UserWarning)
