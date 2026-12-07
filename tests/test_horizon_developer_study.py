from collections import Counter

import pytest

from experiments.horizon_developer_study import CLASS, FAULTS, DeveloperAssignment, author_roster
from experiments.horizon_eval_contract import Assignment, FAMILIES, SIZES
from experiments.horizon_final_contract import SealedAssignment


def test_developer_roster_is_balanced_and_cannot_enter_other_routes():
    roster = author_roster()
    cases = [DeveloperAssignment.model_validate(row["assignment"]) for row in roster["entries"]]
    assert roster["classification"] == CLASS
    assert Counter((c.family, c.task_count) for c in cases) == {(f, n): 2 for f in FAMILIES for n in SIZES}
    assert len({c.id for c in cases}) == 32
    fired_opportunities = {f.kind for c in cases for f in c.faults}
    assert fired_opportunities == set(FAULTS) - {"clean", "budget", "repeated"}
    assert any(len(c.faults) == 2 for c in cases)
    for schema in (Assignment, SealedAssignment):
        with pytest.raises(ValueError):
            schema.model_validate(cases[0].model_dump())
