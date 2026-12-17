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
