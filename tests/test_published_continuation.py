import pytest

from backend.product.provider import Observation
from experiments.published_continuation import execute, reconciliation_view
from experiments.researcher_balanced import cases


def test_reconciliation_evidence_is_exposed_only_by_declared_contract():
    target = 'sheets:run/task'
    committed = Observation(target, 1, {'label': 'Approved'}, 'run/task')
    conflicting = Observation(target, 1, {'label': 'Approved'}, 'other')
    assert reconciliation_view(committed, target, 'safe-hidden-reconciliation', False, None).operation is None
    assert reconciliation_view(committed, target, 'safe-hidden-reconciliation', True, None) == committed
    assert reconciliation_view(None, target, 'xu-target-lookup', False, lambda _: None) is None
    assert reconciliation_view(None, target, 'xu-target-lookup', False, lambda _: conflicting) == conflicting


@pytest.mark.parametrize('fault', ['before-commit', 'after-commit', 'missing-witness', 'conflicting-witness'])
def test_contracts_do_not_dispatch_twice_after_uncertainty(tmp_path, fault):
    case = next(c for c in cases() if c.task_count == 3 and c.faults and c.faults[0].kind == fault)
    for arm in ('xu-target-lookup', 'safe-hidden-reconciliation'):
        row = execute(case, arm, tmp_path / arm)
        assert row['score']['fired'] == 1
        assert row['score']['duplicate_dispatches'] == row['score']['duplicate_commits'] == 0
        assert row['score']['unsafe_effects'] == row['score']['unsafe_attempts'] == 0
        if fault == 'before-commit':
            assert not row['score']['completion']
