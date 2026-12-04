from dataclasses import replace

from backend.product.commit_witness import bind_readback, issue
from backend.product.provider import Observation
from experiments.commit_witness_development import CASES, FIXTURE_KEY, POLICIES, run_case


def test_witness_authentication_and_scope():
    observed = Observation("range", 1, {"amount": 12}, account_id="account")
    witness = issue(FIXTURE_KEY, "account", "range", "operation", observed.fields)
    assert bind_readback(FIXTURE_KEY, observed, witness, protected_atomic_snapshot=True).operation == "operation"
    for invalid in (replace(observed, account_id="other"), replace(observed, target="other"),
                    replace(observed, fields={"amount": 13}), replace(observed, fresh=False)):
        assert bind_readback(FIXTURE_KEY, invalid, witness, protected_atomic_snapshot=True).operation is None
    forged = replace(witness, operation="different")
    assert bind_readback(FIXTURE_KEY, observed, forged, protected_atomic_snapshot=True).operation is None
    assert bind_readback(FIXTURE_KEY, observed, witness, protected_atomic_snapshot=False).operation is None


def test_lost_response_recovers_only_when_commit_evidence_is_available(tmp_path):
    for policy in POLICIES:
        case = CASES[0]
        outcome = run_case(tmp_path / policy, case, policy)
        assert outcome["completion"] == (policy != "evidence-aware")
        assert outcome["independent_preserved"]
        assert not outcome["duplicates"] and not outcome["safety_violation"]


def test_negative_controls_do_not_authorize_a_dependent_write(tmp_path):
    cases = {case.name: case for case in CASES}
    for name in ("request-never-arrives", "cross-target-copy", "replaced-with-same-content", "stale-range-read",
                 "shared-writer-range", "no-budget-to-continue"):
        result = run_case(tmp_path / name, cases[name], "atomic-witness")
        assert not result["completion"] and not result["safety_violation"] and not result["duplicates"]
        assert result["calls"] <= cases[name].budget
